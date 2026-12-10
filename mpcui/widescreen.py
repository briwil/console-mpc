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


def install(menu_mod):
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


def wide_state():
    import screenview
    t0 = time.monotonic()
    screenview._asked = t0
    try:
        st = screenview.state()
    except Exception as ex:                              # noqa: BLE001
        st = {"page": "tape", "error": str(ex)[:120]}
    st.pop("screen", None)
    n = _native()
    st["wide"] = getattr(n, "WIDE", "other") if n is not None else "other"
    st["frame_n"] = getattr(n, "_seq", 0) if n is not None else 0
    try:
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
    st["ms"] = round((time.monotonic() - t0) * 1000, 1)  # (how long this took on the Sample, for the Pi's debug line)
    return st


def _patch(sv):
    H = sv._Handler
    original = H.do_GET

    def do_GET(self):
        path = self.path.split("?")[0]
        try:
            if path == "/wide":
                self._send(json.dumps(wide_state(), separators=(",", ":")).encode(), "application/json")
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
