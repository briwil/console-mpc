"""Console's own 320 x 240 screens for the MPC Sample (the Move's screen is 128 x 64, one bit per pixel).

mpc_app.py installs this on top of Console's pages.draw: for a page that has a native version (just the tape for now)
it draws the full-colour frame and hands it to the bridge through /tmp/console-native.rgb ("CNAT", a counter, then
320 x 240 RGB bytes); for every other page it removes that file and the bridge shows the Move's screen scaled up.
Nothing in Console's own files changes. If anything here fails, the page falls back to the Move screen.
"""
import os
import sys
import time

import numpy as np

import colour
import screen as _screen
import tape
import fxpages

W, H = 320, 240
WIDE = "other"            # the page on screen, for the wide screen (mpcui/widescreen.py): tape, sound, seq, mixer...
PATH = os.environ.get("CONSOLE_NATIVE", "/tmp/console-native.rgb")

BG = (16, 20, 24)
BAR = (34, 40, 46)
FG = (242, 235, 221)
MID = (150, 156, 160)
DIM = (90, 98, 106)
ACC = (232, 176, 75)
RED = (214, 72, 72)
GREEN = (110, 200, 130)
LANE = (22, 28, 34)
LANE_SEL = (28, 36, 46)
BOX = (50, 58, 66)
BOX_SEL = (68, 78, 92)
WHITE = (255, 255, 255)

_glyphs = {}


def _glyph(ch):
    g = _glyphs.get(ch)
    if g is None:
        cols = _screen.FONT.get(ch, _screen.FONT["?"] if ch.strip() else _screen.FONT[" "])
        g = np.zeros((7, 5), bool)
        for x, b in enumerate(cols):
            for y in range(7):
                if b & (1 << y):
                    g[y, x] = True
        _glyphs[ch] = g
    return g


_fonts = {}
_pxfonts = {}
_masks = {}
_HERE = os.path.dirname(os.path.abspath(__file__))
# Jersey 15 (a pixel font, OFL) is the look; Lato / Carlito / Barlow stay as fallbacks. A pixel font is only sharp at its own
# pixel size and whole multiples of it: Jersey 15's is 18 (so 18 / 36 / 54).
FONT_CANDIDATES = [(os.environ.get("CONSOLE_FONT", ""), 16),
                   (os.path.join(_HERE, "fonts", "Silkscreen-Regular.ttf"), 16),      # Silkscreen (OFL): 16 / 32 / 48 px
                   (os.path.join(_HERE, "fonts", "Jersey15-Regular.ttf"), 18),
                   (os.path.join(_HERE, "fonts", "Jersey15-Regular.ttf"), 18),
                   (os.path.join(_HERE, "fonts", "Carlito-Bold.ttf"), 13),
                   (os.path.join(_HERE, "..", "console", "move", "fonts", "BarlowCondensed-SemiBold.ttf"), 12)]
_chosen = []
SIZES = {2: 2, 3: 4, 4: 6, 5: 5, 6: 3}                      # scale -> multiple of the font's half-pixel-size: Silkscreen (base 16): 16 / 32 / 48 / 40 / 24 px


def _font(scale):
    """Text sizes: 1 = Console's own 5 x 7 pixel font (small labels); 2 / 3 / 4 = the pixel font (Jersey 15) at 1x / 2x / 3x of
    its pixel size (medium / big / huge). Returns the font with cap_h (capital height) and cap_pad, or None for size 1."""
    if scale == 1:
        return None
    if scale in _fonts:
        return _fonts[scale]
    f = None
    try:
        from PIL import ImageFont
        for path, base in FONT_CANDIDATES:
            if path and os.path.exists(path):
                f = ImageFont.truetype(path, (base // 2) * SIZES.get(scale, 2 * (scale - 1)))
                box = f.getbbox("H")
                f.cap_pad, f.cap_h = box[1], box[3] - box[1]
                break
    except Exception:
        f = None
    _fonts[scale] = f
    return f


def _mask(font, s, track=0):
    """The text as an alpha array (cached: the same words come up every frame). track: extra pixels between letters."""
    key = (id(font), s, track)
    m = _masks.get(key)
    if m is None:
        from PIL import Image, ImageDraw
        w = int(font.getlength(s) + track * max(0, len(s) - 1)) + 4
        if len(_masks) > 600:
            _masks.clear()
        im = Image.new("L", (max(1, w), font.size + 6), 0)
        dr = ImageDraw.Draw(im)
        dr.fontmode = "1"                                         # no smoothing: crisp pixels
        if track:
            x = 0.0
            for ch in s:
                dr.text((int(round(x)), 0), ch, font=font, fill=255)
                x += font.getlength(ch) + track
        else:
            dr.text((0, 0), s, font=font, fill=255)
        m = np.asarray(im, np.float32) / 255.0
        _masks[key] = m
    return m


_masks8 = {}
_cdraw = None


_cfill = None


def _load_cdraw():
    """libdrawtext.so (mpcui/drawtext.c) next to this file: the text drawn in C. None if it isn't there (numpy then)."""
    global _cdraw, _cfill
    if _cdraw is None:
        _cdraw = False
        if not os.environ.get("CONSOLE_NO_CDRAW"):
            try:
                import ctypes
                lib = ctypes.CDLL(os.path.join(_HERE, "libdrawtext.so"))
                lib.dt_blend.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_void_p,
                                         ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int]
                lib.dt_blend.restype = None
                _cdraw = lib.dt_blend
                try:                                            # (boxes too, in a newer library)
                    lib.dt_fill.argtypes = [ctypes.c_void_p] + [ctypes.c_int] * 8
                    lib.dt_fill.restype = None
                    _cfill = lib.dt_fill
                except AttributeError:
                    pass
            except Exception:                                   # noqa: BLE001
                _cdraw = False
    if _cfill is None:
        _cfill = False                                          # (no box drawing in C: numpy)
    return _cdraw


def _mask8(font, s, track=0):
    """_mask() as bytes (0..255), kept with its address for the C drawing: (array, pointer)."""
    key = (id(font), s, track)
    m = _masks8.get(key)
    if m is None:
        if len(_masks8) > 600:
            _masks8.clear()
        a = np.ascontiguousarray((_mask(font, s, track) * 255.0 + 0.5).astype(np.uint8))
        m = (a, a.ctypes.data)
        _masks8[key] = m
    return m


class Canvas:
    def __init__(self):
        self.px = np.empty((H, W, 3), np.uint8)
        self._pxp = self.px.ctypes.data         # (where the pixels are, for the C drawing)
        self.ox = 0                         # the colour pages draw between the side bars: everything is shifted by this
        self.styled = False
        self.clear()

    def clear(self, c=BG):
        self.px[:] = c
        self.ox = 0
        self.styled = False

    def rect(self, x, y, w, h, c):
        x0, y0 = max(0, int(x) + self.ox), max(0, int(y))
        x1, y1 = min(W, int(x + w) + self.ox), min(H, int(y + h))
        if x1 > x0 and y1 > y0:
            if _cfill is None:
                _load_cdraw()
            if _cfill:
                _cfill(self._pxp, W, x0, y0, x1, y1, int(c[0]), int(c[1]), int(c[2]))     # (in C: numpy took 0.7 ms a box on the Sample)
            else:
                self.px[y0:y1, x0:x1] = c

    def frame(self, x, y, w, h, c):
        self.rect(x, y, w, 1, c)
        self.rect(x, y + h - 1, w, 1, c)
        self.rect(x, y, 1, h, c)
        self.rect(x + w - 1, y, 1, h, c)

    def text(self, x, y, s, c=FG, scale=1, track=0):
        """Smooth text (Barlow Condensed, anti-aliased) if the font file is there, else the 5 x 7 pixel font.
        (x, y) is the top of the capital letters, the same place the pixel font had them; scale 2 = big."""
        s = str(s).upper()
        x += self.ox
        font = _font(scale)
        if font is None:
            return self._pixel_text(x, y, s, c, 1 if scale == 1 else scale - 1)
        blend = _load_cdraw()
        if blend:
            if x < 0:
                return
            a, ptr = _mask8(font, s, track)
            blend(self._pxp, W, H, x, y - font.cap_pad, ptr, a.shape[1], a.shape[0], int(c[0]), int(c[1]), int(c[2]))
            return
        a = _mask(font, s, track)
        if a is None:
            return
        y0 = y - font.cap_pad
        if y0 < 0:
            a, y0 = a[-y0:], 0                                   # (the font's blank top rows may fall off the screen)
        h, w = a.shape
        x1, y1 = min(W, x + w), min(H, y0 + h)
        if x < 0 or x1 <= x or y1 <= y0:
            return
        a = a[:y1 - y0, :x1 - x][..., None]
        region = self.px[y0:y1, x:x1].astype(np.float32)
        self.px[y0:y1, x:x1] = (region * (1 - a) + np.array(c, np.float32) * a).astype(np.uint8)

    @staticmethod
    def pxfont(px):
        """The pixel font at exactly px pixels (sharp at whole multiples of 8), with cap_h / cap_pad."""
        f = _pxfonts.get(px)
        if f is None:
            from PIL import ImageFont
            for path, _base in FONT_CANDIDATES:
                if path and os.path.exists(path):
                    f = ImageFont.truetype(path, px)
                    box = f.getbbox("H")
                    f.cap_pad, f.cap_h = box[1], box[3] - box[1]
                    break
            _pxfonts[px] = f
        return f

    def text_px(self, x, baseline, s, c, px, track=0):
        """Text at exactly px pixels, its left edge at x and the bottom of its capitals on the line `baseline` (no ox shift)."""
        font = self.pxfont(px)
        s = str(s).upper()
        blend = _load_cdraw()
        if blend:
            a, ptr = _mask8(font, s, track)
            blend(self._pxp, W, H, int(x), int(baseline) - font.cap_h - font.cap_pad, ptr, a.shape[1], a.shape[0],
                  int(c[0]), int(c[1]), int(c[2]))
            return
        a = _mask(font, s, track)
        y0 = int(baseline) - font.cap_h - font.cap_pad
        x = int(x)
        h, w = a.shape
        if y0 < 0:
            a, y0 = a[-y0:], 0
            h = a.shape[0]
        if x < 0:
            a, x = a[:, -x:], 0
            w = a.shape[1]
        x1, y1 = min(W, x + w), min(H, y0 + h)
        if x1 <= x or y1 <= y0:
            return
        a = a[:y1 - y0, :x1 - x][..., None]
        region = self.px[y0:y1, x:x1].astype(np.float32)
        self.px[y0:y1, x:x1] = (region * (1 - a) + np.array(c, np.float32) * a).astype(np.uint8)

    def text_in(self, x, top, h, s, c=FG, scale=1, track=0):
        """Text with its capitals centred in the band top .. top + h."""
        font = _font(scale)
        cap = font.cap_h if font is not None else 7 * (1 if scale == 1 else scale - 1)
        self.text(x, top + (h - cap) // 2, s, c, scale, track)

    def _pixel_text(self, x, y, s, c, scale):
        for ch in s:
            g = _glyph(ch)
            if scale > 1:
                g = np.kron(g, np.ones((scale, scale), bool))
            gh, gw = g.shape
            if 0 <= x and x + gw <= W and 0 <= y and y + gh <= H:
                self.px[y:y + gh, x:x + gw][g] = c
            x += 6 * scale

    @staticmethod
    def width(s, scale=1, track=0):
        font = _font(scale)
        if font is None:
            return len(str(s)) * 6 * (1 if scale == 1 else scale - 1)
        return int(font.getlength(str(s).upper()) + track * max(0, len(str(s)) - 1) + 0.5)

    def bytes(self, seq):
        return b"CNAT" + int(seq & 0xFFFFFFFF).to_bytes(4, "little") + self.px.tobytes()


canvas = Canvas()
_seq = 0
_last = None


SIDE_L, SIDE_R = (105, 63, 24), (240, 193, 44)        # the bars down both sides of the colour pages (brown, yellow)
OX, CW = 24, 272                                       # and the width between them


def begin():
    """Starts a colour page: black, drawn between the side bars."""
    canvas.clear((0, 0, 0))
    canvas.ox = OX
    canvas.styled = True


_popT = None


def _arp_pop_up():
    """True while the ARP pop-up is showing."""
    T = _popT
    return bool(T is not None and getattr(T, "arp_pop", 0) and T.engine and T.synth_shown() and (T.drum_page or T.seq_page))


def _pads_pop_up():
    """True while the PADS pop-up (PAD FX) is showing."""
    T = _popT
    return bool(T is not None and getattr(T, "pads_pop", 0) and T.engine and (T.drum_page or T.seq_page))


def _pad_label():
    """The pad mode's name (PADS, KNOB FX, SEQ, STEP SETTINGS) for a second, in a box in the middle of the screen."""
    T = _popT
    pl = getattr(T, "pad_label", None) if T is not None else None
    if not pl or not pl[1] or time.monotonic() >= pl[0]:
        return
    c = canvas
    f = c.pxfont(16)
    tw = fxpages.text_width(f, pl[1], -1)
    w, h = tw + 36, 40
    x0, y0 = (W - w) // 2, (H - h) // 2
    c.rect(x0 - 2, y0 - 2, w + 4, h + 4, WHITE)
    c.rect(x0, y0, w, h, (14, 16, 14))
    c.text_px(x0 + 18, y0 + h // 2 + f.cap_h // 2, pl[1], WHITE, 16, -1)


_intro = {"t0": None, "done": True}                  # (the welcome screen is off: Console opens straight on its first page)


def intro_dismiss():
    """Left button 1, 2 or 3 (B1 / B2 / B3): the start-up animation goes away."""
    _intro["done"] = True


def _intro_draw():
    """The start-up animation, over the page, from the first frame Console shows; it holds on its last frame until a button is pressed."""
    if _intro["done"]:
        return False
    try:
        import intro
        now = time.monotonic()
        if _intro["t0"] is None:
            _intro["t0"] = now
        intro.frame_at(now - _intro["t0"])(canvas)
        return True
    except Exception:
        _intro["done"] = True
        import traceback
        print("intro error:\n" + traceback.format_exc(), flush=True)
        return False


def _write_frame():
    global _seq, _last
    data = canvas.px.tobytes()
    if data != _last or not os.path.exists(PATH):
        _last = data
        _seq += 1
        tmp = PATH + ".tmp"
        with open(tmp, "wb") as f:
            f.write(b"CNAT" + _seq.to_bytes(4, "little") + data)
        os.replace(tmp, PATH)


def show_intro_now():
    """As soon as the screen code is loaded (before the engine and the pages start): the start-up screen replaces whatever the last run left."""
    try:
        if _intro_draw():
            _write_frame()
    except Exception:
        pass


def publish():
    global _seq, _last
    if _intro_draw():
        try:
            import exitmenu
            canvas.ox = 0
            exitmenu.draw(canvas, W, H)                  # Shift + STOP on the welcome screen: the leave menu over it
        except Exception:
            pass
        _write_frame()
        return
    try:
        import transition
        transition.apply(canvas, _popT)                  # a new page slides in (sideways: another stage; up / down: deeper)
    except Exception:
        import traceback
        print("transition error:\n" + traceback.format_exc(), flush=True)
    try:
        _pad_label()
    except Exception:
        import traceback
        print("pad label error:\n" + traceback.format_exc(), flush=True)
    if _pads_pop_up():
        try:
            fxpages.draw_pads_popup(_popT, sys.modules[__name__])
        except Exception:
            import traceback
            print("pads pop-up error:\n" + traceback.format_exc(), flush=True)
    if _arp_pop_up():
        try:
            fxpages.draw_arp_popup(_popT, sys.modules[__name__])      # (over the page that was just drawn)
        except Exception:
            import traceback
            print("arp pop-up error:\n" + traceback.format_exc(), flush=True)
    try:
        import stagebar
        stagebar.draw(canvas, _popT, W, OX, ACC)      # MAKE  MIX  TAPE along the top (and the pads' mode, or a message)
    except Exception:
        import traceback
        print("stage bar error:\n" + traceback.format_exc(), flush=True)
    try:
        import songdeck
        songdeck.draw(canvas, W, H)                  # a song being cut (MrSample, the Sampler): its screen over the page
    except Exception:
        import traceback
        print("song screen draw error:\n" + traceback.format_exc(), flush=True)
    try:
        import exitmenu
        canvas.ox = 0
        exitmenu.draw(canvas, W, H)                  # Shift + STOP: the leave-Console menu, over the page
    except Exception:
        import traceback
        print("exit menu draw error:\n" + traceback.format_exc(), flush=True)
    if canvas.styled:
        canvas.ox = 0
        canvas.rect(0, 0, OX, H, SIDE_L)
        canvas.rect(W - OX, 0, OX, H, SIDE_R)
    data = canvas.px.tobytes()
    if data == _last and os.path.exists(PATH):
        return
    _last = data
    _seq += 1
    tmp = PATH + ".tmp"
    with open(tmp, "wb") as f:
        f.write(b"CNAT" + _seq.to_bytes(4, "little") + data)
    os.replace(tmp, PATH)


MODE_PATH = os.environ.get("CONSOLE_PAGEMODE", "/tmp/console-pagemode")
_mode = None
_pad_mask = None              # which pads are knobs when they are not the first few (a page with gaps: ENDLESS pads 1-3 and 5-7 = 0x77); set by the page like _pad_n
_pad_extra = False           # the page has two more knobs on pads 15 and 16 (CATCH: INPUT, BACKING); set by the page, used by set_mode
_pad_n = None                 # how many settings the page just drawn has (set by the page, used by set_mode)
_synth = False            # the instrument shown is a synth (set every frame by the draw wrapper)


def set_mode(ch):
    """Tells the bridge which page is up: "A" = the tape recorder page (its own buttons), "T" = the tape-style pages (instruments, song, mixer: the pads are the step buttons), "O" = anything else."""
    global _mode
    if ch in ("Q", "R", "N", "P", "S", "L") and _arp_pop_up():
        ch = "B" if _popT.mlfo.arp_second() else "U"          # B: ARP 2 (three settings: GLIDE, BEND, SEQUENCER). The ARP pop-up: KNOB FX on by itself, SEQ = the pads are its 16 steps, pads 9-16 play (bridge/mapping.h)
    elif ch in ("Q", "R", "N", "P", "S", "L") and _pads_pop_up():
        ch = "X" if _popT.mlfo.has_arp() else "Z"     # the PADS pop-up: KNOB FX on by itself, only pads 1-5 (a drum machine: 1-4, SEQUENCER the 4th) are its settings, pads 9-16 play (bridge/mapping.h)
    ch = ch + ("y" if _synth else "")        # y: the instrument is a synth (the bridge lays the note pads out in order)
    global _pad_extra
    if ch[0] in "QR" and _pad_extra:
        ch += "c"                            # c: pads 15 and 16 are knobs too (bridge/mapping.h)
    _pad_extra = False
    global _pad_n
    if ch[0] in "QRNOSTL" and isinstance(_pad_n, int) and 0 <= _pad_n < 8:
        ch += "n%d" % _pad_n                 # n<k>: only k pads are knobs in KNOB FX (the page has k settings); the others stay dark
    global _pad_mask
    if ch[0] in "QRNOSTL" and isinstance(_pad_mask, int) and 0 <= _pad_mask < 255:
        ch += "m%02x" % _pad_mask            # m<hex>: exactly these pads are knobs (bit 0 = pad 1)
    _pad_n = None
    _pad_mask = None
    if ch == _mode:
        return
    _mode = ch
    try:
        with open(MODE_PATH + ".tmp", "w") as f:
            f.write(ch)
        os.replace(MODE_PATH + ".tmp", MODE_PATH)
    except OSError:
        pass


def remove():
    global _last
    _last = None
    set_mode("O")
    try:
        os.remove(PATH)
    except OSError:
        pass


# ------------------------------------------------------------------ the tape

TOP_H, RULER_Y, RULER_H, LANES_Y, LANE_H, BOTTOM_H = 16, 17, 14, 33, 24, 15


def draw_tape(T):
    """The tape page in the author's design: see tapepage.py."""
    import tapepage
    tapepage.draw(T, sys.modules[__name__])


# ------------------------------------------------------------------ the zoomed track

def draw_focus(T):
    """The zoomed track in the author's design: see tapepage.py."""
    import tapepage
    tapepage.draw_focus(T, sys.modules[__name__])


def draw_roll(T):
    """The sequencer as a roll (rollpage.py). False if it could not be drawn: the old pages are used from then on."""
    try:
        import rollpage
        if rollpage.DISABLED:
            return False
        rollpage.draw(T, sys.modules[__name__])
        return True
    except Exception:
        import traceback
        print("roll error (the old sequencer pages are used now):\n" + traceback.format_exc(), flush=True)
        try:
            import rollpage
            rollpage.DISABLED = True
        except Exception:
            pass
        return False


def draw_autoroll(T):
    """The automation page as a roll (autoroll.py). False if it could not be drawn: the old page is used from then on."""
    try:
        import autoroll
        if autoroll.DISABLED:
            return False
        autoroll.draw(T, sys.modules[__name__])
        return True
    except Exception:
        import traceback
        print("automation roll error (the old automation page is used now):\n" + traceback.format_exc(), flush=True)
        try:
            import autoroll
            autoroll.DISABLED = True
        except Exception:
            pass
        return False


def draw_seq(T):
    """The drum sequencer in the sound page's style: see soundpage.py."""
    import soundpage
    soundpage.draw_seq(T, sys.modules[__name__])


def knobs_lane(ms):
    return ms.knob_list()



# ------------------------------------------------------------------ the colour blocks

def fit_text(label, w, scales=(2,), track=-2):
    """The largest of the scales (first = largest) whose text fits in w pixels; else the 5 x 7 font (scale 1)."""
    c = canvas
    for sc in scales:
        if c.width(label, sc, track) <= w:
            return sc
    return 1


def big_title(title, y):
    """The page's name as large as fits (Silkscreen 48 px with the letters tucked in, then 32, then 16)."""
    c = canvas
    for sc, tr in ((4, -7), (3, -5), (2, -2)):
        if c.width(title, sc, tr) <= CW - 4 or sc == 2:
            c.text(3, y, title, WHITE, sc, tr)
            return


def block(x, y, w, h, body, label, value="", frac=None, hot=False, band_h=19, vscales=(5, 3, 2)):
    """A colour block: a label band (the colour at half strength) with the name centred in white, the body in the colour
    with the value centred and large in white and, from the bottom up, 41% white over it showing how far the value is
    (frac 0..1; None: no bar, e.g. a menu choice). hot: a white frame."""
    c = canvas
    c.rect(x, y, w, band_h, colour.band(body))
    c.rect(x, y + band_h, w, h - band_h, body)
    if frac is not None:
        fh = int((h - band_h) * max(0.0, min(1.0, frac)))
        if fh:
            c.rect(x, y + h - fh, w, fh, colour.light(body))
    label = str(label)
    ls = fit_text(label, w - 4, (2,), -2)
    if ls == 1:
        label = label[:max(2, (w - 4) // 6)]
    lw = c.width(label, ls, -2 if ls > 1 else 0)
    c.text_in(x + (w - lw) // 2, y, band_h, label, WHITE, ls, -2 if ls > 1 else 0)
    v = str(value)
    vs = fit_text(v, w - 6, vscales, -4 if vscales[0] >= 5 else -2)
    tr = (-4 if vs >= 5 else -2) if vs > 1 else 0
    if vs == 1:
        v = v[:max(1, (w - 6) // 6)]
    vw = c.width(v, vs, tr)
    c.text_in(x + (w - vw) // 2, y + band_h, h - band_h, v, WHITE, vs, tr)
    if hot:
        c.frame(x, y, w, h, WHITE)
        c.frame(x + 1, y + 1, w - 2, h - 2, WHITE)


# ------------------------------------------------------------------ the sound pages

_touched = []                                                    # knob-mode pads held (knob numbers 0-7), the last one wins
MENU_KINDS = ("menu", "onoff", "voice", "vel_target", "lfo_target")


LINGER = 0.5                                                     # seconds a turned setting stays big after the last turn (K1-K3, FADER, the wheel)
_released = [0.0]                                                # when a knob-mode pad was last let go


def set_touch(knob, down):
    """Called from the board for the touch notes the bridge sends in knob mode (a pad held = that knob touched)."""
    if knob in _touched:
        _touched.remove(knob)
        if not down:
            _released[0] = time.monotonic()
    if down:
        _touched.append(knob)


def recent(when, now):
    """Was the setting turned just now? Not after its pad was let go: then it shrinks straight away."""
    return now - when < LINGER and when > _released[0]


def draw_sound(T):
    """An instrument's sound page: see soundpage.py (the green frame, the setting being turned grows, the rest go dark; animated)."""
    import soundpage
    soundpage.draw(T, sys.modules[__name__])


def on_sound_page(T, menu):
    """True when pages.draw would draw sound_page itself (not the sample browser, LFO / insert / arp pages or presets)."""
    if menu is not None and (menu.open or menu.kits.open):
        return False
    if T.fx_page or T.seq_page or not T.drum_page:
        return False
    try:
        if T.punch.active() or T.auto.active() or T.sbrowse.active or T.mlfo.active():
            return False
        if getattr(T, "presets", None) is not None and T.presets.on_page():
            return False
        return T.engine is not None and T.engine.drums is not None
    except Exception:
        return False


def on_tape_page(T, menu):
    """True when Console's own pages.draw would be drawing the tape page (see the end of its if / elif chain)."""
    if menu is not None and (menu.open or menu.kits.open):
        return False
    pop = getattr(T, "input_popup", None)
    if pop and time.monotonic() < pop[0] and not (T.seq_page or T.drum_page or T.inst_page or T.fx_page):
        return False
    if T.fx_page or T.seq_page or T.drum_page or T.inst_page or getattr(T, "song_page", False):
        return False
    return True


# ------------------------------------------------------------------ the mixer

def on_mixer_page(T, menu):
    if menu is not None and (menu.open or menu.kits.open):
        return False
    return T.fx_page == "mixer" and T.engine is not None


def draw_mixer(T):
    """The mixer in the sound page's style: see soundpage.py."""
    import soundpage
    soundpage.draw_mixer(T, sys.modules[__name__])


# ------------------------------------------------------------------ instruments list, project menu, settings

def on_inst_list(T, menu):
    if menu is not None and (menu.open or menu.kits.open):
        return False
    if T.fx_page or T.seq_page or T.drum_page or not T.inst_page or T.engine is None:
        return False
    return T.instp.mode is None                                  # (the picker, and change / remove / show-hide: the Move screen)


def _top(title, right=""):
    c = canvas
    c.clear()
    c.rect(0, 0, W, TOP_H, BAR)
    c.text_in(4, 0, TOP_H, title, ACC)
    if right:
        c.text_in(W - 4 - c.width(right), 0, TOP_H, right, MID)


def _bottom(T, hint, msg=""):
    c = canvas
    c.rect(0, H - BOTTOM_H, W, BOTTOM_H, BAR)
    if msg:
        c.text_in(4, H - BOTTOM_H, BOTTOM_H, msg[:44], ACC)
    elif T is not None and T.message and time.monotonic() < T.message_until:
        c.text_in(4, H - BOTTOM_H, BOTTOM_H, T.message[:44], ACC)
    else:
        c.text_in(4, H - BOTTOM_H, BOTTOM_H, hint, DIM)


def sp_width(c, text):
    import soundpage
    return soundpage.text_width(c.pxfont(8), text, 0)


def draw_inst_list(T):
    """MAKE's home: the 8 instruments as blocks (homeview.py); the old list if that fails."""
    try:
        import homeview
        homeview.draw(T, sys.modules[__name__])
    except Exception:
        import traceback
        print("home view error:\n" + traceback.format_exc(), flush=True)
        import soundpage
        soundpage.draw_inst_list(T, sys.modules[__name__])


def on_project_menu(menu):
    return menu is not None and menu.open and getattr(menu, "mode", "") == "list"


def draw_project_menu(T, menu):
    import menu as menu_mod
    c = canvas
    shift = bool(getattr(T, "shift_held", lambda: False)())
    e = menu.engine
    begin()
    title = ((e.song or "UNTITLED") if e else "DEMO").upper()[:14]
    c.text(6, 7, title, WHITE, 2, -2)
    msg = str(getattr(menu, "msg", "") or "").upper()
    if msg:
        c.text(CW - 4 - c.width(msg[:14]), 8, msg[:14], ACC)
    cols = colour.pick("projectmenu", 4)
    msc = 3 if max(c.width(t, 3, -2) for t in ("DELETE PROJECT", "RENAME PROJECT", "LOAD PROJECT", "SETTINGS")) <= CW - 24 else 2
    for i, (label, _) in enumerate(menu_mod.ITEMS):
        text = {"NEW": "DELETE PROJECT" if shift else "NEW PROJECT", "SAVE": "RENAME PROJECT" if shift else "SAVE PROJECT",
                "LOAD": "LOAD PROJECT", "SETTINGS": "SETTINGS"}[label]
        y = 22 + i * 55
        c.rect(0, y, CW, 52, cols[i])
        c.rect(0, y, 8, 52, colour.band(cols[i]))
        c.text_in(16, y, 52, text, WHITE, msc, -2)
        if i == menu.choice:
            c.frame(0, y, CW, 52, WHITE)
            c.frame(1, y + 1, CW - 2, 50, WHITE)


def on_settings(menu):
    return menu is not None and menu.open and getattr(menu, "mode", "") == "settings"


def draw_settings(T, menu):
    import menu as menu_mod
    c = canvas
    names = {"TIMESIG": "TIME SIG", "FORMAT": "EXPORT", "UPDATE": "UPDATE", "SCREEN": "SCREEN", "METRONOME": "METRO", "COUNTIN": "COUNT IN", "RECTIMING": "REC TIME", "INPUTSRC": "INPUT", "NOANIM": "NO ANIM"}
    begin()
    c.text(6, 7, "SETTINGS", WHITE, 2, -2)
    rows = menu_mod.SETTINGS
    fit = 6
    first = max(0, min(menu.row - fit + 1, len(rows) - fit)) if len(rows) > fit else 0
    full = str(menu.setting_text(rows[menu.row]) or "")
    msg = str(getattr(menu, "msg", "") or "") or (menu.update_message() if rows[menu.row] == "UPDATE" else "") or full
    note = ("TURN, PUSH: DONE" if menu.editing else msg).upper()[:20]
    c.text(CW - 4 - c.width(note), 8, note, ACC if menu.editing else MID)
    cols = colour.pick("settings", len(rows))
    for i, what in enumerate(rows):
        if not first <= i < first + fit:
            continue
        y = 22 + (i - first) * 36
        on = i == menu.row
        label = names.get(what, menu_mod.LABELS.get(what, what))
        short = str(menu.setting_text(what) or "").split("  ")[0].split(": ")[0].upper()[:10]
        body = cols[i]
        c.rect(0, y, 104, 34, colour.band(body))
        c.rect(104, y, CW - 104, 34, body)
        c.text_in(6, y, 34, str(label).upper()[:8], WHITE, 2, -2)
        sc = fit_text(short, CW - 104 - 10, (2,), -2)
        vw = c.width(short, sc, -2 if sc > 1 else 0)
        vx = CW - 5 - vw
        if on and menu.editing:
            c.rect(vx - 4, y + 4, vw + 8, 26, WHITE)
            c.text_in(vx, y, 34, short, body, sc, -2 if sc > 1 else 0)
        else:
            c.text_in(vx, y, 34, short, WHITE, sc, -2 if sc > 1 else 0)
        if on:
            c.frame(0, y, CW, 35, WHITE)
            c.frame(1, y + 1, CW - 2, 33, WHITE)


# ------------------------------------------------------------------ the song page

def on_song_page(T, menu):
    if menu is not None and (menu.open or menu.kits.open):
        return False
    if T.fx_page or T.seq_page or T.drum_page or T.inst_page or not getattr(T, "song_page", False) or T.engine is None:
        return False
    return not T.sbrowse.active


def draw_song(T):
    """The song page in the sound page's style: see soundpage.py."""
    import soundpage
    soundpage.draw_song(T, sys.modules[__name__])


def on_synth_seq_page(T, menu):
    """True when pages.draw would draw a synth's sequencer."""
    if menu is not None and (menu.open or menu.kits.open):
        return False
    try:
        if T.fx_page or not T.seq_page or not T.synth_shown():
            return False
        if getattr(T, "punch", None) is not None and T.punch.active():
            return False
        if getattr(T, "auto", None) is not None and T.auto.active():
            return False
        return bool(T.msyn.active())
    except Exception:
        return False


def draw_synth_seq(T):
    """A synth's sequencer in the drum sequencer's look: see soundpage.py."""
    import soundpage
    soundpage.draw_synth_seq(T, sys.modules[__name__])


def on_seq_page(T, menu):
    """True when pages.draw would draw seq_page for a drum lane (not the synth's sequencer, punch FX or automation)."""
    if menu is not None and (menu.open or menu.kits.open):
        return False
    if T.fx_page or not T.seq_page:
        return False
    if getattr(T, "punch", None) is not None and T.punch.active():
        return False
    if getattr(T, "auto", None) is not None and T.auto.active():
        return False
    try:
        return not T.synth_shown()
    except Exception:
        return False


def install(pages):
    """Wraps pages.draw: the original always runs (it draws the Move screen); then, on the tape page, ours replaces it."""
    original = pages.draw
    state = {"errors": 0}
    tm = {"last": 0.0, "n": {}, "sum": {}, "max": {}, "gap": {}, "out": 0.0, "orig": 0.0}

    def draw(f, T, menu=None):
        global _popT
        _popT = T
        t_o = time.perf_counter()
        original(f, T, menu)
        tm["orig"] = tm.get("orig", 0.0) + time.perf_counter() - t_o
        try:
            import metronome
            import stepentry
            stepentry.deselect(T)
            global _synth
            e_ = T.engine
            _synth = bool(e_ and e_.slot is not None and e_.slots[e_.slot] and e_.is_synth(e_.slots[e_.slot]))
            metronome.tick(T)                        # (while recording with the metronome on: tells the bridge when the beats are)
        except Exception:
            pass
        try:
            T._mpc_menu = menu                       # (so the wheel handler knows a menu is open and leaves the wheel alone)
        except Exception:
            pass
        try:
            import demostate
            demostate.write(T)                       # (only while the demo runner runs: what's on screen, for it to find its way)
        except Exception:
            pass
        import namescan
        import leakhunt
        job = namescan if namescan.ACTIVE else leakhunt if leakhunt.ACTIVE else None
        if job is not None:                          # reading every synth's preset names (tools/scan-names.sh), or the leak hunt (tools/leak-hunt.sh): its own screen
            try:
                job.tick(T)
                job.draw(sys.modules[__name__])
                publish()
                set_mode("O")
            except Exception:
                import traceback
                (namescan._log if job is namescan else leakhunt.say)(traceback.format_exc())
            return
        try:
            import screenrec, menu as _mm
            screenrec.tick(T, menu, on_settings(menu), _mm)          # Shift on SETTINGS reveals SCREEN REC
        except Exception:
            pass
        global WIDE
        WIDE = "other"                               # (no page of ours below: the Move screen, scaled up)
        try:
            card = T.pagefx.state() if getattr(T, "pagefx", None) is not None else None
            if card is None and T.engine and on_tape_page(T, menu):
                WIDE = "tape" if T.focus.track is None else "focus"      # (the wide screen: which page this is)
                (draw_tape if T.focus.track is None else draw_focus)(T)
                publish()
                set_mode("A")
                return
            if card is None and T.engine and (on_project_menu(menu) or on_settings(menu)):
                WIDE = "menu"
                remove()                                      # the project menu and settings keep Console's own look (the Move screen, scaled up)
                set_mode("N")
                return
            if card is None and T.engine and on_inst_list(T, menu):
                WIDE = "make"
                draw_inst_list(T)
                publish()
                set_mode("T")
                return
            if card is None and T.engine and on_song_page(T, menu):
                WIDE = "song"
                draw_song(T)
                publish()
                set_mode("W%d" % max(0, min(8, len(T.song.slots()))))   # W: the song page (as T, but SEQ goes to the sequencer); then how many instruments (only those pads light in KNOB FX)
                return
            if card is None and T.engine and on_mixer_page(T, menu):
                WIDE = "mixer"
                draw_mixer(T)
                publish()
                set_mode("T")
                return
            if card is None and T.engine and fxpages.on_fx_page(T, menu):
                WIDE = "fx"
                fxpages.draw_fx(T, sys.modules[__name__])
                publish()
                set_mode("O")
                return
            if card is None and T.engine and fxpages.on_lfo_page(T, menu):
                WIDE = "lfo"
                fxpages.draw_lfo(T, sys.modules[__name__])
                publish()
                set_mode("N" if fxpages._guitar(T) else "R")      # R: SEQ goes to the sequencer (not on GUITAR)
                return
            if card is None and T.engine and fxpages.on_presets_page(T, menu):
                WIDE = "presets"
                fxpages.draw_presets(T, sys.modules[__name__])
                publish()
                set_mode("N" if fxpages._guitar(T) else "R")      # R: SEQ goes to the sequencer (not on GUITAR)
                return
            if card is None and T.engine and fxpages.on_punch_page(T, menu):
                WIDE = "punch"
                fxpages.draw_punch(T, sys.modules[__name__])
                publish()
                set_mode("O")
                return
            if card is None and T.engine and fxpages.on_auto_page(T, menu):
                WIDE = "auto"
                rolled = draw_autoroll(T)
                if not rolled:
                    fxpages.draw_auto(T, sys.modules[__name__])
                publish()
                set_mode("L" if rolled else "V")                     # L: as the roll (the pots' positions); V: AUTOMATION's old pop-up (K1's position is the value)
                return
            if card is None and T.engine and on_sound_page(T, menu):
                WIDE = "sound"
                draw_sound(T)
                publish()
                set_mode("N" if fxpages._guitar(T) else "Q")      # Q: SEQ goes to the sequencer (not on GUITAR: it has none)
                return
            if card is None and T.engine:
                import endlesspage
                if endlesspage.on_page(T, menu):                    # the instrument plays ENDLESS: its page instead of the steps
                    WIDE = "endless"
                    endlesspage.draw(T, sys.modules[__name__])
                    publish()
                    set_mode("N")                                    # N: the pads stay pads (no step mode)
                    return
            if card is None and T.engine and on_synth_seq_page(T, menu):
                WIDE = "seq"
                rolled = draw_roll(T)
                if not rolled:
                    draw_synth_seq(T)
                publish()
                set_mode("L" if rolled else "P" if T.msyn.selected else "S")
                return
            if card is None and T.engine and on_seq_page(T, menu):
                WIDE = "seq"
                rolled = draw_roll(T)
                if not rolled:
                    draw_seq(T)
                publish()
                set_mode("L" if rolled else "P" if T.mseq.selected else "S")
                return
        except Exception:
            import traceback
            state["errors"] += 1
            if state["errors"] < 4:
                print("native screen error:\n" + traceback.format_exc(), flush=True)
        remove()

    def timed(f, T, menu=None):
        """While /tmp/console-drawtime exists: how long each page takes to draw, and how often it is drawn, written to
        /tmp/console-drawtime.txt every 2 seconds."""
        if os.path.exists("/tmp/console-drawprof"):           # where a frame's time goes: 40 frames, then /tmp/console-drawprof.txt
            import cProfile
            if "prof" not in tm:
                tm["prof"], tm["pn"] = cProfile.Profile(), 0
            tm["prof"].enable()
            draw(f, T, menu)
            tm["prof"].disable()
            tm["pn"] += 1
            if tm["pn"] >= 40:
                import io
                import pstats
                out = io.StringIO()
                st = pstats.Stats(tm["prof"], stream=out)
                st.sort_stats("cumulative").print_stats(45)
                st.sort_stats("tottime").print_stats(25)
                try:
                    with open("/tmp/console-drawprof.txt", "w") as fh:
                        fh.write("40 frames of %s\n" % WIDE + out.getvalue())
                    os.remove("/tmp/console-drawprof")
                except OSError:
                    pass
                tm.pop("prof", None)
            return
        if not os.path.exists("/tmp/console-drawtime"):
            draw(f, T, menu)
            return
        t0 = time.perf_counter()
        draw(f, T, menu)
        t1 = time.perf_counter()
        k = WIDE
        tm["n"][k] = tm["n"].get(k, 0) + 1
        tm["sum"][k] = tm["sum"].get(k, 0.0) + (t1 - t0)
        tm["max"][k] = max(tm["max"].get(k, 0.0), t1 - t0)
        if tm["last"]:
            tm["gap"][k] = tm["gap"].get(k, 0.0) + (t0 - tm["last"])
        tm["last"] = t0
        if t1 - tm["out"] >= 2.0:
            playing = bool(getattr(getattr(T, "engine", None), "playing", False))
            frames = sum(tm["n"].values())
            lines = ["%-8s %s  draw %.1f ms (worst %.1f; the Move page under it %.1f)  every %.1f ms (%d frames)%s" % (
                k2, "playing" if playing else "stopped", 1000 * tm["sum"][k2] / tm["n"][k2], 1000 * tm["max"][k2],
                1000 * tm["orig"] / max(1, frames),
                1000 * tm["gap"].get(k2, 0.0) / max(1, tm["n"][k2] - 1), tm["n"][k2], "") for k2 in tm["n"]]
            try:
                with open("/tmp/console-drawtime.txt", "a") as fh:
                    fh.write(time.strftime("%H:%M:%S ") + "\n         ".join(lines) + "\n")
            except OSError:
                pass
            tm.update(n={}, sum={}, max={}, gap={}, out=t1, orig=0.0)

    pages.draw = timed
