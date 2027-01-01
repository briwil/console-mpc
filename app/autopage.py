"""The automation page: one setting at a time as a tall graph (steps across, value up), points on steps joined by a line."""
import json
import time

import pygame

import draw
import sequence
from draw import BOX, LESS, MORE, PILL, Silk, _words

BARH = 28
DIM, ON, OFF = (143, 166, 124), (168, 198, 144), (34, 43, 22)
MENU_WHITE = (235, 235, 235)


class Auto:
    """The automation page: one setting at a time as a tall graph (steps across, value up), points on steps joined by a line.
    The steps between two points are on the line (automation plays it, see autom.py). Left of step 1 is the - and + (the
    setting's own length) and, before them, the name box: A on it opens the list of every setting; picking one shows its graph (and makes it,
    if it was not there yet)."""
    GX0, GY0, GW, GH = 40, 130 + BARH, 944, 470 - BARH
    SHOWN = 16

    def __init__(self, sound):
        self.sound, self.s, self.text, self.fonts = sound, None, "", None
        self.fresh = 0.0
        self.row, self.pos, self.key = 0, 1, None          # pos: BOX (the name box) or a step from 1
        self.pick = None                 # the list's cursor while it is up
        self.sizing = None               # A held on - or +: (setting, which, when it goes on)
        self.sure = None                 # the setting Y was pressed on once
        self.level = 0.5                 # the crosshair's height (0 low .. 1 high), kept where there is no point
        self.turned = 0.0                # when a point was last moved (one undo step for a run)
        self.want = None                 # a setting just added: the cursor goes to it

    def refresh(self, now=False):
        e = self.sound.e
        if e.slot is None or not e.slots[e.slot] or not e.drums:
            self.s = None
            return False
        if now or self.s is None or time.monotonic() - self.fresh > 0.03:
            self.fresh = time.monotonic()
            text = json.dumps(sequence.auto_state(self.sound))
            if text != self.text or self.s is None:
                self.s, self.text = json.loads(text), text
        if (self.s["kind"], self.s["slot"]) != self.key:
            self.key = (self.s["kind"], self.s["slot"])
            self.row, self.pos, self.pick, self.sure = 0, 1, None, None
        if self.want is not None:
            at = next((i for i, x in enumerate(self.s["rows"]) if x["id"] == self.want), None)
            if at is not None:
                self.row, self.want = at, None
        self.row = max(0, min(max(0, len(self.s["rows"]) - 1), self.row))
        self.sync()
        return True

    # ---- the buttons
    def let_go(self):
        self.pick = self.sure = self.sizing = None

    def tick(self):
        """A held on - or +: the setting's row goes on getting shorter or longer, as in the sequencer."""
        if self.sizing and time.time() > self.sizing[2]:
            id_, pos, _ = self.sizing
            r = self.lane() if self.refresh() else None
            if r is None or self.pick is not None or (r["id"], self.pos) != (id_, pos):
                self.sizing = None
            else:
                self.send("len", id_, d=1 if pos == MORE else -1, all=False)
                self.sizing = (id_, pos, time.time() + 0.09)

    def button(self, name, down, select):
        self.sizing = None
        if not down:
            return None
        if not self.refresh():
            return "back" if name == "b" else None
        if name == "a":
            self.a(True, select)
        elif name == "y":
            self.drop()                               # Y, twice: the setting goes
        elif name == "b" and not self.back():
            return "back"
        return None

    def dpad(self, x, y, select=False, repeat=False):
        if not self.refresh():
            return
        if select and x:                              # Select + left / right: the pattern, as in the sequencer
            sequence.command(self.sound, {"op": "pattern", "d": x})
            self.fresh = 0.0
        else:
            self.move(x, y)

    def undo(self, redo=False):
        sequence.command(self.sound, {"op": "redo" if redo else "undo"})
        self.fresh = 0.0

    def state(self):
        if not self.refresh():
            return ("auto", None)
        return ("auto", self.text, self.row, self.pos, self.pick, self.sure, round(self.level, 3))

    def lane(self):
        return self.s["rows"][self.row] if self.row < len(self.s["rows"]) else None

    def at(self):
        if not self.lane() or self.pos in (BOX, LESS, MORE):
            return self.pos
        return max(1, min(self.pos, self.lane()["len"]))

    def sync(self):
        """The crosshair goes to a point's height, or to the line where the step is on it."""
        r = self.lane()
        if not r or self.pos in (BOX, LESS, MORE):
            return
        step = str(self.at() - 1)
        if step in r["steps"]:
            self.level = r["steps"][step][0]
        elif step in r.get("between", {}):
            self.level = r["between"][step][0]

    def send(self, op, id_, **more):
        sequence.command(self.sound, dict(more, op=op, id=id_, kind=self.s["kind"], page="auto"))
        self.fresh = 0.0

    def drum(self, way):
        sequence.command(self.sound, {"op": "drum", "d": way})
        self.fresh = 0.0

    def move(self, x, y):
        self.sure = None
        if self.pick is not None:                    # the list: up / down picks, left / right is the drum
            if y:
                self.pick = max(0, min(len(self.s["choices"]) - 1, self.pick - y))
            elif x and self.s["kind"] == "drum":
                self.drum(x)
            return
        r = self.lane()
        if r is None:
            return
        if x:
            where = [BOX, LESS, MORE] + list(range(1, r["len"] + 1))
            at = where.index(self.at()) if self.at() in where else 3
            self.pos = where[max(0, min(len(where) - 1, at + x))]
            self.sync()
        if y and self.pos not in (BOX, LESS, MORE):
            step = self.at() - 1
            if str(step) in r["steps"]:              # on a point: up / down move it
                now = time.time()
                self.send("turn", r["id"], step=step, d=y, undo=now - self.turned > 1.0)
                self.turned = now
            else:                                    # no point: the crosshair goes up / down (A puts one there)
                self.level = max(0, min(32, round(self.level * 32) + y)) / 32.0       # (32 heights, always on one)

    def a(self, down, every):
        if not down:
            return
        self.sure = None
        if self.pick is not None:
            if self.pick < len(self.s["choices"]):
                self.send("new", self.s["choices"][self.pick][0])
                self.want = self.s["choices"][self.pick][0]          # (the next read puts the cursor on it)
                self.pick, self.pos = None, 1
            return
        r = self.lane()
        if r is None or self.pos == BOX:             # the name box: the list of settings
            if self.s["choices"]:
                at = next((i for i, ch in enumerate(self.s["choices"]) if r and ch[0] == r["id"]), 0)
                self.pick = at
            return
        if self.pos in (LESS, MORE):                 # the setting's own length (Select: every setting to that length)
            self.send("len", r["id"], d=1 if self.pos == MORE else -1, all=every)
            self.sizing = None if every else (r["id"], self.pos, time.time() + 0.35)      # (held: it goes on)
            return
        step = self.at() - 1
        if str(step) in r["steps"]:
            self.send("off", r["id"], step=step)
        else:
            self.send("on", r["id"], step=step, frac=round(self.level, 4))

    def back(self):
        """B: out of the list. False when there is no list up."""
        was, self.pick, self.sure = self.pick is not None, None, None
        return was

    def drop(self):
        """Y, twice: the setting goes."""
        r = self.lane()
        if r is None or self.pick is not None:
            return
        if self.sure == r["id"]:
            self.send("drop", r["id"])
            self.sure = None
        else:
            self.sure = r["id"]

    def draw(self, screen, _what=None):
        if self.s is None:
            screen.fill((0, 0, 0))
            draw.top_bar(screen, "INSTR")
            return
        if self.fonts is None:
            self.fonts = [Silk(s) for s in (28, 30, 56, 36)]
        small, name, big, mid = self.fonts
        s = self.s
        screen.fill((0, 0, 0))
        draw.top_bar(screen, "INSTR")

        def text(font, words, colour, centre=None, left=None, most=None):
            img = font.render(words, True, colour)
            if most and img.get_width() > most:
                img = pygame.transform.smoothscale(img, (most, img.get_height()))
            screen.blit(img, img.get_rect(center=centre) if centre else img.get_rect(midleft=left))

        if self.pick is not None:                    # the settings that can be added
            choices = s["choices"]
            pick = max(0, min(len(choices) - 1, self.pick))
            if s["drum"]:
                text(mid, "<  %s  >" % s["drum"], PILL, centre=(512, 34))
            first = max(0, min(pick - 5, len(choices) - 11))
            for n, (_p, words, has) in enumerate(choices[first:first + 11]):
                box = pygame.Rect(152, 70 + BARH + n * 62, 720, 56)
                here = first + n == pick
                pygame.draw.rect(screen, ON if here else OFF, box, border_radius=12)
                text(mid, words, (0, 0, 0) if here else ON if has else DIM, centre=box.center)
            return
        head = "P%d" % (s["pattern"] + 1)
        if s["queued"] is not None and s["queued"] != s["pattern"]:
            head += " > %d" % (s["queued"] + 1)
        _words(screen, 40, 8 + BARH, head, PILL, 3)
        r = self.lane()
        gx, gy, gw, gh = self.GX0, self.GY0, self.GW, self.GH
        label = str(r["name"]).upper() if r else ""
        armed = bool(r) and self.sure == r["id"]
        box = pygame.Rect(40, 36 + BARH, max(300, len(label) * 24 + 40), 62)
        if self.pos == BOX:                          # the cursor is on the box: filled
            pygame.draw.rect(screen, PILL if armed else MENU_WHITE, box)
            _words(screen, box.x + 20, box.y + 17, label, (0, 0, 0), 4)
        else:
            pygame.draw.rect(screen, PILL if armed else MENU_WHITE, box, 3)
            _words(screen, box.x + 20, box.y + 17, label, PILL if armed else MENU_WHITE, 4)
        step = self.at() - 1 if r and self.pos not in (BOX, LESS, MORE) else None
        if r:
            for n_, (which, sign) in enumerate(((LESS, "-"), (MORE, "+"))):       # the length: the - and +, by the box
                pill = pygame.Rect(box.right + 24 + n_ * 60, 40 + BARH, 48, 54)
                pygame.draw.rect(screen, PILL, pill, border_radius=14)
                _words(screen, pill.centerx - 9, pill.centery - 10, sign, (0, 0, 0), 3)
                if self.pos == which:
                    pygame.draw.rect(screen, MENU_WHITE, pill.inflate(10, 10), 4, border_radius=18)
        step = self.at() - 1 if self.pos < LESS else None
        if r and step is not None and str(step) in r["steps"]:
            words = str(r["steps"][str(step)][1]).upper()
            _words(screen, 984 - len(words) * 24, 48, words, MENU_WHITE, 4)
        n = r["len"] if r else self.SHOWN
        cols = min(self.SHOWN, n)
        off = 0 if n <= cols else max(0, min((step if step is not None else 0) - cols // 2, n - cols))
        pitch = gw / max(1, cols - 1)                # (a step is a line of the grid: the first on the left edge, the last on the right)
        pygame.draw.rect(screen, (0, 0, 0), (gx, gy, gw, gh))
        for i in range(cols):                        # the grid: a line at each step and eight levels
            x = gx + round(i * pitch)
            pygame.draw.line(screen, (70, 70, 70), (x, gy), (x, gy + gh), 2)
        pad = 16

        def level_y(f):
            return gy + gh - pad - round(f * (gh - 2 * pad))

        for k in range(33):                          # the heights: a line for each of the 32 (and the bottom), a brighter one every 4th
            y = level_y(k / 32.0)
            pygame.draw.line(screen, (70, 70, 70) if k % 4 == 0 else (34, 34, 34), (gx, y), (gx + gw, y), 2 if k % 4 == 0 else 1)

        def centre(i):
            return gx + round(i * pitch)

        dots, line = [], []
        for i in range(cols if r else 0):
            st = str(off + i)
            if st in r["steps"]:
                line.append((centre(i), level_y(r["steps"][st][0])))
                dots.append(line[-1])
            elif st in r.get("between", {}):
                line.append((centre(i), level_y(r["between"][st][0])))
            else:
                line.append(None)
        if r:                                        # the curve through the points (a short line every quarter step)
            shown = [(gx + (x - off) * pitch, level_y(f)) for x, f in r.get("curve", ()) if off <= x <= off + cols - 1]
            if len(shown) > 1:
                pygame.draw.lines(screen, MENU_WHITE, False, [(round(a), b) for a, b in shown], 5)
        for d_ in dots:
            pygame.draw.circle(screen, MENU_WHITE, d_, 11)
        pygame.draw.rect(screen, MENU_WHITE, (gx - 2, gy - 2, gw + 4, gh + 4), 4)
        if step is not None and off <= step < off + cols:                      # the crosshair
            cx, cy = centre(step - off), level_y(self.level)
            pygame.draw.line(screen, PILL, (cx, gy), (cx, gy + gh), 3)
            pygame.draw.line(screen, PILL, (gx, cy), (gx + gw, cy), 3)
            pygame.draw.circle(screen, PILL, (cx, cy), 12)
        for i in range(cols):                        # the step numbers
            lab = str(off + i + 1)
            size = 3 if pitch >= 40 else 2
            here = step is not None and off + i == step
            _words(screen, centre(i) - len(lab) * 3 * size, gy + gh + 18, lab,
                   PILL if here else MENU_WHITE if (off + i) % 4 == 0 else (150, 150, 150), size)
        for k, line_ in enumerate(("LEFT / RIGHT: STEP   UP / DOWN: HEIGHT   A: POINT ON / OFF",
                                   "LEFT OF STEP 1: THE NAME BOX (A: LIST OF SETTINGS), THEN - / + FOR THE LENGTH",
                                   "SELECT + A ON - / +: ALL SETTINGS   Y TWICE: REMOVE   SELECT + LEFT / RIGHT: PATTERN")):
            _words(screen, 12, 692 + k * 24, line_, MENU_WHITE if k < 2 else (150, 150, 150), 2)
