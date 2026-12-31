"""The hint lines along the bottom. With a Launchpad plugged in they take turns: the Brick's buttons, then what the pads do."""
import time

EVERY = 8                                    # seconds each set stays
pads = False                                 # a Launchpad is plugged in (main.py keeps it)

SETTINGS = ("PADS: TOP ROWS PICK A SETTING   ARROWS: CHANGE IT", "SHIFT + UP / DOWN: OCTAVE   SHIFT + USER: UNDO")
SOUND = ("PADS: THE TOP ROWS ARE THESE SETTINGS   ARROWS: CHANGE IT", "X / Y: NEXT ROW / ROW BEFORE   SHIFT + UP / DOWN: OCTAVE   SHIFT + USER: UNDO")
STEPS = ("PADS: TAP STEP ON / OFF   HOLD: HEAR IT   HOLD + ARROWS: VEL / CHANCE",
         "FAINT: ANOTHER NOTE   SHIFT + LEFT / RIGHT: LANE   SHIFT + SESSION: MENU",
         "SHIFT + UP / DOWN: OCTAVE   SHIFT + USER: UNDO")
MENU = ("PADS: ANY PAD CHOOSES", "SHIFT + SESSION: THE NEXT ONE")
HEADS = ("PADS: 1-4 PICK   5-8 ON / OFF   HOLD ONE + LOW + HIGH NOTE: ITS NOTES",
         "SHIFT: STEPS   TWO HELD: ITS FIRST AND LAST")
LINE = ("PADS: TAP THE LINE TO GO ON FROM THERE", "RECORD: ADDING NOTES ON / OFF")


def up():
    """It is the Launchpad's turn."""
    return pads and bool(int(time.monotonic() / EVERY) % 2)


def pick(brick, launchpad):
    """Whichever of the two is up now."""
    return launchpad if up() else brick
