"""Playheads' time curves (as Fugue Machine has them): the shapes, and where a playhead is under two of them.

A curve bends time inside its cycle: at x (0..1) of the cycle the playhead is at value(shape, x) of it. Two curves
each push the playhead ahead or hold it back, and the two pushes add. Shapes: 0 off; 1..44 four families of eleven
strengths (fast-slow-fast, slow-fast-slow, fast then slow, slow then fast); then triangle, sine, elastic, bounce,
square, saw. Plain maths only: the engine and the screen both use this."""
import math
from functools import lru_cache

FAMILIES, STRENGTHS = 4, 11
SPECIALS = ["TRI", "SIN", "ELST", "BNC", "SQR", "SAW"]
OFF = 0
FIRST_SPECIAL = 1 + FAMILIES * STRENGTHS
COUNT = FIRST_SPECIAL + len(SPECIALS)
CYCLES = [0, 4, 8, 16, 32, 64]           # steps one bend lasts (0: the box's width; for echoes, all of them)
RES = 32                                 # how finely a curved step is timed: parts of a step


def value(shape, x):
    if shape <= 0:
        return x
    if shape < FIRST_SPECIAL:
        family, i = divmod(shape - 1, STRENGTHS)
        g = 1.25 + i * 0.32
        if family == 0:
            a, b = x ** (1 / g), (1 - x) ** (1 / g)
            return a / (a + b)
        if family == 1:
            a, b = x ** g, (1 - x) ** g
            return a / (a + b)
        if family == 2:
            return 1 - (1 - x) ** g
        return x ** g
    name = SPECIALS[min(shape, COUNT - 1) - FIRST_SPECIAL]
    if name == "TRI":
        return 1 - abs(2 * x - 1)
    if name == "SIN":
        return (1 - math.cos(2 * math.pi * x)) / 2
    if name == "ELST":
        return 0.0 if x <= 0 else 1.0 if x >= 1 else 2 ** (-7 * x) * math.sin((x * 10 - 0.75) * 2 * math.pi / 3) + 1
    if name == "BNC":
        n, d = 7.5625, 2.75
        for edge, mid, lift in ((1 / d, 0, 0), (2 / d, 1.5 / d, 0.75), (2.5 / d, 2.25 / d, 0.9375), (2, 2.625 / d, 0.984375)):
            if x < edge:
                return n * (x - mid) ** 2 + lift
    if name == "SQR":
        return 0.0 if x < 0.5 else 0.5
    return 1.0 if x >= 1 else (x * 3) % 1.0


def _bends(h, size):
    """((shape, cycle in steps), ...) of a playhead's two curves."""
    return tuple((h.get(c, 0), CYCLES[h.get(r, 0)] or size) for c, r in (("c1", "r1"), ("c2", "r2")) if h.get(c, 0))


def _u(bends, t):
    u = t
    for shape, n in bends:
        x = (t / n) % 1.0
        u += n * (value(shape, x) - x)
    return u


def head_k(h, t, size):
    """The step a playhead is on at time t (both counted in its own even steps)."""
    return math.floor(_u(_bends(h, size), t) + 1e-9)


@lru_cache(maxsize=8192)
def _in_step(bends, size, m):
    """((time, step), ...): the steps a curved playhead comes to between times m and m + 1."""
    out = []
    before = math.floor(_u(bends, m - 1.0 / RES) + 1e-9)
    for j in range(RES):
        t = m + j / RES
        k = math.floor(_u(bends, t) + 1e-9)
        if k != before and (size == 1 or (k - before) % size):     # (not the same step twice running)
            out.append((t, k))
        before = k
    return tuple(out)


def _period(bends):
    p = 1
    for _shape, n in bends:
        p = p * n // math.gcd(p, n)
    return p


def _starts(bends, size, period, m):
    q, m0 = divmod(m, period)
    found = [(t + q * period, k + q * period) for t, k in _in_step(bends, size, m0)]
    if m == 0 and (not found or found[0][0] > 0):
        found.insert(0, (0.0, math.floor(_u(bends, 0.0) + 1e-9)))
    return found


def crossings(h, ta, tb, size):
    """(time, step, how long until the next) for each step a playhead comes to with ta <= time < tb."""
    bends = _bends(h, size)
    if not bends:
        return [(k, k, 1.0) for k in range(max(0, math.ceil(ta - 1e-9)), math.ceil(tb - 1e-9))]
    period, out = _period(bends), []
    for m in range(max(0, math.floor(ta)), max(0, math.ceil(tb))):
        here = _starts(bends, size, period, m)
        for i, (t, k) in enumerate(here):
            if not ta - 1e-9 <= t < tb - 1e-9:
                continue
            if i + 1 < len(here):
                end = here[i + 1][0]
            else:
                end = t + 4.0
                for later in range(m + 1, m + 5):
                    nxt = _starts(bends, size, period, later)
                    if nxt:
                        end = min(end, nxt[0][0])
                        break
            out.append((t, k, max(1.0 / RES, end - t)))
    return out


def echo_time(h, late, span):
    """When an echo due `late` steps after its note comes, bent by the echo's curve."""
    shape = h.get("ec", 0)
    if not shape or not late:
        return late
    n = CYCLES[h.get("er", 0)] or span
    x = late / n
    whole = math.ceil(x - 1e-9) - 1
    return n * (whole + value(shape, x - whole))


def head_section(h, length):
    """(first step, steps) of a playhead's section, kept inside a pattern of `length` steps."""
    start = max(0, min(length - 1, h["start"]))
    return start, max(1, min(length, h["end"]) - start)


def head_step(h, k, length):
    """(the step a playhead is on after k steps of its own, whether it is going backwards)."""
    start, n = head_section(h, length)
    k += h.get("offset", 0)
    way = h["way"]
    if way == 0:
        return start + k % n, False
    if way == 1:
        return start + n - 1 - k % n, True
    j = (k + (n if way == 3 else 0)) % (2 * n)
    return (start + j, False) if j < n else (start + 2 * n - 1 - j, True)
