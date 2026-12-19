"""Host test for envx.py. Run: python3 mpcui/envx_test.py"""
import os
import sys
import types

R = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path[:0] = [R + "/mpcui", R + "/brick"]
import numpy as np
import envx

fails = []
def check(c, what):
    print(("ok:   " if c else "FAIL: ") + what)
    if not c:
        fails.append(what)

LABELS = {0: "WAVE", 1: "CUTOFF", 2: "ATTACK", 3: "DECAY", 4: "SUSTAIN", 5: "RELEASE", 6: "FILTER DECAY", 7: "LEVEL", 8: "PITCH DECAY"}
class D:
    voices = 1
    id = "x"
    def pages(self, voice): return [("OSC", [0, 1, 2, 3]), ("ENV", [4, 5, 6, 7, 8])]
    def label(self, p): return LABELS[p]
    def fraction(self, p): return {2: 0.2, 3: 0.5, 4: 0.6, 5: 0.4}.get(p, 0.5)
    def value_text(self, p): return "1"
class T:
    drum_voice = 0
    def __init__(self, d): self.engine = types.SimpleNamespace(drums=d)
    def drum_pages(self): return self.engine.drums.pages(self.drum_voice)
envx.install(T)
t = T(D())
pages = t.drum_pages()
check([n for n, _p in pages] == ["OSC", "ENV", "ENVELOPE"], "ENVELOPE is last: %s" % [n for n, _p in pages])
check(pages[-1][1] == [2, 3, 4, 5], "A D S R in order on it: %s" % pages[-1][1])
check(2 not in pages[0][1] and 3 not in pages[0][1] and 4 not in pages[1][1] and 5 not in pages[1][1], "and they have left the other pages")
check(6 in pages[1][1] and 8 in pages[1][1], "filter and pitch decay stay")
class Plain(D):
    def pages(self, voice): return [("OSC", [0, 1])]
check([n for n, _p in T(Plain()).drum_pages()] == ["OSC"], "no envelope settings: no page")
class Catch(D):
    pad_view = True
check(not any(n == "ENVELOPE" for n, _p in T(Catch()).drum_pages()), "CATCH keeps its own pages")
items = envx.labels(t.engine.drums, [2, 3, 4, 5], [("ATTACK", "1", 1.0), ("DEC", "1", 1.0), ("SUSTAIN", "1", 1.0), ("AREL", "1", 1.0)])
check([i[0] for i in items] == ["ATTACK", "DECAY", "SUSTAIN", "RELEASE"], "the same words on every instrument: %s" % [i[0] for i in items])
c = types.SimpleNamespace(px=np.zeros((240, 320, 3), dtype=np.uint8))
envx.shape(t.engine.drums, 0, [2, 3, 4, 5])(c)
check(c.px.any(), "the shape draws something")
try:
    from PIL import Image
    Image.fromarray(c.px).resize((960, 720), Image.NEAREST).save("/tmp/env-shape.png")
except Exception:
    pass
print("\n%d failure(s)" % len(fails)); sys.exit(1 if fails else 0)
