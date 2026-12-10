#!/usr/bin/env python3
"""Console's wide screen: a Raspberry Pi with a 1280 x 400 screen (the Waveshare 7.9") shows Console from an MPC
Sample plugged into one of its USB ports.

The Sample is a network over the USB cable (it is 192.168.155.1). About 15 times a second this asks it what's going
on (mpcui/widescreen.py on the Sample answers) and draws it here, bigger:
  - the tape, the sound pages, the drum sequencer and the mixer have wide pages of their own (the original Console's
    layouts, in the Sample Console's look);
  - every other page is the Sample's own screen, made bigger, with the tape beside it.
Tap the screen: it stays on the tape (TAPE LOCK) whatever the Sample shows; tap again: it follows the Sample again.

    python3 wide.py                 (on the Pi; the installer starts it at power-on)
    python3 wide.py --test out.png  (draws each page from made-up data into PNGs instead, no screen needed)
"""
import json
import math
import os
import random
import sys
import threading
import time
import urllib.request

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
HOST = os.environ.get("CONSOLE_SAMPLE", "http://192.168.155.1:8737")
W, H = 1280, 400

# ------------------------------------------------------------------ the look (the Sample's Console: black, olive
# greens, pixel type; plus Console's own block colours, muted toward the dark olive)
BLK, WHITE, GREY, DIM, RED = (0, 0, 0), (255, 255, 255), (150, 156, 160), (90, 98, 106), (214, 72, 72)
G1, G2, G3, G4, G5, G6 = (25, 31, 17), (41, 51, 24), (59, 77, 34), (76, 102, 47), (93, 128, 57), (110, 153, 63)
AMBER = (232, 176, 75)


def mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


_BASE = [(128, 178, 65), (213, 130, 60), (232, 193, 80), (90, 175, 165), (150, 100, 60), (90, 115, 190),
         (150, 205, 170), (138, 143, 200)]
TRK = [mix(c, (20, 24, 14), 0.22) for c in _BASE]        # a track's colour (waveforms, values)
TRKD = [mix(c, (20, 24, 14), 0.62) for c in _BASE]       # its dark body (clips, bars)

FONT_PATH = os.path.join(HERE, "fonts", "Silkscreen-Regular.ttf")
_fonts = {}


def F(s):
    f = _fonts.get(s)
    if f is None:
        try:
            f = ImageFont.truetype(FONT_PATH, s)
        except OSError:
            f = ImageFont.load_default()
        _fonts[s] = f
    return f


class Pen:
    """The drawing (PIL), with the few shapes the pages use."""

    def __init__(self):
        self.im = Image.new("RGB", (W, H))
        self.d = ImageDraw.Draw(self.im)
        self.d.fontmode = "1"                              # (pixel type stays crisp)

    def text(self, x, y, s, c, t, a="left"):
        f = F(s)
        t = str(t)
        w = self.d.textlength(t, font=f)
        self.d.text((x - w / 2 if a == "center" else x - w if a == "right" else x, y), t, fill=c, font=f)
        return w

    def width(self, s, t):
        return self.d.textlength(str(t), font=F(s))

    def fill(self, x, y, w, h, c, r=0):
        if w < 1 or h < 1:
            return
        if r:
            self.d.rounded_rectangle([x, y, x + w - 1, y + h - 1], min(r, (w - 1) // 2, (h - 1) // 2), fill=c)
        else:
            self.d.rectangle([x, y, x + w - 1, y + h - 1], fill=c)

    def frame(self, x, y, w, h, c, t=2):
        if w > 2 * t and h > 2 * t:
            self.d.rectangle([x, y, x + w - 1, y + h - 1], outline=c, width=t)

    def line(self, x0, y0, x1, y1, c, w=1):
        self.d.line([x0, y0, x1, y1], fill=c, width=w)

    def band(self, y, right=W - 12, bottom=H, r=70):
        """The Sample's double band, sweeping right then curving down the right edge."""
        for off, wdt, c in ((0, 14, G4), (20, 10, G3)):
            yy, xr, rr = y + off, right - off, r - off
            self.d.rectangle([0, yy, xr - rr, yy + wdt], fill=c)
            self.d.arc([xr - 2 * rr, yy, xr, yy + 2 * rr], 270, 360, fill=c, width=wdt)
            self.d.rectangle([xr - wdt, yy + rr, xr, bottom], fill=c)


# ------------------------------------------------------------------ what the Sample says

class Link:
    """Asks the Sample for its state (and the waveforms, and its screen when that's wanted) on its own thread."""

    def __init__(self):
        self.state = None            # the latest /wide, or None while there's no Sample
        self.got = 0.0               # when it came (time.monotonic())
        self.waves = {}              # wave tag -> bytes (0..255 per 1/16 beat)
        self.frame = None            # (kind, bytes, counter) of the Sample's screen
        self.want_frame = False
        self.fails = 0
        self.ms = 0.0                # how long the last answer took (for CONSOLE_WIDE_DEBUG)
        threading.Thread(target=self._run, daemon=True).start()

    def _get(self, path, timeout=1.0):
        with urllib.request.urlopen(HOST + path, timeout=timeout) as r:
            return r.read()

    def _run(self):
        while True:
            t0 = time.monotonic()
            try:
                st = json.loads(self._get("/wide"))
                self.ms = (time.monotonic() - t0) * 1000
                self.state, self.got, self.fails = st, time.monotonic(), 0
                for tr in st.get("tracks", []):
                    for tag in tr.get("waves", []):
                        if tag not in self.waves and not tag.endswith(":0"):
                            self.waves[tag] = self._get("/wave/" + tag, 2.0)
                if len(self.waves) > 64:                  # (old tags: drop all, the current ones come back)
                    keep = {tag for tr in st.get("tracks", []) for tag in tr.get("waves", [])}
                    self.waves = {k: v for k, v in self.waves.items() if k in keep}
                if self.want_frame and (self.frame is None or self.frame[2] != st.get("frame_n")
                                        or st.get("wide") in ("other", "menu")):
                    b = self._get("/frame")
                    if len(b) > 4:
                        self.frame = (b[:4], b[4:], st.get("frame_n"))
            except Exception:                             # noqa: BLE001
                self.fails += 1
                if self.fails > 3:
                    self.state = None
                time.sleep(0.5)
            time.sleep(max(0.0, 1 / 15 - (time.monotonic() - t0)))


# ------------------------------------------------------------------ the pages

def header(p, left, st):
    p.text(24, 10, 16, WHITE, left)
    right = "%s   %s BPM" % (st.get("position", ""), _bpm(st))
    p.text(W - 24, 10, 16, G6, right, "right")


def _bpm(st):
    b = st.get("bpm", 120)
    return ("%.1f" % b).rstrip("0").rstrip(".")


def playhead(st, got):
    """Where the tape is now, in beats (moved on from the last answer while playing)."""
    P = float(st.get("pos", 0.0))
    if st.get("playing"):
        P += min(0.5, time.monotonic() - got) * float(st.get("bpm", 120)) / 60.0
    return P


def wave_max(lv, b0, b1, res):
    i0, i1 = max(0, int(b0 * res)), min(len(lv), max(int(b0 * res) + 1, int(b1 * res)))
    return max(lv[i0:i1]) if i1 > i0 else 0


def draw_tape(p, st, link, lock=False, x0=64, x1=W - 40, y0=26, y1=354, footer=True):
    """The 8 tracks across the screen; the playhead in the middle, the tape moving under it (as on the Sample)."""
    tracks = st.get("tracks") or []
    bar = float(st.get("bar", 4)) or 4.0
    span = float(st.get("zoom", 4)) * bar
    P = playhead(st, link.got)
    ppb = (x1 - x0) / span
    mid = x0 + (x1 - x0) / 2
    a, b = P - span / 2, P + span / 2
    res = int(st.get("res", 16))
    # the ruler, top and bottom
    k = math.floor(a / bar)
    while k * bar <= b:
        x = mid + (k * bar - P) * ppb
        if k >= 0 and x0 <= x <= x1:
            for yy in (y0 - 20, y1 + 2):
                p.line(x, yy, x, yy + 12, GREY, 2)
                p.text(x + 6, yy - 2, 14, GREY, str(k + 1))
        for q in range(1, int(bar)):
            xq = mid + (k * bar + q - P) * ppb
            if k >= 0 and x0 <= xq <= x1:
                for yy in (y0 - 20, y1 + 2):
                    p.line(xq, yy + 8, xq, yy + 12, DIM, 2)
        k += 1
    loop = st.get("loop")
    if loop:
        la, lb = mid + (loop[0] - P) * ppb, mid + (loop[1] - P) * ppb
        la, lb = max(x0, la), min(x1, lb)
        if lb > la:
            p.fill(la, y0 - 4, lb - la, 3, AMBER if st.get("loop_on") else G3)
    n = 8
    gap = 4
    lh = (y1 - y0 - (n - 1) * gap) / n
    for i, t in enumerate(tracks[:8]):
        y = y0 + i * (lh + gap)
        sel = t.get("selected")
        col, dark = TRK[i], TRKD[i]
        if not t.get("audible", True):
            col, dark = mix(col, BLK, 0.55), mix(dark, BLK, 0.55)
        p.text(x0 - 46, y + lh / 2 - 15, 28, col, str(i + 1))
        if t.get("armed"):
            p.fill(x0 - 12, y + 2, 5, lh - 4, RED)
        p.frame(x0, y, x1 - x0, lh, WHITE if sel else G4, 2)
        waves = [link.waves.get(tag) for tag in t.get("waves", [])]
        halves = 2 if t.get("stereo") and len(waves) > 1 else 1
        for bx in t.get("boxes", []):
            ca, cz = mid + (bx[0] - P) * ppb, mid + (bx[1] - P) * ppb
            if cz < x0 or ca > x1:
                continue
            ca, cz = max(x0 + 4, ca + 2), min(x1 - 4, cz - 2)
            p.fill(ca, y + 5, cz - ca, lh - 10, dark)
            for sd in range(halves):
                lv = waves[sd] if sd < len(waves) else None
                if not lv:
                    continue
                hh = (lh - 14) / halves
                cy = y + 7 + sd * hh + hh / 2
                xx = ca + 3
                while xx < cz - 3:
                    m = wave_max(lv, P + (xx - mid) / ppb, P + (xx + 3 - mid) / ppb, res)
                    v = max(1.0, m / 255.0 * (hh / 2 - 1))
                    p.line(xx, cy - v, xx, cy + v, col, 2)
                    xx += 3
        if t.get("muted"):
            p.text(x1 - 8, y + 6, 12, GREY, "MUTE", "right")
        elif t.get("solo"):
            p.text(x1 - 8, y + 6, 12, WHITE, "SOLO", "right")
        lvl = float(t.get("peak") or 0.0) if t.get("armed") else float(t.get("vol", 0.0))
        p.fill(x1 + 10, y, 8, lh, G1)
        p.fill(x1 + 10, y + lh - int(lh * min(1.0, lvl)), 8, int(lh * min(1.0, lvl)), RED if lvl > 0.95 else col)
    p.line(mid, y0 - 6, mid, y1, WHITE, 2)
    if st.get("recording"):
        p.fill(mid - 6, y0 - 12, 12, 8, RED)
    if footer:
        sel = next((t for t in tracks if t.get("selected")), tracks[0] if tracks else {})
        pan = float(sel.get("pan", 0.0))
        pan_t = "C" if abs(pan) < 0.05 else ("L" if pan < 0 else "R") + str(int(round(abs(pan) * 100)))
        left = "T%s   VOL %d   PAN %s" % (sel.get("n", 1), int(round(float(sel.get("vol", 0)) * 100)), pan_t)
        if sel.get("input"):
            left += "   IN " + str(sel["input"]).upper()
        p.text(24, H - 24, 18, WHITE, left)
        right = "%s   %s BPM" % (st.get("position", ""), _bpm(st))
        if lock:
            right = "TAPE LOCK   " + right
        p.text(W - 24, H - 24, 18, AMBER if lock else WHITE, right, "right")


def draw_view(p, v, x, y, w, h):
    """SCULPT's picture above its settings: the source with its grains, the filter, the reverb tail, the modulators."""
    p.frame(x, y, w, h, G2, 2)
    k = v.get("kind")
    mid = y + h / 2
    if k == "sample":
        peaks = v.get("peaks") or []
        if not peaks:
            p.text(x + w / 2, mid - 8, 14, DIM, {"RECORD": "HOLD A PAD TO RECORD", "LIVE": "THE INPUT, AS IT COMES IN"}.get(
                str(v.get("src")), "PUSH THE WHEEL: PICK A SAMPLE"), "center")
            return
        n = len(peaks)
        cx = x + int(float(v.get("pos", 0)) * (w - 1))
        half = max(4, int(float(v.get("size", 0.5)) * w * 0.25))
        for i in range(0, w - 2, 2):
            a = max(1.0, peaks[min(n - 1, i * n // w)] / 100.0 * (h / 2 - 8))
            lit = cx - half <= x + i < cx + half
            p.line(x + 1 + i, mid - a, x + 1 + i, mid + a, G6 if lit else G3, 2)
        p.line(cx, y + 4, cx, y + h - 4, WHITE, 2)
        p.text(x + 8, y + 6, 12, G6, "GRAINS")
    elif k == "filter":
        cut, res = float(v.get("cut", .5)), float(v.get("res", 0))
        pts = []
        for i in range(0, w - 4, 3):
            t = i / (w - 4)
            if v.get("tuned"):
                r = sum((0.25 + cut * 0.75) ** (hn - 1) * math.exp(-((t - (0.35 + math.log2(hn) * 0.1)) / (0.004 + 0.02 * (1 - res))) ** 2)
                        for hn in range(1, 5))
            else:
                dist = (t - cut) / 0.08
                base = 1.0 / (1.0 + math.exp(max(-30, min(30, dist * 1.5))))
                r = {0: base, 1: math.exp(-(dist / 1.5) ** 2), 2: 1.0 - base}.get(int(v.get("type", 0)), base) * 0.6 \
                    + res * math.exp(-dist ** 2) * 0.5
            pts.append((x + 2 + i, y + h - 6 - max(0.0, min(1.0, r)) * (h - 12)))
        for a, b in zip(pts, pts[1:]):
            p.line(a[0], a[1], b[0], b[1], AMBER, 3)
        p.text(x + 8, y + 6, 12, G6, "TUNED TO THE NOTE" if v.get("tuned") else "FILTER")
    elif k == "space":
        amt, dec = float(v.get("amt", 0)), float(v.get("dec", 0))
        rnd = random.Random(5)
        for i in range(0, w - 4, 4):
            a = math.exp(-i / (20.0 + dec * 160.0) * 0.5) * (h / 4 - 4) * (0.6 + 0.4 * rnd.random()) * (0.3 + 0.7 * amt)
            p.line(x + 2 + i, y + h / 4 - a, x + 2 + i, y + h / 4 + a, WHITE if i < 16 else G5, 3)
        att, rel = 0.001 + float(v.get("att", 0)) ** 2 * 2.0, 0.01 + float(v.get("rel", 0)) ** 2 * 4.0
        total = att + 0.5 + rel
        pts = []
        for i in range(0, w - 4, 3):
            t = i / (w - 4) * total
            e = t / att if t < att else 1.0 if t < att + 0.5 else math.exp(-(t - att - 0.5) / max(0.002, rel / 4.0))
            pts.append((x + 2 + i, y + h - 8 - min(1.0, e) * (h / 2 - 14)))
        for a, b in zip(pts, pts[1:]):
            p.line(a[0], a[1], b[0], b[1], AMBER, 3)
        p.text(x + 8, y + 6, 12, G6, "TAIL AND ENVELOPE")
    elif k == "mod":
        lh = h // 4
        for j, lane in enumerate(v.get("lanes") or []):
            on = j in (v.get("lit") or [])
            ly = y + j * lh
            p.text(x + 8, ly + 6, 12, WHITE if on else DIM, "%d %s" % (j + 1, (v.get("shapes") or [""] * 4)[j]))
            pts = [(x + w - len(lane) * 2 + i * 2, ly + lh - 4 - (max(-1.0, min(1.0, val)) + 1) * 0.5 * (lh - 8)) for i, val in enumerate(lane)]
            for a, b in zip(pts, pts[1:]):
                if a[0] >= x + 110:
                    p.line(a[0], a[1], b[0], b[1], AMBER if on else G4, 2)



def draw_sound(p, st):
    s = st.get("sound") or {}
    pages = s.get("pages") or []
    tab = int(s.get("tab", 0))
    title = str(s.get("title", "")).upper()
    header(p, "PAGE %d/%d   %s %d   %s" % (tab + 1, max(1, len(pages)), title, s.get("slot", 1),
                                         pages[tab] if tab < len(pages) else ""), st)
    size = 64
    while size > 28 and p.width(size, title) > 560:
        size -= 4
    p.text(22, 34, size, WHITE, title)
    # the page tabs (as many as fit, the one shown among them)
    x, first = 620, max(0, min(tab - 2, len(pages) - 5))
    for k in range(first, len(pages)):
        name = str(pages[k]).upper()
        w = p.width(16, name)
        if x + w > W - 24:
            break
        p.text(x, 66, 16, AMBER if k == tab else G5, name)
        if k == tab:
            p.fill(x, 90, w, 3, AMBER)
        x += w + 28
    p.band(112)
    knobs = s.get("knobs") or []
    pads = s.get("pads")
    if pads:                                              # a drum machine: its voices down the left
        for i, pd in enumerate(pads[:16]):
            col, row = i % 4, i // 4
            px, py = 22 + col * 122, 160 + row * 52
            hit = float(pd.get("hit", 9)) < 0.15
            p.fill(px, py, 114, 44, AMBER if hit else (G4 if pd.get("on") else G2))
            p.text(px + 6, py + 14, 12, BLK if hit else (WHITE if pd.get("on") else GREY), str(pd.get("name", ""))[:12])
    elif s.get("view"):                                   # SCULPT: its picture for the page
        draw_view(p, s["view"], 22, 160, 480, 200)
    else:                                                 # a synth: the turned setting, big
        turned = next((k for k in knobs if k.get("turning")), knobs[0] if knobs else None)
        if turned:
            p.text(22, 160, 16, AMBER, str(turned.get("label", "")).upper())
            vs = 72
            while vs > 30 and p.width(vs, turned.get("text", "")) > 470:
                vs -= 6
            p.text(22, 190, vs, WHITE, str(turned.get("text", "")))
            f = float(turned.get("frac", 0))
            p.fill(22, 320, 460, 12, G2)
            p.fill(22, 320, int(460 * f), 12, AMBER)
            if s.get("octave"):
                p.text(22, 350, 14, G6, "OCTAVE %+d" % s["octave"])
    for k in knobs[:8]:
        i = int(k.get("n", 1)) - 1
        col, row = i % 4, i // 4
        x, y = 540 + col * 172, 162 + row * 116
        on = bool(k.get("turning"))
        label = str(k.get("label", "")).upper()
        p.text(x, y, 14, AMBER if on else GREY, label[:14])
        val = str(k.get("text", ""))
        vs = 36 if on else 30
        while vs > 14 and p.width(vs, val) > 150:
            vs -= 4
        p.text(x, y + 24, vs, WHITE if on else GREY, val)
        f = float(k.get("frac", 0))
        p.fill(x, y + 78, 144, 8, G2)
        if k.get("choice") and k.get("options", 0) > 1:
            n = int(k["options"])
            w = 144 / n
            at = int(k.get("at", 0))
            for j in range(n):
                p.fill(x + j * w, y + 78, max(1, w - 2), 8, (AMBER if on else G6) if j == at else G3)
        else:
            p.fill(x, y + 78, int(144 * f), 8, AMBER if on else G5)
        if "mod" in k:
            mx = x + int(144 * float(k["mod"]))
            p.fill(mx - 1, y + 74, 3, 16, WHITE)


def lane_step(live, lane, trip, got, st):
    """The step a lane is playing (worked out here between answers, as the phone page does)."""
    if not st.get("playing") or live.get("clock") is None or not lane.get("straight", True) or not lane.get("length"):
        return None
    beats = float(live["clock"]) + min(0.5, time.monotonic() - got) * float(st.get("bpm", 120)) / 60.0
    length = int(lane["length"])
    n = length - length // 4 if trip else length
    k = math.floor((beats - float(live.get("anchor", 0))) * float(lane.get("spb", 4)) * (0.75 if trip else 1) + 1e-6)
    a = k % max(1, n)
    return a + a // 3 if trip else a


def draw_seq(p, st, link):
    static = st.get("seq_static") or {}
    live = st.get("seq") or {}
    lanes = static.get("lanes") or []
    title = str(static.get("title", "")).upper()
    sel = int(live.get("lane") or 0)
    first = int(live.get("first") or 0)                   # (the 16 steps shown: the page the Sample is on)
    header(p, "SEQ   %s   LANE %d/%d" % (title, sel + 1, len(lanes)), st)
    name = str(lanes[sel]["name"]).upper() if sel < len(lanes) else title
    p.text(22, 30, 40, WHITE, name)
    pat = "PAT %s" % live.get("pattern", 1)
    if live.get("queued"):
        pat += " > %s" % live["queued"]
    p.text(W - 30, 36, 28, AMBER, pat, "right")
    trip = bool(static.get("trip"))
    gx, cw = 170, 66
    held = set(live.get("selected") or [])
    for s_ in range(16):                                   # the step numbers, above the lanes
        if first + s_ < max([int(l.get("length", 16)) for l in lanes] or [16]):
            p.text(gx + s_ * cw + (cw - 6) / 2, 92, 11, WHITE if s_ % 4 == 0 else G5, str(first + s_ + 1), "center")
    for li, lane in enumerate(lanes[:8]):                  # every lane stays where it is; the selected one is lit
        y = 108 + li * 30
        on = li == sel
        ci = li % 8
        if on:
            p.frame(10, y - 3, W - 20, 32, AMBER, 2)
        p.text(22, y + 7, 14, TRK[ci] if on else mix(TRK[ci], BLK, 0.35), str(lane.get("name", "")).upper()[:12])
        length = int(lane.get("length", 16))
        at = lane_step(live, lane, trip, link.got, st)
        if at is None and on and isinstance(live.get("at"), int):
            at = live["at"]
        steps = lane.get("steps") or []
        for s_ in range(16):
            k = first + s_
            x = gx + s_ * cw
            if k >= length:                                # past the lane's end: dark, empty
                p.frame(x, y, cw - 6, 26, G1, 1)
                continue
            p.fill(x, y, cw - 6, 26, G2 if (s_ // 4) % 2 == 0 else G1)
            st_ = steps[k] if k < len(steps) else [0, 0]
            if st_[0]:
                vel = int(st_[1]) if len(st_) > 1 else 100
                v = 1.0 if vel <= 0 else max(0.2, vel / 127.0)
                p.fill(x, y + 26 - int(26 * v), cw - 6, int(26 * v), TRK[ci] if on else TRKD[ci])
                if len(st_) > 2 and st_[2]:
                    p.fill(x + 3, y + 3, 5, 5, AMBER)      # (a chance on this step)
            if on and k in held:
                p.frame(x - 2, y - 2, cw - 2, 30, AMBER, 2)
            if at is not None and k == at:
                p.frame(x - 1, y - 1, cw - 4, 28, WHITE, 2)
    p.fill(0, 352, W, 3, WHITE)
    if sel < len(lanes):
        lane = lanes[sel]
        info = (("LENGTH", lane.get("length", 16)), ("RATE", lane.get("rate", "")), ("HITS", lane.get("hits", 0) or "OFF"),
                ("PATTERN", live.get("pattern", 1)))
        for k, (n, v) in enumerate(info):
            p.text(22 + k * 170, 360, 12, GREY, n)
            p.text(22 + k * 170, 374, 20, WHITE, str(v).upper())
    if live.get("rec"):
        p.text(W - 24, 374, 20, RED, "REC", "right")


def draw_mixer(p, st):
    header(p, "MIXER", st)
    p.text(22, 34, 52, WHITE, "MIX")
    chans = st.get("mix") or []
    slot = int(st.get("slot") or 0)
    for k in range(8):
        c = chans[k] if k < len(chans) else {"name": ""}
        x, y = 22 + k * 156, 100
        empty = not c.get("name")
        sel = (k + 1) == slot
        p.frame(x, y, 146, 290, WHITE if sel else (G2 if empty else G4), 2)
        p.text(x + 10, y + 8, 30, TRK[k] if not empty else G3, str(k + 1))
        p.text(x + 44, y + 16, 14, (WHITE if sel else GREY) if not empty else G3, (c.get("name") or "EMPTY")[:9])
        if empty:
            continue
        vol = max(0.0, min(1.0, float(c.get("vol", 0))))
        fh = int(200 * vol)
        p.fill(x + 14, y + 56, 50, 200, G1)
        p.fill(x + 14, y + 256 - fh, 50, fh, TRK[k] if sel else TRKD[k])
        p.text(x + 39, y + 262, 18, WHITE, "%d" % round(vol * 100), "center")
        if c.get("mute"):
            p.text(x + 80, y + 60, 14, RED, "MUTE")
        pan = float(c.get("pan", 0.0))
        p.text(x + 80, y + 90, 12, GREY, "PAN")
        p.text(x + 80, y + 106, 16, WHITE, "C" if abs(pan) < 0.05 else ("L" if pan < 0 else "R") + str(int(round(abs(pan) * 100))))
        p.fill(x + 80, y + 140, 52, 4, G2)
        p.fill(x + 80 + int((pan + 1) / 2 * 46), y + 134, 6, 16, WHITE)


def draw_frame(p, st, link, lock):
    """Any other page: the Sample's own screen made bigger in the middle, the tape small on either side."""
    fr = link.frame
    fw, fh = 534, 400
    fx = (W - fw) // 2
    if fr is not None:
        kind, data, _n = fr
        im = None
        try:
            if kind == b"RGB3" and len(data) >= 320 * 240 * 3:
                im = Image.frombytes("RGB", (320, 240), data[:320 * 240 * 3])
            elif kind == b"BIT1" and len(data) >= 128 * 64 // 8:
                im = Image.frombytes("1", (128, 64), data[:1024]).convert("RGB")
                fh2 = int(fw * 64 / 128)
                p.im.paste(im.resize((fw, fh2), Image.NEAREST), (fx, (H - fh2) // 2))
                im = False
        except Exception:                                 # noqa: BLE001
            im = None
        if im:
            p.im.paste(im.resize((fw, fh), Image.NEAREST), (fx, 0))
    # either side: the song, where the tape is, its tracks
    p.text(20, 14, 16, WHITE, "CONSOLE")
    p.text(20, 40, 14, G6, str(st.get("song") or ""))
    p.text(20, 300, 30, WHITE, st.get("position", ""))
    p.text(20, 340, 16, G6, "%s BPM" % _bpm(st))
    if st.get("recording"):
        p.fill(20, 372, 12, 12, RED)
        p.text(40, 370, 14, RED, "REC")
    elif st.get("playing"):
        p.text(20, 370, 14, G6, "PLAY")
    tracks = st.get("tracks") or []
    total = max(float(st.get("length", 0) or 0), 8.0)
    xr0, xr1 = fx + fw + 36, W - 20
    P = playhead(st, link.got)
    for i, t in enumerate(tracks[:8]):
        y = 70 + i * 26
        p.text(xr0 - 16, y + 2, 12, TRK[i], str(i + 1))
        p.fill(xr0, y, xr1 - xr0, 18, G1)
        for bx in t.get("boxes", []):
            a = xr0 + bx[0] / total * (xr1 - xr0)
            w = max(2, (bx[1] - bx[0]) / total * (xr1 - xr0))
            p.fill(a, y + 3, min(w, xr1 - a), 12, TRKD[i] if t.get("audible", True) else G2)
        if t.get("selected"):
            p.frame(xr0 - 2, y - 2, xr1 - xr0 + 4, 22, WHITE, 1)
    px = xr0 + min(1.0, P / total) * (xr1 - xr0)
    p.line(px, 64, px, 64 + 8 * 26, WHITE, 2)
    p.text(xr0, 14, 16, AMBER if lock else G5, "TAP: TAPE" if not lock else "TAPE LOCK")


def draw_waiting(p, dots):
    p.text(W // 2, 120, 64, WHITE, "CONSOLE", "center")
    p.band(230)
    p.text(W // 2, 290, 20, G6, "PLUG IN THE SAMPLE" + "." * dots, "center")
    p.text(W // 2, 330, 14, DIM, "USB-C ON THE SAMPLE  ->  A USB PORT ON THE PI", "center")


DESIGNED = ("tape", "sound", "seq", "mixer")


def which(st, lock):
    if lock:
        return "tape"
    w = st.get("wide", "other")
    if w == "sound" and (st.get("sound") or {}).get("knobs") is not None and not st["sound"].get("error"):
        return "sound"
    if w == "seq" and (st.get("seq_static") or {}).get("kind") == "drums" and (st.get("seq_static") or {}).get("lanes"):
        return "seq"
    if w == "mixer" and st.get("mix"):
        return "mixer"
    if w == "tape" and st.get("tracks"):
        return "tape"
    return "frame"


def render(st, link, lock, dots=0):
    p = Pen()
    if st is None:
        draw_waiting(p, dots)
        return p.im
    page = which(st, lock)
    link.want_frame = page == "frame"
    if page == "tape":
        draw_tape(p, st, link, lock)
    elif page == "sound":
        draw_sound(p, st)
    elif page == "seq":
        draw_seq(p, st, link)
    elif page == "mixer":
        draw_mixer(p, st)
    else:
        draw_frame(p, st, link, lock)
    msg = st.get("message")
    if msg:                                               # Console's short messages, over the page
        w = p.width(20, msg) + 40
        p.fill((W - w) / 2, H / 2 - 26, w, 52, BLK)
        p.frame((W - w) / 2, H / 2 - 26, w, 52, AMBER, 2)
        p.text(W / 2, H / 2 - 12, 20, WHITE, str(msg).upper(), "center")
    return p.im


# ------------------------------------------------------------------ the screen

class Screen:
    """The Pi's screen, drawn straight into its framebuffer (/dev/fb0): no desktop, no OpenGL needed."""

    def __init__(self, dev="/dev/fb0"):
        import mmap
        import numpy as np
        self.np = np
        base = "/sys/class/graphics/%s/" % os.path.basename(dev)
        self.w, self.h = (int(v) for v in open(base + "virtual_size").read().split(","))
        self.bpp = int(open(base + "bits_per_pixel").read())
        self.stride = int(open(base + "stride").read())
        self.fd = os.open(dev, os.O_RDWR)
        self.mem = mmap.mmap(self.fd, self.stride * self.h)
        self.rot = int(os.environ.get("CONSOLE_WIDE_ROTATE", "0") or 0)
        if not self.rot and self.h > self.w:
            self.rot = 90                                  # (a screen standing up: the drawing turned to fit it)
        self._quiet_console()

    def _quiet_console(self):
        """Stop the text console drawing (its cursor, its login prompt) over us."""
        try:
            import fcntl
            self.tty = os.open("/dev/tty1", os.O_RDWR)
            fcntl.ioctl(self.tty, 0x4B3A, 1)              # KDSETMODE, KD_GRAPHICS
        except OSError:
            pass

    def show(self, im):
        np = self.np
        if self.rot:
            im = im.rotate(self.rot, expand=True)
        if im.size != (self.w, self.h):
            im = im.resize((self.w, self.h))
        a = np.asarray(im, dtype=np.uint8)
        if self.bpp == 32:
            px = np.empty((self.h, self.w, 4), np.uint8)
            px[..., 0], px[..., 1], px[..., 2], px[..., 3] = a[..., 2], a[..., 1], a[..., 0], 255
            row = self.w * 4
        else:                                              # 16 bits: RGB565
            r, g, b = a[..., 0].astype(np.uint16), a[..., 1].astype(np.uint16), a[..., 2].astype(np.uint16)
            px = (((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)).astype("<u2")
            row = self.w * 2
        buf = px.tobytes()
        if self.stride == row:
            self.mem[:len(buf)] = buf
        else:
            for y in range(self.h):
                self.mem[y * self.stride:y * self.stride + row] = buf[y * row:(y + 1) * row]


class Taps:
    """Touches on the screen (any input device that reports a touch or a click), counted on their own thread."""

    def __init__(self):
        self.n = 0
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        import glob
        import select
        import struct
        fmt = "llHHi"
        size = struct.calcsize(fmt)
        fds = {}
        last = 0.0
        while True:
            for path in glob.glob("/dev/input/event*"):
                if path not in fds.values():
                    try:
                        fds[os.open(path, os.O_RDONLY | os.O_NONBLOCK)] = path
                    except OSError:
                        pass
            ready, _, _ = select.select(list(fds), [], [], 2.0)
            for fd in ready:
                try:
                    data = os.read(fd, size * 64)
                except OSError:
                    os.close(fd)
                    fds.pop(fd, None)
                    continue
                for i in range(0, len(data) - size + 1, size):
                    _s, _u, typ, code, val = struct.unpack(fmt, data[i:i + size])
                    if typ == 1 and code in (330, 272) and val == 1:     # BTN_TOUCH, BTN_LEFT: down
                        now = time.monotonic()
                        if now - last > 0.35:                            # (one tap can come as both)
                            self.n += 1
                        last = now


DEBUG = bool(os.environ.get("CONSOLE_WIDE_DEBUG"))


def run():
    ms_draw = 0
    screen = Screen()
    taps = Taps()
    link = Link()
    seen = 0
    lock = False
    while True:
        t0 = time.monotonic()
        if taps.n != seen:
            if (taps.n - seen) % 2:
                lock = not lock
            seen = taps.n
        im = render(link.state, link, lock, int(t0 * 2) % 4)
        if DEBUG:
            dd = ImageDraw.Draw(im)
            dd.rectangle([400, 372, 880, 399], fill=(0, 0, 0), outline=(255, 255, 0))       # (a box of its own, over whatever is there)
            dd.text((410, 380), "ask %dms (sample %dms)  draw %dms  %s" % (link.ms, (link.state or {}).get("ms", 0), ms_draw, link.state.get("wide") if link.state else "-"), fill=(255, 255, 0), font=F(14))
        screen.show(im)
        ms_draw = (time.monotonic() - t0) * 1000
        time.sleep(max(0.0, 1 / 30 - (time.monotonic() - t0)))


def test(out):
    """Every page from made-up data, into PNGs (no Sample, no screen)."""
    import random
    rnd = random.Random(1)

    class L:
        got = time.monotonic()
        waves = {}
        frame = None
        want_frame = False
    link = L()
    for c in range(16):
        link.waves["%d:1" % c] = bytes(int(255 * abs(math.sin(i / 23 + c)) * rnd.random()) for i in range(16 * 400))
    tracks = []
    for t in range(8):
        boxes = [[2 + t, 30 + 3 * t, 0]] if t not in (4, 7) else []
        tracks.append({"n": t + 1, "selected": t == 3, "armed": t == 0, "audible": True, "muted": t == 6, "solo": False,
                       "stereo": t in (1, 2), "vol": 0.8 - t * 0.05, "pan": 0.0, "input": "SCULPT 1" if t == 0 else "",
                       "peak": 0.6, "boxes": boxes, "waves": ["%d:1" % (2 * t), "%d:1" % (2 * t + 1)]})
    base = {"pos": 18.0, "playing": False, "recording": False, "bpm": 120.0, "bar": 4, "unit": 1, "position": "005.3.1",
            "length": 64, "zoom": 4, "res": 16, "loop": [16, 24], "loop_on": True, "song": "SONG 6", "tracks": tracks,
            "message": "", "slot": 1,
            "mix": [{"n": i + 1, "name": n, "vol": v, "pan": pn, "mute": i == 3} for i, (n, v, pn) in
                    enumerate([("SCULPT", .8, 0), ("CW-78", .65, -.3), ("OB-XD", .7, .4), ("CATCH", .5, 0),
                               ("", 0, 0), ("", 0, 0), ("", 0, 0), ("", 0, 0)])]}
    knobs = [{"n": i + 1, "label": l, "text": v, "frac": f, "turning": i == 0, "choice": False}
             for i, (l, v, f) in enumerate([("POSITION", "35%", .35), ("SIZE", "60%", .6), ("TUNE", "+0", .5),
                                            ("DENSITY", "70%", .7), ("TEXTURE", "50%", .5), ("SPREAD", "40%", .4),
                                            ("FEEDBACK", "20%", .2), ("MIX", "100%", 1.0)])]
    lanes = []
    for li, nm in enumerate(["BASS DRUM", "SNARE", "RIM", "CLAP", "CL HAT", "OP HAT", "COWBELL", "CYMBAL"]):
        ln = 7 if li == 1 else 16
        lanes.append({"name": nm, "length": ln, "rate": "1/16", "spb": 4, "hits": 0, "straight": True,
                      "steps": [[1 if (rnd.random() < 0.3 or (li == 0 and s % 4 == 0)) else 0, rnd.randint(40, 127), 0, 1, 0, 0]
                                for s in range(ln)]})
    pages = {
        "tape": dict(base, wide="tape"),
        "sound": dict(base, wide="sound", sound={"title": "SCULPT", "slot": 1, "pages": ["SAMPLE", "FILTER", "SPACE", "MORE",
                                                                                      "MOD 1-2", "MOD 3-4", "LFO 1", "LFO 2"],
                                                  "tab": 0, "knobs": knobs, "synth": True,
                                                  "view": {"kind": "sample", "peaks": [int(100 * abs(math.sin(i / 20)) * rnd.random()) for i in range(240)], "pos": .35, "size": .6, "src": "SAMPLE"}}),
        "seq": dict(base, wide="seq", playing=True, seq_static={"kind": "drums", "title": "CW-78", "lanes": lanes, "trip": False},
                    seq={"pattern": 1, "clock": 11.0, "anchor": 0.0, "lane": 0, "first": 0, "selected": []}),
        "mixer": dict(base, wide="mixer"),
        "other": dict(base, wide="other"),
    }
    stem = out[:-4] if out.endswith(".png") else out
    for name, st in pages.items():
        render(st, link, False).save("%s-%s.png" % (stem, name))
    render(None, link, False, 3).save("%s-waiting.png" % stem)
    print("saved %s-*.png" % stem)


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--test":
        test(sys.argv[2])
    else:
        run()
