"""The Brick's screen and buttons for Console (the real pygame; Console itself runs beside it)."""
import os, socket, sys, time
import numpy as np
import pygame

NATIVE, MOVE = "/tmp/console-native.rgb", "/tmp/console-move.bin"
sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

def send(status, num, val):
    sock.sendto(bytes((status, num, val)), ("127.0.0.1", 17901))

def press(cc):
    send(0xBF, cc, 127); send(0xBF, cc, 0)

def turn(cc, up):
    for _ in range(4):                       # Console takes 4 clicks as one step
        send(0xBF, cc, 1 if up else 127)

BUTTONS = {5: 3, 4: 51, 6: 86, 7: 50, 8: 40, 9: 43, 10: 41, 11: 42, 13: 85}   # A B X Y L1 R1 L2 R2 Start (R1 goes on through the instrument pages)
A, SELECT, MENU = 5, 14, 12
WHEEL, KNOB1 = 14, 71

def note(num):
    send(0x9F, num, 100)
    send(0x9F, num, 0)

cursor = {"step": 0, "pad": 0, "knob": 0}
shift = False

def page():
    try:
        return open("/tmp/console-wide").read()
    except OSError:
        return ""

def pad_note(p):
    return 68 + (p // 4) * 8 + p % 4          # pad 0-15 = the left 4 x 4 of the Move's pads

LOG = os.path.join(os.environ.get("CONSOLE_HOME", "/tmp"), "viewer.log")

def log(*what):                              # the last session's presses, for finding faults
    try:
        with open(LOG, "a") as f:
            print(*what, "page=" + page(), "shift=%d" % shift, cursor, file=f)
    except OSError:
        pass

def button(b, down):
    global shift
    if down:
        log("button", b)
    if b == SELECT:
        shift = down
        send(0xBF, 49, 127 if down else 0)
    elif down and b == A and page() == "seq" and not shift:
        note(16 + cursor["step"])             # the step under the cursor on / off
    elif down and b in BUTTONS:
        press(BUTTONS[b])

def wheel(forward, times=1):
    for _ in range(times):
        send(0xBF, WHEEL, 1 if forward else 127)      # one click = one step (only knobs 1-8 count 4 clicks)
        time.sleep(0.02)

def dpad(x, y):
    if x or y:
        log("dpad", x, y)
    where = "" if shift else page()
    if where == "seq":
        if x:
            cursor["step"] = (cursor["step"] + x) % 16
        if y:
            cursor["pad"] = max(0, min(15, cursor["pad"] + y))
            note(pad_note(cursor["pad"]))     # picks that drum (or note) and plays it
    elif where == "sound":                    # left / right picks one of the 8 settings, up / down changes it
        if x:
            cursor["knob"] = (cursor["knob"] + x) % 8
        if y:
            turn(KNOB1 + (cursor["knob"] + 4) % 8, y > 0)     # (the top row is knobs 5-8)
    elif where == "other":                    # the instrument picker (pictures side by side) and other menus
        if x or y:
            wheel(x > 0 if x else y < 0)
    elif where == "make":                     # the instruments: 4 across, 2 down
        if x:
            wheel(x > 0)
        if y:
            wheel(y < 0, 4)
    else:
        if y:
            wheel(y < 0)
        if x:
            turn(KNOB1, x > 0)

def overlay(screen, font):
    """On the sequencer: where the cursor is (16 boxes along the bottom)."""
    if page() == "sound":                     # a line under the picked setting
        k = cursor["knob"]
        pygame.draw.rect(screen, (255, 255, 255), (93 + (k % 4) * 145, 603 + (k // 4) * 134, 110, 7))
        return
    if page() != "seq":
        return
    c = cursor["step"]                        # a frame round that step on Console's own row of steps
    pygame.draw.rect(screen, (255, 255, 255), (int((8 + 19 * c) * 3.2) - 6, 96, 66, 140), 6)
    for i in range(16):
        r = pygame.Rect(8 + i * 56, 744, 48, 18)
        pygame.draw.rect(screen, (255, 255, 255) if i == cursor["step"] else (90, 90, 90), r, 0 if i == cursor["step"] else 2)
    screen.blit(font.render("PAD %d" % (cursor["pad"] + 1), False, (255, 255, 255)), (910, 744))

def picture():
    try:
        d = open(NATIVE, "rb").read()
        if d[:4] == b"CNAT" and len(d) == 8 + 320 * 240 * 3:
            return pygame.image.frombuffer(d[8:], (320, 240), "RGB"), (1024, 768)
    except OSError:
        pass
    try:
        d = np.frombuffer(open(MOVE, "rb").read(), np.uint8)
        if d.size == 1024:
            bits = np.unpackbits(d.reshape(8, 128)[:, None, :], axis=1, bitorder="little").reshape(64, 128)
            rgb = np.repeat((bits * 235)[:, :, None], 3, axis=2).astype(np.uint8)
            return pygame.image.frombuffer(rgb.tobytes(), (128, 64), "RGB"), (1024, 512)
    except OSError:
        pass
    return None

def main():
    try:
        os.remove(LOG)
    except OSError:
        pass
    pygame.display.init()
    pygame.joystick.init()
    screen = pygame.display.set_mode((1024, 768), pygame.FULLSCREEN)
    pads = [pygame.joystick.Joystick(i) for i in range(pygame.joystick.get_count())]
    pygame.font.init()
    font = pygame.font.Font(None, 28)
    end = time.time() + float(os.environ.get("BRICK_SECONDS", "1e9"))
    app = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    held, again = (0, 0), 0.0
    while time.time() < end:
        for e in pygame.event.get():
            if e.type == pygame.JOYBUTTONDOWN:
                if e.button == MENU:
                    return
                button(e.button, True)
            elif e.type == pygame.JOYBUTTONUP:
                button(e.button, False)
            elif e.type == pygame.JOYHATMOTION:
                held, again = e.value, time.time() + 0.35
                dpad(*held)
        if held != (0, 0) and time.time() > again:          # a held d-pad repeats
            again = time.time() + 0.09
            dpad(*held)
        p = picture()
        if p:
            img, size = p
            screen.fill((0, 0, 0))
            screen.blit(pygame.transform.scale(img, size), (0, (768 - size[1]) // 2))
            overlay(screen, font)
            pygame.display.flip()
        if app:
            try:
                os.kill(app, 0)
            except OSError:
                return
        pygame.time.wait(30)

if __name__ == "__main__":
    main()
