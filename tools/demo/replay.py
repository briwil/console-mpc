"""Plays a demo recording's run again, press for press, to record its sound again (when the first recording's sound was lost).

The demo recording keeps every press it made, with its time (controls.txt). This sets Console up as the demo did (a new project at
100 BPM), starts a new recording, and sends every press again at the same moment after scene 1 as the first time. Console then
does the same things at the same times, so the new sound fits the first recording's picture (and the video already made from it).

After the run it measures the sync against the first recording (when each press arrived, and the screens at the same moments) and
writes, into the new recording's folder:
    audio-for-video.wav      the new sound, lined up with the FIRST recording's first frame (as its ae/audio.wav was):
                             swap it for the audio in the After Effects project (32-bit float WAV, 44100 Hz, stereo)
    replay-check.txt         the sync, scene by scene

Started from the Mac by tools/demo/run-replay.sh:
    sh run-replay.sh                                   the newest demo recording whose sound is silent
    sh run-replay.sh 2026-12-07_143836_demo            that one (a folder name in ConsoleRecordings, or a full path)
    sh run-replay.sh --check <new> <first>             only the sync check of an earlier replay
"""
import array
import glob
import json
import os
import statistics
import struct
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import player                                                          # noqa: E402  (the demo runner: setup, the recorder, the inject file)

RATE = 44100


def log(*a):
    print(" ".join(str(x) for x in a), flush=True)


# ---------------------------------------------------------------- reading a recording
def recordings():
    return sorted(glob.glob("/media/*/ConsoleRecordings/*") + glob.glob("/data/UserData/console/recordings/*"), key=os.path.getmtime)


def find(name):
    if os.path.isdir(name):
        return os.path.abspath(name)
    for d in reversed(recordings()):
        if os.path.basename(d) == name:
            return d
    sys.exit("no recording called %s (in ConsoleRecordings or /data/UserData/console/recordings)" % name)


def wav_data(path):
    """(offset of the samples, number of float samples) of a recording's 32-bit float audio.wav."""
    with open(path, "rb") as f:
        head = f.read(4096)
    i = head.find(b"data")
    if i < 0:
        return None, 0
    return i + 8, (os.path.getsize(path) - i - 8) // 4


def loudest(path):
    """The loudest sample (0..1) of a 32-bit float audio.wav, from one second in every eight (plenty to tell silence from sound)."""
    at, n = wav_data(path)
    if at is None:
        return 0.0
    top, sec = 0.0, RATE * 2 * 4
    with open(path, "rb") as f:
        for pos in range(0, n * 4, sec * 8):
            f.seek(at + pos)
            b = f.read(min(sec, n * 4 - pos))
            a = array.array("f")
            a.frombytes(b[:len(b) // 4 * 4])
            if a:
                top = max(top, max(a), -min(a))
    return top


def timing(d):
    t = {}
    try:
        for line in open(os.path.join(d, "timing.txt")):
            k, _, v = line.strip().partition(" ")
            if v:
                t[k] = int(v)
    except OSError:
        pass
    return t


def controls(d):
    """[(t_ns, bytes)] of the panel's messages, as the recorder saw them (sysex left out: the panel's own replies)."""
    out = []
    for line in open(os.path.join(d, "controls.txt")):
        p = line.split()
        if len(p) < 2:
            continue
        try:
            b = bytes(int(x, 16) for x in p[1:])
        except ValueError:
            continue
        if b[0] == 0xF0:
            continue
        out.append((int(p[0]), b))
    return out


def scene_marks(d):
    """[(t_ns, scene number, title)] and the end, from scenes.txt."""
    marks, end = [], None
    try:
        for line in open(os.path.join(d, "scenes.txt")):
            p = line.strip().split(" ", 2)
            if len(p) >= 2 and p[1] == "END":
                end = int(p[0])
            elif len(p) >= 2:
                marks.append((int(p[0]), int(p[1]), p[2] if len(p) > 2 else ""))
    except OSError:
        pass
    return marks, end


def frames(d):
    """[(t_ns, a sample of the frame)] of screen.cvr: every 61st byte of each whole 320 x 240 RGB frame (enough to compare screens,
    small enough for the Sample's memory)."""
    out = []
    with open(os.path.join(d, "screen.cvr"), "rb") as f:
        data = f.read()
    if data[:4] != b"CVR1":
        return out
    w, h = struct.unpack_from("<HH", data, 4)
    cur = bytearray(w * h * 3)
    i, n = 8, len(data)
    while i + 13 <= n and data[i:i + 1] == b"F":
        t, runs = struct.unpack_from("<qI", data, i + 1)
        i += 13
        for _ in range(runs):
            if i + 8 > n:
                return out
            first, count = struct.unpack_from("<II", data, i)
            i += 8
            if i + count * 3 > n or (first + count) * 3 > len(cur):
                return out                                           # (the end of a recording that was cut off)
            cur[first * 3:(first + count) * 3] = data[i:i + count * 3]
            i += count * 3
        out.append((t, bytes(cur[::61])))
    return out


def frame_at(fr, t, j=0):
    """the frame showing at time t (and its index, to carry on from)."""
    while j + 1 < len(fr) and fr[j + 1][0] <= t:
        j += 1
    return fr[j][1], j


def differs(a, b):
    """how much of the screen differs (0..1), from the samples."""
    return sum(1 for x, y in zip(a, b) if abs(x - y) > 24) / max(1, len(a))


# ---------------------------------------------------------------- the sync check, and the sound for the video
def check(new, first):
    marks, end = scene_marks(first)
    old_c, new_c = controls(first), controls(new)
    ot, nt = timing(first), timing(new)
    try:
        info = json.load(open(os.path.join(new, "replay-of.json")))
        shift = info["new_s1"] - info["old_s1"]
    except (OSError, ValueError, KeyError):
        shift = (new_c[0][0] - old_c[0][0]) if old_c and new_c else 0
    # each press: when it arrived this time, against when it arrived the first time (moved on by the shift)
    lates, per = [], {}
    j = 0
    for t, b in old_c:
        while j < len(new_c) and new_c[j][1] != b:
            j += 1
        if j >= len(new_c):
            break
        late = (new_c[j][0] - (t + shift)) / 1e6
        if abs(late) < 2000:
            lates.append(late)
            sc = max([m for m in marks if m[0] <= t] or [(0, 0, "")])[1] if marks else 0
            per.setdefault(sc, []).append(late)
        j += 1
    lag = statistics.median(lates) if lates else 0.0
    off = shift + int(lag * 1e6)                                     # first time + off = this time, on the recorder's clock
    lines = ["replay %s" % new, "of     %s" % first, "",
             "presses matched: %d of %d" % (len(lates), len(old_c)),
             "they arrived %.1f ms later than the first time (median), so the sound is moved by that" % lag]
    if lates:
        spread = sorted(abs(x - lag) for x in lates)
        lines.append("after that: half within %.1f ms, 95%% within %.1f ms, the worst %.1f ms" % (
            spread[len(spread) // 2], spread[int(len(spread) * 0.95)], spread[-1]))
    # the screens at the same moments
    fo, fn = frames(first), frames(new)
    bad = {}
    if fo and fn:
        jo = jn = 0
        t = fo[0][0]
        stop = (end or fo[-1][0])
        while t < stop:
            a, jo = frame_at(fo, t, jo)
            b, jn = frame_at(fn, t + off, jn)
            sc = max([m for m in marks if m[0] <= t] or [(0, 0, "")])[1] if marks else 0
            d = differs(a, b)
            bad.setdefault(sc, []).append(d)
            t += 250_000_000                                         # every quarter of a second
    lines += ["", "scene   presses (ms off, median / worst)   screen the same (share of moments)"]
    names = {m[1]: m[2] for m in marks}
    all_same, all_n = 0, 0
    for sc in sorted(set(per) | set(bad)):
        p = per.get(sc, [])
        ds = bad.get(sc, [])
        same = sum(1 for x in ds if x < 0.02)
        all_same += same
        all_n += len(ds)
        lines.append("%5s   %8s / %-8s   %5.0f %%   %s" % (
            sc, "%.0f" % statistics.median([x - lag for x in p]) if p else "-", "%.0f" % max(abs(x - lag) for x in p) if p else "-",
            100.0 * same / len(ds) if ds else 0, names.get(sc, "")))
    share = all_same / all_n if all_n else 0.0
    lines += ["", "screen the same at %.0f %% of the moments checked" % (share * 100)]

    # the new sound, lined up with the first recording's first frame
    snd = os.path.join(new, "audio.wav")
    at, n = wav_data(snd)
    top = loudest(snd) if at else 0.0
    if not at or top <= 0.0:
        lines += ["", "THE NEW RECORDING HAS NO SOUND (loudest point %s). Nothing written." % top]
    elif fo and nt.get("audio_start_ns"):
        t0 = fo[0][0] + off                                          # the first recording's first frame, on this run's clock
        skip = round((t0 - nt["audio_start_ns"]) * RATE / 1e9)        # stereo frames to drop (< 0: silence first)
        length = round(((end or fo[-1][0]) - fo[0][0]) / 1e9 * RATE) + RATE * 2
        if ot.get("audio_start_ns") and ot.get("audio_frames"):
            length = max(length, round((ot["audio_start_ns"] + ot["audio_frames"] * 1e9 / RATE - fo[0][0]) * RATE / 1e9))
        out = os.path.join(new, "audio-for-video.wav")
        size = length * 8
        with open(snd, "rb") as src, open(out, "wb") as dst:
            dst.write(b"RIFF" + struct.pack("<I", 36 + size) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 3, 2, RATE, RATE * 8, 8, 32)
                      + b"data" + struct.pack("<I", size))
            left = size
            if skip < 0:
                pad = min(left, -skip * 8)
                dst.write(bytes(pad))
                left -= pad
                skip = 0
            src.seek(at + skip * 8)
            while left > 0:
                chunk = src.read(min(left, 1 << 20))
                if not chunk:
                    break
                dst.write(chunk)
                left -= len(chunk)
            if left > 0:
                dst.write(bytes(left))                               # (the end: silence, to the first recording's length)
        lines += ["", "sound: loudest point %.3f" % top,
                  "written: audio-for-video.wav (%.1f s, starts at the first recording's first frame)" % (length / RATE)]
    ok = lates and share >= 0.9
    lines += ["", "SYNC LOOKS RIGHT" if ok else "CHECK THE SYNC BEFORE USING IT (see the scenes above)"]
    with open(os.path.join(new, "replay-check.txt"), "w") as f:
        f.write("\n".join(lines) + "\n")
    log("\n".join(lines))


# ---------------------------------------------------------------- the run
def main():
    args = sys.argv[1:]
    if args[:1] == ["--check"] and len(args) == 3:
        check(find(args[1]), find(args[2]))
        return
    if args:
        first = find(args[0])
    else:
        demos = [d for d in recordings() if d.endswith("_demo") and os.path.exists(os.path.join(d, "audio.wav"))]
        silent = [d for d in demos if loudest(os.path.join(d, "audio.wav")) <= 0.0]
        if not silent:
            sys.exit("no demo recording without sound found: name the one to play again")
        first = silent[-1]
    log("playing again:", first)
    events = controls(first)
    marks, end = scene_marks(first)
    if not events or not marks:
        sys.exit("that recording has no controls.txt or scenes.txt to play from")
    old_s1 = marks[0][0]
    events = [(t, b) for t, b in events if t >= old_s1 - 1_000_000_000]
    old_end = end or events[-1][0]
    log("%d presses over %.0f s" % (len(events), (old_end - old_s1) / 1e9))

    open(player.FLAG, "w").close()
    out = open(player.INJECT, "w")
    player._out = out
    d = None
    try:
        log("Waiting for Console...")
        if not player.until(lambda s: "T" in s and s.get("engine"), 60):
            sys.exit("Console isn't answering after a minute")
        player.wait(2.0)
        log("setting up: a new project at 100 BPM (as the demo did)")
        import scenes
        scenes.setup()
        d = player.rec_start("replay")
        player.wait(1.0)
        new_s1 = time.monotonic_ns()
        with open(os.path.join(d, "replay-of.json"), "w") as f:
            json.dump({"of": first, "old_s1": old_s1, "new_s1": new_s1}, f)
        shift = new_s1 - old_s1
        names = {m[0]: "scene %d  %s" % (m[1], m[2]) for m in marks}
        mk = sorted(names)
        k = 0
        for t, b in events:
            due = t + shift
            while k < len(mk) and mk[k] <= t:
                log(names[mk[k]])
                k += 1
            wait = (due - time.monotonic_ns()) / 1e9
            if wait > 0.002:
                time.sleep(wait - 0.002)
            while time.monotonic_ns() < due:
                pass
            out.write(" ".join("%02X" % x for x in b) + "\n")
            out.flush()
        while time.monotonic_ns() < old_end + shift + 1_000_000_000:
            time.sleep(0.05)
    except KeyboardInterrupt:
        log("stopped (Ctrl+C): the recording so far is kept")
    finally:
        player.rec_stop()
        for p in (player.FLAG, player.INJECT):
            try:
                os.remove(p)
            except OSError:
                pass
        out.close()
    if d:
        time.sleep(2.0)                                              # (the recorder writes timing.txt as it stops)
        log("")
        log("checking the sync against the first recording...")
        check(d, first)


if __name__ == "__main__":
    main()
