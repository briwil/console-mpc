"""The sequencer page: a piano roll (a row per drum, or per note), or four playheads over the same notes."""
import hints
import json
import time

import pygame

import curves
import draw
import endless
import endlessview
import sequence
from draw import (LESS, MORE, PILL, WHITE, _bitmap, _font, cw, end_mark, ends, fit, step_right)

ROWS, COLS = 8, 12                      # what fits on the screen (the - and + count as columns)
TAP = 0.3                               # seconds: a Launchpad's step let go sooner is a tap (it takes the note off)
LEFT, TOP, PITCH, CELL = 120, 34, 90, 84
SMALL = 12, 17, 30, 60, 56              # a synth's grid: rows, columns, top, pitch, cell (two thirds the size: more notes)
BARH = 28                              # the room the strip of words takes at the top
DIM, ON, TAIL, BEAT, OFF, PLAY = ((143, 166, 124), (168, 198, 144), (112, 140, 90), (52, 66, 31), (34, 43, 22),
                                  (110, 130, 80))

ALT = "outline"                # the sequencer's rows: every other one in a teal shade ("outline", "fill" or "both")


HEAD_COLOURS = [(240, 196, 40), (70, 190, 200), (225, 90, 120), (130, 200, 90)]      # the playheads
MODES = ["PIANO ROLL", "PLAYHEADS", "ENDLESS"]           # (ENDLESS: with a Launchpad or keyboard plugged in, or already in use)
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
MENU_WHITE = (235, 235, 235)


class Roll:
    zone, head, col, item, pick, tab = "grid", 0, 1, 0, 0, 0        # where the cursor is: grid, heads, panel, top, menu, warn
                                                             # (item -1: on the panel's tabs)
    sizing = None                                            # A held on - or +: (row, which, when it goes on)
    last = None                                              # (row, step) last worked on: where the grid goes back to
    view = (0, 10)                                           # (with playheads: the rows on screen, first and how many)
    still = still_key = geometry = text = None
    lead = 0.04                                              # seconds a playhead is drawn ahead: the drawing and the screen

    def heads(self):
        return self.s.get("heads")

    def endless(self):
        return self.line.here()[1] is not None

    def modes(self):
        return MODES if self.endless() or self.controller() else MODES[:2]

    def mode(self):
        """Which of the modes it is in."""
        return 2 if self.endless() else 1 if self.heads() else 0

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
        elif self.zone == "speed" and self.hold_a is not None:       # A held: the pattern slower / faster
            self.send("speed", d=x or y, undo=not self.hold_a.get("used"))
            self.hold_a["used"] = True
        elif self.zone in ("top", "speed"):
            if x and not self.endless():
                self.zone = "speed" if x < 0 else "top"
            elif y < 0:
                if hs and not self.endless():
                    self.zone = "heads"
                else:
                    self.to_grid()
                    self.row = 0
        elif self.zone == "menu":
            if y:
                self.pick = max(0, min(len(self.modes()) - 1, self.pick - y))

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
            elif self.zone == "speed":
                self.hold_a = {}
            elif self.zone == "top":
                self.zone, self.pick = "menu", self.mode()
            elif self.zone == "menu":
                if self.pick == self.mode():
                    self.zone = "top"
                elif self.pick == 2 or self.pick == (1 if hs else 0):    # to ENDLESS, or back to what is under it: nothing is lost
                    self.kind("ENDLESS" if self.pick == 2 else "STEP")
                    self.zone = "top"
                    self.from_pads = self.from_pads or (self.pick == 2 and bool(self.controller()))      # (straight to the notes)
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

    def kind(self, to):
        en = endless.of(self.sound.e.seq)
        if en.kind != to:
            en.kind, en.transpose, en.held = to, 0, []
            en.entry, en.cursor = to == "ENDLESS" and bool(self.controller()), None      # (with a controller: notes go in at once)
            self.sound.e.seq_changed()

    def switch(self):
        self.kind("STEP")
        self.send("seqmode", heads=self.pick == 1)
        self.last = None
        self.zone = "top"

    # ---- a Launchpad (pads.py). Piano roll: the four rows are 32 steps of the
    #      lane the cursor is on (the 32 the cursor is among), other notes faint
    def settings(self):
        """([what each pad is, see pads.CELLS], the picked one, how many rows it takes, which of the layouts below it is), or None."""
        if not self.s or not self.s["rows"]:
            return None
        if self.zone == "menu":
            return ["off"] * 64, 0, 8, "menu"             # (any pad chooses)
        if self.zone == "warn":
            return [None] * 64, 0, 8, "warn"
        if self.endless():
            return self.line.settings()
        if self.heads():
            return self.head_steps() if self.shift else self.head_pads()
        rows = self.s["rows"]
        here = self.row if self.zone == "grid" else self.home_row()
        mine = rows[here]
        first = self.first_step()
        cells = ["off"] * mine["len"]
        for k, r in enumerate(rows):                  # the other notes, faint
            if k != here:
                for at, n in r["notes"].items():
                    for i in range(int(at), min(r["len"], mine["len"], int(at) + n[0])):
                        cells[i] = "other"
        for at, n in mine["notes"].items():
            for i in range(int(at), min(mine["len"], int(at) + n[0])):
                cells[i] = "on" if i == int(at) else "tail"
        if 0 <= mine["at"] < len(cells):
            cells[mine["at"]] = "play"
        for step in self.step_pads:
            if step < len(cells):
                cells[step] = "held"
        return [cells[k] if k < len(cells) else None for k in range(first, first + 32)], 0, 4, "steps"

    def first_step(self):
        return (self.at() - 1) // 32 * 32 if self.at() < LESS else 0

    def pad(self, i, down, kind):
        if kind == "steps":
            self.step_pad(i, down)
        elif not (self.refresh() or not down):
            return
        elif kind == "menu" and down and self.zone == "menu":
            self.zone_button("a", True)
            self.settle()
        elif kind == "line" and down:
            self.line.tap(i)
        elif not self.heads():                            # (another kind of sequencer came up in between)
            self.head_held, self.span, self.chord, self.chorded = None, [], [], False
        elif kind == "heads":
            self.head_pad(i, down)
        elif kind == "headsteps":
            self.head_step_pad(i, down)

    # ---- the Launchpad's Drums button, on this page: the menu, and round what it offers
    def menu_round(self):
        if not self.refresh():
            return
        if self.zone == "menu":
            self.pick = (self.pick + 1) % len(self.modes())
        elif self.zone == "warn":
            self.zone, self.pick = "menu", (self.pick + 1) % len(self.modes())
        else:
            self.let_go()
            self.last = (self.row, self.pos) if self.zone == "grid" else self.last
            self.zone, self.pick, self.from_pads = "menu", self.mode(), True

    def settle(self):
        """The menu was opened from the Launchpad and is done: back to work, not to the mode box."""
        if self.from_pads and self.zone not in ("menu", "warn"):
            self.from_pads = False
            self.refresh(now=True)
            if self.heads() and not self.endless():
                self.set_knob(self.knob)
            else:
                self.to_grid()

    # ---- the playheads on a Launchpad: the top row picks one (1-4) and turns them on and off (5-8), the second row
    #      is the picked one's settings, eight at a time. Shift: the steps, as many rows as the pattern needs
    def knobs(self):
        return list(COL_KEYS.values()) + [k for tab in (PANEL if self.s["kind"] == "synth" else DRUM_PANEL) for k in tab]

    def set_knob(self, i):
        """A setting of the picked playhead: the cursor on the screen goes to it too."""
        keys = self.knobs()
        self.knob = max(0, min(len(keys) - 1, i))
        key = keys[self.knob]
        col = next((c for c, k in COL_KEYS.items() if k == key), None)
        self.hold_a = self.hold_x = None
        if col is not None:
            self.zone, self.col = "heads", col
        else:
            tabs = PANEL if self.s["kind"] == "synth" else DRUM_PANEL
            self.zone, self.tab = "panel", next(t for t, names in enumerate(tabs) if key in names)
            self.item = tabs[self.tab].index(key)

    def head_pads(self):
        hs, first, n = self.heads(), self.knob // 8 * 8, len(self.knobs())
        cells = ["head%d" % i if i == self.head else "dim%d" % i for i in range(4)]
        cells += ["head%d" % i if h["on"] else "dim%d" % i for i, h in enumerate(hs)]
        cells += ["set" if k < n else None for k in range(first, first + 8)]
        return cells, 8 + self.knob - first, 2, "heads"

    def head_pad(self, i, down):
        if not down:
            if i == self.head_held:
                self.head_held, self.span = None, []
        elif i < 4:
            self.head, self.head_held, self.span = i, i, []
            self.set_knob(self.knob)
        elif i < 8:
            self.send("head", n=i - 4, what="on", to=0 if self.heads()[i - 4]["on"] else 1, undo=True)
        elif self.knob // 8 * 8 + i - 8 < len(self.knobs()):
            self.set_knob(self.knob // 8 * 8 + i - 8)

    def pad_dpad(self, x, y, repeat):
        """The Launchpad's arrows on the playheads: left / right another setting, up / down changes it. False: as the Brick's."""
        if not self.refresh() or self.endless() or not self.heads() or self.zone in ("menu", "warn"):
            return False
        keys = self.knobs()
        if x:
            self.set_knob((self.knob + x) % len(keys))
        elif y:
            self.set_knob(self.knob)
            key = keys[self.knob]
            if key in ("c1", "c2", "ec"):                 # a curve: on along the picker's rows
                shapes = [c for line in PICKER for c in line]
                to = max(0, min(len(shapes) - 1, shapes.index(self.heads()[self.head][key]) + y))
                if shapes[to] != self.heads()[self.head][key]:
                    self.head_send(key, shapes[to], undo=not repeat)
            else:
                self.hold_a = {"saved": True} if repeat else {}
                self.value_change(key, 0, y)
                self.hold_a = None
        return True

    def lane_row(self):
        """The lane the steps are of while the cursor is off the grid: the drum or note last played."""
        if self.s["kind"] == "drum":
            return max(0, min(len(self.s["rows"]) - 1, self.sound.lane))
        return next((i for i, r in enumerate(self.s["rows"]) if r["id"] == self.touched), self.home_row())

    def head_steps(self):
        r, h, length = self.s["rows"][self.lane_row()], self.heads()[self.head], self.s["length"]
        cells = ["set" if h["start"] <= k < h["start"] + h["size"] else "off" for k in range(length)]
        for s in r["notes"]:
            if int(s) < length:
                cells[int(s)] = "on"
        for i, k in enumerate(self.playhead_steps()):
            if 0 <= k < length:
                cells[k] = "head%d" % i
        return cells, 0, max(2, min(8, (length + 7) // 8)), "headsteps"

    def head_step_pad(self, i, down):
        """A tap: the step on or off, for the drum or note last played. Two held: the picked playhead's box is from one to the other."""
        if down:
            if i < self.s["length"]:
                self.chord.append(i)
            if len(self.chord) > 1:
                self.head_send("span", [min(self.chord), max(self.chord) + 1], undo=not self.chorded)
                self.chorded = True
        elif i in self.chord:
            self.chord.remove(i)
            if not self.chorded:
                keep, self.row = self.row, self.lane_row()
                if i < self.s["rows"][self.row]["len"]:
                    self.send("toggle", step=i)
                    self.last = (self.row, i + 1)
                self.row = keep
            self.chorded = self.chorded and bool(self.chord)

    # ---- the steps on the piano roll
    def step_pad(self, i, down):
        """A step's pad, on the lane the cursor is on (32 steps in the four rows). While it is held everything on the step is
        heard. On an empty step a press puts a note there (the notes held on the pads, or the lane's). Where only other notes
        are, a quick tap adds the lane's and a longer hold just listens. On the lane's own note a quick tap takes it off; held,
        the d-pad is its velocity (up / down) and chance (left / right)."""
        if not down:
            step = next((k for k, held in self.step_pads.items() if held["pad"] == i), None)
            if step is None:
                return
            held = self.step_pads.pop(step)
            self.hush(held)
            tap = time.monotonic() - held["since"] < TAP
            if tap and held["take_off"] and not any(h["used"] for h in held["notes"]):
                self.each(held, lambda h, undo: self.send("toggle", step=h["start"], undo=undo))
            elif tap and held["add"] and self.refresh():
                self.put(step, [self.row])
            self.hold_b = next((x["notes"][-1] for x in reversed(self.step_pads.values()) if x["notes"]), None)
            return
        if not self.refresh():
            return
        if self.zone != "grid":
            self.to_grid()
        rows, step, here = self.s["rows"], self.first_step() + i, self.row
        if step >= rows[here]["len"]:
            return

        def on_it(k):
            """The note of row k on this step, one that starts here before one still going."""
            notes = rows[k]["notes"]
            if step >= rows[k]["len"]:
                return None
            if str(step) in notes:
                return step, notes[str(step)]
            return next(((int(at), n) for at, n in notes.items() if int(at) < step < int(at) + n[0]), None)

        there = {k: found for k, found in ((k, on_it(k)) for k in range(len(rows))) if found}
        mine = there.get(here)
        busy = {(h["row"], h["start"]) for held in self.step_pads.values() for h in held["notes"]}
        if mine and (here, mine[0]) in busy:
            return                                    # (held on another pad already)
        self.hold_a = self.hold_x = None
        new = not there
        ids = set(self.playing_pads())
        to = [k for k in range(len(rows)) if rows[k]["id"] in ids]
        notes = []
        if new:
            notes = self.put(step, to or [here])
        elif mine:
            notes = [self.held(*mine)]
        self.pos = step + 1
        self.last = (here, self.pos)
        held = {"pad": i, "notes": notes, "take_off": bool(mine), "add": bool(there) and not mine,
                "since": time.monotonic(), "sounds": []}
        self.step_pads[step] = held
        self.hold_b = notes[-1] if notes else self.hold_b
        for k, (_at, n) in there.items():             # (a new one is heard as it is put down)
            if self.s["kind"] == "synth":
                self.sound.e.note_on(rows[k]["id"], n[1] or 127)
                held["sounds"].append((self.sound.e.drums.m, rows[k]["id"]))
            else:
                self.sound.e.audition(rows[k]["id"], n[1] or 127)

    def put(self, step, to):
        """A new note on this step of each of these rows, at the velocity last used here (one undo step)."""
        here, rows, notes = self.row, self.s["rows"], []
        vel = self.last_vel.get(self.s["slot"], 127)
        for k in to:
            if step < rows[k]["len"]:
                self.row = k
                self.send("toggle", step=step, undo=not notes)
                if vel != 127:
                    self.send("vel", step=step, to=vel, undo=False)
                notes.append(self.held(step, [1, vel, 0, "100%"]))
        self.row = here
        return notes

    def each(self, held, do):
        """do(note, whether it is an undo step of its own) for every note of a held step; the cursor stays on its lane."""
        here = self.row
        for k, h in enumerate(held["notes"]):
            self.row = h["row"]
            do(h, k == 0)
        self.row = here

    def hush(self, held):
        for m, note in held["sounds"]:
            m.note_off(note)
        held["sounds"] = []

    def drop_steps(self):
        """The held steps are let go, nothing is taken off."""
        for held in self.step_pads.values():
            self.hush(held)
        self.step_pads.clear()

    def lane_step(self, way):
        """The next lane: a drum's (right: the next drum) or a synth's (right: the next note up)."""
        if not self.refresh() or self.step_pads:
            return
        if self.zone != "grid":
            self.to_grid()
        n, drum = len(self.s["rows"]), self.s["kind"] == "drum"
        self.row = (self.row + way) % n if drum else max(0, min(n - 1, self.row - way))
        if drum and self.row < 16:
            self.sound.lane = self.row
            self.sound.e.audition(self.row, 100)

    def lane_to(self, note, recording=False):
        """A drum or note was played on the pads: the steps are of that one now. With a playhead's pad held: its box is from the
        lowest to the highest one played."""
        if not self.refresh() or self.endless():
            return
        if self.heads():
            self.touched = note
            if self.head_held is not None:
                first = not self.span
                self.span.append(note)
                self.head_send("rows", [min(self.span), max(self.span)], undo=first)
        elif not recording and self.s["kind"] == "synth" and self.zone == "grid" and not (self.hold_a or self.hold_b or self.hold_x):
            self.row = next((i for i, r in enumerate(self.s["rows"]) if r["id"] == note), self.row)

    def __init__(self, sound):
        self.sound = sound
        self.step_pads = {}             # the steps held on a Launchpad: step -> what is being changed
        self.playing_pads = lambda: []  # (main.py: the notes held on it)
        self.shift = False              # the Launchpad's shift is down (main.py says)
        self.from_pads = False          # the menu was opened from it
        self.knob = 0                   # the playheads' setting its arrows change
        self.head_held, self.span = None, []               # a playhead's pad held, and the notes played with it
        self.chord, self.chorded = [], False               # steps held with shift, and whether they made a box
        self.touched = None             # the note last played on the pads
        self.lane = None                # the picked drum, when it was last looked at
        self.line = endlessview.Line(sound)
        self.controller = lambda: False  # (main.py: whether a Launchpad or keyboard is plugged in)
        self.s = None                   # the sequencer as it is now (sequence.state)
        self.fresh = 0.0                # when it was last looked at
        self.row = self.pos = 0         # pos 1-64: the steps; LESS / MORE: the row's - and +
        self.key = self.pattern = self.on_id = None
        self.fonts = None
        self.hold_a = self.hold_b = self.hold_x = None     # the note a held A, B or X is working on
        self.y_held = [False, False]                       # Y held, and whether B / X was used with it (Y alone: the zoom)
        self.x_tap = 0                  # when X went down, while it can still be a tap
        self.zoom = False               # Y: the rows half as high, twice as many on the screen
        self.last_vel = {}              # per slot: the velocity last set with B + up / down (new notes start there)

    def refresh(self, now=False):
        """What there is to draw (looked at afresh after an edit, else thirty times a second). False: no instrument."""
        e = self.sound.e
        if e.slot is None or not e.slots[e.slot] or not e.drums:
            self.s, self.text = None, None
            return False
        if now or self.s is None or time.monotonic() - self.fresh > 0.03:
            self.fresh = time.monotonic()
            text = json.dumps(sequence.state(self.sound))
            if text != self.text or self.s is None:
                self.s, self.text = json.loads(text), text
        key = (self.s["kind"], self.s["slot"])
        if key == self.key and self.s["pattern"] != self.pattern:     # another pattern: stay on the same note
            self.row = next((i for i, r in enumerate(self.s["rows"]) if r["id"] == self.on_id), self.row)
        self.pattern = self.s["pattern"]
        if key != self.key:             # another instrument: start on its first step
            self.key = key
            rows = self.s["rows"]
            self.row = next((i for i, r in enumerate(rows) if r["id"] == self.s["home"]), 0)
            self.pos = 1
            self.zone, self.last, self.lane = "grid", None, None
            self.drop_steps()
            self.head_held, self.span, self.chord, self.touched = None, [], [], None
        if self.s["kind"] == "drum" and self.sound.lane != self.lane and not (self.hold_a or self.hold_b or self.hold_x):
            self.lane = self.sound.lane     # another drum was picked (hit on the pads): the cursor goes to it
            if self.zone == "grid":
                self.row = self.lane
        if self.zone in ("heads", "panel") and not self.s.get("heads") or self.zone == "speed" and self.endless():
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
        self.do(dict(more, op=op, id=r["id"], kind=self.s["kind"]))

    def do(self, msg):
        sequence.command(self.sound, msg)
        self.fresh = 0.0

    # ---- the buttons
    def let_go(self):
        self.line.let_go()
        self.hold_a = self.hold_b = self.hold_x = self.sizing = None
        self.drop_steps()
        self.head_held, self.span, self.chord, self.chorded = None, [], [], False
        if self.zone in ("menu", "warn") and self.from_pads:
            self.zone, self.from_pads = "top", False
        self.y_held, self.x_tap = [False, False], 0

    def button(self, name, down, select):
        """A press or a release. "back": B was a plain press (main.py decides whether to leave the page);
        "release": B was on a note and let go unused."""
        self.sizing = None
        if not self.refresh():
            return "back" if name == "b" and down else None
        if self.endless() and self.zone in ("grid", "heads", "panel"):
            self.zone = "grid"
            if not down:
                return None
            if name == "x" and not self.line.entering():
                if not select:
                    self.zone = "top"
                return None
            return self.line.button(name)
        if name in ("l1", "r1"):                      # B held on a note: its random range
            if down:
                self.wander(1 if name == "r1" else -1)
            return None
        if name == "x":                               # X tapped: to the playheads / the mode box, again: back
            if down:
                self.x_tap = 0 if select or self.y_held[0] else time.time()
            elif self.x_tap and time.time() - self.x_tap < 0.4:
                self.x_tap, self.hold_x = 0, None
                self.to_top() if self.zone == "grid" else self.to_grid()
                return None
        if name in ("a", "b", "x") and self.zone != "grid":
            if not (down and name == "x" and select):
                self.zone_button(name, down)
                if down:
                    self.settle()
            return None
        if name == "y":                               # held + B copies the step, + X pastes it; alone: the zoom
            if down:
                self.y_held = [True, self.hold_x is not None]
                self.x_tap = 0
            elif self.y_held[0]:
                self.y_held[0] = False
                if not self.y_held[1]:
                    self.zoom = not self.zoom
            return None
        if down and name in ("b", "x") and self.y_held[0]:
            self.y_held[1] = True
            self.step_copy(paste=name == "x")
            return None
        if name == "x":
            if down:
                self.x_down()
            else:
                self.hold_x = None
        elif name == "a":
            if down:
                self.a_down(select)
            else:
                self.a_up()
        elif name == "b":
            if down:
                if not self.b_down():
                    return "back"
            elif self.hold_b and self.b_up():
                return "release"
        return None

    def dpad(self, x, y, select=False, repeat=False):
        self.x_tap = 0                                # (X was held for the d-pad, not tapped)
        if not self.refresh():
            return
        if self.endless() and self.zone == "grid":
            self.line.dpad(x, y, select)
            return
        if self.step_pads:                            # steps held on the Launchpad: all of them change
            def change(h, first):
                h["saved"] = h.get("saved") or not first      # (all the notes of a step: one undo step)
                self.hold_b = h
                self.shape(x, y)
            for held in list(self.step_pads.values()):
                self.each(held, change)
            return
        if select:                                    # Select + left / right: the pattern; + up: a copy of it
            if x:
                self.do({"op": "pattern", "d": x})
            elif y > 0 and not repeat:
                self.do({"op": "copy"})
            return
        if self.move(x, y):
            drum = self.s["kind"] == "drum" and self.row < 16
            if drum:
                self.sound.lane = self.row            # picks that drum and plays it
            if self.hold_a:
                self.send("hear")                     # (a note carried to another row: heard, also while it plays)
            elif drum:
                self.sound.e.audition(self.row, 100)

    def undo(self, redo=False):
        self.do({"op": "redo" if redo else "undo"})

    def state(self):
        """What the screen would show: drawn again only when this changes."""
        if not self.refresh():
            return ("roll", None)
        if self.endless():
            return self.line.state() + (self.zone, self.pick)
        return ("roll", self.text, self.row, self.pos, self.hold_b and self.hold_b["start"], self.zoom, self.zone,
                self.head, self.col, self.item, self.tab, self.pick, self.hold_a is None, self.hold_x is None,
                self.y_held[0], self.playhead_steps())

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
            self.sizing = None if every else (self.row, pos, time.time() + 0.35)      # (held: it goes on)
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

    def tick(self):
        """A held on - or +: the row goes on getting shorter or longer, as fast as the d-pad repeats."""
        if self.sizing and time.time() > self.sizing[2]:
            row, pos, _ = self.sizing
            if self.zone != "grid" or not self.refresh() or self.endless() or (self.row, self.at()) != (row, pos):
                self.sizing = None
            else:
                self.send("len", d=1 if pos == MORE else -1, all=False)
                self.sizing = (row, pos, time.time() + 0.09)

    def a_up(self):
        h, self.hold_a = self.hold_a, None
        if not h:
            return
        rows = self.s["rows"]
        if h["to_row"] >= len(rows):                          # (another instrument came up while it was held)
            return
        row = rows[h["to_row"]]
        if (row["id"], h["to"]) != (h["id"], h["start"]):     # dropped somewhere else
            self.do({"op": "move", "kind": self.s["kind"], "id": row["id"], "step": h["to"], "from_id": h["id"],
                     "from": h["start"]})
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

    def draw(self, screen, _what=None):
        if self.s is None:
            screen.fill((0, 0, 0))
            draw.top_bar(screen, "INSTR")
            return
        if self.fonts is None:
            self.fonts = [pygame.font.Font(None, s) for s in (28, 30, 72, 22, 48, 34)]
        if self.endless():
            self.line.draw(screen)
            self.draw_modebox(screen)
            self.draw_menus(screen)
            return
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
        draw.top_bar(screen, "INSTR")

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
        for k, line in enumerate(hints.pick(("A: STEP ON / OFF   HOLD A + D-PAD: MOVE   HOLD X + " + ("L / R: LENGTH, U / D: RATCHET" if synth else "UP / DOWN: RATCHET"),
                                  ("HOLD B + U/D: VELOCITY  L/R: CHANCE  L1/R1: RANDOM  SELECT + L3/R3: UNDO / REDO" if synth else
                                  "HOLD B + UP / DOWN: VELOCITY  HOLD B + L / R: CHANCE  SELECT + L3 / R3: UNDO / REDO"),
                                  "SELECT + LEFT / RIGHT: PATTERN  UP: COPY  A ON - / +: 16 STEPS  Y: ZOOM  START: PLAY"), hints.STEPS)):
            if zone == "speed":
                line = ("HOLD A + D-PAD: SLOWER / FASTER", "B: BACK TO THE NOTES", "")[k]
            elif zone in ("top", "menu") and not hints.up():
                line = ("A: OPEN" + ("   LEFT: SPEED" if zone == "top" else ""), "B: BACK TO THE NOTES", "")[k]
            elif zone == "menu":
                line = (hints.MENU + ("",))[k]
            _bitmap(screen, 12, 692 + k * 24, line, (255, 255, 255) if k < 2 else (150, 150, 150), 2)
        self.draw_menus(screen)

    def draw_modebox(self, screen):
        if not self.endless():                      # the pattern's speed, left of it (ENDLESS has its own RATE)
            here = self.zone == "speed"
            box = pygame.Rect(680, 1, 164, 27)
            screen.fill((0, 0, 0), box)
            pygame.draw.rect(screen, MENU_WHITE, box, 0 if here else 2)
            cw(screen, box.x + 9, box.y + 6, "SPEED " + self.s["speed"], (0, 0, 0) if here else MENU_WHITE, 8, 2)
        here = self.zone == "top"
        box = pygame.Rect(852, 1, 166, 27)          # (small, at the right end of the strip of words)
        screen.fill((0, 0, 0), box)
        if here:
            pygame.draw.rect(screen, MENU_WHITE, box)
        else:
            pygame.draw.rect(screen, MENU_WHITE, box, 2)
        ink = (0, 0, 0) if here else MENU_WHITE
        cw(screen, box.x + 9, box.y + 6, MODES[self.mode()], ink, 8, 2)
        pygame.draw.polygon(screen, ink, [(box.right - 20, box.y + 10), (box.right - 8, box.y + 10), (box.right - 14, box.y + 18)])

    def draw_menus(self, screen):
        if self.zone == "menu":
            box = pygame.Rect(718, 30, 300, 8 + 52 * len(self.modes()))
            screen.fill((0, 0, 0), box)
            pygame.draw.rect(screen, (110, 110, 110), box, 2)
            for k, word in enumerate(self.modes()):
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
        draw.top_bar(screen, "INSTR")
        self.draw_modebox(screen)
        which, queued = "P%d" % (self.s["pattern"] + 1), self.s["queued"]
        if queued is not None and queued != self.s["pattern"]:
            which += " > %d" % (queued + 1)
        wide = cw(screen, 0, 0, which, 0, 8, 2, draw=False)
        cw(screen, 670 - wide, 8, which, PILL, 8, 2)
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
                "speed": ("HOLD A + D-PAD: SLOWER / FASTER", "B: BACK TO THE NOTES"),
                "top": ("A: OPEN   LEFT: SPEED", "B: BACK TO THE NOTES"),
                }.get(zone, ("A: OPEN", "B: BACK TO THE NOTES"))
        held = self.holding_hint(zone)                   # something held: the lines say what the d-pad does now
        if held:
            hint = held[::-1] if zone in ("heads", "panel") else held
        else:                                            # (a Launchpad's turn: what its pads do here)
            pads = {"grid": hints.HEADS, "menu": hints.MENU, "heads": hints.HEADS, "panel": hints.HEADS}.get(zone)
            if pads:
                hint = hints.pick(hint, pads[::-1] if zone in ("heads", "panel") else pads)
        for k, line in enumerate(hint[::-1] if zone in ("heads", "panel") else hint):
            _bitmap(screen, 12, 716 + k * 26, line, (255, 255, 255) if k == 0 else (150, 150, 150), 2)
