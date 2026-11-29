"""MAKE's home: the 8 instruments as green blocks (it replaces the INSTRUMENTS list; the controls are the same:
the wheel picks, a push opens, the pads mute, Shift + push changes / removes).

    top row 1-4, bottom row 5-8 (reading order)
    each block: its number and name in the label band, the lighter fill = its volume (the MIXER's), a small white square
    while it plays, MUTE (and darker) when muted, its sequencer (STEP / ENDLESS) at the foot; the picked one: a white frame.
    An empty slot: a dim outline."""
import colour

G = colour.GREENS
BODY = [G[5], G[4], G[5], G[4], G[4], G[5], G[4], G[5]]          # two greens, alternating like a checkerboard
WHITE = (255, 255, 255)


def draw(T, nat):
    import endless
    c = nat.canvas
    e, ip = T.engine, T.instp
    names = {}
    try:
        import instpage
        names = {m: title for m, title in instpage.machines()}
    except Exception:                                                  # noqa: BLE001
        pass
    c.clear((0, 0, 0))
    c.ox = 0
    OX, W = nat.OX, nat.W
    bw, gap, h = 60, 8, 100
    x0 = OX + (W - 2 * OX - (4 * bw + 3 * gap)) // 2
    for i in range(8):
        r, k = (0, i) if i < 4 else (1, i - 4)                         # 1-4 on top, 5-8 below (reading order)
        x, y = x0 + k * (bw + gap), (16 if r == 0 else 126)
        mid = e.slots[i]
        if not mid:
            c.frame(x, y, bw, h, G[1])
            c.text_px(x + 5, y + 13, str(i + 1), G[2], 8, 0)
            c.text_px(x + 5, y + 56, "EMPTY", G[2], 8, 0)
        else:
            muted = i in e.slot_mutes
            body = colour.mix(BODY[i], (0, 0, 0), 0.55) if muted else BODY[i]
            c.rect(x, y, bw, h, body)
            c.rect(x, y, bw, 18, colour.band(body))
            name = str(names.get(mid, mid) or "-").upper()
            label = "%d %s" % (i + 1, name)
            while len(label) > 3 and nat.sp_width(c, label) > bw - 8:
                label = label[:-1]
            c.text_px(x + 5, y + 13, label, WHITE, 8, 0)
            try:
                lvl = max(0.0, min(1.0, e.inst_levels[i]))                # (the MIXER: 0 .. 1)
            except Exception:                                          # noqa: BLE001
                lvl = 0.5
            fh = int((h - 18) * lvl)
            if fh:
                c.rect(x, y + h - fh, bw, fh, colour.light(body))
            seq = e.seqs.get(mid)
            c.text_px(x + 5, y + h - 6, "ENDLESS" if (seq is not None and endless.active(seq)) else "STEP", WHITE, 8, 0)
            if muted:
                c.text_px(x + 5, y + 36, "MUTE", WHITE, 8, 0)
            elif e.playing:
                c.rect(x + bw - 11, y + 24, 6, 6, WHITE)
        if i == ip.row:
            c.frame(x - 2, y - 2, bw + 4, h + 4, WHITE)
            c.frame(x - 3, y - 3, bw + 6, h + 6, WHITE)
    c.styled = True                                                    # (the brown / yellow side bars)
