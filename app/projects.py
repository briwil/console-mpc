"""The projects (the new app's own, plus the old Console's, copied in when opened), presets and pattern edits: what the
menu does. Nothing here draws or reads a button."""
import copy
import json
import os
import shutil
import time

import sound

MAX_NAME = 24
HIDDEN = os.path.join(sound.DATA, "hidden-projects.json")     # old Console's projects deleted or renamed here


def _folder(name, data=None):
    return os.path.join(data or sound.DATA, "projects", name)


def _songmode(name):
    return os.path.join(sound.DATA, "songmode", "%s.json" % name)


def hidden():
    try:
        with open(HIDDEN) as fh:
            return set(json.load(fh))
    except (OSError, ValueError, TypeError):
        return set()


def _hide(name, on=True):
    names = hidden()
    names = names | {name} if on else names - {name}
    with open(HIDDEN, "w") as fh:
        json.dump(sorted(names), fh)


def _drop_mark(name):
    for path in (_folder(name) + ".from", _songmode(name) + ".from"):
        if os.path.exists(path):
            os.remove(path)


class Projects:
    def __init__(self, snd):
        self.sound, self.e = snd, snd.e

    def names(self):
        """Every project, newest first."""
        found = {}
        for data in (sound.OLD_DATA, sound.DATA):
            top = os.path.join(data, "projects")
            for name in os.listdir(top) if os.path.isdir(top) else []:
                path = os.path.join(top, name)
                if os.path.isdir(path) and not name.startswith(".") and not (data == sound.OLD_DATA and name in hidden()):
                    found[name] = os.path.getmtime(path)          # (the new app's own time counts, when it has one)
        return sorted(found, key=lambda n: found[n], reverse=True)

    def exists(self, name):
        return name.lower() in (n.lower() for n in self.names())

    def next_name(self):
        n = 1
        while self.exists("Song %d" % n):
            n += 1
        return "Song %d" % n

    def settle(self):
        """Stops, and waits for a recording that is still being taken in: it belongs to the song that is closing."""
        self.sound.stop()
        until = time.monotonic() + 1.0
        while getattr(self.e, "_undo_src", None) and time.monotonic() < until:
            time.sleep(0.01)

    def new(self):
        """An empty, unnamed song."""
        self.settle()
        self.e.new_song(None)
        for path in (_songmode("song"),):
            if os.path.exists(path):
                os.remove(path)
        self.sound.clear_effects()
        self.sound.song.load()

    def open(self, name):
        self.settle()
        if name not in hidden():
            sound.bring_project(name)
        self.e.open_song(name)
        self.sound.song.load()

    def save(self):
        self.e.save(wait=True)

    def save_as(self, name):
        old = _songmode("song")
        self.e.save_as(name)
        if os.path.exists(old):
            os.replace(old, _songmode(name))
        _drop_mark(name)
        self.sound.song.load()
        self.sound.song.save()

    def rename(self, old, new):
        if not os.path.isdir(_folder(old)):
            sound.bring_project(old)
        is_open = self.e.song == old
        self.e.rename_song(old, new)
        if os.path.exists(_songmode(old)):
            os.replace(_songmode(old), _songmode(new))
        _drop_mark(old)
        if os.path.exists(_folder(old, sound.OLD_DATA)):
            _hide(old)
        if is_open:
            self.e.remember("last_song", new)
            self.sound.song.load()

    def delete(self, name):
        if name == self.e.song:
            return False
        shutil.rmtree(_folder(name), ignore_errors=True)
        _drop_mark(name)
        if os.path.exists(_songmode(name)):
            os.remove(_songmode(name))
        if os.path.exists(_folder(name, sound.OLD_DATA)):
            _hide(name)                                   # (the old Console keeps its own)
        return True

    # ---- presets (the instrument you are on)

    def machine(self):
        e = self.e
        return e.drums if e.drums and e.slot is not None and e.slots[e.slot] else None

    def kits_dir(self):
        d = self.machine()
        top = os.path.join(sound.DATA, "kits")
        return top if d.machine == "lxr" else os.path.join(top, d.machine)

    def preset_names(self):
        try:
            names = [f[:-5] for f in os.listdir(self.kits_dir()) if f.endswith(".json") and not f.startswith(".")]
        except OSError:
            return []
        return sorted(names, key=str.lower)

    def preset_path(self, name):
        return os.path.join(self.kits_dir(), name + ".json")

    def next_preset(self):
        taken = {n.lower() for n in self.preset_names()}
        n = 1
        while "preset %d" % n in taken:
            n += 1
        return "Preset %d" % n

    def save_preset(self, name):
        """The instrument's settings, its samples by file too, and its two insert effects."""
        d = self.machine()
        data = {"name": name, "machine": d.machine, "values": d.kit()}
        if d.machine == "sampler":
            import sampler
            files, values = list(getattr(d, "files", [])), data["values"]
            data["samples"] = {}
            for v in range(sampler.LANES):
                for w, tag in enumerate(("", "b", "c", "d", "e")):
                    k = sampler.sample_param(v, w)
                    if k < len(values) and 0 < values[k] <= len(files):
                        data["samples"][tag + str(v)] = files[values[k] - 1]
        if self.sound.inserts and getattr(self.e, "core", None) is not None:
            data["inserts"] = [self.sound.inserts.one(self.e.slot, p).to_json() for p in (0, 1)]
        os.makedirs(self.kits_dir(), exist_ok=True)
        for old in self.preset_names():
            if old.lower() == name.lower() and old != name:
                os.remove(self.preset_path(old))
        with open(self.preset_path(name) + ".tmp", "w") as fh:
            json.dump(data, fh)
        os.replace(self.preset_path(name) + ".tmp", self.preset_path(name))

    def load_preset(self, name):
        """Returns how many of its samples are nowhere to be found."""
        d = self.machine()
        with open(self.preset_path(name)) as fh:
            data = json.load(fh)
        values, missing = list(data["values"]), 0
        if data.get("samples") and d.machine == "sampler":
            import sampler
            files = list(getattr(d, "files", []))
            by_name = {}
            for i, f in enumerate(files):
                by_name.setdefault(os.path.basename(f).lower(), i)
            for v, path in data["samples"].items():
                w = "bcde".index(v[0]) + 1 if v[:1] in ("b", "c", "d", "e") else 0
                k = sampler.sample_param(int(v[1:] if w else v), w)
                if not 0 <= k < len(values):
                    continue
                if path in files:
                    values[k] = files.index(path) + 1
                elif os.path.basename(path).lower() in by_name:
                    values[k] = by_name[os.path.basename(path).lower()] + 1
                else:
                    values[k] = 0
                    missing += 1
        d.load_kit(values)
        inserts = data.get("inserts")
        if isinstance(inserts, list) and self.sound.inserts and getattr(self.e, "core", None) is not None:
            for p in (0, 1):
                saved = inserts[p] if p < len(inserts) else None
                ins = self.sound.inserts.one(self.e.slot, p)
                if saved and saved.get("fx"):
                    ins.from_json(saved)
                elif ins.index:
                    ins.choose(0)
            self.sound.inserts.save()
        with self.e.lock:
            self.e.dirty.add(-1)
        return missing

    # ---- the current pattern

    def seq(self):
        e = self.e
        return e.seqs.get(e.slots[e.slot]) if e.slot is not None and e.slots[e.slot] else None

    def is_synth_seq(self, q):
        import notes
        return isinstance(q, notes.NoteSequencer)

    def line(self):
        """The ENDLESS of the instrument, when that is what it plays."""
        import endless
        q = self.seq()
        return endless.of(q) if q is not None and endless.active(q) else None

    def on_count(self):
        q = self.seq()
        if self.line():
            return sum(t[0] == "n" for t in self.line().line(q))
        if self.is_synth_seq(q):
            return sum(len(step) for step in q.pattern.notes.values())
        return sum(st.on for ln in q.pattern.lanes for st in ln.steps)

    def lock_count(self):
        """(locks, steps with locks or changed velocity / chance / ratchets)."""
        import sequencer
        q = self.seq()
        if self.is_synth_seq(q):
            things = [n for step in q.pattern.notes.values() for n in step.values()]
        else:
            things = [s for ln in q.pattern.lanes for s in ln.steps]
        changed = [s for s in things if s.locks or s.vel != sequencer.DEFAULT_VELOCITY or s.chance or s.ratchet != 1]
        return sum(len(s.locks) for s in changed), len(changed)

    def pattern_empty(self):
        return not self.on_count()

    def copy_pattern(self):
        q = self.seq()
        en = self.line()
        return (self.machine().machine, q.current, copy.deepcopy(q.pattern),
                copy.deepcopy((en.line(q), en.cfg[q.current])) if en else None)

    def paste_pattern(self, clip):
        q = self.seq()
        q.snapshot()
        en = self.line()
        if en and clip[3]:
            with q.lock:
                en.lines[q.current], en.cfg[q.current] = copy.deepcopy(clip[3])
            self.e.seq_changed()
            return
        with q.lock:
            q.patterns[q.current] = copy.deepcopy(clip[2])
        self.e.seq_changed()

    def clear_pattern(self):
        import notes
        import sequencer
        q = self.seq()
        if self.line():
            self.line().clear(q)
            self.e.seq_changed()
            return
        q.snapshot()
        with q.lock:
            kind = notes.NotePattern if self.is_synth_seq(q) else sequencer.Pattern
            q.patterns[q.current] = kind(q.new_length())
        self.e.seq_changed()

    def clear_locks(self):
        import sequencer
        q = self.seq()
        q.snapshot()
        with q.lock:
            if self.is_synth_seq(q):
                things = [n for step in q.pattern.notes.values() for n in step.values()]
            else:
                things = [s for ln in q.pattern.lanes for s in ln.steps]
            for s in things:
                s.locks.clear()
                s.vel, s.chance, s.ratchet = sequencer.DEFAULT_VELOCITY, 0, 1
        self.e.seq_changed()
