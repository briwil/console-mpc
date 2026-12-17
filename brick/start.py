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


def _box_pictures():
    """The instrument boxes show the middle of each instrument's picture (the one you choose it by)."""
    while not hasattr(sys.modules.get("pages"), "instrument_image"):
        time.sleep(0.01)
    import colour
    import homeview
    pages = sys.modules["pages"]
    plain_draw = homeview.draw

    def draw(T, nat):
        plain_draw(T, nat)
        c, e = nat.canvas, T.engine
        bw, gap, h = 60, 8, 100                          # (homeview's own boxes)
        x0 = nat.OX + (nat.W - 2 * nat.OX - (4 * bw + 3 * gap)) // 2
        for i, mid in enumerate(e.slots[:8]):
            img = pages.instrument_image(mid) if mid else None
            if img is None:
                continue
            x, y = x0 + (i % 4) * (bw + gap), 16 if i < 4 else 126
            muted = i in e.slot_mutes
            body = homeview.BODY[i]
            body = colour.mix(body, (0, 0, 0), 0.55) if muted else body
            try:
                level = max(0.0, min(1.0, e.inst_levels[i]))
            except Exception:                            # noqa: BLE001
                level = 0.5
            full = y + h - int((h - 18) * level)         # where the lighter (volume) fill starts
            cut = img[:, (128 - bw) // 2:(128 + bw) // 2] != 0
            top = y + 20
            for row, lit in enumerate(cut):              # dark on the light fill, light above it
                c.px[top + row, x:x + bw][lit] = colour.band(body) if top + row >= full else homeview.WHITE
            if muted:
                c.rect(x, y + 27, bw, 12, colour.band(body))
                c.text_px(x + 5, y + 36, "MUTE", homeview.WHITE, 8, 0)
            elif e.playing:
                c.rect(x + bw - 11, y + 24, 6, 6, homeview.WHITE)

    homeview.draw = draw


def _update_item():
    """A fifth row in the project menu: UPDATE CONSOLE. Console saves and closes, run.sh updates and reopens it."""
    while not hasattr(sys.modules.get("menu"), "Menu"):
        time.sleep(0.01)
    menu = sys.modules["menu"]
    M, ask = menu.Menu, "PRESS AGAIN"
    choose, refresh = M.choose, M.refresh
    menu.ITEMS.append(("UPDATE", "menu_update"))

    def brick_choose(self):
        if menu.ITEMS[self.choice][0] != "UPDATE":
            return choose(self)
        if self.msg != ask:                          # (moving off the row clears this)
            self.say(ask)
            return
        open("/tmp/console-update-wanted", "w").close()
        self.restart = True                          # Console's own way out: it saves, then stops

    def brick_refresh(self):                         # (the Move's own screen knows only the four rows)
        row, extra, choice = None, menu.ITEMS.pop(), self.choice
        self.choice = min(choice, len(menu.ITEMS) - 1)
        try:
            return refresh(self)
        finally:
            self.choice = choice
            menu.ITEMS.append(extra)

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
app = os.path.join(os.environ.get("CONSOLE_HOME", "/userdata/console-brick"), "mpc", "mpc_app.py")
sys.argv = [app]
runpy.run_path(app, run_name="__main__")
