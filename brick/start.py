"""Starts Console on the Brick: leaves out the parts that are only for the MPC's hardware, and never compiles
anything on the device (the sound libraries come ready built), then runs mpc_app.py as usual."""
import os
import runpy
import subprocess
import sys
import threading
import time
import types

for name, call in (("speakerfix", "install"), ("powerkey", "install"), ("sf2link", "sync")):
    fake = types.ModuleType(name)                    # (MPC sound card, power button and SD card: not the Brick's)
    setattr(fake, call, lambda *a, **k: None)
    sys.modules[name] = fake

_Popen = subprocess.Popen


class _NoBuilds(_Popen):
    def __init__(self, args, *a, **k):
        words = [args] if isinstance(args, str) else list(args)
        if any(os.path.basename(str(w)) in ("build.sh", "build.py") for w in words):
            raise OSError("brick: builds are off")        # (no program is started at all: that hung the Brick)
        super().__init__(args, *a, **k)


subprocess.Popen = _NoBuilds
_start = threading.Thread.start
threading.Thread.start = lambda t: None if t.name == "drum builds" else _start(t)   # (the background compiling job)


def _tell_page():
    """Writes the name of the page that is up, so the viewer can give the d-pad the right job."""
    last = None
    while True:
        page = getattr(sys.modules.get("native"), "WIDE", None)
        if page != last:
            last = page
            with open("/tmp/console-wide", "w") as fh:
                fh.write(str(page))
        time.sleep(0.05)


threading.Thread(target=_tell_page, daemon=True).start()
app = os.path.join(os.environ.get("CONSOLE_HOME", "/userdata/console-brick"), "mpc", "mpc_app.py")
sys.argv = [app]
runpy.run_path(app, run_name="__main__")
