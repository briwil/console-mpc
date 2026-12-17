"""The Brick's piano roll, the viewer's side: draws the sequencer full screen and moves a cursor round it.
Across, a row is: - (shorter), its steps, + (longer). The cursor stays in the middle while the grid slides under
it, until the grid reaches an end."""
import json
import socket

import pygame

STATE = "/tmp/console-seq.json"


def top_bar():
    """Console's own strip of words along the top (INSTR SONG MIX TAPE): the top 9 lines of the picture it drew."""
    try:
        with open("/tmp/console-native.rgb", "rb") as fh:
            d = fh.read(8 + 320 * 9 * 3)
    except OSError:
        return b""
    return d[8:] if d[:4] == b"CNAT" and len(d) == 8 + 320 * 9 * 3 else b""
ROWS, COLS = 8, 10                      # what fits on the screen (the - and + count as columns)
LEFT, TOP, PITCH, CELL = 120, 34, 90, 84
WHITE, DIM, ON, TAIL, BEAT, OFF, PILL, PLAY = ((255, 255, 255), (143, 166, 124), (168, 198, 144), (112, 140, 90),
                                               (52, 66, 31), (34, 43, 22), (232, 185, 35), (110, 130, 80))


class Roll:
    def __init__(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.s = None                   # what Console last wrote
        self.row = self.pos = 0         # pos 0: the -; 1-64: the steps; past the row's end: the +
        self.key = self.pattern = self.on_id = None
        self.fonts = None
        self.hold_a = self.hold_b = None     # the note a held A or B is working on

    def read(self):
        """True while the sequencer is the page up."""
        try:
            with open("/tmp/console-wide") as fh:        # only while Console says the sequencer is up: a file
                if fh.read() != "seq":                   # left over from the last run is not shown
                    raise ValueError
            with open(STATE) as fh:
                self.text = fh.read()
            self.s = json.loads(self.text)
        except (OSError, ValueError):
            self.s = None
            return False
        key = (self.s["kind"], self.s["slot"])
        if key == self.key and self.s["pattern"] != self.pattern:     # another pattern: stay on the same note
            self.row = next((i for i, r in enumerate(self.s["rows"]) if r["id"] == self.on_id), self.row)
        self.pattern = self.s["pattern"]
        if key != self.key:             # another instrument: start on its first step
            self.key = key
            rows = self.s["rows"]
            self.row = next((i for i, r in enumerate(rows) if r["id"] == self.s["home"]), 0)
            self.pos = 1
        self.row = max(0, min(len(self.s["rows"]) - 1, self.row))
        if self.s["rows"]:
            self.on_id = self.s["rows"][self.row]["id"]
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
        if self.hold_a:                             # A held: left / right makes the note shorter / longer
            if x:
                self.stretch(x)
            return False
        if self.hold_b:                             # B held: up / down velocity, left / right chance
            self.shape(x, y)
            return False
        if x:
            self.pos = max(0, min(self.s["rows"][self.row]["len"] + 1, self.at() + x))
        if y:
            before = self.row
            self.row = max(0, min(len(self.s["rows"]) - 1, self.row - y))
            return before != self.row
        return False

    def note_here(self):
        """(start step, [length, velocity, chance, chance text]) of the note under the cursor, or None."""
        r = self.s["rows"][self.row]
        step = self.at() - 1
        if 0 <= step < r["len"]:
            for s, n in r["notes"].items():
                if int(s) <= step < int(s) + n[0]:
                    return int(s), n
        return None

    def held(self, start, n):
        r = self.s["rows"][self.row]
        later = [int(s) for s in r["notes"] if int(s) > start]
        return {"row": self.row, "id": r["id"], "start": start, "len": n[0], "vel": n[1] or 127, "chance": n[2],
                "most": min(later + [r["len"]]) - start, "used": False}

    def a_down(self, every):
        """A: on - or +, the row one shorter or longer (every: all rows to that length). On an empty step, a note.
        On a note: held with left / right it changes length; let go without that and the note comes off."""
        r = self.s["rows"][self.row]
        pos = self.at()
        if pos == 0:
            self.send("len", d=-1, all=every)
        elif pos == r["len"] + 1:
            self.send("len", d=1, all=every)
            self.pos = min(65, pos + 1)         # (stay on the +)
        else:
            found = self.note_here()
            if found:
                self.hold_a = dict(self.held(*found), take_off=True)
            else:
                self.send("toggle", step=pos - 1)
                self.hold_a = dict(self.held(pos - 1, [1, 127, 0, "100%"]), take_off=False)

    def a_up(self):
        h, self.hold_a = self.hold_a, None
        if h and h["take_off"] and not h["used"] and h["row"] == self.row:
            self.send("toggle", step=h["start"])

    def stretch(self, x):
        h = self.hold_a
        h["used"] = True
        if self.s["kind"] != "synth":           # (drum hits have no length in Console)
            return
        to = max(1, min(h["most"], h["len"] + x))
        if to != h["len"]:
            h["len"] = to
            self.edit(h, "length", to)
            self.pos = h["start"] + to          # (the cursor rides the end of the note)

    def b_down(self):
        """True if B is now holding a note (it then goes back only if let go without the d-pad)."""
        found = self.note_here()
        if found:
            self.hold_b = self.held(*found)
        return bool(found)

    def b_up(self):
        """True if B was a plain press on a note: go back, as B does."""
        h, self.hold_b = self.hold_b, None
        return bool(h) and not h["used"]

    def shape(self, x, y):
        h = self.hold_b
        if y:
            h["vel"] = max(1, min(127, h["vel"] + 8 * y if h["vel"] < 127 or y > 0 else 120))
            self.edit(h, "vel", h["vel"])
        if x:
            h["chance"] = max(0, min(19, h["chance"] + x))
            self.edit(h, "chance", h["chance"])

    def edit(self, h, op, to):
        self.send(op, step=h["start"], to=to, undo=not h.get("saved"))
        h["saved"] = h["used"] = True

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

        which, queued = "P%d" % (self.s["pattern"] + 1), self.s["queued"]
        if queued is not None and queued != self.s["pattern"]:       # (playing: the next one starts when this ends)
            which += " > %d" % (queued + 1)
        text(name, which, PILL, left=(8, 16))
        for c in range(COLS):
            p = off + c
            if 1 <= p <= long:
                text(small, str(p), WHITE if p % 4 == 1 else DIM, (LEFT + c * PITCH + CELL // 2, 16))
        for n_row, r in enumerate(rows[top:top + ROWS]):
            y = TOP + n_row * PITCH
            here = top + n_row == self.row
            text(name, r["name"], WHITE if here else DIM, left=(8, y + CELL // 2))
            on = {int(s): v for s, v in r["notes"].items()}
            tails = {s + i: v for s, v in on.items() for i in range(1, v[0])}
            for c in range(COLS):
                p = off + c
                box = pygame.Rect(LEFT + c * PITCH, y, CELL, CELL)
                if p == 0 or p == r["len"] + 1:
                    pygame.draw.rect(screen, PILL, box, border_radius=22)
                    text(big, "-" if p == 0 else "+", (0, 0, 0), box.center)
                elif p <= r["len"]:
                    step = p - 1
                    back = PLAY if step == r["at"] else BEAT if step // 4 % 2 == 0 else OFF
                    pygame.draw.rect(screen, back, box, border_radius=12)
                    n = on.get(step) or tails.get(step)
                    if n:                           # an outline, filled from the bottom as far as the velocity
                        colour = ON if step in on else TAIL
                        high = max(8, round(CELL * (n[1] or 127) / 127))
                        screen.set_clip(pygame.Rect(box.x, box.bottom - high, CELL, high))
                        pygame.draw.rect(screen, colour, box, border_radius=12)
                        screen.set_clip(None)
                        pygame.draw.rect(screen, colour, box, 4, border_radius=12)
                        if step == r["at"]:
                            pygame.draw.rect(screen, WHITE, box.inflate(-20, -20), 5, border_radius=8)
                        h = self.hold_b
                        asked = h and h["row"] == top + n_row and h["start"] == step
                        if step in on and (n[2] or asked):          # the chance, small, on top of the fill
                            img = small.render(n[3], True, WHITE)
                            tag = img.get_rect(center=box.center)
                            pygame.draw.rect(screen, (0, 0, 0), tag.inflate(10, 6), border_radius=6)
                            screen.blit(img, tag)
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


class Inputs:
    """The tape's third page: every track and what it records. Up / down picks a track, left / right changes it."""

    def __init__(self, roll):
        self.sock, self.row, self.rows, self.text, self.fonts = roll.sock, 0, [], "", None

    def read(self):
        try:
            with open("/tmp/console-wide") as fh:
                if fh.read() != "tape":
                    return False
            with open("/tmp/console-inputs.json") as fh:
                self.text = fh.read()
            self.rows = json.loads(self.text)["rows"]
        except (OSError, ValueError, KeyError):
            return False
        return bool(self.rows)

    def move(self, x, y):
        self.row = max(0, min(len(self.rows) - 1, self.row - y))
        if x:
            msg = {"op": "input", "t": self.rows[self.row]["t"], "d": x}
            self.sock.sendto(json.dumps(msg).encode(), ("127.0.0.1", 17902))

    def draw(self, screen):
        if self.fonts is None:
            self.fonts = [pygame.font.Font(None, s) for s in (56, 64)]
        row_font, head = self.fonts
        screen.fill((0, 0, 0))
        screen.blit(head.render("TAPE INPUTS", True, WHITE), (40, 26))
        for i, r in enumerate(self.rows[:8]):
            box = pygame.Rect(24, 92 + i * 82, 976, 74)
            here = i == self.row
            pygame.draw.rect(screen, BEAT if here else OFF, box, border_radius=12)
            if here:
                pygame.draw.rect(screen, WHITE, box, 5, border_radius=12)
            colour = WHITE if here else DIM
            for words, x in (("TRACK %d" % (r["t"] + 1), 56), (("<  %s  >" if here else "%s") % r["text"], 340)):
                img = row_font.render(words, True, colour)
                screen.blit(img, img.get_rect(midleft=(x, box.centery)))


class Song:
    """The song page: a line per row, a column per instrument (its pattern, - silent), then how many times the row
    plays. - takes a row out, + adds one. SONG and LOOP are along the top. Hold A + up / down changes a number."""

    def __init__(self, roll):
        self.sock, self.s, self.text, self.fonts = roll.sock, None, "", None
        self.row, self.col = 0, 1               # row -1: the top line; len(rows): the +. col 0: the -
        self.hold = False

    def read(self):
        try:
            with open("/tmp/console-wide") as fh:
                if fh.read() != "song":
                    raise ValueError
            with open("/tmp/console-song.json") as fh:
                self.text = fh.read()
            self.s = json.loads(self.text)
        except (OSError, ValueError):
            self.s = None
            return False
        self.row = max(-1, min(len(self.s["rows"]), self.row))
        return True

    def send(self, do, **more):
        self.sock.sendto(json.dumps(dict(more, op="song", do=do)).encode(), ("127.0.0.1", 17902))

    def times(self):
        return len(self.s["names"]) + 1         # the last column

    def move(self, x, y):
        rows = len(self.s["rows"])
        if self.hold:
            if y and 0 <= self.row < rows and 1 <= self.col <= self.times():
                self.send("set", row=self.row, col=self.col - 1, d=y)
            return
        if y:
            was = self.row
            self.row = max(-1, min(rows, self.row - y))
            if was == -1 and self.row >= 0:
                self.col = 1
            elif self.row == -1:
                self.col = 0
        if x:
            self.col = max(0, min(1 if self.row == -1 else self.times(), self.col + x))

    def a(self, down):
        if not down:
            self.hold = False
        elif self.row == -1:
            self.send("on" if self.col == 0 else "loop")
        elif self.row == len(self.s["rows"]):
            self.send("add")
            self.row += 1                       # (stay on the +)
        elif self.col == 0:
            self.send("remove", row=self.row)
        else:
            self.hold = True

    def draw(self, screen):
        if self.fonts is None:
            self.fonts = [pygame.font.Font(None, s) for s in (32, 40, 64)]
        small, mid, big = self.fonts
        s = self.s
        rows, names = s["rows"], s["names"] + ["TIMES"]
        screen.fill((0, 0, 0))
        bar = top_bar()
        if bar:
            screen.blit(pygame.transform.scale(pygame.image.frombuffer(bar, (320, 9), "RGB"), (1024, 29)), (0, 0))

        def text(font, words, colour, centre):
            img = font.render(words, True, colour)
            screen.blit(img, img.get_rect(center=centre))

        def cell(rect, colour, words, font, ink, here, radius=12):
            pygame.draw.rect(screen, colour, rect, border_radius=radius)
            text(font, words, ink, rect.center)
            if here:
                pygame.draw.rect(screen, WHITE, rect.inflate(10, 10), 5, border_radius=radius + 4)

        for i, (words, lit) in enumerate((("SONG ON" if s["on"] else "SONG OFF", s["on"]),
                                          ("LOOP ON" if s["loop"] else "LOOP OFF", s["loop"]))):
            cell(pygame.Rect(12 + i * 276, 38, 260, 54), ON if lit else BEAT, words, mid,
                 (0, 0, 0) if lit else WHITE, self.row == -1 and self.col == i)
        wide = min(170, 870 // max(1, len(names)))
        x0, top, pitch, high, fit = 150, 138, 76, 68, 8
        for c, words in enumerate(names):
            text(small, words, DIM, (x0 + c * wide + wide // 2, 116))
        first = max(0, min(self.row - 3, len(rows) + 1 - fit))
        for line in range(first, min(len(rows) + 1, first + fit)):
            y = top + (line - first) * pitch
            minus = pygame.Rect(66, y, 72, high)
            if line == len(rows):
                cell(minus, PILL, "+", big, (0, 0, 0), self.row == line, 20)
                break
            r, playing = rows[line], line == s["playing"]
            text(mid, str(line + 1), WHITE if playing else DIM, (30, y + high // 2))
            cell(minus, PILL, "-", big, (0, 0, 0), self.row == line and self.col == 0, 20)
            for c in range(len(names)):
                last = c == len(names) - 1
                v = "x%d" % r["repeat"] if last else "-" if r["pats"][c] < 0 else "P%d" % (r["pats"][c] + 1)
                colour = OFF if last or v == "-" else BEAT
                if playing and not last:
                    colour = PLAY
                cell(pygame.Rect(x0 + c * wide + 3, y, wide - 6, high), colour, v, mid, WHITE,
                     self.row == line and self.col == c + 1)
