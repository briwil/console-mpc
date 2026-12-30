"""Choosing an instrument or an effect by its picture: one at a time, the whole screen wide, sliding left and right. It goes
round (past the last one is the first). Between the drum machines and the synths a card names the half you are coming into:
it stays a second, then moves on by itself."""
import math
import os
import time

import numpy as np
import pygame

import draw

WHITE = (235, 235, 235)
DOT = 8                                 # a picture is 128 x 64 dots
TOP = (768 - 64 * DOT) // 2
CARD = 1.0                              # seconds a DRUMS / SYNTH card stays
EDIT = "__edit__"
_kept = {}                              # the last few pictures, drawn big


def _dots(folder, mid):
    try:
        home = os.environ.get("CONSOLE_HOME", "/userdata/console-brick")
        with open(os.path.join(home, "move", folder, "%s.txt" % mid)) as fh:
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
    def __init__(self, folder):
        self.folder = folder
        self.items, self.to, self.at = [], 0, 0.0          # to: the one picked, counted on past the ends; at: where the slide is
        self.way, self.since, self.drawn = 1, 0.0, 0.0

    def start(self, items, pick):
        self.items, self.to, self.at, self.since = list(items), pick, float(pick), 0.0

    @property
    def pick(self):
        return self.to % len(self.items)

    def turn(self, way):
        n = len(self.items)
        self.to, self.way, self.since = self.to + way, way, 0.0
        if self.items[self.pick][0] is None:                # a card: it names what you are coming into
            after = self.items[(self.pick + way) % n][0]
            if after == EDIT:                               # back from the first instrument to EDIT: no card
                self.to += way
            else:
                self.items[self.pick] = (None, self.name_of(after))
                self.since = time.monotonic()

    def name_of(self, mid):
        import listpage
        return "SYNTH" if listpage.is_synth(mid) else "DRUMS"

    def state(self):
        """Moves the slide on; what the screen depends on."""
        now = time.monotonic()
        if self.since and now - self.since > CARD:
            self.turn(self.way)
        gone, self.drawn = min(0.1, now - self.drawn), now
        self.at += (self.to - self.at) * (1 - math.exp(-gone / 0.05))
        if abs(self.to - self.at) < 0.004:
            self.at = float(self.to)
        return self.to, round(self.at, 3)

    def draw(self, screen, stage):
        screen.fill((0, 0, 0))
        n, first = len(self.items), math.floor(self.at)
        for i in (first, first + 1):
            x = int(round((i - self.at) * 128)) * DOT
            if -1024 < x < 1024:
                mid, title = self.items[i % n][:2]
                screen.blit(_picture(self.folder, None if mid == EDIT else mid, title), (x, TOP))
        for x, rows in ((0, (1, 2, 4, 2, 1)), (125, (4, 2, 1, 2, 4))):          # < and >
            for y, bits in enumerate(rows):
                for c in range(3):
                    if bits >> (2 - c) & 1:
                        screen.fill(WHITE, ((x + c) * DOT, TOP + (29 + y) * DOT, DOT, DOT))
        draw._bitmap(screen, 12, 736, "LEFT / RIGHT: PICK   A: CHOOSE   B: BACK", (150, 150, 150), 2)
        draw.top_bar(screen, stage)


def draw_ticks(screen, items, pick, hidden):
    """EDIT: which ones are offered, the same list as the menu's."""
    import menuview
    rows = [[("- %s -" % words) if mid is None else "%s %s" % ("( )" if mid in hidden else "(X)", words), "", mid is None]
            for mid, words in items]
    menuview.draw_list(screen, "SHOW OR HIDE", rows, pick, foot="A: TICK / UNTICK   B: BACK")
