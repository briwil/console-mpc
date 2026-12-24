"""Writes every freeze longer than a third of a second to lag.txt: how long, the page, what the busy code was, and the
memory (a Brick short of memory goes to the card, which stops everything)."""
import os
import sys
import threading
import time

FILE = os.path.join(os.environ.get("CONSOLE_HOME", "/userdata/console-brick"), "lag.txt")
LONG = 0.3
_start = time.monotonic()
_beat = [None]                       # Console's loop: when it last went round


def page():
    try:
        with open("/tmp/console-wide") as fh:
            return fh.read().strip() or "?"
    except OSError:
        return "?"


def memory():
    """free and swapped MB, and how often this program has had to wait for the card for its own memory."""
    try:
        with open("/proc/meminfo") as fh:
            m = {line.split(":")[0]: int(line.split()[1]) // 1024 for line in fh}
        with open("/proc/self/stat") as fh:
            faults = int(fh.read().rsplit(")", 1)[1].split()[9])
        return "free %d MB, swapped %d MB, card waits %d" % (m["MemAvailable"], m["SwapTotal"] - m["SwapFree"], faults)
    except (OSError, KeyError, ValueError, IndexError):
        return ""


def write(words):
    try:
        with open(FILE, "a") as fh:
            fh.write("%7.1f s  %s\n" % (time.monotonic() - _start, words))
    except OSError:
        pass


def _where(ident):
    frame, out = sys._current_frames().get(ident), []
    while frame is not None and len(out) < 6:
        code = frame.f_code
        out.append("%s:%d %s" % (os.path.basename(code.co_filename), frame.f_lineno, code.co_name))
        frame = frame.f_back
    return " < ".join(out)


def _watch(ident):
    seen, stack = None, ""
    while True:
        time.sleep(0.1)
        beat = _beat[0]
        if beat != seen:
            if seen is not None and beat - seen > LONG:
                write("console froze %.1f s on %s | %s | %s" % (beat - seen, page(), stack or "(not caught)", memory()))
            seen, stack = beat, ""
        elif not stack and time.monotonic() - beat > LONG:
            stack = _where(ident)


def install():
    """Inside Console: song mode's tick runs once every time round the main loop, so it is the heartbeat."""
    import movesong
    if getattr(movesong.Song, "_lag_tick", False):
        return
    tick = movesong.Song.tick

    def tick_timed(self):
        now = time.monotonic()
        if _beat[0] is None:
            _beat[0] = now
            threading.Thread(target=_watch, args=(threading.get_ident(),), name="lag", daemon=True).start()
        _beat[0] = now
        tick(self)

    movesong.Song.tick, movesong.Song._lag_tick = tick_timed, True
    write("console running | " + memory())


_last = [None, "?"]


def viewer():
    """In the viewer, once every time round its loop."""
    now = time.monotonic()
    if _last[0] is not None and now - _last[0] > LONG:
        write("screen froze %.1f s, %s to %s" % (now - _last[0], _last[1], page()))
    _last[0], _last[1] = now, page()
