"""SETTINGS > INPUT: sound coming in from a USB audio interface in the Brick's top port (OFF or USB). With it on, the tape's inputs
page has INPUT L and INPUT R, and a track that records from them is heard while it records."""
import ctypes
import glob
import json
import os
import re
import threading
import time

SAVE = os.path.join(os.environ.get("CONSOLE_APP_HOME", "/tmp"), "input.json")


def interface():
    """The first USB sound card that takes sound in: (its short name, its name), or None."""
    try:
        with open("/proc/asound/cards") as fh:
            text = fh.read()
    except OSError:
        return None
    for n, short, name in re.findall(r"^\s*(\d+)\s+\[(\S+)\s*\]:\s*(.*)$", text, re.M):
        if os.path.exists("/proc/asound/card%s/usbid" % n) and glob.glob("/dev/snd/pcmC%sD*c" % n):
            return short, name.split(" - ")[-1].strip()
    return None


class UsbInput:
    def __init__(self):
        self.on, self.using, self.found = False, None, None
        try:
            with open(SAVE) as fh:
                self.on = json.load(fh).get("src") == "USB"
        except (OSError, ValueError, AttributeError):
            pass
        try:
            lib = ctypes.CDLL(os.environ["CONSOLE_LIBJACK"])
            self.open, self.ok = lib.brick_input, lib.brick_input_ok
            self.open.argtypes, self.open.restype = [ctypes.c_char_p], None
        except (KeyError, OSError, AttributeError) as err:
            self.open = None
            print("USB input: not here (%s)" % err)
            return
        threading.Thread(target=self.watch, name="usb input", daemon=True).start()

    def flip(self):
        self.on = not self.on
        try:
            with open(SAVE, "w") as fh:
                json.dump({"src": "USB" if self.on else "OFF"}, fh)
        except OSError:
            pass

    def watch(self):
        """Follows the setting, and an interface that is plugged in or taken out."""
        opened = 0.0
        while True:
            self.found = interface() if self.on else None
            want = self.found[0] if self.found else None
            broken = want and time.monotonic() - opened > 3 and not self.ok()
            if want != self.using or broken:
                self.using, opened = want, time.monotonic()
                self.open(("plughw:CARD=%s" % want).encode() if want else b"")
            time.sleep(0.5)

    def text(self):
        if not self.on:
            return "OFF"
        return "USB  (%s)" % (self.found[1].upper()[:40] if self.found else "NOTHING PLUGGED IN")
