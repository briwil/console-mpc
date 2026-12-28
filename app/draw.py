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
