"""Moving between pages: the new page slides in (about 0.15 s), so you see where you went.

    another stage (MAKE -> MIX -> TAPE: B1 / B2 / B3)   sideways: forward from the right, back from the left
    deeper in a stage (instruments -> sound -> sequencer, mixer -> send FX, tape -> zoomed track / song)   up; back down
The stage bar (stagebar.py) is drawn over it after, so it stays still; the side bars too. Pages drawn as the scaled Move
screen aren't native frames: coming back from one (a gap in the frames) just shows the page, no slide."""
import time

DUR = 0.15
STATE = {"key": None, "page": None, "at": 0.0, "from": None, "t0": 0.0, "dir": None}
ORDER = {"MAKE": 0, "MIX": 1, "TAPE": 2}


def where(T):
    import stagebar
    st = stagebar.stage(T)
    if st == "MAKE":
        depth = 0 if getattr(T, "inst_page", False) else 2 if getattr(T, "seq_page", False) else 1
    elif st == "MIX":
        depth = 0 if getattr(T, "fx_page", None) in ("mixer", None) else 1
    else:
        focus = getattr(getattr(T, "focus", None), "track", None)
        depth = 1 if (focus is not None or getattr(T, "song_page", False)) else 0
    return st, depth


def apply(canvas, T):
    """Called with the page just drawn (before the overlays). Changes canvas.px while a slide runs."""
    if T is None:
        return
    now = time.monotonic()
    key = where(T)
    cur = canvas.px.copy()
    s = STATE
    if s["key"] is not None and key != s["key"] and s["page"] is not None and now - s["at"] < 0.3:
        (a, da), (b, db) = s["key"], key
        if a != b:
            s["dir"] = "left" if ORDER[b] > ORDER[a] else "right"
        else:
            s["dir"] = "up" if db > da else "down"
        s["from"], s["t0"] = s["page"], now
    s["key"], s["page"], s["at"] = key, cur, now
    if s["from"] is None:
        return
    t = (now - s["t0"]) / DUR
    if t >= 1.0:
        s["from"] = None
        return
    e = 1.0 - (1.0 - max(0.0, t)) ** 3
    old, px = s["from"], canvas.px
    Hh, Ww = px.shape[0], px.shape[1]
    if s["dir"] in ("left", "right"):
        n = int(round(Ww * e))
        if s["dir"] == "left":                                         # the new page comes in from the right
            px[:, :Ww - n] = old[:, n:]
            px[:, Ww - n:] = cur[:, :n]
        else:
            px[:, n:] = old[:, :Ww - n]
            px[:, :n] = cur[:, Ww - n:]
    else:
        n = int(round(Hh * e))
        if s["dir"] == "up":                                           # deeper: the new page comes up from below
            px[:Hh - n] = old[n:]
            px[Hh - n:] = cur[:n]
        else:
            px[n:] = old[:Hh - n]
            px[:n] = cur[Hh - n:]
