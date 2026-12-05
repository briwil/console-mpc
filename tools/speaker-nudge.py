# Runs ON the MPC Sample (speaker-nudge.sh sends it): turns the built-in speaker's switch off and on again (or sets it),
# and prints what the switch read before and after. Nothing else is changed.
import ctypes
import sys
import time

mode = sys.argv[1] if len(sys.argv) > 1 else "cycle"
A = ctypes.CDLL("libasound.so.2")
P = ctypes.c_void_p
for f in ("snd_ctl_open", "snd_ctl_elem_write", "snd_ctl_elem_read", "snd_ctl_close", "snd_ctl_elem_id_malloc", "snd_ctl_elem_value_malloc"):
    getattr(A, f).restype = ctypes.c_int
for f in ("snd_ctl_elem_id_set_interface", "snd_ctl_elem_id_set_name", "snd_ctl_elem_value_set_id", "snd_ctl_elem_value_set_boolean",
          "snd_ctl_elem_id_free", "snd_ctl_elem_value_free", "snd_ctl_close"):
    getattr(A, f).restype = None
A.snd_ctl_elem_value_get_boolean.restype = ctypes.c_int
A.snd_ctl_elem_id_set_interface.argtypes = [P, ctypes.c_int]
A.snd_ctl_elem_id_set_name.argtypes = [P, ctypes.c_char_p]
A.snd_ctl_elem_value_set_id.argtypes = [P, P]
A.snd_ctl_elem_value_set_boolean.argtypes = [P, ctypes.c_uint, ctypes.c_long]
A.snd_ctl_elem_value_get_boolean.argtypes = [P, ctypes.c_uint]
A.snd_ctl_elem_write.argtypes = [P, P]
A.snd_ctl_elem_read.argtypes = [P, P]
A.snd_ctl_elem_id_free.argtypes = [P]
A.snd_ctl_elem_value_free.argtypes = [P]
A.snd_ctl_close.argtypes = [P]

ctl = P()
r = A.snd_ctl_open(ctypes.byref(ctl), b"hw:2", 0)
if r < 0:
    print("could not open the sound card (%d)" % r)
    sys.exit(1)


def element(name):
    eid, val = P(), P()
    A.snd_ctl_elem_id_malloc(ctypes.byref(eid))
    A.snd_ctl_elem_value_malloc(ctypes.byref(val))
    A.snd_ctl_elem_id_set_interface(eid, 2)
    A.snd_ctl_elem_id_set_name(eid, name.encode())
    A.snd_ctl_elem_value_set_id(val, eid)
    return eid, val


def get(name):
    eid, val = element(name)
    r = A.snd_ctl_elem_read(ctl, val)
    v = A.snd_ctl_elem_value_get_boolean(val, 0) if r >= 0 else None
    A.snd_ctl_elem_id_free(eid)
    A.snd_ctl_elem_value_free(val)
    return v


def put(name, on):
    eid, val = element(name)
    A.snd_ctl_elem_value_set_boolean(val, 0, 1 if on else 0)
    r = A.snd_ctl_elem_write(ctl, val)
    A.snd_ctl_elem_id_free(eid)
    A.snd_ctl_elem_value_free(val)
    return r


N = "Builtin Speaker Switch"
print("before: speaker switch = %s, headphones jack = %s" % (get(N), get("Headphones Jack")))
if mode == "cycle":
    print("off: %s" % put(N, False))
    time.sleep(1.5)
    print("on:  %s" % put(N, True))
elif mode in ("on", "off"):
    print("%s: %s" % (mode, put(N, mode == "on")))
print("after:  speaker switch = %s" % get(N))
A.snd_ctl_close(ctl)
