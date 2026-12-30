"""The little map between INSTR, SONG, MIX and TAPE (half a second): the page you leave shrinks into its box, the white frame hops to the
one you go to, and that page grows out of it. Any button cuts it short; SETTINGS > NO ANIMATION turns it off."""
import json
import os
import time

import pygame

import draw
from draw import cw

SHRINK, LOOK, HOP, LAND, GROW = 0.1, 0.15, 0.15, 0.075, 0.1
WHOLE = SHRINK + LOOK + HOP + LAND + GROW
SAVE = os.path.join(os.environ.get("CONSOLE_HOME", "/userdata/console-brick"), "animations.json")
PAGES = (("inst", "INSTR", ("INSTRUMENTS", "SOUND", "SEQUENCER", "AUTOMATION")), ("song", "SONG", ("SONG",)),
         ("mix", "MIX", ("MIXER", "REVERB", "DELAY", "SONG INSERT 1", "SONG INSERT 2")), ("tape", "TAPE", ("TAPE",)))
HEADS = ((0x6E, 0x99, 0x3F), (0x4C, 0x66, 0x2F), (0x3B, 0x4D, 0x22), (0x5D, 0x80, 0x39))
BACK, LINE, INK, LIT = (16, 20, 24), (0x3B, 0x4D, 0x22), (0x5D, 0x80, 0x39), (0x3B, 0x4D, 0x22)
K = 3.2                                          # (it was drawn 320 x 240)


def cell(place):
    col, row = place
    return tuple(v * K for v in ((26, 94, 162, 230)[col], 32 + row * 34, 66, 32))


def place(app):
    """Where the page that is up is on the map: (column, row)."""
    col = [p[0] for p in PAGES].index(app.section)
    row = 0
    if app.section == "mix":
        row = app.mixing
    elif app.section == "inst" and app.inside:
        row = {"seq": 2, "auto": 3}.get(app.inside, 1)
    return col, row


def _ease(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def _between(a, b, t):
    return tuple(p + (q - p) * t for p, q in zip(a, b))


class Map:
    def __init__(self):
        self.off = False
        self.old = self.page = self.picture = None
        self.a = self.b = (0, 0)
        self.began = 0.0
        try:
            with open(SAVE) as fh:
                self.off = bool(json.load(fh).get("off"))
        except (OSError, ValueError, AttributeError):
            pass

    def flip(self):
        self.off = not self.off
        try:
            with open(SAVE, "w") as fh:
                json.dump({"off": self.off}, fh)
        except OSError:
            pass

    @property
    def running(self):
        return self.old is not None and time.monotonic() - self.began < WHOLE

    def leave(self, screen, app):
        """Before the section changes."""
        if not self.off:
            self.old, self.a = screen.copy(), place(app)

    def arrive(self, app):
        if self.old is not None:
            self.b, self.page, self.began = place(app), None, time.monotonic()

    def cut(self):
        self.old = self.page = None

    def _map(self, size):
        if self.picture is None:
            s = self.picture = pygame.Surface(size).convert()
            s.fill(BACK)
            for col, (_key, head, pages) in enumerate(PAGES):
                x, _y, w, _h = cell((col, 0))
                s.fill(HEADS[col], (int(x), int(12 * K), int(w), int(16 * K)))
                cw(s, int(x + (w - cw(s, 0, 0, head, 0, 8, 3, draw=False)) / 2), int(17 * K), head, BACK, 8, 3)
                for row in range(len(pages)):
                    self._box(s, (col, row))
        return self.picture

    def _box(self, s, at, back=BACK):
        name, box = PAGES[at[0]][2][at[1]], pygame.Rect(*(int(v) for v in cell(at)))
        s.fill(back, box)
        pygame.draw.rect(s, LINE, box, 3)
        k = next((k for k in (3, 2.4, 1.8) if cw(s, 0, 0, name, 0, 8, k, draw=False) < box.w - 10), 1.8)
        cw(s, box.centerx - cw(s, 0, 0, name, 0, 8, k, draw=False) // 2, box.centery - 9, name, INK, 8, k)

    def draw(self, screen, page):
        """page(): draws the page that is arrived at on the screen."""
        if self.page is None:
            page()
            self.page = screen.copy()
        t = time.monotonic() - self.began
        full = (0, 0) + screen.get_size()
        a, b = cell(self.a), cell(self.b)
        screen.blit(self._map(screen.get_size()), (0, 0))

        def show(picture, r):
            box = pygame.Rect(*(int(v) for v in r))
            if picture is not None and box.w > 2 and box.h > 2:
                screen.blit(pygame.transform.scale(picture, box.size), box)
            pygame.draw.rect(screen, (255, 255, 255), box.inflate(14, 14), 3)
            pygame.draw.rect(screen, (255, 255, 255), box.inflate(26, 26), 3)
        if t < SHRINK:
            show(self.old, _between(full, a, _ease(t / SHRINK)))
        elif t < WHOLE - GROW:
            self._box(screen, self.a, LIT)                   # the one you came from
            show(None, _between(a, b, _ease((t - SHRINK - LOOK) / HOP)))
        else:
            show(self.page, _between(b, full, _ease((t - WHOLE + GROW) / GROW)))
        draw.top_bar(screen, PAGES[self.b[0]][1])
