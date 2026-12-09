"""Speed test on the Sample: how much of one processor core each sound engine needs to keep up in real time.

    ssh -t -p 2222 -i ~/.ssh/mpc_sample_client_ed25519 root@192.168.155.1 'sh /data/UserData/console/bench/run.sh'

Quit Console first (Shift + STOP, BACK TO MPC OS): it would share the processor and spoil the numbers.
Each engine runs alone, with no sound coming out, for a few seconds of audio; 100 % = one whole core just keeping up.
Clouds (Mutable Instruments, MIT) is what an S-4-style SCULPT instrument would be built on; RESO, MODAL and CATCH are
Console's own instruments, for comparison.
"""
import ctypes
import os
import sys
import time

C = "/data/UserData/console"
sys.path[:0] = [os.path.join(C, "pi-app"), os.path.join(C, "pi-app", "schwung")]
os.environ.setdefault("CONSOLE_PLATFORM", "move")
SECS = 8.0
rows = []


def line(name, frac, note=""):
    pct = 100.0 * frac
    rows.append((name, pct, note))
    print("  %-34s %6.1f %%  %s" % (name, pct, note), flush=True)


def cpu():
    try:
        n = os.cpu_count()
        mhz = open("/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq").read().strip()
        return "%s cores, cpu0 at %d MHz" % (n, int(mhz) // 1000)
    except (OSError, ValueError):
        return "%s cores" % os.cpu_count()


def console_running():
    try:
        for pid in os.listdir("/proc"):
            if pid.isdigit():
                try:
                    cmd = open("/proc/%s/cmdline" % pid, "rb").read()
                except OSError:
                    continue
                if b"app.py" in cmd or b"mpc_app.py" in cmd:
                    return True
    except OSError:
        pass
    return False


def clouds():
    lib = os.path.join(C, "mpc", "libcloudsbench.so")
    try:
        L = ctypes.CDLL(lib)
    except OSError as ex:
        print("  Clouds: not installed (%s)" % ex)
        return
    L.clouds_bench.restype = ctypes.c_double
    L.clouds_bench.argtypes = [ctypes.c_int, ctypes.c_double]
    for mode, name in ((0, "Clouds granular (+ reverb)"), (3, "Clouds stretch"), (2, "Clouds looping delay"),
                       (1, "Clouds spectral")):
        line(name, L.clouds_bench(mode, SECS), "32 kHz, stereo")


def module(mid, notes, label):
    import numpy as np
    import modules as M
    try:
        m = M.make(mid)
    except Exception as ex:                                     # noqa: BLE001
        print("  %s: not available (%s)" % (label, ex))
        return
    for n in notes:
        m._seq.midi(0x90, n, 100)
    out = np.zeros((128, 2), np.float32)
    blocks = int(SECS * 44100 / 128)
    t = time.perf_counter()
    for _ in range(blocks):
        m._seq.render(out)
    line(label, (time.perf_counter() - t) / SECS, "44.1 kHz, %d notes held" % len(notes) if notes else "44.1 kHz")


def main():
    print("Console speed test: %s" % cpu())
    if console_running():
        print("  (Console is running: quit it first, Shift + STOP > BACK TO MPC OS, or the numbers come out too high)")
    print("  %-34s %8s" % ("engine", "one core"))
    clouds()
    module("reso", (48, 55, 60, 64), "RESO (Rings)")
    module("modal", (48, 55, 60, 64), "MODAL (Elements)")
    module("catch", (), "CATCH (empty)")
    print("done. Paste these lines back to Claude.")


if __name__ == "__main__":
    main()
