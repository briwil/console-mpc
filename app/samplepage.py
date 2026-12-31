"""The Sampler's (and MrSample's) samples: the picker (folders, hearing each as you land on it) and the Sampler's SAMPLE
page: the 16 drums as boxes and, below them, the drum's waveform with its IN and OUT points."""
import json
import os
import time
import types

import pygame

import songs
from draw import MENU_WHITE, _words
from samplebrowse import SampleBrowser
from sequence import synth_shown

songs.install_cls(SampleBrowser)          # FROM SONG and FROM RADIO, in the list of a drum's samples

WHITE, DIM, ON = (255, 255, 255), (143, 166, 124), (168, 198, 144)
BEAT, OFF = (52, 66, 31), (34, 43, 22)
GREY = (150, 150, 150)


def sampler(e):
    """The Sampler, when it is the instrument you're on (else None)."""
    d = e.drums if e.slot is not None and e.slots[e.slot] and not synth_shown(e) else None
    return d if d is not None and getattr(d, "id", "") == "sampler" and getattr(d, "available", False) else None


def takes_samples(e):
    """The Sampler, or a one-sample instrument (MrSample)."""
    d = e.drums if e.slot is not None and e.slots[e.slot] else None
    return d if d is not None and (getattr(d, "sample_param_index", None) is not None or getattr(d, "id", "") == "sampler") else None


def look_again(d):
    """Samples that were put there since the instrument was started."""
    import sampler as samples
    si = getattr(d, "sample_param_index", None)
    if si is None:
        d.files = samples.list_samples()
        return
    files = samples.list_samples(("wav", "mp3", "flac", "aif", "aiff"))      # (as schwung/modules.py lists them)
    d.params[si].update(raw=[""] + files, steps=len(files),
                        options=["-"] + [os.path.splitext(os.path.basename(f))[0].upper() for f in files])
    d.files = files


def _title_bar(screen, title, right=""):
    screen.fill(MENU_WHITE, (0, 0, 1024, 48))
    _words(screen, 12, 10, str(title)[:40 - len(right)], (0, 0, 0))
    _words(screen, 1016 - len(right) * 24, 10, right, (0, 0, 0))


class Picker:
    """Picking a sample: up / down through the list, A (or right) opens or takes it, B (or left) goes back. Y held +
    up / down: by first letter. Y alone: the sample out of the drum. Select + X: the file to _deleted (asks first)."""

    def __init__(self, sound):
        self.sound = sound
        self.msg, self.msg_until = "", 0.0
        self.sb = SampleBrowser(types.SimpleNamespace(engine=sound.e, say=self.say))
        self.ask = None                  # the file waiting for A (move it) or B (never mind)
        self.y_held = self.y_used = False
        self.none = False                # there is not one sample: where to put them is shown instead

    WHERE = "THE BRICK'S CONSOLE-SAMPLES FOLDER"
    missing = staticmethod(lambda: None)                  # (the phone: asks to be let into its folder)

    def say(self, words, seconds=3.0):
        self.msg, self.msg_until = str(words).upper(), time.monotonic() + seconds

    def message(self):
        return self.msg if time.monotonic() < self.msg_until else ""

    @property
    def active(self):
        return self.sb.active or self.none

    def open(self, voice):
        d = takes_samples(self.sound.e)
        if d is not None:
            self.ask, self.y_held = None, False
            if not d.files:
                self.missing()
                look_again(d)
            self.none = not d.files
            if self.none:
                return
            self.sb.open(d, voice)

    def close(self):
        self.ask, self.y_held, self.none = None, False, False
        if self.sb.active:
            self.sb.close(False)

    def _of_drum(self):
        """The browser, when it is a Sampler drum's (not MrSample's)."""
        return self.sb if self.sb.active and not self.sb.single else None

    def button(self, name, down, select):
        import popups
        if self.none:                                         # A looks again, B goes back
            if down and name == "a":
                self.open(min(self.sound.lane, 15))
            elif down and name == "b":
                self.none = False
            return
        sb, mine = self.sb, self._of_drum()
        if name == "y":
            if down:
                self.y_held, self.y_used = True, False
            elif self.y_held:
                self.y_held = False
                if not self.y_used and mine and not self.ask and mine.stage == "which":
                    mine.remove()
            return
        if not down:
            return
        if self.ask:                                          # (only A and B answer)
            if name in ("a", "b"):
                path, self.ask = self.ask, None
                if name == "a" and mine:
                    try:
                        popups.trash(types.SimpleNamespace(engine=self.sound.e), mine, path)
                    except Exception as ex:                   # noqa: BLE001
                        print("delete failed:", type(ex).__name__, ex, flush=True)
        elif name == "a":
            sb.push()
        elif name == "b":
            sb.back()
        elif name == "x" and sb.stage == "radio":
            sb._radio_fav()                                   # a favorite, or not
        elif name == "x" and select and mine:
            self.ask = popups._picked_file(mine)

    def dpad(self, x, y, select=False, repeat=False):
        import popups
        sb = self.sb
        if self.ask or self.none:
            return
        if y:
            if self.y_held and sb.stage == "files":
                self.y_used = True
                popups._letter(sb, -y)
            else:
                sb.turn(-y)
        elif x and not repeat:
            sb.push() if x > 0 else sb.back()

    def state(self):
        if self.none:
            return ("picker", None)
        return ("picker", self.sb.title(), self.sb.pick, tuple(e[0] for e in self.sb.entries), self.sb.stage, self.ask, self.message())

    def draw(self, screen):
        sb = self.sb
        screen.fill((0, 0, 0))
        if self.none:
            _title_bar(screen, "NO SAMPLES YET")
            for k, line in enumerate(("PUT .WAV OR .AIF FILES IN", self.WHERE)):
                _words(screen, 12, 72 + k * 48, line, MENU_WHITE)
            _words(screen, 12, 744, "A: LOOK AGAIN   B: BACK", GREY, 2)
            return
        _title_bar(screen, sb.title())
        rows, pick = [e[0] for e in sb.entries], sb.pick
        first = max(0, min(pick - 6, len(rows) - 13))
        for n, line in enumerate(rows[first:first + 13]):
            y, here = 64 + n * 48, first + n == pick
            if here:
                screen.fill(MENU_WHITE, (0, y, 1024, 44))
            _words(screen, 12, y + 8, str(line)[:41], (0, 0, 0) if here else MENU_WHITE)
        if self.ask:
            screen.fill((0, 0, 0), (0, 690, 1024, 78))
            name = os.path.splitext(os.path.basename(self.ask))[0].upper()
            for k, line in enumerate((name[:40], "A: MOVE TO _DELETED", "B: NEVER MIND")):
                _words(screen, 12, 696 + k * 24, line, WHITE if k < 2 else GREY, 2)
        elif self.message():
            _words(screen, 12, 744, self.message()[:56], WHITE, 2)
        elif sb.stage == "radio":
            _words(screen, 12, 744, "A: OPEN / PLAY   X: FAVORITE   B: BACK", GREY, 2)
        elif not sb.single:
            _words(screen, 12, 744, "Y: TAKE THE SAMPLE OUT" if sb.stage == "which"
                   else "HOLD Y + UP / DOWN: BY LETTER   SELECT + X: DELETE THE FILE", GREY, 2)


class SamplePage:
    """Two sections and SAVE; X goes between them. Boxes: left / right pick the drum, up / down the other row, A the
    sample picker. Waveform: A picks the IN or the OUT point, left / right moves it, up / down zooms. B / Y hear the
    drum, Select + Y puts the whole sample back, Select + X: NORMALIZE."""
    X0, Y0, BOX, PITCH = 40, 70, 66, 76
    WX, WY, WW, WH = 40, 262, 944, 300

    def __init__(self, sound, picker):
        self.sound, self.picker = sound, picker
        self.zone, self.s, self.looked = "box", None, 0.0

    def available(self):
        return sampler(self.sound.e) is not None

    def picking(self):
        return self.picker.active

    def _trim(self):
        import wavepage
        wavepage.FLAG[0] = True
        return wavepage, types.SimpleNamespace(engine=self.sound.e, drum_voice=min(self.sound.lane, 15))

    def press(self, do, **more):
        wavepage, t = self._trim()
        wavepage.press(t, dict(more, do=do))
        self.looked = 0.0

    def refresh(self):
        if not self.available():
            self.s = None
        elif self.s is None or time.monotonic() - self.looked > 0.05:
            self.looked = time.monotonic()
            wavepage, t = self._trim()
            self.s = wavepage.state(t)
        return self.s is not None

    def drum(self, way):
        self.sound.lane = (min(self.sound.lane, 15) + way) % 16
        self.looked = 0.0

    def let_go(self):
        self.picker.close()
        self.zone, self.s = "box", None
        import wavepage
        wavepage.ASK[0] = False

    def undo(self, redo=False):
        pass

    def button(self, name, down, select):
        if self.picker.active:
            self.picker.button(name, down, select)
            self.looked = 0.0
            return None
        if not down or not self.refresh():
            return None
        if self.s.get("ask"):                                # SAVE is waiting: A saves over the file
            self.press("yes" if name == "a" else "no")
        elif name == "b":
            self.press("hit")
        elif name == "x":
            if select:
                self.press("norm")
            elif self.s["dur"] > 0:
                self.zone = {"box": "wave", "wave": "save", "save": "box"}[self.zone]
        elif name == "y":
            self.press("clear" if select else "hit")
        elif name == "a":
            if self.zone == "box":
                self.picker.open(self.s["voice"])
            elif self.zone == "save":
                self.press("save")
            else:
                self.press("sel")
        return None

    def dpad(self, x, y, select=False, repeat=False):
        if self.picker.active:
            self.picker.dpad(x, y, select, repeat)
            return
        if not self.refresh():
            return
        at = self.s["voice"]
        if self.s.get("ask"):
            self.press("no")                                 # (any other button: never mind)
        elif self.zone == "save":
            if y > 0 and not repeat:
                self.zone = "wave"
        elif self.zone == "wave":
            if x:
                self.press("move", d=x * (3 if repeat else 1))
            elif y and not repeat:
                self.press("zoom", d=y)
        elif x and 0 <= at + x <= 15:
            self.drum(x)
        elif y and not repeat:
            self.drum(8 if at < 8 else -8)

    def state(self):
        if self.picker.active:
            return self.picker.state()
        if not self.refresh():
            return ("sample", None)
        return ("sample", self.zone, json.dumps(self.s))

    def draw(self, screen, what=None):
        if self.picker.active:
            self.picker.draw(screen)
            return
        s = self.s
        white, black, grey = MENU_WHITE, (0, 0, 0), (120, 120, 120)
        screen.fill(black)
        if s is None:
            return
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
        empty = s["dur"] <= 0
        blk = pygame.Rect(40, 626, 150, 50)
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
        for k in range(0 if empty else cols):                # the part that plays is bright, what is cropped away dark
            px = x0 + int(k * w / cols)
            inside = a <= lo + k * span / cols <= b
            top, bot = mid - int(peaks[2 * k + 1] * h / 220), mid - int(peaks[2 * k] * h / 220)
            pygame.draw.rect(screen, (85, 85, 85) if inside else (30, 30, 30), (px, top, max(2, w // cols), max(2, bot - top)))
        for t, name in ((a, "in"), (b, "out")):
            if not empty and lo - 0.00001 <= t <= hi + 0.00001:
                thick = 10 if s["sel"] == name else 3
                px = max(x0 - 3, min(x0 + w + 3 - thick, x0 + int(w * (t - lo) / span) - thick // 2))
                pygame.draw.rect(screen, (255, 255, 255), (px, y0 - 6, thick, h + 12))
        for name, t, x in (("in", a, 40), ("out", b, 400)):
            _words(screen, x, 596, "%s %.2f S" % (name.upper().ljust(3), t), white, 3)
        _words(screen, 760, 596, ("%.2f S" % max(0.0, b - a)) + ("  %sX" % ("%g" % s["zoom"]) if s["zoom"] > 1 else ""), grey, 3)
        _words(screen, 760, 632, "NORMALIZE " + ("ON" if s.get("norm") else "OFF"), white if s.get("norm") else grey, 2)
        lines = ("X: BOXES / WAVEFORM / SAVE   B / Y: HEAR   SELECT + Y: WHOLE   SELECT + X: NORMALIZE",
                 "WAVEFORM: A IN / OUT   LEFT / RIGHT MOVES IT   UP / DOWN ZOOMS",
                 "BOXES: LEFT / RIGHT / UP / DOWN PICK THE DRUM   A: SAMPLE PICKER")
        if s.get("ask"):
            screen.fill(black, (0, 690, 1024, 78))
            lines = (str(s["name"])[:40], "A: SAVE OVER THE FILE", "B: NEVER MIND")
        for k, line in enumerate(lines):
            _words(screen, 12, 692 + k * 24, line, white if k < 2 else grey, 2)
