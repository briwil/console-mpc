"""The sound side of the app: finds the sound engine, starts it, and does what a tape machine does around it (play, stop,
saving, the insert effects). Nothing here draws or reads a button.

The engine itself (and a few fixes to it) is still read from where it is installed; it moves into this folder when the old
Console is taken off."""
import json
import os
import shutil
import subprocess
import sys
import threading
import time

HOME = os.environ.get("CONSOLE_HOME", "/userdata/console-brick")
APP_HOME = os.environ.get("CONSOLE_APP_HOME", os.path.join(HOME, "app"))      # the new app's own songs and files
DATA = os.path.join(APP_HOME, "data")
OLD_DATA = os.path.join(HOME, "data")                                         # the old Console's: only ever read


def _read_json(path):
    try:
        with open(path) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def _read_json_list(path):
    data = _read_json(path)
    return data if isinstance(data, list) else []


# ------------------------------------------------------------ copies of your songs

def _newest(path):
    newest = 0.0
    for root, _dirs, files in os.walk(path):
        for name in files:
            newest = max(newest, os.path.getmtime(os.path.join(root, name)))
    if os.path.isfile(path):
        newest = os.path.getmtime(path)
    return newest


def _bring(src, dst):
    """Copies src over dst when the old Console has changed it since it was last brought over. (Something made in the new
    app, with no note of where it came from, is never written over.)"""
    if not os.path.exists(src):
        return
    mark = dst + ".from"                              # when the original we hold was last written
    if os.path.exists(dst) and not os.path.exists(mark):
        return
    when = str(_newest(src))
    try:
        with open(mark) as fh:
            if fh.read() == when and os.path.exists(dst):
                return
    except OSError:
        pass
    if os.path.isdir(src):
        shutil.rmtree(dst, ignore_errors=True)
        shutil.copytree(src, dst)
    else:
        shutil.copy2(src, dst)
    with open(mark, "w") as fh:
        fh.write(when)


def bring_project(name):
    """One of the old Console's projects, copied in (or brought up to date)."""
    _bring(os.path.join(OLD_DATA, "projects", name), os.path.join(DATA, "projects", name))
    _bring(os.path.join(OLD_DATA, "songmode", name + ".json"), os.path.join(DATA, "songmode", name + ".json"))


def copy_song():
    """The project you had open last (at first: the old Console's), copied into the new app's own folder."""
    for d in (os.path.join(DATA, "projects"), os.path.join(DATA, "songmode")):
        os.makedirs(d, exist_ok=True)
    settings = _read_json(os.path.join(OLD_DATA, "settings.json"))
    settings.update(_read_json(os.path.join(DATA, "settings.json")))       # (the new app's own choices win)
    name = settings.get("last_song", "Song 1")
    with open(os.path.join(DATA, "settings.json"), "w") as fh:
        json.dump(settings, fh)
    if name and name not in _read_json_list(os.path.join(DATA, "hidden-projects.json")):
        bring_project(name)
    _bring(os.path.join(OLD_DATA, "kits"), os.path.join(DATA, "kits"))     # your saved presets
    _bring(os.path.join(HOME, "insert-fx.json"), os.path.join(APP_HOME, "insert-fx.json"))


# ------------------------------------------------------------ before the engine is imported

def _no_new_programs():
    """Starting another program while the sound is running hung the Brick, so none is started."""
    real = subprocess.Popen

    class NoPrograms(real):
        def __init__(self, *a, **k):
            raise OSError("brick: starting programs is off")

    subprocess.Popen = NoPrograms
    os.system = lambda command: 1
    start = threading.Thread.start
    threading.Thread.start = lambda t: None if t.name == "drum builds" else start(t)    # (the background compiling job)


def prepare():
    os.environ["CONSOLE_DATA"] = DATA
    os.environ["CONSOLE_PLATFORM"] = "move"
    os.environ.setdefault("CONSOLE_SAMPLES", "/userdata/console-samples:/userdata/music")
    try:
        with open(os.path.join(OLD_DATA, "sample-folders.txt")) as fh:
            os.environ["CONSOLE_SAMPLES"] += "".join(":" + line.strip() for line in fh if line.strip())
    except OSError:
        pass
    pi = os.path.join(HOME, "pi-app")
    here = os.path.dirname(os.path.abspath(__file__))
    sys.path[:0] = [here, pi, os.path.join(pi, "core"), os.path.join(pi, "schwung")]
    sys.path += [os.path.join(HOME, "brick"), os.path.join(HOME, "mpc")]      # (the Brick's own files win)

    def samples():                                    # the list of samples, kept between runs (walking the card froze the start)
        import sampler
        import samplecache
        samplecache.install(sampler, os.path.join(HOME, "samples-cache.json"))
    _fix("sample list", samples)
    _no_new_programs()


def _fix(what, do):
    try:
        do()
    except Exception as ex:                           # noqa: BLE001 (a missing fix never stops the app)
        print("%s: %s: %s" % (what, type(ex).__name__, ex), flush=True)


def _keep_notes(cls):
    """Swapping a slot's instrument keeps what is in its sequencer: an instrument with no notes of its own takes them (drums
    to drums, synth to synth), without step locks, automation or LFOs, which name the old one's settings."""
    set_slot = cls.set_slot

    def has_notes(seq):
        return any(p.notes if hasattr(p, "notes") else not p.empty() for p in seq.patterns)

    def plain(data):
        for pattern in data.get("patterns", []):
            pattern.pop("auto", None)
            pattern.pop("lfos", None)
            for lane in pattern["lanes"] if data.get("kind") != "notes" else []:
                for step in lane.get("steps", {}).values():
                    step[4] = {}
            for at in pattern.get("notes", {}).values() if data.get("kind") == "notes" else []:
                for note in at.values():
                    note[4] = {}
        return data

    def keeping(self, i, machine):
        old = self.slots[i] if 0 <= i < len(self.slots) else None
        if (old and machine and machine != old and old in self.seqs and self.drums and self.slot_of(machine) is None
                and self.is_synth(old) == self.is_synth(machine) and self.drums.get(machine) is not None
                and has_notes(self.seqs[old])):
            playing = self.seqs[old]
            data = plain(playing.to_json())
            mine = self.seqs.get(machine)
            if mine is None or not has_notes(mine):
                mine = self._new_seq(machine, data)
            mine.anchor = playing.anchor
            with self.lock:
                self.seqs[machine] = mine
        return set_slot(self, i, machine)

    cls.set_slot = keeping


def _mixer_hears_all(cls):
    """On the MIX pages every instrument that isn't muted is heard: arming tracks is the tape page's business. While
    recording on the tape, the instruments being recorded are."""
    import bounce
    own, slot_ch = cls.sounding_slots, sys.modules[cls.__module__].SLOT_CH

    def sounding_slots(e):
        if getattr(e, "mixing", False) or bounce.busy():       # (a bounce goes on whichever page you go to)
            return [i for i in e.loaded_slots() if i not in e.slot_mutes]
        if e.recording and e.select_arms and not e.arm_extra and not e.inst_view:
            # nothing armed: the picked track records, so its instrument plays (it recorded silence)
            loaded, used = [i for i in e.loaded_slots() if i not in e.slot_mutes], set()
            for t in e.record_tracks():
                source = e.source(t)
                if not isinstance(source, (int, tuple)):
                    return loaded                              # the mix: every instrument
                used |= {c // slot_ch for c in ([source] if isinstance(source, int) else source)}
            return [i for i in loaded if i in used]
        return own(e)

    cls.sounding_slots = sounding_slots


def _engine_fixes(audio):
    """The changes the Brick's Console makes to the engine that touch the sound, or what gets saved."""
    _fix("the mixer hears all", lambda: _mixer_hears_all(audio.Engine))
    _fix("notes kept on a swap", lambda: _keep_notes(audio.Engine))
    def samples():
        import popups
        popups.install_trash()                        # (files moved to _deleted are left out of the lists)

    def trims():                                      # the SAMPLE page's in / out points and each drum's ATTACK
        import sampler
        import wavepage
        wavepage._load()
        sampler.MAX_FILES = 60000
        wavepage._orig[0] = sampler.read_wav
        sampler.read_wav = wavepage._read
        wavepage._patch_sampler(sampler)

    def endless():
        import endless as e
        e.install_engine()

    def inserts():
        import insertfx
        import insertsafe
        insertsafe.install(insertfx)

    def numbers():                                    # SIMIAN's pads in the order they play
        import catalog
        catalog.BY_ID["simian"]["pads"] = ["Kick", "Rim", "Snare", "Snare 2", "Clap", "Lo Tom", "HH Cl", "HH Cl 2",
                                           "Hi Tom", "Lo Tom 2", "HH Open", "Mid Tom", "Hi Tom 2", "Cymbal",
                                           "Cymbal 2", "Mid Tom2"]

    def memory():
        import core
        import tapemem
        tapemem.install(audio, core)

    def saving():
        import safesave
        safesave.install(audio)

    def songs():
        import memtrim
        import freshempty
        import tapedefaults
        memtrim.install(audio)
        freshempty.install(audio)
        tapedefaults.install(audio)

    def redo_():
        import redo
        redo.install(audio.Engine)
        import notes
        import sequencer
        redo.install_seq(sequencer.Sequencer, sequencer.UNDO_STEPS)
        redo.install_seq(notes.NoteSequencer, notes.UNDO_STEPS)

    def timing():                                     # recording into a pattern keeps your timing (each step's NUDGE)
        import freerec
        import notes
        import sequencer
        freerec.load()
        freerec.install(sequencer.Sequencer, notes.NoteSequencer, sequencer)

    def takes():                                      # CATCH keeps its takes in the project's folder
        import catchlink
        catchlink.install(audio)

    for what, do in (("tape memory", memory), ("saving", saving), ("sample list", samples), ("sample trims", trims), ("endless", endless), ("insert effects", inserts),
                     ("SIMIAN names", numbers), ("new songs", songs), ("redo", redo_),
                     ("record timing", timing), ("CATCH", takes)):
        _fix(what, do)


class DrumPitch:
    """A drum moved by semitones (a playhead's PITCH, a step's random or ramped pitch): its own pitch setting, locked."""
    WORDS = ("TUNE", "PITCH", "COARSE", "FREQ", "NOTE")
    CLICKS = 2                                        # of a drum's pitch setting for a semitone

    def __init__(self, e):
        self.e, self.found = e, {}

    def param(self, d, machine, voice):
        if (machine, voice) not in self.found:
            self.found[(machine, voice)] = next((p for _name, params in d.pages(voice) for p in params if p is not None
                                                 and any(w in d.label(p).upper() for w in self.WORDS)), None)
        return self.found[(machine, voice)]

    def locks(self, lane, locks, semitones, seq=None):
        e = self.e
        machine = next((m for m, q in list(e.seqs.items()) if q is seq), None)
        d = e.drums.get(machine) if machine and e.drums else None
        if d is None or not semitones:
            return locks
        p = self.param(d, machine, d.lane_voice[min(len(d.lane_voice) - 1, lane)])
        if p is None:
            return locks
        return {**locks, p: d.stepped(p, locks.get(p, d.get_param(p)), semitones * self.CLICKS)}


def extras(app):
    """What wants the running app: Ableton Link, and finding samples again when a project is opened."""
    def link():
        import linksync
        if linksync.AVAILABLE:
            app.link = linksync.LinkSync(app.sound.e)

    def samples():
        import relink

        class T:                                      # what relink asks of Console: its engine, and somewhere to say things
            engine = app.sound.e
            say = staticmethod(lambda words, seconds=3: app.menu.say(words.upper(), seconds))
        relink.install(T)

    _fix("Link", link)
    _fix("missing samples", samples)


# ------------------------------------------------------------ the insert effects (two per instrument, two on the song)

class Inserts:
    def __init__(self, engine):
        import insertfx
        self.fx, self.e = insertfx, engine
        self.slots, self.song, self.waiting = {}, None, None
        self.saved = _read_json(os.path.join(APP_HOME, "insert-fx.json")).get("slots", {})
        engine.insert_fx = self.slots
        engine.insert_boot, engine.insert_apply = self.boot, self.apply

    def one(self, slot, pos):
        core = getattr(self.e, "core", None)
        ins = self.slots.get((slot, pos))
        if ins is None:
            ins = self.slots[(slot, pos)] = self.fx.Insert(core, slot, pos)
            if core is not None:
                saved = self.saved.get(str(slot)) or {}
                if "fx" in saved:
                    saved = {"0": saved}
                try:
                    ins.from_json(saved.get(str(pos)))
                except Exception:                     # noqa: BLE001
                    pass
        if ins.core is None and core is not None:
            ins.core = core
        return ins

    def on_song(self, p):
        if self.song is None:
            self.song = [self.fx.SongInsert(i, self.one) for i in (0, 1)]
            self.e.song_fx = self.song
        return self.song[p]

    def loaded(self):
        return [bool(m) for m in self.e.slots]

    def sync(self):
        if self.song is not None and getattr(self.e, "core", None) is not None:
            for fx in self.song:
                fx.sync(self.loaded())

    def apply(self, data):
        """A song was opened: its effects replace the ones running."""
        if not isinstance(data, dict):
            return
        if getattr(self.e, "core", None) is None:
            self.waiting = data
            return
        self.waiting = None
        for slot in range(8):
            for pos in (0, 1):
                saved = (data.get(str(slot)) or {}).get(str(pos))
                have = self.slots.get((slot, pos))
                if saved and saved.get("fx"):
                    self.one(slot, pos).from_json(saved)
                elif have is not None and have.h:
                    have.choose(0)
        songs = data.get("song") or []
        if songs or self.song is not None:
            for p in (0, 1):
                self.on_song(p).from_json(songs[p] if p < len(songs) else None, self.loaded())

    def save(self):
        out = {}
        for (slot, pos), ins in self.slots.items():
            if pos < 2:                               # (2-3: the song inserts' copies, saved as the song's)
                out.setdefault(str(slot), {})[str(pos)] = ins.to_json()
        try:
            with open(os.path.join(APP_HOME, "insert-fx.json"), "w") as fh:
                json.dump({"slots": out}, fh)
        except OSError:
            pass
        self.e.seq_changed()                          # the song keeps its insert effects: save it

    def boot(self):
        """The sound core is up: bring back the saved effects."""
        self.one(0, 0)
        data = self.waiting if self.waiting is not None else getattr(self.e, "song_inserts", None)
        if data is not None:
            self.apply(data)
            return
        for k, v in list(self.saved.items()):
            for pos in (("0", "1") if "fx" not in v else ("0",)):
                try:
                    self.one(int(k), int(pos))
                except Exception:                     # noqa: BLE001
                    pass


# ------------------------------------------------------------ the engine, running

class Sound:
    def __init__(self):
        import audio
        _engine_fixes(audio)
        self.e = e = audio.Engine()
        self.inserts = None
        _fix("insert effects", lambda: setattr(self, "inserts", Inserts(e)))
        import sequencer
        sequencer.PITCH = DrumPitch(e).locks
        e.select_arms = True                         # (none armed: the picked track records)
        e.inst_view = True                            # every instrument plays; the tape has its own page
        e.start()
        deadline = time.time() + 15
        while getattr(e, "core", None) is None and time.time() < deadline:
            time.sleep(0.05)
        if getattr(e, "core", None) is None:
            raise RuntimeError("the sound core didn't start (%s)" % e.status)
        self.grid = 2                                 # 1/16 (the same choices as the tape's grid)
        self.lane = 0                   # the drum picked in the sequencer
        self._dirty, self._checked, self._was = None, 0.0, False
        import record
        self.live = record.Live(self)                 # recording what you play into the pattern

    @property
    def playing(self):
        return self.e.playing

    def play(self):
        e = self.e
        if getattr(e, "tape_beats", 0) and e.beats() >= e.tape_beats - 0.05:
            e.set_beats(0.0)                          # (at the end of the tape it would stop at once)
        with e.lock:
            e.playing = True

    def stop(self):
        with self.e.lock:
            self.e.playing = False
            self.e.recording = False
        self.e.rec_ready = False
        self.live.off()
        self.e.save()

    def clear_effects(self):
        """A new song has no insert effects."""
        if self.inserts:
            _fix("insert effects", lambda: self.inserts.apply({"song": [{}, {}]} if self.inserts.song else {}))

    def set_pos(self, beats):
        self.e.set_beats(beats)

    def tick(self):
        e = self.e
        while not e.move_midi.empty():                # (the engine queues the Move's own controls; there are none here)
            e.move_midi.get_nowait()
        if self._was and not e.playing:               # stopped by the end of the tape
            self.stop()
        self._was = e.playing
        now = time.monotonic()
        if e.playing or not e.dirty:
            self._dirty = None
        elif self._dirty is None:
            self._dirty = now
        elif now - self._dirty > 1.0:
            self._dirty = None
            e.save()
        if now - self._checked > 0.5:
            self._checked = now
            if self.inserts:
                _fix("song inserts", self.inserts.sync)

    def close(self):
        self.e.playing = False
        self.e.save(wait=True)
        self.e.stop()
