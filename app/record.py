"""Recording what you play into the pattern (Select + X on an instrument's sound page): while the pattern plays, a face
button's note or drum lands on the nearest step, and a setting you turn is locked onto the step playing. It ends at Stop,
or when you leave the instrument's pages."""
import time

from sequence import synth_shown


class Live:
    def __init__(self, sound):
        self.sound, self.e = sound, sound.e
        self.on = False
        self._snapped, self._turned = False, 0.0

    def toggle(self):
        self.on, self._snapped = not self.on, False

    def off(self):
        self.on = self._snapped = False

    def _now(self):
        return self.on and self.e.playing and self.e.drums and self.e.slot is not None

    def _snapshot(self, seq):
        """One undo step for a whole pass (taken at its first note)."""
        if not self._snapped:
            self._snapped = True
            seq.snapshot()

    def note_on(self, note, velocity=100):
        """A synth's note. Returns what note_off wants back."""
        e, rec = self.e, None
        if self._now() and synth_shown(e):
            seq, frame = e.seq, e._heard_frame()
            self._snapshot(seq)
            step = seq.live_place(note, frame, e.frames_per_beat(), vel=velocity)
            rec = (step, seq.pattern.notes[step][note], frame, seq)
            e.seq_changed()
        e.note_on(note, velocity)
        return note, rec

    def note_off(self, held):
        note, rec = held
        e = self.e
        if rec and e.playing:                                  # a recorded note lasts as long as it was held
            _step, played, frame, seq = rec
            with seq.lock:
                frames = e.frames_per_beat() / seq.pattern.steps_per_beat(note)
                played.length = max(1, min(64, round((e._heard_frame() - frame) / frames)))
            e.seq_changed()
        e.note_off(note)

    def drum(self, lane, velocity=100, keep=False):
        """keep: how hard it was hit is recorded too (a pad that can tell)."""
        e = self.e
        if self._now() and not synth_shown(e):
            seq = e.seq
            self._snapshot(seq)
            i = seq.live_place(lane, e._heard_frame(), e.frames_per_beat())
            if keep:
                seq.lane(lane).steps[i].vel = max(1, min(127, velocity))
            e.seq_changed()
        e.hit(lane, velocity)

    def setting(self, param):
        """A setting was turned: the step playing gets it as a lock."""
        import autom
        e = self.e
        if not self._now():
            return
        d, seq = e.drums, e.seq
        if not d.lockable(param):
            return
        value = d.get_param(param)
        now = time.monotonic()
        if now - self._turned > 2.0:                           # one undo for a turn, not one for each click
            seq.snapshot()
        self._turned = now
        with seq.lock:
            pattern = seq.pattern
            span = pattern if synth_shown(e) else seq.lane(self.sound.lane)
            autom.record(seq, pattern, param, value, e._heard_frame(), e.frames_per_beat(), span.length, span.rate)
        e.seq_changed()
