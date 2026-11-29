"""The video's scenes: when each starts (seconds from the first), its caption lines, and what the runner presses.
The captions and times are the ones in the "Console video script" doc; change them here too if they change there.

Every scene goes on from where the one before left Console. Pad numbers are as on the Sample (1 = bottom left).
TR-606's pads: 1 kick, 2 snare, 3 low tom, 4 high tom, 5 closed hat, 6 open hat, 7 cymbal, 8 clap.
"""
from player import (chord, down, get, goto, held, home, knob, knob_fx, load, log, need, pad, pad_down, pad_up, pads,
                    page, play_off, play_on, press, seq_on, shift, sweep, to_slot, until, up, wait, wheel)

SCENES = []


def scene(n, at, title, *caption):
    """at: "m:ss" from the start."""
    m, s = at.split(":")

    def add(fn):
        SCENES.append({"n": n, "at": int(m) * 60 + int(s), "title": title, "caption": list(caption), "run": fn})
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
@scene(1, "0:00", "Opening",
       "CONSOLE",
       "A free music OS for the MPC Sample: 8 instruments, sequencers, a mixer and an 8-track tape.",
       "Let's make a song from nothing.")
def s1():
    wait(2.0)


@scene(2, "0:20", "Three stages",
       "Three buttons, three stages.",
       "B1: MAKE.  B2: MIX.  B3: TAPE.")
def s2():
    for b, name in (("B1", None), ("B2", "MIXER"), ("B3", "TAPE"), ("B1", "INSTRUMENTS")):
        if name:
            goto(name, b)
        wait(3.5)


@scene(3, "0:45", "A drum machine",
       "8 slots. Push an empty one to choose an instrument.")
def s3():
    load(1, "606", "TR-606")
    wait(0.5)
    for n in (1, 2, 5, 6, 3, 4, 7, 8):
        pad(n, 100, 0.2, 0.25)
    pads([1, 5, 2, 5, 1, 1, 2, 5], 100, 0.12, 0.12)


@scene(4, "1:15", "The knobs",
       "K1, K2, K3 and the fader turn the page's first four settings.",
       "KNOB FX + a pad + the wheel: the rest.")
def s4():
    pad(1, 100, 0.2, 0.3)                                        # the kick picked
    for k, v in (("K1", 90), ("K2", 40), ("K3", 100), ("FADER", 70)):
        knob(k, v, 0.8)
        pad(1, 100, 0.15, 0.3)
    knob_fx(5, 6)
    pad(1, 100, 0.15, 0.4)
    press("PLUS")
    wait(1.0)
    press("MINUS")
    wait(0.6)


@scene(5, "1:50", "The pads",
       "PAD BANK: one drum across 16 pads. 16 LEVELS: 16 velocities.",
       "Shift + PAD FX: velocity and curve.")
def s5():
    pad(2, 100, 0.15, 0.3)                                       # the snare picked
    press("PAD BANK")
    pads(range(1, 17), 100, 0.1, 0.08)
    press("PAD BANK")
    press("16 LEVELS")
    pads(range(1, 17), 100, 0.1, 0.08)
    press("16 LEVELS")
    shift("PAD FX")
    wait(0.8)
    knob("K2", 30, 0.8)
    knob("K3", 90, 0.8)
    wait(1.0)
    shift("PAD FX")                                              # (again closes it: a plain PAD FX is the insert FX)
    wait(0.4)


@scene(6, "2:20", "Drum sequencer",
       "B1 again: the sequencer. SEQ: the pads are the 16 steps.",
       "Every drum has its own lane.")
def s6():
    goto("SEQUENCER")
    for drum, steps in ((1, (1, 5, 9, 13)), (2, (5, 13)), (5, (1, 3, 5, 7, 9, 11, 13, 15))):
        pad(drum, 100, 0.15, 0.3)                                # pick the drum (SEQ off)
        press("SEQ")
        pads(steps, 100, 0.12, 0.15)
        press("SEQ")
        if drum == 1:
            play_on()
        wait(0.5)


@scene(7, "3:05", "Lanes",
       "Each lane: its own LENGTH, RATE, EUCLID and SHIFT.")
def s7():
    pad(6, 90, 0.15, 0.3)                                        # the open hat
    press("SEQ")
    pads((3, 11), 100, 0.12, 0.15)
    press("SEQ")
    knob("K1", 40, 1.2)                                          # LENGTH (shorter: it drifts against the rest)
    wait(2.5)
    knob("K3", 55, 1.2)                                          # EUCLID
    wait(2.5)
    knob("FADER", 80, 1.0)                                       # SHIFT
    wait(2.0)
    knob("K3", 0, 0.8)


@scene(8, "3:35", "Step settings",
       "Shift + steps, then Shift + SEQ: 32 settings per step.",
       "Chance, multiply, ratchets, locks.")
def s8():
    pad(5, 90, 0.15, 0.3)                                        # the closed hat
    press("SEQ")
    with held("SHIFT"):
        pads((4, 12), 100, 0.12, 0.2)
    shift("SEQ")
    wait(0.8)
    pad(3, 100, 0.15, 0.4)                                       # MULTIPLY
    knob("K1", 70, 1.0)
    wait(2.5)
    pad(2, 100, 0.15, 0.4)                                       # CHANCE
    knob("K1", 64, 1.0)
    wait(2.0)
    press("SEQ")
    press("SEQ")


@scene(9, "4:15", "Record a pattern",
       "SEQ RECORD while it plays: what you play goes into the pattern.")
def s9():
    play_on()
    press("SEQ RECORD")
    wait(0.5)
    for n in (3, 4, 3, 4, 8):
        pad(n, 110, 0.12, 0.45)
    wait(1.5)
    press("SEQ RECORD")
    wait(2.0)


@scene(10, "4:45", "A synth and its presets",
       "A synth's first page: its presets. Push to browse, push to keep.")
def s10():
    load(2, "obxd", "OB-XD")
    press("PUSH")                                                # the preset list
    wait(0.8)
    for _ in range(4):
        wheel(1, 0.1)
        chord((1, 3, 5), 100, 0.7)
    press("PUSH")
    wait(0.6)


@scene(11, "5:20", "Key and scale",
       "Shift + PAD FX: key and scale. The pads play only notes that fit.")
def s11():
    shift("PAD FX")
    wait(0.6)
    knob("K1", 100, 0.8)                                         # KEY
    knob("K2", 20, 0.8)                                          # SCALE
    press("PAD FX")
    pads(range(1, 9), 100, 0.15, 0.08)


@scene(12, "5:45", "Synth sequencer",
       "The synth sequencer works in chords: hold a step, tap the notes.")
def s12():
    goto("SEQUENCER")
    press("SEQ")
    for step, notes in ((1, (3, 5, 8)), (5, (2, 6, 9)), (9, (4, 7, 11)), (13, (1, 5, 8))):
        pad_down(step, 100)
        wait(0.3)
        pads(notes, 100, 0.12, 0.15)
        pad_up(step)
        wait(0.4)
    press("SEQ")
    wait(4.0)
    knob("K2", 70, 1.0)                                          # RATE
    wait(3.0)


@scene(13, "6:35", "PER NOTE",
       "PER NOTE: every note its own length. Polyrhythms in a few presses.")
def s13():
    knob("K3", 110, 1.0)                                         # TYPE: PER NOTE
    wait(1.5)
    pad(3, 100, 0.15, 0.4)
    knob("FADER", 20, 1.0)
    pad(8, 100, 0.15, 0.4)
    knob("FADER", 30, 1.0)
    wait(6.0)


@scene(14, "7:05", "Arpeggiator",
       "NOTE REPEAT: an arpeggiator on any synth, with its own 16-step rhythm.")
def s14():
    press("NOTE REPEAT")
    wait(0.8)
    knob("K1", 127, 0.5)                                         # ON
    knob("K2", 40, 0.8)                                          # MODE
    knob("FADER", 90, 0.8)                                       # RATE
    chord((1, 3, 5, 8), 100, 4.0)
    press("SEQ")
    pads((2, 6, 6, 10), 100, 0.12, 0.2)                          # accents and rests
    press("SEQ")
    chord((2, 4, 6), 100, 4.0)
    press("NOTE REPEAT")


@scene(15, "7:45", "ENDLESS",
       "ENDLESS: a sequencer you play in note by note, with rests and ties.",
       "Hold a pad to transpose it.")
def s15():
    load(3, "braids", "BRAIDS")
    press("NOTE REPEAT")
    wait(0.6)
    press("PLUS")                                                # ARP 2
    wait(0.6)
    knob("K3", 127, 0.8)                                         # SEQUENCER: ENDLESS
    wait(0.8)
    press("NOTE REPEAT")
    goto("SEQUENCER")
    press("PUSH")                                                # entry on
    for n in (1, 3, 5, 8, 5, 3, 6, 5):
        pad(n, 100, 0.15, 0.2)
    press("PLUS")                                                # a rest
    shift("PLUS")                                                # a tie
    press("PUSH")                                                # entry off
    play_on()
    wait(4.0)
    for n in (4, 6, 2):
        pad_down(n, 100)
        wait(2.5)
        pad_up(n)
        wait(0.5)
    knob_fx(1, 3)                                                # RATE
    wait(2.0)
    knob_fx(2, 6)                                                # DIRECTION
    wait(3.0)


@scene(16, "8:45", "LFOs",
       "Two LFOs per pattern on every instrument. Point one at any setting.")
def s16():
    home()
    to_slot(2)
    press("PUSH")
    until(lambda s: s.get("page") == "SOUND", 3)
    for _ in range(12):                                          # PLUS past the last page: LFO 1
        if get("mlfo.tab") == 0:
            break
        press("PLUS", gap=0.3)
    knob("K1", 60, 1.0)                                          # DEST
    knob("K2", 30, 0.8)                                          # WAVE
    knob("K3", 70, 0.8)                                          # SPEED
    knob("FADER", 100, 1.0)                                      # DEPTH
    wait(5.0)


@scene(17, "9:15", "Insert FX",
       "PAD FX: two insert effects on every instrument, from 36.")
def s17():
    press("PAD FX")                                              # INSERT 1
    wait(0.8)
    press("PUSH")                                                # the effect pictures
    wait(0.6)
    wheel(4, 0.4)
    press("PUSH")
    wait(0.6)
    sweep("K1", 100, 40, secs=0.8)
    knob("K2", 90, 0.8)
    press("PAD FX")                                              # INSERT 2
    wait(1.5)
    press("PAD FX")                                              # back
    wait(1.0)


@scene(18, "9:50", "Sampler",
       "The sampler: 16 drums, up to 5 samples each, with BLEND and RANDOM.")
def s18():
    load(4, "sampler", "SAMPLER")
    pad(1, 100, 0.15, 0.3)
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
    pads((1, 1, 1), 100, 0.15, 0.3)
    knob("K2", 40, 1.0)                                          # PITCH
    pads((1, 1), 100, 0.15, 0.3)


@scene(19, "10:20", "Patterns",
       "16 patterns per instrument. Shift + pad picks one.")
def s19():
    home()
    to_slot(1)
    press("PUSH")
    until(lambda s: s.get("page") == "SOUND", 3)
    goto("SEQUENCER")
    with held("SHIFT"):
        pad(2, 100, 0.15, 0.2)                                   # pattern 2
    for drum, steps in ((1, (1, 4, 7, 11, 13)), (2, (5, 13, 16))):
        pad(drum, 100, 0.15, 0.3)
        press("SEQ")
        pads(steps, 100, 0.12, 0.12)
        press("SEQ")
    wait(3.0)
    with held("SHIFT"):
        pad(1, 100, 0.15, 0.2)                                   # back to pattern 1


@scene(20, "10:45", "Automation",
       "B1 after the sequencer: automation. Any setting, step by step, gliding between.")
def s20():
    home()
    to_slot(2)
    press("PUSH")
    until(lambda s: s.get("page") == "SOUND", 3)
    goto("AUTOMATION")
    press("PUSH")                                                # an EMPTY row: the picker
    wait(0.8)
    wheel(10, 0.15)                                              # (to a sound setting: the filter)
    press("PUSH")
    wait(0.8)
    press("SEQ")
    for st, v in ((1, 30), (5, 90), (9, 60), (13, 120)):
        pad(st, v, 0.15, 0.25)
    press("SEQ")
    wait(6.0)
    press("STOP") if not get("engine.playing") else None


@scene(21, "11:25", "Punch FX",
       "Punch FX: 16 performance effects with their own sequencer.")
def s21():
    goto("PUNCH FX")
    for n, hold in ((3, 2.0), (7, 1.5), (9, 2.5), (12, 2.0)):
        pad_down(n, 100)
        wait(hold)
        pad_up(n)
        wait(0.8)
    pad(9, 100, 0.15, 0.3)
    press("SEQ")
    pads((5, 13), 100, 0.12, 0.2)
    press("SEQ")
    wait(4.0)


@scene(22, "12:00", "Song",
       "Chain the patterns into a song: one row per section.")
def s22():
    goto("SONG")
    press("SEQ")
    pad(2, 100, 0.15, 0.4)                                       # row 2: a copy of row 1
    press("SEQ")
    knob("K1", 20, 0.8)                                          # row 2: the drums play pattern 2
    press("PLUS")                                                # song mode on
    play_off()
    play_on()
    wait(8.0)


@scene(23, "12:30", "MIX",
       "B2: the mixer. Knobs: volume (Shift: pan).",
       "Pads: mute (Shift: solo).")
def s23():
    goto("MIXER")
    knob("K1", 100, 0.8)
    knob("K2", 80, 0.8)
    knob("K3", 70, 0.8)
    press("SEQ")
    pad(1, 100, 0.15, 2.0)
    pad(1, 100, 0.15, 1.0)
    with held("SHIFT"):
        pad(3, 100, 0.15, 0.2)
    wait(3.0)
    with held("SHIFT"):
        pad(3, 100, 0.15, 0.2)
    press("SEQ")
    wait(2.0)


@scene(24, "13:00", "Send FX and song inserts",
       "B2 again: reverb, delay, then two effects for the whole song.")
def s24():
    goto("REVERB")
    knob("K1", 100, 1.0)
    knob("FADER", 90, 0.8)
    wait(2.0)
    goto("DELAY")
    knob("K1", 60, 1.0)
    knob("K2", 80, 0.8)
    wait(2.0)
    goto("SONG INSERT 1")
    press("PUSH")
    wait(0.6)
    wheel(2, 0.4)
    press("PUSH")
    wait(3.0)


@scene(25, "13:40", "Record the tape",
       "SAMPLE RECORD records onto the 8-track tape from any page.",
       "Every instrument has its own track, in stereo.")
def s25():
    home()
    to_slot(3)
    press("PUSH")
    until(lambda s: s.get("page") == "SOUND", 3)
    press("SAMPLE RECORD")
    wait(19.0)                                                   # 8 bars at 100 BPM
    press("SAMPLE RECORD")
    wait(1.0)
    goto("TAPE")
    wait(3.0)


@scene(26, "14:20", "Edit the tape",
       "Then edit like tape: loop, splice, erase, cut, drop, undo.")
def s26():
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
    press("MINUS")                                               # undo
    wait(1.0)
    pad(3, 100, 0.15, 0.3)
    pad(3, 100, 0.15, 0.3)                                       # track 3 zoomed
    wait(3.0)
    press("B3")
    wait(1.0)


@scene(27, "15:00", "Save and export",
       "SAMPLE SELECT: the project menu.",
       "Shift + SAMPLE SELECT: export the mix and every track.")
def s27():
    press("SAMPLE SELECT")
    wait(3.0)
    press("SAMPLE SELECT")
    wait(0.5)
    shift("SAMPLE SELECT")
    wait(1.0)
    until(lambda st: not str((st.get("T") or {}).get("message") or "").startswith("EXPORTING"), 180)   # (a long song takes a while to export; Console ignores the panel till then)
    wait(4.0)


@scene(28, "15:20", "Close",
       "Console is free.",
       "consoleforthesample.com")
def s28():
    press("PUSH")                                                # the tape, from the start (it ends here: no need to leave the tape page)
    wait(0.5)
    play_on()
    wait(16.0)
    play_off()
