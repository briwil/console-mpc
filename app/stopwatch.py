"""How long the start takes: a line in app.log for every step ("start  3.2 s  the engine"), counted from when Console was opened."""
import os
import time


def _now():
    try:
        with open("/proc/uptime") as fh:
            return float(fh.read().split()[0])
    except (OSError, ValueError):
        return time.monotonic()


try:
    BEGAN = float(os.environ["CONSOLE_T0"])          # (run.sh's own beginning)
except (KeyError, ValueError):
    BEGAN = _now()


def mark(what):
    print("start %5.1f s  %s" % (_now() - BEGAN, what), flush=True)


def instruments(cls):
    """Every instrument started gets its line (drums.Drums)."""
    get = cls.get

    def timed(self, machine):
        new = machine not in self._machines
        out = get(self, machine)
        if new:
            mark("instrument %s" % machine)
        return out

    cls.get = timed
