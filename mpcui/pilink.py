"""Ableton Link on the MPC Sample, through the wide screen's Raspberry Pi (wide/linkd.py on the Pi).

The Sample has no network of its own; the Pi, plugged into its USB-C, has Wi-Fi. linkd.py on the Pi runs Ableton's Link and sends
the Sample, about 100 times a second over the cable, where Link's timeline is (tempo, beat, playing, peers) at a moment on the Pi's
clock. RemoteLink, here, answers Console's Link code (console/pi-app/linksync.py, the same as on the Move) as if it were Link itself:
the beat it gives is worked out for the Sample's own "now", from the difference between the two clocks (the smallest gap between a
message leaving the Pi and arriving here, over the last few seconds: that is the cable's own delay, without the waits on the way).
What Console asks of Link (a tempo, start, stop) goes back to the Pi, again until the Pi says it is done.

Without the Pi (unplugged, or linkd not running), LINK carries on alone: the timeline is kept here, as Link does with no one else
in the session, so PLAY and the tempo still work.
"""
import json
import socket
import threading
import time

PORT = 8738                  # on the Sample: the Pi's messages come in here, its requests go back to where they came from
GONE = 1.0                   # seconds without a message: the Pi is gone, the timeline is kept here
WINDOW = 3.0                 # seconds of messages the clock difference is taken over


def _us():
    return time.monotonic_ns() // 1000


class RemoteLink:
    """What linksync.LinkSync uses of Link: enabled, start_stop_sync_enabled, num_peers, quantum, tempo, beat, playing."""

    def __init__(self, bpm):
        self._lock = threading.Lock()
        self._enabled = False
        self._quantum = 4.0
        # the timeline: beat b0 at our time t0 (microseconds), at tempo; playing
        self._tempo = float(bpm)
        self._t0, self._b0 = _us(), 0.0
        self._playing = False
        self._peers = 0
        self._heard = 0.0               # when the Pi was last heard (monotonic seconds)
        self._gaps = []                 # (when, our time - the Pi's time) for each message: the clock difference
        self._pi = None                 # the Pi's address
        self._asks = {}                 # what we want the Pi to do: {"tempo": (id, bpm), "playing": (id, on)}
        self._done = 0                  # the last request id the Pi has carried out
        self._id = 0
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("0.0.0.0", PORT))
        self.sock.settimeout(0.05)
        threading.Thread(target=self._listen, daemon=True, name="pilink").start()

    # ---------------------------------------------------------------- from the Pi
    def _listen(self):
        last_send = 0.0
        while True:
            try:
                data, addr = self.sock.recvfrom(2048)
                got = _us()
                m = json.loads(data.decode())
                self._take(m, got, addr)
            except socket.timeout:
                pass
            except (ValueError, OSError):
                pass
            now = time.monotonic()
            if self._pi and now - last_send > 0.05:
                last_send = now
                self._send()

    def _take(self, m, got, addr):
        now = time.monotonic()
        with self._lock:
            self._pi, self._heard = addr, now
            self._gaps.append((now, got - int(m["t"])))
            while self._gaps and now - self._gaps[0][0] > WINDOW:
                self._gaps.pop(0)
            gap = min(g for _, g in self._gaps)            # the cable's own delay (the clocks' difference plus the least delay)
            self._done = max(self._done, int(m.get("done", 0)))
            for k in list(self._asks):
                if self._asks[k][0] <= self._done:
                    del self._asks[k]
            if "tempo" not in self._asks:                   # (a tempo still on its way to the Pi: keep ours until it's done)
                self._t0 = int(m["t"]) + gap                # the Pi's moment, on our clock
                self._b0 = float(m["beat"])
                self._tempo = float(m["tempo"])
            if "playing" not in self._asks:
                self._playing = bool(m["playing"])
            self._peers = int(m["peers"])

    def _send(self):
        with self._lock:
            msg = {"enabled": self._enabled, "quantum": self._quantum}
            for k, (i, v) in self._asks.items():
                msg[k] = [i, v]
            pi = self._pi
        try:
            self.sock.sendto(json.dumps(msg).encode(), pi)
        except OSError:
            pass

    def _here(self):
        """No Pi: the timeline is kept here."""
        return time.monotonic() - self._heard > GONE

    def _ask(self, k, v):
        self._id += 1
        self._asks[k] = (self._id, v)

    # ---------------------------------------------------------------- what linksync uses
    @property
    def connected(self):
        return not self._here()

    @property
    def enabled(self):
        return self._enabled

    @enabled.setter
    def enabled(self, on):
        self._enabled = bool(on)
        if self._pi:
            self._send()

    start_stop_sync_enabled = property(lambda s: True, lambda s, v: None)       # (always on: the Pi turns it on)

    @property
    def num_peers(self):
        return 0 if self._here() else self._peers

    @property
    def quantum(self):
        return self._quantum

    @quantum.setter
    def quantum(self, q):
        q = float(q)
        if q != self._quantum:
            with self._lock:
                b = self._beat_now()                         # (keep the beat where it is here: the Pi's next message takes over)
                self._quantum = q
                self._t0, self._b0 = _us(), b

    def _beat_now(self):
        return self._b0 + (_us() - self._t0) / 60e6 * self._tempo

    @property
    def beat(self):
        with self._lock:
            return self._beat_now()

    @property
    def tempo(self):
        return self._tempo

    @tempo.setter
    def tempo(self, bpm):
        with self._lock:
            b = self._beat_now()
            self._t0, self._b0, self._tempo = _us(), b, float(bpm)       # (at once here; the Pi's answer follows)
            self._ask("tempo", float(bpm))
        if self._pi:
            self._send()

    @property
    def playing(self):
        return self._playing

    @playing.setter
    def playing(self, on):
        with self._lock:
            self._playing = bool(on)
            self._ask("playing", bool(on))
        if self._pi:
            self._send()


def install(menu_mod):
    """SETTINGS > SYNC on the MPC: INTERNAL, EXTERNAL or LINK (Ableton Link, through the wide screen's Pi)."""
    import linksync
    linksync.FACTORY = RemoteLink
    linksync.AVAILABLE = True
    linksync.JOIN_WAIT = 3.5          # (through the Pi: its Link only joins when asked, then finds the others: give it longer)
    M = menu_mod.Menu
    o_change, o_text = M.change, M.setting_text

    def change(self, delta, fine=False):
        o_change(self, delta, fine)
        e = self.engine
        if e is not None and menu_mod.SETTINGS[self.row] == "SYNC" and e.sync_mode == "link":
            link = getattr(self.transport, "link", None)
            l2 = getattr(link, "link", None)
            if l2 is not None and not getattr(l2, "connected", True):
                self.say("LINK GOES THROUGH THE WIDE SCREEN'S PI (ITS WI-FI): PLUG IT IN. UNTIL THEN CONSOLE LEADS ALONE")
            else:
                self.say("TEMPO, BARS AND START / STOP SHARED OVER THE PI'S WI-FI")

    def setting_text(self, what):
        e = self.engine
        if what == "SYNC" and e is not None and e.sync_mode == "link":
            link = getattr(self.transport, "link", None)
            l2 = getattr(link, "link", None)
            if l2 is not None and not getattr(l2, "connected", True):
                return "LINK  (no wide screen Pi plugged in)"
        return o_text(self, what)

    M.change = change
    M.setting_text = setting_text
