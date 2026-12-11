"""The demo runner, on the MPC Sample: plays the video's scenes (scenes.py) on Console by pressing its controls, while the
screen recorder records. Started from the Mac by tools/demo/run-demo.sh; uses only Python's standard library.

How a press gets in: a line of the panel's own message bytes in hex ("90 0C 7F" = B1 down) is appended to /tmp/console-inject;
the bridge reads it and takes it as if the panel had sent it (bridge/jackshim.c), so it goes through the same mapping and lands
in the recording's controls.txt like a real press: the After Effects rig animates the same way.

How it finds its way: Console writes what it shows to /tmp/console-demo-state.json while /tmp/console-demo exists
(mpcui/demostate.py). The helpers here read it (which page is up, where a list's cursor is) and press until it's right,
instead of pressing blind. When something isn't found, the scene says so in the log and the next scene starts from the
instruments page.

    python3 player.py                 the whole video, recorded
    python3 player.py --upto 6        scenes 1-6, not recorded (for checking a scene)
    python3 player.py --from 6        scenes 6 on, recorded, from the song as it is
    python3 player.py --dump          print what Console is showing, once
    python3 player.py --no-rec ...    any of these without recording

Each recording's folder gets scenes.txt (when each scene really started, on the recorder's clock) and captions.json;
screenrec-convert.py turns them into captions.jsx for After Effects.
"""
import argparse
import glob
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.modules.setdefault("player", sys.modules[__name__])      # (scenes.py imports "player": the same module, not a second copy)

INJECT = "/tmp/console-inject"
FLAG = "/tmp/console-demo"
STATE = "/tmp/console-demo-state.json"
REC_CTL = "/tmp/console-rec"
LOG = []

# ---------------------------------------------------------------- the panel's messages (docs/MPC-SAMPLE-NOTES.md)
PADNOTES = [37, 36, 42, 82, 40, 38, 46, 44, 48, 47, 45, 43, 49, 55, 51, 53]
BUTTONS = {
    "SHIFT": 0x31, "PLAY": 0x52, "STOP": 0x51, "SEQ RECORD": 0x50, "SAMPLE RECORD": 0x49, "ERASE": 0x09,
    "SAMPLE": 0x06, "SEQ": 0x07, "MUTE": 0x2B, "PAD BANK": 0x23, "PAD FX": 0x01, "KNOB FX": 0x00,
    "TAP TEMPO": 0x35, "B1": 0x0C, "B2": 0x0D, "B3": 0x0E, "16 LEVELS": 0x28, "CHOP": 0x4B,
    "NOTE REPEAT": 0x0B, "PUSH": 0x6F, "PLUS": 0x36, "MINUS": 0x37, "SAMPLE SELECT": 0x24, "LOOP": 0x4A,
}
KNOBS = {"K1": 0x10, "K2": 0x11, "K3": 0x12, "VOLUME": 0x13, "FADER": 0x14}
WHEEL_CC = 0x64
_knob = {k: 64 for k in KNOBS}
_out = None


def log(*a):
    line = "%7.1f  %s" % (time.monotonic() - T0, " ".join(str(x) for x in a))
    print(line, flush=True)
    LOG.append(line)


def send(*b):
    _out.write(" ".join("%02X" % x for x in b) + "\n")
    _out.flush()


def wait(s):
    time.sleep(s)


# ---------------------------------------------------------------- the on-screen text
CAPS = []
_cap = {"until": 0.0, "n": 0, "title": ""}


def say(text):
    """Put a line of text on the video at this moment (the converter makes it a text layer in After Effects). It stays long enough to read
    (about 0.3 s a word and a second over): the next say() waits for that before it shows, and what the runner does meanwhile
    carries on. Write it as someone talking to the viewer; do what it says right after."""
    now = time.monotonic()
    if now < _cap["until"]:
        time.sleep(_cap["until"] - now)
    dwell = max(2.4, 1.0 + 0.3 * len(text.split()))
    CAPS.append({"n": _cap["n"], "title": _cap["title"], "text": text, "t_ns": time.monotonic_ns(), "dwell": round(dwell, 2)})
    _cap["until"] = time.monotonic() + dwell
    log("   > " + text)


def finish_reading():
    now = time.monotonic()
    if now < _cap["until"]:
        time.sleep(_cap["until"] - now)


# ---------------------------------------------------------------- controls
def down(name):
    send(0x90, BUTTONS[name], 0x7F)


def up(name):
    send(0x80, BUTTONS[name], 0x00)


def press(name, n=1, gap=0.25, hold=0.08):
    for _ in range(n):
        down(name)
        wait(hold)
        up(name)
        wait(gap)


def shift(name, n=1, gap=0.25):
    """Shift + a button."""
    down("SHIFT")
    wait(0.06)
    press(name, n, gap=0.15)
    up("SHIFT")
    wait(gap)


class held:
    """with held("SHIFT"): ..."""
    def __init__(self, name):
        self.name = name

    def __enter__(self):
        down(self.name)
        wait(0.06)

    def __exit__(self, *a):
        up(self.name)
        wait(0.1)


def pad(n, vel=100, dur=0.15, gap=0.1, squeeze=True):
    """Pad n (1-16) hit, with a little pressure while it's held (so the AE pressure rig moves)."""
    note = PADNOTES[n - 1]
    send(0x99, note, vel)
    if squeeze and dur >= 0.12:
        steps = 3
        for i in range(steps):
            wait(dur / (steps + 1))
            send(0xA9, note, max(1, min(127, vel - 20 + i * 15)))
        wait(dur / (steps + 1))
    else:
        wait(dur)
    send(0x89, note, 0)
    wait(gap)


def pad_down(n, vel=100):
    send(0x99, PADNOTES[n - 1], vel)


def pad_up(n):
    send(0x89, PADNOTES[n - 1], 0)


def pads(ns, vel=100, dur=0.15, gap=0.1):
    for n in ns:
        pad(n, vel, dur, gap)


def chord(ns, vel=100, dur=0.6):
    for n in ns:
        pad_down(n, vel)
    wait(dur)
    for n in ns:
        pad_up(n)
    wait(0.1)


def wheel(clicks, gap=0.09):
    for _ in range(abs(clicks)):
        send(0xB0, WHEEL_CC, 0x01 if clicks > 0 else 0x7F)
        wait(gap)
    wait(0.1)


def knob(name, value, secs=0.6):
    """Turn a knob to a position (0-127), smoothly, as a hand would."""
    a, b = _knob[name], max(0, min(127, int(value)))
    steps = max(1, abs(b - a) // 3)
    for i in range(1, steps + 1):
        send(0xB0, KNOBS[name], a + (b - a) * i // steps)
        wait(secs / steps)
    _knob[name] = b
    wait(0.1)


def sweep(name, *values, secs=0.6):
    for v in values:
        knob(name, v, secs)


def knob_fx(padn, clicks):
    """KNOB FX on, hold a pad, turn the wheel, let go, KNOB FX off."""
    press("KNOB FX")
    pad_down(padn, 90)
    wait(0.2)
    wheel(clicks, 0.12)
    pad_up(padn)
    wait(0.2)
    press("KNOB FX")


# ---------------------------------------------------------------- what Console shows
_dead = {"said": False}


def state():
    try:
        with open(STATE) as f:
            st = json.load(f)
    except (OSError, ValueError):
        return {}
    if st.get("t") and time.monotonic() - st["t"] > 5.0:         # Console stopped writing it: it has stopped (crashed)
        if not _dead["said"]:
            _dead["said"] = True
            log("  CONSOLE HAS STOPPED (no screen update for 5 s): what follows is pressing into nothing")
        return {}
    return st


def get(path, default=None):
    """state value by a dotted path: get("instp.row")."""
    v = state()
    for k in path.split("."):
        if isinstance(v, dict) and k in v:
            v = v[k]
        else:
            return default
    return v


def until(pred, timeout=3.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            if pred(state()):
                return True
        except Exception:                                        # noqa: BLE001
            pass
        wait(0.1)
    return False


def page():
    return get("page")


class Lost(Exception):
    pass


def need(ok, what):
    if not ok:
        raise Lost(what)


def goto(name, button=None, tries=8):
    """Press B1 / B2 / B3 (the page's stage) until that page is up (each press plays the map cut scene, about a second)."""
    if button is None:
        button = {"INSTRUMENTS": "B1", "SOUND": "B1", "SEQUENCER": "B1", "AUTOMATION": "B1", "PUNCH FX": "B1",
                  "SONG": "B1", "MIXER": "B2", "REVERB": "B2", "DELAY": "B2", "SONG INSERT 1": "B2",
                  "SONG INSERT 2": "B2", "TAPE": "B3"}[name]
    for _ in range(tries):
        close_popups()
        if page() == name:
            return
        was = page()
        press(button, gap=0.1)
        until(lambda s: s.get("page") != was, 2.0)
        wait(1.3)
    need(page() == name, "couldn't get to " + name)


def close_popups():
    """The PADS pop-up (Shift + PAD FX again) and the ARP pop-up (NOTE REPEAT again) shut."""
    if get("pads_popup"):
        shift("PAD FX")
        wait(0.4)
    if get("arp_popup"):
        press("NOTE REPEAT")
        wait(0.4)


def home():
    """The instruments page, with no menu or picker open."""
    for _ in range(10):
        close_popups()
        if get("menu.open") or get("kits.open"):
            press("SAMPLE SELECT")
            wait(0.4)
            continue
        if page() == "INSTRUMENTS" and not get("instp.mode"):
            return
        if get("engine.playing"):
            press("STOP")                                        # (stops it: the next STOP is Back)
            wait(0.5)
            continue
        if get("focus.track") is not None:
            press("STOP")                                        # (a zoomed tape track: Back zooms out)
            wait(1.0)
            continue
        if get("stage") in ("MIX", "TAPE"):
            press("B1")                                          # (the other stages: B1 is the way back to MAKE)
            wait(1.6)
            continue
        press("STOP")                                            # Back: out of a page / a picker, one step at a time
        wait(1.4)
    need(page() == "INSTRUMENTS" and not get("instp.mode"), "couldn't get to the instruments page")


def to_slot(i):
    """Instruments page: the cursor to slot i (1-8)."""
    for _ in range(12):
        row = get("instp.row")
        if row == i - 1:
            return
        wheel(1 if (row is None or row < i - 1) else -1, 0.25)
    need(get("instp.row") == i - 1, "couldn't pick slot %d" % i)


def load(slot, machine, title):
    """Put an instrument in an empty slot: push, turn through the pictures to it, push."""
    home()
    to_slot(slot)
    press("PUSH")
    need(until(lambda s: s["instp"]["mode"] == "pick", 2), "the instrument picker didn't open")
    for _ in range(80):
        ch, k = get("instp.choices") or [], get("instp.pick")
        if k is not None and k < len(ch) and ch[k] and ch[k][0] == machine:
            break
        wheel(1, 0.35)                                          # (slow enough to see each picture)
    ch, k = get("instp.choices") or [], get("instp.pick")
    need(k is not None and ch[k][0] == machine, "%s isn't in the instrument list" % title)
    wait(0.6)
    press("PUSH")
    need(until(lambda s: s.get("page") == "SOUND", 8), "%s didn't open" % title)
    wait(0.5)


def play_on():
    if not get("engine.playing"):
        press("PLAY")
        until(lambda s: s["engine"]["playing"], 2)


def play_off():
    if get("engine.playing"):
        press("STOP")
        until(lambda s: not s["engine"]["playing"], 2)


def seq_on():
    if get("pagemode", "") and str(get("pagemode")).startswith(("S", "P", "U", "B", "V")):
        return
    press("SEQ")


# ---------------------------------------------------------------- the recording
def rec_base():
    for d in sorted(glob.glob("/media/*/ConsoleData")):
        return os.path.join(os.path.dirname(d), "ConsoleRecordings")
    return "/data/UserData/console/recordings"


def rec_start(tag):
    d = os.path.join(rec_base(), time.strftime("%Y-%m-%d_%H%M%S") + "_" + tag)
    os.makedirs(d, exist_ok=True)
    with open(REC_CTL + ".new", "w") as f:
        f.write(d + "\n")
    os.replace(REC_CTL + ".new", REC_CTL)
    log("recording to", d)
    return d


def rec_stop():
    try:
        os.remove(REC_CTL)
    except OSError:
        pass


def loudest(path, last=None):
    """The loudest sample (0..1) of a recording's 32-bit float audio.wav: of its last `last` seconds, or of one second in every eight."""
    import array
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            head = f.read(4096)
            i = head.find(b"data")
            if i < 0:
                return 0.0
            at, sec = i + 8, 44100 * 8
            n = (size - at) // 4 * 4
            spots = [max(0, n - last * sec)] if last else range(0, n, sec * 8)
            top = 0.0
            for pos in spots:
                f.seek(at + pos)
                b = f.read(min(n - pos, (last or 1) * sec))
                a = array.array("f")
                a.frombytes(b[:len(b) // 4 * 4])
                if a:
                    top = max(top, max(a), -min(a))
            return top
    except OSError:
        return 0.0


def sound_guard(d):
    """While recording: once the music has played for 20 seconds, the recording must have sound in it. If it is pure silence,
    the run is stopped at once (Ctrl+C), so a silent take is never mistaken for a good one."""
    import _thread
    played = 0.0
    while os.path.exists(REC_CTL):
        time.sleep(2.0)
        if get("engine.playing"):
            played += 2.0
        if played >= 20.0:
            if loudest(os.path.join(d, "audio.wav"), last=20) <= 0.0:
                log("")
                log("!!! NO SOUND IS BEING RECORDED (the music has been playing for 20 s and the recording is silent). Stopping.")
                log("")
                _thread.interrupt_main()
                return
            played = -1e9                                            # (checked once: it works)


# ---------------------------------------------------------------- running the scenes
T0 = time.monotonic()


def main():
    global _out
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="first", type=int, default=1)
    ap.add_argument("--upto", type=int, default=None)
    ap.add_argument("--no-rec", action="store_true")
    ap.add_argument("--dump", action="store_true")
    a = ap.parse_args()
    open(FLAG, "w").close()
    try:
        if a.dump:
            wait(0.5)
            print(json.dumps(state(), indent=1, sort_keys=True))
            return
        import scenes
        _out = open(INJECT, "w")
        todo = [s for s in scenes.SCENES if s["n"] >= a.first and (a.upto is None or s["n"] <= a.upto)]
        record = not a.no_rec and a.upto is None
        print("Waiting for Console...", flush=True)
        need_ok = until(lambda s: "T" in s and s.get("engine"), 60)
        wait(2.0)
        if not need_ok:
            print("Console isn't answering after a minute (is it up to date? see /data/UserData/console/app.log)", flush=True)
            sys.exit(1)
        if a.first == 1:
            log("setting up: a new project at 100 BPM")
            try:
                scenes.setup()
            except Lost as ex:
                log("  LOST setting up: %s" % ex)
                st = state()
                log("  Console shows: page=%r menu=%r instp=%r keys=%r" % (st.get("page"), st.get("menu"), st.get("instp"), sorted(st)))
                sys.exit(1)
        d = rec_start("demo") if record else None
        if d:
            import threading
            threading.Thread(target=sound_guard, args=(d,), daemon=True).start()
        wait(1.0)
        marks = []
        try:
            for i, sc in enumerate(todo):
                t = time.monotonic_ns()
                marks.append("%d %d %s" % (t, sc["n"], sc["title"]))
                _cap["n"], _cap["title"] = sc["n"], sc["title"]
                log("scene %d  %s" % (sc["n"], sc["title"]))
                try:
                    sc["run"]()
                except Lost as ex:
                    log("  LOST in scene %d: %s (going back to the instruments page)" % (sc["n"], ex))
                    st = state()
                    T = st.get("T") or {}
                    log("  Console shows: stage=%r page=%r menu.open=%r kits.open=%r playing=%r focus=%r popups=%r/%r" % (
                        st.get("stage"), st.get("page"), (st.get("menu") or {}).get("open"), (st.get("kits") or {}).get("open"),
                        (st.get("engine") or {}).get("playing"), st.get("focus"), st.get("arp_popup"), st.get("pads_popup")))
                    log("  T: %s" % {k: v for k, v in T.items() if isinstance(v, (bool, str)) or v is None})
                    try:
                        home()
                    except Lost:
                        log("  ... and couldn't get back either")
                except Exception as ex:                                  # noqa: BLE001
                    log("  ERROR in scene %d: %r" % (sc["n"], ex))
            finish_reading()
        except KeyboardInterrupt:
            log("stopped (Ctrl+C): the recording so far is kept")
        end_ns = time.monotonic_ns()
        wait(1.0)
        if d:
            rec_stop()
            with open(os.path.join(d, "scenes.txt"), "w") as f:
                f.write("\n".join(marks) + "\n%d END\n" % end_ns)
            with open(os.path.join(d, "captions.json"), "w") as f:
                json.dump({"captions": CAPS, "scenes": [{"n": int(m.split()[1]), "title": m.split(" ", 2)[2], "t_ns": int(m.split()[0])} for m in marks], "end_ns": end_ns}, f, indent=1)
            with open(os.path.join(d, "demo-log.txt"), "w") as f:
                f.write("\n".join(LOG) + "\n")
            log("saved to", d)
            top = loudest(os.path.join(d, "audio.wav"))
            log("")
            log("SOUND: loudest point %.3f%s" % (top, "   <<< THE RECORDING IS SILENT: don't use it" if top <= 0.0 else ""))
    finally:
        rec_stop()
        for p in (FLAG, INJECT):
            try:
                os.remove(p)
            except OSError:
                pass
        if _out:
            for k in ("SHIFT",):
                up(k)
            _out.close()


if __name__ == "__main__":
    main()
