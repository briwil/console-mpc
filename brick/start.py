"""Starts Console on the Brick: leaves out the parts that are only for the MPC's hardware, and never compiles
anything on the device (the sound libraries come ready built), then runs mpc_app.py as usual."""
import os
import runpy
import subprocess
import sys
import threading
import time
import types

for name, call in (("speakerfix", "install"), ("powerkey", "install"), ("sf2link", "sync"), ("pilink", "install")):
    fake = types.ModuleType(name)                    # (MPC sound card, power button, SD card and Link through a Pi:
                                                     #  not the Brick's, which has Wi-Fi and runs Link itself)
    setattr(fake, call, lambda *a, **k: None)
    sys.modules[name] = fake

_Popen = subprocess.Popen


class _NoPrograms(_Popen):
    """Starting another program from inside Console hung the Brick, so none is started (nothing here needs one;
    Console's own code treats it as a missing program)."""

    def __init__(self, args, *a, **k):
        raise OSError("brick: starting programs is off")


subprocess.Popen = _NoPrograms
os.system = lambda command: 1
_start = threading.Thread.start
threading.Thread.start = lambda t: None if t.name == "drum builds" else _start(t)   # (the background compiling job)


def _tell_page():
    """Writes the name of the page that is up, so the viewer can give the d-pad the right job. Console names every
    frame "other" first and the real page a moment later, so the name is taken only when a frame is finished."""
    native = None
    while not hasattr(native, "install"):            # (the last thing native.py defines that is needed here)
        time.sleep(0.01)
        native = sys.modules.get("native")
    last = [None]

    def told(finish):
        def done(*a, **k):
            finish(*a, **k)
            if native.WIDE != last[0]:
                last[0] = native.WIDE
                with open("/tmp/console-wide.new", "w") as fh:
                    fh.write(str(native.WIDE))
                os.replace("/tmp/console-wide.new", "/tmp/console-wide")
        return done

    native.publish, native.remove = told(native.publish), told(native.remove)

    def hidden(draw):                                # the piano roll covers Console's own sequencer page, so
        def brick_draw(T):                           # that page isn't drawn while the roll is up
            if not os.path.exists("/tmp/console-seq.json"):
                draw(T)
        return brick_draw

    native.draw_seq, native.draw_synth_seq = hidden(native.draw_seq), hidden(native.draw_synth_seq)
    _top_bar()
    _update_item()
    import lists
    lists.install()
    _box_pictures()
    _mixer_knobs()
    _quick_undo()
    _no_old_automation()


def _no_old_automation():
    """Console's own (old) automation page is never drawn: the Brick's viewer draws the graph. Between two pages the viewer
    could still show Console's own picture for a moment, so that picture is left blank."""
    while not (hasattr(sys.modules.get("fxpages"), "draw_auto") and hasattr(sys.modules.get("pages"), "auto_page")):
        time.sleep(0.01)
    native = sys.modules.get("native")
    sys.modules["fxpages"].draw_auto = lambda T, nat: nat.canvas.clear((0, 0, 0))
    sys.modules["pages"].auto_page = lambda f, T: None


def _mixer_knobs():
    """On the MPC the mixer's first knobs only work with a pad held. The Brick has no pads: they always work."""
    while not hasattr(sys.modules.get("stepentry"), "mixer_pots"):
        time.sleep(0.01)
    sys.modules["stepentry"].mixer_pots = lambda T, num, val: False


def _quick_undo():
    """Every edit first keeps a copy of the pattern for undo. Copied Console's way that held everything up long
    enough on the Brick to make playback stutter; packing and unpacking it is several times quicker."""
    import pickle
    while not hasattr(sys.modules.get("sequencer"), "Sequencer"):
        time.sleep(0.01)
    seq = sys.modules["sequencer"]

    def snapshot(self):
        with self.lock:
            self.undo_stack.append((self.current, pickle.loads(pickle.dumps(self.pattern, -1))))
            del self.undo_stack[:-seq.UNDO_STEPS]

    seq.Sequencer.snapshot = snapshot


def _box_pictures():
    """The instrument boxes: black, a white outline, the name, and the middle of the instrument's picture (the one
    you choose it by) down the rest of the box."""
    while not hasattr(sys.modules.get("pages"), "instrument_image"):
        time.sleep(0.01)
    import numpy as np
    import homeview
    pages = sys.modules["pages"]
    plain_draw = homeview.draw
    bw, gap, h = 60, 8, 100                              # (homeview's own boxes)
    made = {}

    def cut(mid):
        """64 rows of the picture made 80 high (each dot 1.25 across and down), as greys 0..1."""
        if mid not in made:
            img = pages.instrument_image(mid)
            if img is not None:
                wide = 46                                # 46 of its dots fill the 58 inside the outline
                part = img[:, (128 - wide) // 2:(128 + wide) // 2].astype(np.float32)
                big = part.repeat(5, 0).repeat(5, 1)[:80 * 4, :(bw - 2) * 4]
                big = np.pad(big, ((0, 0), (0, (bw - 2) * 4 - big.shape[1])))
                img = big.reshape(80, 4, bw - 2, 4).mean((1, 3))
            made[mid] = img
        return made[mid]

    def draw(T, nat):
        plain_draw(T, nat)
        c, e = nat.canvas, T.engine
        names = {}
        try:
            import instpage
            names = dict(instpage.machines())
        except Exception:                                # noqa: BLE001
            pass
        x0 = nat.OX + (nat.W - 2 * nat.OX - (4 * bw + 3 * gap)) // 2
        for i, mid in enumerate(e.slots[:8]):
            if not mid:
                continue
            x, y = x0 + (i % 4) * (bw + gap), 16 if i < 4 else 126
            muted = i in e.slot_mutes
            c.rect(x, y, bw, h, (0, 0, 0))
            label = "%d %s" % (i + 1, str(names.get(mid, mid)).upper())
            while len(label) > 3 and nat.sp_width(c, label) > bw - 8:
                label = label[:-1]
            c.text_px(x + 5, y + 13, label, homeview.WHITE, 8, 0)
            img = cut(mid)
            if img is not None:
                shade = img * (0.35 if muted else 1.0) * 255
                c.px[y + 19:y + 99, x + 1:x + bw - 1] = shade[:, :, None]
            c.frame(x, y, bw, h, homeview.WHITE)
            if muted:
                c.rect(x + 1, y + 50, bw - 2, 12, (0, 0, 0))
                c.text_px(x + 5, y + 59, "MUTE", homeview.WHITE, 8, 0)
            elif e.playing:
                c.rect(x + bw - 9, y + 3, 5, 5, homeview.WHITE)

    homeview.draw = draw


def _update_item():
    """Two more rows in the project menu. EXPORT: stems and a mix, written to data/exports as WAV. UPDATE CONSOLE:
    Console saves and closes, run.sh updates and reopens it."""
    while not hasattr(sys.modules.get("menu"), "Menu"):
        time.sleep(0.01)
    menu = sys.modules["menu"]
    M, ask = menu.Menu, "PRESS AGAIN"
    choose, refresh = M.choose, M.refresh
    menu.ITEMS.extend((("EXPORT", "menu_export"), ("UPDATE", "menu_update")))

    def brick_choose(self):
        if menu.ITEMS[self.choice][0] == "EXPORT":
            if not self.engine:
                return self.say("EXPORTING NEEDS THE AUDIO ENGINE")
            self.close()
            return self.transport.export()
        if menu.ITEMS[self.choice][0] != "UPDATE":
            return choose(self)
        if self.msg != ask:                          # (moving off the row clears this)
            self.say(ask)
            return
        open("/tmp/console-update-wanted", "w").close()
        self.restart = True                          # Console's own way out: it saves, then stops

    def brick_refresh(self):                         # (the Move's own screen knows only the four rows)
        extra, choice = menu.ITEMS[4:], self.choice
        del menu.ITEMS[4:]
        self.choice = min(choice, len(menu.ITEMS) - 1)
        try:
            return refresh(self)
        finally:
            self.choice = choice
            menu.ITEMS.extend(extra)

    M.choose, M.refresh = brick_choose, brick_refresh


def _top_bar():
    """The words along the top, in the order L2 / R2 go through them."""
    import stagebar
    stage = stagebar.stage

    def brick_stage(T):
        if getattr(T, "song_page", False) and not getattr(T, "fx_page", None):
            return "SONG"
        now = stage(T)
        return "INSTR" if now == "MAKE" else now

    stagebar.STAGES, stagebar.stage = ("INSTR", "SONG", "MIX", "TAPE"), brick_stage

    def stages_only(canvas, T, W, OX, accent):       # just INSTR SONG MIX TAPE, the one you are in lit: no page name, no tape position, no messages
        import soundpage as sp
        if T is None:
            return
        canvas.ox = 0
        x0 = 6
        canvas.rect(x0 - 4, 0, W - 2 * x0 + 8, stagebar.H, stagebar.BG)
        now = stagebar.stage(T)
        x, font = x0, canvas.pxfont(8)
        for name in stagebar.STAGES:
            canvas.text_px(x, 7, name, stagebar.ON if name == now else stagebar.OFF, 8, 0)
            x += sp.text_width(font, name, 0) + 10

    stagebar.draw = stages_only

    import transition                                # the little map shown on the way between places: the same four

    def brick_where(T):
        st = brick_stage(T)
        if st == "INSTR":
            if getattr(T, "inst_page", False) and not getattr(T, "drum_page", False):
                return st, 0
            if getattr(T, "seq_page", False):
                a = getattr(T, "auto_page", False)
                return st, 4 if a == "punch" else 3 if a else 2
            return st, 1
        if st == "MIX":
            return st, transition.MIX_PAGES.get(getattr(T, "fx_page", None), 0)
        return st, 0

    pages = transition.PAGES
    transition.PAGES = {"INSTR": [p for p in pages["MAKE"] if p != "SONG"], "SONG": ["SONG"],
                        "MIX": pages["MIX"], "TAPE": pages["TAPE"]}
    transition.STAGES = list(stagebar.STAGES)
    transition.COL_X, transition.COL_W = (26, 94, 162, 230), 66
    transition.where = brick_where

    def brick_map(canvas):                           # (Console's own has colours for three columns only)
        if transition._MAP["img"] is not None:
            return transition._MAP["img"]
        import colour
        import native
        import soundpage
        G = colour.GREENS
        keep, styled, ox = canvas.px.copy(), canvas.styled, canvas.ox
        canvas.clear(native.BG)
        canvas.ox = 0
        w, hy, hh = transition.COL_W, transition.HEAD_Y, transition.HEAD_H
        for i, st in enumerate(transition.STAGES):
            x = transition.COL_X[i]
            canvas.rect(x, hy, w, hh, (G[5], G[3], G[2], G[4])[i])
            canvas.text_px(x + (w - soundpage.c_w(canvas, 8, st)) // 2, hy + 13, st, native.BG, 8)
            for d, name in enumerate(transition.PAGES[st]):
                cx, cy, cw, ch = transition.cell((st, d))
                for edge in ((cx, cy, cw, 1), (cx, cy + ch - 1, cw, 1), (cx, cy, 1, ch), (cx + cw - 1, cy, 1, ch)):
                    canvas.rect(*edge, G[2])
                canvas.text_px(cx + (cw - soundpage.c_w(canvas, 8, name)) // 2, cy + ch // 2 + 4, name, G[4], 8)
        img = canvas.px.copy()
        canvas.px[:] = keep
        canvas.styled, canvas.ox = styled, ox
        transition._MAP["img"] = img
        return img

    transition._map = brick_map


threading.Thread(target=_tell_page, daemon=True).start()
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import roll                                          # noqa: E402  (the piano roll's side inside Console)

threading.Thread(target=roll.run, daemon=True).start()
HOME = os.environ.get("CONSOLE_HOME", "/userdata/console-brick")


def _simian_names():
    """SIMIAN's sixteen pads, in the order they play. Console takes the names from its list of ten drums, which put
    them on the wrong pads (LO TOM played the clap, MID TOM the closed hat)."""
    where = os.path.join(HOME, "pi-app", "schwung")
    try:
        sys.path.append(where)
        import catalog
        catalog.BY_ID["simian"]["pads"] = ["Kick", "Rim", "Snare", "Snare 2", "Clap", "Lo Tom", "HH Cl", "HH Cl 2",
                                           "Hi Tom", "Lo Tom 2", "HH Open", "Mid Tom", "Hi Tom 2", "Cymbal",
                                           "Cymbal 2", "Mid Tom2"]
    except (ImportError, KeyError) as ex:
        print("brick: SIMIAN's names left as they were:", ex, flush=True)


_simian_names()
# where the Brick keeps samples (Console's own places are the Move's): /userdata/console-samples, and the music share
os.environ.setdefault("CONSOLE_SAMPLES", "/userdata/console-samples:/userdata/music")
try:                                          # folders picked when a project's samples were missing
    with open(os.path.join(os.environ.get("CONSOLE_DATA", "/userdata/console-brick/data"), "sample-folders.txt")) as fh:
        os.environ["CONSOLE_SAMPLES"] += "".join(":" + line.strip() for line in fh if line.strip())
except OSError:
    pass
try:
    os.makedirs("/userdata/console-samples", exist_ok=True)
except OSError:
    pass
app = os.path.join(HOME, "mpc", "mpc_app.py")
sys.argv = [app]
runpy.run_path(app, run_name="__main__")
