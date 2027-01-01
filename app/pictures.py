"""Choosing an instrument or an effect by its picture: one at a time, the whole screen wide, sliding left and right. It goes
round (past the last one is the first). For an instrument two boxes come first: DRUMS and SYNTH."""
import math
import os
import time

import numpy as np
import pygame

import draw

WHITE = (235, 235, 235)
DOT = 8                                 # a picture is 128 x 64 dots
TOP = (768 - 64 * DOT) // 2
EDIT = "__edit__"
_kept = {}                              # the last few pictures, drawn big


def _dots(folder, mid):
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), folder, "%s.txt" % mid)) as fh:
            rows = fh.read().split()
        return np.array([[(int(row, 16) >> (127 - x)) & 1 for x in range(128)] for row in rows[:64]], np.uint8)
    except (OSError, ValueError):
        return None


def _picture(folder, mid, title):
    """The picture across the whole screen (something without one: its name in a frame)."""
    key = (folder, mid, title)
    if key not in _kept:
        dots = _dots(folder, mid) if mid else None
        if dots is not None and dots.shape == (64, 128):
            grey = (dots.T * WHITE[0]).astype(np.uint8)
            small = pygame.surfarray.make_surface(np.dstack([grey] * 3))
            big = pygame.transform.scale(small, (128 * DOT, 64 * DOT)).convert()
        else:
            big = pygame.Surface((128 * DOT, 64 * DOT)).convert()
            pygame.draw.rect(big, WHITE, (4 * DOT, 4 * DOT, 120 * DOT, 56 * DOT), DOT)
            wide = draw.cw(big, 0, 0, title, WHITE, 8, 8, draw=False)
            k = 8 if wide < 110 * DOT else 4
            wide = draw.cw(big, 0, 0, title, WHITE, 8, k, draw=False)
            draw.cw(big, 512 - wide // 2, 256 - k * 4, title, WHITE, 8, k)
        while len(_kept) >= 6:
            _kept.pop(next(iter(_kept)))
        _kept[key] = big
    return _kept[key]


class Pictures:
    def __init__(self, folder, about=None):
        self.folder, self.about = folder, about            # about: {what: a line under its picture}
        self.top = TOP - 32 if about else TOP
        self.items, self.to, self.at = [], 0, 0.0          # to: the one picked, counted on past the ends; at: where the slide is
        self.drawn = 0.0

    def start(self, items, pick):
        self.items, self.to, self.at = list(items), pick, float(pick)

    @property
    def pick(self):
        return self.to % len(self.items)

    def turn(self, way):
        self.to += way

    def state(self):
        """Moves the slide on; what the screen depends on."""
        now = time.monotonic()
        gone, self.drawn = min(0.1, now - self.drawn), now
        self.at += (self.to - self.at) * (1 - math.exp(-gone / 0.05))
        if abs(self.to - self.at) < 0.004:
            self.at = float(self.to)
        return self.to, round(self.at, 3)

    def draw(self, screen):
        screen.fill((0, 0, 0))
        n, first = len(self.items), math.floor(self.at)
        for i in (first, first + 1):
            x = int(round((i - self.at) * 128)) * DOT
            if -1024 < x < 1024:
                mid, title = self.items[i % n][:2]
                screen.blit(_picture(self.folder, None if mid == EDIT else mid, title), (x, self.top))
        for x, rows in ((0, (1, 2, 4, 2, 1)), (125, (4, 2, 1, 2, 4))):          # < and >
            for y, bits in enumerate(rows):
                for c in range(3):
                    if bits >> (2 - c) & 1:
                        screen.fill(WHITE, ((x + c) * DOT, self.top + (29 + y) * DOT, DOT, DOT))
        words = (self.about or {}).get(self.items[self.pick][0], "")
        if words:
            draw.cw(screen, 512 - draw.cw(screen, 0, 0, words, WHITE, 8, 2, draw=False) // 2, self.top + 64 * DOT + 44, words, WHITE, 8, 2)


def draw_two(screen, names, pick):
    """Two boxes, one on top of the other, as a picture without a drawing: a thick square frame and the name. The picked one white."""
    screen.fill((0, 0, 0))
    for i, name in enumerate(names):
        box = pygame.Rect(4 * DOT, 32 + i * 344, 120 * DOT, 320)
        here = i == pick
        pygame.draw.rect(screen, WHITE, box, 0 if here else DOT)
        wide = draw.cw(screen, 0, 0, name, 0, 8, DOT, draw=False)
        draw.cw(screen, 512 - wide // 2, box.centery - DOT * 4, name, (0, 0, 0) if here else WHITE, 8, DOT)
    draw._words(screen, 12, 730, "UP / DOWN: PICK ONE   A: OPEN   B: CANCEL", WHITE, 2)


def draw_ticks(screen, items, pick, hidden):
    """EDIT: which ones are offered, the same list as the menu's."""
    import menuview
    rows = [["%s %s" % ("( )" if mid in hidden else "(X)", words), "", False]
            for mid, words in items]
    menuview.draw_list(screen, "SHOW OR HIDE", rows, pick, foot="A: TICK / UNTICK   B: BACK")
