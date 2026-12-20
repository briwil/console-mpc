"""Host test: the Sample's automation page puts a new point on the line and shows the steps between points.
Run: PYTHONPATH=mpcui:console/pi-app:console/move python3 mpcui/autoramp_test.py"""
import types, sys
try: import pygame
except Exception: sys.modules["pygame"] = types.ModuleType("pygame")
import sequencer, autom, moveauto

class Drums:
    lanes = 8
    def fraction(self, p, v): return v / 127.0
    def get_param(self, p): return 50
class Eng:
    def __init__(self): self.seq = sequencer.Sequencer(); self.drums = Drums()
    def seq_changed(self): pass
T = types.SimpleNamespace(engine=Eng(), seqp=types.SimpleNamespace(lane=0), seq_page=True, fx_page=False)
T.synth_shown = lambda: False
a = moveauto.Auto(T); key = ("rec", 7)
ln = autom.Lane(16, 0); autom.lanes(T.engine.seq.pattern)[7] = ln
ln.steps = {0: 10, 4: 50}
b = a.between(key); assert set(b) == set(range(1, 16)) - {4} and 10 / 127.0 < b[2] < 50 / 127.0, b          # (and round the loop: 5-15 go down to step 1)
a.add(2, key); assert ln.steps[2] == round(autom.ramp({0: 10, 4: 50}, 16)[2]), ln.steps       # on the curve: nothing changes
a.add(8, key); assert 10 < ln.steps[8] < 50, ln.steps               # between 4 (50) and step 1 round the loop (10)
print("sample page ok")
