"""Bluetooth MIDI for the MPC Sample: runs on the wide screen's Raspberry Pi, which has the Bluetooth the Sample lacks.

It looks for Bluetooth MIDI keyboards and controllers (anything that offers the Bluetooth MIDI service), connects to them by
itself, and sends what you play to the Sample over the USB cable, where Console treats it as its MIDI IN port: on a synth the
notes play as played, on a drum machine notes 36-51 are drums 1-16 (mpcui/extmidi.py), SEQ RECORD records them.

- Switch the keyboard on (and into its Bluetooth / pairing mode if it has one): within half a minute it is connected.
- It reconnects by itself when switched on again. More than one can be connected at once.
- While nothing is connected it looks for 8 seconds in every 30 (the Pi's Bluetooth and Wi-Fi share a radio: Link's timing on
  the Wi-Fi is left alone), and not at all while something is connected.

It reads the keyboard's MIDI itself, through BlueZ's GATT interface (not BlueZ's optional MIDI plugin), turns Bluetooth MIDI's
packets (a header and a timestamp before each message) into plain MIDI, and sends those to the Sample: UDP port 8739, which the
bridge reads (bridge/jackshim.c net_poll). Run by the console-btmidi service (install.sh).
"""
import os
import socket
import sys
import time

MIDI_SERVICE = "03b80e5a-ede8-4b33-a751-6ce34ec4c700"
MIDI_IO = "7772e5db-3868-4112-a1a9-f2669d106bf3"
SAMPLE = (os.environ.get("CONSOLE_SAMPLE", "192.168.155.1"), 8739)
LOOK, EVERY = 8, 30          # seconds of looking, in every so many, while nothing is connected


def log(*a):
    print(*a, flush=True)


class BleMidi:
    """Bluetooth MIDI packets -> plain MIDI bytes. One per connected keyboard (its SysEx can carry on into the next packet)."""

    def __init__(self):
        self.sysex = False

    def feed(self, pkt):
        out = bytearray()
        n = len(pkt)
        if n < 2 or not pkt[0] & 0x80:
            return bytes(out)
        i = 1                                              # (the header: the timestamp's high bits)
        while i < n:
            b = pkt[i]
            if b & 0x80:                                   # a timestamp; a status byte may follow it
                i += 1
                if i < n and pkt[i] & 0x80:
                    st = pkt[i]
                    i += 1
                    if st >= 0xF8:
                        continue                           # (clock, active sensing ...: not needed)
                    if st == 0xF0:
                        self.sysex = True
                        continue
                    if st == 0xF7:
                        self.sysex = False
                        continue
                    self.sysex = False
                    out.append(st)
                continue
            if not self.sysex:
                out.append(b)                              # data (after a status, or running status)
            i += 1
        return bytes(out)


def run():
    import dbus
    import dbus.mainloop.glib
    from gi.repository import GLib

    dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
    bus = dbus.SystemBus()
    om = dbus.Interface(bus.get_object("org.bluez", "/"), "org.freedesktop.DBus.ObjectManager")
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    state = {"adapter": None, "looking": False, "since": 0.0, "busy": set(), "on": {}}   # on: char path -> (device path, BleMidi)

    def objects():
        return om.GetManagedObjects()

    def adapter():
        if state["adapter"] is None:
            for path, ifs in objects().items():
                if "org.bluez.Adapter1" in ifs:
                    state["adapter"] = path
                    break
        return state["adapter"]

    def props(path, iface):
        return dbus.Interface(bus.get_object("org.bluez", path), "org.freedesktop.DBus.Properties"), iface

    def is_midi(dev):
        return MIDI_SERVICE in [str(u).lower() for u in dev.get("UUIDs", [])]

    def name(path):
        try:
            p, _ = props(path, "org.bluez.Device1")
            return str(p.Get("org.bluez.Device1", "Alias"))
        except dbus.DBusException:
            return path

    def look(on):
        a = adapter()
        if a is None or state["looking"] == on:
            return
        ad = dbus.Interface(bus.get_object("org.bluez", a), "org.bluez.Adapter1")
        try:
            if on:
                ad.SetDiscoveryFilter({"UUIDs": dbus.Array([MIDI_SERVICE], signature="s"), "Transport": "le"})
                ad.StartDiscovery()
            else:
                ad.StopDiscovery()
            state["looking"] = on
            state["since"] = time.monotonic()
        except dbus.DBusException as ex:
            if "InProgress" in str(ex) or "NotReady" in str(ex):
                state["looking"] = on
            else:
                log("looking:", ex)

    def listen(dev_path):
        """The device is connected and its services known: start its MIDI notifications."""
        for path, ifs in objects().items():
            ch = ifs.get("org.bluez.GattCharacteristic1")
            if not ch or not str(path).startswith(str(dev_path) + "/") or str(ch.get("UUID", "")).lower() != MIDI_IO:
                continue
            if str(path) in state["on"]:
                return
            c = dbus.Interface(bus.get_object("org.bluez", path), "org.bluez.GattCharacteristic1")

            def started():
                state["on"][str(path)] = (str(dev_path), BleMidi())
                log("connected:", name(dev_path))
                look(False)

            def failed(ex):
                log("MIDI from %s refused (%s): pairing" % (name(dev_path), ex.get_dbus_name()))
                d = dbus.Interface(bus.get_object("org.bluez", dev_path), "org.bluez.Device1")
                d.Pair(reply_handler=lambda: c.StartNotify(reply_handler=started, error_handler=lambda e: log("no MIDI:", e)),
                       error_handler=lambda e: log("pairing failed:", e), timeout=30)
            c.StartNotify(reply_handler=started, error_handler=failed)
            return

    def connect(dev_path):
        if dev_path in state["busy"]:
            return
        state["busy"].add(dev_path)
        d = dbus.Interface(bus.get_object("org.bluez", dev_path), "org.bluez.Device1")
        p, _ = props(dev_path, "org.bluez.Device1")
        try:
            p.Set("org.bluez.Device1", "Trusted", True)      # (so it reconnects without asking)
        except dbus.DBusException:
            pass
        log("connecting:", name(dev_path))

        def done():
            state["busy"].discard(dev_path)

        def failed(ex):
            state["busy"].discard(dev_path)
            log("couldn't connect to %s: %s" % (name(dev_path), ex.get_dbus_name()))
        d.Connect(reply_handler=done, error_handler=failed, timeout=20)

    def on_props(iface, changed, invalidated, path=None):
        if iface == "org.bluez.GattCharacteristic1" and "Value" in changed:
            got = state["on"].get(str(path))
            if got:
                data = got[1].feed(bytes(changed["Value"]))
                if data:
                    try:
                        sock.sendto(data, SAMPLE)
                    except OSError:
                        pass                               # (the Sample isn't plugged in)
            return
        if iface != "org.bluez.Device1":
            return
        if changed.get("ServicesResolved"):
            listen(path)
        if "Connected" in changed and not changed["Connected"]:
            for k in [k for k, v in state["on"].items() if v[0] == str(path)]:
                del state["on"][k]
                log("disconnected:", name(path))
        if "RSSI" in changed or "UUIDs" in changed:         # seen (again) while looking
            try:
                dev = objects().get(dbus.ObjectPath(path), {}).get("org.bluez.Device1", {})
            except dbus.DBusException:
                return
            if is_midi(dev) and not dev.get("Connected"):
                connect(path)

    def on_added(path, ifs):
        dev = ifs.get("org.bluez.Device1")
        if dev and is_midi(dev) and not dev.get("Connected"):
            connect(path)

    def tick():
        """Every 2 s: connect the known Bluetooth MIDI devices that aren't, listen to connected ones, look now and then."""
        try:
            a = adapter()
            if a is None:
                log("no Bluetooth adapter yet")
                return True
            p, _ = props(a, "org.bluez.Adapter1")
            if not p.Get("org.bluez.Adapter1", "Powered"):
                p.Set("org.bluez.Adapter1", "Powered", True)
            any_on = False
            for path, ifs in objects().items():
                dev = ifs.get("org.bluez.Device1")
                if not dev or not is_midi(dev):
                    continue
                if dev.get("Connected"):
                    any_on = True
                    if dev.get("ServicesResolved"):
                        listen(path)
            if any_on and state["on"]:
                look(False)
            else:
                t = time.monotonic() - state["since"]
                if state["looking"] and t > LOOK:
                    look(False)
                elif not state["looking"] and t > EVERY - LOOK:
                    look(True)
        except dbus.DBusException as ex:
            log("bluetooth:", ex)
            state["adapter"] = None
        return True

    bus.add_signal_receiver(on_props, dbus_interface="org.freedesktop.DBus.Properties", signal_name="PropertiesChanged",
                            path_keyword="path")
    bus.add_signal_receiver(on_added, dbus_interface="org.freedesktop.DBus.ObjectManager", signal_name="InterfacesAdded")
    log("console-btmidi: Bluetooth MIDI keyboards -> the Sample at %s:%d" % SAMPLE)
    state["since"] = time.monotonic() - EVERY
    GLib.timeout_add_seconds(2, tick)
    tick()
    GLib.MainLoop().run()


if __name__ == "__main__":
    while True:
        try:
            run()
        except Exception as ex:                            # noqa: BLE001  (BlueZ not ready yet, restarted ...: try again)
            log("restarting:", ex)
            time.sleep(5)
