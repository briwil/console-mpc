"""The SAMPLER's missing files on the MPC Sample: brick/relink.py (shared with the Brick) hooked into Console here.
The folder list is shown and driven as Console's sample browser is. Console's own files are not changed."""
import os
import sys
import threading

try:
    import relink                              # packed next to this file
except ImportError:                            # run from the repository
    sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "brick"))
    import relink

_later = []                                    # the engine whose project has just opened, until the screen can ask
_at_start = [True]


def _meta(e):
    return relink._read(os.path.join(e.project_dir, "project.json"))


class Front:
    """T.sbrowse: Console's sample browser, or the folder picker while samples are missing. Console looks at
    .active every time round its loop, which is when a just opened project is dealt with."""

    def __init__(self, browser, T):
        self.__dict__.update(browser=browser, T=T)

    def __getattr__(self, name):
        if name == "voice":
            return self.browser.voice
        return getattr(relink.PICKER if relink.PICKER.active else self.browser, name)

    def __setattr__(self, name, value):
        setattr(self.browser, name, value)

    @property
    def active(self):
        if _later and threading.current_thread() is threading.main_thread() and self.T.engine is not None:
            e, meta = _later.pop()
            try:
                if self.browser.active:
                    self.browser.close(False)
                relink.opened(self.T, e, meta)
                if relink.PICKER.active:                # to the page where this list is shown and has the wheel
                    T = self.T
                    T.fx_page = None
                    T.seq_page = T.auto_page = T.inst_page = T.song_page = False
                    T.drum_page = True
            except Exception as ex:                     # noqa: BLE001 (never in the way of opening a project)
                print("samples:", type(ex).__name__, ex, flush=True)
        return relink.PICKER.active or self.browser.active

    def open(self, drums, voice):
        relink.PICKER.close()
        self.browser.open(drums, voice)


def install(audio, samplebrowse):
    """Before Console starts: note projects being opened and saved, and put the picker in front of the browser."""
    data = audio.DATA
    try:                                                # folders picked before (the Sampler lists them as it starts)
        with open(os.path.join(data, "sample-folders.txt")) as fh:
            more = [line.strip() for line in fh if line.strip()]
    except OSError:
        more = []
    import sampler
    have = sampler.sample_dirs()
    os.environ["CONSOLE_SAMPLES"] = ":".join(have + [f for f in more if f not in have])
    os.environ.setdefault("CONSOLE_PICK_ROOT", have[0] if have else "/media")      # the SD card comes first
    relink.PICKER.narrow = True

    cls = audio.Engine
    load, save = cls.load, cls.save

    def sample_load(self):
        if _at_start:                                   # the first project: note every project's names before any change
            del _at_start[:]
            try:
                relink.note_all(data)
            except Exception as ex:                     # noqa: BLE001
                print("samples:", type(ex).__name__, ex, flush=True)
        meta = _meta(self)
        load(self)
        _later[:] = [(self, meta)]

    def sample_save(self, wait=False):
        out = save(self, wait)
        if not (_later and _later[0][0] is self):       # (not before its numbers have been matched to names)
            try:
                relink.keep(self)
            except Exception as ex:                     # noqa: BLE001
                print("samples:", type(ex).__name__, ex, flush=True)
        return out

    cls.load, cls.save = sample_load, sample_save
    browser = samplebrowse.SampleBrowser
    try:
        import songs                                    # a FLAC in a sample list: the song screen (songdeck.py)
        songs.install_cls(browser)
    except Exception as ex:                             # noqa: BLE001
        print("the song screen is off:", type(ex).__name__, ex, flush=True)
    samplebrowse.SampleBrowser = lambda T: Front(browser(T), T)
