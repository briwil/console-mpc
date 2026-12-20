"""The tape page, designed by the author (his SVG): a strip of track numbers on the left, the 8 tracks as outlined boxes each in its own
green, the ruler along the top, a grey bar under the tracks, and the message / tempo along the bottom. The waveforms keep the old look
(cream on slate)."""
import numpy as np

import colour
import tape
from soundpage import text_width

G = colour.GREENS
OUTLINE = [G[2], G[4], G[5], G[3], G[4], G[5], G[3], G[5]]       # each track's outline colour (from the design)
BOX_LINE = (0x30, 0x34, 0x30)                                    # the outline of a track's box (a subtle dark grey; the selected one is white)
SHOWN = 8                                                         # tracks on screen at once (Shift + the wheel scrolls through the 8)
BOX_Y = [14 + 24 * i for i in range(8)]                                       # the top of each row's box
BOX_H = 23
X_BOX, W_BOX = 22, 295                                           # the boxes span x 22 .. 317
BAR_Y, BAR_H = 217, 4                                            # the grey bar under the tracks
GREY = (0x95, 0x9B, 0x87)
BASE = 236                                                       # baseline of the bottom text
RULER_Y, RULER_H = 1, 10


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


def top_row(T):
    """The first track on screen: it follows the selected track when that changes, Shift + the wheel moves it."""
    sel = T.armed - 1
    top = getattr(T, "_tape_top", 0)
    if getattr(T, "_tape_last", None) != sel:
        if sel < top:
            top = sel
        elif sel > top + SHOWN - 1:
            top = sel - SHOWN + 1
        T._tape_last = sel
    top = max(0, min(8 - SHOWN, top))
    T._tape_top = top
    return top


def scroll(T, d):
    """Shift + the wheel: the view moves a track a click."""
    T._tape_last = T.armed - 1
    T._tape_top = max(0, min(8 - SHOWN, getattr(T, "_tape_top", 0) + (1 if d > 0 else -1)))


def draw(T, nat):
    c = nat.canvas
    c.clear((0, 0, 0))
    e, t = T.engine, T.tape
    now = nat.time.monotonic()
    if not e:
        return
    W = nat.W
    sel = T.armed - 1
    fpb = e.frames_per_beat()
    x0, x1 = X_BOX + 1, X_BOX + W_BOX - 1
    mid = x0 + (x1 - x0) // 3                                    # the playhead: a third of the way in
    ppb = (x1 - x0) / (tape.ZOOMS[t.zoom] * tape.BEATS_PER_BAR)

    # what the tape is doing (top left, above the track numbers)
    if T.recording:
        c.rect(6, 2, 9, 9, nat.RED)
    elif T.playing:
        for r in range(9):
            w = 9 - abs(2 * r - 8)
            c.rect(6, 2 + r, max(1, w), 1, nat.WHITE)
    else:
        c.frame(6, 2, 9, 9, G[4])

    # the ruler: tick marks along the top and the bottom, on the black
    _ruler(c, nat, e, t, x0, x1, mid, ppb, fpb, RULER_Y, True)
    _ruler(c, nat, e, t, x0, x1, mid, ppb, fpb, BAR_Y - 4, False)

    # the tracks
    top_n = top_row(T)
    for row in range(SHOWN):
        n = top_n + row
        by = BOX_Y[row]
        is_sel = n == sel
        muted = not e.audible(n)
        c.frame(X_BOX, by, W_BOX, BOX_H, nat.WHITE if is_sel else BOX_LINE)
        c.text_px(6, by + BOX_H // 2 + 6, str(n + 1), G[2] if muted else nat.WHITE, 16, 0)
        if n in e.arm_extra:
            c.rect(18, by + 4, 3, BOX_H - 8, nat.RED)
        ch = e.chans(n)[0]
        boxes = e.regions[ch]
        top = by + 1
        rows_n = BOX_H - 2                                       # the rows inside the outline
        for i, r in enumerate(boxes):
            xa = int(round(mid + (r[0] / fpb - t.pos) * ppb))
            xb = int(round(mid + (r[1] / fpb - t.pos) * ppb))
            if xb <= x0 or xa >= x1:
                continue
            spliced_before = i > 0 and int(boxes[i - 1][1]) == int(r[0])
            spliced_after = i + 1 < len(boxes) and int(boxes[i + 1][0]) == int(r[1])
            a = max(x0, xa + (2 if spliced_before else 0))
            b = min(x1, xb - (1 if spliced_after else 0))
            if b <= a:
                continue
            ink = G[1] if muted else region_colour(n, r, is_sel)           # each recording its own muted colour
            c.rect(a, top + 1, b - a, rows_n - 2, ink)                      # a filled box in the recording's colour, the waveform in black on it
            _wave(c, T, e.levels[ch], a, b, mid, ppb, top, rows_n, (0, 0, 0))
            if spliced_after and x0 <= xb < x1:
                c.rect(xb, top - 1, 1, rows_n + 2, nat.WHITE)

    # the grid: thin dark lines down through the tracks, like the playhead but darker (bars, then beats, then the grid's own steps)
    _grid_lines(c, t, x0, x1, mid, ppb, BOX_Y[0], BOX_Y[-1] + BOX_H)

    # the scroll bar (right edge): which 4 of the 8 tracks are showing
    if SHOWN < 8:
        c.rect(318, BOX_Y[0], 2, BOX_Y[-1] + BOX_H - BOX_Y[0], G[1])
        span = BOX_Y[-1] + BOX_H - BOX_Y[0]
        c.rect(318, BOX_Y[0] + span * top_n // 8, 2, span * SHOWN // 8, G[5])

    # the playhead
    c.rect(mid, RULER_Y, 1, BAR_Y + 10 - RULER_Y, nat.WHITE)

    # the bottom line: the message (or the selected track), and the tempo
    bpm = "%.0f BPM" % e.bpm
    c.text_px(317 - text_width(c.pxfont(16), bpm, -1), BASE, bpm, nat.WHITE, 16, -1)
    room = 317 - text_width(c.pxfont(16), bpm, -1) - 20 - 8
    if T.message and now < T.message_until:
        txt, col = T.message.upper(), nat.WHITE
    else:
        pan = e.pans[sel]
        pan_t = "C" if abs(pan) < 0.05 else ("L%d" % round(-pan * 100) if pan < 0 else "R%d" % round(pan * 100))
        txt, col = "T%d  VOL %d  PAN %s" % (T.armed, round(e.volumes[sel] * 100), pan_t), nat.WHITE
        if getattr(T, "song", None) is not None and T.song.on and T.song.rows:
            txt = "SONG  " + txt
    px = 16 if text_width(c.pxfont(16), txt, -1) <= room else 8
    c.text_px(20, BASE, txt[:60 if px == 8 else 40], col, px, -1 if px == 16 else 0)


def _wave(c, T, lv, a, b, mid, ppb, top, rows_n, ink):
    """A waveform of the recorded audio in x a..b: one column a pixel, its height the loudest level there (a thin line through the middle for
    silence). Done on whole arrays: a Python loop per column made the tape page crawl on the MPC."""
    from tape import RES
    if b <= a:
        return
    span = max(1, int(RES / ppb))
    xs = np.arange(a, b)
    idx = (((xs - mid) / ppb + T.tape.pos) * RES).astype(np.int64)
    n = len(lv)
    if span > 1:
        win = np.clip(idx[:, None] + np.arange(span)[None, :], 0, n - 1)
        v = lv[win].max(axis=1)
    else:
        v = lv[np.clip(idx, 0, n - 1)]
    v = np.where((idx >= 0) & (idx < n), v, 0.0)
    shaped = np.minimum(1.0, np.sqrt(v)) if getattr(T.tape, "engine", None) else v
    half = max(1, (rows_n - 4) // 2)
    h = np.where(v > 0.0003, np.maximum(1, np.rint(shaped * half)), 0).astype(np.int64)
    cy = top + rows_n // 2
    ys = np.arange(top, top + rows_n)[:, None]
    c.px[top:top + rows_n, a:b][np.abs(ys - cy) <= h[None, :]] = ink


GRID_BAR, GRID_BEAT, GRID_STEP = (120, 126, 132), (78, 84, 90), (50, 55, 60)     # the playhead is white; these are darker, the bar's the brightest


def _grid_lines(c, t, x0, x1, mid, ppb, y0, y1):
    """A line at every bar, beat and grid step that is wide enough apart to read (the bar's the brightest), from y0 to y1."""
    bar = tape.BEATS_PER_BAR
    lines = {}                                                   # beat -> colour: a bar wins over a beat over a grid step
    for size, col in ((t.step, GRID_STEP), (tape.BEAT_UNIT, GRID_BEAT), (bar, GRID_BAR)):
        if col is not GRID_BAR and size * ppb < (2 if col is GRID_STEP else 5):
            continue                                             # (too close together at this zoom: a grid step may be as close as 2 dots)
        k = int((t.pos - (mid - x0) / ppb) / size) - 1
        while True:
            beat = k * size
            x = int(round(mid + (beat - t.pos) * ppb))
            if x >= x1:
                break
            if x >= x0 and beat >= 0:
                lines[round(beat, 6)] = (x, col)
            k += 1
    for x, col in lines.values():
        c.rect(x, y0, 1, y1 - y0, col)


def _ruler(c, nat, e, t, x0, x1, mid, ppb, fpb, y, loop):
    """Bar lines (with their numbers) and beat ticks from y down: no background. loop: the loop's bar along the top edge."""
    bar = tape.BEATS_PER_BAR
    k = int(t.pos - (mid - x0) / ppb) - 1
    while True:
        x = int(round(mid + (k - t.pos) * ppb))
        if x >= x1:
            break
        if x >= x0:
            if abs(k % bar) < 1e-6:
                c.rect(x, y + 2, 1, RULER_H - 2, nat.MID)
                c.text_px(x + 3, y + 8, str(int(k // bar) + 1), nat.MID, 8, 0)
            elif ppb >= 6:
                c.rect(x, y + 7, 1, 3, nat.DIM)
        k += 1
    region = e.loop_region()
    if region and loop:
        a = int(round(mid + (region[0] / fpb - t.pos) * ppb))
        b = int(round(mid + (region[1] / fpb - t.pos) * ppb))
        c.rect(max(x0, a), y - 1, max(0, min(x1, b) - max(x0, a)), 2, G[6] if e.loop_on else G[3])


_GY = None
_GX = None


def _grids():
    global _GY, _GX
    if _GY is None:
        import numpy as _np
        _GY, _GX = _np.ogrid[0:240, 0:320]
    return _GY, _GX


def _disc(cx, cy, r0, r1, a0=None, a1=None):
    """A boolean mask: the ring r0..r1 around (cx, cy), optionally only the wedge of angle a0..a1 (radians)."""
    gy, gx = _grids()
    dy = gy - cy
    dx = gx - cx
    d2 = dx * dx + dy * dy
    m = (d2 >= r0 * r0) & (d2 <= r1 * r1)
    if a0 is not None:
        ang = np.arctan2(dy, dx) % (2 * np.pi)
        a0 %= 2 * np.pi
        a1 %= 2 * np.pi
        m &= (ang >= a0) & (ang <= a1) if a0 <= a1 else ((ang >= a0) | (ang <= a1))
    return m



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


def draw_focus(T, nat):
    """The zoomed track as a reel-to-reel tape deck, in Console's own look (greens, Silkscreen)."""
    global nat_white
    nat_white = nat.WHITE
    c = nat.canvas
    c.clear((0, 0, 0))
    e, t = T.engine, T.tape
    n = T.focus.shown
    now = nat.time.monotonic()
    if not e:
        return
    fpb = e.frames_per_beat()
    muted = not e.audible(n - 1)
    frac = max(0.0, min(1.0, t.pos / t.total_beats)) if t.total_beats else 0.0
    rot = t.pos * 0.85                                               # the reels turn as the tape moves (still when stopped)

    # the track number, big, top-left
    c.text_px(6, 28, str(n), G[2] if muted else nat.WHITE, 24, 0)
    # the time counter, under the reels
    tc = _time(t.pos, e.bpm)
    c.text_px(160 - text_width(c.pxfont(24), tc, -2) // 2, 111, tc, nat.WHITE, 24, -2)

    # the two reels (the author's drawing): the left empties as the right fills
    ly, lx, rx = 42, 109, 216
    pl = _reel(c, lx, ly, 1.0 - frac, rot)
    pr = _reel(c, rx, ly, frac, rot)

    # the play / pause / record glyph, between the reels
    gx, gy = 162, 38
    if T.recording:
        _paint(c.px, gx, gy, 0, 7, nat.RED)
    elif T.playing:
        for r in range(13):
            c.rect(gx - 5, gy - 6 + r, 7 - abs(r - 6), 1, nat.WHITE)
    else:
        c.rect(gx - 6, gy - 7, 4, 14, nat.WHITE)
        c.rect(gx + 2, gy - 7, 4, 14, nat.WHITE)

    # the tape path, as drawn: off each reel's pack, down under a white guide, over a roller, sagging to the middle
    white = (255, 255, 255)
    gyd, ryr = ly + 41, ly + 40                                     # the guides (dots) and the rollers (rings)
    for side, cx, pk in ((-1, lx, pl), (1, rx, pr)):
        dotx, rolx = cx - side * 1, cx - side * 21
        _line(c, cx + side * pk * 0.75, ly + pk * 0.66, dotx + side * 1, gyd + 1, white)
        _line(c, dotx + side * 1, gyd + 1, dotx - side * 1, gyd + 2, white)
        _line(c, dotx - side * 1, gyd + 2, rolx, ryr - 4, white)
        _line(c, rolx, ryr - 4, rolx - side * 10, ryr - 4, white)
        _line(c, rolx - side * 10, ryr - 4, gx, ryr + 2, white)
        _paint(c.px, dotx, gyd, 0, 3, white)
        _paint(c.px, rolx, ryr, 0, 4.2, (0, 0, 0))
        _paint(c.px, rolx, ryr, 3.7, 4.6, white)

    # the bottom strip: this track's recording as a bar, with a ruler and the playhead
    sx0, sx1, sy, sh = 3, 314, 142, 94
    mid = sx0 + (sx1 - sx0) // 3
    ppb = (sx1 - sx0) / (tape.ZOOMS[t.zoom] * tape.BEATS_PER_BAR)
    bar = tape.BEATS_PER_BAR                                        # bar numbers just above the strip
    k = int(t.pos - (mid - sx0) / ppb) - 1
    while True:
        x = int(round(mid + (k - t.pos) * ppb))
        if x >= sx1:
            break
        if x >= sx0 and k >= 0:
            if k % bar == 0:
                c.rect(x, sy - 12, 1, 8, G[4])
                c.text_px(x + 3, sy - 6, str(int(k // bar) + 1), G[4], 8, 0)
            elif ppb >= 6:
                c.rect(x, sy - 7, 1, 3, G[3])                       # a beat
        k += 1
    bar_col = G[1] if muted else OUTLINE[n - 1]
    ch = e.chans(n - 1)[0]
    boxes = e.regions[ch]
    here = None
    c.frame(sx0, sy, sx1 - sx0, sh, G[2])
    for r in boxes:
        xa = int(round(mid + (r[0] / fpb - t.pos) * ppb))
        xb = int(round(mid + (r[1] / fpb - t.pos) * ppb))
        if r[0] / fpb <= t.pos < r[1] / fpb:
            here = r
        if xb <= sx0 or xa >= sx1:
            continue
        a, b = max(sx0 + 1, xa), min(sx1 - 1, xb)
        if b > a:
            col = G[1] if muted else region_colour(n - 1, r, True)
            c.rect(a, sy + 1, b - a, sh - 2, tuple(int(v * 0.16) for v in col))          # the recording: a dark tint of its colour, the waveform in the colour
            _wave(c, T, e.levels[ch], a, b, mid, ppb, sy + 1, sh - 2, col)
    c.rect(mid, sy - 1, 1, sh + 2, nat.WHITE)                       # the playhead

    if T.message and now < T.message_until:
        c.rect(0, 220, 320, 20, (0, 0, 0))
        c.text_px(8, 236, T.message.upper()[:22], nat.WHITE, 16, -1)
