"""The instrument's sound page: every setting on one page, small, in groups, and the picked one drawn big."""
import hints
import json
import os
import re
import time

import pygame

import draw
import samplepage
import sequence
from draw import _font, _words, cw
from sequence import synth_shown

MENU_WHITE = (235, 235, 235)
FACE = {"y": 0, "b": 1, "a": 2, "x": 3}      # the steps of a synth's scale the face buttons start on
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


_bands, _dots = [None], []


def dots():
    """Console's two green bands (the lighter outside, the darker inside), where they sit on its other pages: 320 x 240."""
    if not _dots:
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
        _dots.append(img)
    return _dots[0]


def bands():
    """The same, as big as the screen."""
    if _bands[0] is None:
        _bands[0] = pygame.transform.scale(pygame.image.frombuffer(dots().tobytes(), (320, 240), "RGB"), (1024, 768))
    return _bands[0]


# how a setting is called when its name doesn't fit its box: some whole names, and words
WHOLE = {"F.RELEASE": "F.REL", "F.SUSTAIN": "F.SUS", "F.ATTACK": "F.ATK", "P.AMOUNT": "P.AMT",
         "DELAY MOD DE": "DLY M DP", "DELAY MOD RA": "DLY M RT", "DLY BPF CUT": "DLY B CT", "DLY BPF W": "DLY B W",
         "MOD FX DEPTH": "MODFX DP", "MOD FX SPEED": "MODFX SP", "MOD FX TYPE": "MODFX TY", "VELOCITY SEN": "VEL SENS",
         "ENV FULL RAN": "ENV FULL", "EG1+2 TRIG": "EG TRIG", "PAN KEY TRAC": "PAN TRK", "FILTER KEY T": "FLT TRK",
         "VOICE / GLID": "VOI/GLD", "SYNC / RING": "SYNC/RNG", "AT VIB RATE": "AT VIB R", "KBD CV IN": "KBD CV",
         "HPF EG/EXT": "HPF EG", "LPF EG/EXT": "LPF EG", "MS-10 MODE": "MS-10", "FEEDBACK HPF": "FB HPF",
         "PING-PONG": "PINGPONG", "PRE-DRIVE": "PRE DRV", "SAME-NOTE": "SAMENOTE", "MACHINE ALT ": "MACH ALT",
         "X-MOD AMT": "XMOD AMT", "-2 OCT 50% PW": "-2OC 50%", "REV.1 KORG-35": "KORG-35", "CHORUS/FLANGER": "CHO/FLNG"}
SHORT = {"ALGORITHM": "ALGO", "ATTACK": "ATK", "ATTAC": "ATK", "ATTA": "ATK", "BRIGHT": "BRT", "BRILLIANCE": "BRILL",
         "CATEGORY": "CATEG", "CHORUS": "CHO", "CHR": "CHO", "CLICK": "CLK", "COLOR": "COL", "CONTROL": "CTRL",
         "CORRECTI": "CORR", "CURVE": "CRV", "CURV": "CRV", "CUTOFF": "CUT", "DECAY": "DEC", "DECLICK": "CLK", "DELAY": "DLY",
         "DEPTH": "DPT", "DESTINATION": "DEST", "DISTORTION": "DIST", "DRIVE": "DRV", "ENVELOPE": "ENV", "FEEDBACK": "FB",
         "FEEDBA": "FB", "FDBK": "FB", "FBACK": "FB", "FILTER": "FLT", "FILT": "FLT", "FOLLOW": "FOL", "FREQ": "FRQ",
         "HARMONICS": "HARMO", "INITIAL": "INIT", "INTERLACE": "INTERL", "KEYTRACK": "KEY TRK", "LAYER": "LYR", "LEVEL": "LVL",
         "MACHINE": "MACH", "MASTER": "MST", "MSTR": "MST", "MODEL": "MDL", "DPTH": "DPT", "MORPH": "MRF", "MULTIPLIER": "MULT",
         "NOISE": "NOI", "OUTPUT": "OUT", "PATCH": "PAT", "PHASER": "PHA", "PITCH": "PIT", "POLARITY": "POL", "PORTA": "PRT",
         "PORTAMENTO": "PORTA", "POSITION": "POS", "PREDLY": "PRE", "PRESET": "PRE", "PULSE": "PLS", "PUNCH": "PNCH",
         "RANGE": "RNG", "RELEASE": "REL", "RESOLUTION": "RESOL", "RESONANCE": "RESO", "RETRIGGER": "RETRIG", "REVERB": "REV",
         "SAMPLE": "SMP", "SATURATION": "SATUR", "SHAPE": "SHP", "SHAPER": "SHPR", "SPEED": "SPD", "STRUCTURE": "STRUC",
         "SUSTAIN": "SUS", "SUSTA": "SUS", "SYMMETRY": "SYMM", "TARGET": "TGT", "TENSION": "TENS", "THRESHOLD": "THRESH",
         "TIMBRE": "TMB", "TRACK": "TRK", "TRACKING": "TRK", "TRANSPOSE": "TRANSP", "VELOCITY": "VEL", "VOICE": "VOI",
         "VOICES": "VCS", "WAVEFORM": "WAVE", "WHEEL": "WHL", "WIDTH": "WID", "WHITE": "WHT"}
_short = {}


def short(text, width):
    """A setting's name (or value) made to fit its box: known words shortened, then vowels left out from the end, then cut."""
    if (text, width) in _short:
        return _short[text, width]

    def fits(words_):
        return cw(None, 0, 0, " ".join(words_), 0, 8, 2, draw=False) <= width
    parts = text.split(" ")
    if not fits(parts):
        parts = WHOLE.get(text, text).split(" ")
    for k in sorted(range(len(parts)), key=lambda k: -len(parts[k])):
        if fits(parts):
            break
        parts[k] = SHORT.get(parts[k], parts[k])
    while not fits(parts):
        k = max(range(len(parts)), key=lambda k: len(parts[k]))
        at = max((parts[k].rfind(v, 1) for v in "AEIOU"), default=-1)
        if at < 1 or len(parts[k]) < 4:
            break
        parts[k] = parts[k][:at] + parts[k][at + 1:]
    out = " ".join(parts)
    while len(out) > 1 and not fits([out]):
        out = out[:-1]
    _short[text, width] = out.rstrip()
    return _short[text, width]


class Keys:
    """The face buttons as a synth's keys: each starts on a step of the scale; held, the d-pad moves it (and it stays)."""

    def keys_init(self):
        self.playing = {}                # a face button held: (its step of the scale, the note sounding)
        self.pads_file = os.path.join(os.environ.get("CONSOLE_APP_HOME", "/tmp"), "pads.json")
        try:
            with open(self.pads_file) as fh:
                self.pads = json.load(fh)
        except (OSError, ValueError):
            self.pads = {}

    def release(self, name):
        if name in self.playing:
            self.sound.live.note_off(self.playing.pop(name)[1])

    def release_all(self):
        for name in list(self.playing):
            self.release(name)

    def step_keys(self, x, y):
        """The d-pad with a key held: left / right the next note, up / down 4."""
        for name in list(self.playing):
            self.play(name, x or 4 * y)

    def note_of(self, pad):
        """A synth: step `pad` of its scale."""
        seq = self.sound.e.seq
        return seq.row_note(seq.low + pad)

    def play(self, name, step=0):
        """A face button's note; step moves it on to the next (and it stays that button's)."""
        e = self.sound.e
        mine = self.pads.setdefault(str(e.slots[e.slot]), {})
        pad = mine.get(name, FACE[name])
        self.release(name)
        if step:
            pad = max(0, min(31, pad + step))
            mine[name] = pad
            try:
                with open(self.pads_file, "w") as fh:
                    json.dump(self.pads, fh)
            except OSError:
                pass
        note = self.note_of(pad)
        self.playing[name] = (pad, self.sound.live.note_on(note, 100))


# what the instruments call their (volume) envelope: A, D, S, R. Filter and pitch envelopes stay where they are.
NAMES = (
    ("A", re.compile(r"^(ATTACK|AMP ATTACK|AMP ENV ATTA.*|AATK|ATT|E2 ATK|E1 ATK)$")),
    ("D", re.compile(r"^(DECAY|AMP DECAY|AMP ENV DECA.*|ADECAY|DEC|E2 DCY|E1 DEC|VCA DECAY|DECAY / RELE.*"
                     r"|DECAY CLSD|DECAY OPEN|(?!P\.|TONE |REV |ALL |PITCH |FILTER |F )[A-Z ]+ (DECA|DECAY))$")),
    ("S", re.compile(r"^(SUSTAIN|AMP SUSTAIN|AMP ENV SUST.*|ASUS|E2 SUS)$")),
    ("R", re.compile(r"^(RELEASE|AMP RELEASE|AMP ENV RELE.*|AREL|E2 REL|AMP REL)$")),
)


def envelope(d, voice):
    """[(letter, what the instrument calls it, setting)] for the instrument (the drum picked), A D S R in that order."""
    found = {}
    # (two instruments call their envelopes by number: MS-20's EG2 is the loud one, FORGE's E1)
    skip = {"aphex": ("E1 ",), "forge": ("E2 ",)}.get(getattr(d, "id", ""), ())
    for _name, params in d.pages(voice):
        for p in params:
            if p is None:
                continue
            label = str(d.label(p)).strip().upper()
            letter = next((k for k, rx in NAMES if rx.match(label)), None)
            if letter and not label.startswith(skip) and label not in (x[1] for x in found.values()):
                found[(letter, label)] = (letter, label, p)
    return [v for k in "ADSR" for v in found.values() if v[0] == k]


class Sounds(Keys):
    """The sound page as one list (soundlist.py writes it): every setting of the instrument, small, eight to a row (as a Launchpad's pads), in groups. The one
    picked is drawn big. Left / right picks along the row and on into the next one, X and Y jump to the next / the row before, up / down change it."""
    PER, X0, CW, RH, TOP, BOTTOM, HEAD = 8, 32, 109, 72, 318, 704, 26     # (below the green bands, and left of their upright part)
    HINTS = ("LEFT / RIGHT: PICK A SETTING   UP / DOWN: CHANGE IT", "X: NEXT ROW   Y: ROW BEFORE   L1 / R1: PAGES")

    PADS = hints.SOUND
    SHOWN = 4                            # rows on the screen at once, and a Launchpad's top four are the same ones (None: not laid out so)

    picker = None                        # (the sample picker: given by main.py)
    stage = "INSTR"                      # (the section lit along the top)

    def __init__(self, sound):
        self.sound, self.s, self.text, self.rows = sound, None, None, []
        self.row = self.col = self.scroll = self.first = 0
        self.total = self.drums = self.voice = 0
        self.key = None                  # the instrument it was last laid out for
        self.fresh = True
        self.looked = 0.0
        self.keys_init()
        self.preview = [0.0, 0.0]        # while a setting changes: it sounds until, and next at
        self.named = (None, [])          # the groups and their settings' names (they stay as they are)

    # ---- what there is to draw
    def machine(self):
        e = self.sound.e
        if e.slot is None or not e.slots[e.slot] or not e.drums:
            return None, 0
        d = e.drums
        lane = 0 if synth_shown(e) else self.sound.lane
        lv = getattr(d, "lane_voice", None)
        voice = lv[min(len(lv) - 1, lane)] if lv else lane
        return d, max(0, min(voice, d.voices - 1))

    def refresh(self, now=False):
        """The instrument's settings as they are now. False: nothing to show."""
        e = self.sound.e
        d, voice = self.machine()
        if d is None:
            self.s, self.text, self.rows = None, None, []
            return False
        if now or self.s is None or time.monotonic() - self.looked > 0.05 or (e.slot, e.slots[e.slot]) != self.key:
            self.looked = time.monotonic()
            pages = d.pages(voice)
            key = (id(d), tuple((str(n), tuple(p)) for n, p in pages))
            if self.named[0] != key:
                groups = []
                gone = {p for _l, _n, p in envelope(d, voice)}
                for name, params in pages:
                    items = [(p, str(d.label(p)).upper()) for p in params if p is not None and p not in gone]
                    if items:
                        groups.append((str(name).upper(), items))
                self.named = (key, groups)
            names = getattr(d, "names", None) or []
            vname = (names[voice] if voice < len(names) else "") or str(getattr(d, "title", ""))
            if vname == "EMPTY":
                vname = "EMPTY - PAD %d" % (voice + 1)
            s = {"title": vname.upper(), "groups": [{"name": n, "items": [[p, label, str(d.value_text(p)).upper()] for p, label in items]}
                                                     for n, items in self.named[1]]}
            text = json.dumps(s)
            if text != self.text:
                self.s, self.text = s, text
                self._layout()
        if (e.slot, e.slots[e.slot]) != self.key:         # another instrument: from the top
            self.key = (e.slot, e.slots[e.slot])
            self.fresh = True
            self.col = self.scroll = 0
            self._layout()
        self.drums = 0 if synth_shown(e) else min(16, int(e.drums.lanes))     # a drum instrument: its boxes along the top
        self.voice = min(self.sound.lane, max(0, self.drums - 1))
        if self.fresh:                                                 # the page has just come up: the drum boxes are picked
            self.fresh = False
            self.row = -1 if self.drums else 0
        if not self.drums and self.row < 0:
            self.row = 0
        return bool(self.rows)

    # ---- the buttons
    def picking(self):
        return self.picker is not None and self.picker.active

    def samples(self):
        return samplepage.takes_samples(self.sound.e)

    def filled(self):
        """The Sampler: which drums have a sample (else None)."""
        d = samplepage.sampler(self.sound.e)
        if d is None:
            return None
        import sampler
        return tuple(bool(d.get_param(sampler.sample_param(v))) for v in range(sampler.LANES))

    def let_go(self):
        if self.picker is not None:
            self.picker.close()
        self.release_all()
        self.preview = [0.0, 0.0]
        self.fresh = True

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
        has = self.filled()
        # A sample: Select + A from anywhere; on the Sampler also A on its drum boxes. B hears the picked drum there.
        if name == "a" and self.picker is not None and self.samples() is not None and (select or (has is not None and self.row < 0)):
            self.picker.open(self.voice)
        elif name == "b" and has is not None:
            self.sound.live.drum(self.voice)
        elif name in ("x", "y"):                        # X: the next row, Y: the row before
            self.jump(1 if name == "x" else -1)
        elif self.drums:
            if name == "a":
                self.sound.live.drum(self.voice)              # the picked drum, on any row
        elif name in ("a", "b") and not select:
            self.play(name)
        return None

    def dpad(self, x, y, select=False, repeat=False, times=1):
        if self.picking():
            self.picker.dpad(x, y, select, repeat)
            return
        if not self.refresh():
            return
        if self.playing and self.drums:               # (held since another instrument)
            self.release_all()
        if self.playing:                              # a face button held: left / right the next note, up / down 4
            self.step_keys(x, y)
            return
        if select:
            if x and self.drums:                      # Select + left / right: the next drum
                self.drum(x)
            return
        if self.move(x, y, times if repeat else 1):
            self.preview[0] = time.time() + 0.3

    def drum(self, way):
        sequence.command(self.sound, {"op": "drum", "d": way})
        self.looked = 0.0

    def turn(self, param, way):
        self.sound.e.change_drum(param, way)
        self.sound.live.setting(param)
        self.looked = 0.0

    def undo(self, redo=False):
        pass

    def available(self):
        return self.samples() is None                 # (the instruments with samples have their own page: knobpage.py)

    def tick(self):
        """While a setting is being changed the sound repeats (and stops 0.3 s after the last change)."""
        now = time.time()
        if now < self.preview[0] and now >= self.preview[1]:
            self.preview[1] = now + 0.5
            sequence.command(self.sound, {"op": "preview"})

    def state(self):
        if self.picking():
            return self.picker.state()
        if not self.refresh():
            return ("sound", None)
        return ("sound", self.text, self.row, self.col, self.voice, self.filled())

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

    def window(self):
        """The rows on the screen, always with the picked one among them."""
        if self.row < 0 or not self.SHOWN:
            self.first = 0
        if not self.SHOWN:
            return self.rows
        self.first = max(0, min(len(self.rows) - self.SHOWN, max(self.row - self.SHOWN + 1, min(self.row, self.first))))
        return self.rows[self.first:self.first + self.SHOWN]

    # ---- a Launchpad's top rows (pads.py): a pad for each setting
    def settings(self):
        """([what each place has, in order: "set", or None], the picked one or None), or None: nothing to pick now."""
        if self.picking() or not self.s or not self.rows:
            return None
        there, picked = [], None
        rows = self.window()
        for n, r in enumerate(rows, self.first):
            if n == self.row:
                picked = len(there) + min(self.col, r["n"] - 1)
            there += ["set" if (name or value) and value != "-" else None
                      for _p, name, value in self.s["groups"][r["g"]]["items"][r["from"]:r["from"] + r["n"]]]
            if self.SHOWN:                                             # (each row of settings is a row of pads)
                there += [None] * (self.PER - r["n"])
        return (there, picked, len(rows), "settings") if self.SHOWN else (there, picked)

    def pad(self, i, down, _kind=None):
        """That pad pressed or let go."""
        there = self.settings()
        if down and there and i < len(there[0]) and there[0][i]:
            self.pick_setting(i)

    def pick_setting(self, i):
        if self.SHOWN:
            self.row, self.col = self.first + i // self.PER, i % self.PER
            return
        for n, r in enumerate(self.rows):
            if i < r["n"]:
                self.row, self.col = n, i
                return
            i -= r["n"]

    def move(self, x, y, times=1):
        """The d-pad: left / right along the row, up / down changes the setting (times: how many clicks)."""
        if not self.rows:
            return False
        if self.row < 0:                                               # on the drum boxes: left / right pick the drum
            if x:
                self.drum(x)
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
            param = self.at()[0]
            for _ in range(times):
                self.turn(param, y)
            return True
        return False

    def jump(self, way):
        """X: the next row, Y: the row before (round to the drum boxes, when the instrument has them, and the first row)."""
        if self.rows:
            low = -1 if self.drums else 0
            self.row = low + (self.row - low + way) % (len(self.rows) - low)
            if self.row >= 0:
                self.col = min(self.col, self.rows[self.row]["n"] - 1)

    def draw(self, screen, _what=None):
        if self.picking():
            self.picker.draw(screen)
            return
        screen.blit(bands(), (0, 0))
        draw.top_bar(screen, self.stage)
        self.under(screen)
        top = self.top()
        rows, view = self.rows, self.BOTTOM - top
        if not rows:
            return
        up, left = self.window(), 7 if self.SHOWN else 10
        room = self.CW - (18 if self.SHOWN else 28)                            # (for a box's words)
        self.scroll = up[0]["y"] - self.HEAD
        shown = None
        for n, r in enumerate(up, self.first):
            y = top + r["y"] - self.scroll
            if r["from"] == 0:
                cw(screen, self.X0, y - 20, self.s["groups"][r["g"]]["name"][:40], (110, 110, 110), 8, 2)
            for c in range(r["n"]):
                _p, name, value = self.s["groups"][r["g"]]["items"][r["from"] + c]
                if not (name or value) or value == "-":                          # (an empty place: nothing drawn)
                    continue
                x = self.X0 + c * self.CW
                pygame.draw.rect(screen, (0, 0, 0), (x, y, self.CW - 8, self.RH - 8), border_radius=8)
                pygame.draw.rect(screen, (120, 120, 120), (x, y, self.CW - 8, self.RH - 8), 2, border_radius=8)
                name = short(name, room)
                cw(screen, x + left, y + 9, name, (150, 150, 150), 8, 2)
                vp, vk = next(((p_, k_) for p_, k_ in ((16, 2), (8, 3), (8, 2)) if cw(screen, 0, 0, value, 0, p_, k_, draw=False) <= room), (8, 2))
                value = short(value, room) if (vp, vk) == (8, 2) else value
                cw(screen, x + left, y + 32 + (6 if vp == 8 else 0), value, (255, 255, 255), vp, vk)
            if n == self.row:
                shown = (r, y)
        title = self.s["title"][:30]
        px, tr = next(((p_, t_) for p_, t_ in ((48, -6), (32, -4), (24, -3), (16, -2)) if cw(screen, 0, 0, title, 0, p_, 3.2, t_, draw=False) <= 980), (16, -2))
        cap = (_font(px).cap_h if _font(px) else 7) * 3.2
        cw(screen, self.X0, int((29 + 150) // 2 - cap / 2), title, (255, 255, 255), px, 3.2, tr)
        if self.drums:                                                         # the drums along the top: the picked one filled
            has = self.filled()                                                # (the Sampler: a bright outline = a sample in it)
            for i in range(self.drums):
                box = pygame.Rect(self.X0 + i * 60, 156, 54, 40)
                here = i == self.voice
                pygame.draw.rect(screen, MENU_WHITE if here else (0, 0, 0), box, border_radius=6)
                full = has is not None and has[i]
                pygame.draw.rect(screen, (168, 198, 144) if full else (120, 120, 120), box, 4 if full else 2, border_radius=6)
                label = str(i + 1)
                lw = cw(screen, 0, 0, label, 0, 8, 2.4, draw=False)
                cw(screen, box.centerx - lw // 2, box.centery - 9, label,
                   (0, 0, 0) if here else (168, 198, 144) if full else (150, 150, 150), 8, 2.4)
                if here and self.row < 0:
                    pygame.draw.rect(screen, (255, 255, 255), box.inflate(10, 10), 4, border_radius=9)
        for k, line in enumerate(hints.pick(self.HINTS, self.PADS)):
            words(screen, 12, 718 + k * 24, line, (255, 255, 255) if k == 0 else (150, 150, 150), 2)
        if shown:                                                              # the picked one: big, over its neighbours
            r, y = shown
            _p, name, value = self.at()
            if not (name or value) or value == "-":
                shown = None
        if shown:
            width, height = max(200, min(1000, cw(screen, 0, 0, value, 0, 16, 2, draw=False) + 24)), 92     # (wider for a long name)
            x = max(8, min(1016 - width, self.X0 + min(self.col, r["n"] - 1) * self.CW + (self.CW - 8) // 2 - width // 2))
            y0 = y + (self.RH - 8) // 2 - height // 2
            pygame.draw.rect(screen, MENU_WHITE, (x, y0, width, height), border_radius=12)
            cw(screen, x + 12, y0 + 13, name[:15], (0, 0, 0), 8, 2)
            for k in (4, 3, 2):
                if cw(screen, 0, 0, value, 0, 16, k, draw=False) <= width - 24:
                    break
            cw(screen, x + 12, y0 + 40, value, (0, 0, 0), 16, k)
        if len(up) < len(rows):                                                # where the window is, a thin bar at the edge
            bar = top + int(view * self.scroll / self.total)
            screen.fill((90, 90, 90), (1018, bar, 4, max(12, int(view * view / self.total))))
