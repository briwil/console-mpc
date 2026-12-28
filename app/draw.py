"""Drawing things every page uses: the colours, Console's own pixel font, and the four words along the top."""
import os

import pygame

WHITE, INK, GREY, LIGHT = (255, 255, 255), (235, 235, 235), (130, 130, 130), (90, 90, 90)
DIM, ON, BEAT = (143, 166, 124), (168, 198, 144), (52, 66, 31)
STAGES, STAGE_ON, STAGE_OFF = ("INSTR", "SONG", "MIX", "TAPE"), (242, 235, 221), (70, 92, 60)

_pxf, _cwcache, _fontpath = {}, {}, []


def _where():
    """Where Console's font file is: beside the Brick's files first (the update puts it there), then the usual places; only if it is in
    none of them, a search through Console's whole folder (slow: tens of thousands of files, once)."""
    if _fontpath:
        return _fontpath[0]
    here = os.path.dirname(os.path.abspath(__file__))
    for path in (os.environ.get("CONSOLE_FONT", ""), os.path.join(here, "Silkscreen-Regular.ttf"),
                 os.path.join(here, "..", "mpcui", "fonts", "Silkscreen-Regular.ttf"),
                 os.path.join(here, "..", "brick", "Silkscreen-Regular.ttf"),
                 os.path.join(here, "..", "mpc", "fonts", "Silkscreen-Regular.ttf")):
        if path and os.path.exists(path):
            _fontpath.append(path)
            return path
    for root in (os.environ.get("CONSOLE_HOME", ""), os.path.join(here, "..")):
        for d, _dirs, files in os.walk(root) if root else ():
            if "Silkscreen-Regular.ttf" in files:
                _fontpath.append(os.path.join(d, "Silkscreen-Regular.ttf"))
                return _fontpath[0]
    _fontpath.append(None)
    return None


def _font(px):
    """Console's own pixel font (Silkscreen), at px pixels: found next to Console's files; None if it can't be."""
    if px in _pxf:
        return _pxf[px]
    f = None
    try:
        from PIL import ImageFont
        path = _where()
        if path:
            f = ImageFont.truetype(path, px)
            box = f.getbbox("H")
            f.cap_pad, f.cap_h = box[1], box[3] - box[1]
    except Exception:                                  # noqa: BLE001
        f = None
    _pxf[px] = f
    return f


def cw(screen, x, top, text, colour, px=8, k=2.0, track=0, draw=True):
    """Text in Console's own font (what its pages use), px pixels high before it is scaled k times; the top of its capitals at `top`.
    Returns how wide it is. (draw=False: only the width.)"""
    text = str(text).upper()
    f = _font(px)
    if f is None:                                      # (no font to be found: nothing to write with)
        return len(text) * 6 * max(1, round(px * k / 16))
    w = int(sum(f.getlength(c) + track for c in text) - track + 0.5) if text else 0
    if not draw or not text:
        return int(w * k)
    key = (text, colour, px, k, track)
    img = _cwcache.get(key)
    if img is None:
        if len(_cwcache) > 600:
            _cwcache.clear()
        import numpy as np
        from PIL import Image, ImageDraw
        im = Image.new("L", (w + 4, f.size + 6), 0)
        dr = ImageDraw.Draw(im)
        dr.fontmode = "1"
        xx = 0.0
        for ch in text:
            dr.text((int(round(xx)), 0), ch, font=f, fill=255)
            xx += f.getlength(ch) + track
        a = np.asarray(im, np.uint8)[f.cap_pad:f.cap_pad + f.cap_h + 2]
        small = pygame.Surface((a.shape[1], a.shape[0]), pygame.SRCALPHA)
        small.fill(colour + (0,))
        pygame.surfarray.pixels_alpha(small)[:] = a.T
        img = _cwcache[key] = pygame.transform.scale(small, (int(a.shape[1] * k), int(a.shape[0] * k)))
    screen.blit(img, (x, top))
    return int(w * k)


def text(screen, x, y, words, colour=INK, k=2.0, centre=False):
    if centre:
        x -= cw(screen, 0, 0, words, 0, 8, k, draw=False) // 2
    cw(screen, x, y, words, colour, 8, k)


def top_bar(screen, here):
    x = 19
    for name in STAGES:
        cw(screen, x, 6, name, STAGE_ON if name == here else STAGE_OFF, 8, 3.2)
        x += cw(screen, 0, 0, name, 0, 8, 3.2, draw=False) + 32


def message(screen, lines, top=372):
    """A black screen with a few centred lines (starting, closing, quit?)."""
    screen.fill((0, 0, 0))
    for n, (words, colour, k) in enumerate(lines):
        text(screen, 512, top + n * 56, words, colour, k, centre=True)

# ------------------------------------------------------------ the sequencer's pieces
PILL = (232, 185, 35)
LESS, MORE = 101, 102          # the cursor on a row's - or +: they stand together before step 1 and never scroll away
BOX = 100                      # the cursor on the automation page's name box

# 5 x 7 letters (the hint lines), one byte per column, bit 0 = top row
FONT = {  # 5x7, one byte per column, bit 0 = top row
    "A": (0x7C, 0x12, 0x11, 0x12, 0x7C), "B": (0x7F, 0x49, 0x49, 0x49, 0x36), "C": (0x3E, 0x41, 0x41, 0x41, 0x22),
    "D": (0x7F, 0x41, 0x41, 0x22, 0x1C), "E": (0x7F, 0x49, 0x49, 0x49, 0x41), "F": (0x7F, 0x09, 0x09, 0x09, 0x01),
    "G": (0x3E, 0x41, 0x49, 0x49, 0x7A), "H": (0x7F, 0x08, 0x08, 0x08, 0x7F), "I": (0x00, 0x41, 0x7F, 0x41, 0x00),
    "J": (0x20, 0x40, 0x41, 0x3F, 0x01), "K": (0x7F, 0x08, 0x14, 0x22, 0x41), "L": (0x7F, 0x40, 0x40, 0x40, 0x40),
    "M": (0x7F, 0x02, 0x0C, 0x02, 0x7F), "N": (0x7F, 0x04, 0x08, 0x10, 0x7F), "O": (0x3E, 0x41, 0x41, 0x41, 0x3E),
    "P": (0x7F, 0x09, 0x09, 0x09, 0x06), "Q": (0x3E, 0x41, 0x51, 0x21, 0x5E), "R": (0x7F, 0x09, 0x19, 0x29, 0x46),
    "S": (0x46, 0x49, 0x49, 0x49, 0x31), "T": (0x01, 0x01, 0x7F, 0x01, 0x01), "U": (0x3F, 0x40, 0x40, 0x40, 0x3F),
    "V": (0x1F, 0x20, 0x40, 0x20, 0x1F), "W": (0x3F, 0x40, 0x38, 0x40, 0x3F), "X": (0x63, 0x14, 0x08, 0x14, 0x63),
    "Y": (0x07, 0x08, 0x70, 0x08, 0x07), "Z": (0x61, 0x51, 0x49, 0x45, 0x43),
    "0": (0x3E, 0x51, 0x49, 0x45, 0x3E), "1": (0x00, 0x42, 0x7F, 0x40, 0x00), "2": (0x42, 0x61, 0x51, 0x49, 0x46),
    "3": (0x21, 0x41, 0x45, 0x4B, 0x31), "4": (0x18, 0x14, 0x12, 0x7F, 0x10), "5": (0x27, 0x45, 0x45, 0x45, 0x39),
    "6": (0x3C, 0x4A, 0x49, 0x49, 0x30), "7": (0x01, 0x71, 0x09, 0x05, 0x03), "8": (0x36, 0x49, 0x49, 0x49, 0x36),
    "9": (0x06, 0x49, 0x49, 0x29, 0x1E), ":": (0x00, 0x36, 0x36, 0x00, 0x00), "-": (0x08, 0x08, 0x08, 0x08, 0x08),
    "+": (0x08, 0x08, 0x3E, 0x08, 0x08), ".": (0x00, 0x60, 0x60, 0x00, 0x00), "/": (0x20, 0x10, 0x08, 0x04, 0x02),
    ">": (0x41, 0x22, 0x14, 0x08, 0x00), "<": (0x00, 0x08, 0x14, 0x22, 0x41), "%": (0x23, 0x13, 0x08, 0x64, 0x62),
    "(": (0x00, 0x1C, 0x22, 0x41, 0x00), ")": (0x00, 0x41, 0x22, 0x1C, 0x00),
    "[": (0x00, 0x7F, 0x41, 0x41, 0x00), "]": (0x00, 0x41, 0x41, 0x7F, 0x00), "'": (0x00, 0x05, 0x03, 0x00, 0x00),
    "!": (0x00, 0x00, 0x5F, 0x00, 0x00), "?": (0x02, 0x01, 0x51, 0x09, 0x06), ",": (0x00, 0x50, 0x30, 0x00, 0x00),
    "=": (0x14, 0x14, 0x14, 0x14, 0x14), "#": (0x14, 0x7F, 0x14, 0x7F, 0x14), "&": (0x36, 0x49, 0x55, 0x22, 0x50),
    "_": (0x40, 0x40, 0x40, 0x40, 0x40), "*": (0x14, 0x08, 0x3E, 0x08, 0x14), " ": (0, 0, 0, 0, 0),
}


def step_right(pos, x, length):
    """Left / right along a row: - and +, then its steps."""
    where = [LESS, MORE] + list(range(1, length + 1))
    at = where.index(pos) if pos in where else length + 1
    return where[max(0, min(len(where) - 1, at + x))]


def fit(left, cols, pitch, cell):
    """The grid drawn a touch narrower: - and + in the first place, then cols steps and the end mark.
    (pitch, cell, the mark's width)"""
    mark, gap = cell // 4, pitch - cell
    pitch = (1022 - left - mark) // (cols + 1)
    return pitch, pitch - gap, mark


def end_mark(screen, x, y, mark, cell):
    """The thin yellow bar where a row ends."""
    pygame.draw.rect(screen, PILL, (x - 1, y, mark - 4, cell), border_radius=(mark - 4) // 2)


def ends(screen, font, x, y, cell, here, high=None):
    """A row's - and +, half a step wide each (here: LESS or MORE when the cursor is on one). high: a row lower than a step is wide."""
    half = (cell - 6) // 2
    for n, (which, sign) in enumerate(((LESS, "-"), (MORE, "+"))):
        box = pygame.Rect(x + n * (half + 6), y, half, high or cell)
        pygame.draw.rect(screen, PILL, box, border_radius=half // 3)
        img = font.render(sign, True, (0, 0, 0))
        screen.blit(img, img.get_rect(center=box.center))
        if here == which:
            pygame.draw.rect(screen, WHITE, box.inflate(10, 10), 5, border_radius=half // 3 + 4)


def _bitmap(screen, x, y, words, colour, s=4):
    """The Move's 5 x 7 letters, s pixels to the dot (only where Console's own font can't be found)."""
    for k, ch in enumerate(str(words).upper()):
        for col, bits in enumerate(FONT.get(ch, FONT["?"] if ch.strip() else FONT[" "])):
            for row in range(7):
                if bits >> row & 1:
                    screen.fill(colour, (x + (k * 6 + col) * s, y + row * s, s, s))


def _words(screen, x, y, words, colour, s=4):
    """Text in Console's own font, s pixels to the dot, from the same top-left as the Move's old letters."""
    cw(screen, x, y + s, words, colour, 8, s)


class Silk:
    """Console's font, handed out like a pygame font of that size (.render): what the old default-font pages ask for."""
    def __init__(self, size):
        self.k = max(1, round(size / 13.3))

    def render(self, text, _aa, colour):
        text = str(text)
        width = cw(None, 0, 0, text, 0, 8, self.k, draw=False)
        f = _font(8)
        cap = (f.cap_h if f else 7) * self.k
        img = pygame.Surface((max(1, width + 2), cap + 2), pygame.SRCALPHA)
        cw(img, 0, 0, text, colour, 8, self.k)
        return img


MENU_WHITE = (235, 235, 235)                 # the menu's look, for everything drawn here that is a menu
