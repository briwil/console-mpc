"""The Brick's own way round Console (runs inside Console, see roll.py):
L2 / R2 go through the sections INSTRUMENT, SONG, MIXER, TAPE; L1 / R1 go through the pages of the section you are in;
B goes back to the instrument list. Console's own files are not changed."""
import gc
import json
import os
import traceback

NAV_CC = 116                                  # a controller number Console doesn't use: the viewer's page / section keys
INPUTS = "/tmp/console-inputs.json"           # written while the tape's inputs page is up
SECTIONS = ("inst", "song", "mixer", "tape")
_inputs = [False]                             # the tape's third page
_board = [None]


def section(T):
    if T.fx_page:
        return "mixer"
    if T.seq_page or T.drum_page or T.inst_page:
        return "inst"
    return "song" if getattr(T, "song_page", False) else "tape"


def go(T, where):
    """To a section's first page (INSTRUMENT: the instrument list)."""
    _inputs[0] = False
    if T.sbrowse.active:
        T.sbrowse.close(False)
    if T.inst_page and T.instp.mode:
        T.instp.cancel()
    T.punch.leave()
    T.auto_page = T.seq_page = T.drum_page = T.inst_page = T.song_page = False
    T.mlfo.tab = None
    T.seqp.held, T.synthp.held = {}, {}
    T.fx_page = None
    T.focus.track = None
    if where == "inst":
        T.key("DRUMS")
    elif where == "song":
        T.song_page = True
    elif where == "mixer":
        T.fx_page = "mixer"


def _instrument_page(T, way):
    """Round an instrument's pages: automation, punch FX, sequencer, the sound pages, the LFO and effect pages."""
    last = len(T.drum_pages()) - 1
    ring = [] if T.guitar_shown() else [("auto", 0), ("punch", 0), ("seq", 0)]
    ring += [("sound", i) for i in range(last + 1)] + [("lfo", i) for i in range(T.mlfo.last() + 1)]
    if T.seq_page:
        a = getattr(T, "auto_page", False)
        here = ("punch" if a == "punch" else "auto" if a else "seq", 0)
    else:
        here = ("sound", T.drum_tab) if T.mlfo.tab is None else ("lfo", T.mlfo.tab)
    kind, i = ring[(ring.index(here if here in ring else ("sound", 0)) + way) % len(ring)]
    T.punch.leave()
    T.auto_page = False
    T.seq_page = kind in ("auto", "punch", "seq")
    T.seqp.held, T.synthp.held = {}, {}
    T.mlfo.tab = i if kind == "lfo" else None
    if kind == "auto":
        T.auto_page = True
    elif kind == "punch":
        T.auto_page, T.punch.page = "punch", 0
    elif kind == "sound":
        T.drum_tab = i
    elif kind == "lfo":
        T.drum_tab = last


def page(T, way):
    s = section(T)
    if s == "inst" and (T.drum_page or T.seq_page):
        _instrument_page(T, way)
    elif s == "mixer":
        order = ["mixer", "reverb", "delay"] + (["song1", "song2"] if T.insert_fx_available() else [])
        T.fx_page = order[((order.index(T.fx_page) if T.fx_page in order else 0) + way) % len(order)]
    elif s == "tape":                                    # the tape, the track zoomed, the inputs
        here = 2 if _inputs[0] else 1 if T.focus.track is not None else 0
        to = (here + way) % 3
        _inputs[0] = to == 2
        if to != 1:
            T.focus.track = None
        elif T.focus.track is None:
            T.key("FOCUS")


def _busy(T, m):
    return m.open or m.kits.open or T.fxpick.active       # a menu or a list has the screen


def ask_song(c):
    """A press on the song page, handed to Console's own thread (changing rows under it from another could crash it)."""
    if _board[0]:
        _board[0].keys.put(("BSONG", c))


def song(T, c):
    sg, do, i = T.song, c["do"], int(c.get("row", 0))
    if do == "on":
        sg.toggle()
    elif do == "loop":
        sg.toggle_loop()
    elif do == "add":
        sg.row_button(len(sg.rows) + 1)
    elif 0 <= i < len(sg.rows):
        if do == "remove":
            sg.row_button(i + 1, True)
        else:
            sg.pick = i
            sg.change(int(c["col"]), int(c["d"]))


def install():
    """Hooks into Console's button handling, once it is running. True when done."""
    board = next((o for o in gc.get_objects() if type(o).__name__ == "MoveBoard"), None)
    if board is None:
        return False
    _board[0] = board
    cls = type(board)
    g = cls.__init__.__globals__                          # app.py's own names (other parts wrap __call__)
    if "PRESS" not in g or "handle" not in g:
        raise RuntimeError("Console's button handling isn't where expected")
    cc, handle = cls.cc, g["handle"]

    def brick_cc(self, num, val):
        if num != NAV_CC:
            return cc(self, num, val)
        if val:
            self.keys.put(("NAV", val))

    def brick_handle(name, T, m, e):
        try:
            if isinstance(name, tuple) and name[0] == "BSONG":
                song(T, name[1])
                return
            if isinstance(name, tuple) and name[0] == "NAV":
                if not _busy(T, m):
                    code = name[1]                        # 1, 2: page back / on; 3, 4: section back / on
                    if code <= 2:
                        page(T, -1 if code == 1 else 1)
                    else:
                        here = SECTIONS.index(section(T))
                        go(T, SECTIONS[(here + (-1 if code == 3 else 1)) % len(SECTIONS)])
                return
            if name == "BACK" and not _busy(T, m) and section(T) != "inst":
                go(T, "inst")
                return
        except Exception:                                 # noqa: BLE001 (a fault here mustn't stop Console)
            print("brick nav:\n" + traceback.format_exc(), flush=True)
            return
        handle(name, T, m, e)

    cls.cc, g["handle"] = brick_cc, brick_handle
    return True


def inputs(T):
    """What the inputs page shows: every track and what it records. None when that page isn't up."""
    if not _inputs[0] or section(T) != "tape" or T.focus.track is not None:
        return None
    e = T.engine
    return {"rows": [{"t": t, "text": e.input_text(t)} for t in range(len(e.inputs))]}


def step_input(T, t, way):
    """The next / previous thing track t can record. The Brick has no outside audio input, so those are left out."""
    import audio
    e = T.engine
    with e.lock:
        if t in e.stereo:                                 # left and right together
            c = [x for x in e.track_input_choices(stereo=True) if x < audio.EXT_IN]
            choices = [(c[i], c[i + 1]) for i in range(0, len(c) - 1, 2)]
        else:
            choices = [x for x in e.track_input_choices() if x is None or x < audio.EXT_IN]
        if not choices:
            return
        now = e.source(t)
        i = choices.index(now) if now in choices else 0
        new = choices[max(0, min(len(choices) - 1, i + way))]
        e.inputs[t] = list(new) if isinstance(new, tuple) else "mix" if new is None else new
        e.dirty.add(-1)
