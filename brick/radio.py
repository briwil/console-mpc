"""Internet radio for the sample lists (FROM RADIO): the station lists come from radio-browser.info (a free, open
directory of stations, no key), and a tuned station is recorded by ffmpeg into memory (the last RECORD seconds at most).
The song screen (songs.py) plays that recording in short windows and cuts the piece you mark, as it does for a FLAC."""
import json
import os
import time
import wave

SERVERS = ("de1", "nl1", "at1")
RATE, CHANNELS, BYTES = 44100, 2, 2
FRAME = CHANNELS * BYTES
WINDOW = 6.0                                     # the song screen plays the station in windows of this many seconds
RECORD = 180.0                                   # seconds kept: the recording stops there (3 minutes)
FOLDER = "From radio"
TOP = 40                                         # how many genres, countries and stations a list holds


CMD, OUT = "/tmp/console-radio-cmd.json", "/tmp/console-radio-out.json"
RAW, STATE = "/tmp/console-radio.raw", "/tmp/console-radio.state"
_n = [0]


def _why(text):
    """Why a request failed, kept in radio-error.txt next to Console's files (for whoever looks)."""
    try:
        with open(os.path.join(os.environ.get("CONSOLE_HOME", "/tmp"), "radio-error.txt"), "a") as fh:
            fh.write(text + "\n")
    except OSError:
        pass


def _send(**cmd):
    """One request to the helper (radiod.py, started by run.sh: Console can't start programs itself): its number."""
    _n[0] += 1
    cmd["id"] = "%d-%d" % (os.getpid(), _n[0])
    with open(CMD + ".tmp", "w") as fh:
        json.dump(cmd, fh)
    os.replace(CMD + ".tmp", CMD)
    return cmd["id"]


def _get(path):
    """The JSON the directory gives for path, or None (no network, or no helper)."""
    if os.environ.get("RADIO_DIRECT"):                 # (the Radio app: it may start curl itself)
        import radiod
        r = radiod.fetch(path)
        if r.get("ok"):
            return r["data"]
        _why(str(r.get("error", "")))
        return None
    want = _send(op="get", path=path)
    until = time.time() + 40
    while time.time() < until:
        try:
            with open(OUT) as fh:
                r = json.load(fh)
            if r.get("id") == want:
                if r.get("ok"):
                    return r["data"]
                _why(str(r.get("error", "")))
                return None
        except (OSError, ValueError):
            pass
        time.sleep(0.1)
    _why("no answer from the radio helper (radiod.py): is it running?")
    return None


def _q(text):
    from urllib.parse import quote
    return quote(str(text), safe="")


NOT_GENRES = {"radio", "fm", "am", "music", "internet", "web", "online", "stream", "streaming", "free", "live", "station", "hd",
              "uk", "usa", "us", "u.s.a", "america", "american", "european", "europe", "asia", "africa", "latin", "world", "various",
              "local", "national", "regional", "public", "community", "mp3", "aac", "hits", "top 40", "top40", "best", "new", "24/7"}


def genres():
    """[(name, stations)] the biggest genres: the directory's tags are free text, so countries, languages and the like are left out."""
    d = _get("tags?order=stationcount&reverse=true&hidebroken=true&limit=300")
    if d is None:
        return None
    skip = set(NOT_GENRES)
    for path in ("countries?limit=400", "languages?limit=400"):
        for x in _get(path) or ():
            name = str(x.get("name", "")).strip().lower()
            skip.add(name)
            skip.add(str(x.get("iso_3166_1", "")).strip().lower())
            if "countries" in path:
                skip.update(w for w in name.replace("-", " ").split() if len(w) > 3)      # ("united", "states", "kingdom", "zealand" ...)
    rows = []
    for x in d:
        n = str(x.get("name", "")).strip()
        low = n.lower()
        if not n or not n.isascii() or len(n) < 3 or len(n) > 20 or low in skip or not n[0].isalpha():
            continue
        if any(w in skip and len(w) > 3 for w in low.split()):       # ("new zealand", "south africa", "united states")
            continue
        rows.append((n, int(x.get("stationcount", 0))))
    return rows[:TOP]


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
    """A station recorded as it plays (by the helper): 16 bit stereo, 44.1 kHz, in a file in /tmp."""

    def __init__(self, station):
        self.station = station
        for f in (STATE, RAW):                           # (what an earlier station left)
            try:
                os.remove(f)
            except OSError:
                pass
        _send(op="tune", url=station["url"])

    @property
    def state(self):
        try:
            with open(STATE) as fh:
                return fh.read().strip()
        except OSError:
            return "running"

    @property
    def done(self):
        return self.state in ("done", "failed", "stopped")

    @property
    def failed(self):
        return self.state == "failed"

    def stop(self):
        _send(op="stop")

    def seconds(self):
        try:
            return os.path.getsize(RAW) / float(RATE * FRAME)
        except OSError:
            return 0.0

    def slice(self, out, a, b):
        """The piece from a to b seconds, as a WAV file: True when it is written."""
        i = int(max(0.0, a) * RATE) * FRAME
        j = int(max(0.0, b) * RATE) * FRAME
        try:
            with open(RAW, "rb") as fh:
                fh.seek(i)
                part = fh.read(j - i)
        except OSError:
            return False
        part = part[: len(part) // FRAME * FRAME]
        if len(part) < RATE * FRAME // 10:
            return False
        with wave.open(out, "wb") as w:
            w.setnchannels(CHANNELS)
            w.setsampwidth(BYTES)
            w.setframerate(RATE)
            w.writeframes(part)
        return True


# ------------------------------------------------------------------ favorites (shared by the Radio app and Console's FROM RADIO)
def _favfile():
    return os.path.join(os.environ.get("CONSOLE_HOME", "/userdata/console-brick"), "radio-favorites.json")


def favorites():
    """[{"name", "url", "codec", "bitrate", "where"}] in the order they were added."""
    try:
        with open(_favfile()) as fh:
            data = json.load(fh)
        return [x for x in data if isinstance(x, dict) and x.get("url") and x.get("name")]
    except (OSError, ValueError):
        return []


def is_favorite(station):
    return any(f["url"] == station.get("url") for f in favorites())


def toggle_favorite(station):
    """Adds the station to the favorites, or takes it out: True when it is a favorite now."""
    favs = favorites()
    keep = [f for f in favs if f["url"] != station.get("url")]
    now = len(keep) == len(favs)
    if now:
        keep.append({k: station.get(k, "") for k in ("name", "url", "codec", "bitrate", "where")})
    try:
        with open(_favfile() + ".tmp", "w") as fh:
            json.dump(keep, fh)
        os.replace(_favfile() + ".tmp", _favfile())
    except OSError as ex:
        _why("favorites: %s" % ex)
        return not now
    return now
