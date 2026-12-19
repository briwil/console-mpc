"""Saving a Sampler drum's trim over its sample file, on the MPC Sample (the TRIM page: ATTACK, IN, OUT, NORMALIZE; the waveform and its IN / OUT
lines are drawn by soundpage.py). Push the wheel on the TRIM page: it asks (the popup), and PUSH again writes the part between IN and OUT (and
NORMALIZE, if on) over the file itself (brick/trimsave.py: same kind of file, same channels and rate); BACK or anything else: never mind.
The file is whole again afterwards, so IN, OUT and NORMALIZE go back to the start on every drum that plays it (the attack stays), and the drums
read it again. Elsewhere the push opens the sample list as ever. Console's own files are not changed."""
import os
import sys
import time

try:
    import trimsave                            # packed next to this file
except ImportError:                            # run from the repository
    sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "brick"))
    import trimsave

PUSH, BACK, WHEEL, ERASE = 3, 51, 14, 119
ASK = [0.0]                                    # until when a push confirms (0: not asked)
WAIT = 8.0


def _on_trim(T):
    """(the Sampler, its TRIM page's settings) when that page is up with a sample on the drum, else None."""
    try:
        e = T.engine
        d = e.drums if e else None
        if d is None or not getattr(d, "_samplerx", False) or not T.drum_page or T.seq_page or T.fx_page or T.inst_page or T.song_page:
            return None
        if T.sbrowse.active or T.punch.active() or T.auto.active() or T.mlfo.active() or getattr(T, "arp_pop", 0) or getattr(T, "pads_pop", 0):
            return None
        pages = T.drum_pages()
        name, params = pages[min(T.drum_tab, len(pages) - 1)]
        if str(name) != "TRIM" or len(params) < 4 or not d.wave_path(T.drum_voice):
            return None
        return d, params
    except Exception:                                           # noqa: BLE001
        return None


def save(T, d, params):
    """Writes the trim over the file. Returns the words for the popup."""
    import sampler
    voice = T.drum_voice
    path = d.wave_path(voice)
    x = sampler.read_wav(path)
    if x is None or not len(x):
        return "CAN'T READ THE FILE"
    dur = len(x) / float(sampler.RATE)
    a, b, norm = (int(d.get_param(p)) for p in params[1:4])
    start = a / 127.0 * dur
    end = None if b >= 127 else b / 127.0 * dur
    if end is not None and end - start < 0.01:
        start, end = 0.0, None                                  # (IN after OUT: the whole sample plays, so that is what is kept)
    if start <= 0.0 and end is None and not norm:
        return "NOTHING TO SAVE"
    if not trimsave.save(path, start, end, bool(norm)):
        return "CAN'T SAVE THIS KIND OF FILE"
    d._cache.clear()
    for v in range(sampler.LANES):                              # every drum that plays this file: whole again (its IN / OUT were of the old one)
        if any(0 < d.values[sampler.sample_param(v, w)] <= len(d.files) and d.files[d.values[sampler.sample_param(v, w)] - 1] == path
               for w in range(sampler.SAMPLES)):
            for k, value in ((1, 0), (2, 127), (3, 0)):
                d.values[sampler.ALL + k * sampler.LANES + v] = value
    for i in range(d.param_count):                              # ... and read the file again
        if sampler.is_sample(i) and 0 < d.values[i] <= len(d.files) and d.files[d.values[i] - 1] == path:
            d.set_param(i, d.values[i])
    try:
        import soundpage
        for k in [k for k in soundpage.WAVE if k == path or (isinstance(k, tuple) and k[0] == path)]:
            del soundpage.WAVE[k]
    except Exception:                                           # noqa: BLE001
        pass
    return "SAVED %s" % os.path.splitext(os.path.basename(path))[0].upper()[:18]


def handle(board, num, val):
    """Called by stepentry's cc before the rest. True when the TRIM page took the message."""
    T = board.T
    asked = ASK[0] and time.monotonic() < ASK[0]
    if not asked:
        ASK[0] = 0.0
    if num not in (PUSH, BACK, WHEEL, ERASE) or not val:
        return False
    got = _on_trim(T)
    if got is None:
        ASK[0] = 0.0
        return False
    d, params = got
    if num == PUSH and not board.shift:
        if asked:
            ASK[0] = 0.0
            try:
                T.say(save(T, d, params), 3)
                import threading
                threading.Timer(0.15, T.engine.hit, (T.drum_voice, 110)).start()
            except Exception as ex:                              # noqa: BLE001
                print("trim save failed:", type(ex).__name__, ex, flush=True)
                T.say("SAVE FAILED", 3)
        else:
            ASK[0] = time.monotonic() + WAIT
            name = os.path.splitext(os.path.basename(d.wave_path(T.drum_voice) or ""))[0].upper()[:16]
            T.say("SAVE TRIM OVER %s? PUSH = YES" % name, WAIT)
        return True
    if asked and num in (BACK, ERASE):
        ASK[0] = 0.0                                             # never mind
        return num == BACK
    return False
