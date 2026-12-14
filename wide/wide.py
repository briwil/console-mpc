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
import re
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

def _parse_img(txt):
    """The Sample's picture: 64 rows of 32 hex digits (128 pixels, one bit each) -> a PIL one-bit image."""
    try:
        rows = [r.strip() for r in txt.decode().split() if r.strip()]
        data = b"".join(bytes.fromhex(r) for r in rows[:64])
        if len(data) == 16 * 64:
            return Image.frombytes("1", (128, 64), data)
    except Exception:                                      # noqa: BLE001
        pass
    return None


class Link:
    """Asks the Sample for its state (and the waveforms, and its screen when that's wanted) on its own thread."""

    def __init__(self):
        self.state = None            # the latest /wide, or None while there's no Sample
        self.got = 0.0               # when it came (time.monotonic())
        self.waves = {}              # wave tag -> bytes (0..255 per 1/16 beat)
        self.imgs = {}               # picture id -> the Sample's 128 x 64 one-bit picture (as a PIL image), or None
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
                lat = self.ms / 2000                 # (about half the trip)
                now = time.monotonic()
                st["_clock_got"] = now - float(st.get("clock_age", st.get("age", 0))) - lat
                self.state, self.got, self.fails = st, now - float(st.get("age", 0)) - lat, 0
                for tr in st.get("tracks", []):
                    for tag in tr.get("waves", []):
                        if tag not in self.waves and not tag.endswith(":0"):
                            self.waves[tag] = self._get("/wave/" + tag, 2.0)
                ids = [s.get("id") for s in (st.get("make") or {}).get("slots", []) if s.get("id")]
                if (st.get("fx") or {}).get("img"):
                    ids.append(st["fx"]["img"])
                if (st.get("sound") or {}).get("insert"):
                    ids.append(st["sound"]["insert"]["img"])
                for iid in ids:
                    if iid not in self.imgs:
                        self.imgs[iid] = _parse_img(self._get("/img/" + iid, 2.0))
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


_ph = {"P": 0.0, "t": 0.0}


def playhead(st, got):
    """Where the tape is now, in beats (moved on from the last answer while playing). It never steps backwards
    for a small difference: it eases toward where the answers say it is, so it runs smoothly."""
    P = float(st.get("pos", 0.0))
    now = time.monotonic()
    if not st.get("playing"):
        _ph["P"], _ph["t"] = P, now
        return P
    rate = float(st.get("bpm", 120)) / 60.0
    P += min(2.0, now - got) * rate
    dt = min(0.2, now - _ph["t"]) if _ph["t"] else 0.0
    cur = _ph["P"] + dt * rate
    err = P - cur
    if abs(err) > 0.5:                    # (a jump: the tape was moved, or it looped)
        cur = P
    else:
        cur += err * min(1.0, dt * 4)    # (ease toward the answer)
    _ph["P"], _ph["t"] = cur, now
    return cur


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
    elif k == "catch":
        if v.get("rec") is not None:
            p.text(x + 12, mid - 14, 28, AMBER, "RECORDING  %.1f S" % float(v["rec"]))
            return
        if v.get("empty") or not v.get("peaks"):
            p.text(x + w / 2, mid - 8, 14, DIM, "EMPTY: HOLD THE PAD", "center")
            return
        pk = v["peaks"]
        n = len(pk)
        s0 = x + 1 + int(float(v["start"]) * (w - 3))
        s1 = x + 1 + max(int(float(v["start"]) * (w - 3)) + 2, int(float(v["end"]) * (w - 3)))
        for i in range(0, w - 2, 2):
            a = max(1.0, pk[min(n - 1, i * n // w)] / 100.0 * (h / 2 - 6))
            xx = x + 1 + i
            p.line(xx, mid - a, xx, mid + a, G6 if s0 <= xx <= s1 else G2, 2)
        p.line(s0, y + 3, s0, y + h - 3, WHITE, 2)
        p.line(s1, y + 3, s1, y + h - 3, WHITE, 2)
        dur = max(0.01, (float(v["end"]) - float(v["start"])) * float(v["secs"]))
        prev = None
        for i in range(0, s1 - s0 + 1, 3):                            # (the envelope: the attack, then the release the gate / loop modes fade out with)
            t = i / max(1, s1 - s0) * dur
            e = min(1.0, t / max(0.002, float(v["attack"])))
            e = min(e, max(0.0, min(1.0, (dur - t) / (max(0.005, float(v["release"])) if v.get("mode") else 0.01))))
            pt = (s0 + i, y + h - 6 - e * (h - 12))
            if prev:
                p.line(prev[0], prev[1], pt[0], pt[1], AMBER, 3)
            prev = pt
    elif k == "wave":
        hi, lo = v.get("hi") or [], v.get("lo") or []
        if not hi:
            p.text(x + w / 2, mid - 8, 14, DIM, "PUSH THE WHEEL: PICK A SAMPLE", "center")
            return
        n = len(hi)
        p.line(x + 2, mid, x + w - 2, mid, G3, 1)
        for i in range(0, w - 2, 2):
            j = min(n - 1, i * n // w)
            p.line(x + 1 + i, mid - max(1.0, hi[j] / 100.0 * (h / 2 - 6)), x + 1 + i, mid + max(1.0, lo[j] / 100.0 * (h / 2 - 6)), G6, 2)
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
    if s.get("view") and s["view"].get("kind") == "catch":
        draw_view(p, s["view"], 22, 160, 480, 200)        # CATCH: the take, as the Sample draws it (no pads)
    elif pads:                                            # a drum machine: its voices down the left
        top, ph = 160, 52
        if s.get("view"):                                 # the Sampler: the pad's sample above the pads
            draw_view(p, s["view"], 22, 156, 480, 44)
            top, ph = 206, 46
        for i, pd in enumerate(pads[:16]):
            col, row = i % 4, 3 - i // 4                      # (pad 1 bottom left, as on the Sample)
            px, py = 22 + col * 122, top + row * ph
            hit = float(pd.get("hit", 9)) < 0.15
            p.fill(px, py, 114, ph - 8, AMBER if hit else (G4 if pd.get("on") else G2))
            p.text(px + 6, py + (ph - 8) / 2 - 6, 12, BLK if hit else (WHITE if pd.get("on") else GREY), str(pd.get("name", ""))[:12])
    elif s.get("view") and s["view"].get("kind") != "catch":   # SCULPT, MrSample: the picture for the page
        draw_view(p, s["view"], 22, 160, 480, 200)
    else:                                                 # a synth with no picture: the page, big (the turned setting grows on the right)
        name = str(pages[tab]).upper() if tab < len(pages) else ""
        vs = 80
        while vs > 28 and p.width(vs, name) > 470:
            vs -= 6
        p.text(22, 176, 16, G6, "PAGE %d OF %d" % (tab + 1, max(1, len(pages))))
        p.text(22, 206, vs, WHITE, name)
        if s.get("octave"):
            p.text(22, 340, 18, AMBER, "OCTAVE %+d" % s["octave"])
    knob_cards(p, knobs)


_zoom = {"i": None, "z": 0.0, "t": 0.0}


def _dim(c, f):
    return (int(c[0] * f), int(c[1] * f), int(c[2] * f))


def knob_cards(p, knobs):
    """The 8 settings in two rows of four, settings 1-4 in the bottom row (as the pads sit). The one being turned or touched grows where it is,
    the ones in its row slide aside and all of them dim (as on the Sample); a moment after you let go it settles back."""
    now = time.monotonic()
    turned = next((int(k.get("n", 1)) - 1 for k in knobs[:8] if k.get("turning")), None)
    dt = max(0.0, min(0.2, now - _zoom["t"])) if _zoom["t"] else 0.0
    _zoom["t"] = now
    if turned is not None:
        _zoom["i"] = turned
    goal = 1.0 if turned is not None else 0.0
    _zoom["z"] += (goal - _zoom["z"]) * min(1.0, dt * 9)
    z = _zoom["z"] if _zoom["z"] > 0.01 else 0.0
    f = z * z * (3 - 2 * z)
    a = _zoom["i"] if z else None
    ac = (a % 4) if a is not None else None
    ar = (a // 4) if a is not None else None
    for k in knobs[:8]:
        i = int(k.get("n", 1)) - 1
        col, row = i % 4, i // 4
        x, y = 540 + col * 172, 162 + (1 - row) * 116
        if a is not None and i == a:
            continue                                   # (drawn last, over the others)
        if a is not None and row == ar:
            x += -10 * f if col < ac else 44 * f      # (the ones in its row make room)
        _card(p, k, x, y, 0.0, 1.0 - 0.65 * z, False)
    if a is not None:
        k = next((k for k in knobs[:8] if int(k.get("n", 1)) - 1 == a), None)
        if k is not None:
            x, y = 540 + (a % 4) * 172, 162 + (1 - a // 4) * 116
            _card(p, k, x - 6 * f, y - 6 * f, f, 1.0, True)


def _card(p, k, x, y, g, br, on):
    """One setting: its name, its value and its bar. g: how grown it is (0 normal .. 1 as big as it gets). on: the one turned."""
    label = str(k.get("label", "")).upper()
    p.text(x, y, int(14 + 6 * g), _dim(AMBER if on else GREY, br), label[:20])
    val = str(k.get("text", ""))
    bw = 144 + int(44 * g)
    vs = int(30 + 28 * g)
    while vs > 14 and p.width(vs, val) > bw + 10:
        vs -= 4
    p.text(x, y + 24 + int(8 * g), vs, _dim(WHITE if on else GREY, br), val)
    fr = float(k.get("frac", 0))
    bh = int(8 + 4 * g)
    by = y + 78 + int(18 * g)
    p.fill(x, by, bw, bh, _dim(G2, br))
    if k.get("choice") and k.get("options", 0) > 1:
        n = int(k["options"])
        sw = bw / n
        at = int(k.get("at", 0))
        for j in range(n):
            p.fill(x + j * sw, by, max(1, sw - 2), bh, _dim((AMBER if on else G6) if j == at else G3, br))
    else:
        p.fill(x, by, int(bw * fr), bh, _dim(AMBER if on else G5, br))
    if "mod" in k:
        mx = x + int(bw * float(k["mod"]))
        p.fill(mx - 1, by - 4, 3, bh + 8, _dim(WHITE, br))


def lane_step(live, lane, trip, got, st):
    """The step a lane is playing (worked out here between answers, as the phone page does)."""
    if not st.get("playing") or live.get("clock") is None or not lane.get("straight", True) or not lane.get("length"):
        return None
    cg = st.get("_clock_got", got)
    beats = float(live["clock"]) + min(2.0, time.monotonic() - cg) * float(st.get("bpm", 120)) / 60.0
    length = int(lane["length"])
    n = length - length // 4 if trip else length
    k = math.floor((beats - float(live.get("anchor", 0))) * float(lane.get("spb", 4)) * (0.75 if trip else 1) + 1e-6)
    a = k % max(1, n)
    return a + a // 3 if trip else a


def draw_notes(p, st, link, static, live):
    """A synth's sequencer (all notes in one pattern): a piano roll of the 16 steps shown. The scale's notes have a lighter row, the root a mark,
    a note is as tall as it is loud, the playing step has a white column and the steps held down / picked are outlined."""
    title = str(static.get("title", "")).upper()
    length = int(static.get("length", 16))
    first = int(live.get("first") or 0)
    header(p, "SEQ   %s   %s" % (title, "PER NOTE" if static.get("per_note") else "UNIFIED"), st)
    p.text(22, 30, 40, WHITE, title)
    pat = "PAT %s" % live.get("pattern", 1)
    if live.get("queued"):
        pat += " > %s" % live["queued"]
    p.text(W - 30, 36, 28, AMBER, pat, "right")
    notes_ = static.get("notes") or []
    pitches = [int(n[1]) for n in notes_]
    lo, hi = (min(pitches), max(pitches)) if pitches else (60, 72)
    lo, hi = lo - 1, hi + 1
    if hi - lo < 11:                                       # (at least an octave of rows)
        mid_ = (hi + lo) // 2
        lo, hi = mid_ - 6, mid_ + 5
    span = hi - lo + 1
    top, avail = 112, 236
    rh = max(4, min(22, avail // span))
    gx, cw = 170, 66
    degrees = set(static.get("degrees") or [])
    root = None
    for nm_i, nm in enumerate(("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")):
        if nm == static.get("root"):
            root = nm_i
    trip = bool(static.get("trip"))
    for s_ in range(16):
        k = first + s_
        if k < length:
            p.text(gx + s_ * cw + (cw - 6) / 2, 92, 11, WHITE if s_ % 4 == 0 else G5, str(k + 1), "center")
    names = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
    y_of = lambda pitch: top + (hi - pitch) * rh
    for pitch in range(lo, hi + 1):                        # the rows, high notes on top
        y = y_of(pitch)
        inscale = (pitch % 12) in degrees
        p.fill(gx, y, 16 * cw - 6, rh - 1, G2 if inscale else _dim(G1, 0.55))
        if rh >= 8 and (pitch % 12 == root or (inscale and rh >= 14)):
            p.text(22, y + rh / 2 - 5, 10 if rh < 12 else 12, AMBER if pitch % 12 == root else G5, "%s%d" % (names[pitch % 12], pitch // 12 - 1))
    for s_ in range(16):                                   # the beats: a slightly lighter line every 4 steps
        if s_ % 4 == 0:
            p.fill(gx + s_ * cw - 3, top, 2, span * rh, G3)
    held = set(live.get("selected") or []) | set(live.get("down") or [])
    for n in notes_:
        step, pitch, ln_, vel = int(n[0]), int(n[1]), int(n[2] or 1), int(n[3] or 100)
        s_ = step - first
        if s_ < -64 or s_ > 15 or step >= length or not (lo <= pitch <= hi):
            continue
        x = gx + max(0, s_) * cw
        wdt = min(16 - max(0, s_), max(1, ln_ if s_ >= 0 else ln_ + s_)) * cw - 6
        if s_ < 0 and ln_ + s_ <= 0:
            continue
        v = max(0.35, min(1.0, vel / 127.0))
        col = tuple(int(c * v) for c in AMBER) if step in held else tuple(int(c * v) for c in G6)
        p.fill(x, y_of(pitch), wdt, rh - 1, col)
        if len(n) > 4 and n[4]:
            p.fill(x + 3, y_of(pitch) + 2, 4, 4, AMBER)    # (a chance on this note)
    for s_ in range(16):
        k = first + s_
        if k in held and k < length:
            p.frame(gx + s_ * cw - 2, top - 2, cw - 2, span * rh + 3, AMBER, 2)
    lane = {"straight": bool(static.get("straight", True)), "length": length, "spb": static.get("spb", 4)}
    at = lane_step(live, lane, trip, link.got, st)
    if at is None and isinstance(live.get("at"), int):
        at = live["at"]
    if at is not None and first <= at < first + 16:
        p.frame(gx + (at - first) * cw - 2, top - 2, cw - 2, span * rh + 3, WHITE, 2)
    for pg in range((length + 15) // 16):                  # the pages of steps
        w_ = (16 * cw - 6 - 8 * ((length + 15) // 16 - 1)) / max(1, (length + 15) // 16)
        p.fill(gx + pg * (w_ + 8), 354, w_, 3, WHITE if pg == first // 16 else G2)
    p.fill(0, 358, W, 2, G3)
    info = (("LENGTH", length), ("RATE", static.get("rate", "")), ("SCALE", "%s %s" % (static.get("root", ""), static.get("scale", ""))),
            ("NOTES", len(notes_)))
    for k, (n_, v_) in enumerate(info):
        p.text(22 + k * 250, 360, 12, GREY, n_)
        p.text(22 + k * 250, 374, 20, WHITE, str(v_).upper())
    if live.get("rec"):
        p.text(W - 24, 374, 20, RED, "REC", "right")


def draw_seq(p, st, link):
    static = st.get("seq_static") or {}
    live = st.get("seq") or {}
    if static.get("kind") == "notes":
        draw_notes(p, st, link, static, live)
        return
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


CLOCK_FONT = "MuktaMalar-ExtraBold.ttf"
CLOCK_DIR = os.environ.get("CONSOLE_CLOCK_DIR", "/var/lib/console-wide")      # the clock's settings and uploaded fonts
CLOCK_FILE = os.path.join(CLOCK_DIR, "clock.json")
NEWS_FEEDS = [{"name": "NPR", "url": "https://feeds.npr.org/1001/rss.xml"},
              {"name": "BBC", "url": "https://feeds.bbci.co.uk/news/rss.xml"},
              {"name": "LA TIMES", "url": "https://www.latimes.com/world-nation/rss2.0.xml"},
              {"name": "HACKER NEWS", "url": "https://news.ycombinator.com/rss"}]
CLOCK_DEFAULT = {"font": CLOCK_FONT, "time_color": "#ffffff", "date_color": "#ffffff", "bg_color": "#000000",
                 "time_size": 90, "date_size": 18, "news_on": True, "clock_secs": 60, "news_secs": 20,
                 "feeds": NEWS_FEEDS, "date_font": CLOCK_FONT, "head_font": CLOCK_FONT, "source_font": CLOCK_FONT,
                 "head_color": "#ffffff", "source_color": "#ffffff", "head_size": 34, "source_size": 17, "news_align": "left",
                 "brightness": 100, "sleep_on": True, "sleep_from": "00:00", "sleep_to": "06:00"}
NEWS_FILE = os.path.join(CLOCK_DIR, "news.json")
NEWS_EVERY = 15 * 60          # seconds between fetching the feeds
_clock_fonts = {}
_clock_set = {"mtime": None, "set": dict(CLOCK_DEFAULT)}


def clock_settings():
    """The clock's look, from clock.json (written by the settings page, clockweb.py), read again when it changes."""
    try:
        m = os.path.getmtime(CLOCK_FILE)
    except OSError:
        m = None
    if m != _clock_set["mtime"]:
        s = dict(CLOCK_DEFAULT)
        if m is not None:
            try:
                with open(CLOCK_FILE) as f:
                    got = json.load(f)
                s.update({k: v for k, v in got.items() if k in CLOCK_DEFAULT})
                for k, was in (("head_color", "time_color"), ("source_color", "date_color")):
                    if k not in got and was in got:        # (saved before the headlines had colours of their own)
                        s[k] = got[was]
            except (OSError, ValueError):
                pass
        _clock_set.update(mtime=m, set=s)
    return _clock_set["set"]


def font_path(name):
    """A font by its file name: one uploaded on the settings page, or one of ours."""
    name = os.path.basename(str(name))
    for d in (os.path.join(CLOCK_DIR, "fonts"), os.path.join(HERE, "fonts")):
        if os.path.isfile(os.path.join(d, name)):
            return os.path.join(d, name)
    return os.path.join(HERE, "fonts", CLOCK_FONT)


def clock_font(name, size):
    f = _clock_fonts.get((name, size))
    if f is None:
        try:
            f = ImageFont.truetype(font_path(name), size)
        except OSError:
            f = ImageFont.truetype(os.path.join(HERE, "fonts", CLOCK_FONT), size)
        if len(_clock_fonts) > 200:
            _clock_fonts.clear()
        _clock_fonts[(name, size)] = f
    return f


def _rgb(c, default):
    try:
        c = str(c).lstrip("#")
        return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16))
    except (ValueError, IndexError):
        return default


def draw_waiting(p, dots, now=None, settings=None):
    """No Sample plugged in: a clock. The day and the date, small, and the time, big, beneath (12-hour). Its font, colours and
    sizes come from the settings page (clock.json): time_size is a share of the most that fits (the widest time, 12:58)."""
    s = settings or clock_settings()
    t = time.localtime(now)
    d = ImageDraw.Draw(p.im)
    d.rectangle((0, 0, W, H), fill=_rgb(s["bg_color"], BLK))
    d.fontmode = "L"                                       # (smooth type, unlike the pixel font)
    day = time.strftime("%A, %B ", t) + str(t.tm_mday)
    clock = "%d:%02d" % (t.tm_hour % 12 or 12, t.tm_min)
    font = s["font"]                                       # (the time's font; the date has its own)
    fd = clock_font(s.get("date_font", font), max(8, min(80, int(s["date_size"]))))
    bd = d.textbbox((0, 0), day, font=fd)
    hd, gap = bd[3] - bd[1], 22
    size = 640                                             # the most that fits (the widest, 12:58, sets it)
    while size > 100:
        ft = clock_font(font, size)
        bw = d.textbbox((0, 0), "12:58", font=ft)
        bt = d.textbbox((0, 0), clock, font=ft)
        if bw[2] - bw[0] <= W - 80 and hd + gap + (bt[3] - bt[1]) <= H - 40:
            break
        size -= 10
    ft = clock_font(font, max(20, int(size * max(20, min(100, int(s["time_size"]))) / 100)))
    bt = d.textbbox((0, 0), clock, font=ft)
    ht = bt[3] - bt[1]
    top = (H - (hd + gap + ht)) // 2
    d.text(((W - (bd[2] - bd[0])) // 2 - bd[0], top - bd[1]), day, fill=_rgb(s["date_color"], WHITE), font=fd)
    d.text(((W - (bt[2] - bt[0])) // 2 - bt[0], top + hd + gap - bt[1]), clock, fill=_rgb(s["time_color"], WHITE), font=ft)


def _wrap(d, text, font, width, lines=2):
    """text in at most `lines` lines of `width` pixels (the last one cut with an ellipsis)."""
    words, out, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if d.textlength(t, font=font) <= width:
            cur = t
            continue
        if cur:
            out.append(cur)
        cur = w
        if len(out) == lines:
            break
    if cur and len(out) < lines:
        out.append(cur)
    if len(out) == lines and " ".join(out) != " ".join(words):
        last = out[-1]
        while last and d.textlength(last + "…", font=font) > width:
            last = last[:-1]
        out[-1] = last.rstrip() + "…"
    return out


def draw_news(p, items, settings=None):
    """Three headlines, each under its source: their own fonts, colours, sizes and lining up (left, centre, right).
    Made smaller, if they must be, to fit the screen."""
    s = settings or clock_settings()
    d = ImageDraw.Draw(p.im)
    d.rectangle((0, 0, W, H), fill=_rgb(s["bg_color"], BLK))
    d.fontmode = "L"
    align = s.get("news_align", "left")
    hs0 = max(16, min(72, int(s.get("head_size", 34))))
    ss0 = max(10, min(40, int(s.get("source_size", 17))))
    for k in range(40):                                    # (a little smaller each time until it fits)
        f = 1 - k * 0.025
        fs = clock_font(s.get("source_font", s["font"]), max(8, int(ss0 * f)))
        fh = clock_font(s.get("head_font", s["font"]), max(12, int(hs0 * f)))
        blocks = [(it["source"].upper(), _wrap(d, it["title"], fh, W - 140)) for it in items[:3]]
        sh = d.textbbox((0, 0), "NPR", font=fs)[3]
        lh = d.textbbox((0, 0), "Hg", font=fh)[3] + 6
        heights = [sh + 8 + lh * len(l) for _, l in blocks]
        gap = max(10, int(26 * f))
        total = sum(heights) + gap * (len(blocks) - 1)
        if total <= H - 24:
            break

    def x_for(t, font):
        w = d.textlength(t, font=font)
        return 70 if align == "left" else int(W - 70 - w) if align == "right" else int((W - w) // 2)
    y = (H - total) // 2
    rows = []
    for (src, lines), h in zip(blocks, heights):
        d.text((x_for(src, fs), y), src, fill=_rgb(s.get("source_color", s["date_color"]), WHITE), font=fs)
        yy = y + sh + 8
        for ln in lines:
            d.text((x_for(ln, fh), yy), ln, fill=_rgb(s.get("head_color", s["time_color"]), WHITE), font=fh)
            yy += lh
        rows.append((y, y + h))
        y += h + gap
    return rows                                            # (where each headline is, top to bottom: for a tap)


def _plain(html):
    """Text from a bit of HTML (a feed's summary)."""
    import html as H
    return " ".join(H.unescape(re.sub(r"<[^>]+>", " ", html or "")).split())


def news_item(x):
    """A headline as {title, link, summary} (news.json from before kept titles only)."""
    if isinstance(x, str):
        return {"title": x, "link": "", "summary": ""}
    return {"title": str(x.get("title", "")), "link": str(x.get("link", "")), "summary": str(x.get("summary", ""))}


def article_text(url, limit=40000):
    """An article's paragraphs, from its web page (the <p>s, those in its <article> if it has one)."""
    from html.parser import HTMLParser
    if not url.startswith(("http://", "https://")):
        return []
    rq = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (X11; Linux aarch64) Console wide screen",
                                              "Accept": "text/html"})
    with urllib.request.urlopen(rq, timeout=15) as r:
        raw = r.read(4_000_000)
        cs = r.headers.get_content_charset() or "utf-8"
    page = raw.decode(cs, "replace")
    skip_tags = {"script", "style", "noscript", "nav", "footer", "aside", "figure", "figcaption", "form", "button", "svg", "template"}

    class P(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.skip = self.inp = self.inart = 0
            self.cur, self.paras = [], []

        def handle_starttag(self, tag, a):
            if tag in skip_tags:
                self.skip += 1
            elif tag == "article":
                self.inart += 1
            elif tag == "p":
                self.inp, self.cur = 1, []
            elif tag == "br" and self.inp:
                self.cur.append(" ")

        def handle_endtag(self, tag):
            if tag in skip_tags:
                self.skip = max(0, self.skip - 1)
            elif tag == "article":
                self.inart = max(0, self.inart - 1)
            elif tag == "p" and self.inp:
                self.inp = 0
                t = " ".join("".join(self.cur).split())
                if t:
                    self.paras.append((t, self.inart > 0))

        def handle_data(self, d):
            if self.inp and not self.skip:
                self.cur.append(d)

    p = P()
    p.feed(page)
    art = [t for t, a in p.paras if a]
    paras = art if sum(len(t) for t in art) > 300 else [t for t, _ in p.paras]
    out, seen, n = [], set(), 0
    for t in paras:
        if len(t) < 30 or t in seen:
            continue
        seen.add(t)
        out.append(t)
        n += len(t)
        if n > limit:
            break
    return out


def qr_image(text, size, fg=(0, 0, 0), bg=(255, 255, 255)):
    """A QR code for `text`, about `size` pixels square (with its white border), or None without a QR maker."""
    m = None
    try:
        import qrcode                                      # (python3-qrcode, on the Pi)
        q = qrcode.QRCode(border=0, error_correction=qrcode.constants.ERROR_CORRECT_M)
        q.add_data(text)
        q.make(fit=True)
        m = [[bool(v) for v in row] for row in q.get_matrix()]
    except ImportError:
        try:
            import cv2                                     # (elsewhere: OpenCV's, if it's there)
            a = cv2.QRCodeEncoder.create().encode(text)
            dark = [[v < 128 for v in row] for row in a]
            ys = [y for y, row in enumerate(dark) if any(row)]
            xs = [x for x in range(len(dark[0])) if any(row[x] for row in dark)]
            m = [row[xs[0]:xs[-1] + 1] for row in dark[ys[0]:ys[-1] + 1]]
        except Exception:                                  # noqa: BLE001
            return None
    n = len(m) + 8                                         # (4 modules of white all round)
    k = max(1, size // n)
    im = Image.new("RGB", (n * k, n * k), bg)
    d = ImageDraw.Draw(im)
    for y, row in enumerate(m):
        for x, v in enumerate(row):
            if v:
                d.rectangle(((x + 4) * k, (y + 4) * k, (x + 5) * k - 1, (y + 5) * k - 1), fill=fg)
    return im


def my_address():
    """The Pi's address on the home Wi-Fi (the way to the internet), or None."""
    import socket
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))                   # (nothing is sent: it only picks the way out)
        ip = s.getsockname()[0]
        s.close()
        return None if ip.startswith(("127.", "192.168.155.")) else ip
    except OSError:
        return None


def settings_url():
    ip = my_address()
    return ip and "http://%s:%s" % (ip, os.environ.get("CONSOLE_CLOCK_PORT", "8080"))


def draw_settings_qr(p, url, settings=None):
    """Between the headlines and the clock now and then: a QR code to the clock's settings page."""
    s = settings or clock_settings()
    d = ImageDraw.Draw(p.im)
    d.rectangle((0, 0, W, H), fill=_rgb(s["bg_color"], BLK))
    d.fontmode = "L"
    q = qr_image(url, 340)
    if q is None:
        return False
    fs = clock_font(s.get("source_font", s["font"]), 20)
    fh = clock_font(s.get("head_font", s["font"]), 40)
    lines = [("CLOCK SETTINGS", fs, s["source_color"]), ("Scan it with your phone", fh, s["head_color"]),
             ("on the home Wi-Fi", fh, s["head_color"]), (url.replace("http://", ""), fs, s["source_color"])]
    tw = int(max(d.textlength(t, font=f) for t, f, _ in lines))
    x = (W - (q.width + 50 + tw)) // 2
    p.im.paste(q, (x, (H - q.height) // 2))
    hs = [d.textbbox((0, 0), "Hg", font=f)[3] for _, f, _ in lines]
    y = (H - (sum(hs) + 12 * 3 + 10)) // 2
    for (t, f, col), h in zip(lines, hs):
        d.text((x + q.width + 50, y), t, fill=_rgb(col, WHITE), font=f)
        y += h + (22 if f is fh and t.startswith("on") else 12)
    return True


class Reader:
    """A headline opened with a tap: its article on the screen, a QR code at the top for the phone; a swipe up or
    down scrolls it, a tap closes it. The article's page is fetched on a thread (its feed summary if that fails)."""

    def __init__(self, item):
        self.item = item
        self.paras = None
        self.version = 0
        self.scroll = 0
        self.max_scroll = 0
        self.layout = None
        self._key = None
        self.qr = qr_image(item.get("link") or "", 300) if item.get("link") else None
        threading.Thread(target=self._load, daemon=True, name="article").start()

    def _load(self):
        paras = []
        try:
            paras = article_text(self.item.get("link", ""))
        except Exception as ex:                            # noqa: BLE001
            print("article: %s: %s" % (self.item.get("link"), ex), flush=True)
        if not paras and self.item.get("summary"):
            paras = [self.item["summary"]]
        self.paras = paras or ["This one couldn't be read here: scan the code to open it on your phone."]
        self.version += 1

    def scroll_to(self, v):
        self.scroll = max(0, min(self.max_scroll, int(v)))

    def _lay_out(self, s):
        """Where every line goes, top to bottom, the whole article long: [(y, text, font, colour)], and its height."""
        d = ImageDraw.Draw(Image.new("RGB", (8, 8)))
        fs = clock_font(s.get("source_font", s["font"]), 20)
        fh = clock_font(s.get("head_font", s["font"]), 38)
        fb = clock_font(s.get("head_font", s["font"]), 27)
        out = []
        x0 = 70 + (self.qr.width + 40 if self.qr else 0)
        y = 40
        out.append((x0, y, self.item.get("source", "").upper(), fs, s["source_color"]))
        y += d.textbbox((0, 0), "NPR", font=fs)[3] + 12
        lh = d.textbbox((0, 0), "Hg", font=fh)[3] + 6
        for ln in _wrap(d, self.item.get("title", ""), fh, W - x0 - 70, lines=4):
            out.append((x0, y, ln, fh, s["head_color"]))
            y += lh
        y += 14
        hint = ("SCAN TO OPEN IT ON YOUR PHONE  ·  " if self.qr else "") + "SWIPE TO SCROLL  ·  TAP TO CLOSE"
        out.append((x0, y, hint, fs, s["source_color"]))
        y += 40
        top = max(y, 40 + (self.qr.height if self.qr else 0) + 30)
        y = top
        lb = d.textbbox((0, 0), "Hg", font=fb)[3] + 9
        for para in (self.paras if self.paras is not None else ["Loading the article…"]):
            for ln in _wrap(d, para, fb, W - 140, lines=10_000):
                out.append((70, y, ln, fb, s["source_color"]))
                y += lb
            y += 16
        return out, y + 40

    def frame(self, s):
        key = (self.version, _clock_set["mtime"])
        if key != self._key:
            self.layout, height = self._lay_out(s)
            self.max_scroll = max(0, height - H)
            self._key = key
            self.scroll_to(self.scroll)
        im = Image.new("RGB", (W, H), _rgb(s["bg_color"], BLK))
        d = ImageDraw.Draw(im)
        d.fontmode = "L"
        if self.qr and self.scroll < 40 + self.qr.height:
            im.paste(self.qr, (70, 40 - self.scroll))
        for x, y, t, f, col in self.layout:
            if -60 < y - self.scroll < H:
                d.text((x, y - self.scroll), t, fill=_rgb(col, WHITE), font=f)
        if self.max_scroll:                                # (where we are in it: a thin bar on the right)
            h = max(30, H * H // (self.max_scroll + H))
            y = (H - h) * self.scroll // self.max_scroll
            d.rectangle((W - 8, y, W - 4, y + h), fill=_rgb(s["source_color"], WHITE))
        return im


class News:
    """The headlines: the feeds fetched every 15 minutes (and when the list changes) on a thread of their own, kept in
    news.json (the settings page's preview reads it too); three at a time, a different source for each where it can."""

    def __init__(self):
        self.items = {}                 # source -> [titles]
        self.at = {}                    # source -> where we are in its titles
        self.turn = 0
        self.feeds_key = None
        try:
            with open(NEWS_FILE) as f:
                self.items = json.load(f).get("items", {})
        except (OSError, ValueError):
            pass
        threading.Thread(target=self._fetching, daemon=True, name="news").start()

    def _fetch(self, feeds):
        import xml.etree.ElementTree as ET
        got = {}
        for fd in feeds[:10]:
            try:
                rq = urllib.request.Request(fd["url"], headers={"User-Agent": "Mozilla/5.0 (Console wide screen clock)"})
                with urllib.request.urlopen(rq, timeout=12) as r:
                    root = ET.fromstring(r.read())
                titles, seen = [], set()
                for it in root.iter():
                    tag = it.tag.rsplit("}", 1)[-1]
                    if tag in ("item", "entry"):
                        kids = {c.tag.rsplit("}", 1)[-1]: c for c in it}
                        t = " ".join(((kids.get("title") is not None and kids["title"].text) or "").split())
                        ln = kids.get("link")
                        link = "" if ln is None else (ln.get("href") or ln.text or "").strip()
                        sm = kids.get("description") if kids.get("description") is not None else kids.get("summary")
                        summary = _plain(sm.text if sm is not None else "")
                        if t and t not in seen:
                            seen.add(t)
                            titles.append({"title": t, "link": link, "summary": summary[:1500]})
                if titles:
                    got[fd["name"]] = titles[:20]
            except Exception as ex:                          # noqa: BLE001  (one feed down: the others carry on)
                print("news: %s: %s" % (fd.get("name"), ex), flush=True)
        return got

    def _fetching(self):
        last = 0.0
        while True:
            s = clock_settings()
            key = json.dumps(s.get("feeds"))
            if s.get("news_on") and (time.monotonic() - last > NEWS_EVERY or key != self.feeds_key):
                got = self._fetch(s.get("feeds") or [])
                last, self.feeds_key = time.monotonic(), key
                if got:
                    self.items = got
                    try:
                        os.makedirs(CLOCK_DIR, exist_ok=True)
                        with open(NEWS_FILE + ".new", "w") as f:
                            json.dump({"when": time.time(), "items": got}, f)
                        os.replace(NEWS_FILE + ".new", NEWS_FILE)
                    except OSError:
                        pass
            time.sleep(20)

    def next3(self):
        srcs = [k for k, v in self.items.items() if v]
        if not srcs:
            return []
        out = []
        for i in range(3):
            src = srcs[(self.turn + i) % len(srcs)]
            titles = self.items[src]
            k = self.at.get(src, 0) % len(titles)
            out.append(dict(news_item(titles[k]), source=src))
            self.at[src] = k + 1
        self.turn += 1
        return out


def _ease(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


class Idle:
    """No Sample: the clock for clock_secs, a slide over to three headlines for news_secs, a slide back (every third
    time by way of a QR code to the settings page). A tap on a headline opens it (Reader); a tap there closes it."""

    SLIDE = 0.8
    QR_EVERY = 3
    QR_SECS = 15
    READ_IDLE = 180                     # (an article left alone this long closes)

    def __init__(self, taps=None):
        self.news = News()
        self.taps = taps
        self.phase, self.since = "clock", time.monotonic()
        self.slide = None               # (from, to, 1 = to the left / -1 = to the right, the phase after)
        self.news_im = self.qr_im = None
        self.items, self.rows = [], []
        self.rounds = 0
        self.reader = None
        self.touch = None               # [x, y, scroll then, dragging] while a finger is down
        self.touched = time.monotonic()

    def _go(self, frm, to, direction, then):
        self.slide = (frm, to, direction, then)
        self.phase, self.since = "slide", time.monotonic()

    def _touches(self, now):
        if self.taps is None:
            return
        for kind, x, y in self.taps.take():
            self.touched = now
            if kind == "down":
                self.touch = [x, y, self.reader.scroll if self.reader else 0, False]
            elif kind == "move" and self.touch:
                if y is not None and self.touch[1] is not None and abs(y - self.touch[1]) > 14:
                    self.touch[3] = True
                if self.touch[3] and self.reader is not None and self.phase == "read":
                    self.reader.scroll_to(self.touch[2] + (self.touch[1] - y))
            elif kind == "up" and self.touch:
                x0, y0, _, dragged = self.touch
                self.touch = None
                if not dragged:
                    self._tap(x0, y0)

    WAKE = 60                           # (a tap in the off hours: the clock for this long)

    def _tap(self, x, y):
        s = clock_settings()
        if SLEEPING[0]:
            self.woke = time.monotonic()
            return
        if self.phase == "news" and self.items:
            k = 0
            if y is not None and self.rows:                # (the headline under the finger, or the nearest)
                k = min(range(len(self.rows)), key=lambda i: 0 if self.rows[i][0] - 13 <= y <= self.rows[i][1] + 13
                        else min(abs(y - self.rows[i][0]), abs(y - self.rows[i][1])))
            self.reader = Reader(self.items[min(k, len(self.items) - 1)])
            self.phase, self.since = "read", time.monotonic()
        elif self.phase == "read":
            im = self.reader.frame(s)
            self.reader = None
            self._go(im, render(None, None, False), -1, "clock")
        elif self.phase == "qr":
            self._go(self.qr_im, render(None, None, False), -1, "clock")

    def frame(self):
        """(the picture, a key that changes when it must be drawn again, moving or not)"""
        s = clock_settings()
        now = time.monotonic()
        self._touches(now)
        off = asleep(s) and now - getattr(self, "woke", -1e9) > self.WAKE
        if off != SLEEPING[0]:
            SLEEPING[0] = off
            if off:                                        # (going off: back to the clock for the morning)
                self.reader, self.touch = None, None
                self.phase, self.since = "clock", now
        if off:
            if not hasattr(self, "_black"):
                self._black = Image.new("RGB", (W, H))
            return self._black, "off", False
        t = now - self.since
        if self.phase == "slide" and t >= self.SLIDE:
            self.phase, self.since, t = self.slide[3], now, 0.0
        if self.phase == "clock" and s.get("news_on") and t >= float(s.get("clock_secs", 60)):
            items = self.news.next3()
            if items:
                pn = Pen()
                self.rows = draw_news(pn, items, s)
                self.items, self.news_im = items, pn.im
                self._go(render(None, None, False), self.news_im, 1, "news")
                t = 0.0
            else:
                self.since = now
        elif self.phase == "news" and (t >= float(s.get("news_secs", 20)) or not s.get("news_on")):
            self.rounds += 1
            url = settings_url() if self.rounds % self.QR_EVERY == 0 else None
            pq = Pen()
            if url and draw_settings_qr(pq, url, s):
                self.qr_im = pq.im
                self._go(self.news_im, self.qr_im, 1, "qr")
            else:
                self._go(self.news_im, render(None, None, False), -1, "clock")
            t = 0.0
        elif self.phase == "qr" and t >= self.QR_SECS:
            self._go(self.qr_im, render(None, None, False), -1, "clock")
            t = 0.0
        elif self.phase == "read" and self.touch is None and now - self.touched > self.READ_IDLE:
            self._tap(None, None)
            t = 0.0
        if self.phase == "clock":
            return None, "clock" + time.strftime("%Y%m%d%H%M") + str(_clock_set["mtime"]), False
        if self.phase == "news":
            return self.news_im, "news%d" % id(self.news_im), False
        if self.phase == "qr":
            return self.qr_im, "qr%d" % id(self.qr_im), False
        if self.phase == "read":
            r = self.reader
            return r.frame(s), "read%d.%d.%d" % (id(r), r.scroll, r.version), self.touch is not None
        frm, to, direction, _ = self.slide
        x = int(_ease(t / self.SLIDE) * W)
        im = Image.new("RGB", (W, H))
        if direction > 0:                                 # the old one off to the left, the new one in from the right
            im.paste(frm, (-x, 0))
            im.paste(to, (W - x, 0))
        else:                                             # the old one off to the right, the new one in from the left
            im.paste(frm, (x, 0))
            im.paste(to, (x - W, 0))
        return im, None, True


# ------------------------------------------------------------------ more pages

def picture(p, img, x, y, w, h, colour):
    """The Sample's one-bit picture, made big, in a colour."""
    if img is None:
        return
    mask = img.convert("L").resize((w, h), Image.NEAREST)
    p.im.paste(Image.new("RGB", (w, h), colour), (x, y), mask)


def tab_strip(p, names, on, x, y=66):
    for k, n in enumerate(names):
        n = str(n).upper()
        w = p.width(16, n)
        if x + w > W - 20:
            break
        p.text(x, y, 16, AMBER if k == on else G5, n)
        if k == on:
            p.fill(x, y + 24, w, 3, AMBER)
        x += w + 26


def setting_card(p, x, y, k, w=144):
    """One setting: its name, its value, a bar (or its options as chips when it is a choice with few)."""
    on = bool(k.get("turning"))
    p.text(x, y, 14, AMBER if on else GREY, str(k.get("label", "")).upper()[:14])
    val = str(k.get("text", ""))
    vs = 34 if on else 28
    while vs > 14 and p.width(vs, val) > w:
        vs -= 4
    p.text(x, y + 22, vs, WHITE if on else GREY, val)
    p.fill(x, y + 76, w, 8, G2)
    if k.get("choice") and k.get("options", 0) > 1:
        n = int(k["options"])
        cw = w / n
        for j in range(n):
            p.fill(x + j * cw, y + 76, max(1, cw - 2), 8, (AMBER if on else G6) if j == int(k.get("at", 0)) else G3)
    else:
        p.fill(x, y + 76, int(w * float(k.get("frac", 0))), 8, AMBER if on else G5)


def chip_row(p, x, y, label, opts, at, on=False, w=190):
    p.text(x, y, 14, AMBER if on else GREY, str(label).upper())
    cx, cy = x, y + 22
    for i, o in enumerate(opts):
        o = str(o).upper()
        cw = int(p.width(13, o)) + 14
        if cx + cw > x + w:
            cx, cy = x, cy + 26
        p.fill(cx, cy, cw, 22, G4 if i == at else G2)
        p.text(cx + 7, cy + 5, 13, WHITE if i == at else DIM, o)
        cx += cw + 4


def cards_grid(p, cards, x0=540, y0=162):
    for k in cards[:8]:
        i = int(k.get("n", 1)) - 1
        setting_card(p, x0 + (i % 4) * 172, y0 + (i // 4) * 116, k)


def draw_focus_w(p, st, link):
    """One track, big: the whole tape small above, the track's lane with its grid, its settings below."""
    tracks = st.get("tracks") or []
    t = next((t for t in tracks if t.get("selected")), tracks[0] if tracks else {})
    i = int(t.get("n", 1)) - 1
    col, dark = TRK[i], TRKD[i]
    header(p, "TAPE   TRACK %d SELECTED" % (i + 1), st)
    p.text(22, 30, 40, col, "TRACK %d" % (i + 1))
    if t.get("input"):
        p.text(300, 44, 18, G6, "IN  " + str(t["input"]).upper())
    zoom = st.get("zoom", 4)
    p.text(W - 30, 38, 24, WHITE, "ZOOM %s %s" % (zoom, "BAR" if zoom == 1 else "BARS"), "right")
    total = max(float(st.get("length", 8) or 8), 8.0)
    ox, ow = 64, 1152
    p.fill(ox, 82, ow, 36, G1)
    for j, tr in enumerate(tracks[:8]):
        for b in tr.get("boxes", []):
            p.fill(ox + b[0] / total * ow, 86 + j * 4, max(2, (b[1] - b[0]) / total * ow), 3, TRK[j] if j == i else TRKD[j])
    bar = float(st.get("bar", 4)) or 4.0
    span = float(zoom) * bar
    P = playhead(st, link.got)
    p.frame(ox + max(0.0, (P - span / 2)) / total * ow, 80, max(6, span / total * ow), 40, WHITE, 2)
    lx, ly, lw, lh = 64, 138, 1152, 170
    p.fill(lx, ly, lw, lh, G1)
    ppb = lw / span
    mid = lx + lw / 2
    res = int(st.get("res", 16))
    waves = [link.waves.get(tag) for tag in t.get("waves", [])]
    halves = 2 if t.get("stereo") and len(waves) > 1 else 1
    for b in t.get("boxes", []):
        a, z = max(lx, mid + (b[0] - P) * ppb), min(lx + lw, mid + (b[1] - P) * ppb)
        if z <= a:
            continue
        p.fill(a, ly + 6, z - a, lh - 12, dark)
        for sd in range(halves):
            lv = waves[sd] if sd < len(waves) else None
            if not lv:
                continue
            hh = (lh - 24) / halves
            cy = ly + 12 + sd * hh + hh / 2
            xx = a + 2
            while xx < z - 2:
                m = wave_max(lv, P + (xx - mid) / ppb, P + (xx + 3 - mid) / ppb, res)
                v = max(1.0, m / 255.0 * (hh / 2 - 1))
                p.line(xx, cy - v, xx, cy + v, col, 2)
                xx += 3
    unit = float(st.get("unit", 1)) or 1.0
    stp = unit / 4 if ppb * unit > 90 else unit
    k = max(0, math.floor((P - span / 2) / stp) - 1)
    while k * stp <= P + span / 2 + stp:
        pos = k * stp
        x = mid + (pos - P) * ppb
        if lx <= x <= lx + lw:
            isbar = abs(pos / bar - round(pos / bar)) < 1e-6
            isbeat = abs(pos / unit - round(pos / unit)) < 1e-6
            p.line(x, ly, x, ly + lh, (200, 205, 190) if isbar else G4 if isbeat else G2, 2 if isbeat else 1)
            if isbar:
                p.text(x + 6, ly - 20, 14, GREY, str(int(round(pos / bar)) + 1))
        k += 1
    p.line(mid, ly - 8, mid, ly + lh + 8, WHITE, 2)
    loop = st.get("loop")
    if loop:
        la, lb = max(lx, mid + (loop[0] - P) * ppb), min(lx + lw, mid + (loop[1] - P) * ppb)
        if lb > la:
            p.fill(la, ly + lh + 4, lb - la, 3, AMBER if st.get("loop_on") else G3)
    pan = float(t.get("pan", 0.0))
    items = (("VOLUME", str(int(round(float(t.get("vol", 0)) * 100))), float(t.get("vol", 0))),
             ("PAN", "C" if abs(pan) < 0.05 else ("L" if pan < 0 else "R") + str(int(round(abs(pan) * 100))), (pan + 1) / 2),
             ("INPUT", str(t.get("input") or "-").upper()[:11], 1.0),
             ("STEREO", "ON" if t.get("stereo") else "OFF", 1.0 if t.get("stereo") else 0.0),
             ("ARMED", "YES" if t.get("armed") else "NO", 1.0 if t.get("armed") else 0.0),
             ("MUTE / SOLO", "MUTE" if t.get("muted") else "SOLO" if t.get("solo") else "-", 0.0))
    for j, (n, v, f) in enumerate(items):
        x = 64 + j * 192
        p.text(x, 326, 12, GREY, n)
        p.text(x, 342, 24, WHITE, v)
        p.fill(x, 374, 150, 6, G2)
        p.fill(x, 374, int(150 * max(0.0, min(1.0, f))), 6, col)


def draw_make(p, st, link):
    mk = st.get("make") or {}
    slots = mk.get("slots") or []
    header(p, "MAKE   INSTRUMENTS", st)
    p.text(22, 32, 52, WHITE, "INSTRUMENTS")
    row = int(mk.get("row", 0))
    p.text(W - 30, 40, 28, AMBER, "SLOT %d" % (row + 1), "right")
    for k in range(8):
        c = slots[k] if k < len(slots) else {"id": ""}
        x, y = 22 + k * 156, 100
        empty = not c.get("id")
        sel = k == row
        p.frame(x, y, 146, 262, AMBER if sel else (G2 if empty else G4), 3 if sel else 2)
        p.text(x + 10, y + 8, 30, TRK[k] if not empty else G3, str(k + 1))
        if empty:
            p.text(x + 73, y + 120, 14, G3, "EMPTY", "center")
            continue
        p.text(x + 10, y + 52, 14, WHITE if sel else GREY, str(c.get("name", ""))[:12])
        p.text(x + 10, y + 72, 11, TRK[k], c.get("kind", ""))
        picture(p, link.imgs.get(c["id"]), x + 9, y + 100, 128, 64, TRK[k])
        if c.get("pat"):
            p.text(x + 10, y + 240, 11, DIM, "PAT %d" % c["pat"])
    p.fill(0, 372, W, 3, WHITE)
    p.text(22, 380, 14, GREY, "PUSH THE WHEEL: CHOOSE AN INSTRUMENT")


def draw_song_w(p, st, link):
    sg = st.get("song") or {}
    header(p, "SONG   ROW %d OF %d" % (int(sg.get("pick", 0)) + 1, len(sg.get("rows") or [])),
           dict(st, position="SONG " + ("ON" if sg.get("on") else "OFF") + "   LOOP " + ("ON" if sg.get("loop") else "OFF")))
    p.text(22, 32, 52, WHITE, "SONG")
    rows = sg.get("rows") or []
    if not rows:
        p.text(22, 140, 20, WHITE, "NO ROWS")
        p.text(22, 176, 14, G6, "EACH ROW: A PATTERN PER INSTRUMENT, PLAYED X TIMES")
        return
    slots = sg.get("slots") or []
    x0, cw = 170, 94
    pick = int(sg.get("pick", 0))
    first = max(0, min(pick - 5, len(rows) - 11))
    for c in range(11):
        r = first + c
        if r >= len(rows):
            break
        x = x0 + c * cw
        p.text(x + cw // 2 - 2, 88, 11, WHITE if r == pick else G5, str(r + 1), "center")
        p.text(x + cw // 2 - 2, 340, 12, GREY, "X%d" % rows[r]["repeat"], "center")
    for k in range(8):
        y = 106 + k * 29
        nm = slots[k]["name"] if k < len(slots) else ""
        p.text(22, y + 7, 14, TRK[k] if nm else G3, nm or "--")
        for c in range(11):
            r = first + c
            x = x0 + c * cw
            if r >= len(rows):
                break
            v = rows[r]["pats"].get(str(slots[k]["slot"])) if k < len(slots) else None
            p.fill(x, y, cw - 4, 25, TRKD[k] if v is not None else G1)
            if v is not None:
                p.text(x + 8, y + 7, 13, TRK[k], "P%d" % (v + 1))
    for c in range(11):
        r = first + c
        if r < len(rows) and r == sg.get("playing"):
            p.frame(x0 + c * cw - 2, 102, cw, 238, WHITE, 2)
        if r < len(rows) and r == pick:
            p.fill(x0 + c * cw, 100, cw - 4, 4, AMBER)
    p.fill(0, 372, W, 3, WHITE)
    p.text(22, 380, 14, GREY, "ROW %d   PLAYS X%d" % (pick + 1, rows[pick]["repeat"] if pick < len(rows) else 1))


def draw_fx_w(p, st, link):
    fx = st.get("fx") or {}
    rows = fx.get("rows") or []
    header(p, "%s   %s" % (fx.get("title", "FX"), fx.get("right", "")), st)
    p.text(22, 32, 52, WHITE, str(fx.get("right") or fx.get("title", "")).upper()[:14])
    p.text(W - 30, 40, 28, AMBER, str(fx.get("title", "")).upper(), "right")
    p.band(112)
    img = link.imgs.get(fx.get("img")) if fx.get("img") else None
    if img is not None:
        picture(p, img, 22, 160, 384, 192, AMBER)
    if not rows:
        p.text(540, 220, 16, G6, str(fx.get("empty", "NO EFFECT")))
        return
    for r in rows[:8]:
        i = int(r.get("n", 1)) - 1
        x, y = (540 if img is not None else 60) + (i % 4) * 172, 162 + (i // 4) * 116
        if r.get("options"):
            chip_row(p, x, y, r.get("label", ""), r["options"], int(r.get("at", 0)))
        else:
            setting_card(p, x, y, {"label": r.get("label", ""), "text": r.get("text", ""), "frac": r.get("frac", 0.5)})


LFO_SHAPES = {"SINE": lambda t: math.sin(t * 6.2832), "TRIANGLE": lambda t: 4 * abs((t % 1) - 0.5) - 1,
              "SAW UP": lambda t: 2 * (t % 1) - 1, "SAW DOWN": lambda t: 1 - 2 * (t % 1),
              "SQUARE": lambda t: 1.0 if (t % 1) < 0.5 else -1.0}


def draw_lfo_w(p, st, link):
    s = st.get("sound") or {}
    pages = s.get("pages") or []
    tab = int(s.get("tab", 0))
    name = str(pages[tab]).upper() if tab < len(pages) else ""
    header(p, "%s   %s %d" % (name, str(s.get("title", "")).upper(), s.get("slot", 1)), st)
    p.text(22, 32, 52, WHITE, name)
    extra = [n for n in pages if n.startswith(("LFO", "INSERT", "SENDS", "ARP", "PADS"))]
    tab_strip(p, extra, extra.index(name) if name in extra else -1, 500)
    p.band(112)
    knobs = s.get("knobs") or []
    arp, panel, ins, lf = st.get("arp"), s.get("panel"), s.get("insert"), s.get("lfo")
    if name == "ARP" and arp:
        rh = arp.get("rhythm") or []
        for k in range(16):
            x = 22 + k * 30
            r = rh[k] if k < len(rh) else 0
            p.fill(x, 170, 26, 150, G2 if (k // 4) % 2 == 0 else G1)
            if r == 1:
                p.fill(x, 245, 26, 75, G5)
            elif r == 2:
                p.fill(x, 170, 26, 150, AMBER)
            p.text(x + 13, 328, 11, WHITE if k % 4 == 0 else G5, str(k + 1), "center")
        p.text(22, 350, 12, G6, "RHYTHM   NOTE   ACCENT   REST")
        xs = (540, 730, 920, 1100)
        row = 0
        for j, r in enumerate(arp.get("rows") or []):
            x = xs[j % 4]
            y = 160 + (j // 4) * 110
            if r.get("options"):
                chip_row(p, x, y, r["label"], r["options"], int(r.get("at", 0)), w=170)
            else:
                setting_card(p, x, y + 10, {"label": r["label"], "text": r.get("text", ""), "frac": 0.5}, w=120)
    elif panel:
        for j, r in enumerate(panel.get("rows") or []):
            x, y = 40 + (j % 3) * 410, 150 + (j // 3) * 100
            if r.get("options"):
                chip_row(p, x, y, r["label"], r["options"], int(r.get("at", 0)), w=380)
            else:
                setting_card(p, x, y, {"label": r["label"], "text": r.get("text", ""), "frac": 0.5}, w=200)
    elif ins:
        img = link.imgs.get(ins.get("img"))
        if img is not None:
            picture(p, img, 22, 160, 384, 192, AMBER)
        p.text(22, 358, 14, G6, str(ins.get("name", "")).upper())
        cards_grid(p, knobs)
    elif lf is not None:
        px, py, pw, ph = 22, 160, 480, 200
        p.frame(px, py, pw, ph, G2, 2)
        p.line(px, py + ph / 2, px + pw, py + ph / 2, G1, 1)
        fn = LFO_SHAPES.get(lf.get("wave", "SINE"))
        pts = []
        rnd = random.Random(3)
        for i in range(0, pw - 3, 3):
            t = i / pw * 1.5
            v = fn(t) if fn else rnd.uniform(-1, 1) if i % 45 == 0 else (pts[-1][2] if pts else 0)
            pts.append((px + 2 + i, py + ph / 2 - v * ph * 0.38, v))
        for a, b in zip(pts, pts[1:]):
            p.line(a[0], a[1], b[0], b[1], G6, 3)
        if lf.get("now") is not None:
            v = max(-1.0, min(1.0, float(lf["now"])))
            p.fill(px + pw - 40 - 7, py + ph / 2 - v * ph * 0.38 - 7, 14, 14, AMBER)
        p.text(px + 8, py + 6, 12, G6, "%s   LFO %s" % (lf.get("wave", ""), lf.get("n", "")))
        cards_grid(p, knobs)
    else:
        cards_grid(p, knobs, x0=60)


def draw_auto_w(p, st, link):
    a = st.get("auto") or {}
    header(p, "AUTOMATION   %s   %s" % (a.get("title", ""), a.get("name", "")), dict(st, position="PATTERN %s" % a.get("pattern", 1)))
    p.text(22, 30, 44, WHITE, "AUTOMATION")
    p.text(W - 30, 38, 28, AMBER, str(a.get("name", "")), "right")
    rows = a.get("rows") or []
    pick = int(a.get("pick", 0))
    first = int(a.get("first", 0))
    length = int(a.get("length") or 16)
    gx, cw = 190, 62
    for c in range(16):
        if first + c < length:
            p.text(gx + c * cw + (cw - 6) / 2, 82, 11, WHITE if c % 4 == 0 else G5, str(first + c + 1), "center")
    for r in range(8):
        y = 100 + r * 31
        row = rows[r] if r < len(rows) else None
        sel = r == pick and row is not None
        if sel:
            p.frame(10, y - 3, W - 20, 33, AMBER, 2)
        p.text(22, y + 7, 14, (WHITE if sel else GREY) if row else G3, str(row["label"]).upper()[:10] if row else "EMPTY")
        if row:
            p.text(122, y + 9, 11, DIM, "%d STEPS" % len(row["steps"]))
        for c in range(16):
            k = first + c
            x = gx + c * cw
            if k >= length:
                p.frame(x, y, cw - 6, 26, G1, 1)
                continue
            p.fill(x, y, cw - 6, 26, G2 if (c // 4) % 2 == 0 else G1)
            if row and str(k) in row["steps"]:
                p.fill(x, y, cw - 6, 26, AMBER if sel else G5)
                p.text(x + 4, y + 8, 11, BLK, str(row["steps"][str(k)])[:7])
    held = a.get("held")
    if held is not None and first <= held < first + 16:
        p.frame(gx + (held - first) * cw - 2, 100 + pick * 31 - 3, cw - 2, 32, WHITE, 2)
    at = a.get("at")
    if a.get("clock") is not None:                         # (worked out here between answers, so it runs evenly)
        k = lane_step({"clock": a["clock"], "anchor": a.get("anchor", 0)}, {"straight": True, "length": a.get("length", 16), "spb": a.get("spb", 4)},
                      bool(a.get("trip")), link.got, st)
        if k is not None:
            at = k
    if at is not None and first <= at < first + 16:
        x = gx + (at - first) * cw + (cw - 6) / 2
        p.line(x, 96, x, 350, G6, 1)
    p.fill(0, 352, W, 3, WHITE)
    if held is not None and a.get("held_value"):
        p.text(22, 362, 12, GREY, "STEP %d" % (held + 1))
        p.text(22, 376, 20, WHITE, str(a["held_value"]))
    p.text(400, 380, 14, GREY, "HOLD A STEP + WHEEL: VALUE   KNOB 1: SETTING")


DESIGNED = ("tape", "sound", "seq", "mixer")


def which(st, lock):
    if lock:
        return "tape"
    w = st.get("wide", "other")
    if w == "sound" and (st.get("sound") or {}).get("knobs") is not None and not st["sound"].get("error"):
        return "sound"
    ss = st.get("seq_static") or {}
    if w == "seq" and ((ss.get("kind") == "drums" and ss.get("lanes")) or ss.get("kind") == "notes"):
        return "seq"
    if w == "mixer" and st.get("mix"):
        return "mixer"
    if w == "tape" and st.get("tracks"):
        return "tape"
    if w == "focus" and st.get("tracks"):
        return "focus"
    if w == "make" and (st.get("make") or {}).get("slots"):
        return "make"
    if w == "song" and st.get("song") is not None:
        return "song"
    if w == "fx" and st.get("fx") is not None:
        return "fx"
    if w == "lfo" and st.get("sound") and not st["sound"].get("error"):
        return "lfo"
    if w == "auto" and st.get("auto") and not st["auto"].get("error"):
        return "auto"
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
    elif page == "focus":
        draw_focus_w(p, st, link)
    elif page == "make":
        draw_make(p, st, link)
    elif page == "song":
        draw_song_w(p, st, link)
    elif page == "fx":
        draw_fx_w(p, st, link)
    elif page == "lfo":
        draw_lfo_w(p, st, link)
    elif page == "auto":
        draw_auto_w(p, st, link)
    else:
        draw_frame(p, st, link, lock)
    msg = st.get("message")
    if msg and page == "sound" and any(k.get("turning") for k in (st.get("sound") or {}).get("knobs", [])):
        msg = None                                        # (the turned setting is big on the page: no box over it)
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
        self.blank_file, self.blanked = base + "blank", None
        self._blank(False)                                 # (on, whatever it was left as)
        self.w, self.h = (int(v) for v in open(base + "virtual_size").read().split(","))
        self.bpp = int(open(base + "bits_per_pixel").read())
        self.stride = int(open(base + "stride").read())
        self.fd = os.open(dev, os.O_RDWR)
        self.mem = mmap.mmap(self.fd, self.stride * self.h)
        self.rot = int(os.environ.get("CONSOLE_WIDE_ROTATE", "0") or 0)
        if not self.rot and self.h > self.w:
            self.rot = 90                                  # (a screen standing up: the drawing turned to fit it)
        TOUCH_ROT[0] = self.rot
        self._quiet_console()

    def _quiet_console(self):
        """Stop the text console drawing (its cursor, its login prompt) over us."""
        try:
            import fcntl
            self.tty = os.open("/dev/tty1", os.O_RDWR)
            fcntl.ioctl(self.tty, 0x4B3A, 1)              # KDSETMODE, KD_GRAPHICS
        except OSError:
            pass

    def _blank(self, off):
        """The picture off altogether (the screen goes dark, its backlight too), or back on."""
        if off == self.blanked:
            return
        try:
            with open(self.blank_file, "w") as f:
                f.write("4" if off else "0")
            self.blanked = off
        except OSError as ex:
            print("screen blank: %s" % ex, flush=True)
            self.blanked = off

    def _brightness(self):
        """The whole screen's brightness (the settings page, 10-100%): the screen's own backlight if it has one the Pi
        can set, else the picture made darker."""
        try:
            b = max(10, min(100, int(clock_settings().get("brightness", 100))))
        except (TypeError, ValueError):
            b = 100
        if not hasattr(self, "_bl"):
            import glob
            self._bl = next(iter(sorted(glob.glob("/sys/class/backlight/*"))), None)
            self._bl_set = None
        if self._bl:
            want = 0 if SLEEPING[0] else b                 # (the off hours: the backlight off too, if it can be)
            if want != self._bl_set:
                try:
                    top = int(open(self._bl + "/max_brightness").read())
                    with open(self._bl + "/brightness", "w") as f:
                        f.write(str(0 if not want else max(1, round(top * want / 100))))
                    b = want
                    self._bl_set = b
                except (OSError, ValueError):
                    self._bl = None                        # (it can't be set: darken the picture instead)
            if self._bl:
                return 100
        return b

    def show(self, im):
        np = self.np
        self._blank(SLEEPING[0])                           # (the off hours: no picture at all)
        if SLEEPING[0]:
            return
        b = self._brightness()
        if b < 100:
            im = Image.eval(im, _dim_table(b))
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


SLEEPING = [False]                      # (the clock's off hours: Idle sets it, Screen turns the backlight off for it)


def asleep(s, now=None):
    """In the screen's off hours (sleep_from to sleep_to, across midnight if it must)?"""
    if not s.get("sleep_on"):
        return False
    try:
        a = [int(v) for v in str(s.get("sleep_from", "00:00")).split(":")[:2]]
        b = [int(v) for v in str(s.get("sleep_to", "06:00")).split(":")[:2]]
    except ValueError:
        return False
    t = time.localtime(now)
    m, ma, mb = t.tm_hour * 60 + t.tm_min, a[0] * 60 + a[1], b[0] * 60 + b[1]
    if ma == mb:
        return False
    return ma <= m < mb if ma < mb else (m >= ma or m < mb)


_dims = {}


def _dim_table(b):
    """A lookup for Image.eval: every value times b% (made once for each brightness)."""
    t = _dims.get(b)
    if t is None:
        t = _dims[b] = [v * b // 100 for v in range(256)]
    return lambda v: t[v]


TOUCH_ROT = [0]                         # the screen's turn (Screen sets it): the touches are turned the same way


class Taps:
    """Touches on the screen (any input device that reports a touch or a click), on their own thread: counted (n), and
    as ("down" / "move" / "up", x, y) in the picture's pixels (take()). x and y are None from a device without them.
    The touch panel is taken to be turned like the picture; CONSOLE_WIDE_TOUCH=0/90/180/270 overrides it, and
    CONSOLE_WIDE_TOUCH_FLIP=x or y mirrors one way. The first touches are written to /tmp/console-touch.txt."""

    def __init__(self):
        import collections
        self.n = 0
        self.q = collections.deque(maxlen=64)
        self.logged = 0
        threading.Thread(target=self._run, daemon=True).start()

    def take(self):
        out, now = [], time.monotonic()
        while self.q:
            when, ev = self.q.popleft()
            if now - when < 2.0:                           # (stale ones, from while the Sample was in: dropped)
                out.append(ev)
        return out

    def _map(self, fx, fy):
        """0..1 across the panel's own x and y -> the picture's pixels."""
        if fx is None or fy is None:
            return None, None
        flip = os.environ.get("CONSOLE_WIDE_TOUCH_FLIP", "")
        if "x" in flip:
            fx = 1 - fx
        if "y" in flip:
            fy = 1 - fy
        rot = os.environ.get("CONSOLE_WIDE_TOUCH", "")
        rot = int(rot) if rot.strip().lstrip("-").isdigit() else TOUCH_ROT[0]
        rot %= 360
        if rot == 90:                                      # (the picture turned a quarter left onto a standing panel)
            x, y = 1 - fy, fx
        elif rot == 270:
            x, y = fy, 1 - fx
        elif rot == 180:
            x, y = 1 - fx, 1 - fy
        else:
            x, y = fx, fy
        return int(x * (W - 1)), int(y * (H - 1))

    def _run(self):
        import fcntl
        import glob
        import select
        import struct
        fmt = "llHHi"
        size = struct.calcsize(fmt)
        fds = {}
        info = {}                                          # fd -> {axis: (min, max)}, its position, down or not
        last = 0.0
        while True:
            for path in glob.glob("/dev/input/event*"):
                if path not in fds.values():
                    try:
                        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
                    except OSError:
                        continue
                    fds[fd] = path
                    rng = {}
                    for ax in (0, 1, 53, 54):              # ABS_X, ABS_Y, ABS_MT_POSITION_X, _Y
                        try:
                            _v, lo, hi, _f, _fl, _r = struct.unpack("6i", fcntl.ioctl(fd, 0x80184540 + ax, bytes(24)))
                            if hi > lo:
                                rng[ax] = (lo, hi)
                        except OSError:
                            pass
                    info[fd] = {"rng": rng, "x": None, "y": None, "down": False, "was": False, "moved": False}
            ready, _, _ = select.select(list(fds), [], [], 2.0)
            for fd in ready:
                try:
                    data = os.read(fd, size * 64)
                except OSError:
                    os.close(fd)
                    fds.pop(fd, None)
                    info.pop(fd, None)
                    continue
                st = info[fd]
                for i in range(0, len(data) - size + 1, size):
                    _s, _u, typ, code, val = struct.unpack(fmt, data[i:i + size])
                    if typ == 3 and code in st["rng"]:             # a position
                        lo, hi = st["rng"][code]
                        f = min(1.0, max(0.0, (val - lo) / (hi - lo)))
                        if code in (0, 53):
                            st["x"] = f
                        else:
                            st["y"] = f
                        st["moved"] = True
                    elif typ == 1 and code in (330, 272):          # BTN_TOUCH, BTN_LEFT
                        st["down"] = bool(val)
                        if val == 1:
                            now = time.monotonic()
                            if now - last > 0.35:                    # (one tap can come as both)
                                self.n += 1
                            last = now
                    elif typ == 0 and code == 0:                   # SYN_REPORT: one moment, complete
                        x, y = self._map(st["x"], st["y"])
                        now = time.monotonic()
                        if st["down"] and not st["was"]:
                            self.q.append((now, ("down", x, y)))
                            self._log(fds.get(fd), st, x, y)
                        elif st["down"] and st["moved"]:
                            self.q.append((now, ("move", x, y)))
                        elif not st["down"] and st["was"]:
                            self.q.append((now, ("up", x, y)))
                        st["was"], st["moved"] = st["down"], False

    def _log(self, path, st, x, y):
        if self.logged >= 30:
            return
        self.logged += 1
        try:
            with open("/tmp/console-touch.txt", "a") as f:
                f.write("%s raw %s,%s ranges %s -> picture %s,%s (turn %s)\n" % (
                    path, st["x"], st["y"], st["rng"], x, y, os.environ.get("CONSOLE_WIDE_TOUCH") or TOUCH_ROT[0]))
        except OSError:
            pass


DEBUG = bool(os.environ.get("CONSOLE_WIDE_DEBUG"))


def run():
    ms_draw = 0
    screen = Screen()
    taps = Taps()
    link = Link()
    seen = 0
    lock = False
    shown = None
    idle = Idle(taps)
    while True:
        t0 = time.monotonic()
        if taps.n != seen:
            if (taps.n - seen) % 2:
                lock = not lock
            seen = taps.n
        im = None
        if link.state is None and not DEBUG:                # no Sample: the clock (and the news); drawn only when it changes
            im, key, moving = idle.frame()
            if not moving:
                if key == shown:
                    time.sleep(0.1)
                    continue
                shown = key
            else:
                shown = None
        else:
            shown = None
            taps.take()                                    # (touches with the Sample in: only the count matters)
            SLEEPING[0] = False                            # (the Sample in: the screen on, whatever the hour)
        if im is None:
            im = render(link.state, link, lock, int(t0 * 2) % 4)
        if DEBUG:
            dd = ImageDraw.Draw(im)
            dd.rectangle([400, 372, 880, 399], fill=(0, 0, 0), outline=(255, 255, 0))       # (a box of its own, over whatever is there)
            dd.text((410, 380), "ask %dms (sample %dms: %s)  draw %dms  %s" % (link.ms, (link.state or {}).get("ms", 0), (link.state or {}).get("parts", ""), ms_draw, link.state.get("wide") if link.state else "-"), fill=(255, 255, 0), font=F(14))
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
        imgs = {}
        frame = None
        want_frame = False
    link = L()
    link.imgs = {}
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
    img = Image.new("1", (128, 64), 0)
    ImageDraw.Draw(img).ellipse([20, 8, 108, 56], outline=1, width=4)
    ImageDraw.Draw(img).line([10, 32, 118, 32], fill=1, width=3)
    for k in ("sculpt", "cw78", "fx.chorus", "fx.reverb"):
        link.imgs[k] = img
    cards = [{"n": i + 1, "label": l, "text": v, "frac": f, "turning": i == 0, "choice": False}
             for i, (l, v, f) in enumerate([("DEST", "CUTOFF", 1), ("WAVE", "SINE", .1), ("SPEED", "1/4", .3), ("DEPTH", "+60", .8),
                                            ("PHASE", "0", 0), ("MODE", "FREE", 0)])]
    songd = {"on": True, "loop": True, "pick": 2, "playing": 3, "cur": 1,
             "slots": [{"slot": i, "name": n} for i, n in enumerate(["SCULPT", "CW-78", "MRSAMPLE", "SAMPLER"])],
             "rows": [{"pats": {str(i): (None if rnd.random() < .2 else rnd.randint(0, 3)) for i in range(4)}, "repeat": rnd.randint(1, 4)} for _ in range(12)]}
    sound = pages_sound = {"title": "CW-78", "slot": 2, "pages": ["KICK", "SNARE", "LFO 1", "LFO 2", "INSERT 1", "INSERT 2", "SENDS", "PADS"], "tab": 2,
                           "knobs": cards, "lfo": {"wave": "SINE", "n": 1, "now": 0.4, "depth": 60}}
    pages = {
        "tape": dict(base, wide="tape"),
        "sound": dict(base, wide="sound", sound={"title": "SCULPT", "slot": 1, "pages": ["SAMPLE", "FILTER", "SPACE", "MORE",
                                                                                      "MOD 1-2", "MOD 3-4", "LFO 1", "LFO 2"],
                                                  "tab": 0, "knobs": knobs, "synth": True,
                                                  "view": {"kind": "sample", "peaks": [int(100 * abs(math.sin(i / 20)) * rnd.random()) for i in range(240)], "pos": .35, "size": .6, "src": "SAMPLE"}}),
        "mrsample": dict(base, wide="sound", sound={"title": "MRSAMPLE", "slot": 3, "pages": ["SAMPLE", "FILTER", "AMP"], "tab": 0, "knobs": knobs, "synth": True,
                                                    "view": {"kind": "wave", "hi": [int(100 * abs(math.sin(i / 9)) * (0.3 + 0.7 * rnd.random())) for i in range(240)],
                                                             "lo": [int(100 * abs(math.sin(i / 9)) * (0.3 + 0.7 * rnd.random())) for i in range(240)]}}),
        "catch": dict(base, wide="sound", sound={"title": "CATCH", "slot": 4, "pages": ["PAD", "ENV"], "tab": 0, "knobs": knobs, "synth": False, "pads": [],
                                                 "view": {"kind": "catch", "peaks": [int(100 * abs(math.sin(i / 14)) * (0.2 + 0.8 * rnd.random())) for i in range(240)],
                                                          "start": .15, "end": .8, "secs": 3.2, "attack": .02, "release": .4, "mode": 1}}),
        "plain": dict(base, wide="sound", sound={"title": "OB-XD", "slot": 5, "pages": ["OSC", "FILTER", "ENV"], "tab": 1, "knobs": knobs, "synth": True, "octave": 1}),
        "synthseq": dict(base, wide="seq", playing=True,
                         seq_static={"kind": "notes", "title": "OB-XD", "slot": 5, "length": 32, "rate": "1/16", "root": "C", "scale": "MINOR",
                                     "degrees": [0, 2, 3, 5, 7, 8, 10], "spb": 4, "trip": False, "straight": True, "per_note": False,
                                     "notes": [[0, 48, 2, 110, 0, 1, 0, 0], [2, 55, 1, 90, 1, 1, 0, 0], [4, 51, 4, 100, 0, 1, 0, 0], [4, 58, 4, 70, 0, 1, 0, 0],
                                               [8, 60, 1, 120, 0, 1, 0, 0], [10, 63, 2, 80, 0, 1, 0, 0], [12, 67, 1, 100, 0, 1, 0, 0], [14, 55, 1, 60, 0, 1, 0, 0]]},
                         seq={"pattern": 2, "queued": None, "rec": False, "clock": 1.6, "anchor": 0.0, "first": 0, "selected": [4], "down": [], "at": 5, "lane": None}),
        "seq": dict(base, wide="seq", playing=True, seq_static={"kind": "drums", "title": "CW-78", "lanes": lanes, "trip": False},
                    seq={"pattern": 1, "clock": 11.0, "anchor": 0.0, "lane": 0, "first": 0, "selected": []}),
        "mixer": dict(base, wide="mixer"),
        "other": dict(base, wide="other"),
        "focus": dict(base, wide="focus", zoom=1),
        "make": dict(base, wide="make", make={"row": 1, "slots": [{"n": i + 1, "id": k, "name": n, "kind": kd, "pat": 2 if i == 1 else 0} for i, (k, n, kd) in enumerate(
            [("sculpt", "SCULPT", "SYNTH"), ("cw78", "CW-78", "DRUMS"), ("", "", ""), ("", "", ""), ("", "", ""), ("", "", ""), ("", "", ""), ("", "", "")])]}),
        "song": dict(base, wide="song", song=songd),
        "fx": dict(base, wide="fx", fx={"title": "SONG INSERT 1", "right": "CHORUS", "img": "fx.chorus", "knobs": True,
                                         "rows": [{"n": i + 1, "label": l, "text": v} for i, (l, v) in enumerate([("RATE", "0.8 HZ"), ("DEPTH", "45%"), ("DELAY", "12 MS"), ("FEEDBACK", "20%"), ("TONE", "55%"), ("WIDTH", "100%"), ("MIX", "35%"), ("LEVEL", "0 DB")])]}),
        "lfo": dict(base, wide="lfo", sound=sound),
        "arp": dict(base, wide="lfo", sound=dict(sound, tab=4, pages=["SAMPLE", "LFO 1", "INSERT 1", "SENDS", "ARP", "PADS"], knobs=[], lfo=None),
                    arp={"title": "ARP", "on": True, "rhythm": [2, 1, 1, 0, 1, 1, 0, 1, 2, 1, 0, 1, 1, 1, 0, 1], "rows": [
                        {"n": 1, "label": "ON", "options": ["OFF", "ON"], "at": 1}, {"n": 2, "label": "MODE", "options": ["UP", "DOWN", "UPDN", "RAND"], "at": 0},
                        {"n": 3, "label": "OCTAVE", "options": ["1", "2", "3", "4"], "at": 1}, {"n": 4, "label": "RATE", "options": ["1/4", "1/8", "1/16"], "at": 2},
                        {"n": 5, "label": "GATE", "text": "70%"}, {"n": 6, "label": "HOLD", "options": ["OFF", "ON"], "at": 0}]}),
        "auto": dict(base, wide="auto", auto={"title": "CW-78", "name": "SNARE", "slot": 2, "pattern": 1, "length": 16, "pick": 1, "held": 8, "held_value": "+3 ST",
                                              "first": 0, "at": 5, "rows": [{"label": "DECAY", "steps": {"1": "40", "5": "60", "9": "20"}},
                                                                            {"label": "TUNE", "steps": {"0": "-2", "2": "+1", "3": "+3", "8": "+3", "11": "0"}},
                                                                            {"label": "LEVEL", "steps": {"0": "100", "4": "80"}}]}),
    }
    stem = out[:-4] if out.endswith(".png") else out
    for name, st in pages.items():
        render(st, link, False).save("%s-%s.png" % (stem, name))
    render(None, link, False, 3).save("%s-waiting.png" % stem)
    pc = Pen()
    draw_waiting(pc, 0, time.mktime((2026, 12, 13, 21, 18, 0, 0, 0, -1)))
    pc.im.save("%s-clock.png" % stem)
    pc = Pen()
    draw_waiting(pc, 0, time.mktime((2026, 12, 9, 12, 58, 0, 0, 0, -1)))
    pc.im.save("%s-clock2.png" % stem)
    pc = Pen()
    draw_news(pc, [{"source": "NPR", "title": "Senate passes a short-term spending bill hours before a shutdown deadline, sending it to the president"},
                   {"source": "BBC", "title": "Scientists find the oldest known star map carved into a mammoth tusk"},
                   {"source": "LA Times", "title": "Rain returns to Southern California this week"}], dict(CLOCK_DEFAULT))
    pc.im.save("%s-news.png" % stem)
    for z, nm in ((0.45, "zoom-mid"), (1.0, "zoom")):                 # (a setting being turned: half way up, and all the way)
        zs = dict(pages["sound"])
        zs["sound"] = dict(zs["sound"], knobs=[dict(k, turning=(k["n"] == 2)) for k in zs["sound"]["knobs"]])
        zs["message"] = "BAS DRUMM TUNE 75"
        _zoom.update(i=1, z=z, t=time.monotonic() + 100)
        render(zs, link, False).save("%s-%s.png" % (stem, nm))
    print("saved %s-*.png" % stem)


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--test":
        test(sys.argv[2])
    else:
        run()
