"""The MIX section: the mixer (each instrument's level; Select: its pan; A: mute), the reverb, the delay, and the two
song insert effects. L1 / R1 go through them."""
import time

from gridpage import MOVE, Grid, Insert

PAN_SHOWS = 1.5             # seconds a pan stays on show after it was changed


def pan_text(p):
    return "C" if abs(p) < 0.02 else ("L%d" % round(-p * 100) if p < 0 else "R%d" % round(p * 100))


class Mixer(Grid):
    stage = "MIX"
    HINTS = (MOVE, "L1 / R1: PAGES")

    def __init__(self, sound):
        Grid.__init__(self, sound)
        self.select, self.panned = False, {}            # slot -> when its pan was last changed

    def available(self):
        return True

    def title(self):
        return "MIXER"

    def pairs(self):
        import listpage
        e = self.sound.e
        titles = dict((m, str(t).upper()) for m, t in listpage._machines())
        out = []
        for i in range(8):
            mid = e.slots[i]
            if not mid:
                out.append((str(i + 1), "-"))
                continue
            if i in e.slot_mutes:
                value = "MUTE"
            elif self.select or time.monotonic() - self.panned.get(i, -9.0) < PAN_SHOWS:
                value = pan_text(e.inst_pans[i])
            else:
                value = "%d" % round(max(0.0, min(1.0, float(e.inst_levels[i]))) * 100)
            out.append((titles.get(mid, mid), value))
        return out

    def change(self, i, way, times):
        e = self.sound.e
        if not e.slots[i]:
            return
        if self.select:
            e.change_inst_pan(i, way * times * 0.01)
            self.panned[i] = time.monotonic()
        else:
            e.change_inst_level(i, way * times * 0.01)

    def button(self, name, down, select):
        self.select = select
        if name == "a":
            if down and self.refresh():
                i = self.row * 4 + self.col
                if self.sound.e.slots[i]:
                    self.sound.e.mute_slot(i)
                    self.looked = 0.0
            return None
        return Grid.button(self, name, down, select)

    def dpad(self, x, y, select=False, repeat=False, times=1):
        self.select = select
        Grid.dpad(self, x, y, select, repeat, times)


class Effect(Grid):
    """The reverb's or the delay's own settings (each instrument's send is on its SENDS page)."""
    stage = "MIX"
    KNOBS = {"reverb": (("rev_size", "SIZE"), ("rev_tone", "TONE"), ("rev_level", "LEVEL"), ("rev_width", "WIDTH")),
             "delay": (("dly_time", "TIME"), ("dly_feedback", "FEEDBACK"), ("dly_level", "LEVEL"))}

    def __init__(self, sound, which):
        Grid.__init__(self, sound)
        self.which = which

    def available(self):
        return True

    def title(self):
        return self.which.upper()

    def pairs(self):
        fx = self.sound.e.fx
        return [(name, fx[key] if key == "dly_time" else "%d%%" % round(fx[key] * 100)) for key, name in self.KNOBS[self.which]]

    def change(self, i, way, times):
        key = self.KNOBS[self.which][i][0]
        self.sound.e.change_fx(key, way if key == "dly_time" else way * times * 0.01)


class SongEffect(Insert):
    """SONG INSERT 1 / 2: one effect for the whole song (every instrument has its copy of it)."""
    stage = "MIX"

    def available(self):
        return self.sound.inserts is not None

    def ins(self):
        return self.sound.inserts.on_song(self.pos)

    def whose(self):
        return None                                           # (the song's own, whichever instrument is up)

    def choices(self):
        import insertfx
        return [c for c in Insert.choices(self) if c[0] not in insertfx.SONG_SKIP or c[2] == self.ins().index]

    def chosen(self):
        mid = self.picked()
        if self.mode == "edit" or mid == "__edit__":
            Insert.chosen(self)
            return
        fx = self.sound.inserts
        self.keep_was(mid)
        self.ins().choose(next((c[2] for c in self.choices() if c[0] == mid), 0), fx.loaded())
        fx.save()
        self.mode, self.looked = None, 0.0
