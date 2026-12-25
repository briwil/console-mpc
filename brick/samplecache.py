"""The list of sample files, kept between runs. Console lists every sample folder (the music share too) each time it
wants the list, which froze the Brick for seconds at the start. The list is kept with each folder's last-changed time:
only when a folder has changed (a file added, removed or renamed in it) are they all listed again."""
import json
import os
import threading
import time

import lag

_lock = threading.Lock()


def _changed(path):
    try:
        return os.stat(path).st_mtime_ns
    except OSError:
        return None


def install(sampler, keep_in):
    kept = {}
    try:
        with open(keep_in) as fh:
            kept = json.load(fh)
    except (OSError, ValueError):
        pass

    def list_samples(exts=("wav", "aif", "aiff")):
        folders = sampler.sample_dirs()
        key = ",".join(exts) + "@" + ":".join(folders)
        with _lock:
            old = kept.get(key)
            if old and all(_changed(d) == when for d, when in old["folders"].items()):
                return list(old["files"])
            why = "no list kept yet" if not old else "changed: " + next(
                d for d, when in old["folders"].items() if _changed(d) != when)
            began = time.monotonic()
            found, seen = {}, {}
            for top in folders:
                seen[top] = _changed(top)
                for root, dirs, names in os.walk(top):
                    dirs[:] = [x for x in dirs if not x.startswith(".")]
                    for x in dirs:                       # (noted before it is listed: a change meanwhile counts)
                        seen[os.path.join(root, x)] = _changed(os.path.join(root, x))
                    for n in names:
                        ext = n.rsplit(".", 1)[-1].lower() if "." in n and not n.startswith(".") else ""
                        if ext in exts:
                            found.setdefault(ext == "wav", set()).add(os.path.join(root, n))
            files = (sorted(found.get(True, ())) + sorted(found.get(False, ())))[:sampler.MAX_FILES]
            kept[key] = {"folders": seen, "files": files}
            try:
                with open(keep_in + ".new", "w") as fh:
                    json.dump(kept, fh)
                os.replace(keep_in + ".new", keep_in)
            except OSError:
                pass
            lag.write("samples listed in %.1f s (%s)" % (time.monotonic() - began, why))
            return list(files)

    sampler.list_samples = list_samples
