"""The Sample's power button, while Console runs: a short press opens the leave menu (BACK TO MPC OS / SHUT DOWN / CANCEL), as
Shift + STOP does; pressed again while the menu is up, it closes it.

The button is the power chip's ("rk805 pwrkey", /dev/input/event0 on the Sample): a key press, KEY_POWER. Console holds it for
itself while it runs (EVIOCGRAB), so nothing else on the Sample acts on the same press; it is let go when Console ends.
A long hold still switches the Sample off: the power chip does that itself.
"""
import os
import struct
import threading

KEY_POWER = 116
EV_KEY = 1
EVIOCGRAB = 0x40044590
EVENT = struct.Struct("llHHi")              # struct input_event: the time (two longs), type, code, value


def find():
    """/dev/input/eventN of the power button (by its name), or None."""
    try:
        text = open("/proc/bus/input/devices").read()
    except OSError:
        return None
    for block in text.split("\n\n"):
        if "pwrkey" in block.lower() or 'Name="gpio-keys"' in block:
            for line in block.splitlines():
                if line.startswith("H:"):
                    for w in line.split():
                        if w.startswith("event"):
                            return "/dev/input/" + w
    return None


def pressed():
    """What a press does: the leave menu, as Shift + STOP."""
    import exitmenu
    if exitmenu.is_open():
        exitmenu.OPEN[0] = False
    else:
        exitmenu.CHOICE[0] = 0
        exitmenu.OPEN[0] = True


def watch(path, on_press=pressed):
    fd = os.open(path, os.O_RDONLY)
    try:
        import fcntl
        fcntl.ioctl(fd, EVIOCGRAB, 1)             # (ours alone while Console runs)
    except OSError:
        pass
    while True:
        data = os.read(fd, EVENT.size * 16)
        if not data:
            return
        for i in range(0, len(data) - EVENT.size + 1, EVENT.size):
            _, _, typ, code, value = EVENT.unpack_from(data, i)
            if typ == EV_KEY and code == KEY_POWER and value == 1:
                try:
                    on_press()
                except Exception as ex:           # noqa: BLE001
                    print("power button:", ex, flush=True)


def install():
    path = find()
    if not path:
        print("power button: not found", flush=True)
        return

    def run():
        try:
            watch(path)
        except OSError as ex:
            print("power button:", ex, flush=True)
    threading.Thread(target=run, daemon=True, name="power button").start()
