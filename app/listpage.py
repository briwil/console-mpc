"""The instrument section's first page: eight boxes, four across and two down, each with its number and name, its
picture and MUTE; the picked one in a double frame. A opens it."""
import os

import numpy as np
import pygame

import draw
from draw import cw

GREENS = ((0x29, 0x33, 0x18), (0x3B, 0x4D, 0x22))
OX, BW, GAP, H, K = 24, 60, 8, 100, 3.2
_pics = {}


def _picture(mid):
    """The instrument's picture for its box (move/instimg/<id>.txt: 64 rows of 32 hex digits, a dot a bit), or None."""
    if mid not in _pics:
        out = None
        try:
            home = os.environ.get("CONSOLE_HOME", "/userdata/console-brick")
            rows = open(os.path.join(home, "move", "instimg", "%s.txt" % mid)).read().split()
            img = np.array([[(int(row, 16) >> (127 - x)) & 1 for x in range(128)] for row in rows[:64]], np.float32)
            big = img[:, 41:87].repeat(5, 0).repeat(5, 1)[:320, :232]
            big = np.pad(big, ((0, 320 - big.shape[0]), (0, 232 - big.shape[1])))
            grey = big.reshape(80, 4, 58, 4).mean((1, 3))
            grey = (grey * 255).clip(0, 255).astype(np.uint8)
            small = pygame.image.frombuffer(np.dstack([grey] * 3).tobytes(), (58, 80), "RGB")
            out = pygame.transform.scale(small, (int(58 * K), int(80 * K)))
        except (OSError, ValueError):
            out = None
        _pics[mid] = out
    return _pics[mid]


class ListPage:
    def __init__(self, sound):
        self.sound, self.row = sound, 0
        e = sound.e
        if e.slot is not None:
            self.row = e.slot
        self._names = None

    def names(self):
        if self._names is None:
            import drums
            self._names = dict(drums.available_machines())
        return self._names

    def move(self, x, y):
        self.row = max(0, min(7, self.row + x - 4 * y))

    def state(self):
        e = self.sound.e
        return ("list", self.row, tuple(e.slots[:8]), tuple(sorted(e.slot_mutes)), bool(e.playing))

    def draw(self, screen, what=None):
        e = self.sound.e
        screen.fill((0, 0, 0))
        screen.fill((105, 63, 24), (0, 0, int(OX * K), 768))
        screen.fill((240, 193, 44), (1024 - int(OX * K), 0, int(OX * K), 768))
        x0 = OX + (320 - 2 * OX - (4 * BW + 3 * GAP)) // 2
        g1, g2 = GREENS
        sel = None
        for i, mid in enumerate(e.slots[:8]):
            col, row = i % 4, i // 4
            x, y = int((x0 + col * (BW + GAP)) * K), int((16 if row == 0 else 126) * K)
            w, h = int(BW * K), int(H * K)
            box = pygame.Rect(x, y, w, h)
            if i == self.row:
                sel = box
            if not mid:
                pygame.draw.rect(screen, g1, box, 3)
                cw(screen, x + 14, y + 22, str(i + 1), g2, 8, 2.4)
                cw(screen, x + 14, y + 140, "EMPTY", g2, 8, 2.4)
                continue
            muted = i in e.slot_mutes
            pic = _picture(mid)
            if pic:
                if muted:
                    pic = pic.copy()
                    pic.fill((90, 90, 90), special_flags=pygame.BLEND_MULT)
                screen.blit(pic, (x + 3, y + int(19 * K)))
            label = "%d %s" % (i + 1, str(self.names().get(mid, mid) or "-").upper())
            while len(label) > 3 and cw(screen, 0, 0, label, 0, 8, 2.4, draw=False) > w - 24:
                label = label[:-1]
            pygame.draw.rect(screen, (0, 0, 0), (x, y, w, int(19 * K)))
            cw(screen, x + 14, y + 14, label, (255, 255, 255), 8, 2.4)
            pygame.draw.rect(screen, (255, 255, 255), box, 3)
            if muted:
                pygame.draw.rect(screen, (0, 0, 0), (x + 3, y + int(50 * K), w - 6, int(12 * K)))
                cw(screen, x + 14, y + int(52 * K), "MUTE", (255, 255, 255), 8, 2.4)
            elif e.playing:
                pygame.draw.rect(screen, (255, 255, 255), (x + w - int(9 * K), y + int(3 * K), int(5 * K), int(5 * K)))
        if sel:
            pygame.draw.rect(screen, (255, 255, 255), sel.inflate(14, 14), 3)
            pygame.draw.rect(screen, (255, 255, 255), sel.inflate(20, 20), 3)
        draw.top_bar(screen, "INSTR")
