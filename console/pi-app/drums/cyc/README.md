# CYC

Eight drum and tone engines from [BRIBELUGE](https://github.com/thisisbribery/deluge-bribes-v1) (thisisbribery's
firmware mod for the Synthstrom Deluge; GPL-3.0-or-later, `LICENSE-BRIBELUGE`), played as a Console drum machine:
Cyc Kik, Snr, Metal, Perc, Tone, Chord, Vtg Snr and the clap. They were written from general synthesis principles
and tuned by ear against the Model:Cycles and the Syntakt's SD VINTAGE and CP VINTAGE; no Elektron code or tables
are in them.

- `dsp/drum_synth/`: `cyc.cpp`, `cyc.h` and `sine_q31.h`, as they are in BRIBELUGE's `source/stumble-swing.patch`
  (the files that patch adds to `src/deluge/dsp/drum_synth/`), unchanged.
- `glue_cyc.cpp`: Console's side. 16 pads, two for each engine tuned apart (the open hat is choked by the closed
  one), the C functions `drums.py` calls and the starting settings. Built into `libcyc.so` (by `drums.py` where there
  is a compiler; for the MPC by the "Build MPC bridge" workflow).
