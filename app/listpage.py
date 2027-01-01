"""The instrument section's first page: eight boxes, four across and two down, each with its number and name, its
picture, its pattern and MUTE; the picked one in a double frame. L1 / R1 puts them all on the next pattern, X held + up /
down the picked one. A opens it (an empty one: DRUMS or SYNTH, then those to choose from,
picture by picture; up / down there: back to the two); A held on an instrument: change or remove it. EDIT, the last of the instruments, chooses which ones are offered."""
import os
import time

import numpy as np
import pygame

import about
import draw
import pictures
from draw import cw

GREENS = ((0x29, 0x33, 0x18), (0x3B, 0x4D, 0x22))
OX, BW, GAP, H, K = 24, 60, 8, 100, 3.2
HOLD = 0.6                              # A held this long on an instrument: change or remove it
MENU = ["CHANGE INSTRUMENT", "REMOVE"]
EDIT = "__edit__"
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
    """The instrument's picture for its box (instimg/<id>.txt: 64 rows of 32 hex digits, a dot a bit), or None."""
    if mid not in _pics:
        out = None
        try:
            rows = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "instimg", "%s.txt" % mid)).read().split()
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
        self.mode = None                # None (the boxes), "menu" (change / remove), "kind" (drums or synths), "pick" (an
                                        # instrument of that kind), "edit" (which are listed)
        self.items, self.pick = [], 0   # the list up: [(machine, the words)], and the picked line
        self.a_since = 0.0              # when A went down on the boxes, until it is let go or has been held
        self.x_held = False             # X held on the boxes: up / down is the picked one's pattern
        self._names = None
        self.pictures = pictures.Pictures("instimg", about.ABOUT)
        self.synths = False             # which of the two kinds: drums or synths

    def names(self):
        if self._names is None:
            self._names = dict(_machines())
        return self._names

    def let_go(self):
        self.mode, self.a_since, self.x_held = None, 0.0, False

    # ---- the patterns
    def _seq(self, i):
        e = self.sound.e
        return e.seqs.get(e.slots[i]) if e.slots[i] else None

    def pattern(self, i):
        """(the pattern slot i is on, the one that comes when that ends or None), or None for an empty slot."""
        q = self._seq(i)
        return None if q is None else (q.current, q.queued if q.queued != q.current else None)

    def _to(self, slots, n):
        for i in slots:
            self._seq(i).choose_pattern(n, self.sound.e.playing)
        self.sound.e.seq_changed()

    def one_pattern(self, way):
        """X + up / down: the picked instrument's next / previous pattern."""
        now = self.pattern(self.row)
        if now:
            self._to([self.row], max(0, min(15, (now[0] if now[1] is None else now[1]) + way)))

    def all_patterns(self, way):
        """L1 / R1: every instrument on the same pattern: first the picked one's, when they differ, then the next / previous."""
        on = {i: p[0] if p[1] is None else p[1] for i, p in ((i, self.pattern(i)) for i in range(8)) if p}
        if on:
            n = on.get(self.row, on[min(on)])
            self._to(list(on), n if len(set(on.values())) > 1 else max(0, min(15, n + way)))

    def move(self, x, y):
        if self.mode is None and self.x_held:
            if y:
                self.one_pattern(y)
        elif self.mode is None:
            self.row = max(0, min(7, self.row + x - 4 * y))
        elif self.mode == "kind":
            if y:
                self.synths = y < 0
        elif self.mode == "pick":
            if y:                       # back to the two boxes
                self.mode = "kind"
            elif x:
                self.pictures.turn(x)
        elif y:
            self.pick = max(0, min(len(self.items) - 1, self.pick - y))

    # ---- the lists
    def hidden(self):
        return set(self.sound.e.settings.get("hidden_instruments", []))

    def start_kind(self):
        """Choosing an instrument starts with two boxes: DRUMS and SYNTH (on the kind the box has now)."""
        mine = self.sound.e.slots[self.row]
        self.synths = bool(mine) and is_synth(mine)
        self.items, self.mode = [], "kind"

    def start_pick(self):
        """That kind's instruments, round and round, and EDIT."""
        e = self.sound.e
        mine, hid = e.slots[self.row], self.hidden()
        self.items = sorted(((m, str(t).upper()) for m, t in _machines()
                             if is_synth(m) == self.synths and (e.slot_of(m) is None or m == mine) and (m not in hid or m == mine)),
                            key=_order)
        self.items.append((EDIT, "EDIT"))
        ids = [m for m, _t in self.items]
        self.pictures.start(self.items, ids.index(mine) if mine in ids else 0)
        self.mode = "pick"

    def start_edit(self):
        """EDIT: which of that kind are offered."""
        self.items = sorted(((m, str(t).upper()) for m, t in _machines() if is_synth(m) == self.synths), key=_order)
        self.pick, self.mode = 0, "edit"

    def choose(self):
        """A on a list's line. "open": an instrument was chosen, go to its page."""
        e = self.sound.e
        if self.mode == "kind":
            return self.start_pick()
        mid = self.pictures.items[self.pictures.pick][0] if self.mode == "pick" else self.items[self.pick][0]
        if self.mode == "menu":
            if mid == "REMOVE":
                gone = e.slots[self.row]
                e.set_slot(self.row, None)
                e.forget_machine(gone)          # (the Sampler's loaded samples go; patterns and settings stay in the song)
                self.mode = None
            else:
                self.start_kind()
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

    def button(self, name, down, select=False):
        e = self.sound.e
        if self.mode:
            self.x_held = False
            if down and name == "a":
                return self.choose()
            if down and name == "b":
                if self.mode == "edit":
                    self.start_pick()
                else:
                    self.mode = "kind" if self.mode == "pick" else None
            return None
        if name == "x":
            self.x_held = down
        elif name in ("l1", "r1") and down:
            self.all_patterns(1 if name == "r1" else -1)
        if name != "a":
            return None
        if down and select:                     # Select + A: change or remove it, without the wait
            self.held()
        elif down:
            self.a_since = time.time()
        elif self.a_since:                      # (acts when let go; a long hold has already done its thing)
            self.a_since = 0.0
            if e.slots[self.row]:
                return "open"
            self.start_kind()
        return None

    def tick(self):
        if self.a_since and time.time() - self.a_since >= HOLD:
            self.held()

    def held(self):
        """A held (or Select + A) on a box."""
        self.a_since = 0.0
        if self.sound.e.slots[self.row]:
            self.items, self.pick, self.mode = [(m, m) for m in MENU], 0, "menu"
        else:
            self.start_kind()

    def state(self):
        e = self.sound.e
        return ("list", self.row, tuple(e.slots[:8]), None if self.mode else tuple(self.pattern(i) for i in range(8)), tuple(sorted(e.slot_mutes)), bool(e.playing), self.mode, self.synths, self.pick,
                len(self.items), tuple(sorted(self.hidden())), self.pictures.state() if self.mode == "pick" else None)

    def draw_lines(self, screen):
        if self.mode == "pick":
            self.pictures.draw(screen)
        elif self.mode == "kind":
            pictures.draw_two(screen, ("DRUMS", "SYNTH"), int(self.synths))
        elif self.mode == "edit":
            pictures.draw_ticks(screen, self.items, self.pick, self.hidden())
        else:
            import menuview
            menuview.draw_list(screen, "SLOT %d" % (self.row + 1), [[words, "", False] for _m, words in self.items], self.pick,
                               foot="A: CHOOSE   B: CANCEL")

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
            on = self.pattern(i)
            if on:
                pygame.draw.rect(screen, (0, 0, 0), (x, y + h - 40, w, 40))
                cw(screen, x + 14, y + h - 28, "PATTERN %d" % (on[0] + 1) if on[1] is None else "%d > %d" % (on[0] + 1, on[1] + 1), (255, 255, 255), 8, 2)
            pygame.draw.rect(screen, (255, 255, 255), box, 3)
            if muted:
                pygame.draw.rect(screen, (0, 0, 0), (x + 3, y + int(50 * K), w - 6, int(12 * K)))
                cw(screen, x + 14, y + int(52 * K), "MUTE", (255, 255, 255), 8, 2.4)
            elif e.playing:
                pygame.draw.rect(screen, (255, 255, 255), (x + w - int(9 * K), y + int(3 * K), int(5 * K), int(5 * K)))
        if sel:
            pygame.draw.rect(screen, (255, 255, 255), sel.inflate(14, 14), 3)
            pygame.draw.rect(screen, (255, 255, 255), sel.inflate(20, 20), 3)
        cw(screen, 90, 748, "L1 / R1: ALL PATTERNS   HOLD X + UP / DOWN: THIS ONE", (255, 255, 255), 8, 2)
        screen.fill((0, 0, 0), (0, 0, 1024, 29))
        draw.top_bar(screen, "INSTR")
