"""ENDLESS, on the sequencer page: a line of up to 128 notes, rests and longer notes that goes round and round, put in on a
Launchpad or keyboard (pads.py). endless.py plays it."""
import hints as turns
import pygame

import arp
import draw
import endless
import sequence
import sequencer
import soundview
from draw import PILL, WHITE, cw
from soundview import MENU_WHITE, words

GREY, DARK = (150, 150, 150), (70, 70, 70)
BOX = pygame.Rect(24, 62, 976, 380)              # where the line is drawn
SETTINGS = ("RATE", "DIRECTION", "SWING", "STYLE", "HOLD", "GATE")


class Line:
    def __init__(self, sound):
        self.sound, self.pick = sound, 0

    def here(self):
        """(the sequencer, its ENDLESS), when the instrument plays ENDLESS."""
        e = self.sound.e
        seq = e.seq if e.slot is not None and e.slots[e.slot] and e.drums else None
        return (seq, endless.of(seq)) if seq is not None and endless.active(seq) else (None, None)

    def entering(self):
        _seq, en = self.here()
        return en is not None and en.entry

    def let_go(self):
        _seq, en = self.here()
        if en is not None:
            en.entry, en.cursor = False, None

    # ---- a Launchpad's top rows (pads.py): the line, 2 to 4 rows of it as it grows, then the 32 round the cursor
    def settings(self):
        seq, en = self.here()
        if en is None:
            return None
        line, at = list(en.line(seq)), self.playing(seq, en)
        cells = [{"n": "on", "t": "tail"}.get(t[0], "off") for t in line] or [None]
        here = max(0, en.pos(seq) - 1)
        if at is not None and at < len(line):
            cells[at] = "play"
        if en.entry:
            cells[here] = "held"                          # (what B takes off; new notes go after it)
        return cells, here if en.entry or at is None else at, max(2, min(4, len(line) // 8 + 1)), "line"

    def tap(self, i):
        """That place on the line: from here on notes go in after it."""
        seq, en = self.here()
        n = len(en.line(seq)) if en is not None else 0
        if i < n:
            en.entry, en.cursor = True, i + 1 if i + 1 < n else None
            self.sound.e.seq_changed()

    def values(self, en):
        return (sequencer.RATES[en.rate][0], endless.DIRECTIONS[en.direction], "%d%%" % en.swing, arp.STYLES[en.style],
                "ON" if en.hold else "OFF", "%d%%" % en.gate)

    def turn(self, en, way):
        k = SETTINGS[self.pick]
        if k == "RATE":
            en.rate = sequencer.next_rate(en.rate, way)
        elif k == "DIRECTION":
            en.direction = (en.direction + way) % len(endless.DIRECTIONS)
        elif k == "SWING":
            en.swing = max(50, min(75, en.swing + way))
        elif k == "STYLE":
            en.style = max(0, min(len(arp.STYLES) - 1, en.style + way))
        elif k == "HOLD":
            en.hold = 1 if way > 0 else 0
            if not en.hold and not en.held:
                en.transpose = 0
        else:
            en.gate = max(10, min(200, en.gate + 5 * way))
        self.sound.e.seq_changed()

    def button(self, name):
        """A press (but for X while no notes are being put in, which is the page's). "back": B is not used here."""
        seq, en = self.here()
        if name == "a":
            en.entry, en.cursor = not en.entry, None
        elif not en.entry:
            return "back" if name == "b" else None
        elif name == "x":
            en.add(seq, ["r"])
        elif name == "y":
            en.add(seq, ["t"])
        elif name == "b":
            en.drop_last(seq)
        self.sound.e.seq_changed()
        return None

    def dpad(self, x, y, select=False):
        seq, en = self.here()
        if select:
            if x:
                sequence.command(self.sound, {"op": "pattern", "d": x})
        elif en.entry:
            if x:
                en.move_cursor(seq, x)
        elif x:
            self.pick = (self.pick + x) % len(SETTINGS)
        elif y:
            self.turn(en, y)

    def playing(self, seq, en):
        e = self.sound.e
        return en.playing_index(seq, e._heard_frame(), e.frames_per_beat()) if e.playing else None

    def state(self):
        seq, en = self.here()
        return ("endless", repr(en.line(seq)), en.pos(seq), en.entry, en.transpose, self.values(en), self.pick, seq.current, seq.queued,
                self.playing(seq, en))

    def draw(self, screen):
        seq, en = self.here()
        synth = sequence.synth_shown(self.sound.e)
        line, at, cursor = list(en.line(seq)), self.playing(seq, en), en.pos(seq)
        screen.fill((0, 0, 0))
        draw.top_bar(screen, "INSTR")
        which = "P%d" % (seq.current + 1) + (" > %d" % (seq.queued + 1) if seq.queued is not None and seq.queued != seq.current else "")
        cw(screen, 24, 38, which, PILL, 8, 2)
        count = "%d / %d" % (len(line), endless.MAX)
        cw(screen, 1000 - cw(screen, 0, 0, count, 0, 8, 2, draw=False), 38, count, GREY, 8, 2)
        if en.transpose and synth:
            cw(screen, 120, 38, "%+d" % en.transpose, WHITE, 8, 2)
        pygame.draw.rect(screen, PILL if en.entry else (110, 110, 110), BOX, 4 if en.entry else 2, border_radius=10)

        # ---- the line: each note a box, as high as it sounds; a longer note goes on in grey, a rest is a dot
        n = len(line)
        shown = max(16, min(32, n + 1))
        focus = cursor if en.entry else at if at is not None else 0
        first = max(0, min(n + 1 - shown, focus - shown // 2))
        cell = (BOX.w - 24) // shown
        left = BOX.x + 12
        notes = [t[1] for t in line if t[0] == "n"]
        low, high = (min(notes), max(notes)) if notes and synth else (0, max(1, self.sound.e.drums.lanes - 1))
        tall = min(34, cell - 4)
        last = next((t[1] for t in reversed(line[:first]) if t[0] == "n"), None)
        for i in range(first, min(n, first + shown)):
            kind = line[i][0]
            x = left + (i - first) * cell
            if i % 4 == 0:
                words(screen, x, BOX.bottom - 24, str(i + 1), GREY, 1 if cell < 40 else 2)
            if kind == "n":
                last = line[i][1]
            if kind == "r" or last is None:
                spot = pygame.Rect(x + cell // 2 - 4, BOX.bottom - 52, 8, 8)
                pygame.draw.rect(screen, WHITE if i == at else DARK, spot)
                continue
            place = (last - low) / max(1, high - low) if high > low else 0.5
            y = int(BOX.bottom - 66 - tall - place * (BOX.h - 110 - tall))
            box = pygame.Rect(x - (4 if kind == "t" else 0), y, cell - (0 if kind == "t" else 4), tall)
            pygame.draw.rect(screen, WHITE if kind == "n" else (120, 120, 120), box, border_radius=6 if kind == "n" else 0)
            if i == at:
                pygame.draw.rect(screen, PILL, box.inflate(10, 10), 4, border_radius=9)
        if en.entry and 0 <= cursor - first <= shown:
            screen.fill(PILL, (left + (cursor - first) * cell - 3, BOX.y + 14, 4, BOX.h - 48))

        # ---- its settings, as on the other pages: the picked one big
        wide, top = 160, 486
        values = self.values(en)
        for k, (name, value) in enumerate(zip(SETTINGS, values)):
            box = pygame.Rect(32 + k * wide, top, wide - 8, 72)
            pygame.draw.rect(screen, (120, 120, 120), box, 2, border_radius=8)
            words(screen, box.x + 10, box.y + 8, name, GREY, 2)
            size = 3 if cw(screen, 0, 0, value, 0, 8, 3, draw=False) <= box.w - 18 else 2
            cw(screen, box.x + 10, box.y + 38, value, WHITE, 8, size)
        if not en.entry:
            box = pygame.Rect(0, top - 14, 210, 100)
            box.centerx = max(113, min(911, 32 + self.pick * wide + (wide - 8) // 2))
            pygame.draw.rect(screen, soundview.MENU_WHITE, box, border_radius=12)
            words(screen, box.x + 12, box.y + 12, SETTINGS[self.pick], (0, 0, 0), 2)
            value = values[self.pick]
            size = next(k for k in (5, 4, 3, 2, 1) if k == 1 or cw(screen, 0, 0, value, 0, 8, k, draw=False) <= box.w - 24)
            cw(screen, box.x + 12, box.y + 50, value, (0, 0, 0), 8, size)
        hints = ("PLAY: ADD NOTES   X: REST   Y: LONGER   B: TAKE ONE OFF", "LEFT / RIGHT: ALONG THE LINE   A: DONE") if en.entry else \
            ("A: ADD NOTES   LEFT / RIGHT: PICK A SETTING   UP / DOWN: CHANGE IT", "X: SEQUENCER MENU   SELECT + LEFT / RIGHT: PATTERN   START: PLAY")
        for k, text in enumerate(turns.pick(hints, turns.LINE)):
            words(screen, 12, 718 + k * 24, text, MENU_WHITE if k == 0 else GREY, 2)
