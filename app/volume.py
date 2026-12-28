"""The volume bar. Knulli itself changes the volume; this notices the volume buttons (read alongside Knulli, taking
nothing from it), asks the system for the level and draws a thin bar down the left of whatever page is up, for a moment.
The same way the Brick player does it."""
import glob
import os
import select
import struct
import subprocess
import threading
import time

import pygame

EVENT = struct.Struct("llHHi")           # an input event: time (2), type, code, value
KEY, DOWN_KEY, UP_KEY, MODE = 1, 114, 115, 316
STAYS = 1.5                              # s the bar stays after the last press
ASK = "knulli-audio getSystemVolume 2>/dev/null || batocera-audio getSystemVolume 2>/dev/null"

_level, _touched, _shown = None, 0.0, None


def ask():
    """The system's own answer, in percent (None: it didn't say)."""
    try:
        out = subprocess.run(os.environ.get("CONSOLE_VOLCMD", ASK), shell=True, capture_output=True, text=True, timeout=2)
        return max(0, min(100, int(out.stdout.split()[0])))
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        return None


def _watch(files):
    global _level, _touched
    held = mode = False
    until = asked = 0.0
    while files:
        ready = select.select(files, [], [], 0.1)[0]
        now = time.monotonic()
        for f in ready:
            try:
                data = os.read(f, EVENT.size * 64)
            except BlockingIOError:
                continue
            except OSError:
                data = b""
            if not data:                                     # (gone)
                files.remove(f)
                continue
            for at in range(0, len(data) - EVENT.size + 1, EVENT.size):
                _s, _u, kind, code, value = EVENT.unpack_from(data, at)
                if kind != KEY:
                    continue
                if code == MODE:
                    mode = value != 0
                elif code in (DOWN_KEY, UP_KEY):
                    held = value != 0
                    if not mode:                             # (with that held they change the brightness)
                        until = now + 0.7
        if held and not mode and until:
            until = now + 0.7
        if now < until and now - asked >= 0.15:              # (a moment after too: the system takes a little to change it)
            asked = now
            level = ask()
            if level is not None:
                _level, _touched = level, time.monotonic()


def start(paths=None):
    files = []
    for path in paths or glob.glob("/dev/input/event*"):
        try:
            files.append(os.open(path, os.O_RDONLY | os.O_NONBLOCK))
        except OSError:
            pass
    if files:
        threading.Thread(target=_watch, args=(files,), name="volume", daemon=True).start()


def showing():
    """The level to draw now, or None."""
    return _level if _level is not None and time.monotonic() - _touched < STAYS else None


def install():
    """Every frame gets the bar on top (and is left as it was underneath, so it goes away cleanly)."""
    flip = pygame.display.flip

    def flip_with_bar():
        level, screen = showing(), pygame.display.get_surface()
        if level is None:
            return flip()
        area = pygame.Rect(10, 214, 20, 340)
        under = screen.subsurface(area).copy()
        screen.fill((0, 0, 0), area)
        pygame.draw.rect(screen, (150, 150, 150), area, 2)
        high = (area.h - 8) * level // 100
        screen.fill((255, 255, 255), (area.x + 4, area.bottom - 4 - high, area.w - 8, high))
        flip()
        screen.blit(under, area)

    pygame.display.flip = flip_with_bar


def tick():
    """Once round the viewer's loop: put the bar up, move it or take it away even when the page itself hasn't changed."""
    global _shown
    now = showing()
    if now != _shown:
        _shown = now
        pygame.display.flip()
