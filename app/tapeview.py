"""The TAPE section: the 8 tracks, the picked track zoomed, and the inputs (L1 / R1 goes round them).

A splice (Select + A: back to the start). B copy, X cut: held + left / right takes more, let go does it (Select + X:
loop on / off). Y drops; held + up / down zooms. Start plays, Select + Start records. Left / right moves the tape by the
grid (Select: a bar), up / down picks a track (Select: finer / coarser grid). Select + L1 / R1: in / out point,
Select + L2: both gone. L3 arms; Select + L3 / R3 undo / redo."""
import time

import pygame

import canvas
import tape
import tapedraw
from draw import Silk, _words, top_bar

WHITE, DIM, BEAT, OFF, PILL = (255, 255, 255), (143, 166, 124), (52, 66, 31), (34, 43, 22), (232, 185, 35)

HINTS = ("A: SPLICE   B: COPY   X: CUT   Y: DROP   Y + UP / DOWN: ZOOM",
         "L3: ARM     SELECT +   A: START   X: LOOP   L1 / R1: IN OUT   L2: CLEAR")
INPUT_HINTS = ("UP / DOWN: TRACK   LEFT / RIGHT: BOX   A: MONO / STEREO", "HOLD A + UP / DOWN: CHANGE THE INPUT")


def hint_lines(screen, lines):
    for k, line in enumerate(lines):
        _words(screen, 20, 714 + k * 26, line, WHITE if k == 0 else (150, 150, 150), 2)


class Tape:
    """What the three pages share: where the tape is, the zoom, and the buttons."""

    def __init__(self, sound):
        self.sound, self.e = sound, sound.e
        self.pos, self.zoom = 0.0, 2
        self.canvas = canvas.Canvas()
        self.said, self.until = "", 0.0
        self.holding = None                  # "copy" / "cut" while B / X is held
        self.asking = False                  # a drop of several tracks: Y again does it
        self.y_down, self.y_used = False, False
        self.glide = None

    # ---- the tape

    @property
    def step(self):
        return 1 / tape.GRIDS[self.sound.grid][1]

    def say(self, words, seconds=4.0):
        self.said, self.until = words, time.monotonic() + seconds

    def message(self):
        return self.said.upper() if time.monotonic() < self.until else ""

    def tick(self):
        e = self.e
        if self.glide:
            a, b, began = self.glide
            length = min(0.9, 0.3 + 0.04 * abs(b - a) ** 0.5)
            f = min(1.0, (time.monotonic() - began) / length)
            if e.playing:
                self.glide = None
            else:
                e.set_beats(a + (b - a) * f * f * (3 - 2 * f))
                if f >= 1.0:
                    self.glide = None
        self.pos = e.beats()

    def glide_to(self, which):
        """To the start (0) or end (1) of the box just copied, cut or dropped."""
        e = self.e
        if e.last_edit and not e.playing:
            to = e.last_edit[which] / e.frames_per_beat()
            if abs(to - e.beats()) > 1e-6:
                self.glide = (e.beats(), to, time.monotonic())

    def move(self, way, size):
        """By whole steps of `size` beats, landing on a line."""
        here = self.glide[1] if self.glide else self.e.beats()
        self.glide = None
        n = int(here / size + 1e-3) + way
        if way < 0 and abs(here / size - round(here / size)) > 1e-3:
            n += 1
        self.e.set_beats(min(max(0.0, n * size), self.e.tape_beats))
        self.pos = self.e.beats()

    def record(self):
        e = self.e
        if e.recording:
            with e.lock:
                e.recording = False
        elif not e.device:
            self.say("NO AUDIO DEVICE TO RECORD FROM")
        else:
            def go():
                e.set_recording(True)
                if self.click:
                    self.click.follow()
            if not (self.click and self.click.count_in(go)):
                go()

    outside = staticmethod(lambda: False)                    # (both from main.py: whether INPUT is on USB,
    click = None                                             #  and the metronome)

    def arm(self):
        e = self.e
        if not e.recording:
            e.arm_extra ^= {e.armed - 1}
            e.select_arms = not e.arm_extra              # none armed: the picked track records
            self.say("TRACK %d %s" % (e.armed, "ARMED" if (e.armed - 1) in e.arm_extra else "DISARMED"), 2)

    def pick(self, way):
        e = self.e
        if e.recording and not e.arm_extra:
            return                                       # (the recording stays on the track it started on)
        with e.lock:
            e.armed = max(1, min(8, e.armed + way))

    def who(self):
        ts = sorted(t + 1 for t in self.e.armed_tracks())
        return "ALL TRACKS" if len(ts) == 8 else "TRACK %d" % ts[0] if len(ts) == 1 else "TRACKS " + ",".join(map(str, ts))

    def came_from(self):
        """Where what was copied or cut was."""
        ts = [t for t in self.e.clip_tracks if t < 8]                 # (8 and up: right channels)
        if len(ts) == 1:
            return "TRACK %d%s" % (ts[0] + 1, " (STEREO)" if self.e.clip_stereo() else "")
        return "TRACKS " + ", ".join(str(t + 1) for t in ts)

    def beats_text(self, beats):
        if beats >= 4 and abs(beats / 4 - round(beats / 4)) < 0.01:
            bars = round(beats / 4)
            return "%d BAR%s" % (bars, "" if bars == 1 else "S")
        return "%g BEAT%s" % (round(beats, 2), "" if abs(beats - 1) < 0.01 else "S")

    def place(self):
        """The head's place: bar, beat, sixteenth."""
        beats = self.e.beats()
        bar = int(beats / tape.BEATS_PER_BAR + 1e-9)
        within = max(0.0, beats - bar * tape.BEATS_PER_BAR)
        beat = int(within / tape.BEAT_UNIT + 1e-9)
        return "%03d.%d.%d" % (bar + 1, beat + 1, int((within - beat * tape.BEAT_UNIT) * 4 + 1e-9) + 1)

    def edit(self, name):
        e, at = self.e, self.place()
        if e.recording:
            self.say("STOP RECORDING FIRST")
        elif name == "splice":
            done = e.splice(False)
            self.say("SPLIT %s AT %s" % (self.who(), at) if done == "added" else
                     "JOINED BACK TOGETHER ON %s" % self.who() if done == "removed" else "NO BOX HERE TO SPLIT", 2)
        elif name in ("copy", "cut"):
            beats = e.copy() if name == "copy" else e.cut()
            if beats:
                self.glide_to(0)
            self.say("%s %s FROM %s" % ("COPIED" if name == "copy" else "CUT", self.beats_text(beats), self.came_from()) if beats
                     else "NOTHING HERE TO %s" % name.upper())
        elif name == "drop":
            if e.clip is not None and e.clip_parts() > 1 and not self.asking:
                self.asking = True
                self.say("DROP AGAIN: %d TRACKS" % e.clip_parts(), 30)
                return
            self.asking = False
            done = e.drop(insert=False, merged=False)
            if isinstance(done, list):
                self.glide_to(1)
                self.say("DROPPED ON TRACK %d AT %s" % (done[0] + 1, at) if len(done) == 1
                         else "DROPPED ON TRACKS %d-%d AT %s" % (done[0] + 1, done[-1] + 1, at))
            else:
                self.say(done)

    # ---- the buttons (the three pages have the same ones, but for the inputs' d-pad and A)

    def available(self):
        return True

    def let_go(self):
        if self.holding:
            self.e.end_selection()
            self.holding, self.until = None, 0.0
        self.y_down, self.asking = False, False

    def undo(self, redo=False):
        e = self.e
        ok = (e.redo() if hasattr(e, "redo") else False) if redo else e.undo()
        self.say(("REDONE" if redo else "UNDONE") if ok else "NOTHING TO %s" % ("REDO" if redo else "UNDO"), 2)

    def button(self, name, down, select=False):
        e = self.e
        if name in ("b", "x") and self.holding == {"b": "copy", "x": "cut"}[name] and not down:
            what, self.holding, self.until = self.holding, None, 0.0
            self.edit(what)
        elif name == "y":
            if down and not select:
                self.y_down, self.y_used = True, False
            elif not down and self.y_down:
                self.y_down = False
                if not self.y_used:
                    self.edit("drop")
        elif not down:
            return
        elif name == "a":
            if select:
                self.glide = None
                e.set_beats(0.0)
            else:
                self.edit("splice")
        elif name == "x" and select:
            e.toggle_loop()
            self.say("LOOP ON" if e.loop_on else "LOOP OFF", 2)
        elif name in ("b", "x") and not select:
            if e.recording:
                self.say("STOP RECORDING FIRST")
            elif not self.holding:
                self.holding = "copy" if name == "b" else "cut"
                e.begin_selection()
                self.say("MOVE TO TAKE MORE PIECES, LET GO TO %s" % self.holding.upper(), 30)

    def point(self, which):
        """Select + L1 / R1 / L2: the in or out point where the head is, or both gone."""
        if which == "clear":
            self.e.clear_region()
            self.say("IN/OUT POINTS CLEARED", 2)
        else:
            self.e.set_loop_point(which, self.e.beats())
            self.say("%s POINT AT %s" % (which.upper(), self.place()), 2)

    def dpad(self, x, y, select=False, repeat=False):
        if self.y_down:
            if y and not repeat:
                self.y_used = True
                self.zoom = max(0, min(len(tape.ZOOMS) - 1, self.zoom + y))
            return
        if select:
            if x:
                self.move(x, tape.BEATS_PER_BAR)
            elif y and not repeat:
                self.sound.grid = max(0, min(len(tape.GRIDS) - 1, self.sound.grid + y))
                self.say("GRID %s" % tape.GRIDS[self.sound.grid][0])
            return
        if x:
            self.move(x, self.step)
        if y and not self.holding:
            self.pick(-y)


class Page:
    """One of the three: how it looks."""

    def __init__(self, tape_, kind):
        self.tape, self.kind = tape_, kind

    def __getattr__(self, name):                 # (the buttons are the tape's)
        return getattr(self.tape, name)

    def state(self):
        t, e = self.tape, self.tape.e
        return (self.kind, round(t.pos, 4), t.zoom, t.sound.grid, t.message(), e.playing, e.recording, e.armed,
                tuple(sorted(e.arm_extra)), tuple(tuple(tuple(r[:2]) for r in e.regions[n]) for n in range(8)),
                e.loop_region(), e.loop_on, e.sel_anchor)

    def draw(self, screen, what):
        (tapedraw.tracks if self.kind == "tracks" else tapedraw.zoomed)(self.tape.canvas, self.tape)
        self.tape.canvas.show(screen)
        if self.kind == "tracks":
            screen.fill((0, 0, 0), (0, 0, 1024, 29))
            top_bar(screen, "TAPE")
        hint_lines(screen, HINTS)


class Inputs:
    """A line per track: mono / stereo, then what each side records. Up / down picks a track, left / right a box; A swaps
    mono / stereo; A held + up / down changes an input."""

    def __init__(self, tape_):
        self.tape, self.e = tape_, tape_.e
        self.row, self.col, self.hold, self.sure = 0, 0, False, None
        self.fonts = None

    def __getattr__(self, name):
        return getattr(self.tape, name)

    def choices(self, stereo):
        """The outside input (a USB interface) is there while SETTINGS > INPUT is on USB."""
        import audio
        return [x for x in self.e.track_input_choices(stereo=stereo) if x is None or x < audio.EXT_IN or self.tape.outside()]

    def rows(self):
        e, out = self.e, []
        for t in range(8):
            src = e.source(t)
            sides = list(src) if isinstance(src, tuple) else [src]
            heard = bool(e.regions[t] or e.regions[t + 8])
            out.append((t, t in e.stereo, tuple(e.channel_name(c) for c in sides), heard))
        return out

    def step_input(self, t, side, way):
        e = self.e
        with e.lock:
            stereo = t in e.stereo
            choices, now = self.choices(stereo), e.source(t)
            if not choices:
                return
            sides = list(now) if isinstance(now, tuple) else [now]
            side = min(side, len(sides) - 1)
            i = choices.index(sides[side]) if sides[side] in choices else 0
            sides[side] = choices[max(0, min(len(choices) - 1, i + way))]
            e.inputs[t] = sides if stereo else "mix" if sides[0] is None else sides[0]
            e.dirty.add(-1)

    def set_mode(self, t):
        e = self.e
        if not e.set_stereo(t, t not in e.stereo):
            return
        with e.lock:
            choices = self.choices(t in e.stereo)
            now = e.source(t)
            sides = list(now) if isinstance(now, tuple) else [now]
            if choices and any(c not in choices for c in sides):
                e.inputs[t] = choices[:2] if t in e.stereo else "mix" if choices[0] is None else choices[0]
            e.dirty.add(-1)

    def let_go(self):
        self.hold, self.sure = False, None
        self.tape.let_go()

    def button(self, name, down, select=False):
        if name != "a":
            if name != "b" and name != "x":
                self.tape.button(name, down, select)
            return
        if not down:
            self.hold = False
            return
        _t, stereo, ins, heard = self.rows()[self.row]
        self.col = min(self.col, len(ins))
        if self.col:
            self.hold = True
        elif stereo and heard and self.sure != self.row:
            self.sure = self.row
        else:
            self.sure = None
            self.set_mode(self.row)

    def dpad(self, x, y, select=False, repeat=False):
        if self.hold:
            if y:
                self.step_input(self.row, self.col - 1, y)
            return
        if x or y:
            self.sure = None
        self.row = max(0, min(7, self.row - y))
        self.col = max(0, min(len(self.rows()[self.row][2]), self.col + x))

    def state(self):
        return ("inputs", tuple(self.rows()), self.row, self.col, self.hold, self.sure, self.e.playing)

    def draw(self, screen, what):
        if self.fonts is None:
            self.fonts = [Silk(s) for s in (26, 34)]
        small, font = self.fonts
        screen.fill((0, 0, 0))
        top_bar(screen, "TAPE")

        def text(f, words, colour, box):
            img = f.render(words, True, colour)
            if img.get_width() > box.width - 12:
                img = pygame.transform.smoothscale(img, (box.width - 12, img.get_height()))
            screen.blit(img, img.get_rect(center=box.center))

        for words, x, w in (("MODE", 150, 150), ("INPUT  /  LEFT", 312, 346), ("RIGHT", 668, 346)):
            text(small, words, DIM, pygame.Rect(x, 44, w, 28))
        rows = self.rows()
        col = min(self.col, len(rows[self.row][2]))
        for i, (t, stereo, ins, _heard) in enumerate(rows):
            y, here = 80 + i * 78, i == self.row
            text(font, "TRACK %d" % (t + 1), WHITE if here else DIM, pygame.Rect(10, y, 130, 68))
            boxes = [(pygame.Rect(150, y, 150, 68), "STEREO" if stereo else "MONO")]
            boxes += [(pygame.Rect(312 + c * 356, y, 346, 68), words) for c, words in enumerate(ins)]
            for c, (box, words) in enumerate(boxes):
                pygame.draw.rect(screen, BEAT if c else OFF, box, border_radius=12)
                text(font, words, WHITE, box)
                if here and c == col:
                    pygame.draw.rect(screen, WHITE, box.inflate(8, 8), 5, border_radius=14)
        if self.sure is not None:
            text(font, "A AGAIN: MIXES THIS TRACK'S RECORDING TO MONO", PILL, pygame.Rect(0, 712, 1024, 40))
        else:
            hint_lines(screen, INPUT_HINTS)


def pages(sound):
    """The section's three pages, in L1 / R1 order."""
    t = Tape(sound)
    return t, [Page(t, "tracks"), Page(t, "zoomed"), Inputs(t)]
