"""The envelope page: the instrument's name, the shape (attack, decay, sustain, release) drawn big, and its settings in
boxes like the sound page's. An instrument without an envelope has no such page."""
import hints
import json
import time

import pygame

import sequence
from sequence import synth_shown
from soundview import Sounds, envelope

ON = (168, 198, 144)
WORDS = {"A": "ATTACK", "D": "DECAY", "S": "SUSTAIN", "R": "RELEASE"}


class Envelope(Sounds):
    PER, CW, SHOWN, PADS = 4, 146, None, hints.SETTINGS
    TOP, BOTTOM = 596, 704
    HINTS = ("LEFT / RIGHT: PICK A SETTING   UP / DOWN: CHANGE IT", "SELECT + LEFT / RIGHT: NEXT DRUM   L1 / R1: PAGES")
    fr = {}
    of = None

    def available(self):
        d, voice = self.machine()
        return bool(d and self.samples() is None and envelope(d, voice))

    def refresh(self, now=False):
        e = self.sound.e
        d, voice = self.machine()
        rows = envelope(d, voice) if d is not None else []
        if not rows:
            self.s, self.text, self.rows = None, None, []
            return False
        of = (e.slot, id(d), voice)                                       # (another instrument or drum: its own settings at once)
        if now or self.s is None or time.monotonic() - self.looked > 0.05 or of != self.of:
            self.of = of
            self.looked = time.monotonic()
            items, fr = [], {}
            for letter, name, p in rows:                                  # (the same words on every instrument)
                label = name if name.startswith(("DECAY C", "DECAY O")) else WORDS[letter]
                try:
                    fr[letter] = round(max(0.0, min(1.0, float(d.fraction(p)))), 4)
                except Exception:                                         # noqa: BLE001
                    fr[letter] = 0.0
                items.append([p, label, str(d.value_text(p)).upper()])
            names = getattr(d, "names", None) or []
            title = (names[voice] if voice < len(names) else "") or str(getattr(d, "title", ""))
            if synth_shown(e):
                title = str(getattr(d, "title", "") or title)
            s = {"title": title.upper(), "groups": [{"name": "", "items": items}]}
            text = json.dumps([s, fr])
            if text != self.text:
                self.s, self.text, self.fr = s, text, fr
                self._layout()
        self.drums = 0 if synth_shown(e) else min(16, int(e.drums.lanes))
        self.voice = min(self.sound.lane, max(0, self.drums - 1))
        if self.fresh:                                                 # the page has just come up: the drum boxes are picked
            self.fresh = False
            self.row = -1 if self.drums else 0
        self.row = self.row if self.drums and self.row < 0 else 0
        self.col = max(0, min(len(rows) - 1, self.col))
        return bool(self.rows)

    def move(self, x, y, times=1):
        if self.row < 0:                                               # on the drum boxes: left / right pick the drum
            if x:
                self.drum(x)
            return False
        if x:
            self.col = (self.col + x) % self.rows[0]["n"]
        if y:
            param = self.at()[0]
            for _ in range(times):
                self.turn(param, y)
            return True
        return False

    def jump(self, way):
        """X / Y: between the drum boxes and the settings."""
        if self.drums:
            self.row = 0 if self.row < 0 else -1

    def tick(self):
        now = time.time()
        if now < self.preview[0] and now >= self.preview[1]:
            self.preview[1] = now + 1.2                                # (a longer note: attack and release can be heard)
            sequence.command(self.sound, {"op": "preview", "long": True})

    def state(self):
        if not self.refresh():
            return ("env", None)
        return ("env", self.text, self.row, self.col, self.voice)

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
