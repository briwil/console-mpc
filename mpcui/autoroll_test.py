"""Host test for mpcui/autoroll.py (the automation page as a roll) against the real sequencer, with stand-ins for the engine; and a picture
(/tmp/autoroll.png, /tmp/autoroll-list.png). Run: PYTHONPATH=mpcui:console/pi-app:console/move python3 mpcui/autoroll_test.py"""
import sys, types
try: import pygame  # noqa: F401
except Exception: sys.modules["pygame"] = types.ModuleType("pygame")
import sequencer, autom, autoroll

fails = []
def check(ok, what):
    print(("ok:   " if ok else "FAIL: ") + what)
    if not ok: fails.append(what)

class Drums:
    lanes = 4; lane_short = ["KICK", "SNR", "HAT", "CLP"]; lane_voice = [0, 1, 2, 3]
    names = {1: "CUTOFF", 2: "RESONANCE", 3: "DECAY", 4: "TUNE"}
    def pages(self, voice): return [("A", [1, 2]), ("B", [3, 4])]
    def lockable(self, p): return True
    def label(self, p): return self.names[p]
    def fraction(self, p, v): return v / 127.0
    def value_text(self, p, v): return "%d%%" % round(v * 100 / 127)
    def get_param(self, p): return 64
    def stepped(self, p, v, way): return 127
class Eng:
    slot = 0; playing = False
    def __init__(self): self.seq = sequencer.Sequencer(); self.drums = Drums()
    def seq_changed(self): pass
T = types.SimpleNamespace(engine=Eng(), seqp=types.SimpleNamespace(lane=0))
T.synth_shown = lambda: False
import moveauto
T.auto = moveauto.Auto(T)
v = autoroll.view(T)
seq = T.engine.seq
lanes = lambda: autom.lanes(seq.pattern)

# the name box: the list, then a setting
st = autoroll.state(T); check(st["rows"] == [] and len(st["choices"]) == 4 and not any(ch[2] for ch in st["choices"]), "no settings yet; four in the list")
autoroll.click(T, v, False); check(v.pick == 0, "push on the name box opens the list")
autoroll.turn(T, v, False, 1); autoroll.turn(T, v, False, 1); check(v.pick == 2, "the wheel picks")
autoroll.click(T, v, False); st = autoroll.state(T)
check(v.pick is None and [r["id"] for r in st["rows"]] == [3] and v.row == 0 and v.col == 0, "push picks it: its graph, the cursor on step 1")
check(st["rows"][0]["len"] == 16 and any(ch[2] for ch in st["choices"]), "its own length (16); the list marks it")
# points on steps
v.col = 0; autoroll.click(T, v, False); check(lanes()[3].steps == {0: 64}, "a point on step 1 at the crosshair's height (halfway)")
v.col = 4; autoroll.pot(T, v, 127); check(4 not in lanes()[3].steps and v.level == 1.0, "K1 with no point: only the crosshair's height")
autoroll.click(T, v, False); check(lanes()[3].steps[4] == 127, "push puts the point there")
autoroll.pot(T, v, 0); check(lanes()[3].steps[4] == 0, "K1 on a point sets its value")
v.col = 2; autoroll.pot(T, v, 100); autoroll.click(T, v, False); check(lanes()[3].steps[2] == 99, "a point at the height K1 showed (snapped to one of 32)")
autoroll.click(T, v, False); check(2 not in lanes()[3].steps, "push on a point takes it off")
st = autoroll.state(T); b = st["rows"][0]["between"]
check(set(b) >= {1, 2, 3, 5, 15} and 0 not in b and 4 not in b, "the steps between the points (and round the loop) are on the line")
autoroll.turn(T, v, False, 1)
check(v.col == 3 and abs(v.level - b[3]) < 1e-6, "the crosshair is on the line at a step between points")
# left of step 1: the - and +, then the name box
v.col = 0; autoroll.turn(T, v, False, -1); check(v.col == autoroll.MORE, "left of step 1: the +")
autoroll.turn(T, v, False, -1); check(v.col == autoroll.LESS, "then the -")
autoroll.turn(T, v, False, -1); check(v.col == autoroll.BOX, "then the name box")
autoroll.turn(T, v, False, -1); check(v.col == autoroll.BOX, "and no further")
v.col = autoroll.MORE; autoroll.click(T, v, False); check(lanes()[3].length == 17, "+ makes the setting longer")
v.col = autoroll.LESS; autoroll.click(T, v, False); check(lanes()[3].length == 16, "- makes it shorter")
v.col = 4; autoroll.erase(T, v); check(4 not in lanes()[3].steps, "ERASE takes a point off")
v.col = 6; autoroll.erase(T, v); check(3 in lanes() and v.sure == 3, "ERASE on a step with no point: asks (once)")
autoroll.erase(T, v); check(3 not in lanes(), "twice: the setting goes")
n = seq.undo(); check(n is not None and 3 in lanes(), "undo brings it back")
# picking a setting that is already there shows it (and does not clear it)
autoroll.new_lane(T, 1); lanes()[3].steps = {5: 90}
v.row, v.col = 0, autoroll.BOX; autoroll.click(T, v, False)
st = autoroll.state(T); check(v.pick == [ch[0] for ch in st["choices"]].index(st["rows"][0]["id"]), "the list opens on the setting shown")
v.pick = [ch[0] for ch in st["choices"]].index(3); autoroll.click(T, v, False)
check(lanes()[3].steps == {5: 90} and autoroll.state(T)["rows"][v.row]["id"] == 3, "picking one that is there shows it, kept as it was")
# the picture
import native
from PIL import Image
v.row, v.col = 0, 3
lanes()[1].steps = {0: 20, 4: 100, 8: 60}
native.canvas.clear(); autoroll.draw(T, native)
Image.fromarray(native.canvas.px).resize((960, 720), Image.NEAREST).save("/tmp/autoroll.png")
v.row, v.col = 0, autoroll.BOX; autoroll.click(T, v, False)
native.canvas.clear(); autoroll.draw(T, native)
Image.fromarray(native.canvas.px).resize((960, 720), Image.NEAREST).save("/tmp/autoroll-list.png")
print("%d failure(s)" % len(fails))
