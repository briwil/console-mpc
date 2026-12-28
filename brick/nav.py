"""The Brick's own way round Console (runs inside Console, see roll.py):
L2 / R2 go through the sections INSTRUMENT, SONG, MIXER, TAPE; L1 / R1 go through the pages of the section you are in;
B goes back to the instrument list. Console's own files are not changed."""
import gc
import json
import os
import sys
import traceback

import envpage
import popups
import relink
import soundlist
import songs
import wavepage

NAV_CC = 116                                  # a controller number Console doesn't use: the viewer's page / section keys
INPUTS = "/tmp/console-inputs.json"           # written while the tape's inputs page is up
SECTIONS = ("inst", "song", "mixer", "tape")
_inputs = [False]                             # the tape's third page
_board = [None]
_menu = [None]                                 # Console's project menu, for typing names (popups.py)
_last = {}                                     # (slot, instrument) -> the page you were on with it


def mixer_hears_all(T):
    """On the MIX pages every instrument that isn't muted is heard: arming tracks is the tape page's business.
    (Console's own goes by the armed tracks there.)"""
    cls = type(T.engine) if T.engine else None
    if cls is None or getattr(cls, "_brick_mix", False):
        return
    own = cls.sounding_slots

    def sounding_slots(e):
        if T.fx_page:
            return [i for i in e.loaded_slots() if i not in e.slot_mutes]
        return own(e)

    cls.sounding_slots, cls._brick_mix = sounding_slots, True


def section(T):
    if T.fx_page:
        return "mixer"
    if T.seq_page or T.drum_page or T.inst_page:
        return "inst"
    return "song" if getattr(T, "song_page", False) else "tape"


def go(T, where):
    """To a section's first page (INSTRUMENT: the instrument list)."""
    _inputs[0] = False
    envpage.show(T, False)
    wavepage.show(T, False)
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


def _here(T):
    """Which of an instrument's pages is up."""
    if T.seq_page:
        a = getattr(T, "auto_page", False)
        return ("punch" if a == "punch" else "auto" if a else "seq", 0)
    if wavepage.up(T):
        return ("wave", 0)
    if envpage.up(T):
        return ("env", 0)
    if T.mlfo.tab is not None:
        return ("lfo", T.mlfo.tab)
    if soundlist.applies(T):                          # (the sound pages are one list: the one place, whichever tab it was left on)
        first = soundlist.first_tab(T.drum_pages())
        return ("sound", max(first, T.drum_tab) if T.drum_tab >= first else T.drum_tab)
    return ("sound", T.drum_tab)


def _show(T, kind, i):
    last = len(T.drum_pages()) - 1
    T.punch.leave()
    T.auto_page = False
    T.seq_page = kind in ("auto", "punch", "seq")
    T.seqp.held, T.synthp.held = {}, {}
    T.mlfo.tab = i if kind == "lfo" else None
    envpage.show(T, kind == "env")
    wavepage.show(T, kind == "wave")
    if kind == "auto":
        T.auto_page = True
    elif kind == "punch":
        T.auto_page, T.punch.page = "punch", 0
    elif kind == "env":
        T.drum_tab = last                             # (never the preset list behind it)
    elif kind == "wave":
        T.drum_tab = 0
    elif kind == "sound":
        T.drum_tab = min(i, last)
    elif kind == "lfo":
        T.drum_tab = last


def _instrument_page(T, way):
    """Round an instrument's pages: the sound pages, the sequencer, automation, the LFO and effect pages, then
    (synths) the two arpeggiator pages, and the pads' settings. (No punch FX: it is all pads.)"""
    last = len(T.drum_pages()) - 1
    pages = T.drum_pages()
    if soundlist.applies(T):                          # the sound pages are one list: (a synth's presets) and the list
        first = soundlist.first_tab(pages)
        sounds = [("sound", i) for i in range(first)] + [("sound", first)]
    else:
        sounds = [("sound", i) for i in range(last + 1)]
    ring = sounds + ([("wave", 0)] if wavepage.available(T) else []) + ([("env", 0)] if envpage.items(T) else []) + ([] if T.guitar_shown() else [("seq", 0), ("auto", 0)])
    # (ARP comes after the last "LFO" page. PADS, the very last, is left out: it sets up pads the Brick hasn't got,
    # and KEY and SCALE are in the project menu's SETTINGS)
    end = T.mlfo.last() + 1 if T.guitar_shown() else T.mlfo.pads_tab()
    ring += [("lfo", i) for i in range(end)]
    here = _here(T)
    if here[0] == "sound" and here not in ring and soundlist.applies(T):
        here = ("sound", soundlist.first_tab(pages))
    _show(T, *ring[(ring.index(here if here in ring else ("sound", 0)) + way) % len(ring)])


def _on_instrument(T):
    """The key of the instrument whose pages are up, else None (the list, another section, a menu)."""
    e = T.engine
    if not e or T.fx_page or getattr(T, "song_page", False) or not (T.drum_page or T.seq_page) or e.slot is None:
        return None
    return (e.slot, e.slots[e.slot])


def remember(T):
    key = _on_instrument(T)
    if key:
        _last[key] = _here(T)


def recall(T, was_list):
    """Picked an instrument from the list: back to the page you left it on."""
    key = _on_instrument(T)
    if was_list and key in _last:
        _show(T, *_last[key])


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


def ask(c):
    """A press on the song or tape pages, handed to Console's own thread (changing things under it from another could
    crash it)."""
    if _board[0]:
        _board[0].keys.put(("BRICK", c))


def set_grid(T, way):
    """One finer (way 1) or coarser (-1) grid on the tape: 1/4 to 1/32, stopping at the ends."""
    import tape
    t = T.tape
    t.grid = max(0, min(len(tape.GRIDS) - 1, t.grid + way))
    T.say("GRID %s" % tape.GRIDS[t.grid][0], 2)


def loop_point(T, to):
    """The tape's in or out point where the head is, or both cleared (as Console's own keys do)."""
    e = T.engine
    if not e:
        return
    if to == "clear":
        e.clear_region()
        T.say("IN/OUT POINTS CLEARED", 2)
        return
    e.set_loop_point(to, e.beats())
    T.say("%s POINT SET" % to.upper(), 2)


def pressed(T, c):
    op = c["op"]
    if op == "preset":                               # the next / previous preset, heard straight away
        if T.presets.on_page():
            T.presets.turn(int(c["d"]))
            T.presets.keep()
            T.message, T.message_until = "", 0.0     # (the box names it: no need to say it along the top too)
    elif op == "env":
        envpage.turn(T, int(c["param"]), int(c["d"]))
    elif op == "setting":                            # the sound page's list (soundlist.py)
        soundlist.turn(T, int(c["param"]), int(c["d"]))
    elif op == "arm":
        arm(T)
    elif op == "track":
        step_track(T, int(c["d"]))
    elif op == "start":
        T.set_pos(0.0)
    elif op == "wave":                               # the Sampler's SAMPLE page (wavepage.py)
        wavepage.press(T, c)
    elif op == "deck":                               # the song screen's buttons (songs.py)
        songs.DECK.press(c)
    elif op == "picker":                             # Select + A on a sampler: its sample picker, for the drum you are on
        e = T.engine
        if e and e.drums and T.drum_page and not (T.seq_page or T.fx_page or T.inst_page or T.song_page):
            T.sbrowse.open(e.drums, T.drum_voice)
    elif op == "instmenu":                           # a long hold of A on the instrument list
        e = T.engine
        if T.inst_page and not T.instp.mode and e and e.slots[T.instp.row]:
            T.instp.shift_push()                     # CHANGE INSTRUMENT / REMOVE
        else:
            T.instp.push()                           # (an empty slot, or a picker: as a press)
    elif op == "relink":
        relink.install(T)
    elif op == "bar":
        import tape
        T.move(int(c["d"]), tape.BEATS_PER_BAR)
    elif op == "loop":
        loop_point(T, c["to"])
    elif op == "grid":
        set_grid(T, int(c["d"]))
    elif op == "zoom":                                   # Y held + up / down on the tape: in (up) or out (down), as Console's own keys do
        t = T.tape
        t.zoom_in() if int(c["d"]) > 0 else t.zoom_out()
    elif op == "input":
        step_input(T, int(c["t"]), int(c["c"]), int(c["d"]))
    elif op == "mode":
        set_mode(T, int(c["t"]))
    else:
        song(T, c)


def song(T, c):
    sg, do, i = T.song, c["do"], int(c.get("row", 0))
    bounce = sys.modules.get("bounce")                   # BOUNCE (bounce.py: loaded at the start)
    if bounce:
        if do in ("stems", "tape", "cancel"):
            bounce.cancel(T) if do == "cancel" else bounce.start(T, do)
            return
        if bounce.busy():                                # (the song's rows stay as they are while it bounces)
            return
    if do == "room":                                      # (BOUNCE pressed: can it go to tape?)
        import bounce
        bounce.check_room(T)
        return
    if do in ("put", "take", "set"):                     # a box on the timeline (timeline.py)
        import timeline
        timeline.edit(sg, c)
        return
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


def _has_notes(seq):
    return any(p.notes if hasattr(p, "notes") else not p.empty() for p in seq.patterns)


def _without_settings(data):
    """A song's patterns without step locks, automation and LFOs: those name the settings of one instrument."""
    for pattern in data.get("patterns", []):
        pattern.pop("auto", None)
        pattern.pop("lfos", None)
        for lane in pattern["lanes"] if data.get("kind") != "notes" else []:
            for step in lane.get("steps", {}).values():
                step[4] = {}
        for at in pattern.get("notes", {}).values() if data.get("kind") == "notes" else []:
            for note in at.values():
                note[4] = {}
    return data


def keep_notes(cls):
    """Swapping a slot's instrument keeps what is in its sequencer: Console keeps patterns with the instrument, so the
    new one started empty. Only an instrument with no notes of its own takes them; one with notes keeps its own.
    Drums to drums and synth to synth (a drum pattern means nothing to a synth, or back: those
    stay with their instrument and return with it)."""
    if getattr(cls, "_brick_notes", False):
        return
    set_slot = cls.set_slot

    def keeping(self, i, machine):
        old = self.slots[i] if 0 <= i < len(self.slots) else None
        if (old and machine and machine != old and old in self.seqs and self.drums and self.slot_of(machine) is None
                and self.is_synth(old) == self.is_synth(machine) and self.drums.get(machine) is not None
                and _has_notes(self.seqs[old])):
            playing = self.seqs[old]
            notes = _without_settings(playing.to_json())
            mine = self.seqs.get(machine)
            # the slot's notes go only to an instrument with none of its own (one that has notes keeps them)
            if mine is None or not _has_notes(mine):
                mine = self._new_seq(machine, notes)
            mine.anchor = playing.anchor
            with self.lock:
                self.seqs[machine] = mine
        return set_slot(self, i, machine)

    cls.set_slot, cls._brick_notes = keeping, True


def one_press(knobgate):
    """A list setting (LFO destination, wave, a mode) waits for 5 knob clicks, and one d-pad press sends 4 (what a
    number takes per step), so the first press did nothing. Here a press is always one choice."""
    if getattr(knobgate, "_brick", False):
        return
    gate = knobgate.gate
    knobgate.gate = lambda key, delta, shift=False, clicks=None: gate(key, delta, shift, min(clicks or 4, 4))
    knobgate._brick = True


def _bring_out(inside, outside):
    """Moves what is in Console's exports folder to the one at the top of the card (the same disk: instant)."""
    if not os.path.isdir(inside):
        return
    for name in os.listdir(inside):
        src, to = os.path.join(inside, name), os.path.join(outside, name)
        os.makedirs(to, exist_ok=True)
        for f in os.listdir(src):
            os.replace(os.path.join(src, f), os.path.join(to, f))
        os.rmdir(src)


def exports_on_top(cls):
    """EXPORT SONG writes to the card's top folder, "exports", where it is easy to find from a computer."""
    if getattr(cls, "_brick_exports", False):
        return
    export = cls.export
    inside = os.path.join(sys.modules[cls.__module__].DATA, "exports")
    outside = os.environ.get("CONSOLE_EXPORTS", "/userdata/exports")

    def bring():
        try:
            _bring_out(inside, outside)
        except OSError as ex:                     # (they stay where Console put them)
            print("brick exports:", ex, flush=True)

    def brick_export(self):
        name = export(self)
        bring()
        return name

    cls.export, cls._brick_exports = brick_export, True
    bring()                                       # (the ones exported before this)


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
        was_list = False
        _menu[0] = m
        menu = sys.modules.get("menu")
        try:
            mixer_hears_all(T)
            remember(T)                                   # (before this press takes you anywhere)
            was_list = bool(T.inst_page and not T.drum_page and not T.seq_page)
            if isinstance(name, tuple) and name[0] == "BRICK":
                if name[1]["op"] == "name":
                    popups.name_press(m, name[1])
                elif name[1]["op"] == "slotrow":                  # the instrument boxes: up / down jumps a row
                    to = T.instp.row + 4 * int(name[1]["d"])
                    if T.inst_page and not T.instp.mode and 0 <= to < 8:
                        T.instp.row = to
                elif name[1]["op"] == "projset":                  # SETTINGS: left / right the value, up / down the row
                    if m.open and m.mode == "settings":
                        if name[1].get("x"):
                            if m.row < len(menu.SETTINGS) and menu.SETTINGS[m.row] not in ("UPDATE", "WIFI", "SCREEN"):
                                m.change(int(name[1]["x"]))
                        else:
                            m.editing, m.msg = False, ""
                            m.turn(-int(name[1]["y"]))
                        m.refresh()
                elif name[1]["op"] == "browse":
                    popups.browse_press(T, name[1])
                else:
                    pressed(T, name[1])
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
        try:
            recall(T, was_list)
        except Exception:                                 # noqa: BLE001
            print("brick nav:\n" + traceback.format_exc(), flush=True)

    cls.cc, g["handle"] = brick_cc, brick_handle
    try:
        import timeline                                   # (before lag and bounce: they wrap the tick it replaces)
        timeline.install()
    except Exception:                                     # noqa: BLE001
        print("brick timeline:\n" + traceback.format_exc(), flush=True)
    try:
        import lag
        lag.install()
    except Exception:                                     # noqa: BLE001
        print("brick lag:\n" + traceback.format_exc(), flush=True)
    try:
        import bounce
        bounce.install()
    except Exception:                                     # noqa: BLE001
        print("brick bounce:\n" + traceback.format_exc(), flush=True)
    pad = cls.pad

    def brick_pad(self, p, vel):
        """A synth's pads can't go below the first one. The viewer's buttons count from 16 scale notes under it
        (viewer.LOW), so they can go down as well as up."""
        e = self.T.engine
        if e and e.slot is not None and e.drums and e.is_synth(e.slots[e.slot]):
            p -= 16
        return pad(self, p, vel)

    cls.pad = brick_pad
    return True


def inputs(T):
    """What the inputs page shows: every track, mono or stereo, and what each side records. None when it isn't up."""
    if not _inputs[0] or section(T) != "tape" or T.focus.track is not None:
        return None
    e = T.engine
    rows = []
    for t in range(len(e.inputs)):
        src = e.source(t)
        sides = list(src) if isinstance(src, tuple) else [src]
        heard = bool(e.regions[t] or e.regions[t + len(e.inputs)])
        rows.append({"t": t, "stereo": t in e.stereo, "in": [e.channel_name(c) for c in sides], "audio": heard})
    return {"rows": rows}


def _choices(e, stereo):
    """What a side of a track can record. The Brick has no outside audio input, so those are left out."""
    import audio
    return [x for x in e.track_input_choices(stereo=stereo) if x is None or x < audio.EXT_IN]


def step_input(T, t, side, way):
    """The next / previous thing one side of track t records."""
    e = T.engine
    with e.lock:
        stereo = t in e.stereo
        choices, now = _choices(e, stereo), e.source(t)
        if not choices:
            return
        sides = list(now) if isinstance(now, tuple) else [now]
        side = min(side, len(sides) - 1)
        i = choices.index(sides[side]) if sides[side] in choices else 0
        sides[side] = choices[max(0, min(len(choices) - 1, i + way))]
        e.inputs[t] = sides if stereo else "mix" if sides[0] is None else sides[0]
        e.dirty.add(-1)


def set_mode(T, t):
    """Track t from mono to stereo, or back."""
    e = T.engine
    if not e.set_stereo(t, t not in e.stereo):
        return                                       # (not while recording)
    with e.lock:                                     # the outside input isn't there on a Brick: pick instruments
        choices = _choices(e, t in e.stereo)
        now = e.source(t)
        sides = list(now) if isinstance(now, tuple) else [now]
        if choices and any(c not in choices for c in sides):
            e.inputs[t] = choices[:2] if t in e.stereo else "mix" if choices[0] is None else choices[0]
        e.dirty.add(-1)


def arm(T):
    """L3: arm the picked track, or disarm it. With any armed only those record; with none, the picked one does."""
    if T.engine and not T.recording:
        T.key("ARM%d" % T.armed)
        T.engine.select_arms = not T.engine.arm_extra


def step_track(T, way):
    """Up / down on the tape: the track above / below."""
    if T.recording and not T.engine.arm_extra:
        return                                       # (the recording stays on the track it started on)
    n = max(1, min(8, T.armed + way))
    if n != T.armed:
        T.key("TRACK%d" % n)
