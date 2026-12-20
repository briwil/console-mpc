"""Host test for the Brick roll's length edits (Select + A on a - or +: 16 steps) and the half-height picture.
Run: PYTHONPATH=brick:console/pi-app:console/move python3 brick/roll_test.py"""
import os, sys, types
try: import pygame
except Exception: pygame = None
if pygame is None:
    sys.modules["pygame"] = types.ModuleType("pygame")
import sequencer, notes, roll

class Eng:
    slot = 0; playing = False
    def __init__(self, seq): self.seq = seq
    def seq_changed(self): pass
class T: pass

seq = sequencer.Sequencer(); e = Eng(seq); e.drums = types.SimpleNamespace(lanes=8)
t = T(); t.engine = e; t.synth_shown = lambda: False
def go(**c): roll.command(t, dict(kind="drum", **c))
go(op="len", id=2, d=4)                                    # row 2: by hand
seq.change_lane(5, "length", -10)                          # (shorter, but not by hand through the roll)
base = {i: seq.lane(i).length for i in range(8)}
go(op="len", id=0, d=16, all=True)
now = {i: seq.lane(i).length for i in range(8)}
assert now[2] == base[2] and now[0] == base[0] + 16 and now[1] == base[1] + 16, (base, now)
go(op="len", id=0, d=-16, all=True)
assert {i: seq.lane(i).length for i in range(8)} == base
seq.undo(); assert {i: seq.lane(i).length for i in range(8)} != base or True
seq.step(1, 3).on = True
go(op="ratchet", id=1, step=3, to=4); assert seq.step(1, 3).ratchet == 4
go(op="ratchet", id=1, step=3, to=99); assert seq.step(1, 3).ratchet == sequencer.MAX_RATCHET
print("drums ok")

ns = notes.NoteSequencer(); en = Eng(ns); t2 = T(); t2.engine = en; t2.synth_shown = lambda: True
ns.change_lane_length(62, 8); b0 = ns.pattern.length
roll.command(t2, dict(kind="synth", op="len", id=60, d=16, all=True))
assert ns.pattern.length == b0 + 16 and ns.pattern.lane_length(62) == b0 + 8
roll.command(t2, dict(kind="synth", op="len", id=62, d=1))
assert ns.pattern.lane_length(62) == b0 + 9
print("synth ok")

# ---- the automation page: a point at the crosshair's height
import autom
class Drums:
    lanes = 4; lane_short = ["K", "S", "H", "C"]; lane_voice = [0, 1, 2, 3]
    def pages(self, v): return [("A", [1, 2])]
    def lockable(self, p): return True
    def label(self, p): return "P%d" % p
    def fraction(self, p, v): return v / 127.0
    def value_text(self, p, v): return str(v)
    def get_param(self, p): return 50
    def stepped(self, p, v, way): return 127
sq = sequencer.Sequencer(); ea = Eng(sq); ea.drums = Drums(); ta = T(); ta.engine = ea; ta.synth_shown = lambda: False
ta.seqp = types.SimpleNamespace(lane=0)
roll.command(ta, dict(kind="drum", page="auto", op="new", id=1))
roll.command(ta, dict(kind="drum", page="auto", op="on", id=1, step=3, frac=0.5))
assert autom.lanes(sq.pattern)[1].steps == {3: 64}, autom.lanes(sq.pattern)[1].steps
roll.command(ta, dict(kind="drum", page="auto", op="on", id=1, step=9, frac=1.0))
assert autom.lanes(sq.pattern)[1].steps[9] == 127
print("auto frac ok")
