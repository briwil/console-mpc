"""The tape's pictures: the 8 tracks, and one track zoomed as a reel-to-reel deck (the author's design), on canvas.py."""
import numpy as np

import tape
from canvas import text_width

G = [(0x19, 0x1F, 0x11), (0x29, 0x33, 0x18), (0x3B, 0x4D, 0x22), (0x4C, 0x66, 0x2F), (0x5D, 0x80, 0x39), (0x6E, 0x99, 0x3F),
     (0x8C, 0xBA, 0x55)]
WHITE, RED, MID, DIM = (255, 255, 255), (230, 70, 60), (150, 150, 150), (90, 90, 90)
OUTLINE = [G[2], G[4], G[5], G[3], G[4], G[5], G[3], G[5]]
BOX_LINE = (0x30, 0x34, 0x30)
BOX_Y = [14 + 24 * i for i in range(8)]
BOX_H, X_BOX, W_BOX = 23, 22, 295
BAR_Y, BASE, RULER_Y, RULER_H = 217, 236, 1, 10


def region_colour(n, r, bright=False):
    """A recording's colour: a muted, random-looking hue from where it starts on its track, so a splice (the left half keeps its start,
    the right half starts somewhere new) turns the right half a new colour, and two tracks recorded together differ."""
    import colorsys
    k = (int(r[0]) * 2654435761 + (n + 1) * 40503 * 977) & 0xFFFFFFFF
    k = ((k ^ (k >> 15)) * 2246822519) & 0xFFFFFFFF
    h = (k & 0xFFFF) / 65536.0
    sat = 0.28 + 0.14 * (((k >> 16) & 0xFF) / 255.0)            # muted, like the greens
    val = 0.58 + 0.14 * (((k >> 24) & 0xFF) / 255.0)
    if bright:
        sat, val = sat * 0.85, min(1.0, val + 0.16)
    rr, gg, bb = colorsys.hsv_to_rgb(h, sat, val)
    return int(rr * 255), int(gg * 255), int(bb * 255)


GRID_BAR, GRID_BEAT, GRID_STEP = (120, 126, 132), (78, 84, 90), (50, 55, 60)     # the playhead is white; these are darker, the bar's the brightest


def _grid_lines(c, v, x0, x1, mid, ppb, y0, y1):
    """A line at every bar, beat and grid step that is wide enough apart to read (the bar's the brightest), from y0 to y1."""
    bar = tape.BEATS_PER_BAR
    lines = {}                                                   # beat -> colour: a bar wins over a beat over a grid step
    for size, col in ((v.step, GRID_STEP), (tape.BEAT_UNIT, GRID_BEAT), (bar, GRID_BAR)):
        if col is not GRID_BAR and size * ppb < (2 if col is GRID_STEP else 5):
            continue                                             # (too close together at this zoom: a grid step may be as close as 2 dots)
        k = int((v.pos - (mid - x0) / ppb) / size) - 1
        while True:
            beat = k * size
            x = int(round(mid + (beat - v.pos) * ppb))
            if x >= x1:
                break
            if x >= x0 and beat >= 0:
                lines[round(beat, 6)] = (x, col)
            k += 1
    for x, col in lines.values():
        c.rect(x, y0, 1, y1 - y0, col)


def _paint(px, cx, cy, r0, r1, col, a0=None, a1=None):
    """Fill the ring r0..r1 around (cx, cy) (optionally only the wedge a0..a1) with col, touching only its bounding box
    (the full-screen masks cost most of the zoomed page's frame time)."""
    x0, x1 = max(0, int(cx - r1) - 1), min(320, int(cx + r1) + 2)
    y0, y1 = max(0, int(cy - r1) - 1), min(240, int(cy + r1) + 2)
    if x1 <= x0 or y1 <= y0:
        return
    gy, gx = np.ogrid[y0:y1, x0:x1]
    dy = gy - cy
    dx = gx - cx
    d2 = dx * dx + dy * dy
    m = (d2 >= r0 * r0) & (d2 <= r1 * r1)
    if a0 is not None:
        ang = np.arctan2(dy, dx) % (2 * np.pi)
        a0 %= 2 * np.pi
        a1 %= 2 * np.pi
        m &= (ang >= a0) & (ang <= a1) if a0 <= a1 else ((ang >= a0) | (ang <= a1))
    px[y0:y1, x0:x1][m] = col


REEL_K = 0.77                                                  # the zoomed page's reels are half size (the recording below is bigger)
OLIVE = (0x67, 0x6F, 0x58)                                      # from the author's reel drawing


def _line(c, xa, ya, xb, yb, col):
    n = int(max(abs(xb - xa), abs(yb - ya))) + 1
    xs = np.rint(np.linspace(xa, xb, n)).astype(int)
    ys = np.rint(np.linspace(ya, yb, n)).astype(int)
    ok = (xs >= 0) & (xs < 320) & (ys >= 0) & (ys < 240)
    c.px[ys[ok], xs[ok]] = col


_REEL_GEO = {}


def _geo(cx, cy):
    """For a reel's place on the screen: its corner and each pixel's squared distance and angle from the centre (made once, not every frame)."""
    g = _REEL_GEO.get((cx, cy))
    if g is None:
        R = int(42.3 * REEL_K) + 3
        x0, x1 = max(0, int(cx) - R), min(320, int(cx) + R + 1)
        y0, y1 = max(0, int(cy) - R), min(240, int(cy) + R + 1)
        gy, gx = np.ogrid[y0:y1, x0:x1]
        dy = gy - cy
        dx = gx - cx
        g = _REEL_GEO[(cx, cy)] = (y0, y1, x0, x1, dx * dx + dy * dy, np.arctan2(dy, dx) % (2 * np.pi))
    return g


def _reel(c, cx, cy, wf, rot):
    """A reel as the author drew it: a thin white ring, the tape as a white disc (it shrinks as the tape runs off: wf 0..1), three olive
    windows (they turn), an olive ring round the white hub. Returns the radius of the tape pack."""
    white = (255, 255, 255)
    pack = (17 + (36.3 - 17) * max(0.0, min(1.0, wf))) * REEL_K
    y0, y1, x0, x1, d2, ang = _geo(cx, cy)
    view = c.px[y0:y1, x0:x1]
    K = REEL_K
    view[(d2 >= (41.2 * K) ** 2) & (d2 <= (42.3 * K) ** 2)] = white                 # the outer ring
    view[d2 <= pack * pack] = white                                                # the tape
    ring = (d2 >= (17.5 * K) ** 2) & (d2 <= (33 * K) ** 2)
    for k in range(3):                                                             # the three windows
        a = rot - np.pi / 2 + k * 2 * np.pi / 3
        a0, a1 = (a - 0.24) % (2 * np.pi), (a + 0.24) % (2 * np.pi)
        wedge = ((ang >= a0) & (ang <= a1)) if a0 <= a1 else ((ang >= a0) | (ang <= a1))
        view[ring & wedge] = OLIVE
    view[d2 <= (14.7 * K) ** 2] = OLIVE                                            # the hub: an olive ring, white inside, an olive dot
    view[d2 <= (12.3 * K) ** 2] = white
    view[d2 <= (1.5 * K + 0.5) ** 2] = OLIVE
    return pack


def _time(beats, bpm):
    sec = beats / max(1e-6, bpm) * 60.0
    m = int(sec // 60)
    s2 = int(sec % 60)
    cc = int((sec - int(sec)) * 100)
    return "%d:%02d:%02d" % (m, s2, cc)


def wave(c, v, lv, a, b, mid, ppb, top, rows_n, ink):
    """A waveform of the recorded audio in x a..b: one column a pixel, its height the loudest level there."""
    if b <= a:
        return
    span = max(1, int(tape.RES / ppb))
    xs = np.arange(a, b)
    idx = (((xs - mid) / ppb + v.pos) * tape.RES).astype(np.int64)
    n = len(lv)
    if span > 1:
        level = lv[np.clip(idx[:, None] + np.arange(span)[None, :], 0, n - 1)].max(axis=1)
    else:
        level = lv[np.clip(idx, 0, n - 1)]
    level = np.where((idx >= 0) & (idx < n), level, 0.0)
    shaped = np.minimum(1.0, np.sqrt(level))
    half = max(1, (rows_n - 4) // 2)
    h = np.where(level > 0.0003, np.maximum(1, np.rint(shaped * half)), 0).astype(np.int64)
    cy = top + rows_n // 2
    ys = np.arange(top, top + rows_n)[:, None]
    c.px[top:top + rows_n, a:b][np.abs(ys - cy) <= h[None, :]] = ink


def ruler(c, v, e, x0, x1, mid, ppb, fpb, y, loop):
    """Bar lines (with their numbers) and beat ticks from y down. loop: the in / out bar along the top edge."""
    bar = tape.BEATS_PER_BAR
    k = int(v.pos - (mid - x0) / ppb) - 1
    while True:
        x = int(round(mid + (k - v.pos) * ppb))
        if x >= x1:
            break
        if x >= x0:
            if abs(k % bar) < 1e-6:
                c.rect(x, y + 2, 1, RULER_H - 2, MID)
                c.text(x + 3, y + 8, str(int(k // bar) + 1), MID, 8)
            elif ppb >= 6:
                c.rect(x, y + 7, 1, 3, DIM)
        k += 1
    region = e.loop_region()
    if region and loop:
        a = int(round(mid + (region[0] / fpb - v.pos) * ppb))
        b = int(round(mid + (region[1] / fpb - v.pos) * ppb))
        c.rect(max(x0, a), y - 1, max(0, min(x1, b) - max(x0, a)), 2, G[6] if e.loop_on else G[3])


def tracks(c, v):
    """v: the tape page (its engine, position, zoom, grid step and message)."""
    c.clear()
    e = v.e
    sel = e.armed - 1
    fpb = e.frames_per_beat()
    x0, x1 = X_BOX + 1, X_BOX + W_BOX - 1
    mid = x0 + (x1 - x0) // 3
    ppb = (x1 - x0) / (tape.ZOOMS[v.zoom] * tape.BEATS_PER_BAR)
    if e.recording:
        c.rect(6, 2, 9, 9, RED)
    elif e.playing:
        for r in range(9):
            c.rect(6, 2 + r, max(1, 9 - abs(2 * r - 8)), 1, WHITE)
    else:
        c.frame(6, 2, 9, 9, G[4])
    ruler(c, v, e, x0, x1, mid, ppb, fpb, RULER_Y, True)
    ruler(c, v, e, x0, x1, mid, ppb, fpb, BAR_Y - 4, False)
    for n in range(8):
        by = BOX_Y[n]
        is_sel, muted = n == sel, not e.audible(n)
        c.frame(X_BOX, by, W_BOX, BOX_H, WHITE if is_sel else BOX_LINE)
        c.text(6, by + BOX_H // 2 + 6, str(n + 1), G[2] if muted else WHITE, 16)
        if n in e.arm_extra:
            c.rect(18, by + 4, 3, BOX_H - 8, RED)
        ch = e.chans(n)[0]
        boxes = list(e.regions[ch])
        top, rows_n = by + 1, BOX_H - 2
        for i, r in enumerate(boxes):
            xa = int(round(mid + (r[0] / fpb - v.pos) * ppb))
            xb = int(round(mid + (r[1] / fpb - v.pos) * ppb))
            if xb <= x0 or xa >= x1:
                continue
            before = i > 0 and int(boxes[i - 1][1]) == int(r[0])
            after = i + 1 < len(boxes) and int(boxes[i + 1][0]) == int(r[1])
            a = max(x0, xa + (2 if before else 0))
            b = min(x1, xb - (1 if after else 0))
            if b <= a:
                continue
            c.rect(a, top + 1, b - a, rows_n - 2, G[1] if muted else region_colour(n, r, is_sel))
            wave(c, v, e.levels[ch], a, b, mid, ppb, top, rows_n, (0, 0, 0))
            if after and x0 <= xb < x1:
                c.rect(xb, top - 1, 1, rows_n + 2, WHITE)
    _grid_lines(c, v, x0, x1, mid, ppb, BOX_Y[0], BOX_Y[-1] + BOX_H)
    selection(c, v, mid, ppb, fpb, x0, x1)
    c.rect(mid, RULER_Y, 1, BAR_Y + 10 - RULER_Y, WHITE)
    bpm = "%.0f BPM" % e.bpm
    c.text(317 - text_width(bpm, 16, -1), BASE, bpm, WHITE, 16, -1)
    room = 317 - text_width(bpm, 16, -1) - 20 - 8
    txt = v.message()
    if not txt:
        pan = e.pans[sel]
        pan_t = "C" if abs(pan) < 0.05 else ("L%d" % round(-pan * 100) if pan < 0 else "R%d" % round(pan * 100))
        txt = "T%d  VOL %d  PAN %s" % (e.armed, round(e.volumes[sel] * 100), pan_t)
        if v.sound.song.on and v.sound.song.any_boxes():
            txt = "SONG  " + txt
    px = 16 if text_width(txt, 16, -1) <= room else 8
    c.text(20, BASE, txt[:60 if px == 8 else 40], WHITE, px, -1 if px == 16 else 0)


def selection(c, v, mid, ppb, fpb, x0, x1):
    """While cut or copy is held: a white outline round what it will take."""
    e = v.e
    if e.sel_anchor is None:
        return
    got = e.selection()
    if not got:
        return
    a = max(x0, int(round(mid + (got[1] / fpb - v.pos) * ppb)))
    b = min(x1, int(round(mid + (got[2] / fpb - v.pos) * ppb)))
    for t in got[0]:
        if t < 8 and b - a > 1:
            c.frame(a, BOX_Y[t] + 1, b - a, BOX_H - 2, WHITE)


def zoomed(c, v):
    """The picked track as a reel-to-reel deck."""
    c.clear()
    e = v.e
    n = e.armed
    fpb = e.frames_per_beat()
    muted = not e.audible(n - 1)
    total = e.tape_beats
    frac = max(0.0, min(1.0, v.pos / total)) if total else 0.0
    rot = v.pos * 0.85
    c.text(6, 28, str(n), G[2] if muted else WHITE, 24)
    tc = _time(v.pos, e.bpm)
    c.text(160 - text_width(tc, 24, -2) // 2, 111, tc, WHITE, 24, -2)
    ly, lx, rx = 42, 109, 216
    pl = _reel(c, lx, ly, 1.0 - frac, rot)
    pr = _reel(c, rx, ly, frac, rot)
    gx, gy = 162, 38
    if e.recording:
        _paint(c.px, gx, gy, 0, 7, RED)
    elif e.playing:
        for r in range(13):
            c.rect(gx - 5, gy - 6 + r, 7 - abs(r - 6), 1, WHITE)
    else:
        c.rect(gx - 6, gy - 7, 4, 14, WHITE)
        c.rect(gx + 2, gy - 7, 4, 14, WHITE)
    gyd, ryr = ly + 41, ly + 40
    for side, cx, pk in ((-1, lx, pl), (1, rx, pr)):
        dotx, rolx = cx - side * 1, cx - side * 21
        _line(c, cx + side * pk * 0.75, ly + pk * 0.66, dotx + side * 1, gyd + 1, WHITE)
        _line(c, dotx + side * 1, gyd + 1, dotx - side * 1, gyd + 2, WHITE)
        _line(c, dotx - side * 1, gyd + 2, rolx, ryr - 4, WHITE)
        _line(c, rolx, ryr - 4, rolx - side * 10, ryr - 4, WHITE)
        _line(c, rolx - side * 10, ryr - 4, gx, ryr + 2, WHITE)
        _paint(c.px, dotx, gyd, 0, 3, WHITE)
        _paint(c.px, rolx, ryr, 0, 4.2, (0, 0, 0))
        _paint(c.px, rolx, ryr, 3.7, 4.6, WHITE)
    sx0, sx1, sy, sh = 3, 314, 142, 94
    mid = sx0 + (sx1 - sx0) // 3
    ppb = (sx1 - sx0) / (tape.ZOOMS[v.zoom] * tape.BEATS_PER_BAR)
    bar = tape.BEATS_PER_BAR
    k = int(v.pos - (mid - sx0) / ppb) - 1
    while True:
        x = int(round(mid + (k - v.pos) * ppb))
        if x >= sx1:
            break
        if x >= sx0 and k >= 0:
            if k % bar == 0:
                c.rect(x, sy - 12, 1, 8, G[4])
                c.text(x + 3, sy - 6, str(int(k // bar) + 1), G[4], 8)
            elif ppb >= 6:
                c.rect(x, sy - 7, 1, 3, G[3])
        k += 1
    ch = e.chans(n - 1)[0]
    c.frame(sx0, sy, sx1 - sx0, sh, G[2])
    for r in list(e.regions[ch]):
        xa = int(round(mid + (r[0] / fpb - v.pos) * ppb))
        xb = int(round(mid + (r[1] / fpb - v.pos) * ppb))
        if xb <= sx0 or xa >= sx1:
            continue
        a, b = max(sx0 + 1, xa), min(sx1 - 1, xb)
        if b > a:
            col = G[1] if muted else region_colour(n - 1, r, True)
            c.rect(a, sy + 1, b - a, sh - 2, tuple(int(x_ * 0.16) for x_ in col))
            wave(c, v, e.levels[ch], a, b, mid, ppb, sy + 1, sh - 2, col)
    c.rect(mid, sy - 1, 1, sh + 2, WHITE)
    txt = v.message()
    if txt:
        c.rect(0, 220, 320, 20, (0, 0, 0))
        c.text(8, 236, txt[:22], WHITE, 16, -1)
