"""The Sample's built-in speaker stays silent after headphones are unplugged (its speaker switch gets stuck). Turning that
switch off and on again frees it, so this watches the 'Headphones Jack' (sound card 2) and does exactly that each time the
headphones come out. Plugging them in turns the speaker switch off, so only the headphones play. What happened goes to console/speaker-fix.txt."""
import ctypes
import os
import threading
import time

HOME = os.environ.get("CONSOLE_HOME", "/data/UserData/console")
LOG = os.path.join(HOME, "speaker-fix.txt")
P = ctypes.c_void_p
_started = []


def _log(text):
    try:
        with open(LOG, "a") as fh:
            fh.write("%s  %s\n" % (time.strftime("%H:%M:%S"), text))
    except OSError:
        pass


def _lib():
    A = ctypes.CDLL("libasound.so.2")
    A.snd_ctl_elem_id_set_interface.argtypes = [P, ctypes.c_int]
    A.snd_ctl_elem_id_set_name.argtypes = [P, ctypes.c_char_p]
    A.snd_ctl_elem_value_set_id.argtypes = [P, P]
    A.snd_ctl_elem_value_set_boolean.argtypes = [P, ctypes.c_uint, ctypes.c_long]
    A.snd_ctl_elem_value_get_boolean.argtypes = [P, ctypes.c_uint]
    A.snd_ctl_elem_value_get_boolean.restype = ctypes.c_int
    A.snd_ctl_elem_write.argtypes = [P, P]
    A.snd_ctl_elem_read.argtypes = [P, P]
    for f in ("snd_ctl_elem_id_free", "snd_ctl_elem_value_free"):
        getattr(A, f).argtypes = [P]
    return A


def _elem(A, iface, name):
    eid, val = P(), P()
    A.snd_ctl_elem_id_malloc(ctypes.byref(eid))
    A.snd_ctl_elem_value_malloc(ctypes.byref(val))
    A.snd_ctl_elem_id_set_interface(eid, iface)
    A.snd_ctl_elem_id_set_name(eid, name.encode())
    A.snd_ctl_elem_value_set_id(val, eid)
    return eid, val


def _get(A, ctl, iface, name):
    eid, val = _elem(A, iface, name)
    r = A.snd_ctl_elem_read(ctl, val)
    v = A.snd_ctl_elem_value_get_boolean(val, 0) if r >= 0 else None
    A.snd_ctl_elem_id_free(eid)
    A.snd_ctl_elem_value_free(val)
    return v


def _put(A, ctl, name, on):
    eid, val = _elem(A, 2, name)
    A.snd_ctl_elem_value_set_boolean(val, 0, 1 if on else 0)
    r = A.snd_ctl_elem_write(ctl, val)
    A.snd_ctl_elem_id_free(eid)
    A.snd_ctl_elem_value_free(val)
    return r


def _watch():
    try:
        A = _lib()
        ctl = P()
        if A.snd_ctl_open(ctypes.byref(ctl), b"hw:2", 0) < 0:
            _log("could not open sound card 2: speaker fix is off")
            return
        last = _get(A, ctl, 0, "Headphones Jack")             # a CARD control (jack detect), not a mixer one
        if last is None:
            _log("cannot read the headphone jack: speaker fix is off")
            return
        _log("watching the headphone jack (now %s)" % ("in" if last else "out"))
        if last:
            _put(A, ctl, "Builtin Speaker Switch", False)           # started with headphones in
        while True:
            time.sleep(0.4)
            now = _get(A, ctl, 0, "Headphones Jack")
            if now is None:
                continue
            if last and not now:                              # headphones just came out: free the speaker
                time.sleep(0.3)
                a = _put(A, ctl, "Builtin Speaker Switch", False)
                time.sleep(1.5)
                b = _put(A, ctl, "Builtin Speaker Switch", True)
                _log("headphones out: speaker switch off %s, on %s" % (a, b))
            elif now and not last:                                # headphones just went in: the speaker goes quiet
                _log("headphones in: speaker switch off %s" % _put(A, ctl, "Builtin Speaker Switch", False))
            last = now
    except Exception as e:
        _log("speaker fix stopped: %r" % (e,))


def install():
    if _started:
        return
    _started.append(1)
    threading.Thread(target=_watch, daemon=True).start()
