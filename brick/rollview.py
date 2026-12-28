"""The Brick's piano roll, the viewer's side: draws the sequencer full screen and moves a cursor round it.
Across, a row is: - (shorter), its steps, + (longer). The cursor stays in the middle while the grid slides under
it, until the grid reaches an end."""
import sys
import os
import json
import time
import socket

import pygame

for _where in (("..", "pi-app"), ("..", "console", "pi-app")):     # (Console's own folder, on the Brick and in the repo)
    _p = os.path.join(os.path.dirname(os.path.abspath(__file__)), *_where)
    if os.path.isdir(_p) and _p not in sys.path:
        sys.path.append(_p)
import curves

STATE = "/tmp/console-seq.json"


def top_bar():
    """The strip's state as Console wrote it (b"" when there is none); the viewer redraws when it changes."""
    try:
        with open("/tmp/console-strip.json", "rb") as fh:
            return fh.read(20000)
    except OSError:
        return b""


BARH = 28                              # the room the strip of words takes at the top of a page


def draw_top_bar(screen):
    """Console's own stage bar, as it drew it (the 9 rows), three times the size across."""
    try:
        d = json.loads(top_bar() or b"null")
        bar = bytes.fromhex(d["rgb"]) if d else b""
    except (ValueError, KeyError, TypeError):
        bar = b""
    if len(bar) == 320 * 9 * 3:
        screen.blit(pygame.transform.scale(pygame.image.frombuffer(bar, (320, 9), "RGB"), (1024, 29)), (0, 0))


ROWS, COLS = 8, 12                      # what fits on the screen (the - and + count as columns)
LEFT, TOP, PITCH, CELL = 120, 34, 90, 84
SMALL = 12, 17, 30, 60, 56              # a synth's grid: rows, columns, top, pitch, cell (two thirds the size: more notes)
WHITE, DIM, ON, TAIL, BEAT, OFF, PILL, PLAY = ((255, 255, 255), (143, 166, 124), (168, 198, 144), (112, 140, 90),
                                               (52, 66, 31), (34, 43, 22), (232, 185, 35), (110, 130, 80))


BOX = 100                      # the cursor on the automation page's name box
LESS, MORE = 101, 102          # the cursor on a row's - or +: they stand together before step 1 and never scroll away


def step_right(pos, x, length):
    """Left / right along a row: - and +, then its steps."""
    where = [LESS, MORE] + list(range(1, length + 1))
    at = where.index(pos) if pos in where else length + 1
    return where[max(0, min(len(where) - 1, at + x))]


def fit(left, cols, pitch, cell):
    """The grid drawn a touch narrower: - and + in the first place, then cols steps and the end mark.
    (pitch, cell, the mark's width)"""
    mark, gap = cell // 4, pitch - cell
    pitch = (1022 - left - mark) // (cols + 1)
    return pitch, pitch - gap, mark


def end_mark(screen, x, y, mark, cell):
    """The thin yellow bar where a row ends."""
    pygame.draw.rect(screen, PILL, (x - 1, y, mark - 4, cell), border_radius=(mark - 4) // 2)


def ends(screen, font, x, y, cell, here, high=None):
    """A row's - and +, half a step wide each (here: LESS or MORE when the cursor is on one). high: a row lower than a step is wide."""
    half = (cell - 6) // 2
    for n, (which, sign) in enumerate(((LESS, "-"), (MORE, "+"))):
        box = pygame.Rect(x + n * (half + 6), y, half, high or cell)
        pygame.draw.rect(screen, PILL, box, border_radius=half // 3)
        img = font.render(sign, True, (0, 0, 0))
        screen.blit(img, img.get_rect(center=box.center))
        if here == which:
            pygame.draw.rect(screen, WHITE, box.inflate(10, 10), 5, border_radius=half // 3 + 4)


ALT = "outline"                # the sequencer's rows: every other one in a teal shade ("outline", "fill" or "both")


HEAD_COLOURS = [(240, 196, 40), (70, 190, 200), (225, 90, 120), (130, 200, 90)]      # the playheads
MODES = ["PIANO ROLL", "PLAYHEADS"]
# the picked playhead's other settings, down the right side, under three tabs
TABS = ["PLAY", "NOTE", "ECHO"]
PANEL = [["chance", "offset", "invert"], ["pitch", "oct", "stack", "level", "gate"], ["repeats", "gap", "fade", "ec", "er"]]
DRUM_PANEL = [["chance", "offset", "invert"], ["pitch", "move", "level"], ["repeats", "gap", "fade", "ec", "er"]]
PANEL_WORDS = {"move": "DRUM", "offset": "START", "level": "VELOCITY", "oct": "OCTAVE", "gap": "SPACING", "ec": "CURVE", "er": "CYCLE"}
COL_NUMBER, COL_BOX, COL_WAY, COL_SPEED, COL_C1, COL_R1, COL_C2, COL_R2 = range(8)
COL_KEYS = {COL_WAY: "way", COL_SPEED: "speed", COL_C1: "c1", COL_R1: "r1", COL_C2: "c2", COL_R2: "r2"}
# where each column of a playhead's row stands: (left, wide, title)
COLUMNS = [(40, 90, ""), (150, 100, "BOX"), (260, 90, "WAY"), (360, 100, "SPEED"), (478, 96, "CURVE 1"), (580, 66, "CYCLE"),
           (668, 96, "CURVE 2"), (770, 66, "CYCLE")]
# the curve picker: the four families slow-fast order as Fugue lists them, then off and the others
PICKER = [[1 + family * curves.STRENGTHS + i for i in range(curves.STRENGTHS)] for family in range(curves.FAMILIES)]
PICKER.append([curves.OFF] + list(range(curves.FIRST_SPECIAL, curves.COUNT)))


def pick_move(shape, x, y):
    """The d-pad in the picker (up is y = 1): the shape next door."""
    row = next(r for r, line in enumerate(PICKER) if shape in line)
    col = PICKER[row].index(shape)
    if y:
        to = max(0, min(len(PICKER) - 1, row - y))
        if to != row:                                        # (rows of different lengths: the one underneath)
            col = int(round(col * (len(PICKER[to]) - 1) / (len(PICKER[row]) - 1)))
        row = to
    col = max(0, min(len(PICKER[row]) - 1, col + x))
    return PICKER[row][col]


class Roll:
    zone, head, col, item, pick, tab = "grid", 0, 1, 0, 0, 0        # where the cursor is: grid, heads, panel, top, menu, warn
                                                             # (item -1: on the panel's tabs)
    last = None                                              # (row, step) last worked on: where the grid goes back to
    view = (0, 10)                                           # (with playheads: the rows on screen, first and how many)
    still = still_key = geometry = text = None
    lead = 0.04                                              # seconds a playhead is drawn ahead: the drawing and the screen

    def heads(self):
        return self.s.get("heads")

    def panel(self):
        return (PANEL if self.s["kind"] == "synth" else DRUM_PANEL)[self.tab]

    def picking(self):
        """The curve the picker is open for while A is held ("c1", "c2", "ec"), else None."""
        if self.hold_a is None:
            return None
        key = COL_KEYS.get(self.col) if self.zone == "heads" else self.panel()[self.item] if self.zone == "panel" else None
        return key if key in ("c1", "c2", "ec") else None

    def home_row(self):
        """The row to show while the cursor is off the grid: the one last worked on, else the middle of the notes."""
        rows = self.s["rows"]
        if self.last is not None:
            return max(0, min(len(rows) - 1, self.last[0]))
        used = [i for i, r in enumerate(rows) if r["notes"]]
        if used:
            return used[len(used) // 2]
        return next((i for i, r in enumerate(rows) if r["id"] == self.s["home"]), 0)

    def to_grid(self):
        self.hold_a = self.hold_x = None          # (something held off the grid, a box or a setting, is let go)
        self.zone = "grid"
        self.row = self.home_row()
        if self.last is not None:
            self.pos = self.last[1]

    def to_top(self):
        """X tapped: to the playheads, or to the mode box on a piano roll."""
        self.hold_a = self.hold_b = self.hold_x = None
        if self.zone == "grid":
            self.last = (self.row, self.pos)         # (another tap comes back to this note)
        self.zone = "heads" if self.heads() else "top"

    def head_send(self, what, to, undo=True):
        self.send("head", n=self.head, what=what, to=to, undo=undo)

    def box_rows(self, h):
        """The first and last row (of the notes) a playhead's box covers."""
        rows = self.s["rows"]
        inside = [i for i, r in enumerate(rows) if h["low"] <= r["id"] <= h["high"]]
        return (inside[0], inside[-1]) if inside else (0, len(rows) - 1)

    def box_change(self, x, y):
        """A held: the box moves. X held: its bottom right corner does (down: taller, right: wider).
        X and Y held: its top left corner does (down and right: smaller)."""
        held, moving = (self.hold_a, True) if self.hold_a is not None else (self.hold_x, False)
        h, rows, length = self.heads()[self.head], self.s["rows"], self.s["length"]
        if "c0" not in held:
            first, last = self.box_rows(h)
            held.update(c0=h["start"], cn=h["size"], r0=first, rn=last - first + 1)
        if y and held["rn"] >= len(rows) > self.view[1]:    # a box as tall as every note first shrinks to what is on screen
            held["r0"], held["rn"] = self.view[0], min(self.view[1], len(rows))
        elif not moving and self.y_held[0]:            # the top left corner: the other one stays where it is
            self.y_held[1] = True                      # (so letting Y go does not zoom)
            end, bottom = held["c0"] + held["cn"], held["r0"] + held["rn"]
            held["c0"] = max(0, min(end - 1, held["c0"] + x))
            held["r0"] = max(0, min(bottom - 1, held["r0"] - y))
            held["cn"], held["rn"] = end - held["c0"], bottom - held["r0"]
        elif moving:
            held["c0"] = max(0, min(length - held["cn"], held["c0"] + x))
            held["r0"] = max(0, min(len(rows) - held["rn"], held["r0"] - y))
        else:
            held["cn"] = max(1, min(length - held["c0"], held["cn"] + x))
            held["rn"] = max(1, min(len(rows) - held["r0"], held["rn"] - y))
        r0, r1 = held["r0"], held["r0"] + held["rn"] - 1
        ids = [rows[i]["id"] for i in (r0, r1)]
        for i, edge in ((r0, 0), (r1, len(rows) - 1)):   # (a box on the first or last row stays open that way, for new notes)
            if i == edge:
                ids.append((127 if rows[0]["id"] > rows[-1]["id"] else 0) if edge == 0 else
                           (0 if rows[0]["id"] > rows[-1]["id"] else 127))
        self.head_send("span", [held["c0"], held["c0"] + held["cn"]], undo=not held.get("saved"))
        self.head_send("rows", [min(ids), max(ids)], undo=False)
        held["saved"] = True
        held["edge"] = r0 if (not moving and self.y_held[0]) else r1 if (y < 0) else r0 if (y > 0 and moving) else r1      # (the row to keep on screen)

    def value_change(self, what, x, y):
        held = self.hold_a
        h = self.heads()[self.head]
        d = y or x                                     # up or right: more
        key = what
        now = held.get(key, h[key])
        if key in ("c1", "c2", "ec"):                  # a curve: the d-pad goes round the picker
            to = pick_move(now, x, y)
        else:
            step = 10 if key in ("chance", "fade", "level") else 1
            lo, hi = {"chance": (0, 100), "fade": (0, 90), "offset": (0, h["size"] - 1), "r1": (0, 5), "r2": (0, 5), "er": (0, 5),
                      "way": (0, 3), "speed": (0, 10), "pitch": (-14, 14), "move": (-15, 15), "invert": (0, 1), "oct": (-3, 3),
                      "stack": (1, 4), "level": (10, 200), "gate": (0, 7), "repeats": (0, 8), "gap": (1, 16)}[key]
            to = max(lo, min(hi, now + step * d))
        if to != now:
            held[key] = to
            self.head_send(key, to, undo=not held.get("saved"))
            held["saved"] = True

    def zone_move(self, x, y):
        """The d-pad while the cursor is off the grid (up is y = 1)."""
        hs = self.heads()
        if not (x or y):
            return
        if self.zone == "heads":
            if self.col == COL_BOX and (self.hold_a is not None or self.hold_x is not None):
                self.box_change(x, y)
            elif self.hold_a is not None:
                if self.col != COL_NUMBER:
                    self.value_change(COL_KEYS[self.col], x, y)
            elif x > 0 and self.col == COL_R2:
                self.zone = "panel"
            elif x:
                self.col = max(COL_NUMBER, min(COL_R2, self.col + x))
            elif y > 0 and self.head == 0:
                self.zone = "top"
            elif y:
                self.head = max(0, min(len(hs) - 1, self.head - y))
        elif self.zone == "panel":
            if self.hold_a is not None:
                if self.item >= 0:
                    self.value_change(self.panel()[self.item], x, y)
            elif x and self.item < 0:                        # on the tabs: left / right
                if x < 0 and self.tab == 0:
                    self.zone, self.col = "heads", COL_R2
                else:
                    self.tab = max(0, min(len(TABS) - 1, self.tab + x))
            elif x < 0:
                self.zone, self.col = "heads", COL_R2
            elif y > 0 and self.item < 0:
                self.zone = "top"
            elif y:
                self.item = max(-1, min(len(self.panel()) - 1, self.item - y))
        elif self.zone == "top":
            if y < 0:
                if hs:
                    self.zone = "heads"
                else:
                    self.to_grid()
                    self.row = 0
        elif self.zone == "menu":
            if y:
                self.pick = max(0, min(len(MODES) - 1, self.pick - y))

    def zone_button(self, which, down):
        """A, B or X while the cursor is off the grid."""
        hs = self.heads()
        if which == "a":
            if not down:
                self.hold_a = None
                return
            if self.zone == "heads":
                if self.col == COL_NUMBER:
                    self.head_send("on", 0 if hs[self.head]["on"] else 1)
                else:
                    self.hold_a = {}
            elif self.zone == "panel":
                if self.item >= 0:
                    self.hold_a = {}
            elif self.zone == "top":
                self.zone, self.pick = "menu", 1 if hs else 0
            elif self.zone == "menu":
                if self.pick == (1 if hs else 0):
                    self.zone = "top"
                elif any(r["notes"] for r in self.s["rows"]):
                    self.zone = "warn"
                else:
                    self.switch()
            elif self.zone == "warn":
                self.switch()
        elif which == "x":
            self.hold_x = {} if down and self.zone == "heads" and self.col == COL_BOX else None
        elif which == "b" and down:
            if self.zone in ("menu", "warn"):
                self.zone = "top"
            else:
                self.to_grid()

    def switch(self):
        self.send("seqmode", heads=self.pick == 1)
        self.last = None
        self.zone = "top"

    def __init__(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.s = None                   # what Console last wrote
        self.row = self.pos = 0         # pos 1-64: the steps; LESS / MORE: the row's - and +
        self.key = self.pattern = self.on_id = None
        self.fonts = None
        self.hold_a = self.hold_b = self.hold_x = None     # the note a held A, B or X is working on
        self.y_held = [False, False]                       # Y held, and whether B / X was used with it (Y alone: the zoom)
        self.zoom = False               # Y: the rows half as high, twice as many on the screen
        self.last_vel = {}              # per slot: the velocity last set with B + up / down (new notes start there)

    def read(self):
        """True while the sequencer is the page up."""
        try:
            with open("/tmp/console-wide") as fh:        # only while Console says the sequencer is up: a file
                if fh.read() != "seq":                   # left over from the last run is not shown
                    raise ValueError
            with open(STATE) as fh:
                text = fh.read()
            if text != self.text or self.s is None:       # (read often while playing: parsed only when it changes)
                self.s = json.loads(text)
                self.text = text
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
            self.zone, self.last = "grid", None
        if self.zone in ("heads", "panel") and not self.s.get("heads"):
            self.zone = "top"
        self.row = max(0, min(len(self.s["rows"]) - 1, self.row))
        if self.s["rows"]:
            self.on_id = self.s["rows"][self.row]["id"]
        return bool(self.s["rows"])

    def at(self):
        """Where the cursor shows: a shorter row stops it at its last step."""
        return self.pos if self.pos >= LESS else max(1, min(self.pos, self.s["rows"][self.row]["len"]))

    def send(self, op, **more):
        r = self.s["rows"][self.row]
        msg = dict(more, op=op, id=r["id"], kind=self.s["kind"])
        self.sock.sendto(json.dumps(msg).encode(), ("127.0.0.1", 17902))

    def move(self, x, y):
        """The d-pad (up is y = 1). True if the row changed."""
        if self.zone != "grid":
            self.zone_move(x, y)
            return False
        if y > 0 and self.row == 0 and not (self.hold_a or self.hold_b or self.hold_x):
            self.zone = "top"                       # up past the top note: the mode box
            return False
        if self.hold_a:                             # A held: the note goes where the d-pad goes
            return self.carry(x, y)
        if self.hold_x:                             # X held: left / right makes the note shorter / longer, up / down its ratchet
            if x:
                self.stretch(x)
            if y:
                h = self.hold_x
                h["ratchet"] = max(1, min(8, h["ratchet"] + y))
                self.edit(h, "ratchet", h["ratchet"])
            return False
        if self.hold_b:                             # B held: up / down velocity, left / right chance
            self.shape(x, y)
            return False
        if x:
            self.pos = step_right(self.at(), x, self.s["rows"][self.row]["len"])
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
        return {"text": n[3] if len(n) > 3 else "", "row": self.row, "to_row": self.row, "to": start, "id": r["id"], "start": start, "len": n[0], "vel": n[1] or 127, "chance": n[2], "ratchet": n[4] if len(n) > 4 else 1,
                "wander": n[5] if len(n) > 5 else 0,
                "most": min(later + [r["len"]]) - start, "used": False}

    def step_copy(self, paste=False):
        """Y held + B: copy the step under the cursor; + X: paste it here."""
        pos = self.at()
        if pos < LESS:
            self.send("steppaste" if paste else "stepcopy", step=pos - 1)

    def a_down(self, every):
        """A: on - or +, the row one shorter or longer (every: the rows never changed by hand, 16 steps). On an empty step, a note.
        On a note: held with left / right it changes length; let go without that and the note comes off."""
        r = self.s["rows"][self.row]
        pos = self.at()
        self.last = (self.row, self.pos)
        if pos >= LESS:
            self.send("len", d=(16 if every else 1) * (1 if pos == MORE else -1), all=every)
        else:
            found = self.note_here()
            if found:
                self.hold_a = dict(self.held(*found), take_off=True)
            else:
                vel = self.last_vel.get(self.s["slot"], 127)
                self.send("toggle", step=pos - 1)
                if vel != 127:
                    self.send("vel", step=pos - 1, to=vel)      # (a new note starts at the velocity last set in this slot)
                self.hold_a = dict(self.held(pos - 1, [1, vel, 0, "100%"]), take_off=False)

    def a_up(self):
        h, self.hold_a = self.hold_a, None
        if not h:
            return
        rows = self.s["rows"]
        row = rows[h["to_row"]]
        if (row["id"], h["to"]) != (h["id"], h["start"]):     # dropped somewhere else
            self.sock.sendto(json.dumps({"op": "move", "kind": self.s["kind"], "id": row["id"], "step": h["to"],
                                         "from_id": h["id"], "from": h["start"]}).encode(), ("127.0.0.1", 17902))
        elif h["take_off"] and not h["used"]:
            self.send("toggle", step=h["start"])

    def carry(self, x, y):
        """Moves the held note (it is put down when A is let go). True if it changed row."""
        h = self.hold_a
        if not (x or y):
            return False
        before = h["to_row"]
        h["to_row"] = max(0, min(len(self.s["rows"]) - 1, h["to_row"] - y))
        h["to"] = max(0, min(self.s["rows"][h["to_row"]]["len"] - 1, h["to"] + x))
        h["used"] = True
        self.row, self.pos = h["to_row"], h["to"] + 1
        return before != h["to_row"]

    def x_down(self):
        found = self.note_here()
        if found:
            self.hold_x = self.held(*found)

    def stretch(self, x):
        h = self.hold_x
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
            self.last_vel[self.s["slot"]] = h["vel"]
        if x:
            h["chance"] = max(0, min(19, h["chance"] + x))
            self.edit(h, "chance", h["chance"])

    def wander(self, d):
        """B held on a synth's note, L1 / R1: how far it may land from itself, in scale steps, each time it plays."""
        h = self.hold_b
        if h and self.s["kind"] == "synth":
            h["wander"] = max(0, min(7, h["wander"] + d))
            self.edit(h, "wander", h["wander"])

    def edit(self, h, op, to):
        self.send(op, step=h["start"], to=to, undo=not h.get("saved"))
        h["saved"] = h["used"] = True

    def shown_notes(self, n_row, r):
        """A row's notes as the screen shows them: a note being carried where it will land, one being stretched at its
        new length (before Console has said so, so the line and the cursor move together)."""
        on = {int(s): v for s, v in r["notes"].items()}
        x = self.hold_x
        if x and "row" in x and n_row == x["row"] and x["start"] in on:    # (no row: it is the box being held)
            on[x["start"]] = [x["len"]] + on[x["start"]][1:]
        h = self.hold_a if self.zone == "grid" else None
        if h:
            if n_row == h["row"]:
                on.pop(h["start"], None)
            if n_row == h["to_row"]:
                size = min(h["len"], r["len"] - h["to"])
                for s, v in list(on.items()):            # as it will be once dropped
                    if s < h["to"] < s + v[0]:
                        on[s] = [h["to"] - s] + v[1:]
                    elif h["to"] <= s < h["to"] + size:
                        del on[s]
                on[h["to"]] = [size, h["vel"], h["chance"], h.get("text", ""), h.get("ratchet", 1), h.get("wander", 0)]
        return on

    def playhead_steps(self):
        """The step each playhead is on right now (-1: off or stopped), worked out here from Console's clock."""
        hs, c = self.heads() if self.s else None, self.s.get("clock") if self.s else None
        if not hs:
            return ()
        if not c:
            return (-1,) * len(hs)
        since = max(0.0, time.monotonic() + self.lead - c["epoch"]) * c["rate"]
        out = []
        for h in hs:
            k = curves.head_k(h, since / (c["fpb"] / (c["spb"] * h["mult"])), h["size"])
            out.append(curves.head_step(h, k, self.s["length"])[0] if h["on"] else -1)
        return tuple(out)

    def draw(self, screen):
        if self.fonts is None:
            self.fonts = [pygame.font.Font(None, s) for s in (28, 30, 72, 22, 48, 34)]
        if self.heads():
            self.draw_heads(screen)
            return
        synth = self.s["kind"] == "synth"
        ROWS_, COLS_, TOP_, PITCH_, CELL_ = SMALL if synth else (ROWS, COLS, TOP, PITCH, CELL)
        zone = self.zone
        extra = 0
        TOP_ += BARH + extra                          # (Console's strip of words, INSTR SONG MIX TAPE ..., is along the top)
        small, name, big, tiny, mid, flat = self.fonts
        if synth:
            big = mid
        rows = self.s["rows"]
        pos = self.at()
        long = max(r["len"] for r in rows)
        cols = COLS_ - 1                        # (the first place is for - and +)
        PITCH_, CELL_, mark = fit(LEFT, cols, PITCH_, CELL_)
        low = self.zoom                         # Y: the boxes half as high, so twice as many rows fit
        ROWS_ = ROWS_ * 2 if low else ROWS_
        VP, CH = (PITCH_ // 2, CELL_ // 2) if low else (PITCH_, CELL_)      # a row's pitch and a box's height
        GAP = 36 if zone == "grid" else 0       # the black space under the cursor's row, for the note's values
        limit = 656
        ROWS_ = max(1, min(ROWS_, (limit - GAP - TOP_) // VP))
        rad, line = (6, 3) if low else (12, 4)
        if low:
            big = flat
        first_x = LEFT + PITCH_                 # where the steps begin
        here_step = rows[self.row]["len"] if pos >= LESS else pos
        off = max(0, min(here_step - cols // 2, long - cols))
        at_row = self.row if zone == "grid" else self.home_row()
        top = max(0, min(at_row - (ROWS_ // 2 - 1), len(rows) - ROWS_))
        screen.fill((0, 0, 0))
        draw_top_bar(screen)

        def text(font, words, colour, centre=None, left=None):
            img = font.render(words, True, colour)
            if left and img.get_width() > LEFT - 14:          # (a long drum name: squeezed to fit beside the grid)
                img = pygame.transform.smoothscale(img, (LEFT - 14, img.get_height()))
            screen.blit(img, img.get_rect(center=centre) if centre else img.get_rect(midleft=left))

        def drum_name(label, colour, mid):
            """A drum's name in Console's font, as big as the strip's; a long one on two lines (the zoomed-out rows: one line, smaller)."""
            avail, label = LEFT - 14, str(label).upper()
            f = _font(8)
            cap = lambda k: (f.cap_h if f else 7) * k
            if low:
                k = 2
                while len(label) > 1 and cw(screen, 0, 0, label, 0, 8, k, draw=False) > avail:
                    label = label[:-1]                                  # (too long for one line: cut short, not tiny)
                cw(screen, 8, mid - cap(k) // 2, label, colour, 8, k)
                return
            lines = [label]
            if cw(screen, 0, 0, label, 0, 8, 3, draw=False) > avail and " " in label:
                gaps = [i for i, ch in enumerate(label) if ch == " "]
                cut = min(gaps, key=lambda i: abs(i - len(label) / 2))
                lines = [label[:cut], label[cut + 1:]]
            k = 3
            while k > 1 and max(cw(screen, 0, 0, t, 0, 8, k, draw=False) for t in lines) > avail:
                k -= 1
            gap = 4 * k // 3
            top = mid - (len(lines) * cap(k) + (len(lines) - 1) * gap) // 2
            for t in lines:
                cw(screen, 8, top, t, colour, 8, k)
                top += cap(k) + gap

        which, queued = "P%d" % (self.s["pattern"] + 1), self.s["queued"]
        if queued is not None and queued != self.s["pattern"]:       # (playing: the next one starts when this ends)
            which += " > %d" % (queued + 1)
        text(name, which, PILL, left=(8, 16 + BARH + extra))
        for c in range(cols):
            p = off + c + 1
            if p <= long:
                text(small, str(p), WHITE if p % 4 == 1 else (150, 150, 150), (first_x + c * PITCH_ + CELL_ // 2, 16 + BARH + extra))
        for n_row, r in enumerate(rows[top:top + ROWS_]):
            y = TOP_ + n_row * VP + (GAP if top + n_row > self.row else 0)       # (the rows under the cursor's row move down)
            here = top + n_row == self.row and zone == "grid"
            drum_name(r["name"], WHITE if here else (150, 150, 150), y + CH // 2)
            on = self.shown_notes(top + n_row, r)
            tails = {s + i: v for s, v in on.items() for i in range(1, v[0])}
            ends(screen, big, LEFT, y, CELL_, pos if here else None, CH)
            if 0 <= r["len"] - off <= cols:
                end_mark(screen, first_x + (r["len"] - off) * PITCH_, y, mark, CH)
            for c in range(cols):
                p = off + c + 1
                box = pygame.Rect(first_x + c * PITCH_, y, CELL_, CH)
                if p <= r["len"]:
                    step = p - 1
                    if low:                         # zoomed out: the empty boxes are dark grey fills (all those white outlines were jarring);
                        pygame.draw.rect(screen, (38, 38, 38), box, border_radius=rad)       # only the step playing keeps a white outline
                        if step == r["at"]:
                            pygame.draw.rect(screen, WHITE, box, 2, border_radius=rad)
                    else:
                        odd = (top + n_row) % 2                                 # every other row a different shade, so a move up or down shows
                        if odd and ALT in ("fill", "both"):
                            pygame.draw.rect(screen, (14, 34, 40), box, border_radius=rad)
                        edge = (95, 170, 180) if odd and ALT in ("outline", "both") else (150, 150, 150)
                        pygame.draw.rect(screen, WHITE if step == r["at"] else edge, box, 2, border_radius=rad)
                    n = on.get(step) or tails.get(step)
                    if n:                           # an outline, filled from the bottom as far as the velocity
                        colour = ((205, 205, 205) if step in on else (140, 140, 140)) if low else WHITE if step in on else (190, 190, 190)   # (zoomed out: a little dimmer, so the cursor's white box still shows)
                        high = max(4 if low else 8, round(CH * (n[1] or 127) / 127))
                        screen.set_clip(pygame.Rect(box.x, box.bottom - high, CELL_, high))
                        pygame.draw.rect(screen, colour, box, border_radius=rad)
                        screen.set_clip(None)
                        pygame.draw.rect(screen, colour, box, line, border_radius=rad)
                        if step == r["at"]:
                            pygame.draw.rect(screen, (0, 0, 0), box.inflate(-CELL_ // 4, -CH // 4), 3 if low else 5, border_radius=4 if low else 8)
                        marks = [n[3]] if step in on and n[2] else []
                        if step in on and len(n) > 5 and n[5]:
                            marks.append("\u00b1%d" % n[5])
                        if marks:                                    # the chance (only when it isn't 100%) and the random range, small
                            if low:                                  # (zoomed out: a smaller font, to fit the half-height box)
                                if getattr(self, "micro", None) is None:
                                    self.micro = pygame.font.Font(None, 19)
                                font = self.micro
                            else:
                                font = tiny if synth else small
                            if len(marks) > 1 and (low or CH < 2 * font.get_linesize() - 4):
                                marks = [" ".join(marks)] if font.size(" ".join(marks))[0] <= CELL_ else marks[-1:]
                            apart = font.get_linesize() - 4
                            for i, word in enumerate(marks):
                                img = font.render(word, True, colour)     # in the note's colour where it isn't filled
                                tag = img.get_rect(center=(box.centerx, box.centery + int((i - (len(marks) - 1) / 2) * apart)))
                                screen.blit(img, tag)
                                screen.set_clip(pygame.Rect(box.x, box.bottom - high, CELL_, high))
                                screen.blit(font.render(word, True, (0, 0, 0)), tag)
                                screen.set_clip(None)
                if here and p == pos:
                    pygame.draw.rect(screen, WHITE, box.inflate(*((8, 8) if synth or low else (12, 12))), 4 if low else 5 if synth else 6, border_radius=8 if low else 14 if synth else 18)
        self.draw_modebox(screen)
        wide = COLS_ * PITCH_ - (PITCH_ - CELL_)                       # the thin bar: the whole row, and the part on screen
        each = wide / long
        bar = TOP_ + min(ROWS_, len(rows)) * VP + GAP + 14
        found = self.note_here() if zone == "grid" else None                  # the cursor's note: its values in the space under its row
        if found and top <= self.row < top + ROWS_:
            n = found[1]
            line = "VELOCITY: %d   CHANCE: %s   RATCHET: %d" % (n[1] or 127, n[3] if len(n) > 3 else "100%", n[4] if len(n) > 4 else 1)
            if synth and len(n) > 5 and n[5]:
                line += "   RANDOM: +/-%d" % n[5]
            _bitmap(screen, LEFT, TOP_ + (self.row - top + 1) * VP + (GAP - 14) // 2 - 2, line, (150, 150, 150), 2)
        for p in range(long):
            pygame.draw.rect(screen, (150, 150, 150) if p < rows[self.row]["len"] else (45, 45, 45),
                             (LEFT + int(p * each), bar + 6, max(1, int(each) - 6), 6))
        first, last = off + 1, min(long, off + cols)
        pygame.draw.rect(screen, WHITE, (LEFT + int((first - 1) * each) - 6, bar, int((last - first + 1) * each) + 6, 18), 4, border_radius=6)
        for k, line in enumerate(("A: STEP ON / OFF   HOLD A + D-PAD: MOVE   HOLD X + " + ("L / R: LENGTH, U / D: RATCHET" if synth else "UP / DOWN: RATCHET"),
                                  ("HOLD B + U/D: VELOCITY  L/R: CHANCE  L1/R1: RANDOM  SELECT + L3/R3: UNDO / REDO" if synth else
                                  "HOLD B + UP / DOWN: VELOCITY  HOLD B + L / R: CHANCE  SELECT + L3 / R3: UNDO / REDO"),
                                  "SELECT + LEFT / RIGHT: PATTERN  UP: COPY  A ON - / +: 16 STEPS  Y: ZOOM  START: PLAY")):
            if zone in ("top", "menu"):
                line = ("A: OPEN", "B: BACK TO THE NOTES", "")[k]
            _bitmap(screen, 12, 692 + k * 24, line, (255, 255, 255) if k < 2 else (150, 150, 150), 2)
        self.draw_menus(screen)

    def draw_modebox(self, screen):
        here = self.zone == "top"
        box = pygame.Rect(852, 1, 166, 27)          # (small, at the right end of the strip of words)
        screen.fill((0, 0, 0), box)
        if here:
            pygame.draw.rect(screen, MENU_WHITE, box)
        else:
            pygame.draw.rect(screen, MENU_WHITE, box, 2)
        ink = (0, 0, 0) if here else MENU_WHITE
        cw(screen, box.x + 9, box.y + 6, MODES[1 if self.heads() else 0], ink, 8, 2)
        pygame.draw.polygon(screen, ink, [(box.right - 20, box.y + 10), (box.right - 8, box.y + 10), (box.right - 14, box.y + 18)])

    def draw_menus(self, screen):
        if self.zone == "menu":
            box = pygame.Rect(718, 30, 300, 112)
            screen.fill((0, 0, 0), box)
            pygame.draw.rect(screen, (110, 110, 110), box, 2)
            for k, word in enumerate(MODES):
                row = pygame.Rect(box.x + 6, box.y + 6 + k * 52, box.w - 12, 48)
                if k == self.pick:
                    pygame.draw.rect(screen, MENU_WHITE, row)
                cw(screen, row.x + 10, row.y + 13, word, (0, 0, 0) if k == self.pick else MENU_WHITE, 8, 3)
        if self.zone == "warn":
            box = pygame.Rect(312, 230, 400, 250)
            screen.fill((0, 0, 0), box)
            pygame.draw.rect(screen, MENU_WHITE, box, 4)
            for y, word, colour in ((262, "SEQUENCE WILL", MENU_WHITE), (298, "BE ERASED. OK?", MENU_WHITE),
                                    (376, "A: OK", MENU_WHITE), (426, "B: NEVER MIND", (150, 150, 150))):
                wide = cw(screen, 0, 0, word, 0, 8, 3, draw=False)
                cw(screen, 512 - wide // 2, y, word, colour, 8, 3)

    def draw_heads(self, screen):
        """The playheads screen: everything that stands still is drawn once and kept; while playing only the top strip
        and the playhead lines are drawn afresh, so they keep up with the sound."""
        key = (self.text, self.row, self.pos, self.zone, self.head, self.col, self.item, self.tab, self.pick, self.zoom,
               repr(self.hold_a), repr(self.hold_b), repr(self.hold_x), self.y_held[0])
        fresh = key != self.still_key
        began = time.monotonic()
        if fresh:
            if self.still is None:
                self.still = pygame.Surface(screen.get_size()).convert()
            self.draw_still(self.still)
            self.still_key = key
        screen.blit(self.still, (0, 0))
        draw_top_bar(screen)
        self.draw_modebox(screen)
        which, queued = "P%d" % (self.s["pattern"] + 1), self.s["queued"]
        if queued is not None and queued != self.s["pattern"]:
            which += " > %d" % (queued + 1)
        wide = cw(screen, 0, 0, which, 0, 8, 2, draw=False)
        cw(screen, 840 - wide, 8, which, PILL, 8, 2)
        X, W, off, shown, areas = self.geometry
        if not self.picking():
            steps = self.playhead_steps()
            for i, area in areas.items():
                c = steps[i] - off
                if steps[i] >= 0 and 0 <= c < shown:
                    x = X + c * W + (W - 4) // 2
                    pygame.draw.line(screen, HEAD_COLOURS[i], (x, area.y), (x, area.bottom - 1), 4)
        self.draw_menus(screen)
        if not fresh:                                    # (how long a playhead's move takes to draw: it looks that far ahead)
            self.lead += (min(0.08, time.monotonic() - began + 0.02) - self.lead) * 0.2

    def holding_hint(self, zone):
        if zone == "heads" and self.col == COL_BOX:
            if self.hold_x is not None and self.y_held[0]:
                return ("D-PAD: MOVE THE TOP / LEFT", "LET GO OF Y: BOTTOM / RIGHT")
            if self.hold_x is not None:
                return ("D-PAD: MOVE THE BOTTOM / RIGHT", "ALSO HOLD Y: TOP / LEFT")
            if self.hold_a is not None:
                return ("D-PAD: MOVE THE BOX", "")
        if zone == "grid":
            if self.hold_x is not None:
                return ("L / R: LENGTH   U / D: RATCHET" if self.s["kind"] == "synth" else "UP / DOWN: RATCHET", "")
            if self.hold_b is not None:
                return ("U / D: VELOCITY   L / R: CHANCE" + ("   L1 / R1: RANDOM" if self.s["kind"] == "synth" else ""), "")
            if self.hold_a is not None:
                return ("D-PAD: MOVE THE NOTE", "")
        return None

    def draw_still(self, screen):
        """With playheads, everything on one screen: the notes and each playhead's box, a row per playhead under them
        (number, box, way, speed, curve), and the picked one's other settings down the right."""
        hs, rows, zone, length = self.heads(), self.s["rows"], self.zone, self.s["length"]
        tiny = self.fonts[3]                                      # (for a note's chance)
        self.head = max(0, min(len(hs) - 1, self.head))
        screen.fill((0, 0, 0))

        def words(x, y, text, colour, k=2.0, right=False, centre=False, most=None):
            text = str(text)
            while most and len(text) > 1 and cw(screen, 0, 0, text, 0, 8, k, draw=False) > most:
                text = text[:-1]
            wide = cw(screen, 0, 0, text, 0, 8, k, draw=False)
            cw(screen, x - wide if right else x - wide // 2 if centre else x, y, text, colour, 8, k)

        found = self.note_here() if zone == "grid" else None
        if found:                                                        # the cursor's note
            n = found[1]
            for k, line in enumerate(("VEL: %d" % (n[1] or 127), "CHANCE: %s" % (n[3] if len(n) > 3 else "100%"),
                                      "RATCHET: %d" % (n[4] if len(n) > 4 else 1))):
                words(852, 504 + k * 30, line, (200, 200, 200), 1.7)          # (the empty corner beside the curves)

        # ---- the notes: 16 steps, ten rows (Y: twenty, half as high)
        COLS_, TOP_Y = 16, 38
        X = 52 if self.s["kind"] == "synth" else 76      # (just room for the names: C#4, or a drum's)
        W = (684 - X) // COLS_
        VP = 19 if self.zoom else 38
        if len(rows) * VP < 418:                                 # a few drums: taller rows, down to the playheads
            VP = 418 // len(rows)
        CH = VP - (3 if self.zoom else 4)
        count = min(len(rows), 418 // VP)
        h = hs[self.head]
        if zone == "grid":
            keep = self.row
        else:
            held = self.hold_a if self.hold_a is not None else self.hold_x
            keep = held.get("edge") if held else None
        first = self.view[0]
        if keep is None:                                                 # off the grid: show the picked box
            r0, r1 = self.box_rows(h)
            keep = None if r1 - r0 + 1 > count else (r0 + r1) // 2
            first = max(0, min(len(rows) - count, (self.home_row() if keep is None else keep) - count // 2))
        elif zone == "grid":
            first = max(0, min(len(rows) - count, keep - count // 2))
        else:
            first = max(0, min(len(rows) - count, min(max(first, keep - count + 1), keep)))
        self.view = (first, count)
        step = self.at() - 1 if self.pos < LESS else 0
        off = max(0, min(step - COLS_ // 2, length - COLS_))
        shown = min(COLS_, length - off)
        for i in range(count):
            r, y = rows[first + i], TOP_Y + i * VP
            here = zone == "grid" and first + i == self.row
            on_ends = here and self.pos >= LESS                          # its - and + take the name's place,
            if on_ends:                                                  # only while the cursor is on them
                for k, (pos, sign) in enumerate(((LESS, "-"), (MORE, "+"))):
                    pill = pygame.Rect(X - 46 + k * 22, y, 18, CH)
                    pygame.draw.rect(screen, PILL, pill, border_radius=5)
                    _bitmap(screen, pill.x + 4, pill.centery - 7, sign, (0, 0, 0), 2)
                    if self.pos == pos:
                        pygame.draw.rect(screen, MENU_WHITE, pill.inflate(6, 6), 3, border_radius=7)
            if not on_ends and (VP >= 30 or i % 2 == 0 or here):     # (low rows: every other name)
                words(6, y + max(0, CH // 2 - 7), r["name"].upper(), WHITE if here else (150, 150, 150), 2, most=X - 12)
            for c in range(shown):
                pygame.draw.rect(screen, (120, 120, 120) if (off + c) % 4 == 0 else (60, 60, 60),
                                 (X + c * W, y, W - 4, CH), 2, border_radius=4 if self.zoom else 6)
            on = self.shown_notes(first + i, r)                # as the piano roll draws them: the step a note starts on
            tails = {s + j: v for s, v in on.items() for j in range(1, v[0])}     # white, the rest of it grey,
            for c in range(shown):                                                # filled as far as its velocity
                n = on.get(off + c) or tails.get(off + c)
                if not n:
                    continue
                start = off + c in on
                colour = ((205, 205, 205) if start else (140, 140, 140)) if self.zoom else WHITE if start else (190, 190, 190)
                box, rad = pygame.Rect(X + c * W, y, W - 4, CH), 4 if self.zoom else 6
                high = max(4 if self.zoom else 8, round(CH * (n[1] or 127) / 127))
                screen.set_clip(pygame.Rect(box.x, box.bottom - high, box.w, high))
                pygame.draw.rect(screen, colour, box, border_radius=rad)
                screen.set_clip(None)
                pygame.draw.rect(screen, colour, box, 3, border_radius=rad)
                if start and n[2] and CH >= 24:                   # (a chance under 100%, small)
                    img = tiny.render(n[3], True, colour)
                    tag = img.get_rect(center=box.center)
                    screen.blit(img, tag)
                    screen.set_clip(pygame.Rect(box.x, box.bottom - high, box.w, high))
                    screen.blit(tiny.render(n[3], True, (0, 0, 0)), tag)
                    screen.set_clip(None)

        # ---- the boxes (and where each playhead's line goes: draw_heads draws those)
        areas = {}
        self.geometry = (X, W, off, shown, areas)
        for i, ph in enumerate(hs):
            if not (ph["on"] or (i == self.head and zone != "grid")):
                continue
            r0, r1 = self.box_rows(ph)
            r0, r1 = max(r0, first), min(r1, first + count - 1)
            a, b = max(ph["start"], off), min(ph["start"] + ph["size"], off + shown)
            if r1 < r0 or b <= a:
                continue
            inset = i * 3
            area = pygame.Rect(X + (a - off) * W - 5 + inset, TOP_Y + (r0 - first) * VP - 5 + inset,
                               (b - a) * W + 6 - 2 * inset, (r1 - r0 + 1) * VP + 6 - 2 * inset)
            thick = 6 if i == self.head and zone != "grid" else 3
            pygame.draw.rect(screen, HEAD_COLOURS[i], area, thick, border_radius=8)
            if ph["on"]:
                areas[i] = area
        if zone == "grid":
            if self.pos < LESS and first <= self.row < first + count:
                c = self.at() - 1 - off
                if 0 <= c < shown:
                    cell = pygame.Rect(X + c * W, TOP_Y + (self.row - first) * VP, W - 4, CH)
                    pygame.draw.rect(screen, (0, 0, 0), cell.inflate(2, 2), 3, border_radius=6)
                    pygame.draw.rect(screen, WHITE, cell.inflate(10, 10), 4, border_radius=9)

        # ---- a row for each playhead
        used = [i for i, r in enumerate(rows) if r["notes"]]             # (their little pictures: the rows in use)
        for ph in hs:
            r0, r1 = self.box_rows(ph)
            if r1 - r0 + 1 < len(rows):
                used += [r0, r1]
        low_row, high_row = (min(used), max(used)) if used and len(rows) > count else (0, len(rows) - 1)

        def curve(rect, shape, colour, wide=2, parts=36):
            pygame.draw.lines(screen, colour, False, [(rect.x + j * rect.w / parts,
                              rect.bottom - max(0.0, min(1.2, curves.value(shape, j / parts))) * rect.h) for j in range(parts + 1)], wide)

        def cycle(ph, c, r):
            return (str(curves.CYCLES[ph[r]]) if curves.CYCLES[ph[r]] else "BOX") if ph[c] else "-"

        for x, wide, title in COLUMNS[1:]:
            words(x + wide // 2, 470, title, (130, 130, 130), 2 if wide > 80 else 1.6, centre=True)
        for i, ph in enumerate(hs):
            y, colour = 490 + i * 54, HEAD_COLOURS[i]
            here_row = zone == "heads" and self.head == i
            ink = MENU_WHITE if ph["on"] else (90, 90, 90)
            for col, (x, wide, _title) in enumerate(COLUMNS):
                box = pygame.Rect(x, y, wide, 46)
                sel = here_row and self.col == col
                if col == COL_NUMBER:
                    pygame.draw.rect(screen, colour, box, 0 if ph["on"] else 3)
                    words(box.centerx, y + 12, str(i + 1), (0, 0, 0) if ph["on"] else colour, 3, centre=True)
                    if sel:
                        pygame.draw.rect(screen, MENU_WHITE, box.inflate(10, 10), 3)
                    continue
                pygame.draw.rect(screen, MENU_WHITE if sel else (100, 100, 100), box, 4 if sel else 2)
                if col == COL_BOX:                                       # a small picture of the box in the whole pattern
                    mini = pygame.Rect(box.x + 16, y + 7, 68, 32)
                    pygame.draw.rect(screen, (60, 60, 60), mini, 1)
                    r0, r1 = self.box_rows(ph)
                    r0, r1 = max(r0, low_row), min(r1, high_row)
                    tall = high_row - low_row + 1
                    part = pygame.Rect(mini.x + ph["start"] * mini.w // length, mini.y + (r0 - low_row) * mini.h // tall,
                                       max(3, ph["size"] * mini.w // length), max(3, (r1 - r0 + 1) * mini.h // tall))
                    pygame.draw.rect(screen, colour if ph["on"] else (90, 90, 90), part)
                elif col == COL_WAY:
                    words(box.centerx, y + 12, ph["way_text"], ink, 3, centre=True)
                elif col == COL_SPEED:
                    words(box.centerx, y + 12, ph["speed_text"], ink, 3, centre=True)
                elif col in (COL_C1, COL_C2):
                    curve(box.inflate(-28, -18), ph[COL_KEYS[col]], ink)
                else:
                    words(box.centerx, y + 12, cycle(ph, "c1", "r1") if col == COL_R1 else cycle(ph, "c2", "r2"), ink, 3, centre=True)

        # ---- the picked playhead's other settings, under their tabs
        screen.fill(HEAD_COLOURS[self.head], (690, 34, 316, 4))
        for k, title in enumerate(TABS):
            box = pygame.Rect(690 + k * 107, 42, 102, 36)
            if k == self.tab:
                pygame.draw.rect(screen, MENU_WHITE, box)
            else:
                pygame.draw.rect(screen, (100, 100, 100), box, 2)
            if zone == "panel" and self.item < 0 and k == self.tab:
                pygame.draw.rect(screen, MENU_WHITE, box.inflate(8, 8), 3)
            words(box.centerx, box.y + 10, title, (0, 0, 0) if k == self.tab else MENU_WHITE, 2, centre=True)
        for i, what in enumerate(self.panel()):
            box = pygame.Rect(690, 88 + i * 45, 316, 41)
            sel = zone == "panel" and self.item == i
            pygame.draw.rect(screen, MENU_WHITE if sel else (100, 100, 100), box, 4 if sel else 2)
            words(box.x + 14, box.y + 13, PANEL_WORDS.get(what, what.upper()), (140, 140, 140), 2)
            if what == "ec":
                curve(pygame.Rect(box.right - 90, box.y + 9, 76, 23), h["ec"], MENU_WHITE)
                continue
            if what in ("pitch", "move", "oct", "offset"):
                value = "%+d" % h[what] if h[what] else "0"
            elif what in ("chance", "fade", "level"):
                value = "%d%%" % h[what]
            elif what == "invert":
                value = "ON" if h["invert"] else "OFF"
            elif what == "gate":
                value = h["gate_text"]
            elif what == "er":
                value = cycle(h, "ec", "er").replace("BOX", "ALL")
            else:
                value = str(h[what])
            words(box.right - 14, box.y + 10, value, MENU_WHITE, 3, right=True)

        picking = self.picking()
        if picking:                                              # A held on a curve: every shape, over the notes
            colour = HEAD_COLOURS[self.head]
            screen.fill((0, 0, 0), (0, 31, 682, 432))
            pygame.draw.rect(screen, colour, (8, 34, 668, 426), 3)
            now = self.hold_a.get(picking, h[picking])
            for r, line in enumerate(PICKER):
                for c, shape in enumerate(line):
                    last = r == len(PICKER) - 1
                    cell = pygame.Rect(20 + c * 93, 290, 88, 52) if last else pygame.Rect(20 + c * 59, 46 + r * 59, 55, 55)
                    on = shape == now
                    pygame.draw.rect(screen, MENU_WHITE if on else (70, 70, 70), cell, 0 if on else 2)
                    ink = (0, 0, 0) if on else MENU_WHITE
                    if shape == curves.OFF:
                        words(cell.centerx, cell.y + 16, "OFF", ink, 2.5, centre=True)
                    else:
                        curve(cell.inflate(-20, -22), shape, ink, 3 if on else 2)
            curve(pygame.Rect(150, 372, 390, 68), now, MENU_WHITE, 4, 72)

        col_hint = {COL_NUMBER: "A: ON / OFF", COL_BOX: "HOLD A: MOVE THE BOX   HOLD X: SIZE",
                    COL_C1: "HOLD A + D-PAD: PICK A CURVE", COL_C2: "HOLD A + D-PAD: PICK A CURVE"}
        hint = {"grid": ("A: STEP ON / OFF   HOLD A + D-PAD: MOVE   HOLD X: LENGTH / RATCHET   X: PLAYHEADS",
                         "HOLD B: VEL / CHANCE  Y: ZOOM  SELECT + L/R: PATTERN  UP: COPY  L3/R3: UNDO"),
                "heads": ("B / X: BACK TO THE NOTES", col_hint.get(self.col, "HOLD A + D-PAD: CHANGE")),
                "panel": ("B / X: BACK TO THE NOTES", "LEFT / RIGHT: PLAY, NOTE, ECHO" if self.item < 0 else "HOLD A + D-PAD: CHANGE"),
                }.get(zone, ("A: OPEN", "B: BACK TO THE NOTES"))
        held = self.holding_hint(zone)                   # something held: the lines say what the d-pad does now
        if held:
            hint = held[::-1] if zone in ("heads", "panel") else held
        for k, line in enumerate(hint[::-1] if zone in ("heads", "panel") else hint):
            _bitmap(screen, 12, 716 + k * 26, line, (255, 255, 255) if k == 0 else (150, 150, 150), 2)


class Auto:
    """The automation page: one setting at a time as a tall graph (steps across, value up), points on steps joined by a line.
    The steps between two points are on the line (automation plays it, see autom.py). Left of step 1 is the - and + (the
    setting's own length) and, before them, the name box: A on it opens the list of every setting; picking one shows its graph (and makes it,
    if it was not there yet)."""
    GX0, GY0, GW, GH = 40, 130 + BARH, 944, 470 - BARH
    SHOWN = 16

    def __init__(self, roll):
        self.sock, self.s, self.text, self.fonts = roll.sock, None, "", None
        self.row, self.pos, self.key = 0, 1, None          # pos: BOX (the name box) or a step from 1
        self.hold = None                 # (not used now: kept so viewer.py's resets stay)
        self.pick = None                 # the list's cursor while it is up
        self.sure = None                 # the setting Y was pressed on once
        self.level = 0.5                 # the crosshair's height (0 low .. 1 high), kept where there is no point
        self.turned = 0.0                # when a point was last moved (one undo step for a run)
        self.want = None                 # a setting just added: the cursor goes to it

    def read(self):
        try:
            with open("/tmp/console-wide") as fh:
                if fh.read() != "auto":
                    raise ValueError
            with open("/tmp/console-auto.json") as fh:
                self.text = fh.read()
            self.s = json.loads(self.text)
        except (OSError, ValueError):
            self.s = None
            return False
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
        msg = dict(more, op=op, id=id_, kind=self.s["kind"], page="auto")
        self.sock.sendto(json.dumps(msg).encode(), ("127.0.0.1", 17902))

    def drum(self, way):
        self.sock.sendto(json.dumps({"op": "drum", "d": way}).encode(), ("127.0.0.1", 17902))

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

    def draw(self, screen):
        if self.fonts is None:
            self.fonts = [Silk(s) for s in (28, 30, 56, 36)]
        small, name, big, mid = self.fonts
        s, rows = self.s, self.s["rows"]
        screen.fill((0, 0, 0))
        draw_top_bar(screen)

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


class Env:
    """The envelope page (drawn by Console, see envpage.py): left / right picks a setting, up / down changes it."""

    def __init__(self, roll):
        self.sock, self.s, self.text, self.pick = roll.sock, None, "", 0

    def read(self):
        try:
            with open("/tmp/console-wide") as fh:
                if fh.read() not in ("sound", "presets"):
                    raise ValueError
            with open("/tmp/console-env.json") as fh:
                self.text = fh.read()
            self.s = json.loads(self.text)
        except (OSError, ValueError):
            self.s = None
            return False
        self.pick = max(0, min(len(self.s["params"]) - 1, self.pick))
        return True

    def move(self, x, y):
        params = self.s["params"]
        if not params:
            return
        if x:
            self.pick = (self.pick + x) % len(params)
        if y:
            msg = {"op": "env", "param": params[self.pick], "d": y}
            self.sock.sendto(json.dumps(msg).encode(), ("127.0.0.1", 17902))


_pxf = {}
_cwcache = {}


_fontpath = []


def _where():
    """Where Console's font file is: beside the Brick's files first (the update puts it there), then the usual places; only if it is in
    none of them, a search through Console's whole folder (slow: tens of thousands of files, once)."""
    if _fontpath:
        return _fontpath[0]
    here = os.path.dirname(os.path.abspath(__file__))
    for path in (os.environ.get("CONSOLE_FONT", ""), os.path.join(here, "Silkscreen-Regular.ttf"),
                 os.path.join(here, "..", "mpcui", "fonts", "Silkscreen-Regular.ttf")):
        if path and os.path.exists(path):
            _fontpath.append(path)
            return path
    for root in (os.environ.get("CONSOLE_HOME", ""), os.path.join(here, "..")):
        for d, _dirs, files in os.walk(root) if root else ():
            if "Silkscreen-Regular.ttf" in files:
                _fontpath.append(os.path.join(d, "Silkscreen-Regular.ttf"))
                return _fontpath[0]
    _fontpath.append(None)
    return None


def _font(px):
    """Console's own pixel font (Silkscreen), at px pixels: found next to Console's files; None if it can't be."""
    if px in _pxf:
        return _pxf[px]
    f = None
    try:
        from PIL import ImageFont
        path = _where()
        if path:
            f = ImageFont.truetype(path, px)
            box = f.getbbox("H")
            f.cap_pad, f.cap_h = box[1], box[3] - box[1]
    except Exception:                                  # noqa: BLE001
        f = None
    _pxf[px] = f
    return f


def cw(screen, x, top, text, colour, px=8, k=2.0, track=0, draw=True):
    """Text in Console's own font (what its pages use), px pixels high before it is scaled k times; the top of its capitals at `top`.
    Returns how wide it is. (draw=False: only the width.)"""
    text = str(text).upper()
    f = _font(px)
    if f is None:                                      # (no font to be found: the plain letters)
        size = max(1, round(px * k / 16))
        if draw:
            _bitmap(screen, x, top, text, colour, size)
        return len(text) * 6 * size
    w = int(sum(f.getlength(c) + track for c in text) - track + 0.5) if text else 0
    if not draw or not text:
        return int(w * k)
    key = (text, colour, px, k, track)
    img = _cwcache.get(key)
    if img is None:
        if len(_cwcache) > 600:
            _cwcache.clear()
        import numpy as np
        from PIL import Image, ImageDraw
        im = Image.new("L", (w + 4, f.size + 6), 0)
        dr = ImageDraw.Draw(im)
        dr.fontmode = "1"
        xx = 0.0
        for ch in text:
            dr.text((int(round(xx)), 0), ch, font=f, fill=255)
            xx += f.getlength(ch) + track
        a = np.asarray(im, np.uint8)[f.cap_pad:f.cap_pad + f.cap_h + 2]
        small = pygame.Surface((a.shape[1], a.shape[0]), pygame.SRCALPHA)
        small.fill(colour + (0,))
        pygame.surfarray.pixels_alpha(small)[:] = a.T
        img = _cwcache[key] = pygame.transform.scale(small, (int(a.shape[1] * k), int(a.shape[0] * k)))
    screen.blit(img, (x, top))
    return int(w * k)


_cached = {}


def words(screen, x, y, text, colour, s=4):
    """_words, drawn once into a little picture and then only copied (drawing the letters dot by dot each time was slow)."""
    key = (str(text), colour, s)
    img = _cached.get(key)
    if img is None:
        if len(_cached) > 800:
            _cached.clear()
        img = pygame.Surface((max(1, len(key[0]) * 6 * s), 7 * s), pygame.SRCALPHA)
        _words(img, 0, 0, key[0], colour, s)
        _cached[key] = img
    screen.blit(img, (x, y))


_bands = [None]


def bands():
    """Console's two green bands (the lighter outside, the darker inside), where they sit on its other pages: 320 x 240
    as soundpage.bands() draws them, three and a bit times as big."""
    if _bands[0] is None:
        import numpy as np
        yy, xx = np.mgrid[0:240, 0:320]
        yy, xx = yy + 0.5, xx + 0.5
        img = np.zeros((240, 320, 3), np.uint8)
        for y, xend, r, colour in ((72.4, 248.6, 59.5, (0x4C, 0x66, 0x2F)), (85.4, 248.7, 46.4, (0x3B, 0x4D, 0x22))):
            cy = y + r
            d = np.sqrt((xx - xend) ** 2 + (yy - cy) ** 2)
            m = (abs(yy - y) <= 5.25) & (xx <= xend)
            m |= (abs(d - r) <= 5.25) & (xx >= xend) & (yy <= cy)
            m |= (abs(xx - (xend + r)) <= 5.25) & (yy >= cy)
            img[m] = colour
        _bands[0] = pygame.transform.scale(pygame.image.frombuffer(img.tobytes(), (320, 240), "RGB"), (1024, 768))
    return _bands[0]


class Settings:
    """The sound page as one list (soundlist.py writes it): every setting of the instrument, small, six to a row, in groups. The one
    picked is drawn big. Left / right picks along the row and on into the next one, X and Y jump to the next / the row before, up / down change it."""
    PER, X0, CW, RH, TOP, BOTTOM, HEAD = 6, 32, 146, 72, 318, 704, 26     # (below the green bands, and left of their upright part)
    HINTS = ("LEFT / RIGHT: PICK A SETTING   UP / DOWN: CHANGE IT", "X: NEXT ROW   Y: ROW BEFORE   L1 / R1: PAGES")

    def __init__(self, roll):
        self.sock, self.s, self.text, self.rows = roll.sock, None, "", []
        self.row = self.col = self.scroll = 0
        self.inst = lambda: {}                                         # (viewer.py: the instrument's boxes)
        self.drums = self.voice = 0
        self.fresh = True

    def read(self):
        try:
            with open("/tmp/console-wide") as fh:
                if fh.read() != "sound":
                    raise ValueError
            with open("/tmp/console-sound.json") as fh:
                text = fh.read()
            if text != self.text:
                self.text = text
                self.s = json.loads(text)
                self._layout()
        except (OSError, ValueError):
            self.s, self.text = None, ""
            self.fresh = True
            return False
        inst = self.inst()
        self.drums = 0 if inst.get("synth") else min(16, int(inst.get("lanes") or 0))        # a drum instrument: its boxes along the top
        self.voice = int(inst.get("lane") or 0)
        if self.fresh:                                                 # the page has just come up: the drum boxes are picked
            self.fresh = False
            if self.drums:
                self.row = -1
        if not self.drums and self.row < 0:
            self.row = 0
        return bool(self.rows)

    def top(self):
        return self.TOP

    def under(self, screen):
        pass

    def _layout(self):
        self.rows, y = [], 0
        for g, group in enumerate(self.s["groups"]):
            y += self.HEAD
            n = len(group["items"])
            for k in range(0, n, self.PER):
                self.rows.append({"g": g, "from": k, "n": min(self.PER, n - k), "y": y})
                y += self.RH
        self.total = y
        self.row = max(-1 if self.drums else 0, min(len(self.rows) - 1, self.row))

    def at(self):
        """The setting under the cursor: [setting, name, value]."""
        r = self.rows[self.row]
        return self.s["groups"][r["g"]]["items"][r["from"] + min(self.col, r["n"] - 1)]

    def move(self, x, y, times=1):
        """The d-pad: left / right along the row, up / down changes the setting (times: how many clicks)."""
        if not self.rows:
            return False
        if self.row < 0:                                               # on the drum boxes: left / right pick the drum
            if x:
                self.sock.sendto(json.dumps({"op": "drum", "d": x}).encode(),
                                 ("127.0.0.1", 17902))
            return False
        r = self.rows[self.row]
        if x:                                                 # along the row, on into the next one at its end (and round)
            at = min(self.col, r["n"] - 1) + x
            if 0 <= at < r["n"]:
                self.col = at
            else:
                self.row = (self.row + x) % len(self.rows)
                self.col = 0 if x > 0 else self.rows[self.row]["n"] - 1
        if y:
            for _ in range(times):
                self.sock.sendto(json.dumps({"op": "setting", "param": self.at()[0], "d": y}).encode(), ("127.0.0.1", 17902))
            return True
        return False

    def jump(self, way):
        """X: the next row, Y: the row before (round to the drum boxes, when the instrument has them, and the first row)."""
        if self.rows:
            low = -1 if self.drums else 0
            self.row = low + (self.row - low + way) % (len(self.rows) - low)
            if self.row >= 0:
                self.col = min(self.col, self.rows[self.row]["n"] - 1)

    def draw(self, screen):
        screen.blit(bands(), (0, 0))
        draw_top_bar(screen)
        self.under(screen)
        top = self.top()
        rows, view = self.rows, self.BOTTOM - top
        if not rows:
            return
        sel = rows[max(0, self.row)]["y"]
        if self.row < 0:
            self.scroll = 0
        elif sel - 30 < self.scroll:                                    # (the picked row stays on screen, with its group's heading and room for the big one)
            self.scroll = max(0, sel - 30 - self.HEAD)
        elif sel + self.RH + 30 > self.scroll + view:
            self.scroll = sel + self.RH + 30 - view
        self.scroll = max(0, min(max(0, self.total - view), self.scroll))
        shown = None
        for n, r in enumerate(rows):
            y = top + r["y"] - self.scroll
            if y < top - 2 or y + self.RH - 8 > self.BOTTOM:                  # (only the rows that fit whole)
                continue
            if r["from"] == 0:
                cw(screen, self.X0, y - 20, self.s["groups"][r["g"]]["name"][:40], (110, 110, 110), 8, 2)
            for c in range(r["n"]):
                _p, name, value = self.s["groups"][r["g"]]["items"][r["from"] + c]
                if not (name or value) or value == "-":                          # (an empty place: nothing drawn)
                    continue
                x = self.X0 + c * self.CW
                pygame.draw.rect(screen, (0, 0, 0), (x, y, self.CW - 8, self.RH - 8), border_radius=8)
                pygame.draw.rect(screen, (120, 120, 120), (x, y, self.CW - 8, self.RH - 8), 2, border_radius=8)
                while len(name) > 1 and cw(screen, 0, 0, name, 0, 8, 2, draw=False) > self.CW - 28:
                    name = name[:-1]
                cw(screen, x + 10, y + 9, name, (150, 150, 150), 8, 2)
                vp, vk = next(((p_, k_) for p_, k_ in ((16, 2), (8, 3), (8, 2)) if cw(screen, 0, 0, value, 0, p_, k_, draw=False) <= self.CW - 28), (8, 2))
                cw(screen, x + 10, y + 32 + (6 if vp == 8 else 0), value, (255, 255, 255), vp, vk)
            if n == self.row:
                shown = (r, y)
        title = self.s["title"][:30]
        px, tr = next(((p_, t_) for p_, t_ in ((48, -6), (32, -4), (24, -3), (16, -2)) if cw(screen, 0, 0, title, 0, p_, 3.2, t_, draw=False) <= 980), (16, -2))
        cap = (_font(px).cap_h if _font(px) else 7) * 3.2
        cw(screen, self.X0, int((29 + 150) // 2 - cap / 2), title, (255, 255, 255), px, 3.2, tr)
        if self.drums:                                                         # the drums along the top: the picked one filled
            for i in range(self.drums):
                box = pygame.Rect(self.X0 + i * 60, 156, 54, 40)
                here = i == self.voice
                pygame.draw.rect(screen, MENU_WHITE if here else (0, 0, 0), box, border_radius=6)
                pygame.draw.rect(screen, (120, 120, 120), box, 2, border_radius=6)
                label = str(i + 1)
                lw = cw(screen, 0, 0, label, 0, 8, 2.4, draw=False)
                cw(screen, box.centerx - lw // 2, box.centery - 9, label, (0, 0, 0) if here else (150, 150, 150), 8, 2.4)
                if here and self.row < 0:
                    pygame.draw.rect(screen, (255, 255, 255), box.inflate(10, 10), 4, border_radius=9)
        for k, line in enumerate(self.HINTS):
            words(screen, 12, 718 + k * 24, line, (255, 255, 255) if k == 0 else (150, 150, 150), 2)
        if shown:                                                              # the picked one: big, over its neighbours
            r, y = shown
            _p, name, value = self.at()
            if not (name or value) or value == "-":
                shown = None
        if shown:
            width, height = 200, 92
            x = max(8, min(1016 - width, self.X0 + min(self.col, r["n"] - 1) * self.CW + (self.CW - 8) // 2 - width // 2))
            y0 = y + (self.RH - 8) // 2 - height // 2
            pygame.draw.rect(screen, MENU_WHITE, (x, y0, width, height), border_radius=12)
            cw(screen, x + 12, y0 + 13, name[:15], (0, 0, 0), 8, 2)
            for k in (4, 3, 2):
                if cw(screen, 0, 0, value, 0, 16, k, draw=False) <= width - 24:
                    break
            cw(screen, x + 12, y0 + 40, value, (0, 0, 0), 16, k)
        if self.total > view:                                                  # where the window is, a thin bar at the edge
            bar = top + int(view * self.scroll / self.total)
            screen.fill((90, 90, 90), (1018, bar, 4, max(12, int(view * view / self.total))))


class EnvView(Settings):
    """The envelope page: the instrument's name, the shape (attack, decay, sustain, release) drawn big, and its four settings in
    boxes like the sound list's. Console writes the settings (envpage.py); left / right and up / down are Env's."""
    PER = 4
    TOP, BOTTOM = 596, 704
    HINTS = ("LEFT / RIGHT: PICK A SETTING   UP / DOWN: CHANGE IT", "SELECT + LEFT / RIGHT: NEXT DRUM   L1 / R1: PAGES")

    def __init__(self, roll, pick):
        Settings.__init__(self, roll)
        self.pick = pick
        self.fr = {}

    def read(self):
        try:
            with open("/tmp/console-wide") as fh:
                if fh.read() not in ("sound", "presets"):
                    raise ValueError
            with open("/tmp/console-env.json") as fh:
                text = fh.read()
            data = json.loads(text)
            if not data or not data.get("items"):
                raise ValueError
        except (OSError, ValueError):
            self.s, self.text, self.rows = None, "", []
            self.fresh = True
            return False
        if text != self.text:
            self.text = text
            self.fr = {l: f for l, _n, _v, f in data["items"]}
            self.s = {"title": data["title"], "groups": [{"name": "", "items": [[l, n, v] for l, n, v, _f in data["items"]]}]}
            self._layout()
        inst = self.inst()
        self.drums = 0 if inst.get("synth") else min(16, int(inst.get("lanes") or 0))
        self.voice = int(inst.get("lane") or 0)
        if self.fresh:                                                 # the page has just come up: the drum boxes are picked
            self.fresh = False
            self.row = -1 if self.drums else 0
        self.row = self.row if self.drums and self.row < 0 else 0
        self.col = max(0, min(len(data["items"]) - 1, int(self.pick())))
        return bool(self.rows)

    def move(self, x, y, times=1):
        return False

    def under(self, screen):
        a, dec, s, r = (self.fr.get(k) for k in "ADSR")
        level = s if s is not None else 0.0 if dec is not None else 1.0
        peak = 1.0 if dec is not None or a is not None else level
        x0 = 10.0
        x1 = x0 + 3 + 70 * (a or 0.0)
        x2 = x1 + (3 + 70 * dec if dec is not None else 0)
        x3 = x2 + (45 if level > 0 else 0)
        x4 = x3 + 3 + 65 * (r or 0.0)
        left, right, floor, high = 40, 925, 565, 230
        sx = (right - left) / (280.0 - x0)
        pts = [(left + (x - x0) * sx, floor - v * high) for x, v in ((x0, 0), (x1, peak), (x2, level), (x3, level), (x4, 0))]
        pts.append((right, floor))
        pygame.draw.lines(screen, ON, False, pts, 8)
        for pt in pts[:-1]:
            pygame.draw.circle(screen, ON, (int(pt[0]), int(pt[1])), 4)


class Make:
    """The instrument boxes: eight, four across and two down, each with its number and name, its picture and MUTE; the picked one in a
    double frame. The brown and yellow bars down the sides are Console's for its colour pages."""
    OX, BW, GAP, H = 24, 60, 8, 100                       # (Console's own sizes, 320 x 240)

    def __init__(self, roll):
        self.s, self.text = None, ""
        self.pics = {}

    def read(self):
        try:
            with open("/tmp/console-wide") as fh:
                if fh.read() != "make":
                    raise ValueError
            with open("/tmp/console-make.json") as fh:
                self.text = fh.read()
            self.s = json.loads(self.text)
            if not self.s:
                raise ValueError
        except (OSError, ValueError):
            self.s, self.text = None, ""
            return False
        return True

    def _pic(self, b64):
        if b64 not in self.pics:
            import base64
            raw = base64.b64decode(b64)
            small = pygame.image.frombuffer(bytes(v for g in raw for v in (g, g, g)), (58, 80), "RGB")
            self.pics[b64] = small
        return self.pics[b64]

    def draw(self, screen):
        k = 3.2
        s = self.s
        screen.fill((0, 0, 0))
        screen.fill((105, 63, 24), (0, 0, int(self.OX * k), 768))
        screen.fill((240, 193, 44), (1024 - int(self.OX * k), 0, int(self.OX * k), 768))
        x0 = self.OX + (320 - 2 * self.OX - (4 * self.BW + 3 * self.GAP)) // 2
        g1, g2 = tuple(s["g1"]), tuple(s["g2"])
        sel = None
        for i, slot in enumerate(s["slots"]):
            col, row = i % 4, i // 4
            x, y = int((x0 + col * (self.BW + self.GAP)) * k), int((16 if row == 0 else 126) * k)
            w, h = int(self.BW * k), int(self.H * k)
            box = pygame.Rect(x, y, w, h)
            if i == s["row"]:
                sel = box
            if slot is None:
                pygame.draw.rect(screen, g1, box, 3)
                cw(screen, x + 14, y + 22, str(i + 1), g2, 8, 2.4)
                cw(screen, x + 14, y + 140, "EMPTY", g2, 8, 2.4)
                continue
            muted = slot["muted"]
            if slot["pic"]:
                pic = pygame.transform.scale(self._pic(slot["pic"]), (int(58 * k), int(80 * k)))
                if muted:
                    pic.fill((90, 90, 90), special_flags=pygame.BLEND_MULT)
                screen.blit(pic, (x + 3, y + int(19 * k)))
            label = "%d %s" % (i + 1, slot["name"])
            while len(label) > 3 and cw(screen, 0, 0, label, 0, 8, 2.4, draw=False) > w - 24:
                label = label[:-1]
            pygame.draw.rect(screen, (0, 0, 0), (x, y, w, int(19 * k)))
            cw(screen, x + 14, y + 14, label, (255, 255, 255), 8, 2.4)
            pygame.draw.rect(screen, (255, 255, 255), box, 3)
            if muted:
                pygame.draw.rect(screen, (0, 0, 0), (x + 3, y + int(50 * k), w - 6, int(12 * k)))
                cw(screen, x + 14, y + int(52 * k), "MUTE", (255, 255, 255), 8, 2.4)
            elif s.get("playing"):
                pygame.draw.rect(screen, (255, 255, 255), (x + w - int(9 * k), y + int(3 * k), int(5 * k), int(5 * k)))
        if sel:
            pygame.draw.rect(screen, (255, 255, 255), sel.inflate(14, 14), 3)
            pygame.draw.rect(screen, (255, 255, 255), sel.inflate(20, 20), 3)
        draw_top_bar(screen)


class Presets:
    """The presets page: the one you are on in a box, and the list over it when it is open (roll.py writes it)."""
    X0 = 60

    def __init__(self, roll):
        self.s, self.text = None, ""

    def read(self):
        try:
            with open("/tmp/console-wide") as fh:
                if fh.read() != "presets":
                    raise ValueError
            with open("/tmp/console-presets.json") as fh:
                self.text = fh.read()
            self.s = json.loads(self.text)
            if not self.s:
                raise ValueError
        except (OSError, ValueError):
            self.s, self.text = None, ""
            return False
        return True

    def draw(self, screen):
        s = self.s
        screen.blit(bands(), (0, 0))
        draw_top_bar(screen)
        cap = 30 * 3.2
        cw(screen, 32, int((29 + 150) // 2 - cap / 2), "PRESETS", (255, 255, 255), 48, 3.2, -6)
        if s.get("top"):
            cw(screen, 32, 160, s["top"], (150, 150, 150), 8, 3)
        cw(screen, self.X0, 318, "PRESET", (150, 150, 150), 8, 2)
        count = "%d/%d" % (s["pos"] + 1, s["n"]) if s["n"] else ""
        cw(screen, 880 - cw(screen, 0, 0, count, 0, 8, 2, draw=False), 318, count, (150, 150, 150), 8, 2)
        box = pygame.Rect(self.X0, 350, 820, 120)
        pygame.draw.rect(screen, (0, 0, 0), box, border_radius=12)
        pygame.draw.rect(screen, (120, 120, 120), box, 2, border_radius=12)
        name = s["name"]
        px = next((p_ for p_ in (24, 16) if cw(screen, 0, 0, name, 0, p_, 3.2, -(p_ // 8), draw=False) <= 790), 16)
        cw(screen, box.x + 20, box.y + 36, name, (255, 255, 255), px, 3.2, -(px // 8))
        if s.get("mine"):
            cw(screen, 880 - cw(screen, 0, 0, "MINE", 0, 8, 2, draw=False), 484, "MINE", (150, 150, 150), 8, 2)
        if s.get("open"):
            panel = pygame.Rect(40, 230, 880, 460)
            pygame.draw.rect(screen, (0, 0, 0), panel, border_radius=14)
            pygame.draw.rect(screen, (255, 255, 255), panel, 3, border_radius=14)
            cw(screen, 64, 250, "PRESETS", (255, 255, 255), 16, 2.4, -2)
            cw(screen, 900 - cw(screen, 0, 0, count, 0, 16, 2.4, -2, draw=False), 250, count, (150, 150, 150), 16, 2.4, -2)
            pygame.draw.rect(screen, (255, 255, 255), (40, 300, 880, 3))
            for k, (nm, mine) in enumerate(s["list"]):
                y = 312 + k * 52
                on = s["first"] + k == s["pos"]
                row = pygame.Rect(56, y, 848, 46)
                if on:
                    pygame.draw.rect(screen, MENU_WHITE, row, border_radius=8)
                ink = (0, 0, 0) if on else (200, 200, 200)
                cw(screen, 72, y + 12, nm[:30], ink, 16, 2, -2)
                if mine:
                    cw(screen, 890 - cw(screen, 0, 0, "MINE", 0, 8, 2, draw=False), y + 14, "MINE", ink, 8, 2)
        for k, line in enumerate(("LEFT / RIGHT: PICK A PRESET", "L1 / R1: PAGES")):
            words(screen, 12, 718 + k * 24, line, (255, 255, 255) if k == 0 else (150, 150, 150), 2)


class Params(Settings):
    """The LFO, mixer, send and insert pages (Console draws them with its sound-page routine; roll.py writes what it was given):
    the eight places in two rows of four, as Console has them, drawn like the sound list. The picked place is the viewer's."""
    PER = 4
    HINTS = ("LEFT / RIGHT: PICK A SETTING   UP / DOWN: CHANGE IT", "L1 / R1: PAGES")

    def __init__(self, roll, pick, step=lambda: 0):
        Settings.__init__(self, roll)
        self.pick = pick                                   # (which of the 8 places is picked)
        self.step = step                                   # (the arpeggiator: which of its 16 steps)
        self.rhythm = self.ring = None
        self.nopick = False

    def under(self, screen):
        if not self.rhythm:
            return
        at = int(self.ring if self.ring is not None else self.step())
        for i, r in enumerate(self.rhythm[:16]):          # the 16 steps: a rest empty, a note half filled, an accent filled
            box = pygame.Rect(self.X0 + i * 60, 150, 54, 40)
            pygame.draw.rect(screen, (0, 0, 0), box, border_radius=6)
            if r == 2:
                pygame.draw.rect(screen, MENU_WHITE, box, border_radius=6)
            elif r == 1:
                pygame.draw.rect(screen, (150, 150, 150), (box.x, box.centery, box.w, box.h // 2), border_bottom_left_radius=6, border_bottom_right_radius=6)
            pygame.draw.rect(screen, (120, 120, 120), box, 2, border_radius=6)
            label = str(i + 1)
            lw = cw(screen, 0, 0, label, 0, 8, 2.4, draw=False)
            ink = (0, 0, 0) if r == 2 else (255, 255, 255) if i % 4 == 0 else (150, 150, 150)
            cw(screen, box.centerx - lw // 2, box.y + (6 if r == 1 else 11), label, ink, 8, 2.4)
            if i == at:
                pygame.draw.rect(screen, (255, 255, 255), box.inflate(10, 10), 4, border_radius=9)

    def read(self):
        try:
            with open("/tmp/console-wide") as fh:
                if fh.read() not in ("lfo", "mixer", "fx", "punch"):
                    raise ValueError
            with open("/tmp/console-params.json") as fh:
                text = fh.read()
            data = json.loads(text)
            if not data:
                raise ValueError
        except (OSError, ValueError):
            self.s, self.text, self.rows = None, "", []
            return False
        if text != self.text:
            self.text = text
            self.s = {"title": data["title"], "groups": [{"name": "", "items": [[i, a, b] for i, (a, b) in enumerate(data["items"])]}]}
            self.rhythm = data.get("rhythm")
            self.ring = data.get("ring")
            self.nopick = bool(data.get("nopick"))
            self.HINTS = (("LEFT / RIGHT: PICK A SETTING   UP / DOWN: CHANGE IT", "SELECT + LEFT / RIGHT: PICK A STEP   SELECT + UP / DOWN: CHANGE IT")
                          if self.rhythm and not data.get("nopick") else ("L1 / R1: PAGES",) if data.get("nopick") else Params.HINTS)
            self._layout()
        at = max(0, min(7, int(self.pick())))
        self.row, self.col = at // 4, at % 4
        if self.nopick:
            self.row = -1
        self.drums = 0
        return bool(self.rows)

    def move(self, x, y, times=1):
        return False                                       # (the viewer's own d-pad code does it)


class Keyboard:
    """Typing a name: A types the key, B rubs out, X is a space, L1 / R1 move in the name, START is OK."""
    KEYS = ("1234567890", "QWERTYUIOP", "ASDFGHJKL-", "ZXCVBNM_.'")
    BOTTOM = (("SPACE", "space"), ("DELETE", "delete"), ("CANCEL", "FILE"), ("OK", "PLAY"))

    def __init__(self, roll):
        self.sock, self.s, self.text, self.fonts = roll.sock, None, "", None
        self.row, self.col = 1, 0

    def read(self):
        try:
            with open("/tmp/console-name.json") as fh:
                self.text = fh.read()
            self.s = json.loads(self.text)
        except (OSError, ValueError):
            self.s = None
            self.row, self.col = 1, 0
            return False
        return True

    def send(self, do, **more):
        self.sock.sendto(json.dumps(dict(more, op="name", do=do)).encode(), ("127.0.0.1", 17902))

    def _wide(self, row):
        return len(self.BOTTOM) if row == len(self.KEYS) else len(self.KEYS[row])

    def move(self, x, y):
        if y:
            was = self._wide(self.row)
            self.row = (self.row - y) % (len(self.KEYS) + 1)
            self.col = min(self._wide(self.row) - 1, int((self.col + 0.5) * self._wide(self.row) / was))
        if x:
            self.col = (self.col + x) % self._wide(self.row)

    def press(self):
        if self.row < len(self.KEYS):
            self.send("type", ch=self.KEYS[self.row][self.col])
            return
        do = self.BOTTOM[self.col][1]
        if do == "space":
            self.send("type", ch=" ")
        else:
            self.send(do)

    def draw(self, screen):
        screen.fill((0, 0, 0))
        _title_bar(screen, self.s["title"])
        name, cur = self.s["name"], self.s["cursor"]
        size = 7 if len(name) <= 23 else 4                   # (dots to a pixel: long names get smaller)
        left = 512 - max(len(name), 1) * 6 * size // 2
        _words(screen, left, 108, name, MENU_WHITE, size)
        screen.fill(MENU_WHITE, (left + cur * 6 * size - size, 108 + 9 * size, 6 * size, size))   # where the next letter goes
        if self.s["msg"]:
            _words(screen, 12, 196, str(self.s["msg"])[:56], MENU_WHITE, 3)
        for r, keys in enumerate(self.KEYS):
            for c, ch in enumerate(keys):
                box = pygame.Rect(17 + c * 100, 252 + r * 90, 90, 80)
                here = (r, c) == (self.row, self.col)
                if here:
                    screen.fill(MENU_WHITE, box)
                _words(screen, box.centerx - 15, box.centery - 21, ch, (0, 0, 0) if here else MENU_WHITE, 6)
        for c, (words, _do) in enumerate(self.BOTTOM):
            box = pygame.Rect(c * 256, 642, 256, 60)
            here = (len(self.KEYS), c) == (self.row, self.col)
            if here:
                screen.fill(MENU_WHITE, box)
            _words(screen, box.centerx - len(words) * 12 + 2, box.centery - 14, words, (0, 0, 0) if here else MENU_WHITE)


class Browser:
    """Picking a sample: up / down through the list, A (or right) opens or takes it, B (or left) goes back."""

    def __init__(self, roll):
        self.sock, self.s, self.text, self.fonts = roll.sock, None, "", None

    def read(self):
        try:
            with open("/tmp/console-browse.json") as fh:
                self.text = fh.read()
            self.s = json.loads(self.text)
        except (OSError, ValueError):
            self.s = None
            return False
        return True

    def send(self, do, **more):
        self.sock.sendto(json.dumps(dict(more, op="browse", do=do)).encode(), ("127.0.0.1", 17902))

    def move(self, x, y):
        if y:
            self.send("turn", d=-y)
        elif x:
            self.send("push" if x > 0 else "back")

    def draw(self, screen):
        screen.fill((0, 0, 0))
        _title_bar(screen, self.s["title"])
        rows, pick = self.s["rows"], self.s["pick"]
        first = max(0, min(pick - 6, len(rows) - 13))
        for n, words in enumerate(rows[first:first + 13]):
            y, here = 64 + n * 48, first + n == pick
            if here:
                screen.fill(MENU_WHITE, (0, y, 1024, 44))
            _words(screen, 12, y + 8, str(words)[:41], (0, 0, 0) if here else MENU_WHITE)
        if not self.s.get("ask") and self.s.get("stage") == "radio":
            _words(screen, 12, 744, "A: OPEN / PLAY   X: FAVORITE   B: BACK", (150, 150, 150), 2)
        elif not self.s.get("ask") and self.s.get("sampler"):
            _words(screen, 12, 744, "Y: TAKE THE SAMPLE OUT" if self.s.get("stage") == "which"
                   else "HOLD Y + UP / DOWN: BY LETTER   SELECT + X: DELETE THE FILE", (150, 150, 150), 2)
        if self.s.get("ask"):                  # Select + X on a sample: the white and grey lines at the bottom
            screen.fill((0, 0, 0), (0, 690, 1024, 78))
            for k, line in enumerate((self.s["ask"][:40], "A: MOVE TO _DELETED", "B: NEVER MIND")):
                _words(screen, 12, 696 + k * 24, line, (255, 255, 255) if k < 2 else (150, 150, 150), 2)


class Inputs:
    """The tape's third page: a line per track: mono / stereo, then what each side records. Up / down picks a track,
    left / right a box; A swaps mono / stereo; hold A + up / down changes an input."""

    def __init__(self, roll):
        self.sock, self.row, self.rows, self.text, self.fonts = roll.sock, 0, [], "", None
        self.col, self.hold, self.sure = 0, False, None     # sure: the track waiting for a second A (going to mono)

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

    def send(self, op, **more):
        msg = dict(more, op=op, t=self.rows[self.row]["t"])
        self.sock.sendto(json.dumps(msg).encode(), ("127.0.0.1", 17902))

    def move(self, x, y):
        if self.hold:
            if y:
                self.send("input", c=self.col - 1, d=y)
            return
        if x or y:
            self.sure = None
        self.row = max(0, min(len(self.rows) - 1, self.row - y))
        self.col = max(0, min(len(self.rows[self.row]["in"]), self.col + x))

    def a(self, down):
        if not down:
            self.hold = False
            return
        r = self.rows[self.row]
        self.col = min(self.col, len(r["in"]))
        if self.col:
            self.hold = True
        elif r["stereo"] and r["audio"] and self.sure != self.row:
            self.sure = self.row
        else:
            self.sure = None
            self.send("mode")

    def draw(self, screen):
        if self.fonts is None:
            self.fonts = [Silk(s) for s in (26, 34)]
        small, font = self.fonts
        screen.fill((0, 0, 0))
        draw_top_bar(screen)

        def text(f, words, colour, box):
            img = f.render(words, True, colour)
            if img.get_width() > box.width - 12:
                img = pygame.transform.smoothscale(img, (box.width - 12, img.get_height()))
            screen.blit(img, img.get_rect(center=box.center))

        for words, x, w in (("MODE", 150, 150), ("INPUT  /  LEFT", 312, 346), ("RIGHT", 668, 346)):
            text(small, words, DIM, pygame.Rect(x, 44, w, 28))
        col = min(self.col, len(self.rows[self.row]["in"]))
        for i, r in enumerate(self.rows[:8]):
            y, here = 80 + i * 78, i == self.row
            text(font, "TRACK %d" % (r["t"] + 1), WHITE if here else DIM, pygame.Rect(10, y, 130, 68))
            boxes = [(pygame.Rect(150, y, 150, 68), "STEREO" if r["stereo"] else "MONO")]
            boxes += [(pygame.Rect(312 + c * 356, y, 346, 68), words) for c, words in enumerate(r["in"])]
            for c, (box, words) in enumerate(boxes):
                pygame.draw.rect(screen, BEAT if c else OFF, box, border_radius=12)
                text(font, words, WHITE, box)
                if here and c == col:
                    pygame.draw.rect(screen, WHITE, box.inflate(8, 8), 5, border_radius=14)
        if self.sure is not None:
            text(font, "A AGAIN: MIXES THIS TRACK'S RECORDING TO MONO", PILL, pygame.Rect(0, 712, 1024, 40))


SONG_TICKS, SONG_MEASURE = 8, 32           # as timeline.py: ticks to a beat (1/32 notes), to a measure
SONG_PATS = [(168, 198, 144), (112, 140, 90), (210, 232, 190), (82, 105, 50)]     # a box's green, by its pattern
SONG_X, SONG_TOP, SONG_WIDE = 148, 128, 864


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


class Song:
    """The song page: a timeline, a row per instrument, a box for each pattern on it (timeline.py plays them).
    D-pad: a grid step / a row (L1 / R1: a measure). A: put a box / take it off; A held + d-pad moves it. X held +
    left / right: its length. B held + up / down: its pattern. Y: zoom. Select + up / down: the grid (the tape's).
    Above the top row: SONG, LOOP, BOUNCE."""

    def __init__(self, roll):
        self.sock, self.s, self.text, self.fonts = roll.sock, None, "", None
        self.row, self.col, self.pos = 0, 0, 0       # row -1: the buttons (col); else the instrument; pos: ticks
        self.want = 0                                # the column kept while going up and down past boxes
        self.first, self.zoom = 0, False             # the first tick on screen; zoomed in (2 measures, not 8)
        self.asking = False                          # BOUNCE pressed: the buttons ask STEMS or TAPE
        self.hold = None                             # {"b": the button, "row", "from": box, "to": box, "used"}
        self.sent, self.seen = [], ""                # changes Console hasn't written back yet
        self.still = None                            # (what the picture without the playhead shows, that picture)

    def read(self):
        try:
            with open("/tmp/console-wide") as fh:
                if fh.read() != "song":
                    raise ValueError
            with open("/tmp/console-song.json") as fh:
                text = fh.read()
            s = json.loads(text)
            rows = s["rows"]
        except (OSError, ValueError, KeyError):
            self.s = None
            return False
        if text != self.seen:
            self.seen, self.sent = text, []
        for when, c in self.sent:
            if time.monotonic() - when < 1.0:
                self.apply(rows, c)
        slots = [r["slot"] for r in rows]
        if self.hold and self.hold["slots"] != slots:     # (an instrument came or went: what was held is let go)
            self.hold = None
        self.s, self.text = s, text + repr([c for _, c in self.sent])
        self.row = max(-1, min(len(rows) - 1, self.row))
        return True

    # ------------------------------------------------------------ changes

    def send(self, do, **more):
        c = dict(more, op="song", do=do)
        self.sock.sendto(json.dumps(c).encode(), ("127.0.0.1", 17902))
        if do in ("put", "take", "set"):
            self.sent.append((time.monotonic(), c))

    def apply(self, rows, c):
        """A change not written back yet, made here too, so the screen keeps up."""
        row = next((r for r in rows if r["slot"] == c["slot"]), None)
        if row is None:
            return
        if c["do"] in ("take", "set"):
            row["boxes"] = [b for b in row["boxes"] if b[0] != c["start"]]
        if c["do"] != "take":
            to = next((r for r in rows if r["slot"] == c.get("to_slot", c["slot"])), row)
            to["boxes"] = self.placed(to["boxes"], [c.get("to", c.get("start")), c["len"], c["pat"]])

    @staticmethod
    def placed(boxes, new):
        out, start, end = [list(new)], new[0], new[0] + new[1]
        for s, n, p in boxes:
            if s + n <= start or s >= end:
                out.append([s, n, p])
                continue
            if s < start:
                out.append([s, start - s, p])
            if s + n > end:
                out.append([end, s + n - end, p])
        return sorted(out)

    def step(self):
        return SONG_TICKS // (1, 2, 4, 8)[max(0, min(3, self.s.get("grid", 1)))]

    def box(self):
        """The box under the cursor."""
        if not (self.s and 0 <= self.row < len(self.s["rows"])):
            return None
        return next((list(b) for b in self.s["rows"][self.row]["boxes"] if b[0] <= self.pos < b[0] + b[1]), None)

    def holding(self, b):
        return bool(self.hold and self.hold["b"] == b)

    def drop(self):
        self.hold = None

    # ------------------------------------------------------------ buttons

    def button(self, b, down):
        """A (5), B (4), X (6), Y (7), L1 (8), R1 (9). Returns "back" for a plain B, False if it isn't the page's."""
        name = {5: "a", 4: "b", 6: "x", 7: "y", 8: "l1", 9: "r1"}[b]
        if not down:
            h = self.hold
            if not h or h["b"] != b:
                return True
            self.hold = None
            if not self.s:                           # (the page went while it was held)
                return True
            if h["to"] != [h["row"]] + h["from"]:
                row, start, length, pat = h["to"]
                self.send("set", slot=self.s["rows"][h["row"]]["slot"], to_slot=self.s["rows"][row]["slot"],
                          start=h["from"][0], to=start, len=length, pat=pat)
            elif name == "a" and not h["used"] and not h["new"]:
                self.send("take", slot=self.s["rows"][h["row"]]["slot"], start=h["from"][0])
            elif name == "b" and not h["used"]:
                return "back"
            return True
        if self.hold:
            return True
        rows = self.s["rows"]
        if self.row == -1:
            if name == "a":
                self.top()
                return True
            return False if name == "b" else True
        if name == "y":
            self.zoom = not self.zoom
        elif name in ("l1", "r1"):
            self._measure(1 if name == "r1" else -1)
        else:
            box, new = self.box(), False
            if box is None:
                if name == "b":
                    return False
                if name != "a" or not rows:
                    return True
                r = rows[self.row]                   # a new box: the pattern it is on, as long as that lasts (or up to the next box)
                after = [s for s, _, _ in r["boxes"] if s > self.pos]
                box, new = [self.pos, r["lens"][r["cur"]], r["cur"]], True
                if after:
                    box[1] = min(box[1], min(after) - self.pos)
                self.send("put", slot=r["slot"], start=box[0], len=box[1], pat=box[2])
            self.hold = {"b": b, "row": self.row, "from": box, "to": [self.row] + box, "used": False, "new": new,
                         "slots": [r["slot"] for r in rows]}
        return True

    def _measure(self, way):
        """L1 / R1: a measure on or back, landing on a box's start rather than inside it."""
        boxes = self.s["rows"][self.row]["boxes"] if self.row >= 0 and self.s["rows"] else []
        to = max(0, self.pos + way * SONG_MEASURE)
        here = covering(boxes, to)
        if here:
            to = here[0] if way < 0 or here[0] > self.pos else here[0] + here[1]
        self.pos = self.want = to

    def move(self, x, y, shift=False, repeat=False):
        if not self.s:
            return
        rows = self.s["rows"]
        if shift:
            if y and not repeat:
                self.sock.sendto(json.dumps({"op": "grid", "d": y}).encode(), ("127.0.0.1", 17902))
            return
        step = self.step()

        def on(value, way):                          # the next grid line that way
            return (value // step + 1) * step if way > 0 else ((value - 1) // step) * step

        h = self.hold
        if h:
            row, start, length, pat = h["to"]
            if h["b"] == 5:
                if x:
                    start = max(0, on(start, x))
                if y:
                    row = max(0, min(len(rows) - 1, row - y))
                self.row, self.pos, self.want = row, start, start
            elif h["b"] == 6 and x:
                length = max(on(start, 1) - start, on(start + length, x) - start)
                self.pos = min(self.pos, start + length - 1)
            elif h["b"] == 4 and y:
                pat = max(0, min(15, pat + y))
            h["to"], h["used"] = [row, start, length, pat], h["used"] or bool(x or y)
            return
        b = self.s.get("bounce")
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

    def top(self):
        """A on the buttons: SONG, LOOP, BOUNCE (which then asks: STEMS or TAPE; A on the filling bar stops it)."""
        b = self.s.get("bounce") or {}
        if self.asking:
            do = "stems" if self.col == 0 else "tape"
            if do == "stems" or b.get("tape"):
                self.send(do)
                self.asking, self.col = False, 2
        elif self.col < 2:
            self.send("on" if self.col == 0 else "loop")
        elif b.get("done") is not None:
            self.send("cancel")
        elif b.get("can"):
            self.asking, self.col = True, 0
            self.send("room")

    # ------------------------------------------------------------ the picture

    def span(self):
        return SONG_MEASURE * (2 if self.zoom else 8)

    def follow(self):
        span = self.span()
        if self.pos < self.first:
            self.first = self.pos
        elif self.pos >= self.first + span:
            self.first = self.pos - span + SONG_MEASURE
        self.first = max(0, self.first // SONG_MEASURE * SONG_MEASURE)

    def height(self):
        return min(76, 456 // max(1, len(self.s["rows"])))

    def head(self):
        """Where the playhead is on screen (None: not playing, or not in this window)."""
        c = self.s and self.s.get("clock")
        if not c or not c["end"]:
            return None
        at = max(0.0, (time.monotonic() - c["epoch"]) / c["tick"])
        if c["loop"]:
            at %= c["end"]
        elif at >= c["end"]:
            return None
        if not self.first <= at < self.first + self.span():
            return None
        return int(SONG_X + (at - self.first) * SONG_WIDE / self.span())

    def draw(self, screen):
        self.follow()
        key = (self.text, self.row, self.col, self.pos, self.first, self.zoom, self.asking,
               repr(self.hold and self.hold["to"]), top_bar())
        if not self.still or self.still[0] != key:
            surface = pygame.Surface(screen.get_size())
            self.draw_still(surface)
            self.still = (key, surface)
        screen.blit(self.still[1], (0, 0))
        x = self.head()
        if x is not None and self.s["rows"]:
            pygame.draw.line(screen, WHITE, (x, SONG_TOP - 4), (x, SONG_TOP + len(self.s["rows"]) * self.height()), 3)

    def draw_still(self, screen):
        s, rows = self.s, self.s["rows"]
        white, grey, light = (235, 235, 235), (130, 130, 130), (90, 90, 90)
        screen.fill((0, 0, 0))
        draw_top_bar(screen)

        def text(x, y, words, colour=white, k=2.0, centre=False):
            if centre:
                x -= cw(screen, 0, 0, words, 0, 8, k, draw=False) // 2
            cw(screen, x, y, words, colour, 8, k)

        b = s.get("bounce")
        if self.asking:
            buttons = [("STEMS", False, True), ("TAPE", False, bool(b and b.get("tape")))]
        else:
            buttons = [("SONG ON" if s["on"] else "SONG OFF", s["on"], True),
                       ("LOOP ON" if s["loop"] else "LOOP OFF", s["loop"], True)]
            if b:
                buttons.append(("BOUNCE", False, b.get("can") or b.get("done") is not None))
        for i, (words, lit, ok) in enumerate(buttons):
            rect = pygame.Rect(12 + i * 190, 42, 178, 44)
            done = b.get("done") if b and words == "BOUNCE" else None
            pygame.draw.rect(screen, ON if lit else BEAT, rect, border_radius=2)
            if done is None:
                text(rect.centerx, rect.y + 14, words, (0, 0, 0) if lit else white if ok else DIM, centre=True)
            else:                                    # bouncing: the button fills as the song goes by
                pygame.draw.rect(screen, white, (rect.x, rect.y, max(8, int(rect.w * done)), rect.h), border_radius=2)
            if self.row == -1 and self.col == i:
                pygame.draw.rect(screen, WHITE, rect.inflate(10, 10), 5, border_radius=2)

        span, first, high, n = self.span(), self.first, self.height(), len(rows)
        px = SONG_WIDE / span
        at = lambda tick: int(SONG_X + (tick - first) * px)
        for m in range(span // SONG_MEASURE):
            number = first // SONG_MEASURE + m + 1
            text(at(first + m * SONG_MEASURE) + int(SONG_MEASURE * px) // 2, 102, str(number),
                 white if number % 4 == 1 else grey, centre=True)

        h = self.hold
        shown = [[list(box) for box in r["boxes"]] for r in rows]
        picked = None
        if h:                                        # the box being moved or resized, over what is there
            row, start, length, pat = h["to"]
            shown[h["row"]] = [box for box in shown[h["row"]] if box[0] != h["from"][0]]
            shown[row] = self.placed(shown[row], [start, length, pat])
            picked = (row, [start, length, pat])
        elif 0 <= self.row < n:
            picked = (self.row, self.box())

        for i, r in enumerate(rows):
            y = SONG_TOP + i * high
            used = bool(shown[i])
            text(12, y + high // 2 - 10, r["name"], (200, 200, 200) if used or i == self.row else light, 2.6)
            pygame.draw.rect(screen, light, (SONG_X + 2, y + 4, SONG_WIDE - 6, high - 10), 2, border_radius=2)
            screen.set_clip(pygame.Rect(SONG_X, y, SONG_WIDE, high))
            for start, length, pat in shown[i]:
                if start + length <= first or start >= first + span:
                    continue
                rect = pygame.Rect(at(start) + 2, y + 4, max(3, int(length * px) - 6), high - 10)
                pygame.draw.rect(screen, SONG_PATS[pat % 4], rect, border_radius=2)
                long = max(1, r["lens"][pat])
                for k in range(long, length, long):  # where the pattern starts over
                    pygame.draw.line(screen, (0, 0, 0), (at(start + k) - 1, rect.y), (at(start + k) - 1, rect.bottom), 4)
                words = "P%d" % (pat + 1)
                for k in (3, 2.0):
                    wide = cw(screen, 0, 0, words, 0, 8, k, draw=False)
                    if wide + 12 <= rect.right - max(rect.x, SONG_X):
                        text(max(rect.x, SONG_X) + 8, rect.centery - int(4 * k), words,
                             white if pat % 4 in (1, 3) else (0, 0, 0), k)
                        break
            screen.set_clip(None)
        for i in range(n):                           # ticks top and bottom: long for a measure, short for a beat
            y, tall = SONG_TOP + i * high + 4, high - 10
            every = self.step() if self.zoom else SONG_TICKS
            for t in range(first + every, first + span, every):
                x = at(t)
                long, c = ((min(18, tall // 3), (150, 150, 150)) if t % SONG_MEASURE == 0 else
                           (8, (100, 100, 100)) if t % SONG_TICKS == 0 else (4, (80, 80, 80)))
                pygame.draw.line(screen, c, (x, y + 2), (x, y + 2 + long), 2)
                pygame.draw.line(screen, c, (x, y + tall - 3 - long), (x, y + tall - 3), 2)

        if picked:                                   # the white box: round the box, or one grid step of empty row
            row, box = picked
            start, length = (box[0], box[1]) if box else (self.pos, min([self.step()] + [b[0] - self.pos for b in shown[row] if b[0] > self.pos]))
            left, right = max(SONG_X, at(start)), min(SONG_X + SONG_WIDE, at(start + length))
            rect = pygame.Rect(left + 2, SONG_TOP + row * high + 4, max(3, right - left - 6), high - 10)
            pygame.draw.rect(screen, WHITE, rect.inflate(10, 10), 5, border_radius=2)

        end = max([b[0] + b[1] for row in shown for b in row] + [first + span, self.pos + 1])     # the scroll bar
        pygame.draw.rect(screen, WHITE, (SONG_X, 604, 600, 16), 3, border_radius=1)
        x0, x1 = SONG_X + 6 + 588 * first // end, SONG_X + 6 + 588 * (first + span) // end
        for x in range(x0, x1, 72):
            pygame.draw.rect(screen, (150, 150, 150), (x, 609, min(62, x1 - x), 6))
        text(12, 658, "A: PUT / REMOVE   HOLD A + D-PAD: MOVE")
        text(12, 686, "HOLD X + L / R: LENGTH   HOLD B + UP / DOWN: PATTERN   SELECT + UP / DOWN: GRID")
        text(12, 714, "L1 / R1: ONE MEASURE   Y: ZOOM   UP PAST TOP: SONG, LOOP, BOUNCE", grey)


# ------------------------------------------------------------------ menus and lists (what lists.py says is on them)

LIST = "/tmp/console-list.json"
_MARK = (1, 0, 1, 1, 0, 0, 1, 0) * 4
_letters = {}


def marked(img):
    return all((img.get_at((x, 0))[0] > 100) == bool(b) for x, b in enumerate(_MARK))


def _bitmap(screen, x, y, words, colour, s=4):
    """The Move's 5 x 7 letters, s pixels to the dot (only where Console's own font can't be found)."""
    if not _letters:
        sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "move"))
        from screen import FONT
        _letters.update(FONT)
    for k, ch in enumerate(str(words).upper()):
        for col, bits in enumerate(_letters.get(ch, _letters["?"] if ch.strip() else _letters[" "])):
            for row in range(7):
                if bits >> row & 1:
                    screen.fill(colour, (x + (k * 6 + col) * s, y + row * s, s, s))


def _words(screen, x, y, words, colour, s=4):
    """Text in Console's own font, s pixels to the dot, from the same top-left as the Move's old letters."""
    cw(screen, x, y + s, words, colour, 8, s)


class Silk:
    """Console's font, handed out like a pygame font of that size (.render): what the old default-font pages ask for."""
    def __init__(self, size):
        self.k = max(1, round(size / 13.3))

    def render(self, text, _aa, colour):
        text = str(text)
        width = cw(None, 0, 0, text, 0, 8, self.k, draw=False)
        f = _font(8)
        cap = (f.cap_h if f else 7) * self.k
        img = pygame.Surface((max(1, width + 2), cap + 2), pygame.SRCALPHA)
        cw(img, 0, 0, text, colour, 8, self.k)
        return img


MENU_WHITE = (235, 235, 235)                 # the menu's look, for everything drawn here that is a menu


def _title_bar(screen, title, right=""):
    screen.fill(MENU_WHITE, (0, 0, 1024, 48))
    _words(screen, 12, 10, str(title)[:40 - len(right)], (0, 0, 0))
    _words(screen, 1016 - cw(screen, 0, 0, right, 0, 8, 4, draw=False), 10, right, (0, 0, 0))


def draw_list(screen):
    try:
        with open(LIST) as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        return
    white, black = MENU_WHITE, (0, 0, 0)
    screen.fill(black)
    if d.get("ask"):                                          # an "are you sure?": the facts big, the small print grey, the buttons at the bottom
        _title_bar(screen, d["title"])
        y = 80
        for line in d["big"]:
            _words(screen, 12, y, str(line)[:21], white, 7)
            y += 80
        y += 20
        for line in d["small"]:
            _words(screen, 12, y, str(line)[:41], (150, 150, 150), 4)
            y += 48
        _words(screen, 12, 640, d["yes"][:41], white, 3)
        _words(screen, 12, 690, d["no"][:41], (150, 150, 150), 3)
        return
    _title_bar(screen, d["title"], str(d["right"])[:18])
    rows, pick, pitch = d["rows"], d["pick"], 48
    fit = 13
    first = max(0, min(pick - fit // 2, len(rows) - fit))
    y = 64
    for i in range(first, min(len(rows), first + fit)):
        words, value, gap = rows[i]
        if gap and i != first:
            y += 24
        if y + 40 > 716:
            break
        on = i == pick
        value = str(value)
        ink = black if on and not d["boxed"] else white
        if on and not d["boxed"]:
            screen.fill(white, (0, y, 1024, 44))
        _words(screen, 12, y + 8, str(words)[:41 - len(value)], ink)
        if value:
            vw = cw(screen, 0, 0, value, 0, 8, 4, draw=False)
            x = 1012 - vw
            if on and d["boxed"]:
                screen.fill(white, (x - 8, y, vw + 12, 44))
                ink = black
            _words(screen, x, y + 8, value, ink)
        y += pitch
    foot = str(d["foot"]).upper()
    if foot:
        _words(screen, 12, 730, foot[:56], white, 3)


DECK = "/tmp/console-deck.json"
WAVE = "/tmp/console-wave.json"


class Deck:
    """MrSample's song screen (songs.py): the cover, the title, the place in the song with the in and out points, and
    what the buttons do. It has every button while it is up."""

    def __init__(self, roll):
        self.sock, self.s, self.text = roll.sock, None, ""
        self.art, self.art_for = None, None

    def read(self):
        try:
            with open(DECK) as fh:
                self.text = fh.read()
            self.s = json.loads(self.text)
        except (OSError, ValueError):
            self.s = None
            return False
        return True

    def send(self, do, **more):
        self.sock.sendto(json.dumps(dict(more, op="deck", do=do)).encode(), ("127.0.0.1", 17902))

    def _cover(self, path):
        if path != self.art_for:
            self.art_for, self.art = path, None
            if path:
                try:
                    self.art = pygame.transform.smoothscale(pygame.image.load(path).convert(), (400, 400))
                except (pygame.error, OSError):
                    self.art = None
        return self.art

    def draw(self, screen):
        s = self.s
        white, black, grey = MENU_WHITE, (0, 0, 0), (120, 120, 120)
        screen.fill(black)
        _title_bar(screen, "RADIO" if s.get("kind") == "radio" else "SONG", "PLAYING" if s["playing"] else "PAUSED")
        cover = self._cover(s["art"])
        if cover:
            screen.blit(cover, (24, 72))
        else:
            pygame.draw.rect(screen, grey, (24, 72, 400, 400), 3)
            _words(screen, 24 + 200 - 6 * 9, 72 + 190, "RADIO" if s.get("kind") == "radio" else "NO ART", grey, 3)
        x = 456
        _words(screen, x, 80, str(s["title"]).upper()[:31], white, 3)
        _words(screen, x, 140, str(s["artist"]).upper()[:44], white, 2)
        _words(screen, x, 172, str(s["album"]).upper()[:44], grey, 2)
        _words(screen, x, 204, s["info"], grey, 2)
        dur = max(1.0, s["dur"])
        clock = lambda t: "%d:%02d" % (int(t) // 60, int(t) % 60)
        _words(screen, x, 276, clock(s["pos"]), white, 6)
        _words(screen, x, 336, "OF " + clock(dur), grey, 3)
        a, b = s["in"], s["out"]
        _words(screen, x, 392, "IN  " + (clock(a) if a is not None else "-"), white if a is not None else grey, 3)
        _words(screen, x, 428, "OUT " + (clock(b) if b is not None else "-"), white if b is not None else grey, 3)
        if a is not None and b is not None:
            _words(screen, x + 330, 410, "%d SECONDS" % round(b - a), white, 2)
        left, width, y = 24, 976, 520                  # the whole song: the piece between in and out, then the place
        pygame.draw.rect(screen, grey, (left, y, width, 14), 2)
        if a is not None:
            end = b if b is not None else s["pos"]
            if end > a:
                screen.fill(white, (left + int(width * a / dur), y + 2, max(3, int(width * (end - a) / dur)), 10))
        if s.get("kind") != "radio":                   # (the radio has no playhead: the bar only shows the piece being held)
            pygame.draw.rect(screen, white, (left + int(width * s["pos"] / dur) - 3, y - 14, 6, 42))
        boxes = s.get("boxes")
        if boxes:                                              # the radio: the 16 drum boxes, as along the top of the parameter pages
            for i in range(16):
                box = pygame.Rect(24 + i * 60, 550, 54, 40)
                here = i == boxes["target"]
                has = boxes["filled"][i]
                pygame.draw.rect(screen, white if here else black, box, border_radius=6)
                pygame.draw.rect(screen, ON if has and not here else grey, box, 2, border_radius=6)
                label = str(i + 1)
                lw = cw(screen, 0, 0, label, 0, 8, 2.4, draw=False)
                cw(screen, box.centerx - lw // 2, box.centery - 9, label, black if here else (ON if has else (150, 150, 150)), 8, 2.4)
                if here and boxes["focus"]:
                    pygame.draw.rect(screen, white, box.inflate(10, 10), 4, border_radius=9)
        if s["msg"]:
            my = 600 if boxes else 584
            screen.fill(white, (0, my, 1024, 40 if boxes else 44))
            _words(screen, 12, my + 6, str(s["msg"])[:41], black, 3)
        rows = ("A: PLAY / PAUSE", "LEFT / RIGHT: 2 SECONDS   UP / DOWN: 10", "L1 / R1: 15 SECONDS",
                "X: IN   Y: OUT   START: SAVE THE PIECE", "B: BACK")
        if s.get("kind") == "radio":
            f = boxes and boxes["focus"]
            rows = ("HOLD A, LET GO: SAVE THAT PIECE, THEN THE NEXT BOX",
                    "X: BACK TO WINDING   LEFT / RIGHT: PICK THE BOX" if f else "X: PICK THE DRUM BOX   LEFT / RIGHT: 2 SECONDS",
                    "UP / DOWN: 10 SECONDS   L1 / R1: 15 SECONDS", "", "B: BACK")
        for k, line in enumerate(rows):
            _words(screen, 12, 644 + k * 24, line, grey if k == 4 else white, 2)


class Wave:
    """The Sampler's SAMPLE page (wavepage.py): the 16 drums as boxes and, below them, the drum's waveform with its IN and
    OUT points. Two sections, X goes between them. Boxes: left / right pick the drum, up / down the other row, A the
    sample picker. Waveform: A picks the IN or the OUT point, left / right moves it, up / down zooms; Y hears the drum,
    Select + Y puts the whole sample back."""

    X0, Y0, BOX, PITCH = 40, 70, 66, 76
    WX, WY, WW, WH = 40, 262, 944, 300

    def __init__(self, roll):
        self.sock, self.s, self.text = roll.sock, None, ""
        self.zone = "box"

    def read(self):
        try:
            with open(WAVE) as fh:
                self.text = fh.read()
            self.s = json.loads(self.text)
        except (OSError, ValueError):
            self.s = None
            self.zone = "box"
            return False
        return True

    def send(self, do, **more):
        self.sock.sendto(json.dumps(dict(more, op="wave", do=do)).encode(), ("127.0.0.1", 17902))

    def ask(self, op, **more):
        self.sock.sendto(json.dumps(dict(more, op=op)).encode(), ("127.0.0.1", 17902))

    def move(self, x, y, repeat=False):
        at = self.s["voice"]
        if self.s.get("ask"):
            self.send("no")                              # (any other button: never mind)
            return
        if self.zone == "save":
            if y > 0 and not repeat:
                self.zone = "wave"                       # up: back to the waveform
            return
        if self.zone == "wave":
            if x:
                self.send("move", d=x * (3 if repeat else 1))
            elif y and not repeat:
                self.send("zoom", d=y)               # up: closer, down: further out
            return
        if x and 0 <= at + x <= 15:
            self.ask("drum", d=x)                    # (left / right runs on through both rows)
        elif y and not repeat:
            self.ask("drum", d=8 if at < 8 else -8)  # up / down: the other row, round and round

    def draw(self, screen):
        s = self.s
        white, black, grey = MENU_WHITE, (0, 0, 0), (120, 120, 120)
        screen.fill(black)
        _title_bar(screen, "SAMPLE", str(s["name"])[:20])
        for i, has in enumerate(s["filled"][:16]):
            r = pygame.Rect(self.X0 + i % 8 * self.PITCH, self.Y0 + i // 8 * self.PITCH, self.BOX, self.BOX)
            pygame.draw.rect(screen, BEAT if i % 8 < 4 else OFF, r, border_radius=12)
            if has:
                pygame.draw.rect(screen, ON, r, 4, border_radius=12)
            ink = ON if has else DIM
            if i == s["voice"] and self.zone == "box":
                pygame.draw.rect(screen, white, r, border_radius=12)
                ink = black
            elif i == s["voice"]:
                pygame.draw.rect(screen, WHITE, r.inflate(-self.BOX // 4, -self.BOX // 4), 5, border_radius=8)
            label = str(i + 1)
            _words(screen, r.centerx - len(label) * 9, r.centery - 10, label, ink, 3)
        x0, y0, w, h = self.WX, self.WY, self.WW, self.WH
        pygame.draw.rect(screen, white if self.zone == "wave" else grey, (x0 - 6, y0 - 6, w + 12, h + 12), 3)
        dur = s["dur"]
        empty = dur <= 0                                   # (no sample: no waveform, the rest stays)
        blk = pygame.Rect(40, 626, 150, 50)                # SAVE: the block under the waveform
        if self.zone == "save":
            pygame.draw.rect(screen, white, blk)
        else:
            pygame.draw.rect(screen, grey, blk, 3)
        _words(screen, blk.x + 34, blk.y + 14, "SAVE", black if self.zone == "save" else grey, 3)
        a, b = s["in"], s["out"]
        lo, hi = s["view"]
        span = max(0.001, hi - lo)
        peaks = s["peaks"]
        cols = len(peaks) // 2
        mid = y0 + h // 2
        for k in range(0 if empty else cols):              # the part that plays is bright, what is cropped away dark
            px = x0 + int(k * w / cols)
            inside = a <= lo + k * span / cols <= b
            lo_p, hi_p = peaks[2 * k], peaks[2 * k + 1]
            top, bot = mid - int(hi_p * h / 220), mid - int(lo_p * h / 220)
            pygame.draw.rect(screen, (85, 85, 85) if inside else (30, 30, 30), (px, top, max(2, w // cols), max(2, bot - top)))
        for t, name in ((a, "in"), (b, "out")):            # a white line for each point, the one being moved thicker
            if not empty and lo - 0.00001 <= t <= hi + 0.00001:
                px = x0 + int(w * (t - lo) / span)
                thick = 10 if s["sel"] == name else 3
                px = max(x0 - 3, min(x0 + w + 3 - thick, px - thick // 2))
                pygame.draw.rect(screen, (255, 255, 255), (px, y0 - 6, thick, h + 12))
        for name, t, x in (("in", a, 40), ("out", b, 400)):
            _words(screen, x, 596, "%s %.2f S" % (name.upper().ljust(3), t), white, 3)
        _words(screen, 760, 596, ("%.2f S" % max(0.0, b - a)) + ("  %sX" % ("%g" % s["zoom"]) if s["zoom"] > 1 else ""), grey, 3)
        _words(screen, 760, 632, "NORMALIZE " + ("ON" if s.get("norm") else "OFF"), white if s.get("norm") else grey, 2)
        lines = ("X: BOXES / WAVEFORM / SAVE   B / Y: HEAR   SELECT + Y: WHOLE   SELECT + X: NORMALIZE",
                 "WAVEFORM: A IN / OUT   LEFT / RIGHT MOVES IT   UP / DOWN ZOOMS",
                 "BOXES: LEFT / RIGHT / UP / DOWN PICK THE DRUM   A: SAMPLE PICKER")
        if s.get("ask"):                                   # SAVE was pressed: sure?
            screen.fill(black, (0, 690, 1024, 78))
            lines = (str(s["name"])[:40], "A: SAVE OVER THE FILE", "B: NEVER MIND")
        for k, line in enumerate(lines):
            _words(screen, 12, 692 + k * 24, line, white if k < 2 else grey, 2)
