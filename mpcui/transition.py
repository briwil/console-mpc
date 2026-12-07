"""Moving between places: a cut scene (about half a second) on a map of Console, so you see where you went.

    the old page shrinks into its box on the map (MAKE / MIX / TAPE across, the pages of each going down),
    the white frame hops to the box you're going to, and that page grows out of it to fill the screen.
Any button, knob, pad or the wheel cuts it short. The stage bar (stagebar.py) and the side bars are drawn over it after.
Pages drawn as the scaled Move screen aren't native frames: coming back from one (a gap in the frames) just shows the page."""
import json
import os
import time

import numpy as np

SHRINK, LOOK, HOP, LAND, GROW = 0.1, 0.15, 0.15, 0.075, 0.1     # seconds, twice as fast as before: shrink, the map held, the hop, held on the new box, grow
DUR = SHRINK + LOOK + HOP + LAND + GROW
STAGES = ["MAKE", "MIX", "TAPE"]                               # the columns: B1, B2, B3
PAGES = {"MAKE": ["INSTRUMENTS", "SOUND", "SEQUENCER", "AUTOMATION", "PUNCH FX", "SONG"],         # B1, in the order it goes round
         "MIX": ["MIXER", "REVERB", "DELAY", "SONG INSERT 1", "SONG INSERT 2"],                       # B2
         "TAPE": ["TAPE"]}                                                                             # B3 (a zoomed track is still TAPE)
MIX_PAGES = {"mixer": 0, "reverb": 1, "delay": 2, "song1": 3, "song2": 4}
COL_X, COL_W = (34, 122, 210), 76
HEAD_Y, HEAD_H = 12, 16
CELL_Y, CELL_H, CELL_GAP = 32, 32, 2
OX = 24                                                # the side bars' width
STATE = {"key": None, "page": None, "at": 0.0, "from": None, "fromkey": None, "t0": 0.0}
_MAP = {"img": None}


def where(T):
    """(column, row) on the map: the stage (B1 / B2 / B3) and the page's place in that button's round."""
    import stagebar
    st = stagebar.stage(T)
    if st == "MAKE":
        if getattr(T, "song_page", False):
            return st, 5
        if getattr(T, "inst_page", False) and not getattr(T, "drum_page", False):
            return st, 0
        if getattr(T, "seq_page", False):
            ap = getattr(T, "auto_page", False)
            return st, 4 if ap == "punch" else 3 if ap else 2
        return st, 1
    if st == "MIX":
        return st, MIX_PAGES.get(getattr(T, "fx_page", None), 0)
    return st, 0


def cell(key):
    st, d = key
    i = STAGES.index(st) if st in STAGES else 0
    d = max(0, min(len(PAGES[STAGES[i]]) - 1, d))
    return COL_X[i], CELL_Y + d * (CELL_H + CELL_GAP), COL_W, CELL_H


def cancel():
    STATE["from"] = None


def _map(canvas):
    if _MAP["img"] is not None:
        return _MAP["img"]
    import colour
    import native
    import soundpage
    G = colour.GREENS
    keep, styled, ox = canvas.px.copy(), canvas.styled, canvas.ox
    canvas.clear(native.BG)
    canvas.ox = 0
    for i, st in enumerate(STAGES):
        x = COL_X[i]
        canvas.rect(x, HEAD_Y, COL_W, HEAD_H, (G[5], G[3], G[2])[i])
        canvas.text_px(x + (COL_W - soundpage.c_w(canvas, 8, st)) // 2, HEAD_Y + 13, st, native.BG, 8)
        for d, name in enumerate(PAGES[st]):
            cx, cy, cw, ch = cell((st, d))
            canvas.rect(cx, cy, cw, 1, G[2])
            canvas.rect(cx, cy + ch - 1, cw, 1, G[2])
            canvas.rect(cx, cy, 1, ch, G[2])
            canvas.rect(cx + cw - 1, cy, 1, ch, G[2])
            canvas.text_px(cx + (cw - soundpage.c_w(canvas, 8, name)) // 2, cy + ch // 2 + 4, name, G[4], 8)
    img = canvas.px.copy()
    canvas.px[:] = keep
    canvas.styled, canvas.ox = styled, ox
    _MAP["img"] = img
    return img


def _paste(px, img, x, y, w, h):
    """img scaled into the box (nearest pixel), clipped to the screen."""
    Hh, Ww = px.shape[0], px.shape[1]
    x, y, w, h = int(round(x)), int(round(y)), int(round(w)), int(round(h))
    if w < 2 or h < 2:
        return
    ys = np.arange(h) * img.shape[0] // h
    xs = np.arange(w) * img.shape[1] // w
    y0, y1, x0, x1 = max(0, y), min(Hh, y + h), max(0, x), min(Ww, x + w)
    if y1 <= y0 or x1 <= x0:
        return
    px[y0:y1, x0:x1] = img[ys[y0 - y:y1 - y]][:, xs[x0 - x:x1 - x]]


def _frame(px, x, y, w, h, c):
    x, y, w, h = int(round(x)), int(round(y)), int(round(w)), int(round(h))
    Hh, Ww = px.shape[0], px.shape[1]
    for k in (2, 4):                                           # a double frame, as the home view marks the picked one
        a, b, cc, dd = max(0, x - k), max(0, y - k), min(Ww, x + w + k), min(Hh, y + h + k)
        px[b, a:cc] = c
        px[dd - 1, a:cc] = c
        px[b:dd, a] = c
        px[b:dd, cc - 1] = c


def _light(px, r):
    """The box you came from, lit (its name stays readable)."""
    import colour
    x, y, w, h = r
    box = px[y + 1:y + h - 1, x + 1:x + w - 1]
    dark = (box.sum(axis=2) < 120)
    box[dark] = colour.GREENS[2]


def _ease(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def _lerp(a, b, t):
    return tuple(p + (q - p) * t for p, q in zip(a, b))


SAVE = os.path.join(os.environ.get("CONSOLE_HOME", "/data/UserData/console"), "animations.json")
OFF = {"on": False}                                              # SETTINGS > NO ANIM: ON = no cut scene between the stages


def load():
    try:
        OFF["on"] = bool(json.load(open(SAVE)).get("off", False))
    except (OSError, ValueError):
        pass


def save():
    try:
        json.dump({"off": OFF["on"]}, open(SAVE + ".tmp", "w"))
        os.replace(SAVE + ".tmp", SAVE)
    except OSError:
        pass


ROW = "NOANIM"


def install_menu(menu_mod):
    """A NO ANIM row in SETTINGS (before UPDATE): the wheel, the arrows or a push switch it. OFF (the usual): the cut scene plays."""
    if ROW in menu_mod.SETTINGS:
        return
    menu_mod.SETTINGS.insert(menu_mod.SETTINGS.index("UPDATE") if "UPDATE" in menu_mod.SETTINGS else len(menu_mod.SETTINGS), ROW)
    menu_mod.LABELS[ROW] = "NO ANIMATION"
    M = menu_mod.Menu
    o_change, o_text, o_key = M.change, M.setting_text, M.settings_key

    def flip():
        OFF["on"] = not OFF["on"]
        save()

    def change(self, delta, fine=False):
        if menu_mod.SETTINGS[self.row] == ROW:
            flip()
            self.msg = ""
            return
        o_change(self, delta, fine)

    def setting_text(self, what):
        if what == ROW:
            return "ON  (NO CUT SCENE BETWEEN MAKE, MIX AND TAPE)" if OFF["on"] else "OFF  (THE CUT SCENE PLAYS BETWEEN MAKE, MIX AND TAPE)"
        return o_text(self, what)

    def settings_key(self, name):
        if name in menu_mod.CONFIRM and menu_mod.SETTINGS[self.row] == ROW:
            flip()
            return
        o_key(self, name)

    M.change, M.setting_text, M.settings_key = change, setting_text, settings_key


def apply(canvas, T):
    """Called with the page just drawn (before the overlays). Draws the cut scene over it while one runs."""
    if T is None:
        return
    if OFF["on"]:
        STATE.update({"key": None, "page": None, "from": None})
        return
    now = time.monotonic()
    key = where(T)
    cur = canvas.px.copy()
    s = STATE
    if s["key"] is not None and key != s["key"] and s["page"] is not None and now - s["at"] < 0.3:
        s["from"], s["fromkey"], s["t0"] = s["page"], s["key"], now
    s["key"], s["page"], s["at"] = key, cur, now
    if s["from"] is None:
        return
    t = now - s["t0"]
    if t >= DUR:
        s["from"] = None
        return
    px = canvas.px
    Hh, Ww = px.shape[0], px.shape[1]
    full = (OX, 0, Ww - 2 * OX, Hh)
    old, new = s["from"][:, OX:Ww - OX], cur[:, OX:Ww - OX]
    a, b = cell(s["fromkey"]), cell(key)
    px[:] = _map(canvas)
    white = (255, 255, 255)
    if t < SHRINK:                                             # the old page shrinks into its box
        r = _lerp(full, a, _ease(t / SHRINK))
        _paste(px, old, *r)
        _frame(px, *r, white)
    elif t < SHRINK + LOOK + HOP + LAND:                       # the map held, the frame hops to where you're going, held there
        _light(px, a)
        _frame(px, *_lerp(a, b, _ease((t - SHRINK - LOOK) / HOP)), white)
    else:                                                      # and that page grows out of it
        r = _lerp(b, full, _ease((t - DUR + GROW) / GROW))
        _paste(px, new, *r)
        _frame(px, *r, white)


def install_board(MoveBoard):
    """Any control cuts the cut scene short (presses only: letting go of the button that moved you doesn't)."""
    o_cc, o_note, o_pad = MoveBoard.cc, MoveBoard.note, MoveBoard.pad

    def cc(self, num, val):
        if val and not 101 <= num <= 124:                      # (not the bridge's own messages, like the pads' mode after a page change)
            cancel()
        return o_cc(self, num, val)

    def note(self, num, val):
        if val:
            cancel()
        return o_note(self, num, val)

    def pad(self, p, vel):
        if vel:
            cancel()
        return o_pad(self, p, vel)
    MoveBoard.cc, MoveBoard.note, MoveBoard.pad = cc, note, pad
