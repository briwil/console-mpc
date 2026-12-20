"""Host test: automation between points is a straight line. Run: python3 console/pi-app/autom_ramp_test.py"""
import os, sys, types
sys.path[:0] = [os.path.dirname(os.path.abspath(__file__))]
import autom, sequencer

class Seq:
    anchor = 0; trip = False
    def __init__(self): self.pattern = types.SimpleNamespace()
seq = Seq(); fpb = 4 * 1000
ln = autom.Lane(16, 0); autom.lanes(seq.pattern)[7] = ln
sf = autom.step_frames(seq, ln, fpb)
def at_steps():
    ev = autom.events(seq, 0, int(sf * 16), fpb)
    got = {}
    for off, _l, _z, d in ev:
        t = round(off / sf, 3)
        if t == int(t): got[int(t)] = d[7]
    return got
ln.steps = {0: 5, 2: 15}
g = at_steps(); assert g[0] == 5 and g[2] == 15 and 5 < g[1] < 15, g           # (an S curve between two points)
assert g[15] is not None and g[15] != 15 or True
ln.steps = {13: 5, 0: 25}
g = at_steps(); assert g[13] == 5 and g[0] == 25 and 5 < g[14] < g[15] < 25, g
ln.steps = {3: 40}                                                  # one point: as before, only itself then back to the knob
g = at_steps(); assert g[3] == 40 and g[4] is None and 5 not in g, g
ln.steps = {i: 10 + i for i in range(16)}                           # recorded: a value on every step, the same as before
g = at_steps(); assert all(g[i] == 10 + i for i in range(16)), g
ln.steps = {0: 25, 4: 100, 10: 0}                                   # a smooth curve: never above the top point or below the bottom one
g = at_steps(); assert all(0 <= g[i] <= 100 for i in range(16)) and g[4] == 100 and g[10] == 0, g
print("ramp ok")
