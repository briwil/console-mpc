/* CYC for Console: 16 pads playing the Cyc drum engines from the Deluge firmware mod BRIBELUGE (thisisbribery,
 * GPL-3.0-or-later; dsp/drum_synth/, see README.md): Cyc Kik, Snr, Metal, Perc, Tone, Chord, Vtg Snr and the clap,
 * two pads for each, tuned apart. Each pad is one voice (a new hit restarts it), the open hat is choked by the
 * closed one.
 *
 * drums.py calls these through ctypes, as it does the 606, 808 and Machinedrum (one engine per library file; it
 * loads a second copy for the engine you play by hand):
 *   sw_init(rate)                 -> 16 (the voices)
 *   cyc_set(pad, what, value)     what 0-3: the four macro knobs 0..127; 4: decay; 5: drive; 6: punch (0 / 1);
 *                                 7: tune (64 = the pad's note, 0.375 semitone a step); 8: level
 *   sw_trigger(pad, velocity)
 *   sw_render(out, frames)        out: frames x 16 floats, each pad on its own
 *   cyc_name(pad), cyc_short(pad), cyc_label(pad, macro), cyc_default(pad, what): what the screens show
 */
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>

#include "dsp/drum_synth/cyc.cpp"

namespace {
using deluge::dsp::drum_synth::cyc::Kind;
using deluge::dsp::drum_synth::cyc::Settings;
using deluge::dsp::drum_synth::cyc::Voice;

const int PADS = 16;
const int OPEN = 4, HAT = 3;                  // the open hat is choked by the closed one
const float NOTE_HZ = 261.6256f;              // C4: the note the engines were tuned at
const float RATE_DEFAULT = 44100.f;

struct PadSpec {
    Kind kind;
    const char *name, *shortName;
    int macro[4];                             // the starting knobs (the Deluge mod's, per engine)
    int decay, drive, punch, tune, level;
};

/* The starting knobs are BRIBELUGE's (Color, Shape, Sweep, Contour as the original machines start; the amp decay
 * set for drum hits here, not BRIBELUGE's longer ones; drive 100). Pads 9-16 are the same engines set apart: lower, higher, longer. */
const int CH_SHAPE = (3 * 128 + 37) / 38;     // Cyc Chord's knob that puts the shape on chord 3
const int CH_SHAPE2 = (9 * 128 + 37) / 38;
const PadSpec SPEC[PADS] = {
    {Kind::KIK,   "KICK",          "KIK", {10, 16, 16, 24}, 30, 100, 0, 64, 100},
    {Kind::SNR,   "SNARE",         "SNR", {0, 127, 8, 0},   60, 100, 0, 64, 100},
    {Kind::CLAP,  "CLAP",          "CLP", {24, 25, 46, 37}, 56, 100, 0, 64, 100},
    {Kind::METAL, "CLOSED HAT",    "HAT", {16, 46, 48, 0},  22, 100, 0, 64, 100},
    {Kind::METAL, "OPEN HAT",      "OPN", {16, 46, 48, 0},  36, 100, 0, 64, 100},
    {Kind::PERC,  "PERC",          "PRC", {15, 38, 100, 64}, 30, 100, 0, 64, 100},
    {Kind::TONE,  "TONE",          "TON", {24, 40, 38, 52}, 32, 100, 0, 64, 100},
    {Kind::CHORD, "CHORD",         "CHD", {32, CH_SHAPE, 43, 24}, 38, 100, 0, 64, 100},
    {Kind::KIK,   "DEEP KICK",     "KK2", {10, 16, 16, 24}, 36, 100, 0, 45, 100},
    {Kind::SNR,   "HIGH SNARE",    "SN2", {0, 127, 8, 0},   60, 100, 0, 72, 100},
    {Kind::VSNR,  "VINTAGE SNARE", "VSN", {0, 110, 74, 80}, 60, 100, 0, 64, 100},
    {Kind::VSNR,  "HIGH VINTAGE",  "VS2", {0, 110, 74, 80}, 60, 100, 0, 75, 100},
    {Kind::CLAP,  "LONG CLAP",     "CP2", {24, 25, 46, 37}, 70, 100, 0, 64, 100},
    {Kind::PERC,  "HIGH PERC",     "PR2", {15, 38, 100, 64}, 30, 100, 0, 83, 100},
    {Kind::TONE,  "HIGH TONE",     "TN2", {24, 40, 38, 52}, 32, 100, 0, 83, 100},
    {Kind::CHORD, "CHORD 2",       "CH2", {32, CH_SHAPE2, 43, 24}, 38, 100, 0, 64, 100},
};

/* what each engine's four macro knobs are called (its own code: Kik .. Tone are Color, Shape, Sweep, Contour) */
const char *LABELS[(int)Kind::NUM_KINDS][4] = {
    {"COLOR", "SHAPE", "SWEEP", "CONTOUR"},       // KIK
    {"COLOR", "SHAPE", "SWEEP", "CONTOUR"},       // SNR
    {"COLOR", "SHAPE", "SWEEP", "CONTOUR"},       // METAL
    {"COLOR", "SHAPE", "SWEEP", "CONTOUR"},       // PERC
    {"COLOR", "SHAPE", "SWEEP", "CONTOUR"},       // TONE
    {"COLOR", "CHORD", "SWEEP", "CONTOUR"},       // CHORD
    {"INHARM", "COMPLEX", "SWEEP", "ENV"},        // VSNR
    {"BODY", "BALANCE", "CRUNCH", "BODY ENV"},    // CLAP
};

struct Pad {
    int macro[4], decay, drive, punch, tune, level;
    float gain;                                    // the last hit's velocity, 0..1
    bool live;                                     // sounding (or about to)
    Voice voice;
};

float RATE = RATE_DEFAULT;
Pad *P = nullptr;

void load_defaults(Pad &p, const PadSpec &s)
{
    for (int i = 0; i < 4; ++i) p.macro[i] = s.macro[i];
    p.decay = s.decay; p.drive = s.drive; p.punch = s.punch; p.tune = s.tune; p.level = s.level;
}

uint32_t increment(int tune)
{
    const float semis = (tune - 64) * 0.375f;
    const float hz = NOTE_HZ * std::exp2(semis / 12.f);
    return (uint32_t)(hz / RATE * 4294967296.f);
}
}

extern "C" {

int sw_init(float sample_rate)
{
    if (P) return PADS;
    RATE = sample_rate > 8000.f ? sample_rate : RATE_DEFAULT;
    P = new Pad[PADS]();
    for (int i = 0; i < PADS; ++i) { load_defaults(P[i], SPEC[i]); P[i].voice.reset(); }
    return PADS;
}

int sw_voices(void) { return PADS; }

void cyc_set(int pad, int what, int value)
{
    if (!P || pad < 0 || pad >= PADS) return;
    value = std::max(0, std::min(127, value));
    Pad &p = P[pad];
    if (what >= 0 && what < 4) p.macro[what] = value;
    else if (what == 4) p.decay = value;
    else if (what == 5) p.drive = value;
    else if (what == 6) p.punch = value != 0;
    else if (what == 7) p.tune = value;
    else if (what == 8) p.level = value;
}

void sw_trigger(int pad, int velocity)
{
    if (!P || pad < 0 || pad >= PADS || velocity <= 0) return;
    Pad &p = P[pad];
    p.gain = std::min(velocity, 127) / 127.f;
    p.voice.trigger();
    p.live = true;
    if (pad == HAT) { P[OPEN].voice.reset(); P[OPEN].live = false; }     // the closed hat chokes the open one
}

void sw_render(float *out, int frames)
{
    if (!P || frames <= 0) return;
    memset(out, 0, sizeof(float) * (size_t)frames * PADS);
    static int32_t buf[4096];
    for (int v = 0; v < PADS; ++v)
    {
        Pad &p = P[v];
        if (!p.live) continue;
        Settings st;
        for (int i = 0; i < 4; ++i) st.macro[i] = p.macro[i] / 127.f;
        st.decay = p.decay / 127.f;
        st.drive = p.drive / 127.f;
        st.punch = p.punch != 0;
        const uint32_t inc = increment(p.tune);
        const float g = p.gain * (p.level / 127.f) / 2147483648.f;
        for (int done = 0; done < frames;)
        {
            const int n = std::min(frames - done, 4096);
            p.voice.render(SPEC[v].kind, st, inc, RATE, buf, n);
            for (int i = 0; i < n; ++i) out[(size_t)(done + i) * PADS + v] = buf[i] * g;
            done += n;
        }
        if (p.voice.finished()) p.live = false;
    }
}

const char *cyc_name(int pad) { return pad >= 0 && pad < PADS ? SPEC[pad].name : ""; }
const char *cyc_short(int pad) { return pad >= 0 && pad < PADS ? SPEC[pad].shortName : ""; }
const char *cyc_label(int pad, int macro)
{
    return pad >= 0 && pad < PADS && macro >= 0 && macro < 4 ? LABELS[(int)SPEC[pad].kind][macro] : "";
}
int cyc_default(int pad, int what)
{
    if (pad < 0 || pad >= PADS) return 0;
    const PadSpec &s = SPEC[pad];
    switch (what) {
    case 4: return s.decay;
    case 5: return s.drive;
    case 6: return s.punch;
    case 7: return s.tune;
    case 8: return s.level;
    default: return what >= 0 && what < 4 ? s.macro[what] : 0;
    }
}

}
