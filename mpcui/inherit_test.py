"""Host test: swapping the instrument in a slot keeps its notes (audio.inherit_patterns). Run: python3 mpcui/inherit_test.py"""
import os, sys, types
R = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path[:0] = [R + "/console/pi-app", R + "/console/move"]
import sequencer, notes
try:
    import audio
except Exception as ex:
    print("audio import failed:", ex); sys.exit(1)
a, b = sequencer.Sequencer(), sequencer.Sequencer()
a.toggle(1, 4); a.step(1, 4).vel = 77; a.step(1, 4).locks = {"x": 1}
assert audio.inherit_patterns(a, b) and b.step(1, 4).on and b.step(1, 4).vel == 77 and not b.step(1, 4).locks
assert a.step(1, 4).on, "the old one keeps its own"
c = sequencer.Sequencer(); c.toggle(0, 0)
assert not audio.inherit_patterns(a, c) and not c.step(1, 4).on, "an instrument with notes of its own keeps them"
assert not audio.inherit_patterns(sequencer.Sequencer(), sequencer.Sequencer()), "nothing to take"
n1, n2 = notes.NoteSequencer(), notes.NoteSequencer()
n1.toggle(3, 60); n1.note(3, 60).length = 4; n1.note(3, 60).vel = 90
assert audio.inherit_patterns(n1, n2) and n2.note(3, 60).length == 4 and n2.note(3, 60).vel == 90
assert not audio.inherit_patterns(a, notes.NoteSequencer()), "a drum machine's notes don't go to a synth"
print("inherit ok")
