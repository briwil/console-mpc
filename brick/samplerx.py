"""More settings for the Sampler on the MPC Sample: each drum gets an ATTACK, an IN and OUT point and NORMALIZE, on a page of their
own after the drum's sound page (knobs 1 to 4). They are settings like the others (saved with the kit), and are
added after the Sampler's own, so kits and projects from before still load. IN and OUT are 0-127 of the sample (OUT 127
is its end); the drum plays only the part between them, with the attack a fade in over its start (up to half a second); NORMALIZE (0 off, any more on) brings the loudest point of the part up to nearly full.
This is applied as the sample goes into the sound engine, so the loaded file is never changed. Console's own files are
not changed: install(sampler) patches the Sampler class before Console starts."""
import ctypes

import numpy as np

KEEP = []                                      # (the engine reads a loaded sample later: the cut copies must stay)


def attack_ms(v):
    return (max(0, v) / 127.0) ** 1.5 * 500


class _Cut:
    """Stands in for the sound library (or the core's queue for it) for one drum: its samples go in cut and faded."""

    def __init__(self, lib, d, voice, sampler):
        self._lib, self._d, self._v, self._s = lib, d, voice, sampler

    def __getattr__(self, name):
        return getattr(self._lib, name)

    def sw_load(self, slot, ptr, n):
        s, d, v = self._s, self._d, self._v
        n = int(n)
        if not ptr or n < 2:
            return self._lib.sw_load(slot, ptr, n)
        at, a, b, norm = (d.values[s.ALL + k * s.LANES + v] for k in range(4))
        x = np.ctypeslib.as_array((ctypes.c_float * n).from_address(int(ptr)))
        lo, hi = int(n * a / 127.0), n if b >= 127 else int(n * b / 127.0)
        if hi - lo < 2:
            lo, hi = 0, n                                     # (IN after OUT: the whole sample)
        k = min(hi - lo, int(attack_ms(at) / 1000.0 * s.RATE))
        if lo == 0 and hi == n and k < 2 and not norm:
            return self._lib.sw_load(slot, ptr, n)
        y = x[lo:hi].copy()
        if norm:
            peak = float(np.abs(y).max())
            if peak > 1e-4:
                y *= np.float32(0.97 / peak)
        if k >= 2:
            y[:k] *= np.linspace(0.0, 1.0, k, dtype=np.float32)
        KEEP.append(y)
        del KEEP[:-80]
        return self._lib.sw_load(slot, int(y.ctypes.data), len(y))


def _extend(d, s):
    if getattr(d, "_samplerx", False) or len(getattr(d, "params", ())) != s.ALL:
        return
    for label, key in (("ATTACK", "attack"), ("IN", "in"), ("OUT", "out"), ("NORMALIZE", "norm")):
        d.params += [{"key": "%s%d" % (key, v + 1), "label": label, "voice": v, "kind": "num"} for v in range(s.LANES)]
    with d._lock:
        d.param_count = d.engine_params = s.ALL + 4 * s.LANES
        d.init_values = list(d.init_values) + [0] * s.LANES + [0] * s.LANES + [127] * s.LANES + [0] * s.LANES
        d.values = list(d.values) + d.init_values[len(d.values):]
    d._samplerx = True


def install(s):
    """s: the sampler module."""
    cls = s.Sampler
    if getattr(cls, "_samplerx_class", False):
        return
    init, pages, value_text, _set = cls.__init__, cls.pages, cls.value_text, cls._set

    def __init__(self):
        init(self)
        if getattr(self, "available", False):
            _extend(self, s)

    def new_pages(self, voice):
        out = list(pages(self, voice))
        if getattr(self, "_samplerx", False):
            v = max(0, min(s.LANES - 1, voice))
            out.append(("TRIM", [s.ALL + k * s.LANES + v for k in range(4)]))
        return out

    def seconds(self, voice):
        for w in (0, 1):
            i = self.values[s.sample_param(voice, w)]
            x = self._sample(i) if 0 < i <= len(self.files) else None
            if x is not None and len(x):
                return len(x) / float(s.RATE)
        return None

    def new_value_text(self, param, v=None):
        if param >= s.ALL:
            v = self.get_param(param) if v is None else v
            kind, voice = divmod(param - s.ALL, s.LANES)
            if kind == 0:
                return "OFF" if v == 0 else "%d MS" % round(attack_ms(v))
            if kind == 3:
                return "ON" if v else "OFF"
            length = seconds(self, voice)
            if length is None:
                return "-"
            if kind == 2 and v >= 127:
                return "END"
            return "%.2f S" % (length * v / 127.0)
        return value_text(self, param, v)

    def new_set(self, lib, index, value):
        if getattr(self, "_samplerx", False) and index < s.SOLO:
            if s.ALL <= index < s.ALL + 4 * s.LANES:           # a new attack, IN or OUT: the drum's samples go in again
                v = (index - s.ALL) % s.LANES
                for w in range(s.SAMPLES):
                    p = s.sample_param(v, w)
                    _set(self, _Cut(lib, self, v, s), p, self.values[p])
                return
            if s.is_sample(index):
                lib = _Cut(lib, self, s.sample_slot(index)[0], s)
        _set(self, lib, index, value)

    cls.__init__, cls.pages, cls.value_text, cls._set = __init__, new_pages, new_value_text, new_set
    cls._samplerx_class = True
