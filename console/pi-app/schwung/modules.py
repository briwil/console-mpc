"""Schwung sound generators as Console instruments (drums.py's machines: same methods, same pages).

A module (built by build.py into schwung/modules/<id>/) is loaded twice through libschwunghost.so: one copy
for the sequencer and one for your hits by hand, like the other drum machines (the sequencer's sound is
made ahead of time; your hits are made now). Each copy is its own dsp.so file, so a module that keeps its
engine in globals still gets two.

Settings: whatever the module lists in chain_params (asked for at start, else module.json). A setting
named pad3_..., v3_..., pv3_... (or, from catalog.py, a drum's prefix like bd_) belongs to drum 3; the
rest are the kit's. Each drum's own settings make its SOUND pages; the kit's come after, in the module's
own page order where it has one. Values are kept as knob positions (0..steps), as the other machines
keep 0..127, and sent to the module as text.

All talking to a module happens in the audio thread (render), as the plugin API asks: changes wait in
_pending until then.
"""
import math
import ctypes
import json
import os
import re
import shutil
import threading
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
MODULES_DIR = os.path.join(HERE, "modules")
HOST_LIB = os.path.join(HERE, "libschwunghost.so")
import catalog  # noqa: E402  (schwung/ is on sys.path: drums.py puts it there)

FIRST_PAD = catalog.FIRST_PAD
VOICE_KEY = re.compile(r"^(pad|pv|v)(\d+)_(.+)$")
SKIP = {"focused_voice", "state", "kit_query", "note_map", "mutes", "octave_transpose"}   # not knobs: they'd
                                    # change which pad is which, or are the module's own bookkeeping
MAX_STEPS = 200                     # a float setting gets at most this many knob positions
_host = None
_host_lock = threading.Lock()


def host():
    global _host
    with _host_lock:
        if _host is None and os.path.exists(HOST_LIB):
            try:
                h = ctypes.CDLL(HOST_LIB)
            except OSError as e:
                print("Schwung host: %s" % e)
                return None
            vp, cp, i = ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int
            for name, args, res in [("sh_open", [cp, cp, cp], vp), ("sh_error", [], cp), ("sh_close", [vp], None),
                                    ("sh_midi", [vp, i, i, i], None), ("sh_set", [vp, cp, cp], None),
                                    ("sh_get", [vp, cp, cp, i], i), ("sh_bpm", [ctypes.c_float], None),
                                    ("sh_render", [vp, ctypes.POINTER(ctypes.c_float), i], None),
                                    ("sh_module_error", [vp, cp, i], i),
                                    ("sh_set_input", [ctypes.POINTER(ctypes.c_float), ctypes.POINTER(ctypes.c_float), i], None),
                                    ("sh_fx_open", [cp, cp, cp], vp), ("sh_fx_close", [vp], None),
                                    ("sh_fx_set", [vp, cp, cp], None), ("sh_fx_get", [vp, cp, cp, i], i),
                                    ("sh_fx_midi", [vp, i, i, i], None),
                                    ("sh_fx_process", [vp, ctypes.POINTER(ctypes.c_float),
                                                       ctypes.POINTER(ctypes.c_float), i], None)]:
                fn = getattr(h, name, None)
                if fn is None:                     # an older host library without the effect functions: the synths still work
                    continue
                fn.argtypes, fn.restype = args, res
            _host = h
        return _host


building = False                    # True while build_missing() is at work


def build_missing():
    """Build any module that isn't built yet (or whose version catalog.py changed), at low priority, so
    the app can carry on. Each one is fetched from GitHub the first time, so it needs the internet."""
    global building
    import subprocess
    import build as builder
    if all(builder.built(m) for m in catalog.MODULES) and os.path.exists(HOST_LIB):
        return
    import shutil
    if not shutil.which("nice"):
        return                       # the Move: its modules come ready-made with the update (GitHub builds them)
    building = True
    try:
        subprocess.run(["nice", "-n", "19", "python3", os.path.join(HERE, "build.py")],
                       capture_output=True, timeout=3 * 3600)
    except (OSError, subprocess.SubprocessError) as e:
        print("Schwung modules: %s" % e)
    finally:
        building = False


def built_ids():
    """The modules that are built here, in catalog order."""
    return [m["id"] for m in catalog.MODULES
            if os.path.exists(os.path.join(MODULES_DIR, m["id"], "dsp.so"))]


class Instance:
    """One running copy of a module."""

    def __init__(self, dsp, folder, defaults):
        h = host()
        if h is None:
            raise RuntimeError("the Schwung host isn't built (run setup.sh)")
        self.h = h
        self.ptr = h.sh_open(dsp.encode(), folder.encode(), json.dumps(defaults or {}).encode())
        if not self.ptr:
            raise RuntimeError((h.sh_error() or b"couldn't start").decode(errors="replace"))
        self._buf = ctypes.create_string_buffer(1 << 16)
        self._get_lock = threading.Lock()    # (the screen, the pads and the core all ask: one answer in the shared buffer at a time)

    def get(self, key, big=False):
        if big:
            buf = ctypes.create_string_buffer(1 << 20)
            r = self.h.sh_get(self.ptr, key.encode(), buf, len(buf))
            return buf.value.decode(errors="replace") if r >= 0 else None
        with self._get_lock:
            r = self.h.sh_get(self.ptr, key.encode(), self._buf, len(self._buf))
            return self._buf.value.decode(errors="replace") if r >= 0 else None

    def error(self):
        """What the module says is wrong (no ROM...), or ""."""
        buf = ctypes.create_string_buffer(512)
        self.h.sh_module_error(self.ptr, buf, len(buf))
        return buf.value.decode(errors="replace").strip()

    def set(self, key, value):
        self.h.sh_set(self.ptr, key.encode(), str(value).encode())

    def midi(self, b0, b1, b2):
        self.h.sh_midi(self.ptr, b0, b1, b2)

    def render(self, out):
        """out: (frames, 2) float32, C-contiguous."""
        self.h.sh_render(self.ptr, out.ctypes.data_as(ctypes.POINTER(ctypes.c_float)), len(out))


def _number(text):
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


LIVE_TAIL = 8 * 44100      # the hand-played copy sleeps this long (frames) after your last hit or key


def asleep(machine):
    """True if neither copy of the instrument has anything to sound and nothing is waiting to be done."""
    return machine._seq_left <= 0 and machine._live_left <= 0 and not machine._pending


def seq_awake(machine, frames, busy):
    """The sequencer's copy of an instrument sleeps too, LIVE_TAIL frames after its last note, so an
    instrument with nothing to play costs nothing. busy: it has something to play in this block."""
    if busy:
        machine._seq_left = LIVE_TAIL
    awake = machine._seq_left > 0
    machine._seq_left -= frames
    return awake


class Module:
    asleep = asleep
    _live_left = 0
    _seq_left = 0
    """A Schwung drum machine, with the methods drums.py's machines have."""

    channels = 8                     # DRUM 1-8 inputs (these modules only give stereo: they stay empty)

    def __init__(self, mid):
        spec = catalog.BY_ID[mid]
        self.id, self.title, self.spec = mid, spec["title"], spec
        self.available = False
        folder = os.path.join(MODULES_DIR, mid)
        dsp = os.path.join(folder, "dsp.so")
        info = json.load(open(os.path.join(folder, "module.json")))
        defaults = info.get("defaults") or {}
        self.live_input = bool(info.get("live_input"))      # GUITAR: plays the audio input (the core wakes it and feeds it)
        self._seq = Instance(dsp, folder, defaults)
        live = os.path.join(folder, "dsp_live.so")
        try:
            if spec.get("one_copy"):
                raise RuntimeError("one copy")
            import drums as _drums
            if _drums.stale_copy(dsp, live):
                _drums.make_copy(dsp, live)
            self._live = Instance(live, folder, defaults)
        except (OSError, RuntimeError):
            self._live = self._seq                    # one copy: your hits are made ahead too
        self._lock = threading.Lock()
        self._pending = []
        self._offs = []                               # notes to let go at the start of the next block
        self.fx_sends = [0, 0]                        # its sends to the shared REVERB and DELAY (0-127; the SENDS page)
        self._read_settings(info)
        self.available = True

    # ------------------------------------------------------------ what it has
    def _read_settings(self, info):
        s = self._seq
        caps = info.get("capabilities") or {}
        try:
            chain = json.loads(s.get("chain_params", big=True) or "null") or caps.get("chain_params") or []
        except ValueError:
            chain = caps.get("chain_params") or []
        try:
            ui = json.loads(s.get("ui_hierarchy", big=True) or "null") or caps.get("ui_hierarchy") or {}
        except ValueError:
            ui = caps.get("ui_hierarchy") or {}
        if not chain:
            # some modules only describe their settings in their pages (Hush One)
            levels = list((ui.get("levels") or {}).values()) + \
                list(((caps.get("ui_hierarchy") or {}).get("levels") or {}).values())
            for lvl in levels:
                for p in lvl.get("params") or []:
                    if isinstance(p, dict) and p.get("key") and p.get("type"):
                        q = dict(p)
                        q["name"] = p.get("label") or p.get("name") or p["key"]
                        if "max_param" in p and "max" not in p:
                            n = _number(s.get(p["max_param"]))
                            q["max"] = max(0, (n or 1) - 1)
                        if p["key"] not in {c.get("key") for c in chain}:
                            chain.append(q)
        list_skip = set()
        self.preset_info = None                       # the preset list (and banks) the module says it has
        levels_all = list((ui.get("levels") or {}).values()) + list(((caps.get("ui_hierarchy") or {}).get("levels") or {}).values())
        for lvl in levels_all:
            if lvl.get("list_param") in ("preset", "patch") and lvl.get("count_param") and self.preset_info is None:
                self.preset_info = {"list": lvl["list_param"], "count": lvl.get("count_param"),
                                    "name": lvl.get("name_param")}
        for lvl in levels_all:
            if self.preset_info is not None and lvl.get("items_param") and lvl.get("select_param"):
                self.preset_info.update(items=lvl["items_param"], select=lvl["select_param"])
                break
        # a preset / kit list the module says the length of (OB-Xd: 0-9999 in chain_params, but 128 real presets)
        for lvl in list((ui.get("levels") or {}).values()) + list(((caps.get("ui_hierarchy") or {}).get("levels") or {}).values()):
            lp, cp = lvl.get("list_param"), lvl.get("count_param")
            n = _number(s.get(cp)) if cp else None
            if lp:
                for k in (cp, lvl.get("name_param")):
                    if k:
                        list_skip.add(k)             # the count and name are read-outs, not knobs
                for c in chain:
                    if c.get("key") == lp and c.get("type", "float") in ("int", "float"):
                        if n and n >= 1:
                            c["min"], c["max"] = 0, int(n) - 1
                        elif _number(c.get("max")) is None:
                            continue
                        c["step"], c["type"], c["list"] = 1, "int", True
                        if c.get("access") == "write":
                            c.pop("access")          # (Amino's preset is write-only, but it is the knob we want)
        prefixes = self.spec.get("voice_prefixes")
        self.params = []                              # {key, label, kind, options, lo, hi, steps, voice}
        voices = set()
        for p in chain:
            key = p.get("key")
            if not key or p.get("access") == "write" or key.startswith(("ui_", "cv_", "midi")) \
                    or key in SKIP or key in list_skip or key in self.spec.get("skip", ()):
                continue
            voice, label = None, p.get("name") or key
            m = VOICE_KEY.match(key)
            if m:
                voice = int(m.group(2)) - 1
                label = re.sub(r"^(pad|pv|v)\s*\d+\s*", "", label, flags=re.I) or m.group(3)
            elif prefixes:
                head = key.split("_")[0]
                if head in prefixes:
                    voice = prefixes.index(head)
                    label = re.sub(r"^%s\s+" % re.escape(head), "", label, flags=re.I)
            kind = p.get("type", "float")
            entry = {"key": key, "label": label.replace("_", " ").upper()[:12], "voice": voice, "unit": p.get("unit", "")}
            if kind == "enum":
                opts = [str(o) for o in p.get("options") or []]
                if not opts:
                    continue
                entry.update(kind="menu", options=[o.upper() for o in opts], raw=opts, steps=len(opts) - 1)
            else:
                lo, hi = _number(p.get("min")), _number(p.get("max"))
                if lo is None or hi is None or hi <= lo:
                    lo, hi = 0.0, 1.0
                if kind == "int" and lo == 0 and hi == 1:     # a switch (OB-Xd's OSC1 SAW): OFF / ON
                    entry.update(kind="menu", options=["OFF", "ON"], raw=["0", "1"], steps=1)
                elif kind == "int":
                    steps = int(hi - lo)
                    entry.update(kind="num", int=True, lo=lo, hi=hi, steps=max(1, steps), one=bool(p.get("list")))
                    if lo > 0 and hi / lo >= 100:             # a frequency (20-20000): even steps by octave, not by Hz
                        entry.update(log=True, steps=127)
                else:
                    step = _number(p.get("step")) or 0
                    steps = int(round((hi - lo) / step)) if step > 0 else 127
                    entry.update(kind="num", int=False, lo=lo, hi=hi, steps=max(1, min(MAX_STEPS, steps)))
            if voice is not None:
                voices.add(voice)
            self.params.append(entry)
        self.sample_param_index, self.files = None, []
        sk = self.spec.get("sample_key")
        if sk:                                        # a one-sample instrument (MrSample): its sample is a file in the
            try:                                      # Move's samples (index 1.. = files[0..], 0 = none), as the drum sampler's
                import sampler
                files = sampler.list_samples(("wav", "mp3", "flac", "aif", "aiff"))      # (it reads them all itself)
            except Exception:                         # noqa: BLE001
                files = []
            entry = next((p for p in self.params if p["key"] == sk), None)
            if entry is None:
                entry = {"key": sk, "voice": None, "unit": ""}
                self.params.append(entry)
            entry.update(label="SAMPLE", kind="menu", int=False, raw=[""] + files, steps=len(files),
                         options=["-"] + [os.path.splitext(os.path.basename(f))[0].upper() for f in files])
            self.files, self.sample_param_index = files, self.params.index(entry)
        self.index = {p["key"]: i for i, p in enumerate(self.params)}
        # the drums: 16 pads (fewer if the module says), each on a voice
        nv = max(voices) + 1 if voices else 1
        names = self.spec.get("pads")
        if not names:
            try:
                split = json.loads(s.get("split_voices") or "null") or []
                names = [v.get("label", "") for v in split] if len(split) >= 8 else None
            except ValueError:
                names = None
        if not names:
            for lvl in (ui.get("levels") or {}).values():
                if lvl.get("child_names"):
                    names = lvl["child_names"]
                    break
        self.lanes = min(16, self.spec.get("lanes", 16))
        self.voices = max(nv, self.lanes)
        self.lane_voice = list(range(self.lanes))
        self._param_voice = lambda lane: lane % nv
        self.names = [(names[i] if names and i < len(names) and names[i] else "PAD %d" % (i + 1)).upper()
                      for i in range(self.voices)]
        self.short = [re.sub(r"[^A-Z0-9]", "", n)[:4] or str(i + 1) for i, n in enumerate(self.names)]
        self.lane_names = self.names[:self.lanes]
        for p in self.params:                         # "KICK TUNE" on the kick's page is just TUNE
            v = p["voice"]
            if v is not None and v < len(self.names) and p["label"].startswith(self.names[v] + " "):
                p["label"] = p["label"][len(self.names[v]) + 1:]
        self.lane_short = self.short[:self.lanes]
        # pages: each drum's own settings, 8 to a page, then the kit's
        per = {}
        for i, p in enumerate(self.params):
            if p["voice"] is not None:
                per.setdefault(p["voice"], []).append(i)
        self._voice_pages = {}
        for v, idx in per.items():
            chunks = [idx[k:k + 8] for k in range(0, len(idx), 8)]
            self._voice_pages[v] = [("SOUND" if k == 0 else "SOUND %d" % (k + 1), c) for k, c in enumerate(chunks)]
        kit = [i for i, p in enumerate(self.params) if p["voice"] is None]
        self._kit_pages, used = [], set()
        for name, lvl in (ui.get("levels") or {}).items():
            knobs = lvl.get("knobs") or [p["key"] for p in lvl.get("params") or []
                                         if isinstance(p, dict) and p.get("key")]
            if lvl.get("child_count") or not knobs:
                continue
            idx = [self.index[k] for k in knobs if k in self.index and self.index[k] in kit
                   and self.index[k] not in used]
            if idx:
                used |= set(idx)
                label = (lvl.get("name") or lvl.get("label") or name).upper().replace("_", " ")
                for k in range(0, len(idx), 8):
                    page = ("KIT" if name == "root" else label[:10]) if k == 0 else "%s %d" % (label[:8], k // 8 + 1)
                    self._kit_pages.append((page, idx[k:k + 8]))
        si = getattr(self, "sample_param_index", None)
        if si is not None and si in kit:                  # a one-sample instrument: its first page is the sample (push the wheel: the sample browser), then its start / loop
            first = next((k for k, (n, _i) in enumerate(self._kit_pages) if n == "SAMPLE"), None)
            idx = self._kit_pages.pop(first)[1] if first is not None else []
            used.add(si)                                  # (the sample itself isn't a knob: its name is the page's title, the wheel's push picks it)
            if idx:
                self._kit_pages.insert(0, ("SAMPLE", idx[:8]))
        rest = [i for i in kit if i not in used]
        for k in range(0, len(rest), 8):
            self._kit_pages.append(("MORE" if self._kit_pages or k else "KIT", rest[k:k + 8]))
        self.param_count = self.engine_params = len(self.params)
        self.values = [self._position(i, s.get(p["key"])) for i, p in enumerate(self.params)]
        self.init_values = list(self.values)
        self._locked = [set() for _ in range(self.lanes)]
        self.start_values()

    def start_values(self):
        """Settings the catalog says a module starts with whatever it does itself (MrSample: loop off), sent again after a sample is chosen."""
        for key, val in (self.spec.get("start") or {}).items():
            i = self.index.get(key)
            if i is None or self.params[i]["kind"] != "menu" or val not in self.params[i]["raw"]:
                continue
            with self._lock:
                self.values[i] = self.params[i]["raw"].index(val)
                self.init_values[i] = self.values[i]
                self._pending.append(("raw", key, val))

    def _position(self, i, text):
        """A setting's text (from the module) as a knob position."""
        p = self.params[i]
        if p["kind"] == "menu":
            if text in p["raw"]:
                return p["raw"].index(text)
            n = _number(text)
            return max(0, min(p["steps"], int(n))) if n is not None else 0
        n = _number(text)
        if n is None:
            return 0
        if p.get("log"):
            n = max(p["lo"], min(p["hi"], n))
            f = math.log(n / p["lo"]) / math.log(p["hi"] / p["lo"])
        else:
            f = (n - p["lo"]) / (p["hi"] - p["lo"])
        return max(0, min(p["steps"], int(round(f * p["steps"]))))

    @staticmethod
    def _at(p, pos):
        """The setting's value at a knob position (log for frequencies)."""
        if p.get("log"):
            return p["lo"] * (p["hi"] / p["lo"]) ** (pos / p["steps"])
        return p["lo"] + (p["hi"] - p["lo"]) * pos / p["steps"]

    def _text(self, i, pos):
        """A knob position as the text the module takes."""
        p = self.params[i]
        if p["kind"] == "menu":
            return p["raw"][max(0, min(p["steps"], pos))]
        v = self._at(p, pos)
        return str(int(round(v))) if p["int"] else "%.4f" % v

    def problem(self):
        """The module's own complaint, for the screen (e.g. JE-8086 without its ROM), or ""."""
        return self._seq.error()

    # ------------------------------------------------------------ what the screens ask
    def pages(self, voice):
        own = self._voice_pages.get(self._param_voice(voice), [])
        return (own + self._kit_pages) or [("KIT", [])]

    def label(self, param):
        return self.params[param]["label"] if 0 <= param < len(self.params) else "?"

    def kind(self, param):
        return self.params[param]["kind"] if 0 <= param < len(self.params) else "num"

    def value_text(self, param, v=None):
        v = self.get_param(param) if v is None else v
        p = self.params[param]
        if p["kind"] == "menu":
            return p["options"][max(0, min(p["steps"], v))]
        x = self._at(p, v)
        unit = p.get("unit") or ""
        if p["int"]:
            return "%d%s" % (round(x), (" " + unit.upper()) if unit else "")
        if p["lo"] == 0 and p["hi"] == 1:
            return "%d%%" % round(x * 100)
        return ("%.2f" % x if abs(x) < 10 else "%.1f" % x if abs(x) < 100 else "%d" % round(x)) + \
            ((" " + unit.upper()) if unit else "")

    def fraction(self, param, v=None):
        v = self.get_param(param) if v is None else v
        return v / max(1, self.params[param]["steps"])

    @staticmethod
    def lockable(param):
        return True

    def stepped(self, param, v, clicks):
        p = self.params[param]
        if p["kind"] == "menu":
            return max(0, min(p["steps"], v + (1 if clicks > 0 else -1)))
        # about 128 clicks end to end, whatever the range (a click is one step on short ones)
        per = 1 if p.get("one") else max(1, p["steps"] // 128)
        return max(0, min(p["steps"], v + clicks * per))

    def step(self, param, clicks):
        v = self.stepped(param, self.get_param(param), clicks)
        self.set_param(param, v)
        return v

    # ------------------------------------------------------------ settings
    def set_param(self, index, value):
        if not 0 <= index < self.param_count:
            return
        value = max(0, min(self.params[index]["steps"], int(value)))
        with self._lock:
            if value == self.values[index]:
                return                    # (a knob turned on past the end: sending it again crashed Noisemaker)
            self.values[index] = value
            if self.params[index]["key"] in self.spec.get("quiet_first", ()):
                self._pending.append(("all_off",))    # this setting can't change under sounding notes
            self._pending.append(("param", index, value))
            p = self.params[index]
            if p["voice"] is None and (p["kind"] == "menu" or p.get("int")):
                self._pending.append(("refresh",))     # a kit or preset choice changes the rest

    def get_param(self, index):
        return self.values[index] if 0 <= index < self.param_count else 0

    # ------------------------------------------------------------ the module's own presets (the PRESETS page)
    def has_presets(self):
        if self.preset_info is None and "preset" in self.index:
            p = self.params[self.index["preset"]]
            if p.get("kind") == "menu" and len(p.get("options") or []) > 2:
                self.preset_info = {"list": "preset", "count": None, "name": None, "menu": True}   # names in the menu
            elif p.get("int"):
                self.preset_info = {"list": "preset", "count": None, "name": None}     # a preset knob, no names
        return self.preset_info is not None

    def preset_param(self):
        pi = self.preset_info
        return self.index.get(pi["list"]) if pi else None

    def set_preset(self, n):
        """The module's own preset n (the rest of the settings follow it)."""
        pi = self.preset_info
        if not pi:
            return
        i = self.preset_param()
        if pi.get("menu"):
            self.set_param(i, n)
            return
        with self._lock:
            if i is not None:
                self.values[i] = n
            self._pending.append(("raw", pi["list"], str(int(n))))
            self._pending.append(("refresh",))

    def preset_now(self):
        pi = self.preset_info
        if pi and pi.get("menu"):
            return self.values[self.preset_param()]
        n = _number(self._seq.get(pi["list"])) if pi else None
        if n is None and pi and self.preset_param() is not None:
            n = self.values[self.preset_param()]
        return int(n or 0)

    def preset_count(self):
        pi = self.preset_info
        if not pi:
            return 0
        if pi.get("menu"):
            return len(self.params[self.preset_param()]["options"])
        n = _number(self._seq.get(pi["count"])) if pi.get("count") else None
        i = self.preset_param()
        if n is None and i is not None:
            n = self.params[i]["steps"] + 1
        n = int(n or 0)
        if i is not None and n >= 1:
            self.params[i]["steps"] = max(1, n - 1)  # (a bank change changes how many there are)
        return n

    def preset_name(self):
        pi = self.preset_info
        if pi and pi.get("menu"):
            opts = self.params[self.preset_param()]["options"]
            n = self.values[self.preset_param()]
            return opts[n].title() if 0 <= n < len(opts) else None
        name = self._seq.get(pi["name"]) if pi and pi.get("name") else None
        return (name or "").strip() or None

    def banks(self):
        """[(label, index)] of the module's banks, or []."""
        pi = self.preset_info
        if not pi or not pi.get("items"):
            return []
        try:
            items = json.loads(self._seq.get(pi["items"], big=True) or "[]")
        except ValueError:
            return []
        out = []
        for n, it in enumerate(items if isinstance(items, list) else []):
            if isinstance(it, dict):
                out.append((str(it.get("label") or it.get("name") or n + 1), int(_number(it.get("index")) if it.get("index") is not None else n)))
            else:
                out.append((str(it), n))
        return out

    def bank(self):
        pi = self.preset_info
        n = _number(self._seq.get(pi["select"])) if pi and pi.get("select") else None
        return int(n or 0)

    def set_bank(self, index):
        pi = self.preset_info
        if pi and pi.get("select"):
            with self._lock:
                self._pending.append(("all_off",))
                self._pending.append(("raw", pi["select"], str(int(index))))
                self._pending.append(("refresh",))

    # kept after the module's own settings in kit(): SENDS_MARK, reverb, delay (an older kit just hasn't got them)
    SENDS_MARK = -9

    def kit(self):
        return list(self.values) + [self.SENDS_MARK] + list(self.fx_sends)

    def set_send(self, kind, value):
        self.fx_sends[0 if kind == "reverb" else 1] = max(0, min(127, int(value)))
        with self._lock:
            self._pending.append(("mix",))          # (the core picks the sends up after its next pending batch)

    def load_kit(self, values):
        values = list(values)
        if len(values) >= 3 and values[-3] == self.SENDS_MARK:
            self.fx_sends = [max(0, min(127, int(v))) for v in values[-2:]]
            values = values[:-3]
        else:
            self.fx_sends = [0, 0]
        values = [int(v) if v is not None else self.init_values[i] for i, v in enumerate(list(values)[:self.param_count])]    # (null: leave that knob at its start value)
        values += self.init_values[len(values):]
        with self._lock:
            self.values = values
            self._pending.extend(("param", i, v) for i, v in enumerate(values))

    def hear(self, note=60):
        """The sample browser's preview for a one-sample instrument: a note, let go a moment later."""
        with self._lock:
            self._pending.append(("on", note, 100))

        def off():
            with self._lock:
                self._pending.append(("off", note))
        t = threading.Timer(0.8, off)
        t.daemon = True
        t.start()

    def init_kit(self):
        self.load_kit(self.init_values)

    def sends(self):
        """Its sends to the shared REVERB and DELAY (the SENDS page), on its stereo output (voices 0 and 1)."""
        r, d = np.zeros(self.voices, np.float32), np.zeros(self.voices, np.float32)
        r[:2], d[:2] = self.fx_sends[0] / 127, self.fx_sends[1] / 127
        return r, d

    def channel_sends(self):
        z = np.zeros(self.channels, np.float32)
        return z, z

    def set_bpm(self, bpm):
        h = host()
        if h:
            h.sh_bpm(float(bpm))

    # ------------------------------------------------------------ sound
    def hit(self, lane, velocity=100):
        with self._lock:
            self._pending.append(("hit", lane, velocity))

    @property
    def two_engines(self):
        return self._live is not self._seq

    def _apply(self, inst, i, pos):
        inst.set(self.params[i]["key"], self._text(i, pos))

    def _refresh(self):
        vals = [self._position(i, self._seq.get(p["key"])) for i, p in enumerate(self.params)]
        with self._lock:
            self.values = vals

    def render(self, frames, events=(), with_live=True):
        """As the other machines: (sequencer, by hand), each (frames, voices); here only columns 0 and 1
        (left and right) have sound."""
        with self._lock:                     # settings changes always; hits by hand only with_live
            todo = [t for t in self._pending if with_live or t[0] != "hit"]
            self._pending = [] if with_live else [t for t in self._pending if t[0] == "hit"]
        seq = np.zeros((frames, self.voices), np.float32)
        live = np.zeros((frames, self.voices), np.float32)
        engines = (self._seq, self._live) if self.two_engines else (self._seq,)
        refresh = False
        for t in todo:
            if t[0] == "hit":
                if 0 <= t[1] < self.lanes:
                    self._live.midi(0x90, FIRST_PAD + t[1], max(1, min(127, t[2])))
                    self._offs.append((self._live, FIRST_PAD + t[1]))
                    self._live_left = LIVE_TAIL
            elif t[0] == "param":
                for inst in engines:
                    self._apply(inst, t[1], t[2])
            elif t[0] == "raw":
                for inst in engines:
                    inst.set(t[1], t[2])
            elif t[0] == "refresh":
                refresh = True
        if refresh:
            self._refresh()
        offs, self._offs = self._offs, []
        buf = np.zeros((frames, 2), np.float32)
        pos = 0
        for offset, lane, vel, locks in events:
            if not 0 <= lane < self.lanes:
                continue
            offset = max(pos, min(frames, offset))
            if offset > pos:
                self._seq.render(buf[pos:offset])
                pos = offset
            for inst, note in offs:                       # last block's hits let go first
                inst.midi(0x80, note, 0)
            offs = []
            for p in self._locked[lane] - set(locks):
                self._apply(self._seq, p, self.values[p])
            for p, v in locks.items():
                if 0 <= p < self.param_count:
                    self._apply(self._seq, p, v)
            self._locked[lane] = set(p for p in locks if 0 <= p < self.param_count)
            self._seq.midi(0x90, FIRST_PAD + lane, max(1, min(127, vel)))
            self._offs.append((self._seq, FIRST_PAD + lane))
        for inst, note in offs:
            inst.midi(0x80, note, 0)
        if pos < frames and seq_awake(self, frames, bool(events)):
            self._seq.render(buf[pos:])
        seq[:, :2] = buf
        if self.two_engines and with_live and self._live_left > 0:     # asleep until your next hit
            lbuf = np.zeros((frames, 2), np.float32)
            self._live.render(lbuf)
            live[:, :2] = lbuf
            self._live_left -= frames
        return seq, live

    def pans(self):
        p = np.zeros((self.voices, 2), np.float32)    # column 0 is the left, 1 the right
        p[0, 0] = p[1, 1] = 1.0
        return p

    def stereo(self, voices):
        return voices @ self.pans()

    def multi(self, voices):
        """No drum on its own: these modules give one stereo mix (the KIT inputs)."""
        return np.zeros((len(voices), self.channels), np.float32)


class SynthModule(Module):
    """A Schwung synth: played with notes. Its pages are the module's own; the drum page shows them, and
    track keys 1-8 play the notes the synth sequencer shows (note_on / note_off, from console.py). The
    synth sequencer's events carry each note's length in their locks as "gate" (frames)."""

    def __init__(self, mid):
        super().__init__(mid)
        self.lanes = 8                       # the keys on the sound page: 8 notes of the scale
        self.voices = 1
        self.lane_voice = [0] * self.lanes
        self.names = [self.title]
        self.short = [self.title[:4]]
        self.lane_names = [self.title] * self.lanes
        self.lane_short = [str(i + 1) for i in range(self.lanes)]
        self._param_voice = lambda lane: 0
        self._held = []                      # [frames left, note, id]: the sequencer's notes still sounding
        self._sounding = {}                  # note -> the id of the play of it that is sounding (a newer play of the same note owns it)
        self._play_id = 0
        self._live_on = set()                # notes held by hand
        for p in self.params:
            p["voice"] = None
        self._voice_pages = {}
        self._locked = [set()]
        self.fx_sends = [0, 0]               # its sends to the shared REVERB and DELAY (0-127; the SENDS page)

    # kept after the module's own settings in kit(): SENDS_MARK, reverb, delay (an older kit just hasn't got them)
    SENDS_MARK = -9

    def kit(self):
        return list(self.values) + [self.SENDS_MARK] + list(self.fx_sends)

    # (load_kit: Module's, which reads the sends too. A copy here took them off first, so Module's then set them to 0: every synth's
    #  REVERB and DELAY sends came back at 0 when a project was opened.)

    def set_send(self, kind, value):
        self.fx_sends[0 if kind == "reverb" else 1] = max(0, min(127, int(value)))
        with self._lock:
            self._pending.append(("mix",))          # (the core picks the sends up after its next pending batch)

    def pages(self, voice=0):
        pages = self._kit_pages or [("SOUND", [])]
        hide = {self.index[k] for k in self.spec.get("hide_on_pages", ()) if k in self.index}     # (GUITAR: the PRESETS page has the preset)
        if hide:
            pages = [(n, [i for i in idx if i not in hide]) for n, idx in pages]
            pages = [pg for pg in pages if pg[1]] or [("SOUND", [])]
        return [("MAIN" if n == "KIT" else n, idx) for n, idx in pages]

    def note_on(self, note, velocity=100):
        with self._lock:
            self._pending.append(("on", int(note), int(velocity)))

    def note_off(self, note):
        with self._lock:
            self._pending.append(("off", int(note)))

    def all_off(self):
        """Every note let go (the sequencer stopped, or this synth stopped sounding)."""
        with self._lock:
            self._pending.append(("all_off",))

    def hit(self, lane, velocity=100):
        pass                                 # synths are played with note_on / note_off

    def render(self, frames, events=(), with_live=True):
        with self._lock:
            todo = [t for t in self._pending if with_live or t[0] not in ("on", "off")]
            self._pending = [] if with_live else [t for t in self._pending if t[0] in ("on", "off")]
        seq = np.zeros((frames, self.voices), np.float32)
        live = np.zeros((frames, self.voices), np.float32)
        engines = (self._seq, self._live) if self.two_engines else (self._seq,)
        refresh = False
        for t in todo:
            if t[0] == "on":
                if t[1] in self._live_on:
                    self._live.midi(0x80, t[1], 0)
                self._live.midi(0x90, max(0, min(127, t[1])), max(1, min(127, t[2])))
                self._live_on.add(t[1])
                self._live_left = LIVE_TAIL
            elif t[0] == "off":
                if t[1] in self._live_on:
                    self._live.midi(0x80, t[1], 0)
                    self._live_on.discard(t[1])
            elif t[0] == "param":
                for inst in engines:
                    self._apply(inst, t[1], t[2])
            elif t[0] == "raw":
                for inst in engines:
                    inst.set(t[1], t[2])
            elif t[0] == "refresh":
                refresh = True
            elif t[0] == "all_off":
                for note in list(self._sounding):
                    self._seq.midi(0x80, note, 0)
                self._held = []
                self._sounding.clear()
                for note in list(self._live_on):
                    self._live.midi(0x80, note, 0)
                self._live_on.clear()
        if refresh:
            self._refresh()
        # what happens in this block, in order: notes let go (0) before notes played (1) at the same time
        acts, keep = [], []
        for left, note, pid in self._held:
            if left < frames:
                acts.append((max(0, int(left)), 0, note, 0, None, pid))
            else:
                keep.append([left - frames, note, pid])
        self._held = keep
        for offset, note, vel, locks in events:
            if not 0 <= note <= 127:
                continue
            locks = dict(locks)
            gate = max(1, int(locks.pop("gate", 4410)))
            self._play_id += 1
            pid = self._play_id
            acts.append((offset, 1, note, vel, locks, pid))
            if offset + gate < frames:
                acts.append((offset + gate, 0, note, 0, None, pid))
            else:
                self._held.append([offset + gate - frames, note, pid])
        acts.sort(key=lambda a: (a[0], a[1]))
        buf = np.zeros((frames, 2), np.float32)
        pos = 0
        for offset, kind, note, vel, locks, pid in acts:
            offset = max(pos, min(frames, offset))
            if offset > pos:
                self._seq.render(buf[pos:offset])
                pos = offset
            if kind == 0:
                # the same note played again before this one ended: the newer play owns it, this late release is dropped
                # (it would cut the new note short: the stutter of short per-note lanes)
                if self._sounding.get(note) == pid:
                    self._seq.midi(0x80, note, 0)
                    del self._sounding[note]
                continue
            if note in self._sounding:
                self._seq.midi(0x80, note, 0)            # (still sounding from before: let go first, then play it again)
            for p in self._locked[0] - set(locks):
                self._apply(self._seq, p, self.values[p])
            for p, v in locks.items():
                if isinstance(p, int) and 0 <= p < self.param_count:
                    self._apply(self._seq, p, v)
            self._locked[0] = set(p for p in locks if isinstance(p, int) and 0 <= p < self.param_count)
            self._seq.midi(0x90, note, max(1, min(127, vel)))
            self._sounding[note] = pid
        if pos < frames and seq_awake(self, frames, bool(acts or self._held)):     # notes still held: awake
            self._seq.render(buf[pos:])
        seq = np.zeros((frames, 2), np.float32)
        seq[:] = buf
        if self._live_on:
            self._live_left = LIVE_TAIL                  # a key is down: stay awake until it's let go, plus the tail
        if self.two_engines and with_live and self._live_left > 0:
            live = np.zeros((frames, 2), np.float32)
            self._live.render(live)
            self._live_left -= frames
        else:
            live = np.zeros((frames, 2), np.float32)
        return seq, live

    def pans(self):
        return np.eye(2, dtype=np.float32)

    def sends(self):
        r, d = self.fx_sends
        return np.full(2, r / 127, np.float32), np.full(2, d / 127, np.float32)

MIN_TAKE = 0.25                     # seconds: CATCH keeps no take shorter than this (native/catch/catch.cc MINREC)
CATCH = {"engine": None}            # the audio Engine (mpcui/catchlink.py sets it): its project folder is where CATCH keeps its takes


class Catch(Module):
    """CATCH: sixteen pads that sample (native/catch/catch.cc). Hold an empty pad and it records the audio input; let go and the pad
    plays what it caught. ERASE + a pad (or Shift + a pad) clears it; hold the empty pad again to record. The takes are wav files in the project's folder
    (catch/pad01.wav ...), so they travel with the project. Its INPUT setting is SETTINGS > INPUT."""
    wake_input = True               # it reads the audio input to record it, so the core feeds it and never lets it sleep (but it is no GUITAR)
    no_fast = True                  # the pads are held, not tapped: the core's own fast hits (which let go at once) are not used
    FILES = "catch"

    def __init__(self, mid):
        super().__init__(mid)
        self._dir = None
        self._rec = None            # the lane being recorded
        self._full = [False] * 16
        self._waves = {}
        self._input_i = self.index.get("input")

    # ------------------------------------------------------------ the project's folder
    def _folder(self):
        eng = CATCH["engine"]
        if eng is None:
            return None
        try:
            return os.path.join(eng.project_dir, self.FILES)
        except Exception:               # noqa: BLE001
            return None

    def _bind(self):
        d = self._folder()
        if d and d != self._dir:
            self._dir = d
            self._seq.set("ui_dir", d)
        return d

    def kit(self):
        if self._bind():
            self._seq.set("ui_save", "1")           # (a thread writes the takes that aren't on disk yet; ui_busy says when it is done)
        return super().kit()

    def load_kit(self, values):
        values = list(values)
        super().load_kit(values)
        if self._input_i is not None:
            self.values[self._input_i] = self._input_value()    # (INPUT is the SETTINGS one, not the song's)
        fresh = self._folder() != self._dir                     # (only a folder it has not read yet is read: a take in memory is never swapped for an older file)
        if self._bind():
            print("CATCH load_kit: %s" % ("reading takes from " + str(self._dir) if fresh else "takes kept"), flush=True)     # (app.log: when a pad's sample could change)
            if fresh:
                self._seq.set("ui_load", "1")
            self.refresh_full()

    def init_kit(self):
        """A new, empty project: the pads have nothing in them (the last project's takes stay in its own folder)."""
        super().init_kit()
        self._seq.set("ui_clear", "1")
        self._full = [False] * 16
        self._waves = {}
        self._dir = None                                  # (bound again to the new project's folder at its first save)
        print("CATCH init_kit: takes cleared", flush=True)

    def wait_saved(self, seconds=15.0):
        """Wait for the takes' files to be written (before the project's folder moves)."""
        end = time.monotonic() + seconds
        while time.monotonic() < end and (self._seq.get("ui_busy") or "0") != "0":
            time.sleep(0.02)

    # ------------------------------------------------------------ INPUT is SETTINGS > INPUT
    @staticmethod
    def _input_value():
        try:
            import inputsrc                             # (mpcui/inputsrc.py: the Sample's; elsewhere there is only REAR)
            return inputsrc.CHOICES.index(inputsrc.STATE["src"])
        except Exception:                               # noqa: BLE001
            return 0

    def get_param(self, index):
        if index == self._input_i:
            try:
                return self._input_value()
            except Exception:       # noqa: BLE001
                pass
        return super().get_param(index)

    def set_param(self, index, value):
        if index == self._input_i:
            try:
                import inputsrc
                inputsrc.STATE["src"] = inputsrc.CHOICES[max(0, min(2, int(value)))]
                inputsrc.save()
                inputsrc.apply()
            except Exception as ex:     # noqa: BLE001
                print("CATCH input:", ex, flush=True)
        super().set_param(index, value)

    def extra_step(self, which, delta):
        """KNOB FX, pad 15 / 16 + the wheel: INPUT / BACKING one choice along."""
        i = self.index.get(("input", "backing")[which])
        if i is None:
            return
        cur = int(round(self.get_param(i)))
        new = max(0, min(2, cur + (1 if delta > 0 else -1)))
        if new != cur:
            self.set_param(i, new)
            self._changed()

    # ------------------------------------------------------------ the pads
    def refresh_full(self):
        s = self._seq.get("ui_full") or ""
        if len(s) == 16 and set(s) <= {"0", "1"}:          # (anything else is not an answer: keep what it knew, never take a full pad for an empty one)
            self._full = [c == "1" for c in s]
        return self._full

    def full(self, lane):
        return self._full[lane] if 0 <= lane < 16 else False

    def _cmd(self, key, value):
        with self._lock:
            self._pending.append(("raw", key, value))

    def _changed(self):
        eng = CATCH["engine"]
        if eng is not None:
            try:
                with eng.lock:
                    eng.dirty.add(-1)       # the project has something new to save (its takes)
            except Exception:           # noqa: BLE001
                pass

    # ------------------------------------------------------------ BACKING: what plays while a pad records
    def _backing(self):
        i = self.index.get("backing")
        return int(self.values[i]) if i is not None else 0

    def _backing_start(self):
        eng = CATCH["engine"]
        self._started = False
        mode = self._backing()
        if eng is None or mode == 0:
            return
        if mode == 1:
            try:
                import metronome                    # (mpcui/metronome.py: the Sample's clicks, made in the bridge)
                metronome.catch_click(True)
                self._clicking = True
            except Exception as ex:                 # noqa: BLE001
                print("CATCH click:", ex, flush=True)
        elif mode == 2 and not eng.playing:         # the song from the top (if it is already playing, it carries on and is left alone)
            eng.sync_start(0.0)
            self._started = True

    def _backing_stop(self):
        if getattr(self, "_clicking", False):
            self._clicking = False
            try:
                import metronome
                metronome.catch_click(False)
            except Exception:                       # noqa: BLE001
                pass
        if getattr(self, "_started", False):
            self._started = False
            eng = CATCH["engine"]
            if eng is not None:
                eng.sync_stop()

    def pad_down(self, lane, vel, shift=False, erase=False):
        """A pad pressed. Returns what happened, for the screen: "CLEARED", "RECORDING", or None (it played)."""
        if not 0 <= lane < 16:
            return None
        self.refresh_full()
        if erase or shift:                           # ERASE + pad, or Shift + pad: clears it (and only that: hold the pad again to record)
            self._cmd("ui_erase", lane + 1)
            self._full[lane] = False
            for name in ("start", "end", "mode", "level", "attack", "release", "pitch", "norm"):     # (and everything else about the pad goes back to the start)
                i = self.index.get("pad%d_%s" % (lane + 1, name))
                if i is not None:
                    self.set_param(i, self.init_values[i])
            self._changed()
            return "CLEARED"
        if shift or not self._full[lane]:
            self._rec = lane
            self._rec_t = time.monotonic()
            self._cmd("ui_recstart", lane + 1)
            self._backing_start()
            return "RECORDING"
        with self._lock:
            self._pending.append(("on", FIRST_PAD + lane, max(1, min(127, int(vel)))))
        return None

    def pad_up(self, lane):
        if self._rec == lane:
            self._rec = None
            self._backing_stop()
            self._cmd("ui_recstop", lane + 1)
            if time.monotonic() - getattr(self, "_rec_t", 0.0) < MIN_TAKE:
                return "TOO SHORT"                       # (a quick tap: the module keeps nothing, the pad is still empty)
            self._full[lane] = True
            self._changed()
            threading.Timer(1.5, self._changed).start()       # (again once the module has finished the take)
            return
        with self._lock:
            self._pending.append(("off", FIRST_PAD + lane))

    def recording(self):
        return self._rec

    def pad_view(self, lane):
        """What the screen draws for a pad: its peaks, length, trim, envelope and mode (None: empty); {"rec": seconds} while it records."""
        if not 0 <= lane < 16:
            return None
        if self._rec == lane:
            try:
                return {"rec": float(self._seq.get("ui_secs%d" % (lane + 1)) or 0)}
            except ValueError:
                return {"rec": 0.0}
        peaks = self.wave(lane)
        if not peaks:
            return None

        def val(name):
            return self.get_param(self.index["pad%d_%s" % (lane + 1, name)])
        try:
            secs = float(self._seq.get("ui_secs%d" % (lane + 1)) or 0)
        except ValueError:
            secs = 0.0
        return {"peaks": peaks, "secs": secs, "start": val("start") / 127.0, "end": val("end") / 127.0,
                "attack": (val("attack") / 127.0) ** 2 * 2.0, "release": (val("release") / 127.0) ** 2 * 4.0,
                "mode": int(round(self.values[self.index["pad%d_mode" % (lane + 1)]]))}

    def zoom(self, lane, f0, f1):
        """Pad lane's take from fraction f0 to f1 as 276 peaks (0.0-1.0, the same scale as wave()), or None."""
        if not (0 <= lane < 16) or not self.full(lane):
            return None
        a, b = int(round(max(0.0, f0) * 100000)), int(round(min(1.0, f1) * 100000))
        txt = self._seq.get("ui_zoom%d_%d_%d" % (lane + 1, a, b)) or ""
        if len(txt) < 2:
            return None
        return [int(txt[i:i + 2], 16) / 255.0 for i in range(0, len(txt) - 1, 2)]

    def wave(self, lane):
        """The pad's take as 96 peaks (0.0-1.0), or None when it is empty. Kept until the module's take changes."""
        rev = self._seq.get("ui_rev")
        w = self._waves.get(lane)
        if w is None or w[0] != rev:
            txt = self._seq.get("ui_wave%d" % (lane + 1)) or ""
            vals = [int(txt[i:i + 2], 16) / 255.0 for i in range(0, len(txt) - 1, 2)] if self.full(lane) else None
            w = self._waves[lane] = (rev, vals)
        return w[1]

    # ------------------------------------------------------------ the right-hand pads: the picked pad's sample, in the SCALE
    def _scale(self):
        import notes
        i = self.index.get("scale")
        n = int(self.values[i]) if i is not None else len(notes.SCALES) - 1
        return notes.SCALES[max(0, min(len(notes.SCALES) - 1, n))][1]

    def key(self):
        i = self.index.get("key")
        return int(self.values[i]) % 12 if i is not None else 0

    def pad_semis(self, k):
        """Semitones above the sample's own pitch for right-hand pad k (0-15): each pad a step of the scale (CHROMATIC: a semitone);
        KEY moves the scale's root up from the sample's pitch."""
        steps = self._scale()
        return self.key() + 12 * (k // len(steps)) + steps[k % len(steps)]

    def scale_index(self):
        i = self.index.get("scale")
        return max(0, min(12, int(self.values[i]))) if i is not None else 12

    def step_key(self, one):
        i = self.index.get("key")
        if i is not None:
            self.set_param(i, (self.key() + one) % 12)

    def step_scale(self, one):
        i = self.index.get("scale")
        if i is not None:
            self.set_param(i, max(0, min(12, self.scale_index() + one)))

    def pad_is_root(self, k):
        return k % len(self._scale()) == 0


class Sculpt(SynthModule):
    """SCULPT (native/sculpt/sculpt.cc): a sound turned into a cloud of grains (Clouds), played in pitch. Its SOURCE: SAMPLE
    (the library, push the wheel), RECORD (hold a pad: the input is caught; ERASE + a pad clears it; the take is
    <project>/sculpt/take.wav), LIVE (the input as it comes in) or CATCH (CATCH PAD's take, from the project's catch/ folder)."""
    wake_input = True               # RECORD and LIVE read the audio input: the core feeds it and never lets it sleep
    SOURCES = ("SAMPLE", "RECORD", "LIVE", "CATCH")

    def __init__(self, mid):
        super().__init__(mid)
        self._take = None
        self._recording = False

    def _cmd(self, key, value):
        with self._lock:
            self._pending.append(("raw", key, value))

    def source(self):
        i = self.index.get("source")
        k = int(self.values[i]) if i is not None else 0
        return self.SOURCES[max(0, min(len(self.SOURCES) - 1, k))]

    def _project(self):
        eng = CATCH["engine"]
        try:
            return eng.project_dir if eng is not None else None
        except Exception:               # noqa: BLE001
            return None

    def _bind(self):
        """Tell the module where its RECORD take lives (the project's folder; it moves when an unnamed project is named)."""
        d = self._project()
        take = os.path.join(d, "sculpt", "take.wav") if d else ""
        if take != self._take:
            self._take = take
            self._cmd("ui_take", take)

    def _catch_file(self):
        """CATCH PAD's take as a file (CATCH writes what it has first)."""
        d = self._project()
        i = self.index.get("catchpad")
        pad = int(self.get_param(i)) + 1 if i is not None else 1
        if not d:
            return ""
        try:
            eng = CATCH["engine"]
            m = eng.drums._machines.get("catch") if eng is not None else None
            if m is not None:
                m.kit()
                m.wait_saved(3.0)
        except Exception as ex:         # noqa: BLE001
            print("SCULPT: CATCH save:", ex, flush=True)
        f = os.path.join(d, "catch", "pad%02d.wav" % pad)
        return f if os.path.exists(f) else ""

    def _apply_source(self):
        self._bind()
        if self.source() == "CATCH":
            self._cmd("ui_file", self._catch_file())

    def set_param(self, index, value):
        super().set_param(index, value)
        if index in (self.index.get("source"), self.index.get("catchpad")):
            self._apply_source()

    KEYS_MARK = -7                  # kit(): [..., SENDS_MARK, reverb, delay, KEYS_MARK, {key: position, "sample_file": path}]

    def kit(self):
        """As any synth's, plus every setting by its name and the sample by its file: a newer SCULPT with its settings in another
        order (or a sample library that changed) still gets them right."""
        self._bind()
        named = {p["key"]: self.values[i] for i, p in enumerate(self.params)}
        si = self.sample_param_index
        if si is not None and 0 < self.values[si] <= len(self.files):
            named["sample_file"] = self.files[self.values[si] - 1]
        return super().kit() + [self.KEYS_MARK, named]

    def load_kit(self, values):
        values = list(values)
        named = None
        if self.KEYS_MARK in values[:-1] and isinstance(values[values.index(self.KEYS_MARK) + 1], dict):
            k = values.index(self.KEYS_MARK)
            named, values = values[k + 1], values[:k]
        if named is not None:
            sends = values[-3:] if len(values) >= 3 and values[-3] == self.SENDS_MARK else []
            base = [int(named[p["key"]]) if isinstance(named.get(p["key"]), (int, float)) else self.init_values[i]
                    for i, p in enumerate(self.params)]
            si = self.sample_param_index
            f = named.get("sample_file")
            if si is not None and f:
                base[si] = self.files.index(f) + 1 if f in self.files else 0
            values = base + sends
        super().load_kit(values)
        self._take = None
        self._apply_source()

    # ------------------------------------------------------------ RECORD: the pads catch the input
    def full(self):
        return (self._seq.get("ui_full") or "0") == "1"

    def rec_pad(self, down, erase=False):
        """A pad on its sound page with SOURCE RECORD. Returns what the screen says, or None to play the pad as a note."""
        if self.source() != "RECORD":
            return None
        if erase:
            if down:
                self._recording = False
                self._cmd("ui_erase", "1")
                return "CLEARED"
            return ""
        if down and not self._recording and not self.full():
            self._bind()
            self._recording = True
            self._rec_t = time.monotonic()
            self._cmd("ui_recstart", "1")
            return "RECORDING"
        if not down and self._recording:
            self._recording = False
            self._cmd("ui_recstop", "1")
            return "TOO SHORT" if time.monotonic() - getattr(self, "_rec_t", 0.0) < 0.25 else "CAUGHT"
        return None

    def recording(self):
        return self._recording

    # ------------------------------------------------------------ for the screen (mpcui/soundpage.py)
    def wave(self):
        """The source as 96 peaks (0.0-1.0), or None. Kept until the module's source changes."""
        rev = self._seq.get("ui_rev")
        w = getattr(self, "_wave", None)
        if w is None or w[0] != rev:
            txt = self._seq.get("ui_wave") or ""
            vals = [int(txt[i:i + 2], 16) / 255.0 for i in range(0, len(txt) - 1, 2)] or None
            w = self._wave = (rev, vals)
        return w[1]

    def mods(self):
        """The four modulators now (-1.0 .. 1.0)."""
        try:
            return [float(x) for x in (self._seq.get("ui_mods") or "").split(",")][:4]
        except ValueError:
            return [0.0] * 4

    def value(self, key):
        """A setting's knob position as 0.0-1.0 (menus: the choice's number)."""
        i = self.index.get(key)
        if i is None:
            return 0.0
        p = self.params[i]
        return self.values[i] if p["kind"] == "menu" else self.values[i] / float(max(1, p["steps"]))

    def text(self, key):
        i = self.index.get(key)
        return self.value_text(i) if i is not None else ""


def make(mid):
    """The instrument for a module id: a drum machine or a synth."""
    if mid == "catch":
        return Catch(mid)
    if mid == "sculpt":
        return Sculpt(mid)
    return SynthModule(mid) if catalog.BY_ID[mid]["kind"] == "synth" else Module(mid)
