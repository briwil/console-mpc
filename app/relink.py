"""Finding the SAMPLER's files again when a project is opened. Used on the Brick (roll.py) and on the MPC Sample
(mpcui/relinkmpc.py; the MPC's package copies this file next to it).

Console's project keeps each drum's sample as its place in the sorted list of files, so on another device, or after
adding files, it can point at a different sound. This keeps the file names beside the project (samples.json), finds
them again by name on opening, and asks for a folder only when some can't be found. Console's own files are not changed.
"""
import json
import os
import sys

SIDE = "samples.json"
SINGLE_KINDS = ("wav", "mp3", "flac", "aif", "aiff")       # what the one-sample instruments (Mr Sample, Sculpt) list


def top():
    """Where the folder picker starts (and can't go above)."""
    return os.environ.get("CONSOLE_PICK_ROOT", "/userdata")


def _folders_file(data):
    return os.path.join(data, "sample-folders.txt")


def find(files, path):
    """Where path is in files now (1 up, as Console counts), or 0. The same file, else one of the same name (the one
    in a folder of the same name first)."""
    if path in files:
        return files.index(path) + 1
    name, parent = os.path.basename(path).lower(), os.path.basename(os.path.dirname(path)).lower()
    same = [i for i, f in enumerate(files) if os.path.basename(f).lower() == name]
    same.sort(key=lambda i: os.path.basename(os.path.dirname(files[i])).lower() != parent)
    return same[0] + 1 if same else 0


def read(path):
    try:
        with open(path) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def write(path, data):
    with open(path + ".new", "w") as fh:
        json.dump(data, fh)
    os.replace(path + ".new", path)


def _sampler_kit(drums):
    m = drums._machines.get("sampler")
    return m.values if m is not None else (drums.__dict__.get("saved_kits") or {}).get("sampler")


def places(e):
    """Every place the open project names a sample: {where: (the holder, its key)}. holder[key] is the number."""
    import sampler
    out = {}
    if not e.drums:
        return out
    kit = _sampler_kit(e.drums)
    for k, v in enumerate(kit or []):
        if sampler.is_sample(k):
            out["k%d" % k] = (kit, k)
    seq = e.seqs.get("sampler")
    for p, pattern in enumerate(getattr(seq, "patterns", [])):
        for li, lane in enumerate(getattr(pattern, "lanes", [])):
            for i, step in enumerate(lane.steps):
                for k in step.locks:
                    if sampler.is_sample(k):
                        out["l%d.%d.%d.%d" % (p, li, i, k)] = (step.locks, k)
    return out


# ---- the one-sample instruments (Mr Sample, Sculpt). "s.<instrument>" stands for theirs among the missing ones

def singles(e):
    """{instrument: (the machine, which of its settings is the sample)}, of those started."""
    return {mid: (m, m.sample_param_index) for mid, m in (e.drums._machines if e.drums else {}).items()
            if getattr(m, "sample_param_index", None) is not None}


def _single_names(e):
    """{instrument: [its sample's file, which setting]}"""
    return {mid: [m.files[m.values[i] - 1], i] for mid, (m, i) in singles(e).items() if 0 < m.values[i] <= len(m.files)}


def _single_files(e, mid):
    import sampler
    got = singles(e).get(mid)
    return got[0].files if got else sampler.list_samples(SINGLE_KINDS)


def _put_single(e, mid, path, setting=None):
    """That file into the instrument. False if it is nowhere."""
    files = _single_files(e, mid)
    number, got = find(files, path), singles(e).get(mid)
    if got:
        if got[0].values[got[1]] != number:
            got[0].set_param(got[1], number)
    else:                                                # (not started: its settings wait to be given to it)
        kit = (e.drums.__dict__.get("saved_kits") or {}).get(mid)
        for v in kit or []:
            if isinstance(v, dict) and "sample_file" in v and number:
                v["sample_file"] = files[number - 1]
        if kit and setting is not None and setting < len(kit) and isinstance(kit[setting], int):
            kit[setting] = number
    return bool(number)


def _found(e, where, path):
    """A missing one again: into its place if it is here now."""
    if where.startswith("s."):
        return _put_single(e, where[2:], path)
    now = find(_files(e), path)
    if now:
        _put(e, where, now)
    return bool(now)


def relist(e, old):
    """The sample folders have other files now (old: the list as it was). The list shifts, so every number in use is found again by name."""
    import sampler
    meant = {w: old[h[k] - 1] for w, (h, k) in places(e).items() if 0 < h[k] <= len(old)}
    m = e.drums._machines.get("sampler")
    files = sampler.list_samples()
    if m is not None:
        m.__dict__.setdefault("_brick_old", []).append(m._cache)      # (the sound engine may still be reading these)
        m._cache = {}
        m.files = files
    for where, path in meant.items():
        _put(e, where, find(files, path))
    names, files = _single_names(e), sampler.list_samples(SINGLE_KINDS)
    for mid, (one, i) in singles(e).items():
        one.params[i].update(raw=[""] + files, steps=len(files),
                             options=["-"] + [os.path.splitext(os.path.basename(f))[0].upper() for f in files])
        one.files = files
        if mid in names:
            _put_single(e, mid, names[mid][0])
    e.dirty.add(-1)                                      # (the project's numbers go with the names beside it)
    e.save()


def _files(e):
    m = e.drums._machines.get("sampler") if e.drums else None
    if m is not None:
        return list(m.files)
    import sampler
    return sampler.list_samples()


files_now = _files


def snapshot(e, files, missing):
    """What goes beside the project: the name behind every number in use, and the ones still not found."""
    used, at = {}, places(e)
    for where, (holder, k) in at.items():
        v = holder[k]
        if 0 < v <= len(files):
            used[str(v)] = files[v - 1]
    one = _single_names(e)
    still = {w: path for w, path in missing.items() if (w[2:] not in one if w.startswith("s.") else w not in at or not at[w][0][at[w][1]])}
    return {"used": used, "missing": still, **({"single": one} if one else {})}


def keep(e, missing=None):
    """Writes samples.json for the open project (only when there is something to say)."""
    target = os.path.join(e.project_dir, SIDE)
    old = read(target)
    if missing is None:
        missing = (old or {}).get("missing", {})
    in_use = any(holder[k] for holder, k in places(e).values())
    new = snapshot(e, _files(e) if in_use else [], missing)   # (no sample in use: no need to list the folders)
    if new != old and (old is not None or new["used"] or new["missing"] or new.get("single")) and os.path.isdir(e.project_dir):
        write(target, new)


def _put(e, where, number):
    """A found sample into its place (through the instrument, so it is loaded and heard)."""
    at = places(e)
    if where not in at:
        return
    holder, k = at[where]
    m = e.drums._machines.get("sampler")
    if m is not None and holder is m.values:
        m.set_param(k, number)
    else:
        holder[k] = number


def restore(e, raw, side):
    """After opening: every number that meant a file in side now means that file here. raw: {where: the number the
    project was saved with} (read before Console trimmed them to the list it has here). Returns what's missing."""
    if not e.drums or not (raw or side.get("missing")):    # (every sample missing: no numbers, but the names are still wanted)
        return {}
    if e.drums.get("sampler") is None:
        return {}
    files, used, missing = _files(e), side.get("used", {}), {w: p for w, p in side.get("missing", {}).items() if not w.startswith("s.")}
    for where, number in raw.items():
        path = used.get(str(number))
        if not path:
            continue
        now = find(files, path)
        _put(e, where, now)
        if not now:
            missing[where] = path
    for where, path in list(missing.items()):              # ones missing last time may be here now
        now = find(files, path)
        if now:
            _put(e, where, now)
            del missing[where]
    return missing


def raw_places(meta):
    """{where: number} of the samples a project.json names."""
    import sampler
    out = {}
    kit = (meta.get("drum_kits") or {}).get("sampler")
    if meta.get("drum_machine") == "sampler" and meta.get("drum_kit") is not None:
        kit = meta["drum_kit"]
    for k, v in enumerate(kit or []):
        if sampler.is_sample(k) and v:
            out["k%d" % k] = int(v)
    seqs = dict(meta.get("drum_seqs") or {})
    if meta.get("drum_machine") == "sampler" and meta.get("drum_seq") is not None:
        seqs["sampler"] = meta["drum_seq"]
    for p, pattern in enumerate((seqs.get("sampler") or {}).get("patterns", [])):
        for li, lane in enumerate(pattern.get("lanes", [])):
            for i, step in lane.get("steps", {}).items():
                for k, v in (step[4] if len(step) > 4 else {}).items():
                    if sampler.is_sample(int(k)) and int(v):
                        out["l%d.%d.%d.%d" % (p, li, int(i), int(k))] = int(v)
    return out


def note_all(data):
    """Projects saved before this: note their names now, while the numbers still mean what they did here."""
    import sampler
    files, top = None, os.path.join(data, "projects")
    for name in os.listdir(top) if os.path.isdir(top) else []:
        folder = os.path.join(top, name)
        meta = read(os.path.join(folder, "project.json"))
        if meta is None or os.path.exists(os.path.join(folder, SIDE)):
            continue
        raw = raw_places(meta)
        if not raw:
            continue
        if files is None:                                # (listed only when a project needs it: it can take seconds)
            files = sampler.list_samples()
        used = {str(v): files[v - 1] for v in raw.values() if 0 < v <= len(files)}
        if used:
            write(os.path.join(folder, SIDE), {"used": used, "missing": {}})


class Picker:
    """Choosing the folder to look in. It has what Console's sample browser has (title, entries, pick, turn, push,
    back), so each device's own list screen shows it."""

    stage = "files"                                      # (the hint under the MPC's list: open / choose, back: up)
    narrow = False                                       # True: a title short enough for the MPC's small screen

    def __init__(self):
        self.active, self.e, self.T, self.missing = False, None, None, {}
        self.root = self.at = top()
        self.pick, self.entries = 0, []

    def open(self, T, e, missing):
        self.T, self.e, self.missing, self.active = T, e, missing, True
        self.root = self.at = top()
        self._list()

    def close(self, *_):
        self.active = False

    def remove(self):
        pass

    def title(self):
        n = len({os.path.basename(p).lower() for p in self.missing.values()})
        if self.narrow:
            return "%d MISSING: FOLDER?" % n
        return "%d SAMPLE%s MISSING: PICK A FOLDER" % (n, "" if n == 1 else "S")

    def _list(self):
        try:
            dirs = sorted((d for d in os.listdir(self.at)
                           if not d.startswith(".") and os.path.isdir(os.path.join(self.at, d))), key=str.lower)
        except OSError:
            dirs = []
        name = os.path.basename(self.at.rstrip("/")) if self.at != self.root else ("WHOLE CARD" if self.narrow else "THE WHOLE CARD")
        self.entries = [("SEARCH %s" % name.upper(), None)]
        if self.at != self.root:
            self.entries.append(("..", os.path.dirname(self.at)))
        self.entries += [(d + "/", os.path.join(self.at, d)) for d in dirs]
        self.pick = 0

    def turn(self, way):
        self.pick = max(0, min(len(self.entries) - 1, self.pick + way))

    def back(self):
        if self.at == self.root:
            self.close()
            self.T.say("SKIPPED FOR NOW", 3)
            return
        self.at = os.path.dirname(self.at)
        self._list()

    def push(self):
        to = self.entries[self.pick][1]
        if to is None:
            self.search()
        else:
            self.at = to
            self._list()

    def search(self):
        """Looks under this folder for the missing names, and makes the folders they are in sample folders."""
        wanted = {os.path.basename(p).lower() for p in self.missing.values()}
        found = set()
        for root, dirs, names in os.walk(self.at):
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            hit = {n.lower() for n in names} & wanted
            if hit:
                found.add(root)
                wanted -= hit
            if not wanted:
                break
        if not found:
            self.T.say("NOT IN THERE", 3)
            return
        add_folders(self.e, sorted(found))
        self.missing = restore_missing(self.e, self.missing)
        keep(self.e, self.missing)
        self.e.dirty.add(-1)
        self.e.save()
        if not self.missing:
            self.close()
            self.T.say("ALL SAMPLES FOUND", 3)
        else:
            self._list()
            self.T.say("FOUND SOME", 3)


def add_folders(e, folders):
    """More sample folders, kept for next time. The list shifts, so every number in use is found again by name."""
    import sampler
    data = sys.modules[type(e).__module__].DATA
    have, old = sampler.sample_dirs(), _files(e)
    new = [f for f in folders if not any(f == h or f.startswith(h.rstrip("/") + "/") for h in have)]
    if not new:
        return
    with open(_folders_file(data), "a") as fh:
        fh.write("".join(f + "\n" for f in new))
    os.environ["CONSOLE_SAMPLES"] = ":".join(have + new)
    relist(e, old)


def restore_missing(e, missing):
    return {where: path for where, path in missing.items() if not _found(e, where, path)}


PICKER = Picker()


def opened(T, e, meta):
    """A project has just been opened: find its samples, and ask for a folder if some are nowhere."""
    PICKER.close()
    side = read(os.path.join(e.project_dir, SIDE))
    if side is None:                                     # nothing noted: take the numbers as they are
        keep(e)
        return
    raw = raw_places(meta or {})
    missing = restore(e, raw, side)
    wanted = {w[2:]: (p, None) for w, p in side.get("missing", {}).items() if w.startswith("s.")}
    for mid, (path, setting) in {**wanted, **side.get("single", {})}.items():
        if mid in (getattr(e, "slots", None) or []) and not _put_single(e, mid, path, setting):
            missing["s." + mid] = path
    keep(e, missing)
    e.dirty.add(-1)
    e.save()                                             # the project's numbers now match its names
    if missing:
        PICKER.open(T, e, missing)


def install(T):
    """Once Console is up: watch projects being opened and saved, and check the one already open."""
    e = T.engine
    cls = type(e)
    if getattr(cls, "_brick_relink", False):
        return
    load, save = cls.load, cls.save

    def meta_of(self):
        return read(os.path.join(self.project_dir, "project.json"))

    def brick_load(self):
        meta = meta_of(self)
        load(self)
        try:
            opened(T, self, meta)
        except Exception as ex:                          # noqa: BLE001 (a fault here mustn't stop a project opening)
            print("brick samples:", type(ex).__name__, ex, flush=True)

    def brick_save(self, wait=False):
        out = save(self, wait)
        try:
            keep(self)
        except Exception as ex:                          # noqa: BLE001
            print("brick samples:", type(ex).__name__, ex, flush=True)
        return out

    note_all(sys.modules[cls.__module__].DATA)
    cls.load, cls.save, cls._brick_relink = brick_load, brick_save, True
    opened(T, e, meta_of(e))
