"""Two more things in the Sampler's sample list on the MPC Sample (the same as the Brick has, from brick/popups.py):

    Shift + the wheel    in a list of samples: on to the next first letter (the other way: back to the start of the one before)
    ERASE                on a sample: asks, and PUSH moves the file into a folder called _deleted next to its sample folder (BACK: never
                         mind). Every number in use is put right (the kit, steps with their own sample), and _deleted is not listed.
(Taking a sample out of a drum, ERASE + push on its row in the which-sample list, is Console's own.)
Console's own files are not changed: install_trash() patches the Sampler's file list before Console starts."""
import os
import sys

try:
    import relink                              # packed next to this file
except ImportError:                            # run from the repository
    sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "brick"))
    import relink

WHEEL, PUSH, BACK, ERASE = 14, 3, 51, 119
TRASH = "_deleted"
ASK = [None]                                   # the sample waiting for PUSH (move it to _deleted) or anything else (never mind)


def install_trash():
    """The _deleted folders are not sample folders: their files are left out of the lists."""
    import sampler
    if getattr(sampler, "_trash_done", False):
        return
    sampler._trash_done = True
    plain = sampler.list_samples

    def list_samples(*a, **k):
        return [f for f in plain(*a, **k) if "/" + TRASH + "/" not in f]
    sampler.list_samples = list_samples


def sampler_browser(T):
    """The sample browser of a Sampler drum (not the one-sample MrSample, not the missing-samples picker), or None."""
    sb = getattr(T, "sbrowse", None)
    if relink.PICKER.active:
        return None
    return sb if sb is not None and sb.active and not sb.single else None


def picked_file(sb):
    if sb.stage != "files" or not sb.entries or sb.pick >= len(sb.entries):
        return None
    _l, kind, idx = sb.entries[sb.pick]
    return sb._files[idx - 1] if kind == "file" else None


def _mapping(old, new, gone):
    def number(v):
        if not 0 < v <= len(old) or old[v - 1] == gone:
            return 0
        return new.index(old[v - 1]) + 1 if old[v - 1] in new else 0
    return number


def trash(T, sb, path):
    """Moves a sample file into the _deleted folder of its sample folder and puts every number in use right."""
    import shutil
    import sampler
    top = max((d for d in sampler.sample_dirs() if path.startswith(d.rstrip("/") + "/")), key=len, default=None)
    if top is None:
        return False
    to = os.path.join(top, TRASH, os.path.relpath(path, top))
    base, ext = os.path.splitext(to)
    n = 1
    while os.path.exists(to):
        n += 1
        to = "%s %d%s" % (base, n, ext)
    os.makedirs(os.path.dirname(to), exist_ok=True)
    shutil.move(path, to)
    e = T.engine
    m = e.drums._machines.get("sampler")
    old = list(m.files)
    new = sampler.list_samples()
    number = _mapping(old, new, path)
    at = relink.places(e)
    now = {w: number(holder[k]) for w, (holder, k) in at.items()}
    m.files = new                                  # (before the numbers: setting one loads that file)
    for w, (holder, k) in at.items():
        if holder[k] != now[w]:
            if holder is m.values:
                m.set_param(k, now[w])
            else:
                holder[k] = now[w]
    sb.orig = number(sb.orig)
    sb.last_file = None
    sb._build(new)
    sb.folder = sb.folder if sb.folder in sb._tree else sb.root
    sb._list()
    sb.pick = max(0, min(sb.pick, len(sb.entries) - 1))
    sb._preview()
    return True


def _first(label):
    return str(label).lstrip("<> ").upper()[:1]


def letter(sb, delta):
    """Shift + the wheel in the sample list: on to the next (or back to the previous) first letter."""
    n = len(sb.entries)
    if not n:
        return
    here = _first(sb.entries[sb.pick][0])
    if delta > 0:
        for k in range(1, n):
            i = (sb.pick + k) % n
            if _first(sb.entries[i][0]) != here:
                sb.pick = i
                break
    else:
        i = sb.pick
        while i > 0 and _first(sb.entries[i][0]) == here:        # (out of this letter ...)
            i -= 1
        if _first(sb.entries[i][0]) == here:                     # (already at the top: round to the last letter)
            i = n - 1
        first = _first(sb.entries[i][0])
        while i > 0 and _first(sb.entries[i - 1][0]) == first:   # (... to the start of the one before)
            i -= 1
        sb.pick = i
    sb._preview()


def handle(board, num, val):
    """Called by stepentry's cc before the rest. True when the picker took the message."""
    T = board.T
    sb = sampler_browser(T)
    if sb is None:
        ASK[0] = None
        return False
    if ASK[0]:                                                   # waiting for the answer: PUSH = yes, anything else = never mind
        if num in (WHEEL, PUSH, BACK, ERASE) and val:
            path, ASK[0] = ASK[0], None
            if num == PUSH:
                try:
                    trash(T, sb, path)
                except Exception as ex:                          # noqa: BLE001
                    print("picker: delete failed:", type(ex).__name__, ex, flush=True)
            return True
        return False
    if sb.stage != "files":
        return False
    if num == WHEEL and board.shift and val:
        step = val - 128 if val > 63 else val
        if step:
            letter(sb, 1 if step > 0 else -1)
        return True
    if num == ERASE and val and not board.shift:
        path = picked_file(sb)
        if path:
            ASK[0] = path
            try:
                T.say("%s: PUSH TO DELETE" % os.path.splitext(os.path.basename(path))[0].upper()[:20], 6)
            except Exception:                                    # noqa: BLE001
                pass
            return True
    return False
