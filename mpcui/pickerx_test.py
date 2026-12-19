"""Host test for pickerx.py. Run: python3 mpcui/pickerx_test.py"""
import os
import sys
import tempfile
import types

R = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path[:0] = [R + "/mpcui", R + "/brick", R + "/console/move", R + "/console/pi-app"]
tmp = tempfile.mkdtemp()
files = []
for name in ("ant.wav", "apple.wav", "bass.wav", "beet.wav", "cow.wav"):
    p = os.path.join(tmp, name)
    open(p, "w").write("x")
    files.append(p)
smp = types.ModuleType("sampler")
smp.sample_dirs = lambda: [tmp]
smp.is_sample = lambda k: k >= 100
smp.list_samples = lambda: sorted(f for root, _d, fs in os.walk(tmp) for f in (os.path.join(root, x) for x in fs))
sys.modules["sampler"] = smp
import pickerx
import samplebrowse

pickerx.install_trash()
fails = []
def check(c, what):
    print(("ok:   " if c else "FAIL: ") + what)
    if not c:
        fails.append(what)

class Drums:
    def __init__(self):
        self.files = smp.list_samples(); self._machines = {"sampler": self}
        self.values = [0] * 100 + [3, 5]; self.single = False
    def set_param(self, k, v): self.values[k] = v
    def get_param(self, k): return self.values[k]
class Eng:
    def __init__(self): self.drums = Drums(); self.seqs = {}; self.project_dir = tmp
class T: pass
t = T(); t.engine = Eng(); said = []; t.say = lambda *a: said.append(a)
sb = samplebrowse.SampleBrowser(t); t.sbrowse = sb
sb.drums = t.engine.drums; sb._build(sb.drums.files); sb.folder = sb.root; sb._list(); sb.stage = "files"; sb.active = True
sb._preview = lambda: None
class Board: shift = False
b = Board(); b.T = t

check([e[0] for e in sb.entries] == ["ANT", "APPLE", "BASS", "BEET", "COW"], "the list is the files")
sb.pick = 0; pickerx.letter(sb, 1); check(sb.entries[sb.pick][0] == "BASS", "letter on: A to B")
pickerx.letter(sb, 1); check(sb.entries[sb.pick][0] == "COW", "letter on: B to C")
pickerx.letter(sb, -1); check(sb.entries[sb.pick][0] == "BASS", "letter back: to the start of B")
b.shift = True
check(pickerx.handle(b, 14, 1) and sb.entries[sb.pick][0] == "COW", "Shift + wheel is the letter jump")
b.shift = False
sb.pick = 2                                                             # BASS
check(pickerx.handle(b, 119, 127) and pickerx.ASK[0] == files[2] and said, "ERASE on a sample asks")
check(pickerx.handle(b, 51, 127) and pickerx.ASK[0] is None and os.path.exists(files[2]), "BACK: never mind")
pickerx.handle(b, 119, 127); check(pickerx.handle(b, 3, 127) and not os.path.exists(files[2]), "PUSH: the file is gone from its folder")
check(os.path.exists(os.path.join(tmp, "_deleted", "bass.wav")), "... in _deleted")
check(all("/_deleted/" not in f for f in t.engine.drums.files) and len(t.engine.drums.files) == 4, "... and not in the list")
check(t.engine.drums.values[100] == 0 and t.engine.drums.values[101] == 4, "the deleted one is taken out (3 -> 0), the ones after it are put right (5 -> 4)")
sb.stage = "which"
check(not pickerx.handle(b, 119, 127), "ERASE on the which-sample list is Console's own")
print("\n%d failure(s)" % len(fails)); sys.exit(1 if fails else 0)
