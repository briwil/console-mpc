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
MSG = ["", 0.0]
_trims = {}
_peaks = {}
_orig = [None]


def _load():
    try:
        with open(TRIMS) as fh:
            got = json.load(fh)
        _trims.update({k: v for k, v in got.items() if isinstance(v, list) and len(v) in (2, 3)})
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
    y = np.ascontiguousarray(y, np.float32) if len(y) >= 2 else x
    if len(t) > 2 and t[2]:                                  # NORMALIZE: the loudest point of the part reaches (nearly) full
        peak = float(np.abs(y).max()) if len(y) else 0.0
        if peak > 1e-4:
            y = np.ascontiguousarray(y * (0.97 / peak), np.float32)
    return y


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
    sampler.MAX_FILES = 60000                  # (4000 left out the later folders of a big library)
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
                if len(m.files) >= 4000:
                    m.files = sampler.list_samples()     # (started with the old limit)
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
    pass                                      # (no labels on this page)


_raw = [None, None]                           # (the path, its samples): the one on the page
SEL = ["in"]                                  # the point the d-pad moves
ZOOM = [1.0]                                  # 1: the whole sample; more: that many times closer, round the point
LATER = [None]
VIEW = [None]                                 # where the part on show starts while zoomed (None: centre it on the point)
ASK = [False]                                 # SAVE was pressed: waiting for A (save over the file) or B (never mind)


def _samples(path):
    if _raw[0] != path:
        _raw[:] = [path, _orig[0](path) if _orig[0] else None]
    return _raw[1]


def _points(path, dur):
    t = _trims.get(path)
    return (t[0] or 0.0, t[1] if t[1] is not None else dur) if t else (0.0, dur)


def _norm(path):
    t = _trims.get(path)
    return bool(t and len(t) > 2 and t[2])


def _put(path, a, b, dur, norm):
    """Keeps the points (and NORMALIZE) for the file; nothing is kept for a whole sample as it is."""
    if a <= 0.000001 and b >= dur - 0.000001 and not norm:
        _trims.pop(path, None)
    else:
        _trims[path] = [round(a, 6), round(b, 6) if b < dur - 0.000001 else None, bool(norm)]
    _save()


def _view(path, dur):
    """The part of the sample on show: the whole of it, or a part that stays put while the point moves in it (it only
    scrolls when the point gets near an edge; a new zoom or the other point centres it again)."""
    if ZOOM[0] <= 1.0 or dur <= 0:
        VIEW[0] = None
        return 0.0, dur
    span = dur / ZOOM[0]
    a, b = _points(path, dur)
    mid = a if SEL[0] == "in" else b
    lo = VIEW[0] if VIEW[0] is not None else mid - span / 2
    lo = max(mid - span * 0.9, min(mid - span * 0.1, lo))          # (the point stays inside the middle 80%)
    lo = max(0.0, min(dur - span, lo))
    VIEW[0] = lo
    return lo, lo + span


def _shape(path, lo, hi):
    """[min, max per column, -100..100] of the part on show."""
    key = (path, round(lo, 6), round(hi, 6))
    if _peaks.get("key") != key:
        import sampler
        x = _samples(path)
        out = []
        if x is not None and len(x):
            rate = float(sampler.RATE)
            part = x[int(lo * rate):max(int(hi * rate), int(lo * rate) + COLUMNS)]
            edges = np.linspace(0, len(part), COLUMNS + 1).astype(int)
            for p, q in zip(edges[:-1], edges[1:]):
                seg = part[p:max(q, p + 1)]
                out += [int(round(float(seg.min()) * 100)), int(round(float(seg.max()) * 100))] if len(seg) else [0, 0]
        _peaks["key"], _peaks["val"] = key, out
    return _peaks["val"]


def _length(path):
    import sampler
    x = _samples(path)
    return len(x) / float(sampler.RATE) if x is not None else 0.0


def state(T):
    import time
    d = _sampler(T)
    if d is None or not FLAG[0]:
        ASK[0] = False
        return None
    import sampler
    voice = int(getattr(T, "drum_voice", 0) or 0)
    path = d.wave_path(voice) if hasattr(d, "wave_path") else None
    dur = _length(path) if path else 0.0
    a, b = _points(path, dur) if path else (0.0, 0.0)
    lo, hi = _view(path, dur) if path else (0.0, 0.0)
    return {"voice": voice, "filled": [bool(d.get_param(sampler.sample_param(v))) for v in range(sampler.LANES)],
            "name": d.sample_name(voice) if path else "EMPTY", "dur": round(dur, 3),
            "peaks": _shape(path, lo, hi) if path and dur > 0 else [], "view": [round(lo, 6), round(hi, 6)],
            "in": round(a, 6), "out": round(b, 6), "norm": _norm(path) if path else False, "sel": SEL[0], "zoom": round(ZOOM[0], 2), "ask": ASK[0],
            "msg": MSG[0] if time.monotonic() < MSG[1] else ""}


def _reload(T, d, path):
    """Every drum that has the file plays its new part: the file is read again."""
    import sampler
    d._cache.clear()
    for i in range(d.param_count):
        if sampler.is_sample(i) and 0 < d.values[i] <= len(d.files) and d.files[d.values[i] - 1] == path:
            d.set_param(i, d.values[i])



def _apply(T, d, path):
    """The sample is read again with the points as they are (after the point has stopped moving), and the drum plays."""
    _reload(T, d, path)
    _hit(T, d)


def _hit(T, d):
    voice = int(getattr(T, "drum_voice", 0) or 0)
    threading.Timer(0.12, T.engine.hit, (voice, 110)).start()      # (after the new part is in)


def _later(T, d, path):
    if LATER[0] is not None:
        LATER[0].cancel()
    LATER[0] = threading.Timer(0.4, _apply, (T, d, path))
    LATER[0].daemon = True
    LATER[0].start()


def _save_over(T, d, path, a, b, dur):
    """SAVE: the part between IN and OUT (and NORMALIZE, if on) is written over the file; the sample is whole again."""
    import trimsave
    try:
        ok = trimsave.save(path, a, b if b < dur - 0.000001 else None, _norm(path))
    except Exception as ex:                    # noqa: BLE001
        print("wavepage: save failed:", type(ex).__name__, ex, flush=True)
        return
    if not ok:
        return
    _trims.pop(path, None)
    _save()
    _raw[0] = None
    _peaks.clear()
    ZOOM[0], SEL[0], VIEW[0] = 1.0, "in", None
    _apply(T, d, path)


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
    dur = _length(path)
    a, b = _points(path, dur)
    if ASK[0] and do != "yes":                 # (anything but A: never mind)
        ASK[0] = False
        if do == "no":
            return
    if do == "save":
        ASK[0] = True
    elif do == "yes" and ASK[0]:
        ASK[0] = False
        _save_over(T, d, path, a, b, dur)
    elif do == "sel":
        VIEW[0] = None
        SEL[0] = "out" if SEL[0] == "in" else "in"
        _say("MOVING THE %s POINT" % SEL[0].upper(), 1.5)
    elif do == "zoom":
        VIEW[0] = None
        ZOOM[0] = max(1.0, min(64.0, ZOOM[0] * (2.5 if int(c.get("d", 0)) > 0 else 1 / 2.5)))
        if ZOOM[0] < 1.5:
            ZOOM[0] = 1.0
    elif do == "move":
        lo, hi = _view(path, dur)
        step = (hi - lo) / 80.0 * float(c.get("d", 0))
        if SEL[0] == "in":
            a = max(0.0, min(b - 0.02, a + step))
        else:
            b = max(a + 0.02, min(dur, b + step))
        _put(path, a, b, dur, _norm(path))
        _later(T, d, path)
    elif do == "norm":
        _put(path, a, b, dur, not _norm(path))
        _apply(T, d, path)
        _say("NORMALIZE %s" % ("ON" if _norm(path) else "OFF"))
    elif do == "hit":
        T.engine.hit(voice, 110)
    elif do == "clear":
        if path in _trims:
            del _trims[path]
            _save()
            _reload(T, d, path)
        _say("WHOLE SAMPLE AGAIN")
