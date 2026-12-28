"""The Brick's screen and buttons for Console (the real pygame; Console itself runs beside it)."""
import json
import json, os, socket, sys, time
from xml.etree import ElementTree
import numpy as np
import pygame
import rollview
import lag
import volume

NATIVE, MOVE = "/tmp/console-native.rgb", "/tmp/console-move.bin"
sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

def send(status, num, val):
    sock.sendto(bytes((status, num, val)), ("127.0.0.1", 17901))

def press(cc):
    send(0xBF, cc, 127); send(0xBF, cc, 0)

speed = [1, 0.0]                             # a d-pad held: how many steps each repeat makes (it grows the longer you hold), and when the hold began

def faster():
    """Steps per repeat of a held d-pad: 1 at first, one more every 0.8 s held (at most 8)."""
    return min(8, 1 + int((time.time() - speed[1]) / 0.8)) if speed[1] else 1

def turn(cc, up, n=1):
    for _ in range(4 * n):                   # Console takes 4 clicks as one step
        send(0xBF, cc, 1 if up else 127)

BUTTONS = {5: 3, 4: 51, 6: 86, 7: 50, 13: 85}       # A B X Y Start
NAV = {8: 1, 9: 2, 10: 3, 11: 4}                     # L1 R1: a page back / on; L2 R2: a section back / on (nav.py)
A, B, SELECT, MENU = 5, 4, 14, 12
WHEEL, KNOB1 = 14, 71

def note(num):
    send(0x9F, num, 100)
    send(0x9F, num, 0)

own_at = [0.0]                                    # when one of the viewer's own pages was last up
cursor = {"knob": 0, "step": 0, "box": True}           # the setting picked, and the arpeggiator step
preview = {"until": 0.0, "next": 0.0}         # the sound page: the drum repeats while you change a setting (and stops 0.3 s after the last change)

def ask(op, **more):
    sock.sendto(json.dumps(dict(more, op=op)).encode(), ("127.0.0.1", 17902))

def hear(now):
    if now < preview["until"] and now >= preview["next"] and page() == "sound":
        held = env.read()                     # (envelope page: a longer note, so attack and release can be heard)
        preview["next"] = now + (1.2 if held else 0.5)
        ask("preview", long=held) if held else ask("preview")
shift = False
roll = rollview.Roll()                        # the sequencer page is drawn here, not by Console
inputs = rollview.Inputs(roll)               # ... and so is the tape's inputs page
song = rollview.Song(roll)                    # ... and the song page
auto = rollview.Auto(roll)                    # ... and the automation page
env = rollview.Env(roll)                      # ... and the envelope page
slist = rollview.Settings(roll)               # ... and the sound pages, all the settings in one list
slist.inst = lambda: instrument()
envview = rollview.EnvView(roll, lambda: env.pick)       # the envelope page
envview.inst = lambda: instrument()
make = rollview.Make(roll)
presets = rollview.Presets(roll)
params = rollview.Params(roll, lambda: cursor["knob"], lambda: cursor["step"])     # the LFO, mixer and effect pages
keys = rollview.Keyboard(roll)                # typing a name
files = rollview.Browser(roll)                # picking a sample
wave = rollview.Wave(roll)                    # the Sampler's SAMPLE page
deck = rollview.Deck(roll)                    # MrSample's song screen

def page():
    try:
        return open("/tmp/console-wide").read()
    except OSError:
        return ""

def pad_note(p):
    return 68 + (p // 4) * 8 + p % 4          # pad 0-15 = the left 4 x 4 of the Move's pads

LOG = os.path.join(os.environ.get("CONSOLE_HOME", "/tmp"), "viewer.log")

def log(*what):                              # the last session's presses, for finding faults
    try:
        with open(LOG, "a") as f:
            print(*what, "page=" + page(), "shift=%d" % shift, cursor, file=f)
    except OSError:
        pass

# Console's own keys (controller numbers) for the tape's buttons
CUT, COPY, SPLICE, DROP, UNDO, LOOP, RECORD, PROJECT = 119, 60, 118, 52, 56, 58, 86, 50
REDO = 104                                    # (Console's private key for redo: stepentry.py)
Y, X, START = 7, 6, 13
TAPE = {A: (SPLICE, LOOP), B: (COPY, None), X: (CUT, LOOP), Y: (DROP, PROJECT), START: (85, RECORD)}    # (alone, with Select)
quit_ask = [False, False]                       # the QUIT? popup is up, and A was pressed on it
y_hold = [False, False]                         # Y held in the sample list, and whether it was used with up / down
a_held = [False]                              # A held on the Sampler's settings
x_tap = [0]                                   # when X went down on the roll, while it can still be a tap
list_a = []                                 # A held on the instrument list: [when], or [0] once a long hold has acted
held_keys = {}                                # a tape button being held: cut and copy can take several pieces
playing = {}                                  # a face button held on a sound page: (its pad, the note sounding)
FACE = {Y: 0, B: 1, A: 2, X: 3}               # (the pads they start on: four drums, or steps 1-4 of a synth's scale)
LOW = 16                                      # how many scale notes a synth's buttons go below where they start
pads_file = os.path.join(os.environ.get("CONSOLE_HOME", "/tmp"), "pads.json")
r3, l3 = [None], [None]                       # their button numbers on this device

def plain(cc, down=None):
    """A Console key without its shift, whether or not Select is held. down None: a press and let go."""
    if shift:
        send(0xBF, 49, 0)
    for value in ((127, 0) if down is None else (127 if down else 0,)):
        send(0xBF, cc, value)
    if shift:
        send(0xBF, 49, 127)

def find_button(name, which, files=("/userdata/system/configs/emulationstation/es_input.cfg",
                         "/usr/share/emulationstation/es_input.cfg")):
    """R3's / L3's (which: "r3" / "l3") number on the controller called name, from the Brick's own button settings."""
    for path in files:
        try:
            for pad in ElementTree.parse(path).getroot().iter("inputConfig"):
                if pad.get("deviceName") != name:
                    continue
                for i in pad.iter("input"):
                    n = int(i.get("id", -1))
                    if i.get("name") == which and i.get("type") == "button" and n not in (A, B, X, Y, START, SELECT, MENU, *NAV):
                        return n
        except (OSError, ValueError, ElementTree.ParseError):
            pass
    return None

def arp():
    """The arpeggiator's rhythm while its page is up, else None."""
    if page() != "lfo":
        return None
    try:
        with open("/tmp/console-arp.json") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None

def on_tape():
    return page() in ("tape", "focus") and not inputs.read()

def button(b, down):
    global shift
    if quit_ask[0]:                           # the QUIT? popup: A quits, B (or MENU again) is never mind
        if down and b == A:
            quit_ask[1] = True
        elif down and b == B:
            quit_ask[0] = False
        return
    if down:
        log("button", b)
        if b == B:
            back_hold[0] = back_since[0] = time.time()
    elif b == A:
        a_held[0] = False
    if b == B and not down:
        back_hold[0] = 0.0                    # (B let go: a long press that has not come yet will not)
    if not down and b in held_keys:           # a tape button let go (wherever we are by now)
        cc = held_keys.pop(b)
        if cc:
            plain(cc, False)
        return
    if not down and b in playing:
        send(0x9F, playing.pop(b), 0)
        return
    if b in (A, B, X, Y, 8, 9) and (song.holding(b) or (down and song.read())):      # the song timeline's own buttons
        done = song.button(b, down)
        if done == "back":
            press(BUTTONS[B])
        if done:
            return
    if b == A and (list_a or (down and page() == "make" and not shift)):
        if down:                              # the instrument list and its pickers: A acts when let go, a long hold
            list_a[:] = [time.time()]         # opens CHANGE / REMOVE (a loop below sees the time pass)
        else:
            was = list_a[:]
            del list_a[:]
            if was and was[0]:                # (0: the long hold already did it)
                press(BUTTONS[A])
        return
    if down and keys.read():                  # typing a name has every button
        if b == A:
            keys.press()
        elif b == B:
            keys.send("delete")
        elif b == X:
            keys.send("type", ch=" ")
        elif b == START:
            keys.send("PLAY")
        elif b in NAV and NAV[b] <= 2:
            keys.send("LEFT" if NAV[b] == 1 else "RIGHT")
        return
    if deck.read():                           # MrSample's song screen has every button
        if b == A and deck.s.get("kind") == "radio":
            deck.send("grab", down=bool(down))    # the radio: A held is the sample, let go saves it
            return
        if down:
            if b == A:
                deck.send("play")
            elif b == X:
                deck.send("boxes" if deck.s.get("kind") == "radio" else "in")
            elif b == Y:
                deck.send("out")
            elif b == START:
                deck.send("save")
            elif b == B:
                deck.send("back")
            elif b in NAV and NAV[b] <= 2:
                deck.send("seek", d=-15 if NAV[b] == 1 else 15)
        return
    if b == Y and on_tape() and not shift and not files.read():
        if down:                              # the tape: Y held + up / down zooms; Y pressed and let go alone drops, as before
            y_hold[0], y_hold[1] = True, False
        elif y_hold[0]:
            y_hold[0] = False
            if not y_hold[1]:
                plain(DROP)
        return
    if not down and b == Y and y_hold[0]:
        y_hold[0] = False
        if not y_hold[1] and files.read():
            files.send("remove")              # Y pressed and let go on its own: take the sample out of the drum
    if down and files.read() and b != START:  # so does the sample list (START still plays)
        if b == A:
            files.send("push")
        elif b == B:
            files.send("back")
        elif b == Y:
            y_hold[0], y_hold[1] = True, False    # (held + up / down: by letter. Let go alone: take the sample out)
        elif b == X and shift:
            files.send("delete")              # Select + X: move this sample to _deleted (asks first)
        elif b == X and files.s.get("stage") == "radio":
            files.send("fav")                 # X in the radio's lists: a favorite, or not
        elif b == SELECT:
            shift = True                      # (held: the next press counts with Select)
        return
    if down and wave.read() and b in (A, B, X, Y):          # the Sampler's SAMPLE page
        if wave.s.get("ask"):                 # SAVE is waiting: A saves over the file, anything else is never mind
            wave.send("yes" if b == A else "no")
        elif b == B:
            wave.send("hit")                  # B plays the sample as trimmed
        elif b == X and shift:
            wave.send("norm")                 # Select + X: NORMALIZE on / off for this sample
        elif b == X:
            if wave.s.get("dur", 0) > 0:      # (no sample: X does nothing)
                wave.zone = {"box": "wave", "wave": "save", "save": "box"}[wave.zone]
        elif b == Y:
            wave.send("clear" if shift else "hit")
        elif wave.zone == "box":
            ask("picker")                     # on a box: the sample picker
        elif wave.zone == "save":
            wave.send("save")                 # on SAVE: asks first
        else:
            wave.send("sel")                  # on the waveform: the IN point or the OUT point
        return
    if down and b == X and not shift and env.read() and instrument().get("id") == "sampler" and instrument().get("filled"):
        cursor["box"] = not cursor["box"]     # X on the Sampler's envelope page: between the boxes and ATTACK / DECAY
        return
    if b in FACE and not shift and page() == "sound" and not sampler_page() and envview.read() and envview.drums:
        if down and b == A:
            note(pad_note(envview.voice))     # the drum envelope page: A plays the picked drum
        elif down and b in (X, Y):
            envview.row = 0 if envview.row < 0 else -1      # X / Y: between the drum boxes and the settings
        return                                # (B plays nothing here; the face buttons play no other pad)
    if b in FACE and not shift and page() == "sound" and not sampler_page() and slist.read() and slist.drums:
        if down and b == A:
            note(pad_note(slist.voice))       # the sound page of a drum instrument: A plays the picked drum, on any row
        elif down and b in (X, Y):
            slist.jump(1 if b == X else -1)
        return                                # (B plays nothing)
    if down and b == A and not shift and page() == "sound" and slist.read() and slist.row < 0:
        note(pad_note(slist.voice))
        return
    if down and b in (X, Y) and not shift and page() == "sound" and slist.read():
        slist.jump(1 if b == X else -1)       # the sound page's list: X goes down a row, Y up (they play no pad there)
        return
    if down and b in FACE and page() in ("sound", "presets"):        # (a synth's first page is its presets)
        if b == X and shift:
            plain(RECORD)                     # Select + X: record what you play into the pattern
            return
        if b == X and sampler_page() and not shift:
            cursor["box"] = not cursor["box"]     # X on the Sampler: between the boxes and the setting you were on
            return
        if b == A and sampler_page() and not (shift or cursor["box"]):
            a_held[0] = True                  # A on the Sampler's settings: held + up / down changes one (it plays no pad)
            return
        if b == A and (shift or cursor["box"]) and instrument()["sample"] and page() == "sound":
            ask("picker")                     # on a box, or Select + A: the sample picker
            return
        if not shift:
            if b in (B, Y) and sampler_page():    # (on the Sampler B and Y play the picked drum; the release ends it)
                playing[b] = pad_note(int(instrument().get("voice") or 0) % 16)
                send(0x9F, playing[b], 100)
            else:
                play(b)
            return
        if b == Y:
            return
    if shift and b in (l3[0], r3[0]):         # Select + L3: undo, Select + R3: redo (everywhere; plain L3 / R3 keep theirs)
        if down:
            undo = b == l3[0]
            if roll.read() or auto.read():
                ask("undo" if undo else "redo")       # the sequencer and automation: the pattern's own
            else:
                plain(UNDO if undo else REDO)         # anywhere else Console's own (the tape's, and so on)
        return
    if b == r3[0]:                            # R3: the project menu, from anywhere
        if down:
            plain(PROJECT)
        return
    if b == l3[0]:                            # L3: arm on the tape, else the instruments
        if down and on_tape():
            ask("arm")
        elif down:                            # anywhere else: back to the instruments
            roll.hold_a = roll.hold_b = roll.hold_x = None
            press(BUTTONS[B])
        return
    if b in (8, 9) and roll.read() and roll.hold_b:        # B held on a note + L1 / R1: its random range
        if down:
            roll.wander(1 if b == 9 else -1)
        return
    if b == X:                                # X tapped on a synth's roll: up to the top, again: back to the note
        if down:
            x_tap[0] = time.time() if roll.read() and not (shift or roll.y_held[0]) else 0
        elif x_tap[0] and time.time() - x_tap[0] < 0.4 and roll.read():
            x_tap[0], roll.hold_x = 0, None
            roll.to_top() if roll.zone == "grid" else roll.to_grid()
            return
    if b in (A, B, X) and roll.read() and roll.zone != "grid":      # playheads: the cursor is off the notes
        if not (down and b == X and shift):
            roll.zone_button("a" if b == A else "b" if b == B else "x", down)
        return
    if down and b == A and shift and on_tape():
        ask("start")                          # Select + A: the head back to the beginning
        return
    if down and b in NAV and shift and on_tape():
        if NAV[b] <= 3:                       # Select + L1 / R1: the in / out point at the head; + L2: both gone
            ask("loop", to=("in", "out", "clear")[NAV[b] - 1])
            return
    if down and b in TAPE and on_tape():
        cc = TAPE[b][1 if shift else 0]
        if cc is None:
            return                            # (Select + B was undo: that is Select + L3 now)
        hold = cc in (CUT, COPY)              # (these act when let go: hold one and press left / right to take more)
        held_keys[b] = cc if hold else None
        plain(cc, True if hold else None)
        return
    if down and b == B and shift and not on_tape():
        return                                # (Console's own Shift + Back closes it: MENU does that here)
    if down and b == A and page() == "mixer":
        ask("mute", slot=cursor["knob"])
        return
    if b == Y and roll.read():                # Y in the sequencer: held + B copies the step, + X pastes it; let go alone: the rows half as high
        if down:
            roll.y_held = [True, roll.hold_x is not None]      # (with X already held: a playhead box's top left, not the zoom)
            x_tap[0] = 0
        elif roll.y_held[0]:
            roll.y_held[0] = False
            if not roll.y_held[1]:
                roll.zoom = not roll.zoom     # (R3 is the menu there)
        return
    if not down and b == Y and roll.y_held[0]:
        roll.y_held[0] = False
    if down and b in (B, X) and roll.y_held[0] and roll.read():
        roll.y_held[1] = True
        roll.step_copy(paste=b == X)
        return
    if down and b == Y and auto.read():
        auto.drop()                           # Y, twice: the setting goes (R3 is the menu here)
        return
    if down and b == Y:                       # elsewhere Y is the project menu, with or without Select
        plain(PROJECT)
        return
    if b in NAV:
        if down:
            roll.hold_a = roll.hold_b = roll.hold_x = auto.hold = auto.pick = None
            song.drop()
            send(0xBF, 116, NAV[b])
    elif b == A and (inputs.hold or (down and inputs.read())):
        inputs.a(down)
    elif b == SELECT:
        shift = down
        send(0xBF, 49, 127 if down else 0)
    elif b == A and (auto.hold or (down and auto.read())):
        if down or auto.read():
            auto.a(down, shift)
        else:
            auto.hold = None
    elif b == X and down and auto.read():
        pass                                  # (the settings are picked from the name box)
    elif b == B and down and auto.read() and auto.back():
        pass                                  # (the list of settings closes)
    elif b == X and (roll.hold_x or (down and roll.read())):
        if down:
            roll.x_down()                     # hold on a note + left / right: its length
        else:
            roll.hold_x = None
    elif b == A and (roll.hold_a or (down and roll.read())):
        if down:
            roll.a_down(shift)                # a note on / off, or a row shorter / longer
        elif roll.read():
            roll.a_up()
        else:
            roll.hold_a = None
    elif b == B and down and roll.read() and roll.b_down():
        pass                                  # on a note: hold for velocity and chance
    elif b == B and not down and roll.hold_b:
        if roll.b_up():
            if time.time() - back_since[0] >= BACK_LONG:
                press(BUTTONS[B])             # held a while: back at once
            else:
                back_press()                  # a plain press still goes back (twice, in a row)
    elif down and b == B and page() in BACK_TWICE:
        back_press()                          # (a long press is seen by the loop below)
    elif down and b in BUTTONS:
        press(BUTTONS[b])

BACK_TWICE = ("seq", "auto", "sound", "presets", "lfo", "punch", "mixer", "fx")      # the pages B leaves for the instruments: two presses
back_last = [0.0]
back_hold = [0.0]                         # when B went down on one of those pages, until it is let go or has gone back
back_since = [0.0]                        # when B last went down
BACK_LONG = 0.6                           # a B held this long (not used for anything else) goes back, as two presses do

def back_press():
    """B goes back only when it is pressed twice within 0.6 s (one press was too easy to do by accident)."""
    now = time.time()
    if now - back_last[0] < 0.6:
        back_last[0] = 0.0
        press(BUTTONS[B])
    else:
        back_last[0] = now

def instrument():
    try:
        with open("/tmp/console-inst") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {"id": None, "synth": False, "count": 16, "sample": False}

def chosen():
    """{instrument: {button: pad}}, kept from one run to the next."""
    try:
        with open(pads_file) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}

def play(b, step=0):
    """A face button's drum or note; step moves it on to the next (and it stays that button's)."""
    inst, all_ = instrument(), chosen()
    mine = all_.setdefault(str(inst["id"]), {})
    pad = mine.get(str(b), FACE[b])
    if step:
        if b in playing:
            send(0x9F, playing[b], 0)
        pad = max(-LOW, min(31 - LOW, pad + step)) if inst["synth"] else (pad + step) % min(16, inst["count"])
        mine[str(b)] = pad
        with open(pads_file, "w") as fh:
            json.dump(all_, fh)
    playing[b] = 68 + LOW + max(-LOW, min(31 - LOW, pad)) if inst["synth"] else pad_note(pad)
    send(0x9F, playing[b], 100)

def wheel(forward, times=1):
    for _ in range(times):
        send(0xBF, WHEEL, 1 if forward else 127)      # one click = one step (only knobs 1-8 count 4 clicks)
        time.sleep(0.02)

def dpad(x, y, repeat=False):
    if x or y:
        x_tap[0] = 0                          # (X was held for the d-pad, not tapped)
    if quit_ask[0]:
        return
    if y_hold[0] and on_tape() and not files.read():        # the tape, Y held: up zooms in, down zooms out
        if y and not repeat:
            y_hold[1] = True
            ask("zoom", d=y)
        return
    if not repeat:
        speed[1] = time.time() if (x or y) else 0.0         # (a new press starts slow again)
    if page() == "sound" and not shift and slist.read():       # the sound page's list: left / right picks, up / down changes
        if slist.move(x, y, faster() if repeat else 1):
            preview["until"] = time.time() + 0.3
        return
    if x or y:
        log("dpad", x, y)
    if playing:                               # holding a face button: left / right gives it the next drum or note,
        step = x or (4 * y if instrument()["synth"] else 0)      # up / down on a synth: 4 notes of the scale
        if step:
            for b in list(playing):
                play(b, step)
        return
    if keys.read():
        keys.move(x, y)
        return
    if deck.read():                           # left / right: 2 seconds, up / down: 10 (held, they run on)
        if deck.s.get("kind") == "radio" and deck.s["boxes"]["focus"]:
            if x:
                deck.send("pick", d=x)            # the radio, X pressed: left / right pick the drum box
            elif y:
                deck.send("seek", d=10 * y)
        elif x or y:
            deck.send("seek", d=2 * x + 10 * y)
        return
    if files.read():
        if y_hold[0] and y:
            y_hold[1] = True
            files.send("turn", d=-y, letter=1)     # Y held: on to the next first letter
        else:
            files.move(x, y)
        return
    if wave.read():
        wave.move(x, y, repeat)
        return
    if roll.read() and shift:                 # Select + left / right: the pattern; Select + up: a copy of it
        if x:
            ask("pattern", d=x)
        elif y > 0 and not repeat:
            ask("copy")
        return
    if auto.read():
        if shift and x:                       # Select + left / right: the pattern, as in the sequencer
            ask("pattern", d=x)
        else:
            auto.move(x, y)
        return
    if song.read():
        song.move(x, y, shift, repeat)
        return
    if roll.read():
        if roll.move(x, y) and roll.s["kind"] == "drum" and roll.row < 16:
            note(pad_note(roll.row))          # picks that drum (for the sound page) and plays it
        return
    if inputs.read():
        inputs.move(x, y)
        return
    if env.read():
        if shift and x:                       # Select + left / right: the next drum, as on the sound page
            ask("drum", d=x)
        elif sampler_page():
            env_move(x, y, repeat)
        elif envview.read() and envview.row < 0:      # on the drum boxes: left / right pick the drum
            if x:
                ask("drum", d=x)
        else:
            for _ in range(faster() if repeat and y else 1):
                env.move(x, y)
            if y:
                preview["until"] = time.time() + 0.3
        return
    if shift and x and page() == "sound":     # Select + left / right: the next drum
        ask("drum", d=x)
        return
    if shift and arp() is not None:           # Select + d-pad: the rhythm. Left / right a step, up / down what it plays
        if x:
            cursor["step"] = (cursor["step"] + x) % 16
        elif y and not repeat:
            ask("rhythm", step=cursor["step"], d=y)
        return
    if x and page() == "presets":             # a synth's presets: left / right goes through them, Select: the bank
        if shift:
            send(0xBF, 49, 0)                 # (with Shift held Console takes knob 1 for knob 5)
            turn(KNOB1, x > 0)
            send(0xBF, 49, 127)
        else:
            ask("preset", d=x)
        return
    if shift and on_tape():                   # Select + left / right: a bar; up / down: finer / coarser grid
        if x:
            ask("bar", d=x)
        elif y and not repeat:
            ask("grid", d=y)
        return
    where = "" if shift and page() != "mixer" else page()       # (mixer: Select + up / down is the pan)
    if sampler_page() and not shift:          # the Sampler: up / down move the selector through the boxes and the settings;
        sampler_move(x, y, repeat)            # a setting changes with A held + up / down
        return
    if not sampler_page():
        cursor["box"] = True                  # (the Sampler's selector starts on the boxes)
    if where in ("sound", "lfo", "mixer", "fx"):             # left / right picks one of the 8 settings, up / down changes it
        full = settings()
        if cursor["knob"] not in full:
            cursor["knob"] = full[0]
        if x:                                                 # on to the next setting there is (blanks are skipped)
            cursor["knob"] = full[(full.index(cursor["knob"]) + x) % len(full)]
        if y:
            turn(KNOB1 + cursor["knob"], y > 0, faster() if repeat else 1)
            preview["until"] = time.time() + 0.3
    elif where == "other":                    # the instrument picker (pictures side by side) and other menus
        if (x or y) and settings_up():
            ask("projset", x=x, y=y)
        elif x or y:
            wheel(x > 0 if x else y < 0)
    elif where in ("tape", "focus"):          # the tape: left / right moves the head, up / down picks a track
        if x:
            plain(63 if x > 0 else 62)
        if y and not held_keys:
            ask("track", d=-y)
    elif where == "make":                     # the instruments: 4 across, 2 down
        if x:
            wheel(x > 0)
        if y:
            ask("slotrow", d=-y)              # straight to the box above / below
    else:
        if y:
            wheel(y < 0)
        if x:
            turn(KNOB1, x > 0)

listed = [False]                              # the last picture from Console was one of its lists or menus

def settings_up():
    """True while the project menu's SETTINGS are on the screen."""
    if not listed[0]:
        return False
    try:
        with open(rollview.LIST) as fh:
            return json.load(fh).get("title") == "SETTINGS"
    except (OSError, ValueError):
        return False

def settings():
    """Which of the sound page's 8 places hold a setting (0-3 the top row, 4-7 the bottom)."""
    try:
        with open("/tmp/console-knobs") as fh:
            return json.load(fh) or list(range(8))
    except (OSError, ValueError):
        return list(range(8))

def sampler_page():
    inst = instrument()
    return page() == "sound" and inst.get("id") == "sampler" and bool(inst.get("filled"))


def box_move(x, y, repeat):
    """On the boxes: left / right and up / down pick the drum; down from the lower row leaves them for the settings."""
    at = instrument().get("voice") or 0
    if x:
        ask("drum", d=x if 0 <= at + x <= 15 else -15 * x)     # (16 goes round to 1, and 1 to 16)
    elif y and not repeat:
        if y > 0 and at >= 8:             # (the d-pad's up is +)
            ask("drum", d=-8)
        elif y < 0 and at < 8:
            ask("drum", d=8)
        elif y < 0:
            cursor["box"] = False         # down from the lower row: the settings, on the first (LEVEL)
            full = settings()
            if full:
                cursor["knob"] = full[0]


def env_move(x, y, repeat):
    """The Sampler's envelope page: the boxes (down from the lower row goes to the first setting), then ATTACK and
    DECAY: left / right picks one, up / down changes it (X goes back to the boxes)."""
    if cursor["box"]:
        at = instrument().get("voice") or 0
        if y < 0 and at >= 8 and not repeat:
            cursor["box"] = False         # (box_move would leave it too: this one also starts on the first setting)
            env.pick = 0
            return
        box_move(x, y, repeat)
    elif x:
        env.move(x, 0)
    elif y:
        for _ in range(faster() if repeat else 1):
            env.move(0, y)
        preview["until"] = time.time() + 0.3


def sampler_move(x, y, repeat):
    """The Sampler's selector: boxes 1-16 (2 rows of 8); down from the lower row goes to the settings (left / right picks
    one, up / down changes it, X goes back to the boxes)."""
    full = settings()
    if cursor["knob"] not in full:
        cursor["knob"] = full[0]
    if cursor["box"]:
        box_move(x, y, repeat)
        return
    k = cursor["knob"]
    if x:                                 # left / right: the next setting there is
        cursor["knob"] = full[(full.index(k) + x) % len(full)]
    elif y:                               # up / down changes the setting (X goes back to the boxes)
        turn(KNOB1 + k, y > 0, faster() if repeat else 1)
        preview["until"] = time.time() + 0.3


def drum_boxes(screen):
    """The sampler's 16 drums as 2 rows of 8 boxes above the settings, in the sequencer's look: a drum with a sample has
    an outline, the one you are on a white frame, and when the selector is up here it is filled white. (The selector
    runs through the boxes, then the settings: left / right, and up / down between the rows. A, or Select + A: the
    sample picker.)"""
    inst = instrument()
    if inst.get("id") != "sampler" or not inst.get("filled"):
        return
    at, box = inst.get("voice"), cursor["box"] and sampler_page()
    for i, has in enumerate(inst["filled"][:16]):
        r = pygame.Rect(BOXES_X + i % 8 * BOX_PITCH, BOXES_Y + i // 8 * BOX_PITCH, BOX, BOX)
        pygame.draw.rect(screen, rollview.BEAT if i % 8 < 4 else rollview.OFF, r, border_radius=12)
        if has:
            pygame.draw.rect(screen, rollview.ON, r, 4, border_radius=12)
        ink = rollview.ON if has else rollview.DIM
        if i == at and box:
            pygame.draw.rect(screen, rollview.MENU_WHITE, r, border_radius=12)
            ink = (0, 0, 0)
        elif i == at:
            pygame.draw.rect(screen, rollview.WHITE, r.inflate(-BOX // 4, -BOX // 4), 5, border_radius=8)
        label = str(i + 1)
        rollview._words(screen, r.centerx - len(label) * 9, r.centery - 10, label, ink, 3)

BOXES_X, BOXES_Y, BOX, BOX_PITCH = 40, 300, 66, 76

def overlay(screen):
    """On a sound page: a line under the picked setting."""
    if page() == "sound":
        drum_boxes(screen)
    if env.read():                            # (its settings are in the bottom row)
        if sampler_page():                    # the white and grey help lines, as on the SAMPLE page
            for k, line in enumerate(("LEFT / RIGHT: PICK A SETTING", "UP / DOWN: CHANGE IT", "X: BOXES / SETTINGS")):
                rollview._words(screen, 420, 650 + k * 26, line, (255, 255, 255) if k < 2 else (150, 150, 150), 2)
        if not (sampler_page() and cursor["box"]):
            pygame.draw.rect(screen, (255, 255, 255), (93 + env.pick * 145, 737, 110, 7))
        return
    if page() in ("sound", "lfo", "mixer", "fx") and not (sampler_page() and cursor["box"]):
        full = settings()
        k = cursor["knob"] if cursor["knob"] in full else full[0]
        pygame.draw.rect(screen, (255, 255, 255), (93 + (k % 4) * 145, 603 + (k // 4) * 134, 110, 7))
    if arp() is not None:                     # under the picked rhythm step
        pygame.draw.rect(screen, (255, 255, 255), (int((8 + cursor["step"] * 19) * 3.2), 300, 54, 7))

def picture():
    try:
        d = open(NATIVE, "rb").read()
        if d[:4] == b"CNAT" and len(d) == 8 + 320 * 240 * 3:
            return pygame.image.frombuffer(d[8:], (320, 240), "RGB"), (1024, 768)
    except OSError:
        pass
    try:
        d = np.frombuffer(open(MOVE, "rb").read(), np.uint8)
        if d.size == 1024:
            bits = np.unpackbits(d.reshape(8, 128)[:, None, :], axis=1, bitorder="little").reshape(64, 128)
            rgb = np.repeat((bits * 235)[:, :, None], 3, axis=2).astype(np.uint8)
            return pygame.image.frombuffer(rgb.tobytes(), (128, 64), "RGB"), (1024, 512)
    except OSError:
        pass
    return None

def changed():
    """What the screen shows, in short: it is drawn again only when this differs (drawing takes the Brick a while,
    and Console needs that time)."""
    if keys.read():
        return ("keys", keys.text, keys.row, keys.col)
    if deck.read():
        return ("deck", deck.text)
    if files.read():
        return ("files", files.text)
    if wave.read():
        return ("wave", wave.text, wave.zone, shift)
    if roll.read():
        return ("roll", roll.text, roll.row, roll.pos, roll.hold_b and roll.hold_b["start"], roll.zoom,
                roll.zone, roll.head, roll.col, roll.item, roll.tab, roll.pick, roll.hold_a is None, roll.hold_x is None, roll.y_held[0], roll.playhead_steps(), rollview.top_bar())
    if auto.read():
        return ("auto", auto.text, auto.row, auto.pos, auto.pick, auto.sure, round(auto.level, 3), rollview.top_bar())
    if song.read():
        return ("song", song.text, song.row, song.col, song.pos, song.zoom, song.asking,
                repr(song.hold), song.head(), rollview.top_bar())
    if params.read():
        return ("params", params.text, params.row, params.col, cursor["step"], rollview.top_bar())
    if slist.read():
        return ("slist", slist.text, slist.row, slist.col, slist.voice, slist.drums, rollview.top_bar())
    if make.read():
        return ("make", make.text, rollview.top_bar())
    if presets.read():
        return ("presets", presets.text, rollview.top_bar())
    if not sampler_page() and envview.read():
        return ("envview", envview.text, envview.col, envview.voice, envview.row, rollview.top_bar())
    if env.read():
        stamp = os.stat(NATIVE).st_mtime_ns if os.path.exists(NATIVE) else None
        return ("env", env.text, env.pick, stamp, instrument().get("voice"), cursor["box"])
    if inputs.read():
        return ("inputs", inputs.text, inputs.row, inputs.col, inputs.sure, rollview.top_bar())
    stamps = []
    for path in (NATIVE, MOVE, rollview.LIST):
        try:
            stamps.append(os.stat(path).st_mtime_ns)
        except OSError:
            stamps.append(None)
    return ("page", page(), instrument().get("voice"), cursor["box"], cursor["knob"], cursor["step"], shift, tuple(settings()), tuple(stamps))

def main():
    try:
        os.remove(LOG)
    except OSError:
        pass
    pygame.display.init()
    pygame.joystick.init()
    screen = pygame.display.set_mode((1024, 768), pygame.FULLSCREEN)
    pads = [pygame.joystick.Joystick(i) for i in range(pygame.joystick.get_count())]
    pygame.font.init()
    began = time.time()
    try:                                      # until Console's first page is up: CONSOLE IS STARTING (the same words as on the Sample)
        screen.fill((0, 0, 0))
        words = "CONSOLE IS STARTING"
        wide = rollview.cw(screen, 0, 0, words, 0, 8, 5, draw=False)
        rollview.cw(screen, (1024 - wide) // 2, 372, words, (235, 235, 235), 8, 5)
        pygame.display.flip()
    except Exception as ex:                   # noqa: BLE001 (a missing font must not stop the viewer)
        log("start screen:", ex)
    real_flip = pygame.display.flip

    def first_flip():                         # (how long Console took: in the log, for whoever looks)
        pygame.display.flip = real_flip
        log("first page %.1f s after the viewer began" % (time.time() - began))
        real_flip()

    pygame.display.flip = first_flip
    end = time.time() + float(os.environ.get("BRICK_SECONDS", "1e9"))
    app = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    for button_, which in ((r3, "r3"), (l3, "l3")):
        button_[0] = next((n for n in (find_button(p.get_name(), which) for p in pads) if n is not None), None)
        log(which, "is button", button_[0])
    log("start: controllers", [(p.get_name(), p.get_numbuttons(), p.get_numhats(), p.get_numaxes()) for p in pads])
    held, again = (0, 0), 0.0
    leaving = None                            # (UPDATE CONSOLE: when Console was asked to close)
    shown, redraw = None, 0.0
    stick = [0, 0]                            # the d-pad when the Brick reports it as a stick
    volume.install()                          # (a bar on top of any page while the volume buttons are used)
    volume.start()
    while time.time() < end:
        volume.tick()
        lag.viewer()                          # (freezes are written to lag.txt)
        for e in pygame.event.get():
            if e.type == pygame.JOYDEVICEADDED:          # (a controller that turns up after the start)
                pads.append(pygame.joystick.Joystick(e.device_index))
                log("controller added", pads[-1].get_name())
            elif e.type == pygame.JOYDEVICEREMOVED:
                log("controller removed")
            elif e.type == pygame.JOYAXISMOTION and e.axis >= 2 and abs(e.value) > 0.5:
                log("axis", e.axis, round(e.value, 1))
            if e.type == pygame.JOYBUTTONDOWN:
                if e.button == MENU:
                    quit_ask[0] = not quit_ask[0]     # MENU: ask before quitting (MENU again: never mind)
                    continue
                button(e.button, True)
            elif e.type == pygame.JOYBUTTONUP:
                button(e.button, False)
            elif e.type == pygame.JOYHATMOTION:
                held, again = e.value, time.time() + 0.35
                dpad(*held)
            elif e.type == pygame.JOYAXISMOTION and e.axis < 2:
                way = (e.value > 0.5) - (e.value < -0.5)
                if e.axis == 1:
                    way = -way                # (a stick's down is positive; the d-pad's up is)
                if way != stick[e.axis]:
                    stick[e.axis] = way
                    log("stick", e.axis, way)
                    held, again = tuple(stick), time.time() + 0.35
                    if way:
                        dpad(way if e.axis == 0 else 0, way if e.axis == 1 else 0)
        if quit_ask[1]:                       # (A on the QUIT? popup: Console saves and closes, which takes a few seconds)
            if app:
                try:
                    os.kill(app, 15)          # asks Console to save and quit (run.sh would do it once this ends)
                except OSError:
                    pass
            until = time.time() + 20
            while time.time() < until:        # the closing screen stays up until Console has gone (drawn twice: the screen has two buffers)
                try:
                    screen.fill((0, 0, 0))
                    words = "CONSOLE IS CLOSING"
                    wide = rollview.cw(screen, 0, 0, words, 0, 8, 5, draw=False)
                    rollview.cw(screen, (1024 - wide) // 2, 372, words, (235, 235, 235), 8, 5)
                    pygame.display.flip()
                except Exception as ex:       # noqa: BLE001
                    log("closing screen:", ex)
                    break
                try:
                    os.kill(app, 0)
                except OSError:
                    break
                pygame.time.wait(100)
            return
        if held != (0, 0) and time.time() > again:          # a held d-pad repeats
            again = time.time() + 0.09
            dpad(*held, repeat=True)
        if back_hold[0] and time.time() > back_hold[0] + BACK_LONG:
            held_on = back_hold[0]
            back_hold[0] = 0.0
            if page() in BACK_TWICE and not (roll.read() and roll.hold_b):
                back_last[0] = 0.0
                press(BUTTONS[B])             # B held: back (the same as two presses)
        if list_a and list_a[0] and time.time() > list_a[0] + 0.6:
            list_a[0] = 0
            ask("instmenu")                   # a long hold on A: change or remove the instrument
        hear(time.time())
        now = (changed(), quit_ask[0])
        if now[0] and now[0][0] != "page":
            own_at[0] = time.time()                       # (one of the viewer's own pages is up)
        if now != shown or time.time() > redraw:          # (and twice a second whatever happens)
            shown, redraw = now, time.time() + 0.5
            if quit_ask[0]:
                screen.fill((0, 0, 0))
                for k, (line, grey) in enumerate((("QUIT CONSOLE?", False), ("A: QUIT", False), ("B: NEVER MIND", True))):
                    rollview._words(screen, 330, 300 + k * 56, line, (150, 150, 150) if grey else (255, 255, 255), 3)
                pygame.display.flip()
            elif keys.read():
                keys.draw(screen)
                pygame.display.flip()
            elif deck.read():
                deck.draw(screen)
                pygame.display.flip()
            elif files.read():
                files.draw(screen)
                pygame.display.flip()
            elif wave.read():
                wave.draw(screen)
                pygame.display.flip()
            elif roll.read():
                roll.draw(screen)
                pygame.display.flip()
            elif slist.read():
                slist.draw(screen)
                pygame.display.flip()
            elif params.read():
                params.draw(screen)
                pygame.display.flip()
            elif make.read():
                make.draw(screen)
                pygame.display.flip()
            elif presets.read():
                presets.draw(screen)
                pygame.display.flip()
            elif not sampler_page() and envview.read():
                envview.draw(screen)
                pygame.display.flip()
            elif auto.read():
                auto.draw(screen)
                pygame.display.flip()
            elif song.read():
                song.draw(screen)
                pygame.display.flip()
            elif inputs.read():
                inputs.draw(screen)
                pygame.display.flip()
            elif time.time() - own_at[0] < 0.15:
                shown = None                              # (the moment between two of the viewer's pages: Console's picture isn't shown, it is an old one)
            else:
                p = picture()
                if p:
                    listed[0] = p[1] == (1024, 512) and bool(rollview.marked(p[0]))
                if p and p[1] == (1024, 512) and rollview.marked(p[0]):
                    rollview.draw_list(screen)
                    pygame.display.flip()
                elif p:
                    img, size = p
                    screen.fill((0, 0, 0))
                    screen.blit(pygame.transform.scale(img, size), (0, (768 - size[1]) // 2))
                    overlay(screen)
                    pygame.display.flip()
        if os.path.exists("/tmp/console-update-wanted"):
            leaving = leaving or time.time()
            if time.time() > leaving + 20:        # saved long ago and still there: run.sh ends it
                return
        if app:
            try:
                os.kill(app, 0)
            except OSError:
                return
        pygame.time.wait(8 if (roll.s and roll.s.get("clock")) or (song.s and song.s.get("clock")) else 30)      # (playheads moving: looked at more often)

if __name__ == "__main__":
    main()
