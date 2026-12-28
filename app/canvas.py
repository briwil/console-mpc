"""A small 320 x 240 picture shown 3.2 times the size: the tape's pages are drawn dot by dot on one."""
import numpy as np
import pygame

from draw import _where

W, H = 320, 240
_fonts, _masks = {}, {}


def font(px):
    f = _fonts.get(px)
    if f is None:
        from PIL import ImageFont
        f = ImageFont.truetype(_where(), px)
        box = f.getbbox("H")
        f.cap_pad, f.cap_h = box[1], box[3] - box[1]
        _fonts[px] = f
    return f


def _mask(px, s, track):
    key = (px, s, track)
    a = _masks.get(key)
    if a is None:
        if len(_masks) > 600:
            _masks.clear()
        from PIL import Image, ImageDraw
        f = font(px)
        im = Image.new("L", (max(1, int(f.getlength(s) + abs(track) * len(s)) + 4), int(px * 1.5) + 4), 0)
        d = ImageDraw.Draw(im)
        x = 0.0
        for ch in s:
            d.text((x, 0), ch, font=f, fill=255)
            x += f.getlength(ch) + track
        a = _masks[key] = np.asarray(im, np.float32) / 255.0
    return a


def text_width(s, px, track=0):
    return int(sum(font(px).getlength(ch) for ch in s) + track * max(0, len(s) - 1) + 0.5)


class Canvas:
    def __init__(self):
        self.px = np.zeros((H, W, 3), np.uint8)

    def clear(self):
        self.px[:] = 0

    def rect(self, x, y, w, h, c):
        x0, y0 = max(0, int(x)), max(0, int(y))
        x1, y1 = min(W, int(x + w)), min(H, int(y + h))
        if x1 > x0 and y1 > y0:
            self.px[y0:y1, x0:x1] = c

    def frame(self, x, y, w, h, c):
        self.rect(x, y, w, 1, c)
        self.rect(x, y + h - 1, w, 1, c)
        self.rect(x, y, 1, h, c)
        self.rect(x + w - 1, y, 1, h, c)

    def text(self, x, baseline, s, c, px, track=0):
        """Its left edge at x and the bottom of its capitals on the line `baseline`."""
        s = str(s).upper()
        if not s:
            return
        a = _mask(px, s, track)
        f = font(px)
        x, y = int(x), int(baseline) - f.cap_h - f.cap_pad
        if y < 0:
            a, y = a[-y:], 0
        h, w = a.shape
        x1, y1 = min(W, x + w), min(H, y + h)
        if x < 0 or x1 <= x or y1 <= y:
            return
        a = a[:y1 - y, :x1 - x][..., None]
        under = self.px[y:y1, x:x1].astype(np.float32)
        self.px[y:y1, x:x1] = (under * (1 - a) + np.array(c, np.float32) * a).astype(np.uint8)

    def show(self, screen):
        small = pygame.image.frombuffer(self.px.tobytes(), (W, H), "RGB")
        screen.blit(pygame.transform.scale(small, screen.get_size()), (0, 0))
