"""The Brick's piano roll, the viewer's side: draws the sequencer full screen and moves a cursor round it.
Across, a row is: - (shorter), its steps, + (longer). The cursor stays in the middle while the grid slides under
it, until the grid reaches an end."""
import json
import socket

import pygame

STATE = "/tmp/console-seq.json"
ROWS, COLS = 8, 10                      # what fits on the screen (the - and + count as columns)
LEFT, TOP, PITCH, CELL = 120, 34, 90, 84
WHITE, DIM, ON, TAIL, BEAT, OFF, PILL, PLAY = ((255, 255, 255), (143, 166, 124), (168, 198, 144), (112, 140, 90),
                                               (52, 66, 31), (34, 43, 22), (232, 185, 35), (110, 130, 80))


class Roll:
    def __init__(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.s = None                   # what Console last wrote
        self.row = self.pos = 0         # pos 0: the -; 1-64: the steps; past the row's end: the +
        self.key = None
        self.fonts = None

    def read(self):
        """True while the sequencer is the page up."""
        try:
            with open("/tmp/console-wide") as fh:        # only while Console says the sequencer is up: a file
                if fh.read() != "seq":                   # left over from the last run is not shown
                    raise ValueError
            with open(STATE) as fh:
                self.s = json.load(fh)
        except (OSError, ValueError):
            self.s = None
            return False
        key = (self.s["kind"], self.s["slot"])
        if key != self.key:             # another instrument: start on its first step
            self.key = key
            rows = self.s["rows"]
            self.row = next((i for i, r in enumerate(rows) if r["id"] == self.s["home"]), 0)
            self.pos = 1
        self.row = max(0, min(len(self.s["rows"]) - 1, self.row))
        return bool(self.s["rows"])

    def at(self):
        """The column the cursor shows in: a shorter row stops it at its +."""
        return min(self.pos, self.s["rows"][self.row]["len"] + 1)

    def send(self, op, **more):
        r = self.s["rows"][self.row]
        msg = dict(more, op=op, id=r["id"], kind=self.s["kind"])
        self.sock.sendto(json.dumps(msg).encode(), ("127.0.0.1", 17902))

    def move(self, x, y):
        """The d-pad (up is y = 1). True if the row changed."""
        if x:
            self.pos = max(0, min(self.s["rows"][self.row]["len"] + 1, self.at() + x))
        if y:
            before = self.row
            self.row = max(0, min(len(self.s["rows"]) - 1, self.row - y))
            return before != self.row
        return False

    def a(self, every):
        """A: a note on or off; on - or +, the row one shorter or longer (every: all rows to that length)."""
        r = self.s["rows"][self.row]
        pos = self.at()
        if pos == 0:
            self.send("len", d=-1, all=every)
        elif pos == r["len"] + 1:
            self.send("len", d=1, all=every)
            self.pos = min(65, pos + 1)         # (stay on the +)
        else:
            self.send("toggle", step=pos - 1)

    def draw(self, screen):
        if self.fonts is None:
            self.fonts = [pygame.font.Font(None, s) for s in (28, 30, 72)]
        small, name, big = self.fonts
        rows = self.s["rows"]
        pos = self.at()
        long = max(r["len"] for r in rows)
        off = max(0, min(pos - 4, long + 2 - COLS))
        top = max(0, min(self.row - 3, len(rows) - ROWS))
        screen.fill((0, 0, 0))

        def text(font, words, colour, centre=None, left=None):
            img = font.render(words, True, colour)
            if left and img.get_width() > LEFT - 14:          # (a long drum name: squeezed to fit beside the grid)
                img = pygame.transform.smoothscale(img, (LEFT - 14, img.get_height()))
            screen.blit(img, img.get_rect(center=centre) if centre else img.get_rect(midleft=left))

        for c in range(COLS):
            p = off + c
            if 1 <= p <= long:
                text(small, str(p), WHITE if p % 4 == 1 else DIM, (LEFT + c * PITCH + CELL // 2, 16))
        for n, r in enumerate(rows[top:top + ROWS]):
            y = TOP + n * PITCH
            here = top + n == self.row
            text(name, r["name"], WHITE if here else DIM, left=(8, y + CELL // 2))
            on = {int(s): l for s, l in r["notes"].items()}
            tails = {s + i for s, l in on.items() for i in range(1, l)}
            for c in range(COLS):
                p = off + c
                box = pygame.Rect(LEFT + c * PITCH, y, CELL, CELL)
                if p == 0 or p == r["len"] + 1:
                    pygame.draw.rect(screen, PILL, box, border_radius=22)
                    text(big, "-" if p == 0 else "+", (0, 0, 0), box.center)
                elif p <= r["len"]:
                    step = p - 1
                    colour = (ON if step in on else TAIL if step in tails else
                              PLAY if step == r["at"] else BEAT if step // 4 % 2 == 0 else OFF)
                    pygame.draw.rect(screen, colour, box, border_radius=12)
                    if step == r["at"] and (step in on or step in tails):
                        pygame.draw.rect(screen, WHITE, box.inflate(-20, -20), border_radius=8)
                if here and p == pos:
                    pygame.draw.rect(screen, WHITE, box.inflate(12, 12), 6, border_radius=18)
        wide = COLS * PITCH - 6                       # the thin bar: the whole row, and the part on screen
        each = wide / long
        for p in range(long):
            pygame.draw.rect(screen, (86, 112, 58) if p < rows[self.row]["len"] else OFF,
                             (LEFT + int(p * each), 756, max(1, int(each) - 6), 6))
        first, last = max(1, off), min(long, off + COLS - 1)
        pygame.draw.rect(screen, WHITE, (LEFT + int((first - 1) * each) - 6, 750,
                                         int((last - first + 1) * each) + 6, 18), 4, border_radius=6)
