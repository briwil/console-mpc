"""The tape's memory. A track is 50 MB and mostly empty, so its memory is asked for straight from the system: an empty part
costs nothing until something is recorded there, and all of it goes back the moment the track is cleared. (The usual way,
a new song after another one kept 400 MB of nothing, and a Brick that runs out of memory stutters.)"""
import mmap
import time
import weakref

import numpy

_ours = weakref.WeakValueDictionary()                  # where a track starts -> its memory
KEEP = 2.0                                             # seconds a dropped track is kept: the sound core may be reading it


def track(frames):
    """An empty track."""
    memory = mmap.mmap(-1, frames * 4, flags=mmap.MAP_PRIVATE | mmap.MAP_ANONYMOUS)
    x = numpy.frombuffer(memory, numpy.float32)
    _ours[x.ctypes.data] = memory
    return x


class _Numpy:
    """numpy as the engine sees it: a whole empty track is made by track(), all the rest is numpy's own."""

    def __getattr__(self, name):
        value = getattr(numpy, name)
        setattr(self, name, value)                     # (asked for once)
        return value

    @staticmethod
    def zeros(shape, dtype=float, *a, **k):
        if isinstance(shape, int) and shape >= 1 << 21 and dtype is numpy.float32:
            return track(shape)
        return numpy.zeros(shape, dtype, *a, **k)


def install(audio, core):
    audio.np = _Numpy()
    E, C = audio.Engine, core.Core
    own_clear, own_tape = E._clear, C.tape

    def clear(self, x):
        memory = _ours.get(x.ctypes.data) if x is not None else None
        if memory is None or len(memory) != x.nbytes:
            return own_clear(self, x)
        memory.madvise(mmap.MADV_DONTNEED)             # silence, and the memory is given back

    def tape(self, channels, frames):
        """The tracks before these are kept a moment longer."""
        now, old = time.monotonic(), self.__dict__.setdefault("_tape_old", [])
        old.append((now, self.__dict__.get("_tape_refs")))
        own_tape(self, channels, frames)
        while now - old[0][0] > KEEP:
            old.pop(0)

    E._clear, C.tape = clear, tape
