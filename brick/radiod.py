"""The radio's helper. Console can't start programs (that hung the Brick), so run.sh starts this one beside it, and Console
asks it by files in /tmp: station lists (fetched with curl) and tuning a station (ffmpeg records it into a file).
Console writes CMD (one request, with a number); this writes OUT (the answer, with the same number) and STATE."""
import json
import os
import signal
import subprocess
import sys
import time

CMD, OUT = "/tmp/console-radio-cmd.json", "/tmp/console-radio-out.json"
RAW, STATE = "/tmp/console-radio.raw", "/tmp/console-radio.state"
API = os.environ.get("RADIO_API", "https://%s.api.radio-browser.info/json")
SERVERS = ("de1", "nl1", "at1")
RECORD = 180
ff = [None]


def put(path, text):
    with open(path + ".tmp", "w") as fh:
        fh.write(text)
    os.replace(path + ".tmp", path)


def fetch(path):
    errors = []
    for s in SERVERS:
        base = API % s if "%s" in API else API
        try:
            r = subprocess.run(["curl", "-s", "-S", "-f", "-m", "12", "-A", "Console/1.0", base + "/" + path],
                               capture_output=True, timeout=20)
            if r.returncode == 0:
                data = json.loads(r.stdout.decode("utf-8", "replace"))
                if isinstance(data, list):
                    return {"ok": True, "data": data}
            errors.append("%s: curl exit %d %s" % (s, r.returncode, r.stderr.decode("utf-8", "replace").strip()[:120]))
        except (OSError, ValueError, subprocess.SubprocessError) as ex:
            errors.append("%s: %s %s" % (s, type(ex).__name__, ex))
        if "%s" not in API:
            break
    return {"ok": False, "error": " | ".join(errors)}


def stop_ff():
    p = ff[0]
    if p is not None and p.poll() is None:
        p.kill()
        p.wait()
    ff[0] = None


def tune(url):
    stop_ff()
    try:
        os.remove(RAW)
    except OSError:
        pass
    put(STATE, "running")
    ff[0] = subprocess.Popen(
        ["ffmpeg", "-loglevel", "quiet", "-y", "-reconnect", "1", "-reconnect_streamed", "1", "-reconnect_delay_max", "5",
         "-rw_timeout", "15000000", "-i", url, "-vn", "-t", str(RECORD), "-ac", "2", "-ar", "44100", "-f", "s16le", RAW],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def bye(*_):
    stop_ff()
    sys.exit(0)


def main():
    signal.signal(signal.SIGTERM, bye)
    signal.signal(signal.SIGINT, bye)
    last = None
    for f in (CMD, OUT, STATE, RAW):
        try:
            os.remove(f)
        except OSError:
            pass
    while True:
        try:
            with open(CMD) as fh:
                c = json.load(fh)
        except (OSError, ValueError):
            c = None
        if c and c.get("id") != last:
            last = c.get("id")
            op = c.get("op")
            if op == "get":
                r = fetch(c["path"])
                r["id"] = last
                put(OUT, json.dumps(r))
            elif op == "tune":
                tune(c["url"])
            elif op == "stop":
                stop_ff()
                put(STATE, "stopped")
        p = ff[0]
        if p is not None and p.poll() is not None:               # (the recording has ended: the 3 minutes, or the station left)
            size = os.path.getsize(RAW) if os.path.exists(RAW) else 0
            put(STATE, "done" if size >= 44100 * 4 else "failed")
            ff[0] = None
        time.sleep(0.15)


if __name__ == "__main__":
    main()
