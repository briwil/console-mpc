"""The wide screen: a Raspberry Pi with a 1280 x 400 screen, plugged into the Sample's USB-C port (its program is in
wide/ in this repo). The Pi asks the Sample what to show over the USB cable's network, about 15 times a second;
with no Pi plugged in nothing asks and nothing is worked out.

This starts Console's big-screen server (console/move/screenview.py, on port 8737: the tape, the sequencer, the sound
page, the mixer as data) and adds two things to it:
    /wide   that state, plus which of our pages is on the Sample's screen ("page") and its frame counter
    /frame  the Sample's screen as it is now: "RGB3" + 320 x 240 RGB bytes, or "BIT1" + the Move screen (128 x 64,
            one bit per pixel) on the pages that still show it. The Pi draws this, made bigger, for every page
            it has no wide design of its own for.
SETTINGS keeps no EXTERNAL SCREEN row (that row is the Move's phone page)."""
import json
import sys
import time

import nobigscreen

PORT = 8737               # (not 8080: kept clear of anything of the Sample's own)


def _slow_waves(sv):
    """screenview works a checksum over every channel's whole waveform on each state (slow on a long tape). The wide screen
    asks 15 times a second, so the checksums are only redone about twice a second."""
    real = sv._wave_id
    seen = {}
    real_seq = sv.seq_data

    def seq_data(T):                                     # (the sequencer's clock is read at the start of this)
        _stamp["clock"] = time.monotonic()
        return real_seq(T)
    sv.seq_data = seq_data

    def wave_id(c):
        now = time.monotonic()
        hit = seen.get(c)
        if hit and now - hit[0] < 0.5:
            return hit[1]
        tag = real(c)
        seen[c] = (now, tag)
        return tag
    sv._wave_id = wave_id
    try:                                                 # the list of instruments installed: looked up on the disk (576 file checks) for each of
        import drums                                     # the 8 tracks, on every state. It only changes when one is installed: keep it a minute.
        real_m = drums.available_machines
        kept = {}

        def available_machines():
            now = time.monotonic()
            if not kept or now - kept["t"] > 60:
                kept["v"], kept["t"] = real_m(), now
            return list(kept["v"])
        drums.available_machines = available_machines
    except Exception:                                    # noqa: BLE001
        pass


def install(menu_mod):
    try:
        sys.setswitchinterval(0.0002)                     # (threads swap over more often, so the Pi's thread isn't kept waiting)
    except Exception:                                    # noqa: BLE001
        pass
    """Instead of nobigscreen.install: the real screen server, without its settings row."""
    menu_mod.SETTINGS = nobigscreen._Settings(r for r in menu_mod.SETTINGS if r != "SCREEN")
    import os
    os.environ.setdefault("CONSOLE_SCREEN_PORT", str(PORT))
    os.environ.setdefault("CONSOLE_SCREEN_NICE", "0")            # (asked 15 times a second: it must not wait behind the screen drawing)
    try:
        import screenview
    except Exception:                                    # noqa: BLE001
        import traceback
        print("wide screen is off:\n" + traceback.format_exc(), flush=True)
        nobigscreen.install(menu_mod)
        return
    screenview._screen_b64 = lambda: ""                   # (never used here: /frame has the screen)
    _slow_waves(screenview)
    _patch(screenview)


def _native():
    return sys.modules.get("native")


def _frame():
    """The Sample's screen now, as bytes (see above), or b"" before the first frame."""
    n = _native()
    if n is not None and getattr(n, "WIDE", "other") not in ("other", "menu") and n._last is not None:
        return b"RGB3" + n._last
    import numpy as np
    import screenview
    screenview._asked = time.monotonic()                 # (so Console keeps a copy of the Move screen for us)
    f = screenview._frame
    if f is None:
        return b""
    return b"BIT1" + np.packbits(f.astype(bool), axis=1).tobytes()


_hist = {"id": None, "lanes": [[] for _ in range(4)]}       # SCULPT's modulators' recent values, for their lines (as the Sample's own page)


def _sculpt_view(d, page):
    """The picture for SCULPT's page (what the Sample draws above the settings), as numbers the Pi draws:
    the source with the grains (SAMPLE), the filter's shape, the reverb tail and the pads' envelope (SPACE), the modulators' lines (MOD)."""
    import numpy as np
    if not (hasattr(d, "wave") and hasattr(d, "mods") and hasattr(d, "value")):
        return None
    page = str(page).upper()
    mods = d.mods()
    if _hist["id"] != id(d):
        _hist["id"], _hist["lanes"] = id(d), [[] for _ in range(4)]
    for k in range(4):
        lane = _hist["lanes"][k]
        lane.append(round(float(mods[k]), 3) if k < len(mods) else 0.0)
        del lane[:-240]
    if page == "SAMPLE":
        peaks = d.wave() or []
        out = []
        if peaks:
            p = np.interp(np.linspace(0, len(peaks) - 1, 240), np.arange(len(peaks)), np.asarray(peaks, float))
            p = p / max(float(p.max()), 0.02)
            out = [int(round(v * 100)) for v in p]
        return {"kind": "sample", "peaks": out, "pos": round(float(d.value("position")), 3),
                "size": round(float(d.value("size")), 3), "src": d.text("source")}
    if page == "FILTER":
        return {"kind": "filter", "cut": round(float(d.value("cutoff")), 3), "res": round(float(d.value("reso")), 3),
                "tuned": bool(d.value("tuned")), "type": int(d.value("ftype"))}
    if page == "SPACE":
        return {"kind": "space", "amt": round(float(d.value("reverb")), 3), "dec": round(float(d.value("decay")), 3),
                "att": round(float(d.value("attack")), 3), "rel": round(float(d.value("release")), 3)}
    if page.startswith("MOD"):
        lit = [0, 1] if "1" in page.split()[-1].split("-")[0] else [2, 3]
        return {"kind": "mod", "lanes": [list(l) for l in _hist["lanes"]], "lit": lit,
                "shapes": [d.text("m%dshape" % (k + 1)) for k in range(4)]}
    return None



_wavefiles = {}


def _catch_view(d, T):
    """CATCH's pad: the take's shape (240 values), the trim, the envelope's numbers; or that it is empty / recording."""
    import numpy as np
    v = d.pad_view(T.drum_voice)
    if v is None:
        return {"kind": "catch", "empty": True}
    if "rec" in v:
        return {"kind": "catch", "rec": round(float(v["rec"]), 1)}
    pk = np.asarray(v["peaks"], float)
    if len(pk) < 2:
        return {"kind": "catch", "empty": True}
    pk = np.interp(np.linspace(0, len(pk) - 1, 240), np.arange(len(pk)), pk)
    pk = pk / max(float(pk.max()), 0.02)
    return {"kind": "catch", "peaks": [int(round(float(x) * 100)) for x in pk], "start": round(float(v["start"]), 4),
            "end": round(float(v["end"]), 4), "secs": round(float(v["secs"]), 3), "attack": round(float(v["attack"]), 4),
            "release": round(float(v["release"]), 4), "mode": int(bool(v["mode"]))}


def _file_view(d, T):
    """MrSample's loaded sample / the Sampler pad's sample: its shape as 240 top and bottom values (what the Sample draws on the first page)."""
    import numpy as np
    path = None
    si = getattr(d, "sample_param_index", None)
    if si is not None:
        v = d.get_param(si)
        if 1 <= v <= len(d.files):
            path = d.files[int(v) - 1]
    elif hasattr(d, "wave_path"):
        path = d.wave_path(T.drum_voice)
    if not path:
        return {"kind": "wave", "hi": [], "lo": []}
    hit = _wavefiles.get(path)
    if hit is None:
        _wavefiles[path] = hit = {"kind": "wave", "hi": [], "lo": [], "wait": True}      # (read in the background: not on the state's time)

        def work():
            try:
                import sampler
                x = sampler.read_wav(path)
                if x is None or not len(x):
                    return
                x = np.asarray(x, np.float32)
                if x.ndim > 1:
                    x = x.mean(axis=1)
                n = 240
                if len(x) < n:
                    x = np.pad(x, (0, n - len(x)))
                x = x[:len(x) // n * n].reshape(n, -1)
                peak = max(1e-6, float(np.abs(x).max()))
                _wavefiles[path] = {"kind": "wave", "hi": [int(round(max(0.0, float(v)) / peak * 100)) for v in x.max(axis=1)],
                                    "lo": [int(round(max(0.0, -float(v)) / peak * 100)) for v in x.min(axis=1)]}
            except Exception:                            # noqa: BLE001
                _wavefiles[path] = {"kind": "wave", "hi": [], "lo": []}
        import threading
        threading.Thread(target=work, daemon=True, name="wide wave").start()
    if len(_wavefiles) > 40:
        _wavefiles.pop(next(iter(_wavefiles)))
    return hit


def _auto_clock(T, st):
    """AUTOMATION: what the Pi needs to work the playing step out between answers (as the sequencer page does)."""
    a = T.auto
    e = T.engine
    seq = e.seq
    if not e.playing or a.rec(a.key()):
        return
    fpb = e.frames_per_beat()
    if a.synth():
        spb, length = seq.pattern.steps_per_beat(), seq.pattern.length
    else:
        ln = seq.lane(T.seqp.lane)
        spb, length = ln.steps_per_beat(), ln.length
    st["auto"].update({"clock": round(e._heard_frame() / fpb, 5), "anchor": round(seq.anchor / fpb, 5), "spb": spb,
                       "length": length, "trip": bool(seq.trip)})
    st["_clock_at"] = time.monotonic()                   # (when the clock was read)


def _song_data(T):
    """The song page: every row (a pattern per instrument, played X times), the picked and the playing row."""
    sg = T.song
    sg.check_song()
    slots = sg.slots()
    return {"on": bool(sg.on), "loop": bool(sg.loop), "pick": sg.pick, "playing": sg.playing_row, "cur": sg.cur,
            "slots": [{"slot": s, "name": str(sg.short(s))} for s in slots],
            "rows": [{"pats": {str(s): r["pats"].get(s) for s in slots}, "repeat": r["repeat"]} for r in sg.rows]}


def _make_data(T):
    """The instrument list: each of the 8 slots with its name, kind and picture."""
    e = T.engine
    out = []
    for i in range(8):
        mid = e.slots[i]
        kind = ""
        if mid:
            try:
                kind = "SYNTH" if e.is_synth(mid) else "DRUMS"
            except Exception:                            # noqa: BLE001
                kind = ""
        out.append({"n": i + 1, "id": mid or "", "name": (T.instp.title(mid).upper() if mid else ""), "kind": kind,
                    "pat": (e.seq.current + 1) if (mid and i == e.slot) else 0})
    return {"slots": out, "row": getattr(T.instp, "row", 0)}


def _lfo_data(T, s):
    """On an LFO tab: its wave, speed and where it is now (the dot on the shape)."""
    import lfo
    ml = T.mlfo
    if ml.tab is None or ml.tab >= lfo.COUNT:
        return None
    l = ml.cur()
    e = T.engine
    last = getattr(getattr(getattr(e, "bridge", None), "_lfos", None), "last", {}) or {}
    v = last.get((e.slot, ml.tab))
    return {"wave": str(lfo.WAVES[l["wave"]]) if l["wave"] < len(lfo.WAVES) else "", "n": ml.tab + 1,
            "now": (float(v[1]) if v else None), "depth": l["depth"]}


def wide_state():
    import screenview
    t0 = time.monotonic()
    screenview._asked = t0
    try:
        st = screenview.state()
    except Exception as ex:                              # noqa: BLE001
        st = {"page": "tape", "error": str(ex)[:120]}
    t_end = time.monotonic()
    t_state = t_end - t0
    st["_pos_at"] = t_end                                # (the tape position is read at the very end of state())
    st["_clock_at"] = _stamp["clock"] or t_end
    st.pop("screen", None)
    n = _native()
    st["wide"] = getattr(n, "WIDE", "other") if n is not None else "other"
    st["frame_n"] = getattr(n, "_seq", 0) if n is not None else 0
    try:
        if st["wide"] not in ("mixer", "make"):
            raise KeyError                               # (the mixer's numbers: only where they're drawn)
        T = screenview._T
        e = T.engine
        st["mix"] = [{"n": i + 1, "name": (T.instp.title(e.slots[i]).upper()[:12] if e.slots[i] else ""),
                      "vol": round(float(e.inst_levels[i]), 3), "pan": round(float(e.inst_pans[i]), 3),
                      "mute": i in e.slot_mutes} for i in range(8)]
        st["slot"] = (e.slot + 1) if e.slot is not None else 0
    except Exception:                                    # noqa: BLE001
        pass
    if st.get("seq") and st.get("seq_id"):               # (state() already worked the pattern out: no second time)
        try:
            st["seq_static"] = json.loads(screenview._seq_cache[st["seq_id"]])
        except Exception:                                # noqa: BLE001
            pass
    try:
        T = screenview._T
        wd = st["wide"]
        if wd == "song":
            st["song"] = _song_data(T)
        elif wd == "make":
            st["make"] = _make_data(T)
        elif wd == "auto" and st.get("auto") and not st["auto"].get("error"):
            _auto_clock(T, st)
        elif wd == "lfo" and st.get("sound"):
            st["sound"]["lfo"] = _lfo_data(T, st["sound"])
    except Exception as ex:                              # noqa: BLE001
        st["extra_error"] = str(ex)[:100]
    try:
        s = st.get("sound")
        if s and n is not None and getattr(n, "_touched", None):      # a setting's pad held: it grows, as on the Sample
            t = n._touched[-1]
            if 0 <= t < len(s.get("knobs") or []):
                s["knobs"][t]["turning"] = True
    except Exception:                                    # noqa: BLE001
        pass
    try:
        s = st.get("sound")
        if s and not s.get("error") and st["wide"] in ("sound", "lfo", "other"):
            T = screenview._T
            d = T.engine.drums
            v = _sculpt_view(d, s["pages"][s["tab"]])
            if v is None and s["tab"] == 0 and hasattr(d, "pad_view"):
                v = _catch_view(d, T)
            if v is None and s["tab"] == 0 and (getattr(d, "sample_param_index", None) is not None or hasattr(d, "wave_path")):
                v = _file_view(d, T)
            if v:
                s["view"] = v
    except Exception:                                    # noqa: BLE001
        pass
    st["parts"] = "state %d  rest %d" % (t_state * 1000, (time.monotonic() - t0 - t_state) * 1000)
    st["ms"] = round((time.monotonic() - t0) * 1000, 1)  # (how long this took on the Sample, for the Pi's debug line)
    return st


_cache = {"body": b"", "asked": 0.0, "thread": None, "at": (0.0, 0.0)}
_stamp = {"clock": 0.0}


def _worker():
    """Works the state out on its own thread, about 15 times a second while the Pi is asking, so an answer to the Pi is
    only handing over the last one (it never waits behind Console's drawing)."""
    while True:
        t0 = time.monotonic()
        if t0 - _cache["asked"] < 3.0:
            try:
                n = _cache.get("n", 0) + 1
                _cache["n"] = n
                if n % 60 == 0:
                    s = _profiled()                      # (now and then: what the time goes on, written to a file)
                else:
                    s = wide_state()
                _cache["at"] = (s.pop("_pos_at"), s.pop("_clock_at"))
                _cache["body"] = json.dumps(s, separators=(",", ":")).encode()
            except Exception:                            # noqa: BLE001
                pass
            time.sleep(max(0.01, 1 / 15 - (time.monotonic() - t0)))
        else:
            time.sleep(0.2)


def _profiled():
    import cProfile
    import io
    import pstats
    pr = cProfile.Profile()
    s = pr.runcall(wide_state)
    try:
        out = io.StringIO()
        pstats.Stats(pr, stream=out).sort_stats("cumulative").print_stats(18)
        with open("/data/UserData/console/wide-prof.txt", "w") as fh:
            fh.write("one state, %d ms (%s)\n" % (s.get("ms", 0), s.get("wide")) + out.getvalue())
    except Exception:                                    # noqa: BLE001
        pass
    return s


def _latest():
    import threading
    _cache["asked"] = time.monotonic()
    if _cache["thread"] is None:
        _cache["thread"] = threading.Thread(target=_worker, daemon=True, name="wide state")
        _cache["thread"].start()
    n = 0
    while not _cache["body"] and n < 100:                # (the first time: wait for the first one)
        time.sleep(0.02)
        n += 1
    b = _cache["body"]
    if not b:
        return json.dumps(wide_state(), separators=(",", ":")).encode()
    now = time.monotonic()
    pa, ca = _cache["at"]
    return b[:-1] + (',"age":%.3f,"clock_age":%.3f}' % (now - pa, now - ca)).encode()   # (how old it is, so the Pi can allow for it)


def _patch(sv):
    H = sv._Handler
    original = H.do_GET

    def do_GET(self):
        path = self.path.split("?")[0]
        try:
            if path == "/wide":
                self._send(_latest(), "application/json")
                return
            if path == "/frame":
                self._send(_frame(), "application/octet-stream")
                return
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception as ex:                          # noqa: BLE001
            try:
                self.send_error(500, str(ex)[:100])
            except Exception:                            # noqa: BLE001
                pass
            return
        original(self)

    H.do_GET = do_GET
