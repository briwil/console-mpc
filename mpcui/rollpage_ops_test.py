"""Host test for the roll's edits against Console's real sequencers (drums and synths). Run: python3 mpcui/rollpage_ops_test.py"""
import os
import sys
import types
for n in ("pygame",):
    try: __import__(n)
    except Exception: sys.modules[n] = types.ModuleType(n)
R = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path[:0] = [R + "/mpcui", R + "/console/pi-app", R + "/console/move"]
import sequencer, notes, rollpage

class Eng:
    slot = 0; playing = False
    def __init__(self, seq): self.seq = seq; self.log = []
    def seq_changed(self): self.log.append("changed")
    def audition(self, lane, v): self.log.append(("aud", lane, v))
    def note_on(self, n, v): self.log.append(("on", n, v))
    def note_off(self, n): pass
class T: pass

# drums: the real Sequencer needs lanes; see how it makes them
seq = sequencer.Sequencer()
e = Eng(seq); t = T(); t.engine = e
r = rollpage.Roll(); r.vel[0] = 80
rollpage.place(t, r, False, 2, 5)
st = seq.step(2, 5)
assert st.on and st.vel == 80, (st.on, st.vel)
rollpage.set_note(t, False, 2, 5, "vel", 55); assert seq.step(2, 5).vel == 55
rollpage.set_note(t, False, 2, 5, "chance", 3); assert seq.step(2, 5).chance == 3
rollpage.set_note(t, False, 2, 5, "ratchet", 4); assert seq.step(2, 5).ratchet == 4
rollpage.move_note(t, False, (2, 5), (3, 7))
assert not seq.step(2, 5).on and seq.step(3, 7).on and seq.step(3, 7).vel == 55 and seq.step(3, 7).ratchet == 4
before = seq.lane(3).length
rollpage.lane_len(t, False, 3, -1); assert seq.lane(3).length == before - 1
rollpage.lane_len(t, False, 3, +1); assert seq.lane(3).length == before
rollpage.remove(t, False, 3, 7); assert not seq.step(3, 7).on
assert seq.undo() is not None and seq.step(3, 7).on, "undo brings the removed note back"
print("drum ops ok")

# synth
ns = notes.NoteSequencer(); e2 = Eng(ns); t2 = T(); t2.engine = e2; r2 = rollpage.Roll(); r2.vel[0] = 90
rollpage.place(t2, r2, True, 60, 4)
n = ns.note(4, 60); assert n is not None and n.vel == 90
rollpage.set_note(t2, True, 60, 4, "length", 3); assert ns.note(4, 60).length == 3
rollpage.set_note(t2, True, 60, 4, "vel", 40); assert ns.note(4, 60).vel == 40
rollpage.move_note(t2, True, (60, 4), (62, 8)); assert ns.note(4, 60) is None and ns.note(8, 62).length == 3
before = ns.pattern.lane_length(62)
rollpage.lane_len(t2, True, 62, -2); assert ns.pattern.lane_length(62) == before - 2
rollpage.remove(t2, True, 62, 8); assert ns.note(8, 62) is None
print("synth ops ok")

# ---- the pads (a synth on the real NoteSequencer)
class Msyn:
    def pad_note(self, p): return 60 + p
class Board:
    shift = False
rollpage.active = lambda T: True
rollpage.state_orig = rollpage.state
ns = notes.NoteSequencer(); e3 = Eng(ns); e3.slot = 0; e3.drums = None
t3 = T(); t3.engine = e3; t3.msyn = Msyn(); t3.synth_shown = lambda: True
b = Board(); b.T = t3
r3 = rollpage.roll(t3); r3.col = 4
ns.root = 0
rollpage.pad(b, 2, 100)                                      # an empty pad: the note goes down at the cursor's step
assert ns.note(4, 62) is not None and r3.row == 62, "pad lays a note"
rollpage.turn(t3, r3, False, 1); rollpage.turn(t3, r3, False, 1)   # held + wheel: longer
assert ns.note(4, 62).length == 3, ns.note(4, 62).length
rollpage.pad(b, 2, 0); assert ns.note(4, 62) is not None, "letting go of a new note keeps it"
rollpage.pad(b, 2, 100); rollpage.pad(b, 2, 0)               # a tap on the note
assert ns.note(4, 62) is None, "a tap on a note takes it off"
rollpage.pad(b, 2, 100); rollpage.pad(b, 2, 0); assert ns.note(4, 62) is not None
rollpage.pad(b, 2, 100); rollpage.turn(t3, r3, False, 1); rollpage.pad(b, 2, 0)   # hold an existing note and stretch it
assert ns.note(4, 62) is not None and ns.note(4, 62).length == 2, "stretching an old note keeps it"
lights = rollpage.pad_lights(t3, [20] * 32)
assert lights[2] == 127 and lights[3] != 127, "the pad with a note at the cursor is lit"
r3.col = 9; assert rollpage.pad_lights(t3, [20] * 32)[2] != 127
print("pads ok")

# ---- the fader
r3.row = 72; r3.fader = None
rollpage.fader(t3, r3, False, 10)                            # (the first position only is noted)
rollpage.fader(t3, r3, False, 26); assert r3.row > 72, "fader up: the cursor goes up (a higher note)"
top = r3.row; rollpage.fader(t3, r3, False, 0); assert r3.row == top, "fader down: nothing"
rollpage.fader(t3, r3, True, 16); assert r3.row == top, "shift, fader up: nothing"
rollpage.fader(t3, r3, True, 0); assert r3.row < top, "shift, fader down: the cursor goes down (a lower note)"
print("fader ok")

# ---- Shift + MINUS / PLUS = the pads' octave
t3.say = lambda *a: None; t3.octave = 0
b.shift = True
assert rollpage.octave(b, 104, 127) and t3.octave == 1 and rollpage.octave(b, 56, 127) and rollpage.octave(b, 56, 127) and t3.octave == -1
rollpage.octave(b, 56, 0); assert t3.octave == -1, "let go: nothing"
print("octave ok")

# ---- Shift + push on a - or +: every row nobody changed by hand, 16 steps
seqd = sequencer.Sequencer(); ed = Eng(seqd); ed.slot = 0
td = T(); td.engine = ed; td.synth_shown = lambda: False
def rows_of(q): return {"rows": [{"id": i, "len": q.lane(i).length} for i in range(8)]}
td.engine.drums = types.SimpleNamespace(lanes=8)
rollpage.lane_len(td, False, 2, 4)                                  # lane 2: by hand, now 20 steps
seqd.change_lane(5, "length", -10)                                  # (a lane 6 steps shorter, but not touched through the roll)
base = {i: seqd.lane(i).length for i in range(8)}
rollpage.group_len(td, False, rows_of(seqd), 0, 16)
now = {i: seqd.lane(i).length for i in range(8)}
assert now[2] == base[2] and now[0] == base[0] + 16 and now[1] == base[1] + 16, (base, now)
rollpage.group_len(td, False, rows_of(seqd), 0, -16)
assert {i: seqd.lane(i).length for i in range(8)} == base, "and back"
# a lane that has the same length as another one by hand is not pulled along
seqd.change_lane(6, "length", 4)                                    # lane 6 = 20 by hand, same as lane 2 -- both stay out
nsd = notes.NoteSequencer(); en = Eng(nsd); en.slot = 0
tn = T(); tn.engine = en; tn.synth_shown = lambda: True
nsd.change_lane_length(62, 8)                                        # pitch 62 has its own length
b0 = nsd.pattern.length
rollpage.group_len(tn, True, {"rows": []}, 62, 16)
assert nsd.pattern.length == b0 + 16 and nsd.pattern.lane_length(62) == b0 + 8, "a synth: the pattern's length; the row with its own stays"
print("group length ok")
