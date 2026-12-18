"""MrSample's song screen. Pushing a FLAC in MrSample's sample list opens it here instead of choosing it: the cover, play /
pause, wind, an in and an out point, and START saves that piece as a WAV in /userdata/console-samples/From songs and loads
it into MrSample. MrSample plays the song itself (it reads FLAC); the piece is cut with libflacslice.so (flacslice.c,
which holds dr_flac, public domain). The screen is drawn by the viewer (rollview.Deck)."""
import ctypes
import os
import re
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = "/tmp/console-deck.json"
OUT = "/userdata/console-samples/From songs"
EXTS = ("wav", "mp3", "flac", "aif", "aiff")
NOTE = 60                                    # MrSample's own pitch for the sample
LONGEST = 180.0                              # the longest piece that can be saved, in seconds
_lib = [None]
_art = [0]


def lib():
    if _lib[0] is None:
        so = ctypes.CDLL(os.path.join(HERE, "libflacslice.so"))
        so.fs_info.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int, ctypes.POINTER(ctypes.c_int)]
        so.fs_slice.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_double, ctypes.c_double]
        _lib[0] = so
    return _lib[0]


def info(path, art_path):
    """{"rate", "channels", "bits", "seconds", "title", "artist", "album", "art"} or None."""
    buf, kind = ctypes.create_string_buffer(2048), ctypes.c_int(0)
    if lib().fs_info(path.encode(), art_path.encode(), buf, 2048, ctypes.byref(kind)):
        return None
    f = (buf.value.decode("utf-8", "replace").split("\n") + [""] * 7)[:7]
    return {"rate": int(f[0]), "channels": int(f[1]), "bits": int(f[2]), "seconds": float(f[3]),
            "title": f[4], "artist": f[5], "album": f[6], "art": art_path if kind.value else ""}


def clock(s):
    s = max(0, int(round(s)))
    return "%d:%02d" % (s // 60, s % 60)


def safe(text):
    """A file name from letters, digits, spaces and . _ -"""
    return re.sub(r"\s+", " ", re.sub(r"[^\w .-]", " ", text, flags=re.UNICODE)).strip(" .")[:60] or "SONG"


class Deck:
    active = False

    def __init__(self):
        self.lock = threading.Lock()

    # ------------------------------------------------------------ opening and leaving
    def open(self, T, d, param, idx, path, orig):
        _art[0] += 1
        art = "/tmp/console-deck-art-%d" % _art[0]
        meta = info(path, art)
        if meta is None or meta["seconds"] <= 0:
            T.say("CAN'T READ THIS FLAC", 3)
            d.set_param(param, idx)
            return False
        self.T, self.d, self.param, self.path, self.meta = T, d, param, path, meta
        self.orig_path = d.files[orig - 1] if 0 < orig <= len(d.files) else ""
        self.dur = meta["seconds"]
        self.base, self.t0, self.retrigger = 0.0, None, None
        self.mark_in = self.mark_out = None
        self.msg, self.msg_until = "", 0.0
        self.last_slice = None
        d.set_param(param, idx)
        if hasattr(d, "start_values"):
            d.start_values()                              # (loop off)
        self._raw("sample_start", "0")
        self.active = True
        return True

    def _raw(self, key, value):
        with self.d._lock:
            self.d._pending.append(("raw", key, value))

    def _say(self, text, seconds=3.0):
        self.msg, self.msg_until = text, time.monotonic() + seconds

    def leave(self):
        """Back to the instrument: the last piece saved is MrSample's sample, else what it had before."""
        if not self.active:
            return
        self.active = False
        self._stop()
        target = self.last_slice or self.orig_path
        self._choose(target)
        self._raw("sample_start", "0")
        self.T.say("SAMPLE: %s" % self.d.value_text(self.param), 2)

    def _choose(self, path):
        d = self.d
        n = d.files.index(path) + 1 if path in d.files else 0
        d.set_param(self.param, n)
        if hasattr(d, "start_values"):
            d.start_values()

    # ------------------------------------------------------------ playing
    @property
    def playing(self):
        return self.t0 is not None

    def pos(self):
        p = self.base + (time.monotonic() - self.t0) if self.t0 is not None else self.base
        return max(0.0, min(self.dur, p))

    def _start(self):
        self._raw("sample_start", "%.6f" % min(0.9995, self.base / self.dur))
        self.d.note_off(NOTE)
        self.d.note_on(NOTE, 100)
        self.t0 = time.monotonic()
        self.retrigger = None

    def _stop(self):
        if self.t0 is not None:
            self.base = self.pos()
            self.t0 = None
        self.retrigger = None
        self.d.note_off(NOTE)
        self.d.all_off()

    def play_pause(self):
        if self.playing:
            self._stop()
        else:
            if self.base >= self.dur - 0.2:
                self.base = 0.0
            self._start()

    def seek(self, seconds):
        was = self.pos()
        self.base = max(0.0, min(self.dur - 0.1, was + seconds))
        if self.playing:
            self.t0 = time.monotonic()
            self.retrigger = time.monotonic() + 0.15      # (a run of presses sounds once, where it ends)
            self.d.note_off(NOTE)

    def tick(self):
        if not self.active:
            return
        if self.retrigger is not None and time.monotonic() >= self.retrigger:
            self._start()
        elif self.playing and self.pos() >= self.dur - 0.05:
            self._stop()
            self.base = self.dur

    # ------------------------------------------------------------ in, out and saving
    def set_in(self):
        self.mark_in = self.pos()
        if self.mark_out is not None and self.mark_out <= self.mark_in + 0.05:
            self.mark_out = None
        self._say("IN  " + clock(self.mark_in))

    def set_out(self):
        here = self.pos()
        if self.mark_in is None or here <= self.mark_in + 0.05:
            self._say("SET THE IN POINT FIRST (X)")
            return
        self.mark_out = here
        self._say("OUT  " + clock(here))

    def save(self):
        if self.mark_in is None or self.mark_out is None:
            self._say("MARK IN (X) AND OUT (Y) FIRST")
            return
        a, b = self.mark_in, self.mark_out
        if b - a > LONGEST:
            self._say("TOO LONG: %d SECONDS AT MOST" % LONGEST)
            return
        name = "%s %s-%s.wav" % (safe(self.meta["title"] or os.path.splitext(os.path.basename(self.path))[0]),
                                 clock(a).replace(":", "m") + "s", clock(b).replace(":", "m") + "s")
        os.makedirs(OUT, exist_ok=True)
        out = os.path.join(OUT, name)
        if lib().fs_slice(self.path.encode(), out.encode(), a, b):
            self._say("COULDN'T SAVE IT")
            return
        import sampler
        d = self.d
        files = sampler.list_samples(EXTS)
        p = d.params[self.param]
        p.update(raw=[""] + files, steps=len(files), options=["-"] + [os.path.splitext(os.path.basename(f))[0].upper() for f in files])
        d.files = files
        self.last_slice = out
        self._choose(self.path)                           # (the song stays loaded: more pieces can be cut)
        self.orig_path = self.orig_path if self.orig_path in files else ""
        self._say("SAVED: " + name[:-4].upper(), 4.0)

    # ------------------------------------------------------------ what the viewer draws
    def state(self):
        if not self.active:
            return None
        m = self.meta
        return {"title": m["title"] or os.path.splitext(os.path.basename(self.path))[0], "artist": m["artist"], "album": m["album"],
                "art": m["art"], "dur": round(self.dur, 1), "pos": round(self.pos() * 4) / 4.0 if self.playing else round(self.pos(), 2),
                "playing": self.playing, "in": self.mark_in, "out": self.mark_out,
                "msg": self.msg if time.monotonic() < self.msg_until else "",
                "info": "FLAC %.1f KHZ %d BIT" % (m["rate"] / 1000.0, m["bits"])}

    def press(self, c):
        do = c.get("do")
        if do == "play":
            self.play_pause()
        elif do == "seek":
            self.seek(float(c.get("d", 0)))
        elif do == "in":
            self.set_in()
        elif do == "out":
            self.set_out()
        elif do == "save":
            self.save()
        elif do == "back":
            self.leave()


DECK = Deck()


def install(T):
    """MrSample's sample list: a FLAC opens the song screen (once)."""
    cls = type(T.sbrowse)
    if getattr(cls, "_brick_songs", False):
        return
    push = cls.push

    def brick_push(self):
        try:
            if self.stage == "files" and self.single and self.entries and self.entries[self.pick][1] == "file":
                idx = self.entries[self.pick][2]
                path = self.drums.files[idx - 1]
                if path.lower().endswith(".flac"):
                    orig = self.orig
                    self._cancel()
                    self._remember()
                    self.active = False                   # (not close(): that puts the old sample back)
                    DECK.open(self.T, self.drums, self.param, idx, path, orig)
                    return
        except Exception as ex:                           # noqa: BLE001 (the plain choice below still works)
            print("songs:", type(ex).__name__, ex, flush=True)
        push(self)

    cls.push, cls._brick_songs = brick_push, True
