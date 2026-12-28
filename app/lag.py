"""Writes every freeze longer than a third of a second to app/lag.txt: how long, the page, what the busy code was, and the
memory (a Brick short of memory goes to the card, which stops everything)."""
import os
import sys
import threading
import time

FILE = os.path.join(os.environ.get("CONSOLE_APP_HOME", "/userdata/console-brick/app"), "lag.txt")
LONG = 0.3
_start = time.monotonic()
_beat = [None, "?"]                       # the loop: when it last went round, and on which page


def memory():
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
    seen, stack, where = None, "", "?"
    while True:
        time.sleep(0.1)
        beat = _beat[0]
        if beat != seen:
            if seen is not None and beat - seen > LONG:
                write("froze %.1f s on %s | %s | %s" % (beat - seen, where, stack or "(not caught)", memory()))
            seen, stack, where = beat, "", _beat[1]
        elif not stack and time.monotonic() - beat > LONG:
            stack = _where(ident)


def start():
    """A new run: an empty file, and the watcher."""
    try:
        open(FILE, "w").close()
    except OSError:
        return
    _beat[0] = time.monotonic()
    threading.Thread(target=_watch, args=(threading.get_ident(),), name="lag", daemon=True).start()
    write("console running | " + memory())


def beat(page):
    """Once every time round the main loop."""
    _beat[1] = page
    _beat[0] = time.monotonic()
