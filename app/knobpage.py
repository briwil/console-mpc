"""The sound and envelope pages of the instruments that work with samples: the Sampler (its 16 drums as boxes, then the settings of the
picked one) and MrSample (its sample's shape over the settings). Eight settings to a page, in two rows of four; a line under the picked one."""
import hints
import threading
import time

import numpy as np
import pygame

import draw
import envview
import samplepage
from canvas import Canvas, text_width
from sequence import synth_shown
from soundview import Sounds, dots, envelope, words

WHITE, DARK = (255, 255, 255), (0x23, 0x2B, 0x2B)                # (dark: the other settings while one is changed)
BRIGHT = (0x5D, 0x80, 0x39)
COLS, LABELS, VALUES = (46.5, 92.0, 137.5, 183.0), (162.5, 205.5), (180.0, 222.5)      # where the settings stand (320 x 240)
BIG = (8, 104, 276, 84)                                          # MrSample's waveform: x, y, width, height
BOXES_X, BOXES_Y, BOX, PITCH = 40, 300, 66, 76
_waves = {}


def wave(path, w, h):
    """The sample's shape as an h x w picture of dots; None until it has been read (in the background)."""
    key = (path, w, h)
    if key in _waves:
        return _waves[key]
    if len(_waves) > 40:
        _waves.clear()
    _waves[key] = None

    def work():
        import sampler
        try:
            x = sampler.read_wav(path)
            if x is None or not len(x):
                return
            if len(x) < w:
                x = np.pad(x, (0, w - len(x)))
            x = x[:len(x) // w * w].reshape(w, -1)
            hi, lo = x.max(axis=1), x.min(axis=1)
            peak = max(1e-6, float(max(abs(hi).max(), abs(lo).max())))
            half, mid = h / 2.0 - 1, h / 2.0
            top = np.clip(np.round(mid - hi / peak * half), 0, h - 1).astype(int)
            bottom = np.clip(np.round(mid - lo / peak * half), 0, h - 1).astype(int)
            rows = np.arange(h)[:, None]
            _waves[key] = (rows >= np.minimum(top, bottom)[None, :]) & (rows <= np.maximum(bottom, top + 1)[None, :])
        except Exception as err:                                 # noqa: BLE001 (no picture, then)
            print("wave: could not draw %s: %s" % (path, err))
    threading.Thread(target=work, daemon=True).start()
    return None


class Knobs(Sounds):
    """The sound pages. The Sampler: boxes 1-16 (left / right / up / down, A: the sample picker), down from the lower row the settings
    (left / right picks one, up / down changes it), X between the two, B / Y the picked drum. MrSample: the settings, and the face
    buttons play."""
    def __init__(self, sound):
        super().__init__(sound)
        self.canvas = Canvas()
        self.tab, self.pick, self.boxes = 0, 0, True
        self.items, self.names_of = [], (None, [])
        self.changed = 0.0
        self.path = None

    def available(self):
        return samplepage.takes_samples(self.sound.e) is not None

    # ---- its pages, for L1 / R1
    def tabs(self):
        d, voice = self.machine()
        gone = {p for _l, _n, p in envelope(d, voice)}
        out = []
        for name, params in d.pages(voice):
            left = [p for p in params if p not in gone]
            if str(name) != "TRIM" and (left or not params):        # (the Sampler's IN and OUT are on its SAMPLE page)
                out.append((str(name).upper(), left[:8]))
        return out or [("SOUND", [])]

    def step(self, way):
        """L1 / R1: another of its pages; False when there is none that way."""
        at = self.tab + way
        if self.available() and 0 <= at < len(self.tabs()):
            self.let_go()
            self.tab, self.pick = at, 0
            return True
        return False

    def enter(self, way):
        self.tab = 0 if way > 0 or not self.available() else len(self.tabs()) - 1

    # ---- what there is to draw
    def is_sampler(self):
        return samplepage.sampler(self.sound.e) is not None

    def params(self):
        """[(setting, name)] of the page that is up; its title and its first line."""
        d, voice = self.machine()
        pages = self.tabs()
        self.tab = min(self.tab, len(pages) - 1)
        name, params = pages[self.tab]
        names = getattr(d, "names", None) or []
        title = (names[voice] if voice < len(names) else "") or str(getattr(d, "title", ""))
        if title == "EMPTY":
            title = "EMPTY - PAD %d" % (voice + 1)
        si = getattr(d, "sample_param_index", None)
        if si is not None:                                          # (MrSample is named after its sample)
            title = str(d.value_text(si))
            title = "NO SAMPLE" if title == "-" else title
        count = len(pages)
        top = "PAGE %d/%d" % (self.tab + 1, count) + (" " + name[:12] if count > 1 else "")
        return [(p, str(d.label(p)).upper()) for p in params], title.upper(), top

    def sample_path(self):
        d, _voice = self.machine()
        try:
            si = getattr(d, "sample_param_index", None)
            v = d.get_param(si) if si is not None and self.tab == 0 else 0
            return d.files[v - 1] if 1 <= v <= len(d.files) else None
        except Exception:                                           # noqa: BLE001
            return None

    def refresh(self, now=False):
        if not self.available():
            self.s = None
            return False
        e = self.sound.e
        d, voice = self.machine()
        key = (e.slot, e.slots[e.slot])
        if key != self.key:
            self.key, self.fresh = key, True
            self.tab = self.pick = 0
            now = True
        if now or self.s is None or time.monotonic() - self.looked > 0.05:
            self.looked = time.monotonic()
            params, title, top = self.params()
            self.items = [(p, name, str(d.value_text(p)).upper()) for p, name in params]
            self.s = {"title": title, "top": top}
            self.path = self.sample_path()
        self.voice = min(self.sound.lane, 15)
        self.drums = 16 if self.is_sampler() else 0
        if self.fresh:
            self.fresh, self.boxes = False, True
        self.pick = max(0, min(len(self.items) - 1, self.pick))
        return True

    def no_sample(self):
        """MrSample with nothing in it: A has no note to play, it opens the picker."""
        d, _voice = self.machine()
        si = getattr(d, "sample_param_index", None)
        return getattr(d, "id", "") == "mrsample" and si is not None and not d.get_param(si)

    def on_boxes(self):
        return bool(self.drums) and self.boxes

    def settings(self):
        if self.picking() or not self.s or not self.items:
            return None
        return ["set" if name or value else None for _p, name, value in self.items], None if self.on_boxes() else self.pick

    def pick_setting(self, i):
        self.boxes, self.pick = False, i

    def turning(self):
        return time.monotonic() - self.changed < 0.5

    def state(self):
        if self.picking():
            return self.picker.state()
        if not self.refresh():
            return ("knobs", None)
        return ("knobs", type(self).__name__, repr(self.s), tuple(self.items), self.pick, self.on_boxes(), self.voice, self.filled(), self.turning(),
                bool(self.path) and wave(self.path, *BIG[2:]) is not None)

    # ---- the buttons
    def button(self, name, down, select):
        if self.picking():
            self.picker.button(name, down, select)
            self.looked = 0.0
            return None
        if not down:
            self.release(name)
            return None
        if not self.refresh():
            return None
        if name == "x" and self.drums and not select:
            self.boxes = not self.boxes
        elif name == "a" and (select or self.on_boxes() or self.no_sample()) and self.picker is not None:
            self.picker.open(self.voice)
        elif select:
            pass
        elif self.drums:
            if name in ("b", "y"):
                self.sound.live.drum(self.voice)
        elif name in ("a", "b", "x", "y"):
            self.play(name)
        return None

    def dpad(self, x, y, select=False, repeat=False, times=1):
        if self.picking():
            self.picker.dpad(x, y, select, repeat)
            return
        if not self.refresh():
            return
        if self.playing:
            self.step_keys(x, y)
        elif select:
            if x and self.drums:
                self.drum(x)
        elif self.on_boxes():
            self.box_move(x, y, repeat)
        elif x and self.items:
            self.pick = (self.pick + x) % len(self.items)
        elif y and self.items:
            for _ in range(times if repeat else 1):
                self.turn(self.items[self.pick][0], y)
            self.changed = time.monotonic()
            self.preview[0] = time.time() + 0.3

    def box_move(self, x, y, repeat):
        at = self.voice
        if x:
            self.drum(x if 0 <= at + x <= 15 else -15 * x)          # (16 goes round to 1, and 1 to 16)
        elif y and not repeat:
            if y > 0 and at >= 8:
                self.drum(-8)
            elif y < 0 and at < 8:
                self.drum(8)
            elif y < 0:                                             # down from the lower row: the first setting
                self.boxes, self.pick = False, 0

    # ---- drawing
    def places(self):
        """Where each setting stands: 0-3 the upper row, 4-7 the lower."""
        return range(len(self.items))

    def shape(self, c):
        """What is behind the settings."""
        x, y, w, h = BIG
        shape = wave(self.path, w, h) if self.path else None
        if shape is not None:
            c.px[y:y + h, x:x + w][shape] = BRIGHT

    def draw(self, screen, _what=None):
        if self.picking():
            self.picker.draw(screen)
            return
        c = self.canvas
        c.px[:] = dots()
        c.text(6, 19, self.s["top"], WHITE, 16, -1)
        title = self.s["title"]
        for px, track in ((48, -6), (32, -4), (24, -3), (16, -2)):
            if text_width(title, px, track) <= 314 or px == 16:
                c.text(3, 45 + self._cap(px) // 2, title, WHITE, px, track)
                break
        self.shape(c)
        turning = self.turning() and not self.on_boxes()
        for at, (_p, name, value) in zip(self.places(), self.items):
            ink = WHITE if not turning or at == self.places()[self.pick] else tuple(int(round(d + (255 - d) * 0.25)) for d in DARK)
            col, row = COLS[at % 4], at // 4
            if text_width(name, 8) > 46:
                name = name[:7]
            c.text(int(round(col - text_width(name, 8) / 2.0)), int(round(LABELS[row])), name, ink, 8, 0)
            for px in (24, 16, 8):
                if text_width(value, px, -px // 8) <= 46 or px == 8:
                    break
            c.text(int(round(col - text_width(value, px, -(px // 8)) / 2.0)), int(round(VALUES[row] + 0.3125 * px)), value, ink, px, -(px // 8))
        c.show(screen)
        draw.top_bar(screen, self.stage)
        if self.drums:
            self.draw_boxes(screen)
        self.hints(screen)
        if self.items and not self.on_boxes():
            self.line(screen, self.places()[self.pick])

    def line(self, screen, at):
        pygame.draw.rect(screen, WHITE, (93 + at % 4 * 145, 603 + at // 4 * 134, 110, 7))

    def hints(self, screen):
        pass

    @staticmethod
    def _cap(px):
        from canvas import font
        return font(px).cap_h

    def draw_boxes(self, screen):
        picked = self.on_boxes()
        for i, has in enumerate(self.filled()):
            r = pygame.Rect(BOXES_X + i % 8 * PITCH, BOXES_Y + i // 8 * PITCH, BOX, BOX)
            pygame.draw.rect(screen, samplepage.BEAT if i % 8 < 4 else samplepage.OFF, r, border_radius=12)
            if has:
                pygame.draw.rect(screen, samplepage.ON, r, 4, border_radius=12)
            ink = samplepage.ON if has else samplepage.DIM
            if i == self.voice and picked:
                pygame.draw.rect(screen, samplepage.MENU_WHITE, r, border_radius=12)
                ink = (0, 0, 0)
            elif i == self.voice:
                pygame.draw.rect(screen, WHITE, r.inflate(-BOX // 4, -BOX // 4), 5, border_radius=8)
            label = str(i + 1)
            words(screen, r.centerx - len(label) * 9, r.centery - 10, label, ink, 3)


class SampleEnvelope(Knobs):
    """The envelope of the Sampler's picked drum: the boxes, the shape, and ATTACK and DECAY in the lower row."""
    HINTS = ("LEFT / RIGHT: PICK A SETTING", "UP / DOWN: CHANGE IT", "X: BOXES / SETTINGS")

    def available(self):
        d, voice = self.machine()
        return bool(d is not None and samplepage.takes_samples(self.sound.e) is not None and envelope(d, voice))

    def tabs(self):
        return [("ENVELOPE", [])]

    def params(self):
        d, voice = self.machine()
        names = getattr(d, "names", None) or []
        title = (names[voice] if voice < len(names) else "") or str(getattr(d, "title", ""))
        if synth_shown(self.sound.e):
            title = str(getattr(d, "title", "") or title)
        self.rows = envelope(d, voice)
        return [(p, name if name.startswith(("DECAY C", "DECAY O")) else envview.WORDS[letter]) for letter, name, p in self.rows], title.upper(), "ENVELOPE"

    def sample_path(self):
        return None

    def places(self):
        return range(4, 4 + len(self.items))

    def tick(self):
        now = time.time()
        if now < self.preview[0] and now >= self.preview[1]:
            self.preview[1] = now + 1.2
            import sequence
            sequence.command(self.sound, {"op": "preview", "long": True})

    def shape(self, c):
        d, _voice = self.machine()

        def first(letter):
            return next((max(0.0, min(1.0, float(d.fraction(p)))) for got, _n, p in self.rows if got == letter), None)
        a, dec, s, r = (first(k) for k in "ADSR")
        level = s if s is not None else 0.0 if dec is not None else 1.0
        peak = 1.0 if dec is not None or a is not None else level
        x0, floor, high = 10, 180, 34 if self.drums else 76          # (the Sampler's boxes take the room above)
        x1 = x0 + 3 + 70 * (a or 0.0)
        x2 = x1 + (3 + 70 * dec if dec is not None else 0)
        x3 = x2 + (45 if level > 0 else 0)
        x4 = x3 + 3 + 65 * (r or 0.0)
        points = [(x, floor - v * high) for x, v in ((x0, 0), (x1, peak), (x2, level), (x3, level), (x4, 0))] + [(280, floor)]
        for (ax, ay), (bx, by) in zip(points, points[1:]):
            n = int(max(abs(bx - ax), abs(by - ay))) + 1
            for k in range(n + 1):
                x, y = int(round(ax + (bx - ax) * k / n)), int(round(ay + (by - ay) * k / n))
                c.px[y - 1:y + 2, x - 1:x + 2] = BRIGHT

    def hints(self, screen):
        if self.drums:
            for k, line in enumerate(hints.pick(self.HINTS, hints.SETTINGS)):
                words(screen, 420, 650 + k * 26, line, WHITE if k < 2 else (150, 150, 150), 2)
