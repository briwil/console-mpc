"""The instrument's sound page, designed by the author: the page line and the instrument's name in big pixel letters, a green
rounded frame under them, and the eight settings in two rows. The setting being touched / turned grows (label 24 px, value up
to 64 px) while the others turn dark and slide out of its way; when it is let go everything eases back.

Everything moves: each setting keeps its own position, text sizes and colour and, every frame, eases toward where it should be
now (exponentially, about a fifth of a second). Silkscreen is only sharp at whole multiples of 8 px, so the sizes step through
8 / 16 / 24 / ... as they grow and shrink (a quick pop-zoom, not a soft smooth one)."""
import os
import math
import time

import numpy as np

import colour

W, H = 320, 240
DARK = colour.DARK_TEXT
WHITE = (255, 255, 255)

# ---- the layout (320 x 240 pixels, taken from the design's SVG) ----
COLS = [46.5, 92.0, 137.5, 183.0]            # the centres of the four columns
LABEL_BASE = [162.5, 205.5]                  # label baselines of the two rows
VALUE_MID = [180.0, 222.5]                   # the line through the middle of a 24 px value in each row
BIG_LABEL = 24                               # the label of the setting being turned
BIG_VALUE = 64                               # ... and its value (the largest that fits)
BIG_MID = [188.5 - 20.0, 230.0 - 20.0]       # the line through the middle of the big value
BIG_LABEL_UP = 57.5                          # the big label's baseline is this far above the big value's baseline
BIG_SHIFT = 26.5                             # the big setting sits this far right of its column
NEAR = 5.0                                   # the settings left of the big one slide this far left
SAME_ROW = 49.0                              # the ones right of it in its row make room
OTHER_ROW = 89.4                             # ... and in the row above it (it reaches up into that row)
TAU = 0.06                                   # seconds: how quickly things ease
TAU_BACK = 0.035                             # ... and how quickly they go back when nothing is being turned any more
LAST = {"key": None, "t": 0.0, "state": None}

_bands = {}


def _band_stroke(mask, y, xend, r, w):
    yy, xx = np.mgrid[0:H, 0:W]
    yy, xx = yy + 0.5, xx + 0.5
    cy = y + r
    d = np.sqrt((xx - xend) ** 2 + (yy - cy) ** 2)
    mask |= (abs(yy - y) <= w / 2) & (xx <= xend)                      # the run from the left edge
    mask |= (abs(d - r) <= w / 2) & (xx >= xend) & (yy <= cy)           # the rounded corner
    mask |= (abs(xx - (xend + r)) <= w / 2) & (yy >= cy)                # and down the right side


def bands(dy=0):
    """The two green bands as a picture (built once per offset): the lighter one outside, the darker one inside. dy: moved down."""
    img = _bands.get(dy)
    if img is None:
        img = np.zeros((H, W, 3), np.uint8)
        outer = np.zeros((H, W), bool)
        inner = np.zeros((H, W), bool)
        _band_stroke(outer, 72.4 + dy, 248.6, 59.5, 10.5)
        _band_stroke(inner, 85.4 + dy, 248.7, 46.4, 10.5)
        img[outer] = colour.GREENS[3]
        img[inner] = colour.GREENS[2]
        _bands[dy] = img
    return img


def targets(n, active, texts):
    """Where each of the settings (0..n-1) should be: {cx, lb (label baseline), vm (middle of the value), ls, vs, t (0 dark .. 1 white)}.
    texts[i] = (label, value). active = the index of the one being turned, or None."""
    out = []
    ra, ca = (active // 4, active % 4) if active is not None else (None, None)
    for i in range(n):
        r, c = i // 4, i % 4
        cx = COLS[c]
        if active is None:
            out.append(dict(cx=cx, lb=LABEL_BASE[r], vm=VALUE_MID[r], ls=8, vs=24, t=1.0))
        elif i == active:
            out.append(dict(cx=COLS[c] + BIG_SHIFT, lb=BIG_MID[r] + 20.0 - BIG_LABEL_UP, vm=BIG_MID[r], ls=BIG_LABEL, vs=BIG_VALUE, t=1.0))
        else:
            if c < ca:
                cx -= NEAR
            elif r == ra and c > ca:
                cx += SAME_ROW
            elif r != ra and ra == 1 and c >= ca:
                cx += OTHER_ROW
            out.append(dict(cx=cx, lb=LABEL_BASE[r], vm=VALUE_MID[r], ls=8, vs=24, t=0.0))
    return out


def step(state, goal, dt, snap=False, back=False):
    """Eases the settings' current values (state) toward the targets (goal)."""
    k = 1.0 if snap else 1.0 - math.exp(-dt / (TAU_BACK if back else TAU))
    for s, g in zip(state, goal):
        for key in ("cx", "lb", "vm", "ls", "vs", "t"):
            s[key] = g[key] if snap or key not in s else s[key] + (g[key] - s[key]) * k


def fit_size(font_of, text, sizes, width, trk):
    """The largest of the sizes whose text fits in width pixels."""
    for px in sizes:
        if text_width(font_of(px), text, trk(px)) <= width:
            return px
    return sizes[-1]


PLAYS = {"s": 16.0, "t": 0.0}
_widths = {}


def text_width(font, s, track):
    """How wide a word is (kept: the same words are measured many times a frame, and every letter is a call into PIL)."""
    key = (id(font), s, track)
    w = _widths.get(key)
    if w is None:
        if len(_widths) > 4000:
            _widths.clear()
        w = _widths[key] = int(sum(font.getlength(ch) for ch in s) + track * max(0, len(s) - 1) + 0.5)
    return w


def title_line(c, title, y=45, fit=None):
    """The page's name as large as fits (48 px, then 32, 24, 16), its capitals centred on y.
    fit: the longest text it can become, so the size stays put while the text changes."""
    for px, tr in ((48, -6), (32, -4), (24, -3), (16, -2)):
        if text_width(c.pxfont(px), fit or title, tr) <= W - 6 or px == 16:
            cap = c.pxfont(px).cap_h
            c.text_px(3, y + cap // 2, title, WHITE, px, tr)
            return


def by_pad_rows(items, active):
    """The first four settings go in the bottom row on screen and the next four in the top row, as the pads sit on the MPC (pads 1-4 are
    the bottom row of pads). Returns the 8 places (empty ones blank) and where `active` went."""
    out = [("", "", 0.0)] * 8
    for i, it in enumerate(items[:8]):
        out[i + 4 if i < 4 else i - 4] = it
    if active is not None:
        active = active + 4 if active < 4 else active - 4
    return out, active


BOX_W, BOX_UP, BOX_DOWN = 44, 9.0, 11.0      # a setting's box: its width, and how far it reaches above the label's baseline / below the value's middle
BOX_DIM, BOX_LIT = (30, 30, 30), (120, 120, 120)


def _box(c, s, col_of):
    """A thin grey outline with rounded corners round a setting (c: the canvas; s: its eased place; col_of: 0 dark .. 1 lit)."""
    x = int(round(s["cx"] - BOX_W / 2.0))
    y = int(round(s["lb"] - BOX_UP))
    h = int(round(s["vm"] + BOX_DOWN)) - y
    col = colour.mix(BOX_DIM, BOX_LIT, col_of)
    c.rect(x + 1, y, BOX_W - 2, 1, col)
    c.rect(x + 1, y + h - 1, BOX_W - 2, 1, col)
    c.rect(x, y + 1, 1, h - 2, col)
    c.rect(x + BOX_W - 1, y + 1, 1, h - 2, col)


def grid(nat, key, top, title, items, active, now, message=None, head=None, band_dy=0, under=None, plain=False):
    """One page in this style. items = [(label, value, idle)] for up to 8 settings (two rows of four); idle = how bright (0..1) a
    setting is while none is being turned. active = the index being turned / touched, or None. key: a change of it (another page,
    another instrument) snaps everything to its place instead of easing."""
    c = nat.canvas
    c.clear((0, 0, 0))
    c.px[:] = 0 if plain else bands(band_dy)                        # (plain: no green bands, CATCH draws its own picture there)
    n = len(items)
    if head is not None:
        head(c)
    else:
        colr = WHITE
        if message:
            top, colr = message[:24], nat.ACC
        c.text_px(6, 19, top, colr, 16, -1)
        title_line(c, title)
    if under is not None:
        under(c)                                                    # (behind the settings' text)
    texts = [(str(a).upper(), str(b).upper()) for a, b, _i in items]
    goal = targets(n, active, texts)
    for g, (_a, _b, idle) in zip(goal, items):
        if active is None:
            g["t"] = idle
    snap = LAST["key"] != key or now - LAST["t"] > 0.4 or LAST["state"] is None or len(LAST["state"]) != n
    if snap:
        LAST["state"] = [dict() for _ in range(n)]
    dt = min(0.12, max(0.0, now - LAST["t"])) if not snap else 0.0
    step(LAST["state"], goal, dt, snap, active is None)
    LAST["key"], LAST["t"] = key, now
    order = sorted(range(n), key=lambda i: i == active)             # the big one last, so nothing runs over it
    for i in order:
        s, (label, value) = LAST["state"][i], texts[i]
        col = colour.mix(DARK, WHITE, max(0.0, min(1.0, s["t"])))
        room = 90 if active == i else BOX_W - 2
        if active != i and label.strip():
            _box(c, s, col_of=max(0.0, min(1.0, s["t"])))      # (a thin grey box round each setting, fading with it)
        ls = fit_size(c.pxfont, label, [px for px in (24, 16, 8) if px <= max(8, int(round(s["ls"] / 8.0)) * 8)], room, lambda px: 0)
        if text_width(c.pxfont(ls), label, 0) > room:
            label = label[:max(2, room // 6)]
        sizes = [px for px in (64, 48, 40, 32, 24, 16, 8) if px <= max(8, int(round(s["vs"] / 8.0)) * 8)]
        vs = fit_size(c.pxfont, value, sizes, room, lambda px: -px // 8)
        c.text_px(int(round(s["cx"] - text_width(c.pxfont(ls), label, 0) / 2.0)), int(round(s["lb"])), label, col, ls, 0)
        vtr = -(vs // 8)
        c.text_px(int(round(s["cx"] - text_width(c.pxfont(vs), value, vtr) / 2.0)), int(round(s["vm"] + 0.3125 * vs)), value, col, vs, vtr)


WAVE = {}                                                           # sample path -> the drawn shape (a boolean picture), or None while it is being read
WAVE_X0, WAVE_Y0, WAVE_W, WAVE_H = 8, 104, 276, 84                  # the big black place on a one-sample instrument's first page


def _wave_mask(path, W=WAVE_W, H=WAVE_H):
    """The sample's waveform as a H x W boolean picture (None: can't be read, or not ready yet: it is read in the background)."""
    key = path if (W, H) == (WAVE_W, WAVE_H) else (path, W, H)
    if key in WAVE:
        return WAVE[key]
    WAVE[key] = None

    def work():
        try:
            import sampler
            x = sampler.read_wav(path)
            if x is None or not len(x):
                print("wave: could not read", path)
                return
            if len(x) < W:
                x = np.pad(x, (0, W - len(x)))
            x = x[:len(x) // W * W].reshape(W, -1)
            hi, lo = x.max(axis=1), x.min(axis=1)
            peak = max(1e-6, float(max(abs(hi).max(), abs(lo).max())))
            half = H / 2.0 - 1
            mid = H / 2.0
            top = np.clip(np.round(mid - hi / peak * half), 0, H - 1).astype(int)
            bot = np.clip(np.round(mid - lo / peak * half), 0, H - 1).astype(int)
            rows = np.arange(H)[:, None]
            WAVE[key] = (rows >= np.minimum(top, bot - 0)[None, :]) & (rows <= np.maximum(bot, top + 1)[None, :])
        except Exception:                                           # noqa: BLE001
            import traceback
            print("wave: could not draw %s:" % path, traceback.format_exc())
            WAVE[key] = None
    import threading
    threading.Thread(target=work, daemon=True).start()
    return None


SEEN = {}
SMALL = (14, 100, 248, 40)                                          # the Sampler's small waveform: x, y, width, height (above the settings, clear of the frame)


def _small_wave(d, voice):
    """A drawing function for the Sampler drum's waveform (small, above the settings), or None."""
    try:
        path = d.wave_path(voice)
        x0, y0, w, h = SMALL
        m = _wave_mask(path, w, h) if path else None
        if SEEN.get(voice) != (path, m is not None):
            SEEN[voice] = (path, m is not None)
            print("wave: drum %d  file %s  picture %s" % (voice + 1, path, "ready" if m is not None else "not yet"))
    except Exception:                                               # noqa: BLE001
        import traceback
        print("wave:", traceback.format_exc())
        return None
    if m is None:
        return None

    def under(c):
        c.px[y0:y0 + h, x0:x0 + w][m] = colour.GREENS[3]
    return under


TRIM_BOX = (WAVE_X0, 100, WAVE_W, WAVE_H)                           # the Sampler's TRIM page: the sample, with the IN and OUT lines (behind the knobs)


def _trim_view(d, voice, params, active):
    """A drawing function for the Sampler's TRIM page (samplerx.py: ATTACK, IN, OUT, NORMALIZE): the sample's waveform, the part that plays
    bright, the IN and OUT lines (the one being turned is thick). None when the drum has no sample (or it can't be read yet)."""
    try:
        path = d.wave_path(voice)
        x0, y0, w, h = TRIM_BOX
        m = _wave_mask(path) if path else None
        a, b = int(d.get_param(params[1])), int(d.get_param(params[2]))
    except Exception:                                               # noqa: BLE001
        return None
    if m is None:
        return None
    lo = int(round(a / 127.0 * (w - 1)))
    hi = w - 1 if b >= 127 else int(round(b / 127.0 * (w - 1)))
    if hi - lo < 2:
        lo, hi = 0, w - 1                                           # (IN after OUT: the whole sample plays, as the Sampler has it)

    def under(c):
        cols = np.arange(w)
        inside = ((cols >= lo) & (cols <= hi))[None, :]
        area = c.px[y0:y0 + h, x0:x0 + w]
        area[m & ~inside] = colour.GREENS[1]
        area[m & inside] = colour.GREENS[4]
        for k, x in ((1, lo), (2, hi)):                             # (k: the knob / setting's place on the page)
            thick = 2 if active == k else 0
            area[:, max(0, x - thick // 2):x + 1 + thick // 2 + (thick % 2)] = WHITE
    return under


CATCH_BOX = (8, 70, 276, 76)                                        # CATCH: the pad's take, its trim and its envelope (above the settings)


ZOOM = 8                                                            # CATCH: while START or END turns, the box shows an eighth of the take around it


def _catch_view(d, voice, focus=None):
    """A drawing function for CATCH's pad: the waveform with the trimmed part bright, the start and end marked, and the envelope
    (attack, and the release the gate / loop modes fade out with) as a line over it. None for a pad that has nothing."""
    try:
        v = d.pad_view(voice)
    except Exception:                                               # noqa: BLE001
        return None
    x0, y0, w, h = CATCH_BOX

    def under(c):
        if v is None:
            c.text_px(x0 + 2, y0 + 44, "EMPTY: HOLD THE PAD", colour.mix(DARK, WHITE, 0.6), 16, 0)
            return
        if "rec" in v:
            c.text_px(x0 + 2, y0 + 44, "RECORDING  %.1f S" % v["rec"], colour.GREENS[4], 24, 0)
            return
        peaks = np.asarray(v["peaks"], dtype=float)
        big = max(float(peaks.max()), 0.02)
        if focus in ("start", "end") and _catch_zoom(c, d, voice, v, focus, big):
            return
        p = np.interp(np.linspace(0, len(peaks) - 1, w), np.arange(len(peaks)), peaks) / big
        half = h / 2.0 - 2
        amp = np.maximum(1, np.round(p * half)).astype(int)
        rows = np.arange(h)[:, None]
        mask = np.abs(rows - h / 2.0 + 0.5) <= amp[None, :]
        s0 = min(w - 3, int(round(v["start"] * (w - 1))))                # (START right at the end: still two columns, inside the box)
        s1 = min(w - 1, max(s0 + 2, int(round(v["end"] * (w - 1)))))
        cols = np.arange(w)
        inside = ((cols >= s0) & (cols <= s1))[None, :]
        area = c.px[y0:y0 + h, x0:x0 + w]
        area[mask & ~inside] = colour.GREENS[1]
        area[mask & inside] = colour.GREENS[4]
        for x in (s0, min(w - 1, s1)):                              # the trim marks
            area[:, x] = WHITE
        n = s1 - s0 + 1
        dur = max(0.01, (v["end"] - v["start"]) * v["secs"])
        t = np.linspace(0.0, dur, n)
        env = np.minimum(1.0, t / max(0.002, v["attack"]))
        env = np.minimum(env, np.clip((dur - t) / (max(0.005, v["release"]) if v["mode"] else 0.01), 0.0, 1.0))
        ys = np.clip(np.round((1.0 - env) * (h - 3)), 0, h - 1).astype(int) + 1
        prev = ys[0]
        for i in range(n):
            lo, hi = sorted((prev, ys[i]))
            area[lo:hi + 1, s0 + i] = (255, 200, 60)
            prev = ys[i]
    return under


CATCH_HEAD = {"t": 0.0, "g": [0.0, 0.0]}                           # INPUT / BACKING: how far each has grown (pads 15 / 16 in KNOB FX)
CATCH_CELLS = (196.0, 254.0)                                         # their centres, side by side in the top right
CATCH_BIG_X = 220.0                                                  # ... and the centre of the one that is being turned, grown


def _catch_head(d, T, nat, now, top, title, msg):
    """CATCH's top: the pad's name on the left, INPUT and BACKING (pads 15 and 16 in KNOB FX) at the top right."""
    names = []
    for key in ("input", "backing"):
        i = d.index.get(key)
        if i is not None:
            names.append((key, d.label(i), d.value_text(i)))
    live = {}
    for k in (0, 1):
        t = max(getattr(T, "catch_touch_t", {}).get(k, 0.0), getattr(T, "catch_edit_t", {}).get(k, 0.0))
        live[k] = bool(getattr(T, "catch_touch", {}).get(k)) or nat.recent(t, now)

    def head(c):
        if msg:
            c.text_px(6, 19, msg[:16], nat.ACC, 16, -1)
        for px, tr in ((48, -6), (32, -4), (24, -3), (16, -2)):
            if text_width(c.pxfont(px), title, tr) <= 150 or px == 16:
                c.text_px(3, 45 + c.pxfont(px).cap_h // 2, title, WHITE, px, tr)
                break
        dt = min(0.12, max(0.0, now - CATCH_HEAD["t"]))
        CATCH_HEAD["t"] = now
        g = CATCH_HEAD["g"]
        for k in (0, 1):                                            # eased 0 (small, side by side) .. 1 (big), as the other settings grow
            goal = 1.0 if live.get(k) else 0.0
            g[k] += (goal - g[k]) * (1.0 - math.exp(-dt / (TAU if goal else TAU_BACK)))
        big = 0 if g[0] >= g[1] else 1
        for k, (_key, label, value) in enumerate(names):
            label, value = str(label).upper(), str(value).upper()
            other = g[1 - k] if len(names) > 1 else 0.0
            if k != big and other > 0.5:
                continue                                            # (the other one has grown over this corner)
            e = g[k]
            cx = CATCH_CELLS[k] + (CATCH_BIG_X - CATCH_CELLS[k]) * e
            ls = 16 if e >= 0.5 else 8
            vs = fit_size(c.pxfont, value, [px for px in (24, 16, 8) if px <= 8 + 16 * e + 0.01], 132, lambda px: 0)
            col = colour.mix(colour.mix(DARK, WHITE, 0.6), WHITE, max(e, 0.0)) if e < 0.99 else WHITE
            lb = 12 + 6 * e
            vb = lb + 6 + vs
            c.text_px(int(round(cx - text_width(c.pxfont(ls), label, 0) / 2.0)), int(round(lb)), label, colour.mix(DARK, WHITE, 0.6), ls, 0)
            c.text_px(int(round(cx - text_width(c.pxfont(vs), value, 0) / 2.0)), int(round(vb)), value, col, vs, 0)
    return head


def _catch_zoom(c, d, voice, v, focus, big):
    """The take around START (or END) while it is turned: ZOOM times closer, the trimmed part bright, the marks white.
    False if it can't be drawn (then the whole take is drawn as usual)."""
    x0, y0, w, h = CATCH_BOX
    span = 1.0 / ZOOM
    at = v[focus]
    f0 = max(0.0, min(1.0 - span, at - span / 2))
    try:
        z = d.zoom(voice, f0, f0 + span)
    except Exception:                                               # noqa: BLE001
        return False
    if not z:
        return False
    p = np.interp(np.linspace(0, len(z) - 1, w), np.arange(len(z)), np.asarray(z, dtype=float)) / big
    half = h / 2.0 - 2
    amp = np.maximum(1, np.round(np.minimum(p, 1.0) * half)).astype(int)
    rows = np.arange(h)[:, None]
    mask = np.abs(rows - h / 2.0 + 0.5) <= amp[None, :]
    frac = f0 + np.arange(w) / float(w - 1) * span                  # each column's place in the take
    inside = ((frac >= v["start"]) & (frac <= v["end"]))[None, :]
    area = c.px[y0:y0 + h, x0:x0 + w]
    area[mask & ~inside] = colour.GREENS[1]
    area[mask & inside] = colour.GREENS[4]
    for f in (v["start"], v["end"]):                                # the marks that are in view
        if f0 <= f <= f0 + span:
            area[:, int(round((f - f0) / span * (w - 1)))] = WHITE
    c.text_px(x0 + 3, y0 + 10, "X%d" % ZOOM, colour.mix(DARK, WHITE, 0.6), 8, 0)
    return True


SCULPT_HIST = {"id": None, "lanes": [[] for _ in range(4)]}         # the modulators' recent values, for their lines


def _sculpt_view(d, T, nat, now, page_name, vname, msg):
    """SCULPT's look (as in its sketches): the big name on the left, SOURCE and MODE small at the top right, and a picture above
    the settings: the source with the grains (SAMPLE), the filter's shape (FILTER), the reverb's tail (SPACE), the modulators' lines (MOD)."""
    src = d.text("source")
    page = str(page_name).upper()
    if page == "SAMPLE":
        title = {"RECORD": "RECORD", "LIVE": "LIVE IN", "CATCH": "CATCH %s" % d.text("catchpad")}.get(src, vname)
    else:
        title = page
    corner = (("SOURCE", src), ("MODE", d.text("mode")))
    x0, y0, w, h = CATCH_BOX
    mods = d.mods()
    if SCULPT_HIST["id"] != id(d):
        SCULPT_HIST["id"], SCULPT_HIST["lanes"] = id(d), [[] for _ in range(4)]
    for k in range(4):
        lane = SCULPT_HIST["lanes"][k]
        lane.append(mods[k] if k < len(mods) else 0.0)
        del lane[:-w]

    def head(c):
        if msg:
            c.text_px(6, 19, msg[:16], nat.ACC, 16, -1)
        for px, tr in ((48, -6), (32, -4), (24, -3), (16, -2)):
            if text_width(c.pxfont(px), title, tr) <= 150 or px == 16:
                c.text_px(3, 45 + c.pxfont(px).cap_h // 2, title, WHITE, px, tr)
                break
        for k, (lab, val) in enumerate(corner):
            cx = CATCH_CELLS[k]
            c.text_px(int(cx - text_width(c.pxfont(8), lab, 0) / 2), 12, lab, colour.mix(DARK, WHITE, 0.6), 8, 0)
            c.text_px(int(cx - text_width(c.pxfont(8), val, 0) / 2), 26, val, WHITE, 8, 0)

    def label(c, text, y=10):
        c.text_px(x0 + 3, y0 + y, text, colour.mix(DARK, WHITE, 0.6), 8, 0)

    def under(c):
        area = c.px[y0:y0 + h, x0:x0 + w]
        rows = np.arange(h)[:, None]
        if page == "SAMPLE":
            peaks = d.wave()
            if src == "LIVE":
                label(c, "THE INPUT, AS IT COMES IN")
                lane = SCULPT_HIST["lanes"][0]
            if not peaks:
                if src != "LIVE":
                    label(c, {"RECORD": "HOLD A PAD TO RECORD", "CATCH": "NOTHING ON THAT CATCH PAD"}.get(src, "PUSH THE WHEEL: PICK A SAMPLE"), 44)
                return
            p = np.interp(np.linspace(0, len(peaks) - 1, w), np.arange(len(peaks)), np.asarray(peaks, float))
            p = p / max(float(p.max()), 0.02)
            amp = np.maximum(1, np.round(p * (h / 2.0 - 2))).astype(int)
            mask = np.abs(rows - h / 2.0 + 0.5) <= amp[None, :]
            area[mask] = colour.GREENS[2]
            pos, size = d.value("position"), d.value("size")
            cx = int(round(pos * (w - 1)))
            half = max(2, int(size * w * 0.25))
            cols = np.zeros(w, bool)
            cols[max(0, cx - half):min(w, cx + half)] = True        # where the grains come from: brighter
            area[mask & cols[None, :]] = colour.GREENS[5]
            area[:, cx] = WHITE
            label(c, "GRAINS")
        elif page == "FILTER":
            x = np.linspace(0.0, 1.0, w)
            cut, res = d.value("cutoff"), d.value("reso")
            if d.value("tuned"):
                resp = np.zeros(w)
                for hn in range(1, 5):                                  # the resonators: a note's harmonics (C3 on a log scale)
                    f = 0.35 + np.log2(hn) * 0.1
                    resp += (0.25 + cut * 0.75) ** (hn - 1) * np.exp(-((x - f) / (0.004 + 0.02 * (1 - res))) ** 2)
                label(c, "TUNED TO THE NOTE")
            else:
                t = int(d.value("ftype"))
                dist = (x - cut) / 0.08
                peak = res * np.exp(-dist ** 2)
                base = 1.0 / (1.0 + np.exp(dist * 1.5))
                resp = {0: base, 1: np.exp(-(dist / 1.5) ** 2), 2: 1.0 - base}.get(t, base) * 0.6 + peak * 0.5
            resp = np.clip(resp, 0, 1)
            ys = (h - 3 - np.round(resp * (h - 6))).astype(int)
            for i in range(w):
                area[ys[i]:h, i] = colour.GREENS[1]
                area[ys[i], i] = (255, 200, 60)
        elif page == "SPACE":
            amt, dec = d.value("reverb"), d.value("decay")
            xs = np.arange(0, w, 2)
            env = np.exp(-xs / (20.0 + dec * 160.0))
            rng = np.random.default_rng(5)
            for k, i in enumerate(xs):
                a = int(env[k] * (h / 2 - 4) * (0.6 + 0.4 * rng.random()) * (0.3 + 0.7 * amt))
                area[h // 2 - a:h // 2 + a + 1, i] = WHITE if i < 16 else colour.GREENS[3]
            label(c, "TAIL")
            att = 0.001 + d.value("attack") ** 2 * 2.0                  # the pads' envelope over it (as sculpt.cc: seconds),
            rel = 0.01 + d.value("release") ** 2 * 4.0                  # a pad held for half a second
            hold = 0.5
            total = att + hold + rel
            t = np.linspace(0.0, total, w)
            env = np.where(t < att, t / att, np.where(t < att + hold, 1.0, np.exp(-(t - att - hold) / max(0.002, rel / 4.0))))
            ys = np.clip(np.round((1.0 - env) * (h - 3)), 0, h - 1).astype(int) + 1
            prev = ys[0]
            for i in range(w):
                lo, hi = sorted((prev, ys[i]))
                area[lo:min(h, hi + 1), i] = (255, 200, 60)
                prev = ys[i]
        elif page.startswith("MOD"):
            lit = (0, 1) if "1" in page.split()[-1].split("-")[0] else (2, 3)
            lh = h // 4
            for k in range(4):
                lane = SCULPT_HIST["lanes"][k]
                if not lane:
                    continue
                v = np.clip((np.asarray(lane) + 1.0) * 0.5, 0, 1)
                ys = (k * lh + lh - 2 - np.round(v * (lh - 4))).astype(int)
                col = (255, 200, 60) if k in lit else colour.GREENS[3]
                xs = np.arange(w - len(lane), w)
                for i in range(len(lane)):
                    if xs[i] >= 64:
                        area[ys[i], xs[i]] = col
                c.text_px(x0 + 3, y0 + k * lh + 12, "%d %s" % (k + 1, d.text("m%dshape" % (k + 1))),
                          WHITE if k in lit else colour.mix(DARK, WHITE, 0.5), 8, 0)
    return head, under


def _sample_wave(d, si):
    """A drawing function for the one-sample instrument's loaded sample, or None."""
    try:
        v = d.get_param(si)
        if v < 1 or v > len(d.files):
            return None
        m = _wave_mask(d.files[v - 1])
    except Exception:                                               # noqa: BLE001
        return None
    if m is None:
        return None

    def under(c):
        c.px[WAVE_Y0:WAVE_Y0 + WAVE_H, WAVE_X0:WAVE_X0 + WAVE_W][m] = colour.GREENS[4]
    return under


def draw(T, nat):
    """An instrument's sound page."""
    e = T.engine
    d = e.drums
    pages = T.drum_pages()
    T.drum_tab = min(T.drum_tab, len(pages) - 1)
    page_name, params = pages[T.drum_tab]
    params = params[:8]
    names = getattr(d, "names", None) or []
    voice = T.drum_voice
    vname = (names[voice] if voice < len(names) else "") or str(getattr(d, "title", ""))
    if vname == "EMPTY":
        vname = "EMPTY - PAD %d" % (voice + 1)                     # (so the screen changes as you hit pads with nothing loaded yet)
    si = getattr(d, "sample_param_index", None)
    if si is not None:                                             # a one-sample instrument (MrSample): the title is its sample (push the wheel to pick one)
        try:
            vname = d.value_text(si)
            if vname == "-":
                vname = "NO SAMPLE"
        except Exception:                                          # noqa: BLE001
            pass
    now = nat.time.monotonic()
    active = nat._touched[-1] if nat._touched else None
    if active is None:
        newest = 0.0
        for i, _p in enumerate(params):
            when = T.drumpage.edited.get(i + 1, 0.0)
            if nat.recent(when, now) and when > newest:
                active, newest = i, when
    if active is not None and active >= len(params):
        active = None
    top = "PAGE %d/%d" % (T.drum_tab + 1, len(pages))
    if len(pages) > 1:
        top += " " + str(page_name).upper()[:12]
    octave = getattr(T, "octave", 0)
    if octave:
        top += " OCT %+d" % octave
    msg = T.message if (T.message and now < T.message_until and active is None) else None   # (while a setting is turned, its name and value are on screen)
    items = [(d.label(p), d.value_text(p), 1.0) for p in params]
    nat._pad_n = len(params)                                       # (KNOB FX: only this many pads are knobs)
    focus = None                                                   # CATCH: START or END being turned (before the rows reorder `active`)
    if hasattr(d, "pad_view") and active is not None and active < len(params):
        focus = {"START": "start", "END": "end"}.get(str(d.label(params[active])).upper())
    under = None
    if str(page_name) == "ENVELOPE":                               # the instrument's attack / decay / sustain / release: the shape above the knobs (envx.py)
        try:
            import envx
            items = envx.labels(d, params, items)
            under = envx.shape(d, voice, params)
        except Exception:                                          # noqa: BLE001
            import traceback
            print("envelope page:", traceback.format_exc(), flush=True)
    if str(page_name) == "TRIM" and hasattr(d, "wave_path") and len(params) >= 3:      # the Sampler's trim page: the waveform with IN and OUT
        under = _trim_view(d, voice, params, active)
    items, active = by_pad_rows(items, active)
    if under is None:
        under = _sample_wave(d, si) if (si is not None and T.drum_tab == 0) else None      # the sample's shape on the first page
    if hasattr(d, "pad_view") and T.drum_tab == 0:
        under = _catch_view(d, voice, focus)                       # CATCH: the take, its trim and its envelope; START / END turning: zoomed in on it
    if under is None and hasattr(d, "wave_path") and T.drum_tab == 0 and active is None:
        under = _small_wave(d, voice)                              # the Sampler: a small one above the settings (not while one is being turned)
    if hasattr(d, "mods") and hasattr(d, "wave") and hasattr(d, "rec_pad"):   # SCULPT
        head, under = _sculpt_view(d, T, nat, now, page_name, vname.upper(), msg)
        grid(nat, (id(d), voice, page_name, len(params)), top, vname.upper(), items, active, now, msg, head=head, under=under, plain=True)
        return
    if hasattr(d, "pad_view") and hasattr(d, "extra_step"):
        nat._pad_extra = True                                      # (the bridge: pads 15 and 16 are INPUT and BACKING knobs in KNOB FX)
        grid(nat, (id(d), voice, page_name, len(params)), top, vname.upper(), items, active, now, msg, head=_catch_head(d, T, nat, now, top, vname.upper(), msg),
             under=under, plain=True)
        return
    grid(nat, (id(d), voice, page_name, len(params)), top, vname.upper(), items, active, now, msg, under=under)


MIX = {"prev": None, "when": {}, "kind": {}}


def draw_mixer(T, nat):
    """The mixer: each instrument's level (SHIFT: its pan); muted ones are dim; the one being turned / muted grows."""
    from console import mix_pan_text
    e = T.engine
    now = nat.time.monotonic()
    cur = [(round(float(e.inst_levels[i]), 3), e.inst_pans[i], i in e.slot_mutes) for i in range(8)]
    nat._pad_n = max([i + 1 for i in range(8) if e.slots[i]] or [0])      # (KNOB FX: a pad for each instrument loaded, up to the last one)
    prev = MIX["prev"]
    if prev is not None:
        for i in range(8):
            if cur[i][:2] != prev[i][:2]:                       # (muting / unmuting does not grow the box)
                MIX["when"][i] = now
                MIX["kind"][i] = "pan" if cur[i][1] != prev[i][1] else "level"
    MIX["prev"] = cur
    active = nat._touched[-1] if nat._touched else None
    if active is None:
        newest = 0.0
        for i in range(8):
            w = MIX["when"].get(i, -9.0)
            if nat.recent(w, now) and w > newest:
                active, newest = i, w
    shift = False
    try:
        shift = bool(T.shift_held())
    except Exception:
        pass
    items = []
    for i in range(8):
        mid = e.slots[i]
        if not mid:
            items.append(("%d" % (i + 1), "-", 0.25))
            continue
        name = str(T.instp.title(mid)).upper()
        muted = i in e.slot_mutes
        pan_view = shift or (now - MIX["when"].get(i, -9.0) < 1.5 and MIX["kind"].get(i) == "pan")
        if muted:
            val = "MUTE"
        elif pan_view:
            val = mix_pan_text(e.inst_pans[i])
        else:
            val = "%d" % round(max(0.0, min(1.0, float(e.inst_levels[i]))) * 100)
        items.append((name, val, 0.45 if muted else 1.0))
    if active is not None and not e.slots[active]:
        active = None
    msg = T.message if (T.message and now < T.message_until and active is None) else None
    items, active = by_pad_rows(items, active)
    grid(nat, "mixer", "KNOBS: LEVEL  SHIFT: PAN", "MIXER", items, active, now, msg)


# ------------------------------------------------------------------ a list: the selected row grows, the rest dim

LST = {"key": None, "t": 0.0, "rows": None}


def listview(nat, key, top, title, rows, focus, now, message=None, first=0):
    """rows = [(name, tag, idle)]: one row each, `focus` the selected one (24 px, white; the others 16 px and dimmer, sliding out of
    its way). tag: small text at the right (MUTE...)."""
    c = nat.canvas
    c.clear((0, 0, 0))
    c.px[:] = bands()
    colr = WHITE
    if message:
        top, colr = message[:24], nat.ACC
    c.text_px(6, 19, top, colr, 16, -1)
    title_line(c, title)
    n = len(rows)
    y, goal = 97.0, []
    for i, (_name, _tag, idle) in enumerate(rows):
        f = i == focus
        goal.append(dict(y=y, size=24 if f else 16, t=1.0 if f else idle))
        y += 28 if f else 16
    snap = LST["key"] != key or now - LST["t"] > 0.4 or LST["rows"] is None or len(LST["rows"]) != n
    if snap:
        LST["rows"] = [dict() for _ in rows]
    dt = 0.0 if snap else min(0.12, max(0.0, now - LST["t"]))
    k = 1.0 if snap else 1.0 - math.exp(-dt / TAU)
    for s, g in zip(LST["rows"], goal):
        for kk in ("y", "size", "t"):
            s[kk] = g[kk] if kk not in s or snap else s[kk] + (g[kk] - s[kk]) * k
    LST["key"], LST["t"] = key, now
    for i, (name, tag, _idle) in enumerate(rows):
        s = LST["rows"][i]
        px = max(8, int(round(s["size"] / 8.0)) * 8)
        col = colour.mix(DARK, WHITE, max(0.0, min(1.0, s["t"])))
        h = 28 if i == focus else 16
        base = int(round(s["y"] + 16 / 2.0 + 0.3125 * px)) if i != focus else int(round(s["y"] + 14 + 0.3125 * px))
        nx = 8 + int(1.25 * px)                                     # the name starts after the number
        room = 285 - nx - (c_w(c, 8, tag) + 8 if tag else 0)
        while px > 8 and text_width(c.pxfont(px), name, -(px // 8)) > room:
            px -= 8
        c.text_px(8, base, str(i + 1 + first) if name else "", col, px, 0)
        c.text_px(nx, base, name, col, px, -(px // 8))
        if tag:
            c.text_px(286 - c_w(c, 8, tag), base, tag, col, 8, 0)


def c_w(c, px, s):
    return text_width(c.pxfont(px), s, 0)


def draw_inst_list(T, nat):
    e, ip = T.engine, T.instp
    names = {}
    try:
        import instpage
        names = {m: title for m, title in instpage.machines()}
    except Exception:
        pass
    now = nat.time.monotonic()
    rows = []
    for i in range(8):
        mid = e.slots[i]
        if not mid:
            rows.append(("EMPTY", "", 0.3))
        else:
            rows.append((str(names.get(mid, mid) or "-").upper(), "MUTE" if i in e.slot_mutes else "", 0.35 if i in e.slot_mutes else 0.6))
    msg = T.message if (T.message and now < T.message_until) else None
    listview(nat, "insts", "", "INSTRUMENTS", rows, ip.row, now, msg)


# ------------------------------------------------------------------ the song page

SONG = {"prev": None, "when": {}}


def draw_song(T, nat):
    c = nat.canvas
    sg = T.song
    sg.check_song()
    now = nat.time.monotonic()
    shift = False
    try:
        shift = bool(T.shift_held())
    except Exception:
        pass
    title = "SONG " + ("ON" if sg.on else "OFF") + "   LOOP " + ("ON" if sg.loop else "OFF")
    if not sg.rows:
        c.clear((0, 0, 0))
        c.px[:] = bands()
        c.text_px(6, 19, "NO ROWS", WHITE, 16, -1)
        title_line(c, title, fit="SONG OFF   LOOP OFF")
        c.text_px(8, 124, "PRESS PAD 1 TO ADD A ROW", WHITE, 16, -1)
        for i, line in enumerate(["EACH ROW: A PATTERN PER", "INSTRUMENT, PLAYED X TIMES", "(WHEEL). + / - : SONG ON/OFF"]):
            c.text_px(8, 150 + i * 14, line, (0x6E, 0x99, 0x3F), 8, 0)
        LST["key"] = None
        LAST["key"] = None
        return
    row = sg.rows[sg.pick]
    slots = sg.slots()
    items = []
    for i in range(8):
        if i >= len(slots):
            items.append(("", "", 0.0))
            continue
        slot = slots[i]
        v = row.get("punch", {}).get(slot) if shift else row["pats"].get(slot)
        txt = "-" if v is None else ("FX%d" if shift else "P%d") % (v + 1)
        items.append((sg.short(slot), txt, 1.0))
    cur = [it[1] for it in items] + ["X%d" % row["repeat"]]
    sig = (sg.pick, shift)
    prev = SONG["prev"]
    if prev is not None and prev[0] == sig:
        for i in range(9):
            if cur[i] != prev[1][i]:
                SONG["when"][i] = now
    else:
        SONG["when"] = {}
    SONG["prev"] = (sig, cur)
    active = nat._touched[-1] if nat._touched else None
    if active is None:
        newest = 0.0
        for i in range(8):
            w = SONG["when"].get(i, -9.0)
            if nat.recent(w, now) and w > newest:
                active, newest = i, w
    if active is not None and not items[active][0]:
        active = None
    if sg.sel:
        active = None                                               # a picked cell changes in place: no big number
    box = min(sg.cur, len(slots))                                   # the white box: an instrument, or PLAYS (after the last)
    items, active = by_pad_rows(items, active)

    def head(c):
        c.text_px(6, 19, "PUNCH FX PATTERNS" if shift else "ROW %d/%d" % (sg.pick + 1, len(sg.rows)), WHITE if not shift else nat.ACC, 16, -1)
        title_line(c, title, fit="SONG OFF   LOOP OFF")
        for i in range(16):                                         # the rows: 16 chips, as the 16 pads
            x, y = 1 + i * 17, 97
            have = i < len(sg.rows)
            c.rect(x, y, 16, 14, colour.GREENS[3] if have else colour.GREENS[0])
            num = str(i + 1)
            c.text_px(x + 8 - c_w(c, 8, num) // 2, y + 10, num, WHITE if have else colour.GREENS[2], 8, 0)
            if i == sg.pick:
                c.frame(x, y, 16, 14, WHITE)
        plays = "PLAYS X%d" % row["repeat"]                         # how many times the row plays: the cell after the last instrument
        pw = text_width(c.pxfont(16), plays, -1)
        GREY = (64, 64, 64)
        held = getattr(T, "plays_held", 0.0) > now                  # pad 12 held (KNOB FX): the cell scales up, down and to the left, eased like the others
        dt = min(0.12, max(0.0, now - PLAYS["t"]))
        PLAYS["t"] = now
        goal = 24.0 if held else 16.0
        PLAYS["s"] += (goal - PLAYS["s"]) * (1.0 - math.exp(-dt / (TAU if held else TAU_BACK)))
        ps = 24 if PLAYS["s"] >= 20.0 else 16
        if ps != 16:
            bw = text_width(c.pxfont(ps), plays, -2)
            c.text_px(310 - bw, 19 + (ps - 16), plays, WHITE, ps, -2)
        elif box == len(slots):
            c.rect(306 - pw, 3, pw + 8, 20, GREY)
            c.text_px(310 - pw, 19, plays, WHITE, 16, -1)
            if sg.sel:
                c.frame(306 - pw, 3, pw + 8, 20, WHITE)
        else:
            c.text_px(310 - pw, 19, plays, WHITE, 16, -1)
        if box < len(slots) and active is None:
            j = box + 4 if box < 4 else box - 4                    # the cell on screen (the pads' rows: the first four are the bottom row)
            fx, fy = int(COLS[j % 4]) - 22, int(LABEL_BASE[j // 4]) - 9
            c.rect(fx, fy, 44, 40, GREY)
            if sg.sel:
                c.frame(fx, fy, 44, 40, WHITE)
    msg = T.message if (T.message and now < T.message_until and active is None) else None
    grid(nat, ("song", sg.pick, shift), "", title, items, active, now, msg, head=head)


# ------------------------------------------------------------------ the drum sequencer

SEQ = {"prev": None, "when": {}}
SEQ_DY = 30                                                         # the green frame sits lower here: the steps are above it


def draw_seq(T, nat):
    import sequencer
    c = nat.canvas
    e = T.engine
    ms, sp, seq = T.mseq, T.seqp, e.seq
    lane = sp.lane
    ln = seq.lane(lane)
    first = ms.first()
    now = nat.time.monotonic()
    names = getattr(e.drums, "lane_names", None) or []
    name = (names[lane] if lane < len(names) else "LANE %d" % (lane + 1)).upper()
    if name == "EMPTY":
        name = "EMPTY - PAD %d" % (lane + 1)
    pat = "PAT %d" % (seq.current + 1) + (">%d" % (seq.queued + 1) if seq.queued is not None else "")
    selected = ms.held is not None
    knobs = ms.knob_list() if selected else None
    sel = set(ms.selected) if selected else set()
    at = ms.playing_step()
    blink = int(now * 3) % 2 == 0
    cur = getattr(ms, "cur", None)
    if now - SEQ.get("seen", 0) > 0.5:
        ms.cur_on = False                                       # back on this page: no box until the wheel is turned
    SEQ["seen"] = now
    msg = T.message if (T.message and now < T.message_until) else None
    hint = ""

    def head(c):
        left = (ms.which() if selected else name)[:16]
        px = 24 if text_width(c.pxfont(24), left, -3) <= 190 else 16
        c.text_px(6, 25, left, WHITE, px, -3 if px == 24 else -1)
        right = (("PAD %d" % (lane + 1)) if name.startswith("EMPTY - PAD") else name[:8]) if selected else pat
        c.text_px(314 - text_width(c.pxfont(16), right, -1), 25, right, colour.GREENS[5], 16, -1)
        if msg:
            c.text_px(6, 6, msg[:50], nat.ACC, 8, 0)
        y = 32                                                      # the steps: 17 px wide at 19 px, the height is the velocity
        for k in range(16):
            i = first + k
            x = 8 + k * 19
            if i >= ln.length or sequencer.dark(i, sequencer.TRIPLETS):
                c.rect(x + 7, y + 20, 3, 3, colour.GREENS[2])
                continue
            c.rect(x, y, 17, 40, colour.GREENS[1] if (k // 4) % 2 == 0 else colour.GREENS[0])
            st = ln.steps[i]
            is_sel = i in sel
            if st.on:
                v = st.vel if st.vel else sequencer.DEFAULT_VELOCITY
                h = max(4, int(40 * min(127, v) / 127.0))
                c.rect(x, y + 40 - h, 17, h, WHITE if is_sel else colour.GREENS[5])
            if is_sel and blink:
                c.rect(x, y, 17, 40, WHITE)
            if at is not None and i == at:
                c.rect(x, y + 42, 17, 3, WHITE)
            num = str(i + 1)
            c.text_px(x + 8 - c_w(c, 8, num) // 2, y + 54, num, WHITE if k % 4 == 0 else colour.GREENS[4], 8, 0)
        if cur is not None and getattr(ms, "cur_on", False) and first <= cur < first + 16 and cur < ln.length:
            x = 8 + (cur - first) * 19
            c.frame(x - 1, y - 1, 19, 42, WHITE)
        npages = max(1, (ln.length + 15) // 16)
        seg = (W - 16 - 4 * (npages - 1)) // npages
        for p in range(npages):
            c.rect(8 + p * (seg + 4), 91, seg, 3, WHITE if p == first // 16 else colour.GREENS[1])

    if selected and not knobs:                                      # the step settings as a grid, like the pads
        c.clear((0, 0, 0))
        c.px[:] = bands(SEQ_DY)
        head(c)
        items = ms.pad_items()
        key_lane = colour.GREENS
        for p in range(16):
            col, row = p % 4, 3 - p // 4
            x, y = 6 + col * 70, 124 + row * 29
            if p >= len(items):
                continue
            key, label = items[p]
            on = ms.engaged(key)
            c.rect(x, y, 68, 27, colour.GREENS[3] if on else colour.GREENS[0])
            c.text_px(x + 4, y + 10, str(label)[:11], WHITE if on else colour.GREENS[4], 8, 0)
            if on:
                c.text_px(x + 4, y + 22, str(ms.item_value(key))[:11], WHITE, 8, 0)
        LAST["key"] = None
        return
    if selected:
        label, value, on = knobs[0]
        key = ms.pad_items()[ms.sel][0]
        ct = ms.chance_text(key)
        items = [("K1 " + str(label)[:10], str(value), 1.0)]
        if ct is not None:
            items.append(("K2 CHANCE", ct[:9], 1.0))
        active = 0
        gkey = ("seqsel", lane, key, ct is not None)
    else:
        items = [(str(lb), str(v), 1.0) for lb, v, _l in ms.knob_list()[:4]]
        nat._pad_n = min(8, len(ms.knob_list()))                 # (KNOB FX: only this many pads are knobs)
        cur_vals = [it[1] for it in items]
        prev = SEQ["prev"]
        if prev is not None and prev[0] == lane:
            for i in range(len(items)):
                if i < len(prev[1]) and cur_vals[i] != prev[1][i]:
                    SEQ["when"][i] = now
        else:
            SEQ["when"] = {}
        SEQ["prev"] = (lane, cur_vals)
        active = nat._touched[-1] if nat._touched else None
        if active is None:
            newest = 0.0
            for i in range(len(items)):
                w = SEQ["when"].get(i, -9.0)
                if nat.recent(w, now) and w > newest:
                    active, newest = i, w
        if active is not None and active >= len(items):
            active = None
        gkey = ("seqlane", lane)
    items, active = by_pad_rows(items, active)
    grid(nat, gkey, "", "", items, active, now, None, head=head, band_dy=SEQ_DY)


SYN = {"prev": None, "when": {}}


def draw_synth_seq(T, nat):
    """A synth's sequencer in the drum sequencer's look: the 16 steps on top, the pattern's knobs (or the selected steps'
    settings) in the green frame."""
    import sequencer
    import notes
    c = nat.canvas
    e = T.engine
    ms, seq = T.msyn, e.seq
    first = ms.first()
    length = ms.length()
    now = nat.time.monotonic()
    pat = "PAT %d" % (seq.current + 1) + (">%d" % (seq.queued + 1) if seq.queued is not None else "")
    selected = bool(ms.selected)
    sel = set(ms.selected)
    at = ms.playing_step()
    blink = int(now * 3) % 2 == 0
    cur = getattr(ms, "cur", None)
    if now - SEQ.get("seen_synth", 0) > 0.5:
        ms.cur_on = False                                       # back on this page: no box until the wheel is turned
    SEQ["seen_synth"] = now
    msg = T.message if (T.message and now < T.message_until) else None
    per_note = ms.lane is not None and ms.kind
    if selected:
        left = str(ms.which())
    elif per_note:
        left = "NOTE " + notes.note_name(ms.lane)
    else:
        left = "PER NOTE" if ms.kind else "UNIFIED"
    if T.live_rec and not selected:
        left = "REC " + left

    def head(c):
        px = 24 if text_width(c.pxfont(24), left[:16], -3) <= 190 else 16
        c.text_px(6, 25, left[:16].upper(), WHITE, px, -3 if px == 24 else -1)
        c.text_px(314 - text_width(c.pxfont(16), pat, -1), 25, pat, colour.GREENS[5], 16, -1)
        if msg:
            c.text_px(6, 6, msg[:50], nat.ACC, 8, 0)
        y = 32
        for k in range(16):
            i = first + k
            x = 8 + k * 19
            if i >= length or sequencer.dark(i, sequencer.TRIPLETS):
                c.rect(x + 7, y + 20, 3, 3, colour.GREENS[2])
                continue
            c.rect(x, y, 17, 40, colour.GREENS[1] if (k // 4) % 2 == 0 else colour.GREENS[0])
            here = ms.notes_at(i)
            on = (ms.lane in here) if per_note else bool(here)
            is_sel = i in sel
            if on:
                if per_note:
                    h = max(4, int(40 * min(127, here[ms.lane].vel or 100) / 127.0))      # the height is the note's velocity
                else:                                                                     # a chord stands taller than one note
                    top = max((nt.vel or 100) for nt in here.values())
                    h = max(4, min(40, int(40 * min(127, top) / 127.0) + 8 * (len(here) - 1)))
                c.rect(x, y + 40 - h, 17, h, WHITE if is_sel else colour.GREENS[5])
            if is_sel and blink:
                c.rect(x, y, 17, 40, WHITE)
            if i in ms.down or (cur is not None and getattr(ms, "cur_on", False) and i == cur):
                c.frame(x - 1, y - 1, 19, 42, WHITE)
            if at is not None and i == at:
                c.rect(x, y + 42, 17, 3, WHITE)
            num = str(i + 1)
            c.text_px(x + 8 - c_w(c, 8, num) // 2, y + 54, num, WHITE if k % 4 == 0 else colour.GREENS[4], 8, 0)
        npages = max(1, (length + 15) // 16)
        seg = (W - 16 - 4 * (npages - 1)) // npages
        for p in range(npages):
            c.rect(8 + p * (seg + 4), 91, seg, 3, WHITE if p == first // 16 else colour.GREENS[1])

    if selected and ms.sel is None:                                 # the step settings as a grid, like the pads
        c.clear((0, 0, 0))
        c.px[:] = bands(SEQ_DY)
        head(c)
        items = ms.pad_items()
        for p in range(16):
            col, row = p % 4, 3 - p // 4
            x, y = 4 + col * 68, 136 + row * 26                # (smaller and lower: clear of the bent bars)
            if p >= len(items):
                continue
            key, label = items[p]
            on = ms.engaged(key)
            c.rect(x, y, 66, 24, colour.GREENS[3] if on else colour.GREENS[0])
            c.text_px(x + 4, y + 9, str(label)[:11], WHITE if on else colour.GREENS[4], 8, 0)
            if on:
                c.text_px(x + 4, y + 20, str(ms.item_value(key))[:11], WHITE, 8, 0)
        LAST["key"] = None
        return
    if selected:
        key, label = ms.pad_items()[ms.sel]
        ct = ms.chance_text(key)
        items = [("K1 " + str(label)[:10], str(ms.item_value(key)), 1.0)]
        if ct is not None:
            items.append(("K2 CHANCE", str(ct)[:9], 1.0))
        active = 0
        gkey = ("synsel", key, ct is not None)
    else:
        items = [(str(lb), str(v), 1.0) for lb, v, _x in ms.knob_list()[:8]]
        nat._pad_n = min(8, len(ms.knob_list()))
        cur_vals = [it[1] for it in items]
        prev = SYN["prev"]
        if prev is not None and len(prev) == len(cur_vals):
            for i in range(len(items)):
                if cur_vals[i] != prev[i]:
                    SYN["when"][i] = now
        else:
            SYN["when"] = {}
        SYN["prev"] = cur_vals
        active = nat._touched[-1] if nat._touched else None
        if active is None:
            newest = 0.0
            for i in range(len(items)):
                w = SYN["when"].get(i, -9.0)
                if nat.recent(w, now) and w > newest:
                    active, newest = i, w
        if active is not None and active >= len(items):
            active = None
        gkey = ("synlane", len(items))
    items, active = by_pad_rows(items, active)
    grid(nat, gkey, "", "", items, active, now, None, head=head, band_dy=SEQ_DY)
