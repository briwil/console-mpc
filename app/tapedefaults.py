"""A new song's tape on the MPC: every track stereo, its input the instrument with the same number in stereo (track 3 =
instrument 3's L and R), so recording an instrument needs no setting up. Still changeable on the tape page as before.
Songs saved before keep the inputs they were saved with."""
import os


def install(audio):
    T, SLOT_CH, KIT = audio.TRACKS, audio.SLOT_CH, audio.DRUM_KIT

    def default_inputs():
        return [[t * SLOT_CH + KIT, t * SLOT_CH + KIT + 1] for t in range(T)]

    audio.default_inputs = default_inputs
    E = audio.Engine
    o_load, o_reset = E.load, E._reset
    np, RIGHT = audio.np, audio.RIGHT

    def right_sides(self):
        """Every stereo track needs its right side (silent, costing no memory until it's recorded on): without it the first save
        of a new song stopped Console (a stereo track with no right channel)."""
        for t in self.stereo:
            if self.tracks[t + RIGHT] is None:
                self.tracks[t + RIGHT] = np.zeros(self.frames, np.float32)

    def load(self):
        new = not os.path.exists(os.path.join(self.project_dir, "project.json"))
        o_load(self)
        if new:
            self.stereo = set(range(T))
            self.inputs = default_inputs()
            right_sides(self)

    def _reset(self):
        o_reset(self)
        self.stereo = set(range(T))
        self.inputs = default_inputs()
        right_sides(self)

    E.load, E._reset = load, _reset
