"""The video's scenes: what the runner presses, and the on-screen text it puts up as it goes (say(): full sentences, as if a YouTuber
were talking us through it, each one shown as the thing it describes happens). The scenes run one after another: how long each
takes is how long the text needs to be read and the playing to be heard.

Every scene goes on from where the one before left Console. Pad numbers are as on the Sample (1 = bottom left).
TR-606's pads: 1 kick, 2 snare, 3 low tom, 4 high tom, 5 closed hat, 6 open hat, 7 cymbal, 8 clap.
"""
from player import (say, chord, down, get, goto, held, home, knob, knob_fx, load, log, need, pad, pad_down, pad_up, pads,
                    page, play_off, play_on, press, seq_on, shift, sweep, to_slot, until, up, wait, wheel)

SCENES = []


def scene(n, title):
    def add(fn):
        SCENES.append({"n": n, "title": title, "run": fn})
        return fn
    return add


# ---------------------------------------------------------------- before the recording (scene 0: not recorded)
def setup():
    """A new, empty project at 100 BPM, on the instruments page."""
    play_off()
    if get("kits.open"):
        press("SAMPLE SELECT")                                   # (a drum kit menu left open)
        wait(0.4)
    home()                                                       # (on a drum page this button opens the kit menu, not the project menu)
    press("SAMPLE SELECT")
    need(until(lambda s: s["menu"]["open"], 2), "the project menu didn't open")
    for _ in range(6):
        if get("menu.choice") == 0:
            break
        wheel(-1, 0.2)
    press("PUSH")
    until(lambda s: not s["menu"]["open"] or s["menu"]["confirm_new"], 15)       # (a new project takes a moment to load)
    if get("menu.open") and get("menu.confirm_new"):
        press("PUSH")                                            # (an unsaved song: NEW again throws it away)
        until(lambda s: not s["menu"]["open"], 15)
    wait(1.0)
    need(not get("menu.open"), "NEW PROJECT didn't go through")
    set_tempo(100)
    home()


def set_tempo(bpm):
    press("SAMPLE SELECT")
    need(until(lambda s: s["menu"]["open"], 2), "the project menu didn't open")
    for _ in range(6):
        if get("menu.choice") == 3:
            break
        wheel(1, 0.2)
    press("PUSH")                                                # SETTINGS
    need(until(lambda s: s["menu"]["mode"] == "settings", 2), "SETTINGS didn't open")
    for _ in range(10):
        if get("menu.row") == 1:
            break
        wheel(1 if (get("menu.row") or 0) < 1 else -1, 0.2)
    press("PUSH")                                                # TEMPO: edit
    for _ in range(80):
        b = get("engine.bpm")
        if b is None or abs(b - bpm) < 0.5:
            break
        wheel(-1 if b > bpm else 1, 0.05)
    press("PUSH")
    press("SAMPLE SELECT")
    wait(0.5)
    if get("menu.open"):
        press("STOP")
    log("  tempo", get("engine.bpm"))


# ---------------------------------------------------------------- the scenes
@scene(1, "Opening")
def s1():
    say("This is Console: a free music OS for the Akai MPC Sample.")
    for b, name in (("B2", "MIXER"), ("B3", "TAPE"), ("B1", "INSTRUMENTS")):
        goto(name, b)
        wait(0.8)
    say("We're going to start from a totally empty project and build a whole song, one feature at a time.")


@scene(2, "Three stages")
def s2():
    say("Everything lives in three stages, and they sit on the first three buttons under the screen. B1 is MAKE, where we build the song.")
    wait(1.0)
    say("B2 is MIX: the mixer and the effects.")
    goto("MIXER", "B2")
    say("And B3 is TAPE, an 8-track recorder where everything ends up.")
    goto("TAPE", "B3")
    say("Whenever we jump between stages, this little map shows where we're going.")
    goto("INSTRUMENTS", "B1")


@scene(3, "A drum machine")
def s3():
    say("Back on MAKE, we've got eight slots, and each one holds an instrument. Pushing an empty slot lets us pick one.")
    load(1, "606", "TR-606")
    say("Let's start with a TR-606 drum machine. Now the pads play its drums: kick, snare, toms, hats, a clap.")
    wait(0.5)
    for n in (1, 2, 5, 6, 3, 4, 7, 8):
        pad(n, 100, 0.2, 0.25)
    say("And the harder we hit a pad, the louder it plays.")
    pads([1, 5, 2, 5, 1, 1, 2, 5], 100, 0.12, 0.12)


@scene(4, "The knobs")
def s4():
    say("The three knobs and the fader above the pads turn the first four settings on whatever page we're on.")
    pad(1, 100, 0.2, 0.3)                                        # the kick picked
    say("So let's grab the kick and shape it while we hit it. You can hear the sound change as we turn.")
    for k, v in (("K1", 90), ("K2", 40), ("K3", 100), ("FADER", 70)):
        knob(k, v, 0.8)
        pad(1, 100, 0.15, 0.3)
    say("There are more settings than knobs, so KNOB FX plus a pad plus the wheel gets us to the rest.")
    knob_fx(5, 6)
    pad(1, 100, 0.15, 0.4)
    say("And PLUS and MINUS flip between the pages of settings.")
    press("PLUS")
    wait(1.0)
    press("MINUS")
    wait(0.6)


@scene(5, "The pads")
def s5():
    say("Pads can do a few more tricks. PAD BANK spreads one drum across all 16 pads.")
    pad(2, 100, 0.15, 0.3)                                       # the snare picked
    press("PAD BANK")
    pads(range(1, 17), 100, 0.1, 0.08)
    press("PAD BANK")
    say("16 LEVELS does something similar, but across velocities: the same sound, from soft to loud.")
    press("16 LEVELS")
    pads(range(1, 17), 100, 0.1, 0.08)
    press("16 LEVELS")
    say("And Shift plus PAD FX opens the pad settings, so we can change how hard the pads respond.")
    shift("PAD FX")
    wait(0.8)
    knob("K2", 30, 0.8)
    knob("K3", 90, 0.8)
    wait(1.0)
    shift("PAD FX")                                              # (again closes it: a plain PAD FX is the insert FX)
    wait(0.4)


@scene(6, "Drum sequencer")
def s6():
    say("Now let's make a beat. B1 again takes us to the sequencer.")
    goto("SEQUENCER")
    say("Every drum gets its own lane, so we pick the kick first.")
    pad(1, 100, 0.15, 0.3)
    say("Then we hit SEQ, and the pads turn into our 16 steps. We tap a few and you can see them appear on the screen up top.")
    press("SEQ")
    pads((1, 5, 9, 13), 100, 0.12, 0.15)
    press("SEQ")
    say("Next the snare: pick it, hit SEQ, and tap steps 5 and 13.")
    pad(2, 100, 0.15, 0.3)
    press("SEQ")
    pads((5, 13), 100, 0.12, 0.15)
    press("SEQ")
    say("And closed hats on every other step.")
    pad(5, 100, 0.15, 0.3)
    press("SEQ")
    pads((1, 3, 5, 7, 9, 11, 13, 15), 100, 0.12, 0.15)
    press("SEQ")
    say("Now we hit play, and there's our first beat.")
    play_on()
    wait(2.0)


@scene(7, "Lanes")
def s7():
    say("The lanes don't have to match. Let's give the open hat just two steps.")
    pad(6, 90, 0.15, 0.3)                                        # the open hat
    press("SEQ")
    pads((3, 11), 100, 0.12, 0.15)
    press("SEQ")
    say("K1 sets the lane's length. Shorten it, and the hat starts drifting against the rest of the beat.")
    knob("K1", 40, 1.2)                                          # LENGTH (shorter: it drifts against the rest)
    wait(1.5)
    say("K2 is the rate, so a lane can run twice as fast, or half.")
    knob("K2", 90, 1.0)
    wait(1.5)
    knob("K2", 64, 0.8)
    say("K3 is EUCLID, which spreads hits evenly around the lane. Instant grooves.")
    knob("K3", 55, 1.2)                                          # EUCLID
    wait(1.5)
    say("And the fader shifts the whole lane forward or back.")
    knob("FADER", 80, 1.0)                                       # SHIFT
    wait(1.5)
    knob("K3", 0, 0.8)


@scene(8, "Step settings")
def s8():
    say("Every step has its own settings too. Let's pick the closed hat, hit SEQ, and hold Shift while we tap two steps we've already laid down.")
    pad(5, 90, 0.15, 0.3)                                        # the closed hat
    press("SEQ")
    with held("SHIFT"):
        pads((4, 12), 100, 0.12, 0.2)
    say("Now Shift plus SEQ opens the step parameters, and each pad becomes a different setting for those steps.")
    shift("SEQ")
    wait(0.8)
    say("Pad 3 is MULTIPLY. Turn K1 and the step fires several times, like a roll.")
    pad(3, 100, 0.15, 0.4)                                       # MULTIPLY
    knob("K1", 70, 1.0)
    wait(1.5)
    say("Pad 2 is CHANCE: the step only plays some of the time, so a loop never sounds exactly the same twice.")
    pad(2, 100, 0.15, 0.4)                                       # CHANCE
    knob("K1", 64, 1.0)
    wait(1.5)
    say("There are 32 settings per step in all, including ratchets and parameter locks.")
    press("SEQ")
    press("SEQ")


@scene(9, "Record a pattern")
def s9():
    say("We don't have to tap steps in, either. Hit SEQ RECORD while the pattern plays, and whatever we play goes straight in.")
    play_on()
    press("SEQ RECORD")
    wait(0.5)
    for n in (3, 4, 3, 4, 8):
        pad(n, 100, 0.12, 0.45)
    say("Hit SEQ RECORD again to stop, and it's all there in the lanes.")
    wait(1.0)
    press("SEQ RECORD")
    wait(2.0)


@scene(10, "A synth and its presets")
def s10():
    say("Drums are done for now. Let's add a synth in slot two: OB-XD, a big analog-style polysynth.")
    load(2, "obxd", "OB-XD")
    say("A synth's first page is its presets. Push to open the list, turn the wheel to try them, and push again to keep one.")
    press("PUSH")                                                # the preset list
    wait(0.8)
    for _ in range(4):
        wheel(1, 0.1)
        chord((1, 3, 5), 100, 0.7)
    press("PUSH")
    wait(0.6)


@scene(11, "Key and scale")
def s11():
    say("Pick a key and a scale with Shift plus PAD FX, and the pads will only play notes that fit.")
    shift("PAD FX")
    wait(0.6)
    knob("K1", 100, 0.8)                                         # KEY
    knob("K2", 20, 0.8)                                          # SCALE
    press("PAD FX")
    say("So we can run our fingers across the pads and never hit a wrong note.")
    pads(range(1, 9), 100, 0.15, 0.08)


@scene(12, "Synth sequencer")
def s12():
    say("The synth sequencer works in chords. We hit SEQ, hold a step, and tap the notes we want on it.")
    goto("SEQUENCER")
    press("SEQ")
    for step, notes in ((1, (3, 5, 8)), (5, (2, 6, 9)), (9, (4, 7, 11)), (13, (1, 5, 8))):
        pad_down(step, 100)
        wait(0.3)
        pads(notes, 100, 0.12, 0.15)
        pad_up(step)
        wait(0.4)
    press("SEQ")
    say("Four steps, four chords, and it plays along with the drums.")
    wait(3.0)
    say("K2 changes the rate, so the whole pattern can run faster or slower.")
    knob("K2", 70, 1.0)                                          # RATE
    wait(2.0)


@scene(13, "PER NOTE")
def s13():
    say("There's also a mode called PER NOTE, where every note gets its own length. We switch it on with K3.")
    knob("K3", 110, 1.0)                                         # TYPE: PER NOTE
    wait(1.0)
    say("Now we pick a note and use the fader to set how long it lasts, then do the same with another one.")
    pad(3, 100, 0.15, 0.4)
    knob("FADER", 20, 1.0)
    pad(8, 100, 0.15, 0.4)
    knob("FADER", 30, 1.0)
    say("Different note lengths, and we get polyrhythms in just a few presses.")
    wait(4.0)


@scene(14, "Arpeggiator")
def s14():
    say("NOTE REPEAT is an arpeggiator that works on any synth. We switch it on with K1.")
    press("NOTE REPEAT")
    wait(0.8)
    knob("K1", 127, 0.5)                                         # ON
    say("K2 picks the mode and the fader sets the rate. Then we just hold a chord.")
    knob("K2", 40, 0.8)                                          # MODE
    knob("FADER", 90, 0.8)                                       # RATE
    chord((1, 3, 5, 8), 100, 4.0)
    say("The arp even has its own 16-step rhythm. Hit SEQ, and the pads become accents and rests.")
    press("SEQ")
    pads((2, 6, 6, 10), 100, 0.12, 0.2)                          # accents and rests
    press("SEQ")
    chord((2, 4, 6), 100, 4.0)
    press("NOTE REPEAT")


@scene(15, "ENDLESS")
def s15():
    say("Slot three gets BRAIDS, and this time we're going to try ENDLESS: a sequencer you play in note by note.")
    load(3, "braids", "BRAIDS")
    press("NOTE REPEAT")
    wait(0.6)
    press("PLUS")                                                # ARP 2
    wait(0.6)
    knob("K3", 127, 0.8)                                         # SEQUENCER: ENDLESS
    wait(0.8)
    press("NOTE REPEAT")
    goto("SEQUENCER")
    say("We push to start entering notes, then just play them in one after another.")
    press("PUSH")                                                # entry on
    for n in (1, 3, 5, 8, 5, 3, 6, 5):
        pad(n, 100, 0.15, 0.2)
    say("PLUS adds a rest, and Shift plus PLUS adds a tie. Then we push again to stop entering.")
    press("PLUS")                                                # a rest
    shift("PLUS")                                                # a tie
    press("PUSH")                                                # entry off
    play_on()
    wait(3.0)
    say("While it plays, we can hold a pad to transpose the whole line.")
    for n in (4, 6, 2):
        pad_down(n, 100)
        wait(2.5)
        pad_up(n)
        wait(0.5)
    say("KNOB FX plus the first pad is the rate, and the second pad is the direction.")
    knob_fx(1, 3)                                                # RATE
    wait(1.5)
    knob_fx(2, 6)                                                # DIRECTION
    wait(2.0)


@scene(16, "LFOs")
def s16():
    say("Every instrument has two LFOs per pattern, and we can point one at any setting.")
    home()
    to_slot(2)
    press("PUSH")
    until(lambda s: s.get("page") == "SOUND", 3)
    for _ in range(12):                                          # PLUS past the last page: LFO 1
        if get("mlfo.tab") == 0:
            break
        press("PLUS", gap=0.3)
    say("K1 chooses what it controls, K2 the wave, K3 the speed, and the fader the depth.")
    knob("K1", 60, 1.0)                                          # DEST
    knob("K2", 30, 0.8)                                          # WAVE
    knob("K3", 70, 0.8)                                          # SPEED
    knob("FADER", 100, 1.0)                                      # DEPTH
    say("Now the setting moves by itself, in time with the music.")
    wait(4.0)


@scene(17, "Insert FX")
def s17():
    say("PAD FX gives each instrument two insert effects, and there are over 30 to choose from.")
    press("PAD FX")                                              # INSERT 1
    wait(0.8)
    say("Push to see the list of effects, and turn the wheel to choose one.")
    press("PUSH")                                                # the effect pictures
    wait(0.6)
    wheel(4, 0.4)
    press("PUSH")
    wait(0.6)
    say("Then the knobs change how it sounds.")
    sweep("K1", 100, 40, secs=0.8)
    knob("K2", 90, 0.8)
    say("PAD FX again is the second insert, and once more takes us back.")
    press("PAD FX")                                              # INSERT 2
    wait(1.0)
    press("PAD FX")                                              # back
    wait(1.0)


@scene(18, "Sampler")
def s18():
    say("Slot four is for samples. The SAMPLER holds 16 drums, with up to five samples under each.")
    load(4, "sampler", "SAMPLER")
    pad(1, 100, 0.15, 0.3)
    say("We pick a drum, push to see its samples, and the wheel browses through the library.")
    press("PUSH")                                                # drum 1's samples
    wait(0.6)
    press("PUSH")                                                # SAMPLE 1: browse
    wait(0.6)
    for _ in range(3):
        wheel(1, 0.6)
    press("PUSH")
    wait(0.5)
    for _ in range(2):
        press("STOP") if not get("engine.playing") else None
    say("Each drum can blend its samples together or pick a random one, and K2 here is the pitch.")
    pads((1, 1, 1), 100, 0.15, 0.3)
    knob("K2", 40, 1.0)                                          # PITCH
    pads((1, 1), 100, 0.15, 0.3)


@scene(19, "Patterns")
def s19():
    say("Each instrument has 16 patterns. Hold Shift and tap a pad to switch.")
    home()
    to_slot(1)
    press("PUSH")
    until(lambda s: s.get("page") == "SOUND", 3)
    goto("SEQUENCER")
    with held("SHIFT"):
        pad(2, 100, 0.15, 0.2)                                   # pattern 2
    say("Pattern 2 is empty, so let's write a different beat in it.")
    for drum, steps in ((1, (1, 4, 7, 11, 13)), (2, (5, 13, 16))):
        pad(drum, 100, 0.15, 0.3)
        press("SEQ")
        pads(steps, 100, 0.12, 0.12)
        press("SEQ")
    wait(2.0)
    say("And Shift plus the first pad takes us back to the first pattern.")
    with held("SHIFT"):
        pad(1, 100, 0.15, 0.2)                                   # back to pattern 1


@scene(20, "Automation")
def s20():
    say("Press B1 again past the sequencer and we get automation: any setting, set step by step.")
    home()
    to_slot(2)
    press("PUSH")
    until(lambda s: s.get("page") == "SOUND", 3)
    goto("AUTOMATION")
    say("We push on an empty row to pick what to automate, and we'll go with the filter.")
    press("PUSH")                                                # an EMPTY row: the picker
    wait(0.8)
    wheel(10, 0.15)                                              # (to a sound setting: the filter)
    press("PUSH")
    wait(0.8)
    say("Then hit SEQ and set a value on a few steps. The setting glides from one to the next while it plays.")
    press("SEQ")
    for st, v in ((1, 30), (5, 90), (9, 60), (13, 120)):
        pad(st, v, 0.15, 0.25)
    press("SEQ")
    wait(4.0)
    press("STOP") if not get("engine.playing") else None


@scene(21, "Punch FX")
def s21():
    say("One more page on B1: Punch FX, 16 performance effects we can play like drums.")
    goto("PUNCH FX")
    say("Hold a pad to punch an effect in, and let go to take it out.")
    for n, hold in ((3, 2.0), (7, 1.5), (9, 2.5), (12, 2.0)):
        pad_down(n, 100)
        wait(hold)
        pad_up(n)
        wait(0.8)
    say("They have their own sequencer too, so we can program the punches in.")
    pad(9, 100, 0.15, 0.3)
    press("SEQ")
    pads((5, 13), 100, 0.12, 0.2)
    press("SEQ")
    wait(3.0)


@scene(22, "Song")
def s22():
    say("The last page chains our patterns into a song, one row per section.")
    goto("SONG")
    say("We copy the first row, then tell the drums to play pattern 2 in it.")
    press("SEQ")
    pad(2, 100, 0.15, 0.4)                                       # row 2: a copy of row 1
    press("SEQ")
    knob("K1", 20, 0.8)                                          # row 2: the drums play pattern 2
    say("Turn song mode on, hit play, and it walks through the rows.")
    press("PLUS")                                                # song mode on
    play_off()
    play_on()
    wait(6.0)


@scene(23, "MIX")
def s23():
    say("Time to mix. B2 is the mixer, one strip for each instrument.")
    goto("MIXER")
    say("KNOB FX plus an instrument's pad plus the wheel sets its volume. Add Shift, and the wheel sets its pan.")
    knob_fx(1, 4)                                                # the drums up
    knob_fx(2, -3)                                               # the synth down a little
    press("KNOB FX")
    pad_down(3, 90)                                              # BRAIDS: panned
    wait(0.2)
    with held("SHIFT"):
        wheel(6, 0.12)
    pad_up(3)
    wait(0.2)
    press("KNOB FX")
    say("The pads mute and unmute instruments, and Shift plus a pad solos one.")
    press("SEQ")
    pad(1, 100, 0.15, 2.0)
    pad(1, 100, 0.15, 1.0)
    with held("SHIFT"):
        pad(3, 100, 0.15, 0.2)
    wait(2.5)
    with held("SHIFT"):
        pad(3, 100, 0.15, 0.2)
    press("SEQ")
    wait(1.0)


@scene(24, "Send FX and song inserts")
def s24():
    say("B2 again takes us to the reverb, and each instrument has its own send into it.")
    goto("REVERB")
    knob("K1", 100, 1.0)
    knob("FADER", 90, 0.8)
    wait(1.0)
    say("Then the delay, which works the same way.")
    goto("DELAY")
    knob("K1", 60, 1.0)
    knob("K2", 80, 0.8)
    wait(1.0)
    say("And two more effect slots that sit on the whole song.")
    goto("SONG INSERT 1")
    press("PUSH")
    wait(0.6)
    wheel(2, 0.4)
    press("PUSH")
    wait(2.5)


@scene(25, "Record the tape")
def s25():
    say("Now let's get this onto the tape. SAMPLE RECORD records onto the 8-track tape from any page, and every instrument has its own track, in stereo.")
    home()
    to_slot(3)
    press("PUSH")
    until(lambda s: s.get("page") == "SOUND", 3)
    press("SAMPLE RECORD")
    wait(12.0)
    say("We just play, and it records. Hit SAMPLE RECORD again when we're done.")
    wait(7.0)                                                    # 8 bars at 100 BPM
    press("SAMPLE RECORD")
    wait(1.0)
    goto("TAPE")
    wait(2.0)


@scene(26, "Edit the tape")
def s26():
    say("On the tape page we edit like tape: loop, splice, erase, cut, drop in, and undo.")
    play_off()
    press("PUSH")                                                # back to the start
    press("LOOP")
    wheel(8, 0.1)
    press("CHOP")
    wait(1.0)
    wheel(4, 0.1)
    press("ERASE")
    wait(1.2)
    shift("ERASE")
    wait(1.2)
    wheel(-6, 0.1)
    press("NOTE REPEAT")                                         # drop
    wait(1.2)
    say("And if we don't like it, MINUS undoes it.")
    press("MINUS")                                               # undo
    wait(1.0)
    say("Tap a track's pad twice to zoom into just that track.")
    pad(3, 100, 0.15, 0.3)
    pad(3, 100, 0.15, 0.3)                                       # track 3 zoomed
    wait(2.0)
    press("B3")
    wait(1.0)


@scene(27, "Save and export")
def s27():
    say("SAMPLE SELECT opens the project menu, where we save and load songs.")
    press("SAMPLE SELECT")
    wait(2.0)
    press("SAMPLE SELECT")
    wait(0.5)
    say("And Shift plus SAMPLE SELECT exports the finished mix, plus every track on its own.")
    shift("SAMPLE SELECT")
    wait(1.0)
    until(lambda st: not str((st.get("T") or {}).get("message") or "").startswith("EXPORTING"), 180)   # (a long song takes a while to export; Console ignores the panel till then)
    wait(3.0)


@scene(28, "Close")
def s28():
    say("And here's the song we made, from nothing.")
    press("PUSH")                                                # the tape, from the start (it ends here: no need to leave the tape page)
    wait(0.5)
    play_on()
    wait(10.0)
    say("That's Console, and it's free. You can get it at consoleforthesample.com.")
    wait(4.0)
    play_off()
