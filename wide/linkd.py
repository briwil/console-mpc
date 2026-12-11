"""Ableton Link for the MPC Sample: runs on the wide screen's Raspberry Pi, which has the Wi-Fi the Sample lacks.

It runs Ableton's Link (liblink.so, built from Ableton's own code by install.sh) on the Pi's network, and over the USB cable:
  - tells the Sample, about 100 times a second, where Link's timeline is: the beat (for the Sample's bar length), the tempo,
    playing or not, how many others are in the session, at a moment on the Pi's clock (Console works out the rest:
    mpcui/pilink.py);
  - takes the Sample's requests: Link on or off (SETTINGS > SYNC > LINK on the Sample), its bar length, a tempo, start, stop.

The Pi only joins a Link session while the Sample has LINK on (and stops 3 seconds after the Sample goes quiet).
Run by the console-link service (install.sh); `python3 linkd.py --peer` instead runs a second Link session here, for testing.
"""
import ctypes
import json
import os
import socket
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.environ.get("CONSOLE_LINK_LIB", os.path.join(HERE, "liblink.so"))
SAMPLE = (os.environ.get("CONSOLE_SAMPLE", "192.168.155.1"), 8738)
EVERY = 0.01                 # seconds between messages to the Sample
QUIET = 3.0                  # seconds without a word from the Sample: Link off


class _H(ctypes.Structure):
    _fields_ = [("impl", ctypes.c_void_p)]


class Link:
    def __init__(self, bpm=120.0):
        L = self.L = ctypes.CDLL(LIB)
        d, b, i64, u64 = ctypes.c_double, ctypes.c_bool, ctypes.c_int64, ctypes.c_uint64
        for name, args, res in [
                ("abl_link_create", [d], _H), ("abl_link_enable", [_H, b], None), ("abl_link_is_enabled", [_H], b),
                ("abl_link_enable_start_stop_sync", [_H, b], None), ("abl_link_num_peers", [_H], u64),
                ("abl_link_clock_micros", [_H], i64), ("abl_link_create_session_state", [], _H),
                ("abl_link_capture_app_session_state", [_H, _H], None),
                ("abl_link_commit_app_session_state", [_H, _H], None),
                ("abl_link_tempo", [_H], d), ("abl_link_set_tempo", [_H, d, i64], None),
                ("abl_link_beat_at_time", [_H, i64, d], d), ("abl_link_is_playing", [_H], b),
                ("abl_link_set_is_playing", [_H, b, u64], None)]:
            fn = getattr(L, name)
            fn.argtypes, fn.restype = args, res
        self.h = L.abl_link_create(float(bpm))
        self.ss = L.abl_link_create_session_state()
        L.abl_link_enable_start_stop_sync(self.h, True)

    def now(self):
        return self.L.abl_link_clock_micros(self.h)

    def enable(self, on):
        if bool(self.L.abl_link_is_enabled(self.h)) != bool(on):
            self.L.abl_link_enable(self.h, bool(on))

    def enabled(self):
        return bool(self.L.abl_link_is_enabled(self.h))

    def peers(self):
        return int(self.L.abl_link_num_peers(self.h))

    def where(self, quantum):
        """(time, beat, tempo, playing): the timeline at one moment."""
        L = self.L
        L.abl_link_capture_app_session_state(self.h, self.ss)
        t = L.abl_link_clock_micros(self.h)
        return t, L.abl_link_beat_at_time(self.ss, t, quantum), L.abl_link_tempo(self.ss), bool(L.abl_link_is_playing(self.ss))

    def set_tempo(self, bpm):
        L = self.L
        L.abl_link_capture_app_session_state(self.h, self.ss)
        L.abl_link_set_tempo(self.ss, float(bpm), L.abl_link_clock_micros(self.h))
        L.abl_link_commit_app_session_state(self.h, self.ss)

    def set_playing(self, on):
        L = self.L
        L.abl_link_capture_app_session_state(self.h, self.ss)
        L.abl_link_set_is_playing(self.ss, bool(on), L.abl_link_clock_micros(self.h))
        L.abl_link_commit_app_session_state(self.h, self.ss)


def run(sample=SAMPLE):
    link = Link()
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setblocking(False)
    quantum, heard, done = 4.0, 0.0, 0
    print("console-link: Ableton Link for the Sample at %s:%d" % sample, flush=True)
    while True:
        t_loop = time.monotonic()
        while True:                                          # the Sample's requests
            try:
                data, _ = sock.recvfrom(2048)
            except (BlockingIOError, OSError):
                break
            try:
                m = json.loads(data.decode())
            except ValueError:
                continue
            heard = time.monotonic()
            link.enable(bool(m.get("enabled")))
            quantum = float(m.get("quantum", quantum)) or 4.0
            for k in ("tempo", "playing"):
                if k in m:
                    i, v = m[k]
                    if int(i) > done:
                        link.set_tempo(v) if k == "tempo" else link.set_playing(v)
                        done = max(done, int(i))
        if link.enabled() and time.monotonic() - heard > QUIET:
            link.enable(False)                               # (the Sample has gone quiet: leave the session)
        t, beat, tempo, playing = link.where(quantum)
        msg = {"t": t, "beat": round(beat, 6), "tempo": round(tempo, 4), "playing": playing, "peers": link.peers(),
               "on": link.enabled(), "done": done}
        try:
            sock.sendto(json.dumps(msg).encode(), sample)
        except OSError:
            pass                                             # (the Sample isn't plugged in)
        every = EVERY if link.enabled() else 0.5             # (LINK off on the Sample: only a word now and then, so it knows we're here)
        time.sleep(max(0.0, every - (time.monotonic() - t_loop)))


def peer():
    """A second Link session on this machine, to test with: prints its tempo, beat, play state and peers twice a second."""
    link = Link(100.0)
    link.enable(True)
    while True:
        t, beat, tempo, playing = link.where(4.0)
        print("peers %d  tempo %.2f  beat %.3f  %s" % (link.peers(), tempo, beat, "PLAYING" if playing else "stopped"), flush=True)
        time.sleep(0.5)


if __name__ == "__main__":
    peer() if "--peer" in sys.argv else run()
