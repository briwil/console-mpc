"""The instrument section's first page: eight boxes, four across and two down, each with its number and name, its
picture and MUTE; the picked one in a double frame. A opens it (an empty one: the instruments to choose from); A held on
an instrument: change or remove it. The last line of the instruments chooses which ones are listed."""
import os
import time

import numpy as np
import pygame

import draw
from draw import _bitmap, cw

GREENS = ((0x29, 0x33, 0x18), (0x3B, 0x4D, 0x22))
OX, BW, GAP, H, K = 24, 60, 8, 100, 3.2
HOLD = 0.6                              # A held this long on an instrument: change or remove it
MENU = ["CHANGE INSTRUMENT", "REMOVE"]
EDIT = "__edit__"
WHITE, GREY, DIM = (235, 235, 235), (150, 150, 150), (90, 90, 90)
ROWS_UP = 12                            # lines of a list on the screen
_pics = {}


def _catalog(mid):
    import drums
    sm = drums.schwung_modules
    return sm.catalog.BY_ID.get(mid) if sm else None


def is_synth(mid):
    """Which half of the list it belongs to (CATCH is listed with the synths, 9W9 with the drum machines)."""
    c = _catalog(mid)
    if not c:
        return False
    if c.get("list_as") == "synth":
        return True
    return c["kind"] == "synth" and c.get("list_as") != "drums"


def _order(c):
    """A to Z, except 9W9 (the 909) comes right after the TR-808."""
    return "tr-808~" if c[0] == "w9" else c[1].lower()


def _machines():
    import drums
    return drums.available_machines()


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
        self.mode = None                # None (the boxes), "menu" (change / remove), "pick" (an instrument), "edit" (which are listed)
        self.items, self.pick = [], 0   # the list up: [(machine or None for a heading, the words)], and the picked line
        self.a_since = 0.0              # when A went down on the boxes, until it is let go or has been held
        self._names = None

    def names(self):
        if self._names is None:
            self._names = dict(_machines())
        return self._names

    def let_go(self):
        self.mode, self.a_since = None, 0.0

    def move(self, x, y):
        if self.mode is None:
            self.row = max(0, min(7, self.row + x - 4 * y))
        elif y:
            to = self.pick - y
            while 0 <= to < len(self.items) and self.items[to][0] is None:     # (headings are passed over)
                to -= y
            if 0 <= to < len(self.items):
                self.pick = to

    # ---- the lists
    def hidden(self):
        return set(self.sound.e.settings.get("hidden_instruments", []))

    def start_pick(self):
        e = self.sound.e
        mine, hid = e.slots[self.row], self.hidden()
        found = sorted(((m, str(t).upper()) for m, t in _machines()
                        if (e.slot_of(m) is None or m == mine) and (m not in hid or m == mine)),
                       key=lambda c: (is_synth(c[0]), _order(c)))
        drums_, synths = [c for c in found if not is_synth(c[0])], [c for c in found if is_synth(c[0])]
        self.items = ([(None, "DRUMS")] + drums_ if drums_ else []) + ([(None, "SYNTH")] + synths if synths else [])
        self.items.append((EDIT, "EDIT"))
        ids = [m for m, _t in self.items]
        self.pick = ids.index(mine) if mine and mine in ids else next((i for i, m in enumerate(ids) if m), 0)
        self.mode = "pick"

    def start_edit(self):
        found = [(m, str(t).upper()) for m, t in _machines()]
        drums_ = sorted((c for c in found if not is_synth(c[0])), key=_order)
        synths = sorted((c for c in found if is_synth(c[0])), key=lambda c: c[1])
        self.items = [(None, "DRUMS")] + drums_ + [(None, "SYNTH")] + synths
        self.pick = next((i for i, c in enumerate(self.items) if c[0]), 0)
        self.mode = "edit"

    def choose(self):
        """A on a list's line. "open": an instrument was chosen, go to its page."""
        e = self.sound.e
        mid = self.items[self.pick][0]
        if self.mode == "menu":
            if mid == "REMOVE":
                gone = e.slots[self.row]
                e.set_slot(self.row, None)
                e.forget_machine(gone)          # (the Sampler's loaded samples go; patterns and settings stay in the song)
                self.mode = None
            else:
                self.start_pick()
        elif self.mode == "edit":
            hid = self.hidden()
            e.remember("hidden_instruments", sorted(hid - {mid} if mid in hid else hid | {mid}))
        elif mid == EDIT:
            self.start_edit()
        else:
            self.mode = None
            if mid == e.slots[self.row] or e.set_slot(self.row, mid):
                return "open"
        return None

    def button(self, name, down):
        e = self.sound.e
        if self.mode:
            if down and name == "a":
                return self.choose()
            if down and name == "b":
                if self.mode == "edit":
                    self.start_pick()
                else:
                    self.mode = None
            return None
        if name != "a":
            return None
        if down:
            self.a_since = time.time()
        elif self.a_since:                      # (acts when let go; a long hold has already done its thing)
            self.a_since = 0.0
            if e.slots[self.row]:
                return "open"
            self.start_pick()
        return None

    def tick(self):
        if self.a_since and time.time() - self.a_since >= HOLD:
            self.a_since = 0.0
            if self.sound.e.slots[self.row]:
                self.items, self.pick, self.mode = [(m, m) for m in MENU], 0, "menu"
            else:
                self.start_pick()

    def state(self):
        e = self.sound.e
        return ("list", self.row, tuple(e.slots[:8]), tuple(sorted(e.slot_mutes)), bool(e.playing), self.mode, self.pick,
                len(self.items), tuple(sorted(self.hidden())))

    def draw_lines(self, screen):
        screen.fill((0, 0, 0))
        first = max(0, min(self.pick - ROWS_UP // 2, len(self.items) - ROWS_UP))
        hid = self.hidden()
        for i, (mid, words) in enumerate(self.items[first:first + ROWS_UP]):
            y, here = 46 + i * 54, first + i == self.pick
            if mid is None:                     # a heading
                cw(screen, 208, y + 20, words, GREY, 8, 2.4)
                pygame.draw.rect(screen, DIM, (208, y + 44, 608, 2))
                continue
            box = pygame.Rect(192, y + 2, 640, 50)
            if here:
                pygame.draw.rect(screen, WHITE, box)
            else:
                pygame.draw.rect(screen, DIM, box, 2)
            ink = (0, 0, 0) if here else WHITE
            if self.mode == "edit":             # listed: a filled square; not: an empty one
                tick = pygame.Rect(box.right - 40, box.y + 13, 24, 24)
                pygame.draw.rect(screen, ink, tick, 3 if mid in hid else 0)
                if mid in hid and not here:
                    ink = GREY
            cw(screen, box.x + 16, box.y + 15, words, ink, 8, 3)
        _bitmap(screen, 12, 736, "A: CHOOSE   B: BACK", GREY, 2)
        draw.top_bar(screen, getattr(self, "stage", "INSTR"))

    def draw(self, screen, what=None):
        e = self.sound.e
        if self.mode:
            self.draw_lines(screen)
            return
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
