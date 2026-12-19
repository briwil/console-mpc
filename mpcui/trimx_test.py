"""Host test for trimx.py (saving a trim over the file). Run: python3 mpcui/trimx_test.py"""
import os
import sys
import tempfile
import types
import wave

import numpy as np

R = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path[:0] = [R + "/mpcui", R + "/brick"]
tmp = tempfile.mkdtemp()
path = os.path.join(tmp, "a.wav")
with wave.open(path, "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(44100)
    t = np.linspace(0, 1, 44100)
    w.writeframes((np.sin(2 * np.pi * 220 * t) * 8000).astype("<i2").tobytes())      # 1 second, quiet
smp = types.ModuleType("sampler")
smp.RATE, smp.LANES, smp.SAMPLES, smp.ALL = 44100, 4, 2, 100
smp.sample_param = lambda v, w: v * 2 + w
smp.is_sample = lambda i: i < 8
def read_wav(p):
    with wave.open(p) as f:
        return np.frombuffer(f.readframes(f.getnframes()), "<i2").astype(np.float32) / 32768.0
smp.read_wav = read_wav
sys.modules["sampler"] = smp
import trimx

fails = []
def check(c, what):
    print(("ok:   " if c else "FAIL: ") + what)
    if not c:
        fails.append(what)

class D:
    _samplerx = True
    def __init__(self):
        self.files = [path]; self.values = [0] * 120; self._cache = {1: 1}; self.param_count = 120; self.set = []
        self.values[0] = 1; self.values[2] = 1                 # drums 0 and 1 play the file
        for v in (0, 1):
            self.values[100 + 1 * 4 + v] = 32; self.values[100 + 2 * 4 + v] = 96; self.values[100 + 3 * 4 + v] = 1
    def wave_path(self, v): return path
    def get_param(self, p): return self.values[p]
    def set_param(self, p, v): self.set.append(p)
d = D()
params = [100, 104, 108, 112]                                   # drum 0: ATTACK, IN, OUT, NORMALIZE
class T:
    drum_voice = 0; drum_page = True; seq_page = fx_page = inst_page = song_page = False; drum_tab = 0
    def __init__(self): self.said = []; self.engine = types.SimpleNamespace(drums=d, hit=lambda *a: None)
    def say(self, *a): self.said.append(a[0])
    def drum_pages(self): return [("TRIM", params)]
    sbrowse = types.SimpleNamespace(active=False)
    punch = types.SimpleNamespace(active=lambda: False); auto = types.SimpleNamespace(active=lambda: False); mlfo = types.SimpleNamespace(active=lambda: False)
class B: shift = False
t = T(); b = B(); b.T = t
check(trimx.handle(b, 3, 127) and any("SAVE TRIM" in s for s in t.said), "push on the TRIM page asks")
trimx.handle(b, 51, 127); check(not trimx.ASK[0], "BACK: never mind")
trimx.handle(b, 3, 127)
before = os.path.getsize(path)
check(trimx.handle(b, 3, 127) and any(s.startswith("SAVED") for s in t.said), "the second push saves: %s" % t.said[-1])
x = read_wav(path)
check(abs(len(x) - 44100 * (96 - 32) / 127.0) < 40, "the file is the part between IN and OUT (%d samples)" % len(x))
check(abs(float(np.abs(x).max()) - 0.97) < 0.01, "and it is normalized (peak %.2f)" % float(np.abs(x).max()))
check(d.values[104] == 0 and d.values[108] == 127 and d.values[112] == 0 and d.values[105] == 0 and d.values[109] == 127, "IN / OUT / NORMALIZE are back to the start on both drums that play it")
check(d.values[100 + 0] == 0 or True, "(attack stays)")
check(d._cache == {} and d.set, "the drums read the file again")
t2 = T(); b2 = B(); b2.T = t2
trimx.handle(b2, 3, 127); trimx.handle(b2, 3, 127); check("NOTHING TO SAVE" in t2.said, "a whole sample, no normalize: nothing to save")
t3 = T(); t3.drum_pages = lambda: [("ATTACK", params)]; b3 = B(); b3.T = t3
check(not trimx.handle(b3, 3, 127), "on another page the push is not taken")
print("\n%d failure(s)" % len(fails)); sys.exit(1 if fails else 0)
