"""The Sampler's SAMPLE page (between its sound page and the envelope): the 16 drums as boxes and, below them, the waveform of
the drum's sample with an IN and an OUT point. The drum plays only the part between them. The points are kept per file
(trims.json, in seconds of the first 12 s, which is all the Sampler plays), so they hold wherever the file is used, and
they are applied as the Sampler reads the file (read_wav). Runs inside Console (roll.py); the viewer draws it
(rollview.Wave). Console's own files are not changed."""
import json
import os
import sys
import threading

import numpy as np

STATE = "/tmp/console-wave.json"
TRIMS = os.environ.get("CONSOLE_TRIMS", "/userdata/console-trims.json")
COLUMNS = 472
FLAG = [False]
CUR = [0.0]                                   # the place on the waveform, in seconds
MSG = ["", 0.0]
_trims = {}
_peaks = {}
_orig = [None]


def _load():
    try:
        with open(TRIMS) as fh:
            got = json.load(fh)
        _trims.update({k: v for k, v in got.items() if isinstance(v, list) and len(v) == 2})
    except (OSError, ValueError):
        pass


def _save():
    try:
        with open(TRIMS + ".new", "w") as fh:
            json.dump(_trims, fh)
        os.replace(TRIMS + ".new", TRIMS)
    except OSError:
        pass


def _read(path):
    """The Sampler's own reading of a file, with the points applied."""
    x = _orig[0](path)
    t = _trims.get(path)
    if x is None or not t:
        return x
    import sampler
    a = int(max(0.0, t[0] or 0.0) * sampler.RATE)
    b = int(t[1] * sampler.RATE) if t[1] is not None else len(x)
    y = x[a:b]
    return np.ascontiguousarray(y, np.float32) if len(y) >= 2 else x


# ---------------------------------------------------------------- ATTACK: the Sampler has none, so it is added here
# One more setting per drum (after the Sampler's own, so saved kits and projects keep working). The attack is a fade in
# on the start of the drum's samples, made as they are loaded into the sound engine.
_keep = []                                    # (the engine reads a loaded sample later: the faded copies must stay)


def _ms(v):
    """The attack in milliseconds for a setting of 0-127 (up to half a second)."""
    return (max(0, v) / 127.0) ** 1.5 * 500


class _Fade:
    """Stands in for the sound library (or the core's queue for it) for one drum: its samples go in with the attack."""

    def __init__(self, lib, d, voice):
        self._lib, self._d, self._v = lib, d, voice

    def __getattr__(self, name):
        return getattr(self._lib, name)

    def sw_load(self, slot, ptr, n):
        import ctypes
        import sampler
        a = self._d.values[sampler.ALL + self._v] if len(self._d.values) > sampler.ALL + self._v else 0
        k = min(int(n), int(_ms(a) / 1000.0 * sampler.RATE))
        if not ptr or n < 2 or k < 2:
            return self._lib.sw_load(slot, ptr, n)
        x = np.ctypeslib.as_array((ctypes.c_float * int(n)).from_address(int(ptr))).copy()
        x[:k] *= np.linspace(0.0, 1.0, k, dtype=np.float32)
        _keep.append(x)
        del _keep[:-80]
        return self._lib.sw_load(slot, int(x.ctypes.data), int(n))


def _extend(d):
    """Gives a Sampler its ATTACK settings (settings ALL to ALL + 15, one per drum)."""
    import sampler
    if getattr(d, "_brick_attack", False) or len(getattr(d, "params", ())) != sampler.ALL:
        return
    d.params += [{"key": "attack%d" % (v + 1), "label": "ATTACK", "voice": v, "kind": "num"} for v in range(sampler.LANES)]
    with d._lock:
        d.param_count = d.engine_params = sampler.ALL + sampler.LANES
        d.init_values = list(d.init_values) + [0] * sampler.LANES
        d.values = list(d.values) + [0] * (d.param_count - len(d.values))
    d._brick_attack = True


def _patch_sampler(sampler):
    cls = sampler.Sampler
    if getattr(cls, "_brick_attack_class", False):
        return
    init, pages, value_text, _set = cls.__init__, cls.pages, cls.value_text, cls._set

    def __init__(self):
        init(self)
        if getattr(self, "available", False):
            _extend(self)

    def new_pages(self, voice):
        out = pages(self, voice)
        if getattr(self, "_brick_attack", False) and out:
            v = max(0, min(sampler.LANES - 1, voice))
            out = [(out[0][0], list(out[0][1]) + [sampler.ALL + v])] + list(out[1:])
        return out

    def new_value_text(self, param, v=None):
        if param >= sampler.ALL:
            v = self.get_param(param) if v is None else v
            ms = _ms(v)
            return "OFF" if v == 0 else "%d MS" % round(ms)
        return value_text(self, param, v)

    def new_set(self, lib, index, value):
        if getattr(self, "_brick_attack", False) and index < sampler.SOLO:
            if sampler.ALL <= index < sampler.ALL + sampler.LANES:      # a new attack: the drum's samples go in again
                v = index - sampler.ALL
                for w in range(sampler.SAMPLES):
                    p = sampler.sample_param(v, w)
                    _set(self, _Fade(lib, self, v), p, self.values[p])
                return
            if sampler.is_sample(index):
                lib = _Fade(lib, self, sampler.sample_slot(index)[0])
        _set(self, lib, index, value)

    cls.__init__, cls.pages, cls.value_text, cls._set = __init__, new_pages, new_value_text, new_set
    cls._brick_attack_class = True


def install(T):
    """Once: the points are applied as files are read, the sound page loses its small waveform (it is on this page),
    and the Sampler gets an ATTACK."""
    sampler = sys.modules.get("sampler")
    if sampler is None or _orig[0] is not None:
        return
    _load()
    _orig[0] = sampler.read_wav
    sampler.read_wav = _read
    sp = sys.modules.get("soundpage")
    if sp is not None and hasattr(sp, "_small_wave"):
        sp._small_wave = lambda d, voice: None
    _patch_sampler(sampler)
    try:                                       # (a Sampler that is already running)
        for m in list(getattr(T.engine.drums, "_machines", {}).values()):
            if isinstance(m, sampler.Sampler) and getattr(m, "available", False):
                _extend(m)
    except Exception as ex:                    # noqa: BLE001
        print("wavepage:", type(ex).__name__, ex, flush=True)


def _sampler(T):
    e = T.engine
    d = e.drums if e and e.slot is not None and e.slots[e.slot] else None
    return d if d is not None and getattr(d, "id", "") == "sampler" and getattr(d, "available", False) else None


def available(T):
    return _sampler(T) is not None


def up(T):
    return FLAG[0] and available(T)


def show(T, on):
    FLAG[0] = bool(on)


def _say(text, seconds=3.0):
    import time
    MSG[0], MSG[1] = text, time.monotonic() + seconds


def _shape(path):
    """(seconds, [min, max per column, -100..100]) of the file, whole (the Sampler's first 12 s)."""
    if path not in _peaks:
        import sampler
        x = _orig[0](path) if _orig[0] else None
        if x is None or not len(x):
            _peaks[path] = (0.0, [])
        else:
            n = len(x)
            edges = np.linspace(0, n, COLUMNS + 1).astype(int)
            out = []
            for a, b in zip(edges[:-1], edges[1:]):
                part = x[a:max(b, a + 1)]
                out += [int(round(float(part.min()) * 100)), int(round(float(part.max()) * 100))]
            _peaks[path] = (n / float(sampler.RATE), out)
    return _peaks[path]


def state(T):
    import time
    d = _sampler(T)
    if d is None or not FLAG[0]:
        return None
    import sampler
    voice = int(getattr(T, "drum_voice", 0) or 0)
    path = d.wave_path(voice) if hasattr(d, "wave_path") else None
    dur, peaks = _shape(path) if path else (0.0, [])
    CUR[0] = max(0.0, min(dur, CUR[0]))
    t = _trims.get(path) if path else None
    return {"voice": voice, "filled": [bool(d.get_param(sampler.sample_param(v))) for v in range(sampler.LANES)],
            "name": d.sample_name(voice) if path else "EMPTY", "dur": round(dur, 3), "peaks": peaks,
            "in": t[0] if t else None, "out": t[1] if t else None, "cur": round(CUR[0], 3),
            "msg": MSG[0] if time.monotonic() < MSG[1] else ""}


def _reload(T, d, path):
    """Every drum that has the file plays its new part: the file is read again."""
    import sampler
    d._cache.clear()
    for i in range(d.param_count):
        if sampler.is_sample(i) and 0 < d.values[i] <= len(d.files) and d.files[d.values[i] - 1] == path:
            d.set_param(i, d.values[i])


def _hit(T, d):
    voice = int(getattr(T, "drum_voice", 0) or 0)
    threading.Timer(0.12, T.engine.hit, (voice, 110)).start()      # (after the new part is in)


def press(T, c):
    d = _sampler(T)
    if d is None or not FLAG[0]:
        return
    voice = int(getattr(T, "drum_voice", 0) or 0)
    path = d.wave_path(voice)
    do = c.get("do")
    if not path:
        _say("THIS DRUM HAS NO SAMPLE: A ON ITS BOX")
        return
    dur = _shape(path)[0]
    if do == "move":
        CUR[0] = max(0.0, min(dur, CUR[0] + float(c.get("d", 0)) * dur / 240.0))
    elif do == "hit":
        T.engine.hit(voice, 110)
    elif do in ("in", "out"):
        a, b = _trims.get(path) or [0.0, None]
        a = a or 0.0
        if do == "in":
            a = CUR[0]
            if b is not None and b <= a + 0.02:
                b = None
        else:
            if CUR[0] <= a + 0.02:
                _say("PUT THE IN POINT BEFORE THE OUT POINT")
                return
            b = CUR[0]
        _trims[path] = [round(a, 3), None if b is None else round(b, 3)]
        _save()
        _reload(T, d, path)
        _hit(T, d)
        _say("%s  %.2f S" % (do.upper(), CUR[0]))
    elif do == "clear":
        if path in _trims:
            del _trims[path]
            _save()
            _reload(T, d, path)
        _say("WHOLE SAMPLE AGAIN")
