"""The metronome and the count-in (SETTINGS). It clicks while you record, on the tape or into a pattern, and while the sequencer
page plays. It is heard, never recorded. The clicks themselves are made in brick/jack_brick.c, counted in the sound's own frames."""
import ctypes
import json
import os
import time

SAVE = os.path.join(os.environ.get("CONSOLE_HOME", "/userdata/console-brick"), "metronome.json")
COUNTS = (0, 1, 2, 4)                            # COUNT IN: off, or this many bars first
EARLY = 0.016                                    # seconds from asking for play to the first frame of it


class Click:
    def __init__(self, sound):
        self.sound, self.e = sound, sound.e
        self.on, self.vol, self.count = False, 60, 0
        self.counting = None                     # a count-in: {"end": when, "then": what to do, "start": its first frame}
        self.sent, self.stood, self.last_start = None, 0, 0
        try:
            with open(SAVE) as fh:
                d = json.load(fh)
            self.on, self.vol = bool(d.get("on")), max(0, min(100, int(d.get("vol", 60))))
            self.count = d.get("count") if d.get("count") in COUNTS else 0
        except (OSError, ValueError, TypeError, AttributeError):
            pass
        try:
            lib = ctypes.CDLL(os.environ["CONSOLE_LIBJACK"])
            self.lib = lib.brick_metro
            self.lib.argtypes = [ctypes.c_int, ctypes.c_float, ctypes.c_double, ctypes.c_int, ctypes.c_double, ctypes.c_void_p]
            self.lib.restype = None
        except (KeyError, OSError, AttributeError) as err:
            self.lib = None
            print("metronome: no clicks (%s)" % err)

    def save(self):
        try:
            with open(SAVE + ".new", "w") as fh:
                json.dump({"on": self.on, "vol": self.vol, "count": self.count}, fh)
            os.replace(SAVE + ".new", SAVE)
        except OSError:
            pass

    # ---- the settings
    def toggle(self):
        self.on = not self.on
        self.save()

    def louder(self, way):
        self.vol = max(0, min(100, self.vol + 5 * way))
        self.save()

    def step_count(self, way):
        self.count = COUNTS[(COUNTS.index(self.count) + way) % len(COUNTS)]
        self.save()

    # ---- the count-in
    def count_in(self, then):
        """Clicks the bars that are set, then does it. False: none is set (or something is playing)."""
        e = self.e
        if self.cancel():
            return True
        if not self.count or self.counting or e.playing or self.lib is None:
            return False
        beats = self.count * max(1, int(round(e.bar_beats())))
        start = e.core.now() + 2048
        self.counting = {"then": then, "beats": beats, "start": start, "end": start + beats * e.frames_per_beat()}
        self.tick()
        return True

    def cancel(self):
        """Play or stop during a count-in: never mind it. True if there was one."""
        if not self.counting:
            return False
        self.counting = None
        self.tick()
        return True

    def left(self):
        """Beats still to go."""
        c = self.counting
        if not c:
            return 0
        gone = (self.e.core.now() - c["start"]) / self.e.frames_per_beat()
        return max(1, min(c["beats"], c["beats"] - int(gone)))

    # ---- every frame
    sequencer = staticmethod(lambda: False)      # (main.py: a sequencer page is up; it clicks there without recording too)

    def follow(self):
        """Play has just been asked for: the click is told as soon as the first frame is known, to be there on beat one."""
        until = time.monotonic() + 0.02
        while self.on and self.sched().start_frame == self.last_start and time.monotonic() < until:
            time.sleep(0.0005)
        self.tick()

    def tick(self):
        e, core = self.e, getattr(self.e, "core", None)
        if self.lib is None or core is None:
            return
        want = None
        if not e.playing:
            self.last_start = getattr(self.sched(), "start_frame", 0)
            self.stood = e.pos                   # where the tape is when play starts
        c = self.counting
        if c:
            to_go = (c["end"] - core.now()) / core.rate - EARLY
            if to_go < 0.05:                     # the last moment: wait for it here, the screen's own pace is too rough
                if to_go > 0:
                    time.sleep(to_go)
                self.counting = None
                c["then"]()
            else:
                want = (c["start"], round(e.frames_per_beat(), 6), max(1, int(round(e.bar_beats()))))
        elif self.on and e.playing and (e.recording or self.sound.live.on or self.sequencer()):
            sched = self.sched()
            if sched is not None and sched.playing:
                bar = max(1, int(round(e.bar_beats())))
                fpb = e.frames_per_beat()
                start = sched.start_frame
                if e.recording:                  # the tape's own bars
                    whole = bar * fpb
                    at = core.now() - e.pos      # (rough: the two are not read at the same moment)
                    exact = sched.start_frame - self.stood
                    off = lambda x: abs((at - x + whole / 2) % whole - whole / 2)
                    start = exact if off(exact) < 1500 else self.sent[0] if self.sent and off(self.sent[0]) < 1500 else at
                    start -= whole * max(0, -((core.now() - start) // whole))
                want = (start, round(fpb, 6), bar)
        loud = self.vol / 100.0 * 0.5 * self.master()
        key = want and want + (loud,)
        if key != self.sent:
            self.sent = key
            if want:
                self.lib(1, loud, want[1], want[2], want[0], ctypes.cast(core.lib.core_now, ctypes.c_void_p))
            else:
                self.lib(0, 0.0, 0.0, 1, 0.0, None)

    def master(self):
        """The volume the rest is heard at."""
        try:
            v = float(self.e.phones_volume)
            return v * v
        except (TypeError, ValueError, AttributeError):
            return 1.0

    def sched(self):
        return getattr(getattr(self.e, "bridge", None), "sched", None)
