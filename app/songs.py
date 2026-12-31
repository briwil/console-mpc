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
WINDOW = 12.0                                # the drum Sampler holds 12 seconds of a sample: the song is played in 12 s windows
WIN = ("/tmp/console-deck-a.wav", "/tmp/console-deck-b.wav")     # (the window being heard, written alternately)
_lib = [None]
_art = [0]


def out_dir():
    """Where the pieces go: From songs, in the first sample folder."""
    try:
        import sampler
        dirs = [d for d in sampler.sample_dirs() if d]
        if dirs:
            return os.path.join(dirs[0], "From songs")
    except Exception:                                    # noqa: BLE001
        pass
    return OUT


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


MAXNAME = 40
LETTERS = re.compile(r"^[\w .\-]$", re.UNICODE)


class Namer:
    """Typing the piece's name (the viewer's keyboard shows it, as it does a project's name: same calls as Console's menu)."""
    title, mode, open, piece_namer = "NAME THE PIECE", "name", True, True

    def __init__(self, deck, text):
        self.deck, self.name, self.msg = deck, list(text[:MAXNAME]), ""
        self.cursor = len(self.name)

    def char(self, ch):
        if LETTERS.match(ch) and len(self.name) < MAXNAME:
            self.name.insert(self.cursor, ch)
            self.cursor += 1

    def delete(self, i):
        if 0 <= i < len(self.name):
            del self.name[i]
            self.cursor = min(self.cursor - (1 if i < self.cursor else 0), len(self.name))

    def name_key(self, do):
        if do in ("LEFT", "BAR_LEFT"):
            self.cursor = max(0, self.cursor - 1)
        elif do in ("RIGHT", "BAR_RIGHT"):
            self.cursor = min(len(self.name), self.cursor + 1)
        elif do == "FILE":                                 # never mind
            self.deck.namer = None
        elif do in ("PLAY", "HOME"):
            if not "".join(self.name).strip(" ."):
                self.msg = "TYPE A NAME"
                return
            self.deck.namer = None
            self.deck.finish("".join(self.name))


class Deck:
    active = False
    namer = None
    radio = None
    want = False
    window = WINDOW
    holding = False
    target = 0                                # the radio: the drum box the next piece goes into
    focus = False                             # and whether left / right pick the box (X) or wind the station

    def __init__(self):
        self.lock = threading.Lock()

    # ------------------------------------------------------------ opening and leaving
    def open(self, T, d, param, idx, path, orig, voice=None, which=0, radio=None):
        """voice None: MrSample (idx: the song's place in its list). A number: that drum of the Sampler, which can't
        play a FLAC itself: it hears 12 s windows cut to a WAV (idx: the sample number the drum had)."""
        _art[0] += 1
        art = "/tmp/console-deck-art-%d" % _art[0]
        self.holding = False
        self.target, self.focus = (voice or 0), False
        self.radio, self.want = radio, False              # (radio: a station being recorded, in place of a FLAC)
        self.window = WINDOW
        if radio is not None:
            import radio as radiomod
            self.window = radiomod.WINDOW
            st = radio.station
            meta = {"rate": radiomod.RATE, "channels": 2, "bits": 16, "seconds": 0.0, "title": st["name"], "artist": st.get("where", ""),
                    "album": "", "art": "", "info": " ".join(x for x in (st.get("codec", ""), "%dK" % st["bitrate"] if st.get("bitrate") else "") if x)}
            path = st["url"]
        else:
            meta = info(path, art)
        if meta is None or (radio is None and meta["seconds"] <= 0):
            T.say("CAN'T READ THIS FLAC", 3)
            if voice is None:
                d.set_param(param, idx)
            return False
        self.T, self.d, self.param, self.path, self.meta = T, d, param, path, meta
        self.voice, self.which, self.win_end, self.win = voice, which, 0.0, 0
        self.orig_path = d.files[orig - 1] if 0 < orig <= len(d.files) else ""
        self.dur = meta["seconds"]
        self.base, self.t0, self.retrigger = 0.0, None, None
        self.want = radio is not None                     # (a station plays as soon as a window of it is recorded)
        self.mark_in = self.mark_out = None
        self.msg, self.msg_until = "", 0.0
        self.last_slice = None
        self.namer = None
        if voice is None:
            d.set_param(param, idx)
            if hasattr(d, "start_values"):
                d.start_values()                          # (loop off)
            self._raw("sample_start", "0")
        else:                                             # (the window goes last in the list, so no number moves)
            import sampler
            self.start_was = d.get_param(voice * sampler.PER + 3)
            d.set_param(voice * sampler.PER + 3, 0)       # (START would play the window from further in)
            self.extra = {}                               # (so would an attack, IN and OUT: ATTACK on the Brick; the MPC's TRIM page too)
            for k in range(max(0, (d.param_count - sampler.ALL) // sampler.LANES)):
                i = sampler.ALL + k * sampler.LANES + voice
                self.extra[i] = d.get_param(i)
                d.set_param(i, d.init_values[i] if i < len(d.init_values) else 0)
            d.files.append(WIN[0])
            d.solo(voice, self.which)
            self.assigned = ""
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
        self.namer = None
        self.want = False
        self._stop()
        if self.radio is not None:
            self.radio.stop()
        target = self.last_slice or self.orig_path
        if self.voice is not None:
            import sampler
            d = self.d
            self._choose(target)                           # (the window comes off the end of the list)
            d.files[:] = [f for f in d.files if f not in WIN]
            d.solo(self.voice, None)
            d.set_param(self.voice * sampler.PER + 3, self.start_was)
            for i, was in self.extra.items():
                d.set_param(i, was)
            self.T.say("DRUM %d SAMPLE %d: %s" % (self.voice + 1, self.which + 1, d.sample_name(self.voice, self.which)), 3)
            return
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

    def _sound(self):
        """Plays the song from self.base."""
        if self.voice is None:
            self._raw("sample_start", "%.6f" % min(0.9995, self.base / self.dur))
            self.d.note_off(NOTE)
            self.d.note_on(NOTE, 100)
            return
        d = self.d
        end = min(self.dur, self.base + self.window)
        if self.radio is not None and end - self.base < self.window - 0.01 and not self.radio.done:
            return False                                   # (not recorded yet: tick tries again)
        self.win ^= 1
        d.files[-1] = WIN[self.win]
        if not self._cut(WIN[self.win], self.base, end):
            self._say("COULDN'T PLAY IT")
            return False
        n = len(d.files)
        d._cache.pop(n, None)
        d.set_param(self.param, n)
        self.T.engine.hit(self.voice, 110)
        self.win_end = end
        return True

    def _cut(self, out, a, b):
        """The piece a to b of the song (or the station) as a WAV file: True when it is written."""
        if self.radio is not None:
            return self.radio.slice(out, a, b)
        return not lib().fs_slice(self.path.encode(), out.encode(), a, b)

    def _hush(self):
        """Stops the sound: the drum gets its real sample back (loading cuts the window off)."""
        if self.voice is None:
            self.d.note_off(NOTE)
            return
        self._real()

    def _real(self):
        d = self.d
        path = self.last_slice or self.orig_path
        d.set_param(self.param, d.files.index(path) + 1 if path in d.files else 0)

    def _start(self):
        if self._sound() is False:
            self.t0 = None
            self.want = self.radio is not None and not self.radio.done
            return
        self.want = False
        self.t0 = time.monotonic()
        self.retrigger = None

    def _stop(self):
        if self.t0 is not None:
            self.base = self.pos()
            self.t0 = None
        self.retrigger = None
        self._hush()
        if self.voice is None:
            self.d.all_off()

    def play_pause(self):
        if self.playing or self.want:
            self.want = False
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
            self._hush()

    def tick(self):
        if not self.active:
            return
        if self.radio is not None:
            self.dur = max(0.1, self.radio.seconds())
            if self.holding and self.mark_in is not None and self.pos() >= self.mark_in + WINDOW:
                self.grab_end()                           # (held the longest it can be: saved)
            if self.radio.done and self.radio.failed:
                self._say("THE STATION WON'T PLAY", 4.0)
                self.leave()
                return
            if self.want and not self.playing and (self.dur >= self.base + self.window or self.radio.done):
                self._start()
                return
            if self.playing and self.voice is not None and self.pos() >= self.win_end - 0.03:
                self.base = self.win_end                  # (the next window, when it is recorded)
                if self.dur >= self.base + self.window or (self.radio.done and self.dur > self.base + 0.1):
                    self._start()
                elif self.radio.done:
                    self._stop()
                    self.base = self.dur
                else:
                    self.t0 = None
                    self.want = True
                return
            if self.retrigger is not None and time.monotonic() >= self.retrigger:
                self._start()
            return
        if self.retrigger is not None and time.monotonic() >= self.retrigger:
            self._start()
        elif self.playing and self.pos() >= self.dur - 0.05:
            self._stop()
            self.base = self.dur
        elif self.playing and self.voice is not None and self.pos() >= self.win_end - 0.03:
            self.base = self.win_end                      # (the Sampler: the next 12 seconds)
            self._start()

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

    def grab_start(self):
        """The radio: A goes down, and the piece starts where the station is now."""
        if self.radio is None or self.namer is not None or self.holding:
            return
        self.holding = True
        self.mark_in, self.mark_out = self.pos(), None

    def grab_end(self):
        """A let go: the piece up to here is saved at once (named for the station and the times), at most 12 seconds."""
        if not self.holding:
            return
        self.holding = False
        a = self.mark_in
        if a is None:
            return
        b = min(self.pos(), a + WINDOW)
        if b - a < 0.2:
            self.mark_in = None
            return
        self.mark_out = b
        self.cut = (a, b)
        was = self.playing or self.want
        self.finish("%s %s-%s" % (safe(self.meta["title"]), clock(a).replace(":", "m") + "s", clock(b).replace(":", "m") + "s"))
        if was and self.active:
            self.want = True                              # (the station goes on playing)
        self.target = (self.target + 1) % 16              # (and the next box is ready)

    def save(self):
        if self.mark_in is None or self.mark_out is None:
            self._say("MARK IN (X) AND OUT (Y) FIRST")
            return
        a, b = self.mark_in, self.mark_out
        most = LONGEST if self.voice is None else WINDOW
        if b - a > most:
            self._say("TOO LONG: %d SECONDS AT MOST" % most)
            return
        text = "%s %s-%s" % (safe(self.meta["title"] or os.path.splitext(os.path.basename(self.path))[0]),
                             clock(a).replace(":", "m") + "s", clock(b).replace(":", "m") + "s")
        self.cut = (a, b)
        self._stop()
        self.namer = Namer(self, text)                    # (the name to give it: the song and the times, to change)

    def finish(self, text):
        """The name is typed: the piece is cut and saved."""
        a, b = self.cut
        name = safe(text) + ".wav"
        folder = out_dir()
        if self.radio is not None:
            folder = os.path.join(os.path.dirname(folder), "From radio")
        os.makedirs(folder, exist_ok=True)
        k = 2
        while os.path.exists(os.path.join(folder, name)):          # (never over a piece that is there)
            name = "%s %d.wav" % (safe(text), k)
            k += 1
        out = os.path.join(folder, name)
        if not self._cut(out, a, b):
            self._say("COULDN'T SAVE IT")
            return
        import sampler
        d = self.d
        if self.voice is not None:
            self._saved(out, name)
            return
        files = sampler.list_samples(EXTS)
        p = d.params[self.param]
        p.update(raw=[""] + files, steps=len(files), options=["-"] + [os.path.splitext(os.path.basename(f))[0].upper() for f in files])
        d.files = files
        self.last_slice = out
        self._choose(self.path)                           # (the song stays loaded: more pieces can be cut)
        self.orig_path = self.orig_path if self.orig_path in files else ""
        self._say("SAVED: " + name[:-4].upper(), 4.0)

    def _saved(self, out, name):
        """The Sampler: the new file is in the list now, so every number after it has moved: each drum's samples are
        found again by name. The piece goes into the drum, in place of what it had."""
        import sampler
        d = self.d
        old = list(d.files)
        files = sampler.list_samples()
        d.files[:] = files + [WIN[self.win]]
        d._cache.clear()
        for i in range(d.param_count):
            v = d.values[i]
            if sampler.is_sample(i) and v > 0:
                p = old[v - 1] if v <= len(old) else ""
                now = (files.index(p) + 1) if p in files else 0
                if i != self.param and now != v:
                    d.set_param(i, now)
        tgt = self.target if self.radio is not None else self.voice
        if tgt == self.voice:
            self.last_slice = out
        else:                                             # (the radio: another drum's box: its sample is the piece; this one is as it was)
            d.set_param(sampler.sample_param(tgt, self.which), files.index(out) + 1 if out in files else 0)
            d.set_param(tgt * sampler.PER + 3, 0)         # (a new sample plays from its start, with the drum's other sample settings as new)
            for k in range(max(0, (d.param_count - sampler.ALL) // sampler.LANES)):
                i = sampler.ALL + k * sampler.LANES + tgt
                d.set_param(i, d.init_values[i] if i < len(d.init_values) else 0)
        self.orig_path = self.orig_path if self.orig_path in files else ""
        if self.playing:
            self.base, self.t0, self.retrigger = self.pos(), None, None
        self._hush()
        self._say("DRUM %d: %s" % (tgt + 1, name[:-4].upper()), 4.0)

    # ------------------------------------------------------------ what the viewer draws
    def state(self):
        if not self.active:
            return None
        m = self.meta
        return {"title": m["title"] or os.path.splitext(os.path.basename(self.path))[0], "artist": m["artist"], "album": m["album"],
                "art": m["art"], "dur": round(self.dur, 1), "pos": round(self.pos() * 4) / 4.0 if self.playing else round(self.pos(), 2),
                "playing": self.playing or self.want, "in": self.mark_in, "out": self.mark_out,
                "kind": "radio" if self.radio is not None else "song",
                "boxes": self._boxes(),
                "msg": self.msg if time.monotonic() < self.msg_until else "",
                "info": m["info"] if "info" in m else "FLAC %.1f KHZ %d BIT" % (m["rate"] / 1000.0, m["bits"])}

    def _boxes(self):
        """The radio's 16 drum boxes: which has a sample, the one the next piece goes into, and whether they are picked."""
        if self.radio is None:
            return None
        import sampler
        d = self.d
        filled = [bool(d.get_param(sampler.sample_param(v, self.which))) for v in range(16)]
        filled[self.voice] = bool(self.last_slice or self.orig_path)     # (this drum holds the station's window while it plays)
        return {"target": self.target, "focus": self.focus, "filled": filled}

    def press(self, c):
        do = c.get("do")
        if self.namer is not None:                         # (typing a name: the keyboard has the buttons)
            return
        if do == "play":
            self.play_pause()
        elif do == "seek":
            self.seek(float(c.get("d", 0)))
        elif do == "in":
            self.set_in()
        elif do == "out":
            self.set_out()
        elif do == "boxes" and self.radio is not None:
            self.focus = not self.focus                   # X: left / right pick the drum box, or wind the station
        elif do == "pick" and self.radio is not None:
            self.target = max(0, min(15, self.target + int(c.get("d", 0))))
        elif do == "grab":
            self.grab_start() if c.get("down") else self.grab_end()
        elif do == "save":
            self.save()
        elif do == "back":
            self.leave()


DECK = Deck()


def flacs():
    """The FLAC files in the sample folders."""
    import sampler
    found = set()
    for d in sampler.sample_dirs():
        for root, dirs, names in os.walk(d):
            dirs[:] = [x for x in dirs if not x.startswith(".")]
            found.update(os.path.join(root, n) for n in names if n.lower().endswith(".flac") and not n.startswith("."))
    return sorted(found)[:sampler.MAX_FILES]


def install(T):
    install_cls(type(vars(T.sbrowse).get("browser", T.sbrowse)))


def _station_row(st):
    """A station in a list: its name, and FAV when it is a favorite."""
    import radio
    return st["name"].upper()[:22 if radio.is_favorite(st) else 30] + ("  FAV" if radio.is_favorite(st) else "")


def install_cls(cls):
    """The sample lists: in MrSample a FLAC opens the song screen; in the Sampler's SAMPLE 1 / 2 list, FROM SONG is a row
    that lists the FLACs and opens the song screen for the drum (once). cls: Console's SampleBrowser."""
    if getattr(cls, "_brick_songs", False):
        return
    push, back, close, preview, remember, title, which_list, turn = (
        cls.push, cls.back, cls.close, cls._preview, cls._remember, cls.title, cls._which_list, cls.turn)

    def leave_songs(self):
        """Out of the song list: the sample list the browser had comes back."""
        if getattr(self, "songs", False):
            self.songs = False
            self._files, self._tree, self.root, self.folder = self._norm
    cls._leave_songs = leave_songs

    def brick_which_list(self):
        which_list(self)
        if not self.single and self.entries:
            n = getattr(self, "song_for", 0) + 1
            more = [("FROM SONG  > SAMPLE %d" % n, "song", None), ("FROM RADIO > SAMPLE %d" % n, "radio", None)]
            self.entries[-1:-1] = more[:1] if os.environ.get("CONSOLE_NO_RADIO") else more      # (the phone has no radio helper)
    cls._which_list = brick_which_list

    def brick_turn(self, delta):
        turn(self, delta)
        if self.stage == "which" and self.entries and self.entries[self.pick][1] == "which":
            self.song_for = self.entries[self.pick][2]     # (FROM SONG fills the sample you were last on)
            for k, (_l, kind, _v) in enumerate(self.entries):
                if kind in ("song", "radio"):
                    self.entries[k] = (("FROM SONG  > SAMPLE %d" if kind == "song" else "FROM RADIO > SAMPLE %d") % (self.song_for + 1), kind, None)
    cls.turn = brick_turn

    def brick_title(self):
        if self.stage == "radio":
            return ("D%d S%d RADIO %s" % (self.voice + 1, getattr(self, "song_for", 0) + 1, getattr(self, "rtitle", "")))[:27]
        if getattr(self, "songs", False):
            rel = os.path.relpath(self.folder, self.root) if self.folder != self.root else os.path.basename(self.root)
            return ("D%d S%d SONG %s" % (self.voice + 1, getattr(self, "song_for", 0) + 1, rel.upper()))[:27]
        return title(self)
    cls.title = brick_title

    def brick_preview(self):
        if not getattr(self, "songs", False):
            preview(self)
    cls._preview = brick_preview

    def brick_remember(self):
        if not getattr(self, "songs", False):
            remember(self)
    cls._remember = brick_remember

    def brick_close(self, keep):
        leave_songs(self)
        close(self, keep)
    cls.close = brick_close

    def radio_show(self, entries, title, pick=0):
        self.entries, self.rtitle, self.pick = entries, title, pick

    def radio_load(self, what, arg, title):
        """A station list (or genres, or countries) fetched in the background: a row of dots shows meanwhile."""
        import radio
        self._rtoken = getattr(self, "_rtoken", 0) + 1
        token = self._rtoken
        self.rstack.append((list(self.entries), self.pick, getattr(self, "rtitle", "")))
        radio_show(self, [("...", "rwait", None)], title)

        def work():
            try:
                if what == "genres":
                    got = radio.genres()
                    rows = [(n.upper(), "rtag", n) for n, _c in got or ()]
                elif what == "countries":
                    got = radio.countries()
                    rows = [(n.upper(), "rcountry", code) for n, code, _c in got or ()]
                else:
                    got = radio.stations(**arg)
                    rows = [(_station_row(x), "rstation", x) for x in got or ()]
            except Exception as ex:                       # noqa: BLE001
                print("radio:", type(ex).__name__, ex, flush=True)
                got, rows = None, []
            if token != self._rtoken or self.stage != "radio":
                return                                    # (backed out while it loaded)
            if got is None:
                self.T.say("NO INTERNET", 3)
                rows = [("NO INTERNET", "rwait", None)]
            elif not rows:
                rows = [("NOTHING FOUND", "rwait", None)]
            radio_show(self, rows, title)
        threading.Thread(target=work, daemon=True).start()
    cls._radio_load = radio_load

    def radio_open(self):
        """FROM RADIO: the top of the radio lists."""
        import sampler
        self._norm = (self._files, self._tree, self.root, self.folder)
        self.stage, self.rstack, self._rtoken = "radio", [], getattr(self, "_rtoken", 0) + 1
        self.which = getattr(self, "song_for", 0)
        self.param = sampler.sample_param(self.voice, self.which)
        self.orig = self.drums.get_param(self.param)
        radio_show(self, [("FAVORITES", "rfavs", None), ("TOP STATIONS", "rtop", None), ("GENRES", "rgenres", None), ("COUNTRIES", "rcountries", None)], "")

    def radio_push(self):
        import radio
        kind, val = self.entries[self.pick][1], self.entries[self.pick][2]
        label = self.entries[self.pick][0]
        if kind == "rfavs":
            self.rstack.append((list(self.entries), self.pick, getattr(self, "rtitle", "")))
            favs = radio.favorites()
            radio_show(self, [(_station_row(x), "rstation", x) for x in favs] or [("NONE YET", "rwait", None)], "FAVORITES")
        elif kind == "rtop":
            radio_load(self, "stations", {}, "TOP")
        elif kind == "rgenres":
            radio_load(self, "genres", None, "GENRES")
        elif kind == "rcountries":
            radio_load(self, "countries", None, "COUNTRIES")
        elif kind == "rtag":
            radio_load(self, "stations", {"tag": val}, label)
        elif kind == "rcountry":
            radio_load(self, "stations", {"country": val}, label)
        elif kind == "rstation":
            import radio
            voice, which, orig, drums = self.voice, self.which, self.orig, self.drums
            st = dict(val, where=val.get("where") or self.rtitle)
            self._rtoken += 1
            self._cancel()
            self.stage = "which"
            self.active = False
            DECK.open(self.T, drums, self.param, 0, st["url"], orig, voice, which, radio=radio.Recorder(st))

    def radio_fav(self):
        """X on a station in the radio lists: a favorite, or not (in FAVORITES the row goes when it is taken out)."""
        if self.stage != "radio" or not self.entries or self.entries[self.pick][1] != "rstation":
            return
        import radio
        st = self.entries[self.pick][2]
        now = radio.toggle_favorite(dict(st, where=st.get("where") or getattr(self, "rtitle", "")))
        if getattr(self, "rtitle", "") == "FAVORITES" and not now:
            del self.entries[self.pick]
            if not self.entries:
                self.entries = [("NONE YET", "rwait", None)]
            self.pick = min(self.pick, len(self.entries) - 1)
        else:
            self.entries[self.pick] = (_station_row(st), "rstation", st)
        self.T.say("FAVORITE" if now else "NOT A FAVORITE", 1)
    cls._radio_fav = radio_fav

    def radio_back(self):
        self._rtoken = getattr(self, "_rtoken", 0) + 1
        if self.rstack:
            entries, pick, title = self.rstack.pop()
            radio_show(self, entries, title, pick)
            return
        self.stage = "which"                               # (the top of the radio: back to SAMPLE 1 / 2 ...)
        self._which_list()
        self.pick = next((k for k, (_l, kind, v) in enumerate(self.entries) if kind == "radio"), 0)

    def brick_back(self):
        if self.stage == "radio":
            radio_back(self)
            return
        if getattr(self, "songs", False) and self.stage == "files" and self.folder == self.root:
            leave_songs(self)                              # (the top of the songs: back to SAMPLE 1 / 2 ...)
            self.stage = "which"
            self._which_list()
            self.pick = next((k for k, (_l, kind, v) in enumerate(self.entries) if kind == "song"), 0)
            return
        back(self)
    cls.back = brick_back

    def brick_push(self):
        try:
            if self.stage == "radio":
                if self.entries:
                    radio_push(self)
                return
            if self.stage == "which" and self.entries and self.entries[self.pick][1] == "radio":
                radio_open(self)
                return
            if self.stage == "which" and self.entries and self.entries[self.pick][1] == "song":
                found = flacs()
                if not found:
                    self.T.say("NO FLAC SONGS FOUND", 3)
                    return
                import sampler
                self._norm = (self._files, self._tree, self.root, self.folder)
                self._build(found)
                self.songs, self.stage = True, "files"
                self.which = getattr(self, "song_for", 0)
                self.param = sampler.sample_param(self.voice, self.which)
                self.orig = self.drums.get_param(self.param)
                self.folder = self.root
                self._list()
                self.pick = 0
                return
            if self.stage == "files" and self.entries and self.entries[self.pick][1] == "file":
                if getattr(self, "songs", False):
                    path = self._files[self.entries[self.pick][2] - 1]
                    voice, which, orig, drums = self.voice, self.which, self.orig, self.drums
                    self._cancel()
                    leave_songs(self)
                    self.active = False
                    DECK.open(self.T, drums, self.param, 0, path, orig, voice, which)
                    return
                if self.single:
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
