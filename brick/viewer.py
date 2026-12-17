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

BUTTONS = {5: 3, 4: 51, 6: 86, 7: 50, 8: 43, 9: 40, 10: 41, 11: 42, 13: 85}   # A B X Y L1 R1 L2 R2 Start
SELECT, MENU = 14, 12
WHEEL, KNOB1 = 14, 71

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
    pygame.display.init()
    pygame.joystick.init()
    screen = pygame.display.set_mode((1024, 768), pygame.FULLSCREEN)
    pads = [pygame.joystick.Joystick(i) for i in range(pygame.joystick.get_count())]
    end = time.time() + float(os.environ.get("BRICK_SECONDS", "1e9"))
    app = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    while time.time() < end:
        for e in pygame.event.get():
            if e.type == pygame.JOYBUTTONDOWN:
                if e.button == MENU:
                    return
                if e.button == SELECT:
                    send(0xBF, 49, 127)
                elif e.button in BUTTONS:
                    press(BUTTONS[e.button])
            elif e.type == pygame.JOYBUTTONUP and e.button == SELECT:
                send(0xBF, 49, 0)
            elif e.type == pygame.JOYHATMOTION:
                x, y = e.value
                if y:
                    turn(WHEEL, y < 0)
                if x:
                    turn(KNOB1, x > 0)
        p = picture()
        if p:
            img, size = p
            screen.fill((0, 0, 0))
            screen.blit(pygame.transform.scale(img, size), (0, (768 - size[1]) // 2))
            pygame.display.flip()
        if app:
            try:
                os.kill(app, 0)
            except OSError:
                return
        pygame.time.wait(30)

main()
