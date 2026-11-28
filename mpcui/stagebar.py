"""The stage bar: a 9-pixel strip along the top of every Console page drawn on the MPC.

    MAKE  MIX  TAPE                                   KNOB FX
    (the stage you're in, lit)              (the pads, when they aren't pads; or a message)

MAKE = the instruments (B1: their sound, sequencer, insert FX). MIX = the mixer and the send FX (B2). TAPE = the tape, the
song page (B3). Drawn last over the top 9 rows (pages start their content below them); the page's own one-line messages,
which used to sit there, are shown in the strip instead."""
import time

H = 9
STAGES = ("MAKE", "MIX", "TAPE")
PADS = {2: "KNOB FX", 3: "STEPS", 4: "STEP SETTINGS"}
ON, OFF, NOTE, BG = (242, 235, 221), (70, 92, 60), (150, 190, 120), (0, 0, 0)


def stage(T):
    fx = getattr(T, "fx_page", None)
    if fx in ("insert", "insert2"):
        return "MAKE"
    if fx:
        return "MIX"
    if getattr(T, "drum_page", False) or getattr(T, "seq_page", False) or getattr(T, "inst_page", False):
        return "MAKE"
    return "TAPE"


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
