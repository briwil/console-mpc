"""Console, made for the TrimUI Brick: one program that makes the sound, reads the buttons and draws the screen.
(run.sh starts it.) MENU asks to quit."""
import hints
import faulthandler
import os
import signal
import subprocess
import sys
import time
import traceback
from xml.etree import ElementTree

faulthandler.enable(all_threads=True)
sys.path.append("/userdata/console-libs")

import sound                      # noqa: E402

A, B, X, Y, L1, R1, L2, R2, MENU, START, SELECT = 5, 4, 6, 7, 8, 9, 10, 11, 12, 13, 14
SECTIONS = ("inst", "song", "mix", "tape")        # L2 / R2
BACK_TWICE, BACK_LONG = 0.6, 0.6          # B leaves an instrument's page when pressed twice this close, or held this long
PAGE_BUTTONS = {A: "a", B: "b", X: "x", Y: "y", L1: "l1", R1: "r1"}
WHITE, GREY = (235, 235, 235), (150, 150, 150)


def stick_button(name, which, files=("/userdata/system/configs/emulationstation/es_input.cfg",
                                     "/usr/share/emulationstation/es_input.cfg")):
    """R3's / L3's number on the controller called name, from the Brick's own button settings (None: not found)."""
    for path in files:
        try:
            for pad in ElementTree.parse(path).getroot().iter("inputConfig"):
                if pad.get("deviceName") != name:
                    continue
                for i in pad.iter("input"):
                    n = int(i.get("id", -1))
                    if i.get("name") == which and i.get("type") == "button" and n not in (
                            A, B, X, Y, L1, R1, L2, R2, MENU, START, SELECT):
                        return n
        except (OSError, ValueError, ElementTree.ParseError):
            pass
    return None


def volume_asker():
    """A little helper, started before the sound is, that asks the system for the volume: once the sound runs, no more
    programs are started (it hung the Brick)."""
    script = ("while read x; do v=$(knulli-audio getSystemVolume 2>/dev/null || batocera-audio getSystemVolume 2>/dev/null); "
              "echo ${v:-x}; done")
    try:
        p = subprocess.Popen(["sh", "-c", script], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    except OSError:
        return lambda: None

    def ask():
        try:
            p.stdin.write("\n")
            p.stdin.flush()
            return max(0, min(100, int(p.stdout.readline().split()[0])))
        except (OSError, ValueError, IndexError):
            return None
    return ask


HELD_BACK = ("presets", "sound", "knobs", "env", "knobenv")      # where B sounds, and held a while goes back


class App:
    def __init__(self, screen, snd):
        import autopage
        import envview
        import gridpage
        import knobpage
        import listpage
        import menuview
        import songview
        self.deck = songview
        import mixpage
        import pianopage
        import presetview
        import samplepage
        import songpage
        import tapeview
        import soundview
        self.screen, self.sound = screen, snd
        self.song = songpage.SongPage(snd)
        self.list = listpage.ListPage(snd)
        picker = samplepage.Picker(snd)
        # an instrument's pages, in L1 / R1 order
        self.pages = {"presets": presetview.Presets(snd), "sound": soundview.Sounds(snd),
                      "knobs": knobpage.Knobs(snd), "sample": samplepage.SamplePage(snd, picker),
                      "env": envview.Envelope(snd), "knobenv": knobpage.SampleEnvelope(snd),
                      "seq": pianopage.Roll(snd), "auto": autopage.Auto(snd),
                      "lfo1": gridpage.Lfo(snd, 0), "lfo2": gridpage.Lfo(snd, 1),
                      "insert1": gridpage.Insert(snd, 0), "insert2": gridpage.Insert(snd, 1), "sends": gridpage.Sends(snd),
                      "arp": gridpage.Arp(snd, False), "arp2": gridpage.Arp(snd, True)}
        self.pages["sound"].picker = self.pages["knobs"].picker = picker
        # the MIX section's pages, in L1 / R1 order
        self.mix = [mixpage.Mixer(snd), mixpage.Effect(snd, "reverb"), mixpage.Effect(snd, "delay"),
                    mixpage.SongEffect(snd, 0), mixpage.SongEffect(snd, 1)]
        self.mixing = 0
        import click
        import mapview
        import pads
        import usbin
        self.click = click.Click(snd)                        # the metronome and the count-in
        self.map = mapview.Map()                             # the map between the pages
        self.was_at = None                                  # (the page it last saw)
        self.usb = usbin.UsbInput()                          # sound from a USB interface
        self.link = None                                     # Ableton Link, when it is installed
        self.tape, self.tapes = tapeview.pages(snd)          # the TAPE section's pages, in L1 / R1 order
        self.taping = 0
        self.section, self.inside = "inst", None              # inside: the instrument's page that is up, else its list
        self.last = {}                                        # (slot, instrument) -> the page you were on with it
        self.l3 = self.r3 = None
        self.select = False
        self.asking_quit = False
        self.quit = False
        self.held, self.again, self.held_since = (0, 0), 0.0, 0.0
        self.from_pads = False
        self.back_tap = self.back_down = self.back_hold = 0.0
        self.menu = menuview.Menu(self)
        self.pads = pads.Pads(self)                          # a Launchpad or keyboard
        self.pages["seq"].playing_pads = self.pads.playing
        self.pages["seq"].controller = lambda: self.pads.connected
        self.tape.outside = lambda: self.usb.on
        self.tape.click = self.click
        self.click.sequencer = lambda: self.section == "inst" and self.inside in ("seq", "auto")

    def page(self):
        """The page that is up."""
        if self.section == "song":
            return self.song
        if self.section == "mix":
            return self.mix[self.mixing]
        if self.section == "tape":
            return self.tapes[self.taping]
        return self.pages[self.inside] if self.inside else self.list

    def key(self):
        e = self.sound.e
        return (e.slot, e.slots[e.slot]) if e.slot is not None else None

    def leave(self):
        """What is held on a page is let go."""
        if self.deck.up():
            self.deck.DECK.leave()
        self.list.let_go()
        if self.section == "mix":
            self.mix[self.mixing].let_go()
        if self.section == "tape":
            self.tapes[self.taping].let_go()
        if self.section == "song":
            self.song.let_go()
        if self.inside:
            self.pages[self.inside].let_go()
        self.back_hold = 0.0

    def at_page(self, what):
        """Whether this page is up: "seq", "sound", or a section."""
        if self.section != "inst":
            return self.section == what
        return self.inside == what or (what == "sound" and self.inside == "knobs")

    def jump(self, what):
        """Straight to the instrument's "sound" or "seq" page, or to "mix" or "tape"."""
        if self.asking_quit or self.at_page(what):
            return
        if self.menu.open:
            self.menu.close()
        if what in SECTIONS:
            self.go_to(what)
            return
        e = self.sound.e
        if self.section != "inst":
            self.go_to("inst")
        if not self.inside and e.slots[self.list.row]:
            self.list.let_go()
            self.open()
        if self.inside:
            self.leave()
            there = self.there()
            self.inside = "knobs" if what == "sound" and "knobs" in there else what if what in there else self.inside
            self.last[self.key()] = self.inside

    def round(self, section):
        """A Launchpad's section button: to that section's first page; there already, its next page, round and round."""
        self.map.cut()
        there = self.section == section and (section != "inst" or self.inside is not None)
        if self.menu.open or self.deck.up():                  # (the menu or the song screen goes, and you are where you were)
            self.menu.close() if self.menu.open else self.leave()
            if there:
                return
        if not there:
            self.jump("sound" if section == "inst" else section)
        elif section == "inst":
            self.turn(1)
        elif section == "mix":
            self.turn_mix(1)
        elif section == "tape":
            self.leave()
            self.taping = (self.taping + 1) % len(self.tapes)

    def asked(self, what, how):
        """A Launchpad's square button (pads.py)."""
        if what == "dpad":
            self.hat(*how, pads=True)
        elif what == "button":
            self.button({"a": A, "b": B, "x": X, "y": Y, "select": SELECT}[how[0]], how[1])
        elif self.asking_quit:
            return
        elif what == "setting":
            if self.settings():
                self.map.cut()
                self.page().pad(*how)
        elif what == "lane":
            if self.at_page("seq") and self.settings():
                self.pages["seq"].lane_to(how, self.sound.live.on)
        elif what == "section" and self.at_page("seq") and (self.settings() or ("",))[-1] == "steps":
            self.pages["seq"].lane_step(how)                  # (the sequencer: the lane the steps are of)
        elif what == "seqmenu":
            if self.at_page("seq") and not self.menu.open:
                self.map.cut()
                self.pages["seq"].menu_round()                # (piano roll, playheads, ENDLESS: open, and round them)
        elif what == "round":
            self.round(how)
        elif what == "section":
            if not self.menu.open and not self.deck.up():
                self.go(how)
        elif what == "play":
            self.play_stop()
        elif what == "metronome":
            self.click.toggle()
        elif what == "record" and self.section == "tape":
            self.tape.record()                                # (as Select + START)
        elif what == "record" and self.on_endless():
            self.pages["seq"].line.button("a")                # (putting notes in, on and off)
        elif what == "record":
            if not (self.section == "inst" and self.inside):       # (it goes on as long as you are on the instrument's pages)
                self.jump("sound")
            if self.section == "inst" and self.inside:
                self.sound.live.toggle()
        elif what == "undo":
            if self.section == "tape":
                self.tape.undo()
            elif self.sound.e.slot is not None and self.sound.e.drums:
                import sequence
                sequence.command(self.sound, {"op": "undo"})

    def go(self, way):
        """L2 / R2: the next section."""
        self.go_to(SECTIONS[(SECTIONS.index(self.section) + way) % len(SECTIONS)])

    def go_to(self, section):
        """Another section (the instrument section starts at its list)."""
        self.leave()
        self.map.leave(self.screen, self)
        self.section = section
        self.inside, self.mixing, self.taping, self.back_tap = None, 0, 0, 0.0
        self.map.arrive(self)
        self.hears()
        if self.section == "inst" and self.sound.e.slot is not None:
            self.list.row = self.sound.e.slot

    def opened(self, new=False):
        """Another project is up: nothing of the last one's pages is kept."""
        self.last.clear()
        self.inside, self.mixing, self.taping, self.back_tap = None, 0, 0, 0.0
        if new:
            self.section, self.list.row = "inst", 0
        self.hears()

    def presets_changed(self):
        self.pages["presets"].seen = None

    def menu_y(self):
        """Whether Y is the menu's here (it has no job of its own on the page)."""
        if self.section == "mix":
            return True
        if self.section == "tape":
            return self.taping == 2 or self.select
        if self.section == "inst":
            return not self.inside or self.inside in ("lfo1", "lfo2", "insert1", "insert2", "sends", "arp", "arp2")
        return False

    def settings(self):
        """What a Launchpad's top rows are on the page that is up: its settings (soundview.settings) or the steps
        (pianopage.settings), or None."""
        if self.asking_quit or self.menu.open or self.deck.up() or not hasattr(self.page(), "settings"):
            return None
        if self.at_page("seq"):
            self.pages["seq"].shift = "shift" in self.pads.pressed
        got = self.page().settings()
        return got if got is None or len(got) == 4 else tuple(got) + (2, "settings")

    def on_endless(self):
        """The ENDLESS line is on the screen."""
        return self.section == "inst" and self.inside == "seq" and not self.menu.open and self.pages["seq"].endless()

    def entering(self):
        """Notes are being put in the ENDLESS line."""
        return self.on_endless() and self.pages["seq"].line.entering()

    def play_stop(self):
        if self.click.cancel():                               # (a count-in: never mind)
            return
        if self.sound.live.on and not self.sound.playing and self.click.count_in(self._play_stop):
            return                                            # recording into the pattern, with a count-in first
        self._play_stop()

    def _play_stop(self):
        linked = self.link and self.sound.e.sync_mode == "link"
        if self.sound.playing:
            if linked:
                self.link.request_play(False)
            self.sound.stop()
        elif linked:
            self.link.request_play(True)                      # everyone starts, on the next bar
        else:
            self.sound.play()
            self.click.follow()

    def hears(self):
        """What is heard: on the instrument and song pages every instrument and not the tape; on the tape page the tape,
        with the instruments of armed tracks; on the mixer both, every instrument."""
        e = self.sound.e
        e.inst_view = self.section in ("inst", "song")
        e.mixing = self.section == "mix"

    def there(self):
        """The pages this instrument has, in order."""
        return [n for n, page in self.pages.items() if not hasattr(page, "available") or page.available()]

    def open(self):
        """The picked instrument, on the page you left it on."""
        e, i = self.sound.e, self.list.row
        if not e.slots[i]:
            return
        e.open_slot(i)
        if e.slot == i:
            self.sound.lane = 0
            there, last = self.there(), self.last.get(self.key())
            self.inside = last if last in there else there[0]

    def turn(self, way):
        """L1 / R1: round the instrument's pages."""
        self.leave()
        if self.inside == "knobs" and self.pages["knobs"].step(way):      # (it can have several of its own)
            return
        names = self.there()
        at = names.index(self.inside) if self.inside in names else 0
        self.inside = names[(at + way) % len(names)]
        if self.inside == "knobs":
            self.pages["knobs"].enter(way)
        self.last[self.key()] = self.inside

    def turn_mix(self, way):
        self.leave()
        names = [i for i, page in enumerate(self.mix) if page.available()]
        self.mixing = names[(names.index(self.mixing) + way) % len(names)] if self.mixing in names else 0

    def back(self):
        """Out of the instrument's pages (or the MIX section), to the list."""
        self.leave()
        if self.section != "inst":
            self.section = "inst"
            self.hears()
            if self.sound.e.slot is not None:
                self.list.row = self.sound.e.slot
        self.inside, self.back_tap = None, 0.0

    def back_press(self):
        now = time.time()
        if now - self.back_tap < BACK_TWICE:
            self.back()
        else:
            self.back_tap = now

    def button(self, b, down):
        if down:
            self.map.cut()
        if b == MENU:
            if down:
                self.asking_quit = not self.asking_quit
            return
        if self.asking_quit:
            if down and b == A:
                self.quit = True
            elif down and b == B:
                self.asking_quit = False
            return
        if self.menu.open:
            if b == SELECT:
                self.select = down
                self.menu.button("select", down)
            else:
                name = {START: "start", self.r3: "r3"}.get(b, PAGE_BUTTONS.get(b))
                if name:
                    self.menu.button(name, down)
            return
        if self.deck.up():                                    # the song screen has every button
            if b == SELECT:
                self.select = down
            else:
                name = {START: "start"}.get(b, PAGE_BUTTONS.get(b))
                if name:
                    self.deck.button(name, down, self.select)
            return
        if down and ((b is not None and b == self.r3 and not self.select) or (b == Y and self.menu_y())):
            self.menu.select = False
            self.menu.show(self.section == "inst" and self.inside is not None)
            return
        if down and b == X and self.select and self.section == "inst" and self.inside in ("sound", "presets", "env", "knobs", "knobenv"):
            picking = getattr(self.pages[self.inside], "picking", None)
            if not (picking and picking()):                    # (in the sample list it deletes a file)
                self.sound.live.toggle()
                return
        if b == SELECT:
            self.select = down
        elif b == START:
            if down:
                if self.section == "tape" and self.select:
                    self.tape.record()
                else:
                    self.play_stop()
        elif self.section == "tape" and self.select and b in (L1, R1, L2):
            if down:
                self.tape.point({L1: "in", R1: "out", L2: "clear"}[b])
        elif b in (L2, R2):
            if down:
                self.go(1 if b == R2 else -1)
        elif self.section == "inst" and self.inside and b is not None and b in (self.l3, self.r3):
            if down:
                if self.select:                           # Select + L3: undo, Select + R3: redo
                    self.pages[self.inside].undo(redo=b == self.r3)
                elif b == self.l3:                        # L3: back to the instruments
                    self.back()
        elif self.section == "tape" and b is not None and b in (self.l3, self.r3):
            if down:
                if self.select:
                    self.tape.undo(redo=b == self.r3)
                elif b == self.l3 and self.taping != 2:
                    self.tape.arm()
                elif b == self.l3:                        # (on the inputs, as everywhere else: to the instruments)
                    self.back()
        elif self.section in ("mix", "song") and b is not None and b == self.l3:
            if down and not self.select:
                self.back()                               # L3: to the instruments
        elif b in PAGE_BUTTONS:
            self.press(PAGE_BUTTONS[b], down)

    def press(self, name, down):
        if self.section == "song":
            if self.song.button(name, down, self.select) == "back":
                self.back()
        elif self.section == "tape":
            if name in ("l1", "r1"):
                if down:
                    self.leave()
                    self.taping = (self.taping + (1 if name == "r1" else -1)) % len(self.tapes)
                return
            self.tapes[self.taping].button(name, down, self.select)
        elif self.section == "mix":
            if name in ("l1", "r1"):
                if down:
                    self.turn_mix(1 if name == "r1" else -1)
                return
            if name == "b":
                if down:
                    self.back_down = time.time()
                else:
                    self.back_hold = 0.0
            if self.mix[self.mixing].button(name, down, self.select) == "back":
                self.back_hold = self.back_down
                self.back_press()
        elif not self.inside:
            if self.list.button(name, down, self.select) == "open":
                self.open()
        else:
            page = self.pages[self.inside]
            holding = getattr(page, "hold_b", None)
            if name in ("l1", "r1") and not holding:
                if down:
                    self.turn(1 if name == "r1" else -1)
                return
            if name == "b":
                if down:
                    self.back_down = time.time()
                else:
                    self.back_hold = 0.0
            result = page.button(name, down, self.select)
            if name == "b" and down and self.inside in HELD_BACK and not (getattr(page, "picking", None) and page.picking()):
                self.back_hold = self.back_down           # (B sounds there; held, it goes back)
            if result == "back":
                self.back_hold = self.back_down
                self.back_press()
            elif result == "release":                     # B was on a note, and was not used for anything
                if time.time() - self.back_down >= BACK_LONG:
                    self.back()
                else:
                    self.back_press()

    def dpad(self, x, y, repeat=False):
        if self.asking_quit or not (x or y):
            return
        if self.menu.open:
            self.menu.dpad(x, y, self.select)
            return
        if self.deck.up():
            self.deck.dpad(x, y)
            return
        if self.section == "song":
            self.song.move(x, y, self.select, repeat)
        elif self.section == "mix":
            self.mix[self.mixing].dpad(x, y, self.select, repeat, min(8, 1 + int((time.time() - self.held_since) / 0.8)))
        elif self.section == "tape":
            self.tapes[self.taping].dpad(x, y, self.select, repeat)
        elif not self.inside:
            self.list.move(x, y)
        elif self.from_pads and self.inside == "seq" and not self.select and self.pages["seq"].pad_dpad(x, y, repeat):
            pass
        else:
            page = self.pages[self.inside]
            if self.inside in ("sound", "env", "knobs", "knobenv") or getattr(page, "faster", False):     # held: a setting runs on faster and faster
                page.dpad(x, y, self.select, repeat, min(8, 1 + int((time.time() - self.held_since) / 0.8)))
            else:
                page.dpad(x, y, self.select, repeat)

    def hat(self, x, y, pads=False):
        self.from_pads = pads                                 # (a Launchpad's arrows, not the d-pad)
        self.held, self.again = (x, y), time.time() + 0.35
        self.held_since = time.time()
        self.dpad(x, y)

    def frame(self):
        """Once round the loop, apart from the buttons: the song moves on, and what there is to draw."""
        self.pads.do_asked()
        hints.pads = self.pads.connected
        if self.held != (0, 0) and time.time() > self.again:
            self.again = time.time() + 0.09
            self.dpad(*self.held, repeat=True)
        if self.back_hold and time.time() - self.back_hold >= BACK_LONG:
            self.back()                                   # B held: back (the same as two presses)
        if self.sound.live.on and not (self.section == "inst" and self.inside):
            self.sound.live.off()                              # (it ends when you leave the instrument's pages)
        if self.section == "inst" and not self.inside:
            self.list.tick()
        if self.section == "inst" and self.inside and hasattr(self.pages[self.inside], "tick"):
            self.pages[self.inside].tick()
        if self.section == "tape":
            self.tape.tick()
        if self.section == "song":
            if self.menu.open or self.deck.up() or self.asking_quit:
                self.song.let_go()                             # (the letting go would not be heard)
            else:
                self.song.tick()
        self.click.tick()
        if self.click.counting and self.section == "tape":
            self.tape.say("COUNT IN  %d" % self.click.left(), 0.5)
        self.sound.song.tick()
        import bounce
        bounce.tick(self.sound)
        self.sound.tick()
        self.keep_up()
        if self.asking_quit:
            return ("quit",)
        self.map_pages()
        if self.map.running and not self.menu.open:
            return ("map", time.time())
        if self.menu.open:
            return self.menu.state()
        if self.deck.up():
            return self.deck.state()
        return self.page().state()

    def map_pages(self):
        """The map also plays when the page changes within a section (between the sections: go())."""
        import mapview
        here = mapview.place(self)
        if here != self.was_at:
            if self.was_at and not (self.map.off or self.map.running or self.menu.open or self.deck.up()):
                self.map.old, self.map.a = self.screen.copy(), self.was_at
                self.map.arrive(self)
            self.was_at = here

    def keep_up(self):
        """The time signature follows the song; samples that have gone missing are asked about."""
        import relink
        import tape
        sig = tuple(self.sound.e.time_sig)
        if sig != tape.SIG:
            tape.set_signature(*sig)
        if relink.PICKER.active and not self.menu.open:
            self.menu.show()
        self.deck.DECK.tick()
        namer = self.deck.DECK.namer                          # a piece is being saved: type its name
        if namer is not None and not self.menu.open:
            self.menu.show()
            self.menu.name_it("piece", "".join(namer.name))
        self.menu.tick()

    def draw(self, what):
        import draw
        if what == ("quit",):
            self.screen.fill((0, 0, 0))
            for k, (line, ink) in enumerate((("QUIT CONSOLE?", WHITE), ("A: QUIT", WHITE), ("B: NEVER MIND", GREY))):
                draw._words(self.screen, 330, 300 + k * 56, line, ink, 3)
        elif what[0] == "map":
            self.map.draw(self.screen, lambda: self.page().draw(self.screen, self.page().state()))
        elif what[0] == "menu":
            self.menu.draw(self.screen, what)
        elif what[0] == "deck":
            self.deck.draw(self.screen)
        else:
            self.page().draw(self.screen, what)


def put_up(screen, lines, frames=3):
    """A message that stays: the Brick's screen has a few frames in turn, and one left with an older picture came back up
    while Console was closing (the quit question, after A)."""
    import draw
    import pygame
    for _ in range(frames):
        draw.message(screen, lines)
        pygame.display.flip()


def main():
    from stopwatch import mark
    mark("Python")
    import pygame
    import volume
    ask_volume = volume_asker()
    sound.folders()
    sound.prepare()
    mark("the sample list")
    volume.ask = ask_volume
    pygame.display.init()
    pygame.joystick.init()
    pygame.font.init()
    screen = pygame.display.set_mode((1024, 768), pygame.FULLSCREEN)
    import draw
    draw.message(screen, [("CONSOLE IS STARTING", WHITE, 5)])
    pygame.display.flip()
    mark("the screen")
    pads = [pygame.joystick.Joystick(i) for i in range(pygame.joystick.get_count())]
    stopping = []
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stopping.append(1))
    try:
        snd = sound.Sound()
    except Exception as ex:                                   # (say so, instead of dropping back to the games)
        print(traceback.format_exc(), flush=True)
        draw.message(screen, [("CONSOLE COULDN'T START", WHITE, 5), (str(ex).upper()[:50], WHITE, 2)])
        pygame.display.flip()
        pygame.time.wait(8000)
        os._exit(1)
    mark("the sound")
    import song
    snd.song = song.Song(snd)
    app = App(screen, snd)
    sound.extras(app)
    if pads:
        app.l3, app.r3 = stick_button(pads[0].get_name(), "l3"), stick_button(pads[0].get_name(), "r3")
    volume.install()
    volume.start()
    stick, shown, redraw, drawn = [0, 0], None, 0.0, 0.0
    import lag
    lag.start()
    mark("ready")
    try:
        while not (app.quit or stopping):
            lag.beat("%s %s" % (app.section, app.inside or ""))
            volume.tick()
            for ev in pygame.event.get():
                try:
                    if ev.type == pygame.JOYDEVICEADDED:
                        pads.append(pygame.joystick.Joystick(ev.device_index))
                    elif ev.type in (pygame.JOYBUTTONDOWN, pygame.JOYBUTTONUP):
                        app.button(ev.button, ev.type == pygame.JOYBUTTONDOWN)
                    elif ev.type == pygame.JOYHATMOTION:
                        app.hat(*ev.value)
                    elif ev.type == pygame.JOYAXISMOTION and ev.axis < 2:
                        way = (ev.value > 0.5) - (ev.value < -0.5)
                        way = -way if ev.axis == 1 else way
                        if way != stick[ev.axis]:
                            stick[ev.axis] = way
                            app.hat(*stick)
                except Exception:                     # noqa: BLE001 (a fault in one press never takes the sound down)
                    print(traceback.format_exc(), flush=True)
            if app.quit:
                break
            try:
                what = app.frame()
                now = time.time()
                if (what != shown and now - drawn >= 0.015) or now > redraw:      # (60 times a second at most: the screen's own rate)
                    shown, redraw, drawn = what, now + 0.5, now
                    app.draw(what)
                    pygame.display.flip()
            except Exception:                         # noqa: BLE001
                print(traceback.format_exc(), flush=True)
                time.sleep(0.5)
            pygame.time.wait(8 if snd.playing else 20)
    finally:
        put_up(screen, [("CONSOLE IS CLOSING", WHITE, 5)])
        if app.deck.up():                                     # (the drum gets its own sample back before the save)
            app.deck.DECK.leave()
        app.pads.close()                                      # (the Launchpad goes back to how it was)
        snd.close()
    # Everything is saved. Python's own tidying up would free what the sound thread is still playing (it never stops on the
    # Brick), which crashed on the way out: so out at once.
    pygame.quit()                                             # (the screen is given back)
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    main()
