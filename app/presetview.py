"""A synth's presets, its first page: the one you are on in a box. Left / right goes through yours (saved in the old
Console), the synth's own and Console's, each heard as you land on it; Select + left / right: the bank."""
import json
import os
import time

import pygame

import draw
from draw import cw
from sequence import synth_shown
from soundview import Keys, bands, words

NAME_WAIT = 0.25                        # the synth needs a moment after a preset before its name is read


def kept_names():
    """The synths' own preset names (read from a synth only once you land on a preset, so they were read beforehand)."""
    names, home = {}, os.environ.get("CONSOLE_HOME", "/userdata/console-brick")
    for path in (os.path.join(home, "mpc", "preset-names.json"), os.path.join(home, "data", "preset-names.json")):
        try:
            with open(path) as fh:
                for key, name in json.load(fh).items():
                    machine, bank, n = key.split("|")
                    names[(machine, int(bank), int(n))] = name
        except (OSError, ValueError, AttributeError):
            pass
    return names


class Presets(Keys):
    X0 = 60

    def __init__(self, sound):
        self.sound = sound
        self.pos, self.landed, self.seen = 0, 0.0, None
        self.names = kept_names()        # (machine, bank, n) -> name: those that come with Console, then as they're read
        self.mine, self.ours = [], []
        self.looked = 0.0
        self.s = None
        self.keys_init()

    # ---- the list
    def d(self):
        e = self.sound.e
        return e.drums if synth_shown(e) else None

    def available(self):
        d = self.d()
        return bool(d and hasattr(d, "has_presets") and getattr(d, "sample_param_index", None) is None)

    def kits(self):
        import audio
        return os.path.join(audio.DATA, "kits", self.d().machine)

    def ours_dir(self):
        return os.path.join(os.environ.get("CONSOLE_HOME", "/userdata/console-brick"), "pi-app", "presets", self.d().machine)

    def builtin(self):
        d = self.d()
        return d.preset_count() if d.has_presets() else 0

    def total(self):
        return len(self.mine) + self.builtin() + len(self.ours)

    def path(self, i):
        """The file behind place i (yours or Console's), or None: the synth's own."""
        if i < len(self.mine):
            return os.path.join(self.kits(), self.mine[i] + ".json")
        k = i - len(self.mine) - self.builtin()
        if 0 <= k < len(self.ours):
            return os.path.join(self.ours_dir(), self.ours[k] + ".json")
        return None

    def sync(self):
        """Coming to the page (or another synth, or bank): the list, and where its current sound is in it."""
        d = self.d()
        key = (d.machine, d.bank() if d.has_presets() else 0)
        if key == self.seen:
            return

        def files(folder):
            try:
                return sorted((f[:-5] for f in os.listdir(folder) if f.endswith(".json") and not f.startswith(".")), key=str.lower)
            except OSError:
                return []
        self.mine, self.ours = files(self.kits()), files(self.ours_dir())
        self.pos = max(0, min(self.total() - 1, len(self.mine) + (d.preset_now() if d.has_presets() else 0)))
        self.seen = key

    def name(self, i):
        """(the preset's name, True for one of yours)."""
        d = self.d()
        if i < len(self.mine):
            return self.mine[i].upper(), True
        k = i - len(self.mine) - self.builtin()
        if 0 <= k < len(self.ours):
            return self.ours[k].upper(), False
        n = i - len(self.mine)
        key = (d.machine, d.bank(), n)
        if key not in self.names and i == self.pos and time.monotonic() - self.landed > NAME_WAIT and d.preset_now() == n:
            found = d.preset_name()
            if found:
                self.names[key] = found
        info = d.preset_info or {}
        if key not in self.names and info.get("menu"):               # (a synth whose presets are a menu: every name is known)
            options = d.params[d.preset_param()]["options"]
            if n < len(options):
                self.names[key] = str(options[n]).title()
        return ("%d %s" % (n + 1, self.names[key])).upper() if key in self.names else "PRESET %d" % (n + 1), False

    def bank_label(self):
        d = self.d()
        banks = d.banks() if d.has_presets() else []
        if len(banks) < 2:
            return None
        b = d.bank()
        lab = next((text for text, ix in banks if ix == b), banks[0][0])
        return lab.rsplit(".", 1)[0] if lab.lower().endswith((".syx", ".fxb", ".bin")) else lab

    # ---- changing
    def turn(self, way):
        self.sync()
        new = max(0, min(self.total() - 1, self.pos + way))
        if not self.total() or new == self.pos:
            return
        d, e = self.d(), self.sound.e
        self.pos, self.landed = new, time.monotonic()
        path = self.path(new)
        if path:
            try:
                with open(path) as fh:
                    data = json.load(fh)
                d.load_kit(list(data["values"]))
                if new < len(self.mine):
                    self.inserts(data.get("inserts"))
            except (OSError, ValueError, KeyError, TypeError) as ex:
                print("preset:", type(ex).__name__, ex, flush=True)
        else:
            d.set_preset(new - len(self.mine))
        with e.lock:
            e.dirty.add(-1)                         # the song keeps the sound

    def inserts(self, saved):
        """One of yours keeps the instrument's two insert effects with it."""
        fx, slot = self.sound.inserts, self.sound.e.slot
        if not isinstance(saved, list) or fx is None or slot is None:
            return
        for p in (0, 1):
            one = saved[p] if p < len(saved) else None
            ins = fx.one(slot, p)
            if one and one.get("fx"):
                ins.from_json(one)
            elif ins.index:
                ins.choose(0)
        fx.save()

    def bank(self, way):
        self.sync()
        d, e = self.d(), self.sound.e
        banks = d.banks() if d.has_presets() else []
        if len(banks) < 2:
            return
        idx = [ix for _text, ix in banks]
        at = idx.index(d.bank()) if d.bank() in idx else 0
        new = idx[max(0, min(len(idx) - 1, at + way))]
        if new == d.bank():
            return
        d.set_bank(new)
        self.pos, self.landed = len(self.mine), time.monotonic()      # its first preset (the bank loads it)
        self.seen = (d.machine, new)
        with e.lock:
            e.dirty.add(-1)

    # ---- the page
    def let_go(self):
        self.release_all()
        self.seen = None

    def undo(self, redo=False):
        pass

    def button(self, name, down, select):
        if not down:
            self.release(name)
        elif self.available() and name in ("a", "b", "x", "y") and not select:
            self.play(name)
        return None

    def dpad(self, x, y, select=False, repeat=False):
        if not self.available():
            return
        if self.playing:
            self.step_keys(x, y)
        elif x:
            self.bank(x) if select else self.turn(x)
        self.looked = 0.0

    def state(self):
        if not self.available():
            self.s = None
            return ("presets", None)
        if self.s is None or time.monotonic() - self.looked > 0.05:
            self.looked = time.monotonic()
            self.sync()
            n = self.total()
            name, mine = self.name(self.pos) if n else ("NONE", False)
            bank = self.bank_label()
            self.s = {"top": ("BANK " + str(bank).upper()) if bank else "", "name": name, "mine": mine, "pos": self.pos, "n": n}
        return ("presets", json.dumps(self.s))

    def draw(self, screen, _what=None):
        s = self.s
        screen.blit(bands(), (0, 0))
        draw.top_bar(screen, "INSTR")
        if s is None:
            return
        cw(screen, 32, int((29 + 150) // 2 - 30 * 3.2 / 2), "PRESETS", (255, 255, 255), 48, 3.2, -6)
        if s["top"]:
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
        if s["mine"]:
            cw(screen, 880 - cw(screen, 0, 0, "MINE", 0, 8, 2, draw=False), 484, "MINE", (150, 150, 150), 8, 2)
        for k, line in enumerate(("LEFT / RIGHT: PICK A PRESET", "L1 / R1: PAGES")):
            words(screen, 12, 718 + k * 24, line, (255, 255, 255) if k == 0 else (150, 150, 150), 2)
