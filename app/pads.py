"""MIDI controllers plugged into the Brick's top USB port: a Launchpad (its pads lit, the notes in the synth's scale), or any keyboard
or pads. They play the instrument you are on, and record like the Brick's own buttons (record.py). Everything runs on a
thread of its own, so a note never waits for the screen."""
import collections
import glob
import os
import select
import threading
import time

import endless
from sequence import synth_shown

LENGTH = {0x80: 2, 0x90: 2, 0xA0: 2, 0xB0: 2, 0xC0: 1, 0xD0: 1, 0xE0: 2}
FIRST_DRUM = 36                                  # a keyboard's note for drum 1 (as pads and drum machines have it)
OFF, FAINT, ROOT, LIT, HIT, REC, KNOB, STEP = range(8)     # how a pad is lit: not, grey, yellow, white, green, red, blue, dark blue
HEAD = 8                                         # ... and the four playheads' colours, bright (8-11) and dark (12-15)
# the top rows on a page with something for them (app.settings: a page's settings, steps, playheads...): what lights how
CELLS = {None: OFF, "set": KNOB, "off": STEP, "other": FAINT, "on": LIT, "tail": KNOB, "held": ROOT, "play": HIT,
         **{"head%d" % i: HEAD + i for i in range(4)}, **{"dim%d" % i: HEAD + 4 + i for i in range(4)}}
# a Launchpad's square buttons: along the top, and down the right side from the top
TOP = ("up", "down", "left", "right", "session", "drums", "keys", "user")
SIDE = ("play", "record", "a", "b", "x", "y", "select", "shift")
BRICK = ("a", "b", "x", "y", "select")          # the same as the Brick's own
ARROWS = {"up": (0, 1), "down": (0, -1), "left": (-1, 0), "right": (1, 0)}
PLACES = {"session": "inst", "drums": "song", "keys": "mix", "user": "tape"}             # their sections: again, that section's next page
SHIFTED = {"session": "seqmenu", "keys": "metronome", "user": "undo"}     # ... and with shift
# the "MK3" kind (Launchpad Mini MK3, X, Pro MK3): its number in the messages that switch it over
NEWER = (("mini mk3", 0x0D), ("lpminimk3", 0x0D), ("launchpad x", 0x0C), ("lpx", 0x0C), ("pro mk3", 0x0E), ("lppromk3", 0x0E))


def cards():
    """{card number: its names} of the USB devices with a MIDI port."""
    found = {}
    try:
        with open("/proc/asound/cards") as fh:
            lines = fh.read().splitlines()
    except OSError:
        return found
    for i in range(0, len(lines) - 1, 2):
        try:
            n = int(lines[i].split("[")[0])
        except ValueError:
            continue
        if os.path.exists("/proc/asound/card%d/usbid" % n) and glob.glob("/dev/snd/midiC%dD*" % n):
            found[n] = (lines[i] + " " + lines[i + 1]).lower()
    return found


def cables(card):
    """An open file for each of its cables, to read and write."""
    fds = []
    for path in sorted(glob.glob("/dev/snd/midiC%dD*" % card)):
        while len(fds) < 8:                      # (each time it is opened it is the next cable, until there are no more)
            try:
                fd = os.open(path, os.O_RDWR | os.O_NONBLOCK)
            except OSError:
                try:
                    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
                except OSError:
                    break
            fds.append(fd)
    return fds


class Parser:
    """A MIDI cable's bytes, into messages."""

    def __init__(self):
        self.status, self.data = None, []

    def feed(self, raw):
        for b in raw:
            if b >= 0xF8:                        # (clock and the like)
                continue
            if b >= 0x80:
                self.status, self.data = b if b < 0xF0 else None, []
            elif self.status is not None:
                self.data.append(b)
                if len(self.data) == LENGTH[self.status & 0xF0]:
                    yield (self.status, self.data[0], self.data[1] if len(self.data) > 1 else 0)
                    self.data = []


class Device:
    """One thing that is plugged in, with every cable it has."""

    def __init__(self, card, name):
        self.card, self.name = card, name
        self.fds = cables(card)
        self.parsers = {fd: Parser() for fd in self.fds}
        self.kind = next((k for words, k in NEWER if words in name), None)
        self.grid = "launchpad" in name or self.kind is not None
        self.lit = {}
        if self.kind:                            # its plain mode: every pad sends its place, and lights as it is told
            self.write([0xF0, 0x00, 0x20, 0x29, 0x02, self.kind, 0x0E, 0x01, 0xF7])
        elif self.grid:
            self.write([0xB0, 0x00, 0x00])       # the older ones: all off, pads by row and column

    def write(self, data):
        done = False
        for fd in self.fds[-1:] + self.fds[:-1]:                      # (the last cable is the one for this)
            try:
                os.write(fd, bytes(data))
                done = True
                if data[0] != 0xF0:
                    break
            except OSError:
                continue
        return done

    def pad(self, note):
        """(across, up) from the bottom left, 0-7 each, or None for the round buttons."""
        if self.kind:
            up, across = divmod(note, 10)
            return (across - 1, up - 1) if 1 <= across <= 8 and 1 <= up <= 8 else None
        down, across = divmod(note, 16)
        return (across, 7 - down) if across < 8 and down < 8 else None

    def named(self, kind, number):
        """Which of the square buttons a message is about, or None."""
        if self.kind:
            if kind != 0xB0:
                return None
            up, across = divmod(number, 10)
            return TOP[across - 1] if up == 9 and 1 <= across <= 8 else SIDE[8 - up] if across == 9 and 1 <= up <= 8 else None
        if kind == 0xB0:
            return TOP[number - 104] if 104 <= number <= 111 else None
        down, across = divmod(number, 16)
        return SIDE[down] if across == 8 and down < 8 else None

    def address(self, what):
        """The first two bytes of the message that lights it."""
        if isinstance(what, tuple):
            x, y = what
            return [0x90, (y + 1) * 10 + x + 1 if self.kind else (7 - y) * 16 + x]
        if what in TOP:
            return [0xB0, TOP.index(what) + (91 if self.kind else 104)]
        i = SIDE.index(what)
        return [0xB0, (8 - i) * 10 + 9] if self.kind else [0x90, i * 16 + 8]

    def light(self, wanted):
        """{(across, up) or a button's name: how}: only what has changed is sent."""
        colours = (0, 1, 13, 3, 21, 5, 45, 47, 13, 37, 57, 21, 15, 39, 59, 23) if self.kind else (0x0C, 0x1C, 0x3E, 0x3C, 0x3C, 0x0F, 0x1D, 0x1D,
                                                                              0x3E, 0x3C, 0x0F, 0x3F, 0x1D, 0x1C, 0x0D, 0x1E)    # (older ones: green to red only)
        out = []
        for what, how in wanted.items():
            if self.lit.get(what, OFF) != how:
                self.lit[what] = how
                out += self.address(what) + [colours[how]]
        for i in range(0, len(out), 48):
            self.write(out[i:i + 48])

    def close(self):
        if self.kind:
            self.write([0xF0, 0x00, 0x20, 0x29, 0x02, self.kind, 0x0E, 0x00, 0xF7])          # back to how it was
        elif self.grid:
            self.write([0xB0, 0x00, 0x00])
        for fd in self.fds:
            try:
                os.close(fd)
            except OSError:
                pass


class Pads:
    def __init__(self, app):
        self.app, self.sound = app, app.sound
        self.devices = {}
        self.held = {}                           # (card, pad or note) -> what it is playing
        self.octave = 0                          # shift + up / down: the synths' pads
        self.pressed = {}                        # the square buttons that are down -> what they do until they are let go
        self.asked = collections.deque()         # for the app's own loop (do_asked)
        self.settings = None                     # the page's settings (app.settings), as of the app's last time round
        self.stopped = False
        self.thread = threading.Thread(target=self.run, name="pads", daemon=True)
        self.thread.start()

    @property
    def connected(self):
        return bool(self.devices)

    # ---- the thread
    def run(self):
        looked = lights = 0.0
        while not self.stopped:
            try:
                now = time.monotonic()
                if now - looked > 1.0:
                    looked = now
                    self.look()
                fds = {fd: d for d in list(self.devices.values()) for fd in d.fds}
                if not fds:
                    time.sleep(0.25)
                    continue
                ready, _w, _x = select.select(list(fds), [], [], 0.03)
                for fd in ready:
                    self.read(fds[fd], fd)
                if time.monotonic() - lights > 0.03:
                    lights = time.monotonic()
                    self.lights()
            except Exception as err:             # noqa: BLE001 (a note that goes wrong must not end the thread)
                print("pads:", type(err).__name__, err, flush=True)
                time.sleep(0.05)
        for d in list(self.devices.values()):
            d.close()

    def look(self):
        """What has been plugged in or taken out."""
        there = cards()
        for card in [c for c, d in self.devices.items() if there.get(c) != d.name]:
            self.gone(card)
        for card, name in there.items():
            if card not in self.devices:
                d = Device(card, name)
                if d.fds:
                    self.devices[card] = d
                    print("pads: %s" % " ".join(name.split()), flush=True)

    def gone(self, card):
        d = self.devices.pop(card)
        for key in [k for k in self.held if k[0] == card]:
            self.up(key)
        for name in list(self.pressed):
            self.square(name, False)
        d.close()
        print("pads: %s unplugged" % d.name.split("]")[0].split("[")[-1].strip(), flush=True)

    def read(self, d, fd):
        try:
            raw = os.read(fd, 256)
        except BlockingIOError:
            return
        except OSError:
            raw = b""
        if not raw:
            self.gone(d.card)
            return
        for status, note, value in d.parsers[fd].feed(raw):
            kind = status & 0xF0
            name = d.named(0x90 if kind == 0x80 else kind, note) if d.grid else None
            if name:
                self.square(name, kind != 0x80 and value > 0)
                continue
            if kind not in (0x80, 0x90):
                continue
            where = d.pad(note) if d.grid else note
            if where is None:
                continue
            key = (d.card, where)
            if kind == 0x90 and value:
                self.up(key)
                self.down(key, where, value)
            else:
                self.up(key)

    # ---- the square buttons
    def square(self, name, down):
        """The arrows are the Brick's d-pad; the four beside them go to a section, and again round its pages; down the side play / stop,
        record, and the Brick's A, B, X, Y and Select. With shift: up / down an octave, left / right as L2 / R2 (the
        sequencer: another lane), the sequencer's menu, metronome, undo."""
        if not down:
            how = self.pressed.pop(name, None)
            if how == "dpad":
                self.asked.append(("dpad", self.arrows()))
            elif how == "brick":
                self.asked.append(("button", (name, False)))
            return
        shift = "shift" in self.pressed
        if name in self.pressed:
            return
        self.pressed[name] = "dpad" if name in ARROWS and not shift else "brick" if name in BRICK else "once"
        if name in ARROWS:
            x, y = ARROWS[name]
            if not shift:
                self.asked.append(("dpad", self.arrows()))
            elif x:
                self.asked.append(("section", x))
            elif synth_shown(self.sound.e):
                self.octave = max(-2, min(4, self.octave + y))
        elif name in BRICK:
            self.asked.append(("button", (name, True)))
        elif name in ("play", "record"):
            self.asked.append((name, None))
        elif shift and name in SHIFTED:
            self.asked.append((SHIFTED[name], None))
        elif not shift and name in PLACES:
            self.asked.append(("round", PLACES[name]))

    def arrows(self):
        """Which way the arrows that are down point, as the d-pad would."""
        on = [ARROWS[n] for n, how in self.pressed.items() if how == "dpad"]
        return max(-1, min(1, sum(x for x, _y in on))), max(-1, min(1, sum(y for _x, y in on)))

    def do_asked(self):
        """Once round the app's loop: what the buttons asked for."""
        while self.asked:
            self.app.asked(*self.asked.popleft())
        self.settings = self.app.settings() if self.connected else None

    def knob(self, where):
        """(which of the page's settings, steps... a pad stands for, their kind), or None when it is not one of those pads.
        With more of them than pads, they are the ones the picked one is among."""
        now = self.settings
        if now is None or not isinstance(where, tuple) or where[1] < 8 - now[2]:
            return None
        size = now[2] * 8
        return (now[1] or 0) // size * size + (7 - where[1]) * 8 + where[0], now[3]

    # ---- what a pad or key is
    def scale_note(self, x, y):
        """A synth: along a row the next note of the scale; a row up, a fourth."""
        import notes
        seq = self.sound.e.seq
        size = len(notes.SCALES[seq.scale][1])
        up = 5 if size >= 12 else 3
        base = self.low(seq)
        return max(0, min(127, seq.row_note(base + x + up * y)))

    def low(self, seq):
        """The row the bottom left pad is on: a root, two octaves or so under the middle."""
        return seq.note_row(max(0, 36 + 12 * self.octave) + seq.root % 12)

    def sounds(self, where):
        """The note (synth) or drum it plays, or None."""
        e = self.sound.e
        if e.slot is None or not e.slots[e.slot] or not e.drums or self.knob(where) is not None:
            return None
        if synth_shown(e):
            return self.scale_note(*where) if isinstance(where, tuple) else where
        if isinstance(where, tuple):
            lane = where[1] * 4 + where[0] if where[0] < 4 and where[1] < 4 else None      # the 16 drums, bottom left, as on an MPC
        else:
            lane = (where - FIRST_DRUM) % 16
        return lane if lane is not None and lane < e.drums.lanes else None

    # ---- playing
    def down(self, key, where, velocity):
        knob = self.knob(where)
        if knob is not None:
            self.asked.append(("setting", (knob[0], True, knob[1])))
            self.held[key] = ("setting", knob)
            return
        what = self.sounds(where)
        if what is None:
            return
        s, e = self.sound, self.sound.e
        synth, seq = synth_shown(e), e.seq
        if endless.active(seq):
            en = endless.of(seq)
            if en.entry and self.app.on_endless():
                if en.add(seq, ["n", what, velocity]):
                    e.seq_changed()
            elif synth and e.playing and en.first_note(seq) is not None:       # it moves the line to this note, and plays none itself
                en.held = [n for n in en.held if n != what] + [what]
                en.transpose = what - en.first_note(seq)
                self.held[key] = ("move", en, seq, what)
                return
        if synth:
            self.held[key] = ("note", e.drums.m, s.live.note_on(what, velocity))
            self.asked.append(("lane", what))         # (the sequencer: its steps are the ones shown)
        else:
            s.lane = what
            s.live.drum(what, velocity, keep=True)
            self.held[key] = ("drum", None, what)
            self.asked.append(("lane", what))

    def up(self, key):
        got = self.held.pop(key, None)
        if got is None:
            return
        e = self.sound.e
        if got[0] == "setting":
            self.asked.append(("setting", (got[1][0], False, got[1][1])))
        elif got[0] == "note":
            if e.slot is not None and e.drums and e.drums.m is got[1]:
                self.sound.live.note_off(got[2])
            elif hasattr(got[1], "note_off"):                              # (another instrument is up by now: the one it plays lets go)
                got[1].note_off(got[2][0])
        elif got[0] == "move":
            _move, en, seq, note = got
            en.held = [n for n in en.held if n != note]
            first = en.first_note(seq)
            if en.held and first is not None:
                en.transpose = en.held[-1] - first
            elif not en.hold:
                en.transpose = 0

    def playing(self):
        """The notes (drums: which) held down on the pads."""
        return [got[2][0] if got[0] == "note" else got[2] for got in list(self.held.values()) if got[0] in ("note", "drum")]

    # ---- the lights
    def lights(self):
        grids = [d for d in list(self.devices.values()) if d.grid]
        if not grids:
            return
        e = self.sound.e
        now, on = time.monotonic(), {k[1] for k in list(self.held)}
        synth = synth_shown(e)
        wanted = {}
        root = e.seq.root % 12 if synth else 0
        for x in range(8):
            for y in range(8):
                knob, what = self.knob((x, y)), self.sounds((x, y))
                how, page = OFF, self.settings
                if knob is not None and page is not None:
                    cell = page[0][knob[0]] if knob[0] < len(page[0]) else None
                    how = CELLS[cell]
                    if cell == "set":
                        how = LIT if (x, y) in on else ROOT if knob[0] == page[1] else KNOB
                elif what is not None:
                    if (x, y) in on:
                        how = LIT
                    elif synth:
                        how = ROOT if what % 12 == root else FAINT
                    elif e.playing and 0 <= now - e.seq_hits[what] < 0.09:
                        how = HIT
                    else:
                        how = ROOT if what == self.sound.lane else FAINT
                wanted[(x, y)] = how
        shift, app = "shift" in self.pressed, self.app
        for name in TOP + SIDE:
            if name in self.pressed:
                how = LIT
            elif shift and name in ("up", "down"):
                how = OFF if not synth else ROOT if self.octave * ARROWS[name][1] > 0 else FAINT
            elif name == "play":
                how = HIT if e.playing else FAINT
            elif name == "record":
                how = REC if self.sound.live.on or e.recording or self.app.entering() else FAINT
            elif shift and (name == "drums" or name == "session" and not app.at_page("seq")):
                how = OFF
            elif shift and name == "keys":
                how = ROOT if app.click.on else FAINT
            elif not shift and name in PLACES and app.section == PLACES[name]:
                how = ROOT
            elif name == "a" and self.settings and self.settings[3] in ("menu", "warn"):
                how = HIT                                       # (A says yes)
            else:
                how = FAINT
            wanted[name] = how
        for d in grids:
            d.light(wanted)

    def close(self):
        self.stopped = True
        self.thread.join(1.0)
