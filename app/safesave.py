"""Saving that can't lose a song: the new project.json is written beside the old one and takes its place only when all of
it is on the card. (The engine's own way empties the old file first: a battery that runs out just then takes the song.)
It is written in one go too, not in tens of thousands of little pieces."""
import builtins
import json
import os
import threading


class _NewFile:
    """A file that takes the old one's place when it is closed, if nothing went wrong."""

    def __init__(self, path):
        self.path = path
        self.new = "%s.new%d" % (path, threading.get_ident())       # (two saves at once each write their own)

    def __enter__(self):
        self.fh = builtins.open(self.new, "w")
        return self.fh

    def __exit__(self, kind, *_):
        try:
            if kind is None:
                self.fh.flush()
                if self.path.endswith("project.json"):
                    os.fsync(self.fh.fileno())
        finally:
            self.fh.close()
        if kind is None:
            os.replace(self.new, self.path)


class _Json:
    load, loads, dumps = staticmethod(json.load), staticmethod(json.loads), staticmethod(json.dumps)

    @staticmethod
    def dump(data, fh, **how):
        fh.write(json.dumps(data, **how))


def _open(path, mode="r", *a, **k):
    if mode == "w" and str(path).endswith(".json"):
        return _NewFile(path)
    return builtins.open(path, mode, *a, **k)


def install(audio):
    audio.open, audio.json = _open, _Json
