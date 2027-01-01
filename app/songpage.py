"""The song page: a timeline, a row per instrument, a box for each pattern on it.

D-pad: a grid step / a row (L1 / R1: a measure). A: put a box / take it off; A held + d-pad moves it. X held + left / right:
its length. B held + up / down: its pattern. Y held + left / right: zoom a little, + up / down: a lot.
Y and B held + d-pad: a frame round several boxes, then B copies, X lifts; Y alone drops them at the cursor.
Select + A: cut a box in two. Select + up / down: the grid. Above the top row: SONG, LOOP, BOUNCE."""
import time

import pygame

import bounce
import draw
from draw import BEAT, DIM, GREY, INK, LIGHT, ON, WHITE
from song import MEASURE, TICKS, pattern_ticks, place

PATS = [(168, 198, 144), (112, 140, 90), (210, 232, 190), (82, 105, 50)]     # a box's green, by its pattern
X, TOP, WIDE = 148, 128, 864
SPANS = (1, 1.5, 2, 3, 4, 5, 6, 7, 8, 10, 12, 14, 16, 20, 24, 28, 32, 40, 48, 56, 64)      # how many measures the screen can show


def covering(boxes, at):
    """The box a tick falls in (None: empty)."""
    return next((b for b in boxes if b[0] <= at < b[0] + b[1]), None)


def next_stop(boxes, pos, way, step):
    """Where left / right takes the cursor. It is never inside a box: a box is one stop, at its start, and right from it
    goes to its end. Empty space goes by the grid."""
    here = covering(boxes, pos)
    if way > 0:
        if here:
            return here[0] + here[1]
        to = (pos // step + 1) * step
        return min([s for s, _, _ in boxes if pos < s < to] + [to])
    to = max(0, (pos - 1) // step * step)
    ends = [s + n for s, n, _ in boxes if to < s + n < pos]
    if ends:                                        # (a gap narrower than the grid: its start)
        return max(ends)
    inside = covering(boxes, to) or next((b for b in boxes if to <= b[0] < pos), None)
    return inside[0] if inside else to


class SongPage:
    def __init__(self, sound):
        self.sound = sound
        self.row, self.col, self.pos = 0, 0, 0       # row -1: the buttons (col); else the instrument; pos: ticks
        self.want = 0                                # the column kept while going up and down past boxes
        self.first, self.wide = 0, 8                 # the first tick on screen, and how many measures (of SPANS)
        self.zooming, self.y_used = False, False     # Y is held; and it was for something
        self.back_due = False                        # B went down on an empty place: back, when it is let go
        self.lasso = None                            # Y and B held: [row, tick, row, tick], corner to corner
        self.marked = set()                          # the boxes it took in: (slot, start)
        self.lifted = None                           # copied or lifted: (how long, [(rows down, ticks on, length, pattern)])
        self.going = None                            # L1 / R1 held: (the button, when the next measure is due)
        self.looked = None                           # where the cursor was when the window last went to it (None: go there)
        self.chased = True                           # the playhead was on the screen: the window goes on with it
        self.asking = False                          # BOUNCE pressed: the buttons ask STEMS or TAPE
        self.hold = None                             # {"b": the button, "row", "from": box, "to": box, "used"}
        self.still = None                            # (what the picture without the playhead shows, that picture)
        self.rows, self.bounce = [], None
        self._epoch = 0.0
        self.refresh()

    @property
    def song(self):
        return self.sound.song

    def refresh(self):
        """What is on the page, from the song as it is now."""
        rows = []
        for slot, q in self.song.seqs():
            with q.lock:
                lens = tuple(pattern_ticks(q, i) for i in range(len(q.patterns)))
            rows.append({"slot": slot, "name": self.song.name(slot), "boxes": self.song.clips.get(slot, []),
                         "lens": lens, "cur": q.current})
        if self.hold and self.hold["slots"] != [r["slot"] for r in rows]:     # (an instrument came or went)
            self.hold = None
        self.rows, self.bounce = rows, bounce.state(self.sound)
        self.row = max(-1, min(len(rows) - 1, self.row))

    def step(self):
        return TICKS // (1, 2, 4, 8)[self.sound.grid]

    def box(self):
        """The box under the cursor."""
        if not 0 <= self.row < len(self.rows):
            return None
        return next((list(b) for b in self.rows[self.row]["boxes"] if b[0] <= self.pos < b[0] + b[1]), None)

    # ------------------------------------------------------------ buttons

    def button(self, name, down, select=False):
        """name: a, b, x, y, l1, r1. Returns "back" for a plain B."""
        self.refresh()
        if down and name != "y":
            self.looked = None                       # (what is done at the cursor is seen)
        rows = self.rows
        if name == "y":
            if down:
                b_first = self.back_due or (self.hold and self.hold["b"] == "b" and not self.hold["used"])
                if b_first:
                    self.hold, self.back_due = None, False
                if not self.hold:
                    self.zooming, self.y_used = True, False
                    if b_first:
                        self._lasso()
            elif self.zooming:
                self.zooming = False
                if self.lasso:
                    self._lassoed()
                elif not self.y_used:
                    self._drop()
            return
        if not down:
            if self.going and self.going[0] == name:
                self.going = None
            if name == "b" and self.lasso:
                return self._lassoed()
            if name == "b" and self.back_due:
                self.back_due = False
                return "back"
            return self._let_go(name)
        if self.zooming and name == "b":
            return self._lasso()
        if self.hold or self.zooming:
            return
        if self.marked and name in ("a", "b", "x"):
            if name == "a":                          # never mind
                self.marked = set()
            else:
                self._take(lift=name == "x")
            return
        if self.row == -1:
            if name == "a":
                self._top()
            return "back" if name == "b" else None
        if name in ("l1", "r1"):
            self._measure(1 if name == "r1" else -1)
            self.going = (name, time.time() + 0.35)
        else:
            box, new = self.box(), False
            if name == "a" and select:
                if box and box[1] > 1:
                    self.hold = {"b": "a", "row": self.row, "from": box, "to": [self.row] + box, "used": True, "new": False,
                                 "slots": [r["slot"] for r in rows], "cut": self._middle(box)}
                return
            if box is None:
                if name != "a" or not rows:
                    self.back_due = name == "b"
                    return
                r = rows[self.row]                   # a new box: the pattern it is on, as long as that lasts (or up to the next box)
                after = [s for s, _, _ in r["boxes"] if s > self.pos]
                box, new = [self.pos, r["lens"][r["cur"]], r["cur"]], True
                if after:
                    box[1] = min(box[1], min(after) - self.pos)
                self.song.edit("put", r["slot"], box[0], length=box[1], pat=box[2])
            self.hold = {"b": name, "row": self.row, "from": box, "to": [self.row] + box, "used": False, "new": new,
                         "slots": [r["slot"] for r in rows]}
        self.refresh()

    def let_go(self):
        """Off to another page: what is held is let go, a box being moved stays where it was."""
        self.hold, self.zooming, self.going, self.lasso, self.marked, self.back_due = None, False, None, None, set(), False

    # ---- several boxes at once

    def _lasso(self):
        if self.row >= 0 and self.rows:
            self.lasso, self.marked, self.y_used = [self.row, self.pos, self.row, self.pos], set(), True
            self._mark()

    def _mark(self):
        """The boxes the lasso touches."""
        r0, t0, r1, t1 = self.lasso
        rows = self.rows[min(r0, r1):max(r0, r1) + 1]
        left, right = min(t0, t1), max(t0, t1) + self._stride()
        self.marked = {(r["slot"], s) for r in rows for s, n, _ in r["boxes"] if s < right and s + n > left}

    def _stride(self):
        """What the lasso grows by: the grid, or as much of it as shows at this zoom."""
        step = self.step()
        while step * WIDE / self.span() < 12:
            step *= 2
        return step

    def _lassoed(self):
        """Let go: the cursor goes behind what was taken in, where a copy would go on."""
        self.lasso = None
        got = self._marked()
        if got:
            self.row, to = got[0][0], max(s + n for _, s, n, _ in got)
            here = covering(self.rows[self.row]["boxes"], to)
            self.pos = self.want = here[0] if here else to

    def _marked(self):
        """[(row, start, length, pattern)] of the marked boxes that are still there."""
        return [(i, s, n, p) for i, r in enumerate(self.rows) for s, n, p in r["boxes"] if (r["slot"], s) in self.marked]

    def _take(self, lift):
        got = self._marked()
        if got:
            row, at = got[0][0], min(s for _, s, _, _ in got)
            self.lifted = (max(s + n for _, s, n, _ in got) - at, [(i - row, s - at, n, p) for i, s, n, p in got])
            if lift:
                self.song.rearrange([(self.rows[i]["slot"], s) for i, s, _, _ in got], [])
        self.marked = set()
        self.refresh()

    def _drop(self):
        """Y: what was copied or lifted, from the cursor on, over whatever is there. The cursor goes behind it."""
        if self.lifted and self.row >= 0 and self.rows:
            long, boxes = self.lifted
            self.song.rearrange([], [(self.rows[self.row + i]["slot"], self.pos + s, n, p) for i, s, n, p in boxes
                                     if self.row + i < len(self.rows)])
            self.marked, self.looked = set(), None
            self.refresh()
            here = covering(self.rows[self.row]["boxes"], self.pos + long)
            self.pos = self.want = here[0] if here else self.pos + long

    def _middle(self, box):
        """Where a cut is offered first: the playhead when it is over the box, or the middle, on the grid when that is inside."""
        at, step = self.playing_at(), self.step()
        if at is None or not box[0] < at < box[0] + box[1]:
            at = box[0] + box[1] / 2
        to = int(round(at / step)) * step
        return to if box[0] < to < box[0] + box[1] else box[0] + box[1] // 2

    def tick(self):
        """L1 / R1 held: on by a measure again and again."""
        if self.going and self.row >= 0 and time.time() >= self.going[1]:
            self._measure(1 if self.going[0] == "r1" else -1)
            self.going = (self.going[0], time.time() + 0.09)

    def _let_go(self, name):
        h = self.hold
        if not h or h["b"] != name:
            return
        self.hold = None
        if "cut" in h:
            (start, length, pat), cut, slot = h["from"], h["cut"], h["slots"][h["row"]]
            self.song.rearrange([(slot, start)], [(slot, start, cut - start, pat), (slot, cut, start + length - cut, pat)])
        elif h["to"] != [h["row"]] + h["from"]:
            row, start, length, pat = h["to"]
            self.song.edit("set", h["slots"][h["row"]], h["from"][0], to_slot=h["slots"][row], to=start, length=length,
                           pat=pat)
        elif name == "a" and not h["used"] and not h["new"]:
            self.song.edit("take", h["slots"][h["row"]], h["from"][0])
        elif name == "b" and not h["used"]:
            return "back"
        self.refresh()

    def _zoom(self, small, big):
        """Right / up: closer. A little: the next of SPANS; a lot: half or twice as much. The playhead
        (when nothing plays: the cursor) comes to the middle."""
        k = SPANS.index(self.wide)
        if small:
            k -= small
        elif big:
            want = self.wide / 2 if big > 0 else self.wide * 2
            k = min(range(len(SPANS)), key=lambda i: abs(SPANS[i] - want))
        self.wide = SPANS[max(0, min(len(SPANS) - 1, k))]
        at = self.playing_at()
        at = self.pos if at is None else int(at)
        self.first = max(0, round((at - self.span() / 2) / TICKS) * TICKS)
        self.looked, self.chased = self.pos, True

    def _measure(self, way):
        """L1 / R1: a measure on or back, landing on a box's start rather than inside it."""
        boxes = self.rows[self.row]["boxes"] if self.row >= 0 and self.rows else []
        to = max(0, self.pos + way * MEASURE)
        here = covering(boxes, to)
        if here:
            to = here[0] if way < 0 or here[0] > self.pos else here[0] + here[1]
        self.pos = self.want = to

    def move(self, x, y, select=False, repeat=False):
        self.refresh()
        rows = self.rows
        if self.lasso:
            step = self._stride()
            row, at = self.lasso[2:]
            if x:
                at = (at // step + 1) * step if x > 0 else max(0, (at - 1) // step * step)
            self.row, self.pos = max(0, min(len(rows) - 1, row - y)), at
            self.lasso[2:] = [self.row, self.pos]
            self._mark()
            return
        if self.zooming:
            self.y_used = self.y_used or bool(x or y)
            self._zoom(x, 0 if repeat else y)
            return
        if select and not (self.hold and "cut" in self.hold):
            if y and not repeat:
                self.sound.grid = max(0, min(3, self.sound.grid + y))
            return
        step = self.step()

        def on(value, way):                          # the next grid line that way
            return (value // step + 1) * step if way > 0 else ((value - 1) // step) * step

        h = self.hold
        if h and "cut" in h:
            start, length = h["from"][:2]
            to = on(h["cut"], x) if x else h["cut"]
            h["cut"] = to if start < to < start + length else h["cut"]
            return
        if h:
            row, start, length, pat = h["to"]
            if h["b"] == "a":
                if x:
                    start = max(0, on(start, x))
                if y:
                    row = max(0, min(len(rows) - 1, row - y))
                self.row, self.pos, self.want = row, start, start
            elif h["b"] == "x" and x:
                length = max(on(start, 1) - start, on(start + length, x) - start)
                self.pos = min(self.pos, start + length - 1)
            elif h["b"] == "b" and y:
                pat = max(0, min(15, pat + y))
            h["to"], h["used"] = [row, start, length, pat], h["used"] or bool(x or y)
            return
        b = self.bounce
        if y:
            self.asking = False
            if y > 0 and self.row == 0:
                self.col = 0
            self.row = max(-1, min(len(rows) - 1, self.row - y))
            if self.row >= 0:
                here = covering(rows[self.row]["boxes"], self.want)
                self.pos = here[0] if here else self.want
        if x:
            if self.row == -1:
                last = 1 if self.asking or not b else 2
                self.col = max(0, min(last, self.col + x))
            else:
                self.pos = self.want = next_stop(rows[self.row]["boxes"], self.pos, x, step) if rows else 0

    def _top(self):
        """A on the buttons: SONG, LOOP, BOUNCE (which then asks: STEMS or TAPE; A on the filling bar stops it)."""
        b = self.bounce or {}
        if self.asking:
            do = "stems" if self.col == 0 else "tape"
            if do == "stems" or b.get("tape"):
                bounce.start(self.sound, do)
                self.asking, self.col = False, 2
        elif self.col == 0:
            self.song.toggle()
        elif self.col == 1:
            self.song.toggle_loop()
        elif b.get("done") is not None:
            bounce.cancel(self.sound)
        elif b.get("can"):
            self.asking, self.col = True, 0
            bounce.check_room(self.sound)
        self.refresh()

    # ------------------------------------------------------------ the picture

    def span(self):
        return int(MEASURE * self.wide)

    def follow(self):
        """The window goes to the cursor when that moves, and on with the playhead when that runs off the screen (or goes back to
        the start). Moved away from the playhead, it stays there until the playhead comes by."""
        span = self.span()
        if self.pos != self.looked:
            self.looked = self.pos
            self.chased = self.chased and self.first <= self.pos < self.first + span
            if self.pos < self.first:
                self.first = self.pos // MEASURE * MEASURE
            elif self.pos >= self.first + span:
                self.first = max(0, (self.pos - span + MEASURE) // MEASURE * MEASURE)
        if self.hold and self.hold["b"] == "x":      # a box being stretched: its end stays on the screen
            end = sum(self.hold["to"][1:3])
            if end > self.first + span:
                self.first = -((span - end) // MEASURE) * MEASURE
            elif end <= self.first:
                self.first = (end - 1) // MEASURE * MEASURE
        at = self.playing_at()
        if at is None:
            self.chased = True
            return
        there = self.first <= at < self.first + span
        if not there and self.chased and not self.hold:
            self.first, there = int(at) // MEASURE * MEASURE, True
        self.chased = there or (self.chased and bool(self.hold))

    def height(self):
        return min(76, 456 // max(1, len(self.rows)))

    def playing_at(self):
        """The tick the playhead is on (None: the song isn't playing)."""
        song, e = self.song, self.sound.e
        if not (e.playing and song.on and song.any_boxes()):
            return None
        epoch = time.monotonic() - e._heard_frame() / float(e.rate)
        if abs(epoch - self._epoch) > 0.03:          # (steady: the measured start wobbles a little)
            self._epoch = epoch
        at = max(0.0, (time.monotonic() - self._epoch) / (e.frames_per_beat() / TICKS / float(e.rate)))
        end = song.total()
        if song.loop:
            at %= end
        elif at >= end:
            return None
        return at

    def head(self):
        """Where the playhead is on screen (None: not playing, or not in this window)."""
        at = self.playing_at()
        if at is None or not self.first <= at < self.first + self.span():
            return None
        return int(X + (at - self.first) * WIDE / self.span())

    def state(self):
        """Everything the picture shows: it is drawn again only when this differs."""
        self.refresh()
        self.follow()
        key = (self.song.changed, self.song.on, self.song.loop, self.row, self.col, self.pos, self.first, self.wide, self.sound.grid,
               self.asking, repr(self.hold and (self.hold["to"], self.hold.get("cut"))), repr(self.lasso), tuple(sorted(self.marked)), bool(self.lifted), repr(self.bounce),
               repr([(r["slot"], r["name"], r["lens"]) for r in self.rows]))
        return key, self.head()

    def draw(self, screen, state):
        key, head = state
        if not self.still or self.still[0] != key:
            surface = pygame.Surface(screen.get_size())
            self.draw_still(surface)
            self.still = (key, surface)
        screen.blit(self.still[1], (0, 0))
        if head is not None and self.rows:
            pygame.draw.line(screen, WHITE, (head, TOP - 4), (head, TOP + len(self.rows) * self.height()), 3)

    def draw_still(self, screen):
        rows, song = self.rows, self.song
        screen.fill((0, 0, 0))
        draw.top_bar(screen, "SONG")

        def text(x, y, words, colour=INK, k=2.0, centre=False):
            draw.text(screen, x, y, words, colour, k, centre)

        b = self.bounce
        if self.asking:
            buttons = [("STEMS", False, True), ("TAPE", False, bool(b and b.get("tape")))]
        else:
            buttons = [("SONG ON" if song.on else "SONG OFF", song.on, True),
                       ("LOOP ON" if song.loop else "LOOP OFF", song.loop, True)]
            if b:
                buttons.append(("BOUNCE", False, b.get("can") or b.get("done") is not None))
        for i, (words, lit, ok) in enumerate(buttons):
            rect = pygame.Rect(12 + i * 190, 42, 178, 44)
            done = b.get("done") if b and words == "BOUNCE" else None
            pygame.draw.rect(screen, ON if lit else BEAT, rect, border_radius=2)
            if done is None:
                text(rect.centerx, rect.y + 14, words, (0, 0, 0) if lit else INK if ok else DIM, centre=True)
            else:                                    # bouncing: the button fills as the song goes by
                pygame.draw.rect(screen, INK, (rect.x, rect.y, max(8, int(rect.w * done)), rect.h), border_radius=2)
            if self.row == -1 and self.col == i:
                pygame.draw.rect(screen, WHITE, rect.inflate(10, 10), 5, border_radius=2)

        span, first, high, n = self.span(), self.first, self.height(), len(rows)
        px = WIDE / span
        at = lambda tick: int(X + (tick - first) * px)
        some = next(k for k in (1, 2, 4, 8) if k * MEASURE * px >= 50)       # (many measures: not every number)
        for m in range(first // MEASURE, -(-(first + span) // MEASURE)):
            x = at(m * MEASURE) + int(MEASURE * px) // 2
            if m % some == 0 and X + 8 <= x <= X + WIDE - 8:
                text(x, 102, str(m + 1), INK if m % 4 == 0 else GREY, centre=True)

        h = self.hold
        shown = [[list(box) for box in r["boxes"]] for r in rows]
        picked = None
        if h:                                        # the box being moved or resized, over what is there
            row, start, length, pat = h["to"]
            shown[h["row"]] = [box for box in shown[h["row"]] if box[0] != h["from"][0]]
            shown[row] = place(shown[row], start, length, pat)
            picked = (row, [start, length, pat])
        elif 0 <= self.row < n:
            picked = (self.row, self.box())

        for i, r in enumerate(rows):
            y = TOP + i * high
            text(12, y + high // 2 - 10, r["name"], (200, 200, 200) if shown[i] or i == self.row else LIGHT, 2.6)
            pygame.draw.rect(screen, LIGHT, (X + 2, y + 4, WIDE - 6, high - 10), 2, border_radius=2)
            screen.set_clip(pygame.Rect(X, y, WIDE, high))
            for start, length, pat in shown[i]:
                if start + length <= first or start >= first + span:
                    continue
                rect = pygame.Rect(at(start) + 2, y + 4, max(3, int(length * px) - 6), high - 10)
                pygame.draw.rect(screen, PATS[pat % 4], rect, border_radius=2)
                if (r["slot"], start) in self.marked:
                    pygame.draw.rect(screen, WHITE, rect, 6, border_radius=2)
                long = max(1, r["lens"][pat])
                for k in range(long, length, long):  # where the pattern starts over
                    pygame.draw.line(screen, (0, 0, 0), (at(start + k) - 1, rect.y), (at(start + k) - 1, rect.bottom), 4)
                words = "P%d" % (pat + 1)
                for k in (3, 2.0):
                    wide = draw.cw(screen, 0, 0, words, 0, 8, k, draw=False)
                    if wide + 12 <= rect.right - max(rect.x, X):
                        text(max(rect.x, X) + 8, rect.centery - int(4 * k), words,
                             INK if pat % 4 in (1, 3) else (0, 0, 0), k)
                        break
            screen.set_clip(None)
        for i in range(n):                           # ticks top and bottom: long for a measure, short for a beat
            y, tall = TOP + i * high + 4, high - 10
            every = self.step()                      # (the grid, as far as it can be told apart)
            while every * px < 6:
                every *= 2
            for t in range((first // every + 1) * every, first + span, every):
                x = at(t)
                long, c = ((min(18, tall // 3), (150, 150, 150)) if t % MEASURE == 0 else
                           (8, (100, 100, 100)) if t % TICKS == 0 else (4, (80, 80, 80)))
                pygame.draw.line(screen, c, (x, y + 2), (x, y + 2 + long), 2)
                pygame.draw.line(screen, c, (x, y + tall - 3 - long), (x, y + tall - 3), 2)

        if h and "cut" in h:                         # where it will be cut
            pygame.draw.line(screen, WHITE, (at(h["cut"]) - 1, TOP + h["row"] * high - 4), (at(h["cut"]) - 1, TOP + (h["row"] + 1) * high - 2), 5)
        if self.lasso:
            r0, t0, r1, t1 = self.lasso
            left, right = max(X, at(min(t0, t1))), min(X + WIDE, at(max(t0, t1) + self._stride()))
            top = TOP + min(r0, r1) * high - 2
            pygame.draw.rect(screen, WHITE, (left, top, max(4, right - left), (abs(r1 - r0) + 1) * high), 3)
            picked = None
        if picked:                                   # the white box: round the box, or one grid step of empty row
            row, box = picked
            start, length = (box[0], box[1]) if box else (self.pos, min([self.step()] + [b[0] - self.pos for b in shown[row] if b[0] > self.pos]))
            left, right = max(X, at(start)), min(X + WIDE, at(start + length))
            if right > left:                         # (it can be off the screen while the playhead is followed)
                rect = pygame.Rect(left + 2, TOP + row * high + 4, max(3, right - left - 6), high - 10)
                pygame.draw.rect(screen, WHITE, rect.inflate(10, 10), 5, border_radius=2)

        end = max([b[0] + b[1] for row in shown for b in row] + [first + span, self.pos + 1])     # the scroll bar
        pygame.draw.rect(screen, WHITE, (X, 604, 600, 16), 3, border_radius=1)
        x0, x1 = X + 6 + 588 * first // end, X + 6 + 588 * (first + span) // end
        for x in range(x0, x1, 72):
            pygame.draw.rect(screen, (150, 150, 150), (x, 609, min(62, x1 - x), 6))
        grid = "SELECT + UP / DOWN: GRID " + ("1/4", "1/8", "1/16", "1/32")[self.sound.grid]
        if self.marked:
            lines = ("B: COPY   X: LIFT   A: NEVER MIND",)
        else:
            lines = ("A: PUT / REMOVE   HOLD A + D-PAD: MOVE   SELECT + A: SPLICE" + ("   Y: DROP" if self.lifted else ""),
                     "HOLD X + L / R: LENGTH   HOLD B + UP / DOWN: PATTERN   " + grid,
                     "HOLD Y + D-PAD: ZOOM   HOLD Y + B + D-PAD: SELECT SEVERAL",
                     "L1 / R1: ONE MEASURE   UP PAST TOP: SONG, LOOP, BOUNCE")
        for k, words in enumerate(lines):
            text(12, 646 + k * 28, words, GREY if k == 3 else INK)
