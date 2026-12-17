"""Runs Console and writes each file, library and program it touches to trace.log, saved to disk before it happens,
so the last lines still tell where a freeze began."""
import faulthandler
import os
import runpy
import sys
import threading

fd = os.open("trace.log", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)


def hook(event, args):
    if event == "import":
        text = "import %s" % args[0]
    elif event in ("ctypes.dlopen", "subprocess.Popen", "os.system", "os.exec", "socket.bind"):
        text = "%s %r" % (event, args[:2])
    elif event == "open" and isinstance(args[0], str) and (
            args[0].startswith(("/dev", "/sys")) or (args[1] and set(args[1]) & set("wa+"))):
        text = "open %s %s" % (args[0], args[1])
    else:
        return
    os.write(fd, ("%s: %s\n" % (threading.current_thread().name, text)).encode())
    os.fsync(fd)


sys.addaudithook(hook)
faulthandler.dump_traceback_later(20)
sys.argv = ["mpc/mpc_app.py"]
runpy.run_path("mpc/mpc_app.py", run_name="__main__")
