"""An instrument's pages of eight settings, two rows of four: LFO 1 and 2, its two insert effects (A: choose the
effect), its sends, and a synth's two arpeggiator pages. Left / right picks a setting, up / down changes it."""
import hints
import time

import pygame

import pictures
from draw import cw
from sequence import synth_shown
from soundview import Sounds

WHITE, GREY = (235, 235, 235), (150, 150, 150)
MOVE = "LEFT / RIGHT: PICK A SETTING   UP / DOWN: CHANGE IT"


class Grid(Sounds):
    PER, CW, SHOWN, PADS = 4, 146, None, hints.SETTINGS
    HINTS = (MOVE, "L1 / R1: PAGES")
    faster = True                       # (a held d-pad runs on faster)
    AT = [0, 0]                         # the picked place: the same one from page to page
    row = property(lambda self: Grid.AT[0], lambda self, v: Grid.AT.__setitem__(0, v))
    col = property(lambda self: Grid.AT[1], lambda self, v: Grid.AT.__setitem__(1, v))

    def title(self):
        raise NotImplementedError

    def pairs(self):
        """[(name, value)] for the eight places (fewer: the rest stay empty)."""
        raise NotImplementedError

    def change(self, i, way, times):
        raise NotImplementedError

    def available(self):
        e = self.sound.e
        return bool(e.slot is not None and e.slots[e.slot] and e.drums)

    def refresh(self, now=False):
        if not self.available():
            self.s, self.rows = None, []
            return False
        if now or self.s is None or time.monotonic() - self.looked > 0.05:
            self.looked = time.monotonic()
            pairs = list(self.pairs())[:12]
            pairs += [("", "")] * ((8 if len(pairs) <= 8 else 12) - len(pairs))      # (more than eight: a third row)
            s = {"title": self.title(), "groups": [{"name": "", "items": [[i, str(a).upper(), str(b).upper()]
                                                                          for i, (a, b) in enumerate(pairs)]}]}
            if s != self.s:
                self.s = s
                self.text = repr(s)
                self._layout()
        self.drums = 0
        self.row, self.col = max(0, min(len(self.rows) - 1, self.row)), max(0, min(3, self.col))
        if not self.filled(self.row * 4 + self.col):          # never on an empty place
            self.put(next((i for i in range(self.count()) if self.filled(i)), 0))
        return True

    def count(self):
        return len(self.s["groups"][0]["items"])

    def filled(self, i):
        _p, name, value = self.s["groups"][0]["items"][i]
        return bool(name or value) and value != "-"

    def put(self, i):
        self.row, self.col = i // 4, i % 4

    def move(self, x, y, times=1):
        here = self.row * 4 + self.col
        if x:                                                   # on to the next setting there is (empty places are passed)
            full = [i for i in range(self.count()) if self.filled(i)]
            if full:
                self.put(full[(full.index(here) + x) % len(full)] if here in full else full[0])
        if y and self.filled(here):
            self.change(here, y, times)
            self.looked = 0.0
            return True
        return False

    def button(self, name, down, select):
        return "back" if name == "b" and down else None

    def dpad(self, x, y, select=False, repeat=False, times=1):
        if self.refresh():
            self.move(x, y, times if repeat else 1)

    def let_go(self):
        self.preview = [0.0, 0.0]

    def tick(self):
        pass                            # (only the sound and envelope pages play what you change)

    def state(self):
        if not self.refresh():
            return (type(self).__name__, None)
        return (type(self).__name__, self.text, self.row, self.col)

    def draw(self, screen, what=None):
        self.TOP = Sounds.TOP
        Sounds.draw(self, screen, what)


def step(at, way, n):
    return max(0, min(n - 1, at + way))


class Lfo(Grid):
    def __init__(self, sound, which):
        Grid.__init__(self, sound)
        self.which = which                      # 0: LFO 1, 1: LFO 2

    def _each(self):
        """How many drums have LFOs of their own (a sampler: all of them), and the drum you're on."""
        import lfo
        n = lfo.per_drum(self.sound.e.drums)
        return n, (min(self.sound.lane, n - 1) if n else 0)

    def cur(self):
        """This LFO, in the pattern (for a sampler: of the drum you're on)."""
        import lfo
        e = self.sound.e
        n, voice = self._each()
        pat = e.seq.pattern
        if not n:
            return lfo.of(pat)[self.which]
        old = getattr(pat, "lfos", None) is not None and len(pat.lfos) < n * lfo.COUNT
        lfos = lfo.of(pat, n * lfo.COUNT)
        if old:
            lfo.spread(pat, e.drums)            # (a song from before each drum had its own)
        return lfos[voice * lfo.COUNT + self.which]

    def inserts(self):
        """[dest] the number settings of the two insert effects: the LFO can move them too."""
        import lfo
        fx, out = self.sound.inserts, []
        if fx is None:
            return out
        for pos in (0, 1):
            ins = fx.one(self.sound.e.slot, pos)
            if ins.h:
                out += [lfo.INSERT_DEST + 8 * pos + i for i, p in enumerate(ins.params) if not p[6]]
        return out

    def dests(self):
        import lfo
        n, voice = self._each()
        return lfo.settings_dest(self.sound.e.drums, voice if n else None) + self.inserts()

    def title(self):
        n, voice = self._each()
        return "%sLFO %d" % ("D%d " % (voice + 1) if n else "", self.which + 1)

    def pairs(self):
        import lfo
        d, v = self.sound.e.drums, self.cur()
        at, dest = v["dest"], "OFF"
        if at >= lfo.INSERT_DEST:
            if at in self.inserts():
                pos, i = divmod(at - lfo.INSERT_DEST, 8)
                dest = "I%d %s" % (pos + 1, self.sound.inserts.one(self.sound.e.slot, pos).params[i][1])
        elif 0 <= at < getattr(d, "param_count", 0):
            dest = str(d.label(at))
            if getattr(d, "id", "") == "sampler":
                dest = "D%d %s" % (d.params[at]["voice"] + 1, dest)
        return [("DEST", dest[:9]), ("WAVE", lfo.WAVES[v["wave"]]), ("SPEED", lfo.SPEEDS[v["speed"]][0]),
                ("DEPTH", "%+d%%" % v["depth"]), ("PHASE", "%d%%" % v["phase"]), ("MODE", lfo.MODES[v["mode"]])]

    def change(self, i, way, times):
        import lfo
        v = self.cur()
        if i == 0:
            opts = [-1] + self.dests()
            v["dest"] = opts[step(opts.index(v["dest"]) if v["dest"] in opts else 0, way, len(opts))]
        elif i == 1:
            v["wave"] = step(v["wave"], way, len(lfo.WAVES))
        elif i == 2:
            v["speed"] = lfo.next_speed(v["speed"], way)
        elif i == 3:
            v["depth"] = max(-100, min(100, v["depth"] + way * times))
        elif i == 4:
            v["phase"] = max(0, min(100, v["phase"] + way * times))
        else:
            v["mode"] = step(v["mode"], way, len(lfo.MODES))
        self.sound.e.seq_changed()


class Insert(Grid):
    """One of the instrument's two insert effects. A: the list of effects (NO EFFECT, A to Z, EDIT)."""
    HINTS = (MOVE, "L1 / R1: PAGES")

    def __init__(self, sound, pos):
        Grid.__init__(self, sound)
        self.pos = pos
        self.mode, self.items, self.pick = None, [], 0      # (mode "pick": the pictures are up; "edit": which are offered)
        self.pictures = pictures.Pictures("fximg")
        self.was = {}                                       # instrument -> the effect up / down goes back to from NO EFFECT

    def available(self):
        return self.sound.inserts is not None and Grid.available(self)

    def ins(self):
        return self.sound.inserts.one(self.sound.e.slot, self.pos)

    def title(self):
        ins = self.ins()
        if ins.error:
            return str(ins.error).upper()[:24]
        return ins.name().upper()[:14] if ins.index else "INSERT %d: NONE" % (self.pos + 1)

    def pairs(self):
        ins = self.ins()
        out = []
        for i in range(max(8, len(ins.params))):
            label, shown = ins.text(i)
            out.append((label, shown if label else ""))
        return out

    def change(self, i, way, times):
        ins = self.ins()
        if i < len(ins.params):
            ins.knob(i, way * (1 if ins.params[i][6] else times))      # (a list moves one at a time)
            self.sound.inserts.save()

    # ---- the list of effects
    def hidden(self):
        return set(self.sound.e.settings.get("hidden_effects", []))

    def choices(self):
        import catalog
        return sorted(((f["id"], f["title"].upper(), i) for i, f in enumerate(catalog.FX, 1)), key=lambda c: c[1])

    def start_pick(self):
        hid, now = self.hidden(), self.ins().index
        shown = [c for c in self.choices() if c[0] not in hid or c[2] == now]      # (the one in use stays)
        self.items = [("none", "NO EFFECT")] + [(c[0], c[1]) for c in shown] + [("__edit__", "EDIT")]
        self.pictures.start(self.items, next((k for k, c in enumerate(shown, 1) if c[2] == now), 0))
        self.mode = "pick"

    def whose(self):
        return self.sound.e.slot

    def keep_was(self, mid):
        """NO EFFECT is chosen: the one that was there is the one to go back to."""
        now = next((c[0] for c in self.choices() if c[2] == self.ins().index), None)
        if mid == "none" and now:
            self.was[self.whose()] = now

    def none_and_back(self, way):
        """Up / down in the list: to NO EFFECT, and from there back to the effect you were on."""
        at = self.pictures.pick
        here = self.items[at][0]
        if here == "none":
            to = next((k for k, item in enumerate(self.items) if item[0] == self.was.get(self.whose())), None)
            if to is None:
                return
        else:
            to = 0
            if here != "__edit__":
                self.was[self.whose()] = here
        self.pictures.turn(to - at)
        self.pictures.at = float(self.pictures.to + (1 if way > 0 else -1))     # (one picture slides, not all between)

    def picked(self):
        return self.items[self.pictures.pick if self.mode == "pick" else self.pick][0]

    def chosen(self):
        mid = self.picked()
        if self.mode == "edit":                              # offered or not
            hid = self.hidden()
            self.sound.e.remember("hidden_effects", sorted(hid - {mid} if mid in hid else hid | {mid}))
        elif mid == "__edit__":
            self.items = [(c[0], c[1]) for c in self.choices()]
            self.pick, self.mode = 0, "edit"
        else:
            self.keep_was(mid)
            self.ins().choose(next((c[2] for c in self.choices() if c[0] == mid), 0))
            self.sound.inserts.save()
            self.mode, self.looked = None, 0.0

    def button(self, name, down, select):
        if not down:
            return None
        if self.mode:
            if name == "a":
                self.chosen()
            elif name == "b":
                self.start_pick() if self.mode == "edit" else setattr(self, "mode", None)
            return None
        if name == "a" and self.refresh():
            self.start_pick()
            return None
        return Grid.button(self, name, down, select)

    def settings(self):
        return None if self.mode else Grid.settings(self)

    def dpad(self, x, y, select=False, repeat=False, times=1):
        if self.mode == "pick":
            if x:
                self.pictures.turn(x)
            elif y and not repeat:
                self.none_and_back(y)
            return
        if self.mode:
            if y:
                self.pick = step(self.pick, -y, len(self.items))
            return
        Grid.dpad(self, x, y, select, repeat, times)

    def let_go(self):
        Grid.let_go(self)
        self.mode = None

    def state(self):
        if self.mode:
            return ("effects", self.mode, self.pick, tuple(sorted(self.hidden())), self.pictures.state() if self.mode == "pick" else None)
        return Grid.state(self)

    def draw(self, screen, what=None):
        if self.mode == "pick":
            self.pictures.draw(screen)
        elif self.mode:
            pictures.draw_ticks(screen, self.items, self.pick, self.hidden())
        else:
            Grid.draw(self, screen, what)


class Sends(Grid):
    """This instrument's sends to the reverb and the delay, and how much of each song insert it hears."""

    def title(self):
        return "SENDS"

    def songs(self):
        fx = self.sound.inserts
        return [] if fx is None else [fx.on_song(p) for p in (0, 1)]

    def pairs(self):
        e, out = self.sound.e, []
        for kind in ("reverb", "delay"):
            v = e.inst_send(kind)
            out.append((kind.upper(), "%d%%" % round(v * 100) if v is not None else "OWN FX"))
        for p, sf in enumerate(self.songs()):
            out.append(("INS %d" % (p + 1), "%d%%" % sf.amount(e.slot) if sf.index else "NONE"))
        return out

    def change(self, i, way, times):
        e = self.sound.e
        if i < 2:
            e.change_inst_sends("reverb" if i == 0 else "delay", way * times * 0.01)
            return
        sf = self.songs()[i - 2]
        if sf.index:
            sf.set_amount(e.slot, sf.amount(e.slot) + way * times)
            self.sound.inserts.save()


class Arp(Grid):
    """A synth's arpeggiator: page 1 (on, mode...) and 2 (glide, bend), with its rhythm's 16 steps along the top.
    Select + left / right picks a step, Select + up / down what it plays (rest, note, accent)."""
    HINTS = (MOVE, "SELECT + LEFT / RIGHT: PICK A STEP   SELECT + UP / DOWN: CHANGE IT")

    def __init__(self, sound, second):
        Grid.__init__(self, sound)
        self.second, self.step = second, 0

    def available(self):
        return Grid.available(self) and synth_shown(self.sound.e)

    def cfg(self):
        return self.sound.e.seq.arp_cfg

    def title(self):
        return ("ARP 2" if self.second else "ARP") + ("  ON" if self.cfg()["on"] else "  OFF")

    def pairs(self):
        import arp
        import sequencer
        c = self.cfg()
        if self.second:
            return [("GLIDE", "%d%%" % c["glide"] if c["glide"] else "OFF"), ("BEND", "%+d%%" % c["bend"] if c["bend"] else "OFF")]
        return [("ON", "ON" if c["on"] else "OFF"), ("MODE", arp.MODES[c["mode"]]), ("OCT", str(c["oct"])),
                ("RATE", sequencer.RATES[c["rate"]][0]), ("GATE", "%d%%" % c["gate"]), ("HOLD", "ON" if c["hold"] else "OFF"),
                ("STYLE", arp.STYLES[c["style"]])]

    def change(self, i, way, times):
        import arp
        import sequencer
        c = self.cfg()
        if self.second:
            key, lo = (("glide", 0), ("bend", -100))[i]
            c[key] = max(lo, min(100, c[key] + way * times))
        elif i in (0, 5):
            c["on" if i == 0 else "hold"] = 1 if way > 0 else 0
        elif i == 1:
            c["mode"] = step(c["mode"], way, len(arp.MODES))
        elif i == 2:
            c["oct"] = max(1, min(4, c["oct"] + way))
        elif i == 3:
            c["rate"] = sequencer.next_rate(c["rate"], way)
        elif i == 4:
            c["gate"] = max(10, min(200, c["gate"] + way * times))
        else:
            c["style"] = step(c["style"], way, len(arp.STYLES))
        self.sound.e.seq_changed()

    def dpad(self, x, y, select=False, repeat=False, times=1):
        if not select:
            Grid.dpad(self, x, y, select, repeat, times)
        elif self.refresh():
            if x:
                self.step = (self.step + x) % 16
            elif y and not repeat:
                r = self.cfg()["rhythm"]
                r[self.step] = step(r[self.step], y, 3)
                self.sound.e.seq_changed()

    def state(self):
        s = Grid.state(self)
        return s + (tuple(self.cfg()["rhythm"]), self.step) if s[1] else s

    def under(self, screen):
        for i, r in enumerate(self.cfg()["rhythm"][:16]):      # a rest empty, a note half filled, an accent filled
            box = pygame.Rect(self.X0 + i * 56, 150, 50, 40)
            pygame.draw.rect(screen, (0, 0, 0), box, border_radius=6)
            if r == 2:
                pygame.draw.rect(screen, WHITE, box, border_radius=6)
            elif r == 1:
                pygame.draw.rect(screen, GREY, (box.x, box.centery, box.w, box.h // 2), border_bottom_left_radius=6,
                                 border_bottom_right_radius=6)
            pygame.draw.rect(screen, (120, 120, 120), box, 2, border_radius=6)
            label = str(i + 1)
            lw = cw(screen, 0, 0, label, 0, 8, 2.4, draw=False)
            ink = (0, 0, 0) if r == 2 else (255, 255, 255) if i % 4 == 0 else GREY
            cw(screen, box.centerx - lw // 2, box.y + (6 if r == 1 else 11), label, ink, 8, 2.4)
            if i == self.step:
                pygame.draw.rect(screen, (255, 255, 255), box.inflate(10, 10), 4, border_radius=9)
