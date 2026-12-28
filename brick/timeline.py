"""Song mode as a timeline: a row per instrument, and on it boxes, each one a pattern. A box starts its pattern from step 1
wherever it is put, repeats it while it lasts, and can be any length. It takes over from song mode's rows (movesong.py):
old rows become boxes the first time a song is opened.

Time is counted in ticks, 8 to a beat (a 1/32 note). self.clips = {slot: [[start, length, pattern], ...]}, in order and
never on top of each other."""
import json
import os
import time

import movesong
import notes
import sequencer

TICKS = 8                      # to a beat
MEASURE = 4 * TICKS
LONGEST = 999 * MEASURE


# ------------------------------------------------------------ the boxes

def place(boxes, start, length, pat):
    """These boxes with one more: whatever it lands on is cut away."""
    out, end = [[start, length, pat]], start + length
    for s, n, p in boxes:
        if s + n <= start or s >= end:
            out.append([s, n, p])
            continue
        if s < start:
            out.append([s, start - s, p])
        if s + n > end:
            out.append([end, s + n - end, p])
    return sorted(out)


def total(sg):
    """The song's length in ticks: to the end of the measure the last box ends in."""
    end = max((s + n for boxes in sg.clips.values() for s, n, _ in boxes), default=0)
    return -(-end // MEASURE) * MEASURE


def pattern_ticks(q, i):
    """How long an instrument's pattern i lasts."""
    p, trip = q.patterns[i], q.trip
    if isinstance(q, notes.NoteSequencer):
        beats = sequencer.live_len(p.length, trip) / (p.steps_per_beat() * q._tf())
    else:
        beats = max(sequencer.live_len(ln.length, trip) / q.spb(ln) for ln in p.lanes)
    return max(1, int(round(beats * TICKS)))


def from_rows(sg):
    """Old song mode's rows as boxes (None while the instruments aren't there yet)."""
    m = sg.master()
    if m is None:
        return None
    clips, at, first = {}, 0, sg.slots()[0]
    for r in sg.rows:
        p = r["pats"].get(first)
        length = r["repeat"] * pattern_ticks(m, m.current if p is None else p)
        for s, pat in r["pats"].items():
            if pat is not None:
                clips.setdefault(s, []).append([at, length, pat])
        at += length
    return clips


def ensure(sg):
    if sg.clips is None:
        sg.clips = from_rows(sg) if sg.rows else {}
    return sg.clips is not None


def edit(sg, c):
    """A change from the song page: put, take, or set (a box somewhere else, another length or pattern)."""
    if not ensure(sg):
        return
    do, slot = c["do"], int(c["slot"])
    clips = {k: [list(b) for b in v] for k, v in sg.clips.items()}
    if do in ("take", "set"):
        clips[slot] = [b for b in clips.get(slot, []) if b[0] != int(c["start"])]
    if do in ("put", "set"):
        to = int(c.get("to_slot", slot))
        start = max(0, min(LONGEST, int(c.get("to", c.get("start")))))
        length = max(1, min(LONGEST, int(c["len"])))
        clips[to] = place(clips.get(to, []), start, length, max(0, min(movesong.PATTERNS - 1, int(c["pat"]))))
    sg.clips = clips
    sg.save()


# ------------------------------------------------------------ playing

def events(q, clips, start, frames, fpb):
    """A sequencer's notes in [start, start + frames) of the song: each box plays its pattern, from its own beginning."""
    boxes, loop = clips
    tick, end, out = fpb / TICKS, start + frames, []
    with q.lock:
        import lfo
        import punch
        if q.trip != sequencer.TRIPLETS:
            q.trip = sequencer.TRIPLETS
            q._cyc.clear()
            q._decided.clear()
        if punch.pending(q):
            punch.take_queued(q, start)
        q.queued, q.queued_silent, q.silent = None, None, False
        round_ = loop * tick
        n = int(start // round_) if round_ else 0
        synth = isinstance(q, notes.NoteSequencer)
        while True:
            base = n * round_
            for s, length, pat in boxes:
                first = base + s * tick
                last = first + length * tick
                a, b = max(start, first), min(end, last - 0.5)     # (half a frame: the step on the end is the next box's)
                if a >= b:
                    continue
                if q.current != pat or abs(q.anchor - first) > 0.5:
                    q._decided.clear()
                    q._cyc.clear()
                if q.current != pat:
                    lfo.inherit(q, pat)
                q.current, q.anchor = pat, first
                for ev in q._events(a, b, start, fpb):
                    if synth and "gate" in ev[3]:                   # (a note doesn't hold on past its box)
                        ev[3]["gate"] = max(1, min(ev[3]["gate"], int(last - start - ev[0])))
                    out.append(ev)
            if not round_ or base + round_ >= end:
                break
            n += 1
        if len(q._decided) > 1024:
            q._decided.clear()
    out.sort(key=lambda e: e[0])
    return out


# ------------------------------------------------------------ song mode, on the boxes

def _seqs(sg):
    return [(s, sg.seq_of(s)) for s in sg.slots() if sg.seq_of(s) is not None]


def apply(sg, i=0, playing=False):
    """Stopped, song on: each instrument shows (and plays first) its first box's pattern."""
    if not ensure(sg):
        return
    for s, q in _seqs(sg):
        boxes = sg.clips.get(s)
        if boxes:
            q.choose_pattern(boxes[0][2], False)
    sg.T.engine.seq_changed()


def arm(sg):
    """Hand each sequencer its boxes (song on, and something on the timeline), or take them back."""
    on = sg.on and sg.clips and any(sg.clips.values())
    round_ = total(sg) if on and sg.loop else 0
    for s, q in _seqs(sg):
        q.clips = (tuple(tuple(b) for b in sg.clips.get(s, ())), round_) if on else None


def tick(sg):
    T, e = sg.T, sg.T.engine
    if not e:
        return
    sg.check_song()
    if not ensure(sg):
        return
    playing = T.playing
    arm(sg)
    if not (sg.on and any(sg.clips.values())):
        sg._finished, sg._was_playing, sg.playing_row, sg._ready = False, playing, None, False
        return
    length = total(sg)
    e.end_limit = None
    if not playing:
        if sg._was_playing or not getattr(sg, "_ready", False):
            apply(sg)
            for _, q in _seqs(sg):
                q.silent = False
        sg._ready, sg._finished, sg.playing_row = True, False, None
    else:
        sg._ready, sg.playing_row = False, 0
        if not sg.loop and e.seq_clock >= length * e.frames_per_beat() / TICKS:
            sg._finished = True
    sg._was_playing = playing


def toggle(sg):
    sg.on = not sg.on
    sg._ready = False
    if not sg.on:
        for _, q in _seqs(sg):
            q.clips = None
        sg.unsilence()
    sg.T.say("SONG MODE " + ("ON" if sg.on else "OFF"), 1)
    sg.save()


def toggle_loop(sg):
    sg.loop = not sg.loop
    sg._finished = False
    sg.save()
    sg.T.say("SONG LOOP " + ("ON" if sg.loop else "OFF"), 1)


def install():
    if getattr(movesong.Song, "_timeline", False):
        return
    old_load, old_save = movesong.Song.load, movesong.Song.save

    def load(sg):
        old_load(sg)
        sg.clips = None
        try:
            with open(sg.path()) as fh:
                saved = json.load(fh).get("timeline")
            if saved is not None:
                clips = {}
                for k, boxes in saved.items():
                    for s, n, p in boxes:
                        clips[int(k)] = place(clips.get(int(k), []), max(0, int(s)), max(1, int(n)),
                                              max(0, min(movesong.PATTERNS - 1, int(p))))
                sg.clips = clips
        except (OSError, ValueError, TypeError, AttributeError):
            pass

    def save(sg):
        old_save(sg)
        if sg.clips is None:
            return
        try:
            with open(sg.path()) as fh:
                data = json.load(fh)
            data["timeline"] = {str(k): v for k, v in sg.clips.items()}
            with open(sg.path() + ".new", "w") as fh:
                json.dump(data, fh)
            os.replace(sg.path() + ".new", sg.path())
        except (OSError, ValueError) as ex:
            print("Song timeline: couldn't save (%s)" % ex)

    movesong.Song.clips = None
    movesong.Song.load, movesong.Song.save = load, save
    movesong.Song.tick, movesong.Song.apply = tick, apply
    movesong.Song.toggle, movesong.Song.toggle_loop = toggle, toggle_loop

    for cls in (sequencer.Sequencer, notes.NoteSequencer):
        old = cls.events

        def played(q, start, frames, fpb, old=old):
            clips = getattr(q, "clips", None)
            if clips:
                return events(q, clips, start, frames, fpb)
            return old(q, start, frames, fpb)

        cls.events = played


# ------------------------------------------------------------ for the screen

_epoch = [0.0]


def screen_state(T):
    sg, e = T.song, T.engine
    ensure(sg)
    rows = []
    for s, q in _seqs(sg):
        with q.lock:
            lens = [pattern_ticks(q, i) for i in range(len(q.patterns))]
        rows.append({"slot": s, "name": sg.short(s), "boxes": (sg.clips or {}).get(s, []), "lens": lens, "cur": q.current})
    clock = None
    if T.playing and sg.on and sg.clips and any(sg.clips.values()):
        epoch = time.monotonic() - e._heard_frame() / float(e.rate)
        if abs(epoch - _epoch[0]) > 0.03:
            _epoch[0] = epoch
        clock = {"epoch": round(_epoch[0], 3), "tick": e.frames_per_beat() / TICKS / float(e.rate),
                 "end": total(sg), "loop": sg.loop}
    return {"rows": rows, "on": sg.on, "loop": sg.loop, "clock": clock, "grid": T.tape.grid}
