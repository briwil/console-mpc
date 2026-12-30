"""CATCH keeps its takes in the project's own folder (catch/pad01.wav ...). It needs to know which project that is: the engine tells it
whenever a project is opened or saved, and before a new project is named (its folder moves) CATCH's files are finished first."""
import sys


def _module():
    sm = sys.modules.get("modules")                 # schwung/modules.py (it is imported as "modules": schwung/ is on the path)
    return sm if sm is not None and hasattr(sm, "CATCH") else None


def _all(engine):
    out = []
    try:
        for m in engine.drums._machines.values():
            if getattr(m, "id", "") == "catch":
                out.append(m)
    except Exception:                               # noqa: BLE001
        pass
    return out


def install(audio):
    E = audio.Engine
    if getattr(E, "_catch_linked", False):
        return
    E._catch_linked = True

    def link(self):
        sm = _module()
        if sm is not None:
            sm.CATCH["engine"] = self

    o_load, o_save, o_save_as = E.load, E.save, E.save_as

    def load(self, *a, **k):
        link(self)
        return o_load(self, *a, **k)

    def save(self, *a, **k):
        link(self)
        return o_save(self, *a, **k)

    def save_as(self, name):
        link(self)
        for m in _all(self):                         # (its takes are written into the folder that is about to move)
            try:
                m.kit()
                m.wait_saved()
            except Exception as ex:                 # noqa: BLE001
                print("CATCH save:", ex, flush=True)
        r = o_save_as(self, name)
        for m in _all(self):
            m._dir = None                            # (the folder is now projects/<name>/catch: bind again)
        return r

    E.load, E.save, E.save_as = load, save, save_as
