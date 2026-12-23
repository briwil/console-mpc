"""BOUNCE on the song page. The song plays through once, from row 1, and the sound core keeps every instrument on its own, as
it sounds (inserts, punch-ins, its own reverb and delay), all of them at once. Then:
  STEMS  a stereo WAV per instrument, all the same length, in exports/<song> stems <date time>/
  TAPE   the same, placed at the start of the tape, one empty track each (nothing on the tape is written over)
PLAY (stop) or A on the BOUNCE button while it runs: nothing is kept."""
import ctypes as C
import datetime
import os
import threading
import time
import traceback

LONGEST = 600                  # seconds
TAIL = 12.0                    # the longest wait for reverb and delay to die away after the last row
_job = [None]


def busy():
    return _job[0] is not None


def core_of(T):
    """The sound core, when it can bounce (None: an older one)."""
    bridge = getattr(T.engine, "bridge", None)
    core = getattr(bridge, "core", None)
    if core is None or not hasattr(core.lib, "core_bounce"):
        return None
    lib = core.lib
    lib.core_bounce.argtypes, lib.core_bounce.restype = [C.c_int64], None
    lib.core_bounce_channel.argtypes, lib.core_bounce_channel.restype = [C.c_int, C.c_void_p, C.c_void_p], None
    lib.core_bounce_pos.argtypes, lib.core_bounce_pos.restype = [], C.c_int64
    return core


def slots_in_song(sg):
    """The instruments with a pattern in any row."""
    return [s for s in sg.slots() if any(r["pats"].get(s) is not None for r in sg.rows)]


def length(T):
    """The song's length in frames (its rows, counted by the first instrument's patterns)."""
    import sequencer
    sg, fpb = T.song, T.engine.frames_per_beat()
    m, total = sg.master(), 0.0
    if m is None:
        return 0
    first = sg.slots()[0]
    for r in sg.rows:
        p = r["pats"].get(first)
        pat = m.patterns[m.current if p is None else p]
        total += r["repeat"] * max(sequencer.live_len(ln.length, m.trip) * fpb / m.spb(ln) for ln in pat.lanes)
    return int(total)


def empty_tracks(e):
    return [t for t in range(8) if all(not e.regions[c] and (e.tracks[c] is None or not e._extent(e.tracks[c]))
                                       for c in e.chans(t))]


def state(T):
    """For the screen: can it bounce, can it bounce to tape, how far along (None: not bouncing)."""
    if not T.engine or core_of(T) is None:
        return None
    job = _job[0]
    if job:
        core = core_of(T)
        done = core.lib.core_bounce_pos() / max(1.0, job["length"]) if job["stage"] == "playing" else 0.0
        return {"can": False, "tape": False, "done": 1.0 if job["stage"] == "writing" else round(min(1.0, done) * 50) / 50}
    slots = slots_in_song(T.song) if T.song.rows else []
    can = bool(slots)
    try:
        tape = can and len(empty_tracks(T.engine)) >= len(slots) and length(T) <= T.engine.frames
    except Exception:                                      # noqa: BLE001
        tape = False
    return {"can": can, "tape": tape, "done": None}


def start(T, to):
    s = state(T)
    if not s or not s["can"] or (to == "tape" and not s["tape"]):
        return
    import numpy as np
    sg, e = T.song, T.engine
    slots = slots_in_song(sg)
    rate = e.rate
    size = min(LONGEST * rate, length(T) + int((TAIL + 5) * rate))
    job = {"to": to, "slots": slots, "length": length(T), "size": size, "stage": "stopping", "t": time.monotonic(),
           "buf": {k: (np.zeros(size, np.float32), np.zeros(size, np.float32)) for k in slots},
           "was": (sg.on, sg.loop), "names": {k: sg.short(k) for k in slots}}
    if T.playing:
        T.stop()
    _job[0] = job


def _begin(T, job):
    core, sg = core_of(T), T.song
    for k in range(8):
        pair = job["buf"].get(k)
        core.lib.core_bounce_channel(k, *((pair[0].ctypes.data, pair[1].ctypes.data) if pair else (None, None)))
    core.lib.core_bounce(job["size"])
    T.set_pos(0.0)
    sg.on, sg.loop, sg._finished, sg._end, sg._queued = True, False, False, False, False
    sg._was_playing, sg.playing_row = False, None
    sg.apply(0, False)
    T.engine.rec_ready = False
    T.playing = True
    job["stage"], job["t"] = "playing", time.monotonic()


def _release(T, job):
    core = core_of(T)
    if core is not None:
        core.lib.core_bounce(0)
        time.sleep(3 * core.block / core.rate)             # the core's last cycle
        for k in range(8):
            core.lib.core_bounce_channel(k, None, None)
    sg = T.song
    if T.playing:
        T.stop()
    sg.on, sg.loop = job["was"]
    sg._finished = sg._end = sg._queued = False
    if T.engine:
        T.engine.end_limit = None
    if sg.rows:
        sg.apply(0, False)
    if not sg.on:
        sg.unsilence()
    sg.save()


def cancel(T):
    job = _job[0]
    if job and job["stage"] != "writing":
        if job["stage"] == "playing":
            _release(T, job)
        _job[0] = None


def tick(T):
    """Every frame, after song mode's own."""
    job = _job[0]
    if not job:
        return
    try:
        if job["stage"] == "stopping":                     # (the sound core has to see the stop first)
            if time.monotonic() - job["t"] > 0.3:
                _begin(T, job)
        elif job["stage"] == "playing":
            pos = core_of(T).lib.core_bounce_pos()
            if not T.playing:
                if time.monotonic() - job["t"] > 0.5:
                    cancel(T)
                return
            if getattr(T.song, "_finished", False):
                job.setdefault("ended", pos)
            rate = T.engine.rate
            if "ended" in job and pos - job["ended"] > rate:
                quiet = all(float(abs(x[pos - rate:pos]).max()) < 1e-4 for pair in job["buf"].values() for x in pair)
                if quiet or pos - job["ended"] > TAIL * rate:
                    _finish(T, job, pos)
                    return
            if pos >= job["size"]:
                _finish(T, job, pos)
    except Exception:                                      # noqa: BLE001
        print("bounce:\n" + traceback.format_exc(), flush=True)
        try:
            _release(T, job)
        finally:
            _job[0] = None


def _finish(T, job, pos):
    _release(T, job)
    job["stage"] = "writing"
    end = 0                                                # all the same length: up to where the last sound is
    for pair in job["buf"].values():
        for x in pair:
            nz = (abs(x[:pos]) > 1e-4).nonzero()[0]
            end = max(end, int(nz[-1]) + 1 if len(nz) else 0)
    end = max(end, min(pos, job["length"]))

    def work():
        try:
            (_to_tape if job["to"] == "tape" else _stems)(T.engine, job, end)
        except Exception:                                  # noqa: BLE001
            print("bounce:\n" + traceback.format_exc(), flush=True)
        _job[0] = None

    threading.Thread(target=work, name="bounce", daemon=True).start()


def folder_for(e):
    import audio
    top = os.environ.get("CONSOLE_EXPORTS") or ("/userdata/exports" if os.path.isdir("/userdata") else
                                                  os.path.join(audio.DATA, "exports"))
    return os.path.join(top, "%s stems %s" % (e.song_label, datetime.datetime.now().strftime("%Y-%m-%d %H%M%S")))


def _stems(e, job, end):
    import audio
    import numpy as np
    folder = folder_for(e)
    os.makedirs(folder, exist_ok=True)
    for n, k in enumerate(job["slots"]):
        left, right = job["buf"][k]
        name = "".join(ch for ch in job["names"][k] if ch.isalnum() or ch in " -_") or "INST"
        audio.write_wav(os.path.join(folder, "%s %d %s.wav" % (e.song_label, k + 1, name)),
                        np.stack([left[:end], right[:end]], axis=1), e.rate)
    print("bounce: stems in", folder, flush=True)


def _to_tape(e, job, end):
    """Each instrument onto an empty track, from the start of the tape, made stereo. One UNDO takes them all off."""
    import audio
    import numpy as np
    with e.lock:
        if e.recording:
            return
        end = min(end, e.frames)
        entries = []
        for t, k in zip(empty_tracks(e), job["slots"]):
            r = t + audio.RIGHT
            if t not in e.stereo:
                entries.append(("stereo", t, False, e.tracks[r], [list(x) for x in e.regions[r]], e.inputs[t]))
                e.tracks[r] = np.zeros(e.frames, np.float32)
                e.regions[r] = []
                e.stereo.add(t)
                if not isinstance(e.inputs[t], (list, tuple)):
                    src = e.default_stereo_input(t)
                    e.inputs[t] = list(src) if src else [0, 1]
            entries.append(("volume", t, e.volumes[t]))
            entries.append(("pan", t, e.pans[t]))
            e.volumes[t], e.pans[t] = 1.0, 0.0
            e.rev_sends[t] = e.dly_sends[t] = 0.0       # (the effects are already in the sound)
            colour = None
            for c, x in zip((t, r), job["buf"][k]):
                e._regions_changed(c, entries)
                entries.append((c, 0, e.tracks[c][:end].copy()))
                e.tracks[c][:end] = x[:end]
                box = e._add_region(c, 0, end, colour)
                colour = box[2] if box else colour
                e._changed(c, 0, end)
        e._push_undo(entries)
        e.dirty.add(-1)
    e.save()
    print("bounce: %d tracks on the tape" % len(job["slots"]), flush=True)


def install():
    import movesong
    if getattr(movesong.Song, "_bounce_tick", False):
        return
    song_tick = movesong.Song.tick

    def tick_both(self):
        song_tick(self)
        tick(self.T)

    movesong.Song.tick, movesong.Song._bounce_tick = tick_both, True
