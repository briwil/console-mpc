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
