"""REDO for the tape (the engine only has UNDO). This wraps Engine.undo so that what an undo puts back is kept (the other way round:
what it overwrote), and redo() puts it back again. Any new edit or recording in between ends the redo."""

KEEP = 20


def _capture(e, entry):
    """The same entry, but holding what is on the tape now (so applying it undoes the undo). None when an item can't be turned round."""
    out = []
    for item in entry:
        if item[0] == "regions":
            out.append(("regions", item[1], [list(r) for r in e.regions[item[1]]]))
        elif item[0] == "volume":
            out.append(("volume", item[1], e.volumes[item[1]]))
        elif item[0] == "pan":
            out.append(("pan", item[1], e.pans[item[1]]))
        elif item[0] == "stereo":
            return None
        else:
            t, a, old = item
            arr = e.tracks[t]
            if arr is None:
                return None
            out.append((t, a, arr[a:a + len(old)].copy()))
    return out


def _sig(e):
    return tuple(id(x) for x in e.undo_stack)


def install(Engine):
    orig_undo = Engine.undo

    def undo(self):
        with self.lock:
            while self.undo_stack and not self.undo_stack[-1]:
                self.undo_stack.pop()
            entry = self.undo_stack[-1] if (self.undo_stack and not self.recording) else None
            inv = _capture(self, entry) if entry else None
            chain = getattr(self, "_redo_sig", None) == _sig(self)       # still the same run of undos / redos
        ok = orig_undo(self)
        if not ok:
            return False
        if not chain or getattr(self, "_redo", None) is None:
            self._redo = []                             # (something else happened since: start again)
        if inv is not None:
            self._redo.append(inv)
            del self._redo[:-KEEP]
        else:
            self._redo.clear()
        self._redo_sig = _sig(self)
        return True

    def redo(self):
        with self.lock:
            stack = getattr(self, "_redo", None)
            if not stack or self.recording or getattr(self, "_redo_sig", None) != _sig(self):
                if stack:
                    stack.clear()
                return False
            inv = stack.pop()
            back = _capture(self, inv)                  # what to undo this redo with
            if back is None:
                stack.clear()
                return False
            self.undo_stack.append(inv)
        ok = orig_undo(self)                            # applies inv (and takes it off the stack again)
        with self.lock:
            self.undo_stack.append(back)
            del self.undo_stack[:-getattr(__import__("audio"), "UNDO_STEPS", 8)]
            self._redo_sig = _sig(self)
        return ok

    Engine.undo, Engine.redo = undo, redo


def install_seq(cls, steps):
    """Undo and redo for the sequencers (drums and synths). The copies are packed and unpacked, which is several times
    quicker than copying Python's way: that made playback stutter on the Brick."""
    import pickle

    def same(pattern):
        return pickle.loads(pickle.dumps(pattern, -1))

    own_undo = cls.undo

    def where(self, n):
        if isinstance(n, tuple) and n and n[0] == "punch":
            import punch
            return punch.state(self).patterns, n[1]
        return self.patterns, n

    def snapshot(self):
        with self.lock:
            self.undo_stack.append((self.current, same(self.pattern)))
            del self.undo_stack[:-steps]
            self._redo = []                                    # (a new edit ends the redo)

    def undo(self):
        with self.lock:
            now = None
            if self.undo_stack:
                n = self.undo_stack[-1][0]
                patterns, i = where(self, n)
                now = (n, same(patterns[i]))
            done = own_undo(self)
            if done is not None and now is not None:
                self._redo = (getattr(self, "_redo", None) or [])[-19:] + [now]
            return done

    def redo(self):
        """Puts back what the last undo took away. Returns the pattern's number, or None."""
        with self.lock:
            if not getattr(self, "_redo", None):
                return None
            n, pattern = self._redo.pop()
            patterns, i = where(self, n)
            self.undo_stack.append((n, same(patterns[i])))     # (so undo takes it away again)
            patterns[i] = pattern
            return self.current if isinstance(n, tuple) else n

    cls.snapshot, cls.undo, cls.redo = snapshot, undo, redo
