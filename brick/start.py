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


class _NoPrograms(_Popen):
    """Starting another program from inside Console hung the Brick, so none is started (nothing here needs one;
    Console's own code treats it as a missing program)."""

    def __init__(self, args, *a, **k):
        raise OSError("brick: starting programs is off")


subprocess.Popen = _NoPrograms
os.system = lambda command: 1
_start = threading.Thread.start
threading.Thread.start = lambda t: None if t.name == "drum builds" else _start(t)   # (the background compiling job)


def _tell_page():
    """Writes the name of the page that is up, so the viewer can give the d-pad the right job. Console names every
    frame "other" first and the real page a moment later, so the name is taken only when a frame is finished."""
    native = None
    while not hasattr(native, "install"):            # (the last thing native.py defines that is needed here)
        time.sleep(0.01)
        native = sys.modules.get("native")
    last = [None]

    def told(finish):
        def done(*a, **k):
            finish(*a, **k)
            if native.WIDE != last[0]:
                last[0] = native.WIDE
                with open("/tmp/console-wide.new", "w") as fh:
                    fh.write(str(native.WIDE))
                os.replace("/tmp/console-wide.new", "/tmp/console-wide")
        return done

    native.publish, native.remove = told(native.publish), told(native.remove)

    def hidden(draw):                                # the piano roll covers Console's own sequencer page, so
        def brick_draw(T):                           # that page isn't drawn while the roll is up
            if not os.path.exists("/tmp/console-seq.json"):
                draw(T)
        return brick_draw

    native.draw_seq, native.draw_synth_seq = hidden(native.draw_seq), hidden(native.draw_synth_seq)


threading.Thread(target=_tell_page, daemon=True).start()
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import roll                                          # noqa: E402  (the piano roll's side inside Console)

threading.Thread(target=roll.run, daemon=True).start()
app = os.path.join(os.environ.get("CONSOLE_HOME", "/userdata/console-brick"), "mpc", "mpc_app.py")
sys.argv = [app]
runpy.run_path(app, run_name="__main__")
