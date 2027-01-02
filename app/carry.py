"""EXPORT PROJECT and IMPORT PROJECT (the R3 menu). A project goes out as one .zip in the Exports folder:

    <name>/project.json, track1.wav, timeline.json ...   the project's folder
    <name>/samples/...                                    the samples it uses
    <name>/pack.json                                      which file each of those was, and its IN / OUT points

A .zip like that, or a project's folder, comes in as a new project (a number behind its name if that one is taken). Samples that
aren't here yet go to the sample folder, in "From projects"."""
import binascii
import datetime
import json
import os
import shutil
import zipfile

import relink

PACK, SAMPLES = "pack.json", "samples"
KINDS = ("wav", "aif", "aiff", "flac", "mp3")


class NotAProject(Exception):
    pass


def exports():
    return os.environ.get("CONSOLE_EXPORTS", "/userdata/exports")


def _free(folder, name, ext=""):
    """name, or name 2, name 3 ...: one that isn't in folder."""
    there = {n.lower() for n in os.listdir(folder)} if os.path.isdir(folder) else set()
    to, n = name, 2
    while (to + ext).lower() in there:
        to, n = "%s %d" % (name, n), n + 1
    return to


def _trims():
    import wavepage
    return wavepage


# ------------------------------------------------------------ out

def export(snd):
    """Writes the open project's .zip. Returns its name."""
    e = snd.e
    e.save(wait=True)
    relink.keep(e)
    folder, name = e.project_dir, e.song_label
    side = relink.read(os.path.join(folder, relink.SIDE)) or {}
    pack, taken = {"console": 1, "samples": {}, "trims": {}}, set()
    for path in sorted(set(side.get("used", {}).values()) | {p for p, _i in side.get("single", {}).values()}):
        if os.path.isfile(path):
            stem, ext = os.path.splitext(os.path.basename(path))
            to, n = stem + ext, 2
            while to.lower() in taken:
                to, n = "%s %d%s" % (stem, n, ext), n + 1
            taken.add(to.lower())
            pack["samples"][path] = to
            if path in _trims()._trims:
                pack["trims"][path] = _trims()._trims[path]
    os.makedirs(exports(), exist_ok=True)
    out = _free(exports(), "%s %s" % (name, datetime.datetime.now().strftime("%Y-%m-%d %H%M")), ".zip") + ".zip"
    new = os.path.join(exports(), "." + out + ".new")
    try:
        with zipfile.ZipFile(new, "w", zipfile.ZIP_STORED) as z:          # (sound hardly gets smaller, and trying takes the Brick minutes)
            for root, dirs, names in os.walk(folder):
                dirs[:] = [d for d in dirs if not d.startswith(".")]
                for n in names:
                    path = os.path.join(root, n)
                    rel = os.path.relpath(path, folder)
                    if not n.startswith(".") and ".new" not in n and rel != PACK:
                        z.write(path, "%s/%s" % (name, rel.replace(os.sep, "/")))
            line = snd.song.old_path()
            if line and not os.path.exists(os.path.join(folder, "timeline.json")):
                z.write(line, "%s/timeline.json" % name)
            for path, to in pack["samples"].items():
                z.write(path, "%s/%s/%s" % (name, SAMPLES, to))
            z.writestr("%s/%s" % (name, PACK), json.dumps(pack))
        os.replace(new, os.path.join(exports(), out))
    finally:
        if os.path.exists(new):
            os.remove(new)
    return out


# ------------------------------------------------------------ in

class _Zip:
    """A project in a .zip: the files of the folder project.json is in."""

    def __init__(self, path):
        self.z = zipfile.ZipFile(path)
        files = [i for i in self.z.infolist() if not i.is_dir() and not i.filename.startswith("__MACOSX")]
        tops = sorted((i.filename[:-len("project.json")] for i in files if i.filename.split("/")[-1] == "project.json"), key=len)
        if not tops:
            raise NotAProject()
        self.top = tops[0]
        self.name = self.top.strip("/").split("/")[-1] or os.path.splitext(os.path.basename(path))[0]
        self.files = {i.filename[len(self.top):]: i for i in files if i.filename.startswith(self.top)}

    def open(self, rel):
        return self.z.open(self.files[rel])

    def sum(self, rel):
        return self.files[rel].file_size, self.files[rel].CRC

    def close(self):
        self.z.close()


class _Folder:
    def __init__(self, path):
        if not os.path.isfile(os.path.join(path, "project.json")):
            raise NotAProject()
        self.top, self.name, self.files = path, os.path.basename(path.rstrip("/")), {}
        for root, _dirs, names in os.walk(path):
            for n in names:
                self.files[os.path.relpath(os.path.join(root, n), path).replace(os.sep, "/")] = None

    def open(self, rel):
        return open(os.path.join(self.top, rel), "rb")

    def sum(self, rel):
        return _sum(os.path.join(self.top, rel))

    def close(self):
        pass


def _sum(path):
    """(size, checksum) of a file."""
    crc = 0
    with open(path, "rb") as fh:
        for part in iter(lambda: fh.read(1 << 20), b""):
            crc = binascii.crc32(part, crc)
    return os.path.getsize(path), crc & 0xFFFFFFFF


def _put(source, rel, to):
    os.makedirs(os.path.dirname(to), exist_ok=True)
    with source.open(rel) as a, open(to, "wb") as b:
        shutil.copyfileobj(a, b, 1 << 20)


def _safe(rel):
    parts = rel.split("/")
    return bool(rel) and "\\" not in rel and all(p and not p.startswith(".") for p in parts)


def _clean(name):
    """A name as the projects here can have."""
    out = "".join(c for c in name if c.isprintable() and c not in '/\\:*?"<>|').strip().lstrip(".")[:40].strip()
    return out or "Imported"


def _bring_samples(source, pack, name):
    """The samples that aren't here yet (the same file under the same name, in any folder, is used as it is). Returns {where each
    was: where it is now}."""
    import sampler
    now, folder, here = {}, None, {}
    for p in sampler.list_samples() + sampler.list_samples(relink.SINGLE_KINDS):
        here.setdefault(os.path.basename(p).lower(), set()).add(p)
    for path, file in pack.get("samples", {}).items():
        rel = "%s/%s" % (SAMPLES, file)
        if rel not in source.files or not _safe(rel) or file.rsplit(".", 1)[-1].lower() not in KINDS:
            continue
        like, want = here.get(os.path.basename(path).lower(), set()) | here.get(file.lower(), set()), source.sum(rel)
        same = [p for p in sorted(like, key=lambda p: p != path) if os.path.isfile(p) and os.path.getsize(p) == want[0] and _sum(p) == want]
        if same:
            now[path] = same[0]
            continue
        if folder is None:
            top = os.path.join(sampler.sample_dirs()[0], "From projects")
            folder = os.path.join(top, _free(top, name))
        now[path] = os.path.join(folder, file)
        _put(source, rel, now[path])
    return now


def bring(path, data):
    """A .zip or a project's folder into the projects. Returns its name here."""
    import sampler
    try:
        source = _Folder(path) if os.path.isdir(path) else _Zip(path)
    except zipfile.BadZipFile:
        raise NotAProject() from None
    top = os.path.join(data, "projects")
    part = os.path.join(top, ".importing")
    try:
        pack = {}
        if PACK in source.files:
            with source.open(PACK) as fh:
                pack = json.loads(fh.read().decode())
        name = _free(top, _clean(source.name))
        shutil.rmtree(part, ignore_errors=True)
        os.makedirs(part)
        for rel in source.files:
            if rel != PACK and _safe(rel) and not (pack and rel.startswith(SAMPLES + "/")):
                _put(source, rel, os.path.join(part, *rel.split("/")))
        with open(os.path.join(part, "project.json")) as fh:
            json.load(fh)                                     # (one that can't be read is no project)
        now = _bring_samples(source, pack, name)
        side = relink.read(os.path.join(part, relink.SIDE))
        if side and now:                                      # the project's samples are where they are here
            side["used"] = {k: now.get(p, p) for k, p in side.get("used", {}).items()}
            side["single"] = {k: [now.get(p, p), i] for k, (p, i) in side.get("single", {}).items()}
            relink.write(os.path.join(part, relink.SIDE), side)
        trims = _trims()
        new = {now[p]: t for p, t in pack.get("trims", {}).items() if p in now and now[p] not in trims._trims}
        if new:
            trims._trims.update(new)
            trims._save()
        os.rename(part, os.path.join(top, name))
        if any(now.get(p) != p for p in now):                 # (the list is made here, not while you wait on the screen)
            sampler.list_samples()
            sampler.list_samples(relink.SINGLE_KINDS)
        return name
    except ValueError:
        raise NotAProject() from None
    finally:
        source.close()
        shutil.rmtree(part, ignore_errors=True)


class Browser:
    """The list to pick from: folders, .zip files (the newest first) and project folders. It opens on the Exports folder."""

    def __init__(self):
        self.root, self.row = relink.top(), 0
        self.at = exports() if os.path.isdir(exports()) and exports().startswith(self.root.rstrip("/") + "/") else self.root
        self.list()

    def list(self):
        """[(words, what it is, its path)]: "up", "dir", "project" or "zip"."""
        dirs, here, zips = [], [], []
        try:
            for n in os.listdir(self.at):
                path = os.path.join(self.at, n)
                if n.startswith("."):
                    continue
                if os.path.isdir(path):
                    (here if os.path.isfile(os.path.join(path, "project.json")) else dirs).append(n)
                elif n.lower().endswith(".zip"):
                    zips.append((-os.path.getmtime(path), n))
        except OSError:
            pass
        full = lambda n: os.path.join(self.at, n)
        self.rows = [("..", "up", os.path.dirname(self.at))] if self.at != self.root else []
        self.rows += [(n, "zip", full(n)) for _t, n in sorted(zips)] + [(n, "project", full(n)) for n in sorted(here, key=str.lower)]
        self.rows += [(n + "/", "dir", full(n)) for n in sorted(dirs, key=str.lower)]
        self.row = min(1 if self.at != self.root and len(self.rows) > 1 else 0, max(0, len(self.rows) - 1))

    def title(self):
        return os.path.basename(self.at) if self.at != self.root else "IMPORT PROJECT"

    def move(self, y):
        self.row = max(0, min(len(self.rows) - 1, self.row - y))

    def go(self, path):
        was, self.at = self.at, path
        self.list()
        self.row = next((i for i, r in enumerate(self.rows) if r[2] == was and r[1] != "up"), self.row)

    def up(self):
        """B: a folder up. False: at the top already."""
        if self.at == self.root:
            return False
        self.go(os.path.dirname(self.at))
        return True

    def push(self):
        """A: into a folder (None), or the path of what was chosen."""
        if not self.rows:
            return None
        _words, kind, path = self.rows[self.row]
        if kind in ("up", "dir"):
            self.go(path)
            return None
        return path
