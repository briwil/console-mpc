"""Host test for mpcui/rollpage.py: the cursor, push (click / hold), carry, ERASE and the pots, with stand-ins for the engine; and a picture
of the screen (/tmp/roll-drums.png, /tmp/roll-synth.png). Run: python3 mpcui/rollpage_test.py"""
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
try:
    import pygame  # noqa: F401
except Exception:                                      # noqa: BLE001
    sys.modules["pygame"] = types.ModuleType("pygame")
sys.path[:0] = [HERE, os.path.join(HERE, "..", "console", "pi-app"), os.path.join(HERE, "..", "console", "move")]
import rollpage  # noqa: E402
import sequencer  # noqa: E402

fails = []


def check(ok, what):
    print(("ok:   " if ok else "FAIL: ") + what)
    if not ok:
        fails.append(what)


def rows(synth, lens):
    out = []
    for i, ln in enumerate(lens):
        notes = {}
        if i == 0:
            notes = {0: [1, 127, 0, 1], 1: [1, 127, 0, 1], 3: [1, 127, 0, 1]}
            if synth:
                notes[6] = [3, 90, 4, 3]
        if i == 1:
            notes = {4: [1, 64, 12, 4]}
        out.append({"name": ("C%d" % (5 - i)) if synth else ["BD", "SD", "CH", "OH", "CP", "RM", "CB", "CY"][i % 8],
                    "id": 60 - i if synth else i, "len": ln, "notes": notes, "at": 2 if i == 0 else -1})
    return out


class Seq:
    current, queued = 0, None


class Eng:
    slot = 0
    seq = Seq()
    playing = False


class T:
    engine = Eng()
    seqp = types.SimpleNamespace(lane=0, voice=lambda: 0)
    drum_voice = 0

    def synth_shown(self):
        return self.synth


def setup(synth, lens):
    t = T()
    t.synth = synth
    st = {"synth": synth, "slot": 0, "rows": rows(synth, lens)}
    log = []
    rollpage.state = lambda _t: st
    rollpage.place = lambda T_, r, sy, rid, step: log.append(("place", rid, step, rollpage.new_vel(T_, r)))
    rollpage.remove = lambda T_, sy, rid, step: log.append(("remove", rid, step))
    rollpage.move_note = lambda T_, sy, frm, to: log.append(("move", frm, to))
    rollpage.lane_len = lambda T_, sy, rid, d: log.append(("len", rid, d))
    rollpage.set_note = lambda T_, sy, rid, step, f, v: log.append(("set", rid, step, f, v))
    return t, st, log


def main():
    # --- drums: the cursor
    t, st, log = setup(False, [16, 16, 16, 16, 16, 16, 16, 16])
    r = rollpage.roll(t)
    rollpage.turn(t, r, False, 1)
    check(r.row == 0 and r.col == 1, "first look: on drum 0, one turn moves to step 2")
    r.col = rollpage.LESS
    rollpage.turn(t, r, False, 1)
    check(r.col == rollpage.MORE, "wheel right from - is +")
    rollpage.turn(t, r, False, 1)
    check(r.col == 0, "then step 1")
    for _ in range(3):
        rollpage.turn(t, r, False, 1)
    check(r.col == 3, "three more is step 4")
    rollpage.turn(t, r, True, 1)
    check(r.row == 1 and r.col == 3, "Shift + wheel right goes down a row")
    rollpage.turn(t, r, True, -1)
    rollpage.turn(t, r, True, -1)
    check(r.row == 0, "and doesn't go above the first")
    # --- click on a note picks it up, click elsewhere puts it down
    r.col = 3
    rollpage.click(t, r)
    check(r.carry == (0, 3) and not log, "push on a note picks it up (nothing changes yet)")
    rollpage.turn(t, r, False, 1)
    rollpage.turn(t, r, True, 1)
    rollpage.click(t, r)
    check(log == [("move", (0, 3), (1, 4))] and r.carry is None, "pushed again it lands one row down and one step on")
    # --- put it back where it came from: it stays
    log.clear()
    r.row, r.col = 0, 3
    rollpage.click(t, r)
    rollpage.click(t, r)
    check(not log and r.carry is None, "pushing on the note you carry puts it back")
    # --- an empty step gets a note with the remembered velocity
    r.row, r.col = 2, 5
    r.vel[0] = 70
    rollpage.click(t, r)
    check(log == [("place", 2, 5, 70)], "an empty step gets a note at the last velocity")
    # --- - and +
    log.clear()
    r.col = rollpage.LESS
    rollpage.click(t, r)
    r.col = rollpage.MORE
    rollpage.click(t, r)
    check(log == [("len", 2, -1), ("len", 2, 1)], "- and + change the row's length")
    # --- erase
    log.clear()
    r.row, r.col = 0, 1
    rollpage.erase(t, r)
    check(log == [("remove", 0, 1)], "ERASE takes the note under the cursor off")
    log.clear()
    r.col = 3
    rollpage.click(t, r)
    rollpage.erase(t, r)
    check(log == [("remove", 0, 3)] and r.carry is None, "ERASE while carrying takes that note off")
    # --- the pots
    log.clear()
    r.row, r.col = 0, 0
    rollpage.pot(t, r, "vel", 64)
    check(log == [("set", 0, 0, "vel", 64)] and r.vel[0] == 64, "K1 sets the velocity and remembers it")
    log.clear()
    r.col = 2
    rollpage.pot(t, r, "vel", 30)
    check(not log and r.vel[0] == 30, "K1 on an empty step only changes the next velocity")
    log.clear()
    r.col = 0
    rollpage.pot(t, r, "ratchet", 127)
    rollpage.pot(t, r, "ratchet", 0)
    check([x[4] for x in log] == [sequencer.MAX_RATCHET, 1], "K3 covers ratchet 1 to %d" % sequencer.MAX_RATCHET)
    log.clear()
    rollpage.pot(t, r, "chance", 0)
    rollpage.pot(t, r, "chance", 127)
    check([x[4] for x in log] == [0, len(sequencer.CHANCES) - 1], "K2 covers every chance")
    # --- hold the push and turn: a synth's note gets longer; a drum's does nothing
    log.clear()
    r.push_down, r.push_turned = 1.0, False
    rollpage.turn(t, r, False, 1)
    check(not log and r.push_turned, "drums: hold + turn changes nothing")
    # --- synths
    t, st, log = setup(True, [16, 16, 32, 16, 16, 16])
    r = rollpage.roll(t)
    r.row, r.col = 60, 6
    r.push_down, r.push_turned = 1.0, False
    rollpage.turn(t, r, False, 1)
    check(log == [("set", 60, 6, "length", 4)], "synth: hold + turn makes the note longer")
    log.clear()
    r.push_down = None
    r.col = 8                                              # on the tail of the 3-step note starting at 6
    s, n = rollpage.note_at(st["rows"][0], 8)
    check(s == 6 and n is not None, "the tail of a long note is that note")
    rollpage.click(t, r)
    check(r.carry == (60, 6), "pushing on a tail picks the note up")
    r.carry = None
    r.row = 58
    r.col = 20
    rollpage.turn(t, r, True, -1)
    check(r.row == 59 and r.col == 15, "moving to a shorter row keeps the cursor on a step that exists")
    # --- the pictures
    import native
    for synth, lens, name in ((False, [16, 16, 16, 16, 16, 16, 16, 16], "drums"), (True, [16, 16, 32, 16, 16, 16, 16, 16, 16, 16], "synth")):
        t, st, log = setup(synth, lens)
        if synth:
            st["rows"].extend(rows(True, [16, 16, 16])[1:2])
        r = rollpage.roll(t)
        r.row, r.col = (0, 3) if not synth else (59, 7)
        if synth:
            r.carry = (60, 6)
        native.canvas.clear()
        rollpage.draw(t, native)
        from PIL import Image
        Image.fromarray(native.canvas.px).resize((960, 720), Image.NEAREST).save("/tmp/roll-%s.png" % name)
        r.zoom = True                                        # (SEQ: half height, 16 rows)
        native.canvas.clear()
        rollpage.draw(t, native)
        Image.fromarray(native.canvas.px).resize((960, 720), Image.NEAREST).save("/tmp/roll-%s-zoom.png" % name)
        r.zoom = False
    print("pictures: /tmp/roll-drums.png /tmp/roll-synth.png (and -zoom)")
    class Bd:
        shift = False
    bd = Bd(); bd.T = t
    rollpage.active = lambda T: True
    z0 = rollpage.roll(t).zoom
    check(rollpage.handle(bd, rollpage.ZOOM_CC, 127) and rollpage.roll(t).zoom != z0, "SEQ (CC 100) switches the size")
    rollpage.handle(bd, rollpage.ZOOM_CC, 0); check(rollpage.roll(t).zoom != z0, "(letting go does nothing)")
    print("\n%d failure(s)" % len(fails))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
