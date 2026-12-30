"""Saves the part of a sample between its IN and OUT points over the file itself (the SAMPLE page's SAVE block).
Same kind of file (WAV stays WAV, AIFF stays AIFF), same channels and sample rate; 16 bit stays 16 bit, anything bigger
is written at 24 bit (a 32 bit float WAV stays float). With NORMALIZE on, the loudest point of the part is brought up to
nearly full first. Written beside the file and moved over it in one go, so a failure leaves the file as it was."""
import os
import shutil
import struct
import sys

import numpy as np


def _sampler():
    return sys.modules["sampler"]


def _wav(data):
    """(float32 interleaved, channels, rate, kind, bits) of a PCM / float WAV, or None. kind: "pcm" or "float"."""
    pos, fmt, raw = 12, None, None
    while pos + 8 <= len(data):
        tag, size = data[pos:pos + 4], struct.unpack("<I", data[pos + 4:pos + 8])[0]
        body = data[pos + 8:pos + 8 + size]
        if tag == b"fmt ":
            fmt = struct.unpack("<HHIIHH", body[:16])
            if fmt[0] == 0xFFFE and len(body) >= 26:
                fmt = (struct.unpack("<H", body[24:26])[0],) + fmt[1:]
        elif tag == b"data":
            raw = body
            break
        pos += 8 + size + (size & 1)
    if fmt is None or raw is None:
        return None
    tag, ch, rate, _br, _ba, bits = fmt
    ch = max(1, ch)
    if tag == 3 and bits == 32:
        x, kind = np.frombuffer(raw[:len(raw) // 4 * 4], "<f4").astype(np.float32), "float"
    elif tag == 1 and bits == 16:
        x, kind = np.frombuffer(raw[:len(raw) // 2 * 2], "<i2").astype(np.float32) / 32768, "pcm"
    elif tag == 1 and bits == 8:
        x, kind = (np.frombuffer(raw, np.uint8).astype(np.float32) - 128) / 128, "pcm"
    elif tag == 1 and bits == 24:
        b = np.frombuffer(raw[:len(raw) // 3 * 3], np.uint8).reshape(-1, 3).astype(np.int32)
        v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
        x, kind = np.where(v >= 1 << 23, v - (1 << 24), v).astype(np.float32) / (1 << 23), "pcm"
    elif tag == 1 and bits == 32:
        x, kind = np.frombuffer(raw[:len(raw) // 4 * 4], "<i4").astype(np.float32) / (1 << 31), "pcm"
    else:
        return None
    return x, ch, int(rate), kind, bits


def _aiff_bits(data):
    pos = 12
    while pos + 8 <= len(data):
        tag, size = data[pos:pos + 4], struct.unpack(">I", data[pos + 4:pos + 8])[0]
        if tag == b"COMM":
            return struct.unpack(">h", data[pos + 14:pos + 16])[0]
        pos += 8 + size + (size & 1)
    return 16


def _pcm_bytes(x, bits, big):
    """float -> integer samples of 16 or 24 bits, as bytes."""
    if bits == 16:
        v = np.clip(np.rint(x * 32767.0), -32768, 32767).astype("<i2" if not big else ">i2")
        return v.tobytes()
    v = np.clip(np.rint(x * 8388607.0), -8388608, 8388607).astype(np.int32) & 0xFFFFFF
    b = np.stack([(v >> 16) & 255, (v >> 8) & 255, v & 255], axis=1) if big else np.stack([v & 255, (v >> 8) & 255, (v >> 16) & 255], axis=1)
    return b.astype(np.uint8).tobytes()


def _wav_bytes(x, ch, rate, kind, bits):
    if kind == "float":
        tag, bits, body = 3, 32, x.astype("<f4").tobytes()
    else:
        bits = 16 if bits <= 16 else 24
        tag, body = 1, _pcm_bytes(x, bits, False)
    block = ch * bits // 8
    fmt = struct.pack("<HHIIHH", tag, ch, rate, rate * block, block, bits)
    data = b"fmt " + struct.pack("<I", len(fmt)) + fmt + b"data" + struct.pack("<I", len(body)) + body + (b"\0" if len(body) & 1 else b"")
    return b"RIFF" + struct.pack("<I", 4 + len(data)) + b"WAVE" + data


def _extended(rate):
    """The sample rate as the 80-bit float an AIFF file keeps it in."""
    rate = int(rate)
    exp = rate.bit_length() - 1
    return struct.pack(">HQ", 16383 + exp, rate << (63 - exp))


def _aiff_bytes(x, ch, rate, bits):
    bits = 16 if bits <= 16 else 24
    body = _pcm_bytes(x, bits, True)
    frames = len(x) // ch
    comm = struct.pack(">hIh", ch, frames, bits) + _extended(rate)
    ssnd = struct.pack(">II", 0, 0) + body
    data = b"COMM" + struct.pack(">I", len(comm)) + comm + b"SSND" + struct.pack(">I", len(ssnd)) + ssnd + (b"\0" if len(ssnd) & 1 else b"")
    return b"FORM" + struct.pack(">I", 4 + len(data)) + b"AIFF" + data


def save(path, start, end, normalize):
    """Writes the part of the file from start to end (seconds) over the file. Returns True, or False if it can't (not
    a file it can write back: other formats, compressed ones...)."""
    sampler = _sampler()
    with open(path, "rb") as fh:
        data = fh.read()
    if data[:4] == b"FORM" and data[8:12] == b"AIFF":
        got = sampler._aiff(data)
        if got is None:
            return False
        x, ch, rate = got
        rate, kind, bits, aiff = int(round(rate)), "pcm", _aiff_bits(data), True
    elif data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        got = _wav(data)
        if got is None:
            return False
        x, ch, rate, kind, bits = got
        aiff = False
    else:
        return False
    x = x[:len(x) // ch * ch].reshape(-1, ch)
    a = max(0, int(start * rate))
    b = min(len(x), int(end * rate)) if end is not None else len(x)
    part = x[a:b]
    if len(part) < 2:
        return False
    if normalize:
        peak = float(np.abs(part).max())
        if peak > 1e-4:
            part = part * (0.97 / peak)
    flat = np.ascontiguousarray(part, np.float32).reshape(-1)
    out = _aiff_bytes(flat, ch, rate, bits) if aiff else _wav_bytes(flat, ch, rate, kind, bits)
    tmp = path + ".trim.tmp"
    try:
        with open(tmp, "wb") as fh:
            fh.write(out)
        shutil.copymode(path, tmp)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return True
