#!/usr/bin/env python3
"""Push 3 day-one test, run on the Raspberry Pi with the Push 3 plugged in over USB.

It checks, one step at a time, the things Console would need from a Push 3:
  usb      the Push shows up (VID 2982, PID 1969) and its interfaces can be listed
  display  a test picture on the 960x160 screen (colour bars; tries both pixel orders on request)
  midi     MIDI ports, device reply, User Mode, pad lights, pad / button / encoder messages
  tone     a test tone to the Push's headphone jack and speakers (left, right, then both)
  record   record from the Push's audio input (guitar on input 1) and report the levels

At the end it prints a PASS / FAIL / SKIP table and saves a report to ~/push3-test-report.txt
so you can paste it back.

Setup on the Pi (once):
    sudo apt install -y python3-usb python3-mido python3-rtmidi python3-pil alsa-utils
    echo 'SUBSYSTEM=="usb", ATTR{idVendor}=="2982", MODE="0666"' | sudo tee /etc/udev/rules.d/99-push3.rules
    sudo udevadm control --reload-rules && sudo udevadm trigger     # then unplug and replug the Push

Run:
    python3 push3-day-one-test.py            # all steps, one after another, asking before each
    python3 push3-day-one-test.py display --order rgb
    python3 push3-day-one-test.py record --instrument

Safety (from the Push 3 notes): this script claims ONLY the display interface (0), never writes to the
vendor "xPort" interface (6), and does no firmware operations. Don't press the leftmost button above the
screen while testing: it switches the Push to standalone mode. Turn the headphone volume down first.
"""
import argparse
import array
import math
import os
import re
import struct
import subprocess
import sys
import tempfile
import time
import wave

VID, PID = 0x2982, 0x1969
W, H = 960, 160
ROW_BYTES = 2048                        # 1024 pixels per row: 960 visible + 64 padding
FRAME_HEADER = bytes.fromhex("FFCCAA88") + bytes(12)
XOR = bytes((0xE7, 0xF3, 0xE7, 0xFF))
CHUNK = 16384
EP_OUT = 0x01
SYSEX_HEAD = [0x00, 0x21, 0x1D, 0x01, 0x01]      # Ableton, Push 3 family

RESULTS = []                            # (step, status, note)
LOG = []                                # extra text for the report


def note(step, status, text=""):
    RESULTS.append((step, status, text))
    print(f"  [{status}] {step}: {text}")


def run(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as e:
        class R:
            returncode, stdout, stderr = 1, "", str(e)
        return R()


def ask(text):
    try:
        return input(text).strip().lower()
    except EOFError:
        return ""


# ------------------------------------------------------------------ usb

def step_usb():
    print("\n== USB ==")
    r = run(["lsusb", "-d", "2982:"])
    LOG.append("lsusb -d 2982:\n" + (r.stdout or r.stderr))
    if r.stdout.strip():
        print("  " + r.stdout.strip().replace("\n", "\n  "))
    try:
        import usb.core
    except ImportError:
        note("usb", "PASS" if "1969" in r.stdout else "FAIL",
             "pyusb not installed (sudo apt install python3-usb); " +
             ("lsusb sees the Push 3" if "1969" in r.stdout else "lsusb does not see a Push 3"))
        return
    dev = usb.core.find(idVendor=VID, idProduct=PID)
    if dev is None:
        other = usb.core.find(idVendor=VID)
        note("usb", "FAIL", "no Push 3 (2982:1969)" + (f"; found 2982:{other.idProduct:04x} instead" if other else
                                                         "; check the cable, the Push's power and that it is in controller mode"))
        return
    try:
        cfg = dev.get_active_configuration()
        lines = []
        for intf in cfg:
            eps = ", ".join(f"0x{e.bEndpointAddress:02x}" for e in intf)
            lines.append(f"interface {intf.bInterfaceNumber} alt {intf.bAlternateSetting} class 0x{intf.bInterfaceClass:02x} endpoints: {eps}")
        print("  " + "\n  ".join(lines))
        LOG.append("interfaces:\n" + "\n".join(lines))
        count = len({i.bInterfaceNumber for i in cfg})
        note("usb", "PASS", f"Push 3 found, {count} interfaces (the notes say 7)")
    except usb.core.USBError as e:
        note("usb", "FAIL", f"found the Push but could not read it: {e} (udev rule? see the setup lines at the top)")


# ------------------------------------------------------------------ display

def render_rgb():
    """RGB bytes for the test picture: five colour bars, corner marks, a ramp, and labels when PIL exists."""
    bars = [("RED", (255, 0, 0)), ("GREEN", (0, 255, 0)), ("BLUE", (0, 0, 255)),
            ("WHITE", (255, 255, 255)), ("GREY", (110, 110, 110))]
    bw = W // len(bars)
    rows = []
    for y in range(H):
        row = bytearray()
        for x in range(W):
            if y >= H - 20:                                   # grey ramp along the bottom
                v = x * 255 // (W - 1)
                row += bytes((v, v, v))
            else:
                row += bytes(bars[min(x // bw, len(bars) - 1)][1])
        rows.append(bytes(row))
    data = bytearray(b"".join(rows))
    for (x0, y0) in ((0, 0), (W - 24, H - 44)):               # top-left marker and a bottom-right one
        for y in range(y0, y0 + 24):
            for x in range(x0, x0 + 24):
                i = (y * W + x) * 3
                data[i:i + 3] = b"\x00\x00\x00" if (x0 == 0) else b"\xff\x00\xff"
    try:
        from PIL import Image, ImageDraw
        img = Image.frombytes("RGB", (W, H), bytes(data))
        d = ImageDraw.Draw(img)
        for i, (name, _) in enumerate(bars):
            d.text((i * bw + 70, 60), name, fill=(0, 0, 0) if name in ("WHITE", "GREEN") else (255, 255, 255))
        d.text((40, 6), "TOP LEFT", fill=(255, 255, 255))
        d.text((W - 150, 100), "BOTTOM RIGHT", fill=(255, 255, 255))
        data = bytearray(img.tobytes())
    except ImportError:
        pass
    return bytes(data)


def pack_frame(rgb, order):
    out = bytearray()
    pad = bytes(ROW_BYTES - W * 2)
    for y in range(H):
        row = bytearray()
        for x in range(W):
            i = (y * W + x) * 3
            r, g, b = rgb[i], rgb[i + 1], rgb[i + 2]
            v = (((b >> 3) << 11) | ((g >> 2) << 5) | (r >> 3)) if order == "bgr" else \
                (((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3))
            row += struct.pack("<H", v)
        out += row + pad
    n = len(out)
    mask = XOR * (n // 4)
    return (int.from_bytes(out, "big") ^ int.from_bytes(mask, "big")).to_bytes(n, "big")


def step_display(order, seconds):
    print(f"\n== DISPLAY (pixel order: {order}) ==")
    try:
        import usb.core
        import usb.util
    except ImportError:
        note("display", "FAIL", "pyusb is not installed (sudo apt install python3-usb)")
        return
    dev = usb.core.find(idVendor=VID, idProduct=PID)
    if dev is None:
        note("display", "FAIL", "no Push 3 found")
        return
    frame = pack_frame(render_rgb(), order)
    assert len(frame) == H * ROW_BYTES
    try:
        try:
            dev.get_active_configuration()
        except usb.core.USBError:
            dev.set_configuration()
        # only interface 0 (display), never the MIDI or audio ones
        try:
            if dev.is_kernel_driver_active(0):
                dev.detach_kernel_driver(0)
        except (NotImplementedError, usb.core.USBError):
            pass
        usb.util.claim_interface(dev, 0)
    except usb.core.USBError as e:
        hint = "permission: add the udev rule from the top of this file and replug" if getattr(e, "errno", 0) == 13 else \
               "something else holds the display (Ableton Live, or another copy of this script)"
        note("display", "FAIL", f"could not claim the display interface: {e} ({hint})")
        return
    print(f"  Sending the test picture at about 30 fps for {seconds} seconds. Look at the Push's screen.")
    frames = 0
    t_end = time.time() + seconds
    try:
        while time.time() < t_end:
            t0 = time.perf_counter()
            dev.write(EP_OUT, FRAME_HEADER, timeout=1000)
            for i in range(0, len(frame), CHUNK):
                dev.write(EP_OUT, frame[i:i + CHUNK], timeout=1000)
            frames += 1
            left = 1 / 30 - (time.perf_counter() - t0)
            if left > 0:
                time.sleep(left)
    except usb.core.USBError as e:
        note("display", "FAIL", f"write failed after {frames} frames: {e}")
        return
    finally:
        try:
            usb.util.release_interface(dev, 0)
        except usb.core.USBError:
            pass
        usb.util.dispose_resources(dev)
    print(f"  Sent {frames} frames ({frames / seconds:.0f} fps).")
    a = ask("  Did you see the bars in order RED GREEN BLUE WHITE GREY with the right colours? [y = yes / c = shape ok but colours wrong / n = nothing or garbage] ")
    if a.startswith("y"):
        note("display", "PASS", f"picture correct with pixel order '{order}', {frames / seconds:.0f} fps")
    elif a.startswith("c"):
        other = "rgb" if order == "bgr" else "bgr"
        note("display", "FAIL", f"colours wrong with '{order}'; run: display --order {other}")
    else:
        note("display", "FAIL", "no usable picture (is the screen showing its own idle picture, or is Live running?)")


# ------------------------------------------------------------------ midi

def open_midi():
    import mido
    ins, outs = mido.get_input_names(), mido.get_output_names()
    print("  MIDI inputs: " + (", ".join(ins) or "none"))
    print("  MIDI outputs: " + (", ".join(outs) or "none"))
    LOG.append("MIDI in: " + str(ins) + "\nMIDI out: " + str(outs))
    pin = next((n for n in ins if "Push 3" in n and "User" in n), None) or next((n for n in ins if "Push 3" in n), None)
    pout = next((n for n in outs if "Push 3" in n and "User" in n), None) or next((n for n in outs if "Push 3" in n), None)
    if not pin or not pout:
        return None, None, None
    return mido, mido.open_input(pin), mido.open_output(pout)


def sysex(mido, out, cmd):
    out.send(mido.Message("sysex", data=SYSEX_HEAD + cmd))


def step_midi(seconds):
    print("\n== MIDI ==")
    try:
        mido, mi, mo = open_midi()
    except ImportError:
        note("midi", "FAIL", "mido / python-rtmidi not installed (sudo apt install python3-mido python3-rtmidi)")
        return
    except Exception as e:
        note("midi", "FAIL", f"could not open MIDI: {e}")
        return
    if mi is None:
        note("midi", "FAIL", "no Push 3 MIDI ports (close Ableton Live; check the cable)")
        return
    try:
        mo.send(mido.Message("sysex", data=[0x7E, 0x7F, 0x06, 0x01]))     # universal device inquiry
        reply = None
        t_end = time.time() + 1.5
        while time.time() < t_end and reply is None:
            for m in mi.iter_pending():
                if m.type == "sysex" and len(m.data) > 4 and m.data[0] == 0x7E and m.data[2] == 0x06 and m.data[3] == 0x02:
                    reply = m
            time.sleep(0.01)
        print("  Device reply: " + (" ".join(f"{b:02X}" for b in reply.data) if reply else "none (not fatal)"))
        sysex(mido, mo, [0x0A, 0x01])                                     # User Mode on
        time.sleep(0.15)
        for i in range(8):                                                # first row, spread of colours
            mo.send(mido.Message("note_on", note=36 + i, velocity=1 + i * 15, channel=0))
        print(f"  User Mode on, bottom row of pads lit. For {seconds} seconds: press pads, turn encoders, press a few buttons")
        print("  (not the leftmost button above the screen).")
        pads, ccs, other, lines = set(), {}, 0, 0
        t_end = time.time() + seconds
        while time.time() < t_end:
            for m in mi.iter_pending():
                if m.type in ("note_on", "note_off") and 36 <= m.note <= 99:
                    pads.add(m.note)
                    if m.type == "note_on" and lines < 60:
                        i = m.note - 36
                        print(f"    pad row {i // 8 + 1} col {i % 8 + 1} (note {m.note}) vel {m.velocity}")
                        lines += 1
                elif m.type == "control_change":
                    ccs[m.control] = ccs.get(m.control, 0) + 1
                else:
                    other += 1
            time.sleep(0.002)
        for n in range(36, 100):
            mo.send(mido.Message("note_on", note=n, velocity=0, channel=0))
        sysex(mido, mo, [0x0A, 0x00])                                     # User Mode off
        print(f"  Distinct pads pressed: {len(pads)}; controllers that sent anything: {sorted(ccs)}; other messages: {other}")
        LOG.append(f"midi: pads {sorted(pads)} ccs {ccs}")
        if pads and ccs:
            note("midi", "PASS", f"{len(pads)} pads and {len(ccs)} controllers (buttons/encoders) heard")
        elif pads or ccs:
            note("midi", "FAIL", f"only partly working: pads {len(pads)}, controllers {len(ccs)}")
        else:
            note("midi", "FAIL", "no messages heard (did you press anything? are these the User ports?)")
        lit = ask("  Did the bottom row of pads light in different colours? [y/n] ")
        note("pad lights", "PASS" if lit.startswith("y") else "FAIL", "bottom row lit in User Mode" if lit.startswith("y") else "no lights")
    finally:
        mi.close()
        mo.close()


# ------------------------------------------------------------------ audio

def alsa_push():
    """(playback device, capture device) as ALSA plughw strings, or None for each."""
    pat = re.compile(r"^card (\d+): .*?\bPush\b.*?, device (\d+):", re.I)
    found = {}
    for kind, cmd in (("play", ["aplay", "-l"]), ("rec", ["arecord", "-l"])):
        r = run(cmd)
        LOG.append(" ".join(cmd) + ":\n" + (r.stdout or r.stderr))
        for line in r.stdout.splitlines():
            m = pat.match(line)
            if m and kind not in found:
                found[kind] = f"plughw:{m.group(1)},{m.group(2)}"
    return found.get("play"), found.get("rec")


def send_audio_config(cmds):
    """Optional Push audio settings over SysEx (command 0x37, 13 bytes of zero padding)."""
    mido, mi, mo = open_midi()
    if mo is None:
        print("  (could not open the Push's MIDI ports to send the audio settings)")
        return
    try:
        for c in cmds:
            sysex(mido, mo, [0x37] + c + [0] * 13)
            time.sleep(0.05)
    finally:
        mi.close()
        mo.close()


def make_tone(path, rate=48000):
    w = wave.open(path, "wb")
    w.setnchannels(2)
    w.setsampwidth(2)
    w.setframerate(rate)
    amp = 0.15 * 32767
    for seg in ("L", "R", "B"):
        n = rate
        frames = array.array("h")
        for i in range(n):
            fade = min(1.0, i / (0.05 * rate), (n - i) / (0.05 * rate))
            v = int(amp * fade * math.sin(2 * math.pi * 440 * i / rate))
            frames.append(v if seg in "LB" else 0)
            frames.append(v if seg in "RB" else 0)
        w.writeframes(frames.tobytes())
    w.close()


def step_tone(device, route):
    print("\n== TONE ==")
    play, _ = alsa_push()
    device = device or play
    if not device:
        note("tone", "FAIL", "no Push audio output found (see 'aplay -l' in the report)")
        return
    print(f"  Using {device}. Turn the Push's volume down, put on headphones, then it plays 1 s left, 1 s right, 1 s both.")
    if route:
        try:
            send_audio_config([[0x11, 0]])                                # headphones 1/2 and speakers 1/2
            print("  Sent the output routing (headphones 1-2, speakers 1-2).")
        except Exception as e:
            print(f"  (routing not sent: {e})")
    ask("  Press Enter to play... ")
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "tone.wav")
        make_tone(p)
        r = run(["aplay", "-q", "-D", device, p])
    if r.returncode != 0:
        note("tone", "FAIL", f"aplay failed: {r.stderr.strip()[:200]}")
        return
    a = ask("  Heard left, then right, then both in the headphones? [y = yes / s = only from speakers / n = nothing] ")
    if a.startswith("y"):
        note("tone", "PASS", f"headphone output works through {device}")
    elif a.startswith("s"):
        note("tone", "FAIL", "plays, but not through the headphone jack; try again with --route")
    else:
        note("tone", "FAIL", "played without error but nothing heard (check the Push's volume knob)")


def level_db(x):
    return 20 * math.log10(x / 32768) if x > 0 else -120.0


def step_record(device, instrument, gain, seconds):
    print("\n== RECORD (guitar input) ==")
    _, rec = alsa_push()
    device = device or rec
    if not device:
        note("record", "FAIL", "no Push audio input found (see 'arecord -l' in the report)")
        return
    if instrument:
        try:
            send_audio_config([[0x1A, 1], [0x02, (20 - gain) * 2]])      # input 1: instrument level, gain in dB
            print(f"  Sent: input 1 = instrument level, preamp gain {gain} dB.")
        except Exception as e:
            print(f"  (preamp settings not sent: {e})")
    print(f"  Plug the guitar into input 1, then it records {seconds} s from {device}. Strum steadily.")
    ask("  Press Enter to start... ")
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "rec.wav")
        r = run(["arecord", "-q", "-D", device, "-f", "S16_LE", "-r", "48000", "-c", "2", "-d", str(seconds), p])
        if r.returncode != 0:
            note("record", "FAIL", f"arecord failed: {r.stderr.strip()[:200]}")
            return
        w = wave.open(p, "rb")
        ch = w.getnchannels()
        data = array.array("h")
        data.frombytes(w.readframes(w.getnframes()))
        w.close()
    peaks = []
    for c in range(ch):
        s = data[c::ch]
        peak = max((abs(v) for v in s), default=0)
        rms = math.sqrt(sum(v * v for v in s) / max(1, len(s)))
        peaks.append(peak)
        print(f"  channel {c + 1}: peak {level_db(peak):6.1f} dBFS, rms {level_db(rms):6.1f} dBFS")
    best = max(peaks) if peaks else 0
    LOG.append("record peaks dBFS: " + ", ".join(f"{level_db(p):.1f}" for p in peaks))
    if level_db(best) > -40:
        note("record", "PASS", f"signal heard, loudest peak {level_db(best):.1f} dBFS")
    else:
        note("record", "FAIL", f"only silence/noise (peak {level_db(best):.1f} dBFS); try --instrument, a hotter --gain, or check the cable")


# ------------------------------------------------------------------ report

def report():
    print("\n== SUMMARY ==")
    for step, status, text in RESULTS:
        print(f"  {status:5} {step}: {text}")
    path = os.path.expanduser("~/push3-test-report.txt")
    try:
        with open(path, "w") as f:
            f.write(f"Push 3 day-one test, {time.strftime('%Y-%m-%d %H:%M')}\n")
            f.write(f"{run(['uname', '-a']).stdout}python {sys.version.split()[0]}\n\n")
            for step, status, text in RESULTS:
                f.write(f"{status:5} {step}: {text}\n")
            f.write("\n" + "\n\n".join(LOG) + "\n")
        print(f"\nSaved {path}. Paste it back and I'll read it.")
    except OSError as e:
        print(f"(could not save the report: {e})")


def main():
    ap = argparse.ArgumentParser(description="Push 3 day-one test")
    ap.add_argument("step", nargs="?", default="all", choices=["all", "usb", "display", "midi", "tone", "record"])
    ap.add_argument("--order", choices=["bgr", "rgb"], default="bgr", help="display pixel order (bgr was confirmed on hardware by other projects)")
    ap.add_argument("--seconds", type=int, default=10, help="how long the display / MIDI steps run")
    ap.add_argument("--device", help="ALSA device for tone / record, e.g. plughw:2,0 (default: the Push)")
    ap.add_argument("--route", action="store_true", help="send the headphone/speaker routing SysEx before the tone")
    ap.add_argument("--instrument", action="store_true", help="set input 1 to instrument level before recording")
    ap.add_argument("--gain", type=int, default=10, help="preamp gain in dB for --instrument (0 to 20)")
    a = ap.parse_args()
    steps = ["usb", "display", "midi", "tone", "record"] if a.step == "all" else [a.step]
    for s in steps:
        if a.step == "all":
            c = ask(f"\nRun the {s} step? [Enter = yes, s = skip, q = quit] ")
            if c.startswith("q"):
                break
            if c.startswith("s"):
                note(s, "SKIP", "skipped")
                continue
        if s == "usb":
            step_usb()
        elif s == "display":
            step_display(a.order, a.seconds)
        elif s == "midi":
            step_midi(a.seconds)
        elif s == "tone":
            step_tone(a.device, a.route)
        elif s == "record":
            step_record(a.device, a.instrument, max(0, min(20, a.gain)), 5)
    report()


if __name__ == "__main__":
    main()
