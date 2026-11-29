"""The stage bar: a 9-pixel strip along the top of every Console page drawn on the MPC.

    MAKE  MIX  TAPE   * REC 3  12.3  LOOP             KNOB FX
    (the stage, lit)  (the tape: recording onto, bar.beat, loop on)   (the pads, when they aren't pads; or a message)

MAKE = the instruments (B1: their sound, sequencer, insert FX). MIX = the mixer and the send FX (B2). TAPE = the tape, the
song page (B3). Drawn last over the top 9 rows (pages start their content below them); the page's own one-line messages,
which used to sit there, are shown in the strip instead."""
import time

H = 9
STAGES = ("MAKE", "MIX", "TAPE")
PADS = {2: "KNOB FX", 3: "STEPS", 4: "STEP SETTINGS"}
ON, OFF, NOTE, BG, REC = (242, 235, 221), (70, 92, 60), (150, 190, 120), (0, 0, 0), (230, 50, 40)


def stage(T):
    fx = getattr(T, "fx_page", None)
    if fx in ("insert", "insert2"):
        return "MAKE"
    if fx:
        return "MIX"
    if (getattr(T, "drum_page", False) or getattr(T, "seq_page", False) or getattr(T, "inst_page", False)
            or getattr(T, "song_page", False)):
        return "MAKE"                                           # (B1's pages: the song page comes after punch FX)
    return "TAPE"


def tape_text(e):
    """bar.beat of the tape's playhead (the time signature's beat), e.g. 12.3."""
    fpb = e.frames_per_beat()
    q = e.pos / fpb if fpb else 0.0                              # quarter notes
    bar_q = e.bar_beats()
    unit = 4.0 / max(1, e.time_sig[1])
    bar = int(q // bar_q) + 1
    beat = int((q % bar_q) // unit) + 1
    return "%d.%d" % (bar, beat)


def draw(canvas, T, W, OX, accent):
    import soundpage as sp
    if T is None:
        return
    canvas.ox = 0
    x0, x1 = (OX + 4, W - OX - 4) if getattr(canvas, "styled", False) else (6, W - 6)
    canvas.rect(x0 - 4, 0, x1 - x0 + 8, H, BG)
    now = stage(T)
    x = x0
    font = canvas.pxfont(8)
    for s in STAGES:
        canvas.text_px(x, 7, s, ON if s == now else OFF, 8, 0)
        x += sp.text_width(font, s, 0) + 10
    try:
        import transition
        st, row = transition.where(T)
        page = transition.PAGES[st][row]
        if page != st:                                           # the page's name (B1 / B2 / B3's round), e.g. PUNCH FX
            canvas.text_px(x, 7, page, ON, 8, 0)
            x += sp.text_width(font, page, 0) + 10
    except Exception:                                            # noqa: BLE001
        pass
    e = getattr(T, "engine", None)
    if e is not None:
        try:
            x += 4
            if getattr(T, "recording", False):
                canvas.rect(x, 2, 5, 5, REC)
                x += 8
                tracks = ",".join(str(t + 1) for t in e.record_tracks())
                word = "REC " + tracks if tracks else "REC"
                canvas.text_px(x, 7, word, REC, 8, 0)
                x += sp.text_width(font, word, 0) + 8
            pos = tape_text(e)
            canvas.text_px(x, 7, pos, ON if getattr(T, "playing", False) or getattr(e, "playing", False) else NOTE, 8, 0)
            x += sp.text_width(font, pos, 0) + 8
            if getattr(e, "loop_on", False):
                canvas.text_px(x, 7, "LOOP", NOTE, 8, 0)
                x += sp.text_width(font, "LOOP", 0) + 8
        except Exception:                                        # noqa: BLE001
            pass
    right = ""
    colour = NOTE
    msg = getattr(T, "message", None)
    if msg and time.monotonic() < getattr(T, "message_until", 0):
        right, colour = str(msg), accent
    else:
        right = PADS.get(getattr(T, "pad_mode_now", 1), "")
    if right:
        room = x1 - x - 8
        while right and sp.text_width(font, right, 0) > room:
            right = right[:-1]
        canvas.text_px(x1 - sp.text_width(font, right, 0), 7, right, colour, 8, 0)
