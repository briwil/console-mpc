"""Song mode: a timeline, a row per instrument, and on it boxes, each one a pattern. A box starts its pattern from step 1
wherever it is put, repeats it while it lasts, and can be any length.

Time is counted in ticks, 8 to a beat (a 1/32 note). clips = {slot: [[start, length, pattern], ...]}, in order and never on
top of each other. Saved with the song, in its folder (projects/<song>/timeline.json); an
unnamed song's is songmode/song.json, and songs saved before January 2027 have theirs in songmode/<song>.json."""
import json
import os
import time

import lfo
import notes
import punch
import sequencer

TICKS = 8                      # to a beat
MEASURE = 4 * TICKS
LONGEST = 999 * MEASURE
PATTERNS = 16
MAX_ROWS = 16
SLOTS = 8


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


def pattern_ticks(q, i):
    """How long an instrument's pattern i lasts."""
    p, trip = q.patterns[i], q.trip
    if isinstance(q, notes.NoteSequencer):
        beats = sequencer.live_len(p.length, trip) / (p.steps_per_beat() * q._tf())
    else:
        beats = max(sequencer.live_len(ln.length, trip) / q.spb(ln) for ln in p.lanes)
    return max(1, int(round(beats * TICKS)))


# ------------------------------------------------------------ the file

def old_file(name):
    return os.path.join(os.environ["CONSOLE_DATA"], "songmode", "%s.json" % (name or "song"))


def timeline_file(name):
    """Where a song's timeline is saved: in the song's own folder, so the folder is all of it."""
    folder = os.path.join(os.environ["CONSOLE_DATA"], "projects", name) if name else ""
    return os.path.join(folder, "timeline.json") if folder and os.path.isdir(folder) else old_file(name)


# ------------------------------------------------------------ playing

def events(q, clips, start, frames, fpb):
    """A sequencer's notes in [start, start + frames) of the song: each box plays its pattern, from its own beginning."""
    boxes, loop = clips
    tick, end, out = fpb / TICKS, start + frames, []
    with q.lock:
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


def hook_sequencers():
    """Once, after the engine is ready: a sequencer holding boxes plays them."""
    for cls in (sequencer.Sequencer, notes.NoteSequencer):
        if getattr(cls, "_song_hooked", False):
            continue
        own = cls.events

        def played(q, start, frames, fpb, own=own):
            clips = getattr(q, "clips", None)
            if clips:
                return events(q, clips, start, frames, fpb)
            return own(q, start, frames, fpb)

        cls.events, cls._song_hooked = played, True


# ------------------------------------------------------------ the song

class Song:
    def __init__(self, sound):
        self.sound, self.e = sound, sound.e
        self.clips = {}
        self.on = False
        self.loop = False
        self.finished = False
        self.changed = 0                   # counts edits, so the screen knows to draw again
        self._rows = []                    # the old row-by-row song, kept in the file as it was
        self._name = None
        self._ready = False
        self._was_playing = False
        hook_sequencers()
        self.load()

    # ---- the instruments

    def slots(self):
        return [i for i, m in enumerate(self.e.slots) if m][:SLOTS]

    def seq_of(self, slot):
        m = self.e.slots[slot] if slot < len(self.e.slots) else None
        return self.e.seqs.get(m) if m else None

    def seqs(self):
        return [(s, self.seq_of(s)) for s in self.slots() if self.seq_of(s) is not None]

    def name(self, slot):
        return str(self.e.slots[slot]).upper()[:5]

    # ---- the file

    def path(self):
        return timeline_file(self.e.song)

    def old_path(self):
        """The timeline's file from before it was kept in the song's folder, if that is the one there is."""
        path = old_file(self.e.song)
        return path if os.path.exists(path) and self.path() in (path, timeline_file(self.e.song)) and (
            self.path() == path or not os.path.exists(self.path())) else None

    def load(self):
        self._name = self.e.song
        self.clips, self.on, self.loop, self._rows = {}, False, False, []
        try:
            path = self.path()
            with open(path if os.path.exists(path) else old_file(self.e.song)) as fh:
                data = json.load(fh)
            self.loop = bool(data.get("loop", False))
            self._rows = list(data.get("rows", []))[:MAX_ROWS]
            saved = data.get("timeline")
            if saved is None:
                self.clips = self._from_rows()
            else:
                for k, boxes in saved.items():
                    for s, n, p in boxes:
                        self.clips[int(k)] = place(self.clips.get(int(k), []), max(0, int(s)), max(1, int(n)),
                                                   max(0, min(PATTERNS - 1, int(p))))
        except (OSError, ValueError, TypeError, AttributeError, KeyError):
            pass
        self.changed += 1

    def _from_rows(self):
        """A song made with the old rows, as boxes."""
        seqs = dict(self.seqs())
        if not seqs:
            return {}
        first = min(seqs)
        clips, at = {}, 0
        for r in self._rows:
            pats = {int(k): v for k, v in r.get("pats", {}).items()}
            p = pats.get(first)
            length = max(1, int(r.get("repeat", 1))) * pattern_ticks(seqs[first], seqs[first].current if p is None else int(p))
            for s, pat in pats.items():
                if pat is not None:
                    clips.setdefault(s, []).append([at, length, max(0, min(PATTERNS - 1, int(pat)))])
            at += length
        return clips

    def save(self):
        try:
            os.makedirs(os.path.dirname(self.path()), exist_ok=True)
            with open(self.path() + ".new", "w") as fh:
                json.dump({"on": self.on, "loop": self.loop, "rows": self._rows,
                           "timeline": {str(k): v for k, v in self.clips.items()}}, fh)
            os.replace(self.path() + ".new", self.path())
        except OSError as ex:
            print("song: couldn't save (%s)" % ex, flush=True)

    # ---- changes

    def total(self):
        """The song's length in ticks: to the end of the measure the last box ends in."""
        end = max((s + n for boxes in self.clips.values() for s, n, _ in boxes), default=0)
        return -(-end // MEASURE) * MEASURE

    def edit(self, do, slot, start, to_slot=None, to=None, length=None, pat=0):
        """put a box, take one off, or set one (somewhere else, another length or pattern)."""
        clips = {k: [list(b) for b in v] for k, v in self.clips.items()}
        if do in ("take", "set"):
            clips[slot] = [b for b in clips.get(slot, []) if b[0] != start]
        if do in ("put", "set"):
            to_slot = slot if to_slot is None else to_slot
            at = max(0, min(LONGEST, start if to is None else to))
            clips[to_slot] = place(clips.get(to_slot, []), at, max(1, min(LONGEST, length)), max(0, min(PATTERNS - 1, pat)))
        self.clips = clips                 # (a new set each time: the playing side never sees one half changed)
        self.changed += 1
        self.save()

    def rearrange(self, off, on):
        """Several at once: off [(slot, start)] are taken away, then on [(slot, start, length, pattern)] are put."""
        clips = {k: [list(b) for b in v if (k, b[0]) not in set(off)] for k, v in self.clips.items()}
        for slot, start, length, pat in on:
            clips[slot] = place(clips.get(slot, []), max(0, min(LONGEST, start)), max(1, min(LONGEST, length)), pat)
        self.clips = clips
        self.changed += 1
        self.save()

    def toggle(self):
        self.on = not self.on
        self._ready = False
        if not self.on:
            for _, q in self.seqs():
                q.clips = None
                with q.lock:
                    q.silent, q.queued_silent = False, None
        self.changed += 1
        self.save()

    def toggle_loop(self):
        self.loop = not self.loop
        self.finished = False
        self.changed += 1
        self.save()

    # ---- every frame

    def any_boxes(self):
        return any(self.clips.values())

    def arm(self):
        """Hand each sequencer its boxes (song on, and something on the timeline), or take them back."""
        on = self.on and self.any_boxes()
        round_ = self.total() if on and self.loop else 0
        for s, q in self.seqs():
            q.clips = (tuple(tuple(b) for b in self.clips.get(s, ())), round_) if on else None

    def show_first(self):
        """Stopped: each instrument is on its first box's pattern."""
        for s, q in self.seqs():
            boxes = self.clips.get(s)
            if boxes:
                q.choose_pattern(boxes[0][2], False)
        self.e.seq_changed()

    def tick(self):
        e = self.e
        if e.song != self._name:
            self.load()
        playing = e.playing
        self.arm()
        if not (self.on and self.any_boxes()):
            self.finished, self._was_playing, self._ready = False, playing, False
            return
        e.end_limit = None
        if not playing:
            if self._was_playing or not self._ready:
                self.show_first()
                for _, q in self.seqs():
                    q.silent = False
            self._ready, self.finished = True, False
        else:
            self._ready = False
            if not self.loop and e.seq_clock >= self.total() * e.frames_per_beat() / TICKS:
                self.finished = True
        self._was_playing = playing
