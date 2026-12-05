SNAP: sixteen drum pads on the drum voices of Mutable Instruments Peaks (Emilie Gillet, MIT; the code is in
`../../schwung/native/mutable/`). `glue_snap.cpp` runs a bass drum, snare, hi-hat or FM drum per pad and brings them
to the host's sample rate; it exports the C functions `drums.py`'s `Snap` class calls (the same as CYC's, named `snap_`).
Built into `libsnap.so` by `drums.py` where there is a compiler, and by the MPC bridge workflow for the Sample.
