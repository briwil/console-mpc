"""Internet radio for the sample lists (FROM RADIO): the station lists come from radio-browser.info (a free, open
directory of stations, no key), and a tuned station is recorded by ffmpeg into memory (the last RECORD seconds at most).
The song screen (songs.py) plays that recording in short windows and cuts the piece you mark, as it does for a FLAC."""
import json
import subprocess
import threading
import time
import wave

SERVERS = ("de1", "nl1", "at1")
RATE, CHANNELS, BYTES = 44100, 2, 2
FRAME = CHANNELS * BYTES
WINDOW = 6.0                                     # the song screen plays the station in windows of this many seconds
RECORD = 180.0                                   # seconds kept: the recording stops there (3 minutes)
FOLDER = "From radio"
TOP = 40                                         # how many genres, countries and stations a list holds


def _why(text):
    """Why a request failed, kept in radio-error.txt next to Console's files (for whoever looks)."""
    try:
        import os
        with open(os.path.join(os.environ.get("CONSOLE_HOME", "/tmp"), "radio-error.txt"), "a") as fh:
            fh.write(text + "\n")
    except OSError:
        pass


def _get(path):
    """The JSON the directory gives for path, or None (no network)."""
    for s in SERVERS:
        url = "https://%s.api.radio-browser.info/json/%s" % (s, path)
        try:
            r = subprocess.run(["curl", "-s", "-S", "-f", "-m", "12", "-A", "Console/1.0", url],
                               capture_output=True, timeout=20)
            if r.returncode:
                _why("%s: curl exit %d: %s" % (s, r.returncode, r.stderr.decode("utf-8", "replace").strip()[:200]))
                continue
            data = json.loads(r.stdout.decode("utf-8", "replace"))
            if isinstance(data, list):
                return data
            _why("%s: not a list" % s)
        except (OSError, ValueError, subprocess.SubprocessError) as ex:
            _why("%s: %s %s" % (s, type(ex).__name__, ex))
    return None


def _q(text):
    from urllib.parse import quote
    return quote(str(text), safe="")


def genres():
    """[(name, stations)] the biggest genres."""
    d = _get("tags?order=stationcount&reverse=true&hidebroken=true&limit=%d" % (TOP + 20))
    if d is None:
        return None
    rows = [(str(x.get("name", "")).strip(), int(x.get("stationcount", 0))) for x in d]
    return [(n, c) for n, c in rows if n and n.isascii() and len(n) < 22][:TOP]


def countries():
    d = _get("countries?order=stationcount&reverse=true&hidebroken=true&limit=%d" % TOP)
    if d is None:
        return None
    return [(str(x.get("name", "")).strip(), str(x.get("iso_3166_1", "")), int(x.get("stationcount", 0)))
            for x in d if x.get("name")]


def stations(tag=None, country=None):
    """The most listened stations (all, or one genre, or one country): [{"name", "url", "codec", "bitrate"}]."""
    q = "order=clickcount&reverse=true&hidebroken=true&limit=%d" % (TOP + 20)
    if tag:
        q += "&tagExact=true&tag=" + _q(tag)
    if country:
        q += "&countrycode=" + _q(country)
    d = _get("stations/search?" + q)
    if d is None:
        return None
    out, seen = [], set()
    for x in d:
        url = str(x.get("url_resolved") or "").strip()
        name = " ".join(str(x.get("name", "")).split())
        if not url.startswith("http") or not name or url in seen or x.get("hls"):
            continue
        seen.add(url)
        out.append({"name": name, "url": url, "codec": str(x.get("codec", "")).upper(), "bitrate": int(x.get("bitrate") or 0)})
    return out[:TOP]


class Recorder:
    """A station recorded as it plays: 16 bit stereo, 44.1 kHz, kept in memory."""

    def __init__(self, station):
        self.station = station
        self.data = bytearray()
        self.lock = threading.Lock()
        self.proc = None
        self.done = False
        self.failed = False
        self.t0 = time.monotonic()
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        cap = int(RECORD * RATE) * FRAME
        try:
            self.proc = subprocess.Popen(
                ["ffmpeg", "-loglevel", "quiet", "-reconnect", "1", "-reconnect_streamed", "1", "-reconnect_delay_max", "5",
                 "-rw_timeout", "15000000", "-i", self.station["url"], "-vn", "-ac", str(CHANNELS), "-ar", str(RATE),
                 "-f", "s16le", "-"], stdout=subprocess.PIPE, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            while len(self.data) < cap:
                chunk = self.proc.stdout.read(16384)
                if not chunk:
                    break
                with self.lock:
                    self.data += chunk[: cap - len(self.data)]
        except OSError:
            pass
        self.stop()
        self.failed = len(self.data) < RATE * FRAME          # (less than a second came: it never played)
        self.done = True

    def stop(self):
        p = self.proc
        if p is not None and p.poll() is None:
            try:
                p.kill()
            except OSError:
                pass

    def seconds(self):
        return len(self.data) / float(RATE * FRAME)

    def slice(self, out, a, b):
        """The piece from a to b seconds, as a WAV file: True when it is written."""
        i = int(max(0.0, a) * RATE) * FRAME
        j = int(max(0.0, b) * RATE) * FRAME
        with self.lock:
            part = bytes(self.data[i:j])
        if len(part) < RATE * FRAME // 10:
            return False
        with wave.open(out, "wb") as w:
            w.setnchannels(CHANNELS)
            w.setsampwidth(BYTES)
            w.setframerate(RATE)
            w.writeframes(part)
        return True
