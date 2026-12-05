/* SNAP: sixteen drum pads for Console on the drum voices of Mutable Instruments Peaks (Emilie Gillet, MIT):
 * a bass drum, a snare, a hi-hat and an FM drum, each run at its own pitch and settings. Peaks runs at 48 kHz;
 * each pad is brought to the host's rate here. The C functions are the ones drums.py's CYC class calls (snap_...). */
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>

#include "peaks/drums/bass_drum.h"
#include "peaks/drums/fm_drum.h"
#include "peaks/drums/high_hat.h"
#include "peaks/drums/snare_drum.h"

namespace {

enum Kind { BD, SD, HH, FM };
const int PADS = 16;

struct PadSpec {
    const char *name, *shortName;
    Kind kind;
    int macro[4];            // 0-127
    int decay, drive, punch, tune, level;
};

//                      name         short   kind  macros (0-127)           decay drive punch tune level
const PadSpec SPEC[PADS] = {
    {"KICK",       "KICK",  BD, {64, 80, 78, 52},   127, 0, 0, 64, 110},
    {"SUB KICK",   "SUB",   BD, {26, 40, 40, 46},   127, 10, 0, 64, 110},
    {"SNARE",      "SNR",   SD, {64, 64, 80, 70},   127, 0, 0, 64, 105},
    {"SNARE TIGHT","SNR2",  SD, {80, 90, 70, 40},   127, 0, 0, 64, 105},
    {"HAT",        "HAT",   HH, {64, 64, 64, 64},   30,  0, 0, 64, 90},
    {"OPEN HAT",   "OHAT",  HH, {64, 64, 64, 64},   92,  0, 0, 64, 90},
    {"TOM LOW",    "TOM1",  FM, {20, 30, 70, 20},   127, 0, 0, 64, 105},
    {"TOM MID",    "TOM2",  FM, {34, 30, 70, 20},   127, 0, 0, 64, 105},
    {"TOM HIGH",   "TOM3",  FM, {50, 30, 65, 20},   127, 0, 0, 64, 105},
    {"CLAP",       "CLAP",  FM, {80, 20, 40, 120},  127, 0, 0, 64, 100},
    {"RIM",        "RIM",   FM, {90, 70, 12, 30},   127, 0, 0, 64, 100},
    {"COWBELL",    "BELL",  FM, {88, 90, 30, 40},   127, 0, 0, 64, 90},
    {"ZAP",        "ZAP",   FM, {75, 127, 45, 30},  127, 0, 0, 64, 95},
    {"METAL",      "METL",  FM, {100, 110, 60, 40}, 127, 0, 0, 64, 90},
    {"BLIP",       "BLIP",  FM, {60, 60, 20, 10},   127, 0, 0, 64, 95},
    {"NOISE",      "NOIS",  FM, {100, 70, 50, 127}, 127, 0, 0, 64, 90},
};

const char *LABELS[4][4] = {
    {"PITCH", "THUMP", "TONE", "BODY"},        // BD
    {"PITCH", "TONE", "SNAPPY", "BODY"},       // SD
    {"TONE", "HIGHS", "", ""},                 // HH
    {"PITCH", "FM", "BODY", "NOISE"},          // FM
};

const float SRC = 48000.f;

struct Pad {
    int macro[4], decay, drive, punch, tune, level;
    float gain = 0.f;
    bool live = false;
    bool pending = false;
    int gate_left = 0;
    int quiet = 0, age = 0;
    float env = 1.f;         // the post decay envelope
    float lp = 0.f, hp = 0.f;
    // the voices (only the one of this pad's kind is used)
    peaks::BassDrum bd;
    peaks::SnareDrum sd;
    peaks::HighHat hh;
    peaks::FmDrum fm;
    // 48 kHz -> host rate
    float y[4] = {0, 0, 0, 0}, pos = 1.f;
    float buf[4];
    int avail = 0;
    bool dirty = true;
};

Pad *P = nullptr;
float RATE = 44100.f;

uint16_t u16(float x) { return (uint16_t)std::max(0.f, std::min(65535.f, x)); }

void configure(Pad &p, Kind k)
{
    uint16_t a[4];
    const float tune = (p.tune - 64) * 256.f;               // a step is 1/4 of a Peaks pitch unit
    for (int i = 0; i < 4; ++i) a[i] = u16(p.macro[i] * 516.f);
    switch (k) {
    case BD:
        a[0] = u16(p.macro[0] * 516.f + tune);
        p.bd.Configure(a, peaks::CONTROL_MODE_FULL);
        break;
    case SD:
        a[0] = u16(p.macro[0] * 516.f + tune);
        p.sd.Configure(a, peaks::CONTROL_MODE_FULL);
        break;
    case HH:
        break;
    case FM:
        a[0] = u16(p.macro[0] * 516.f + tune * 0.5f);
        p.fm.Configure(a, peaks::CONTROL_MODE_FULL);
        break;
    }
    p.dirty = false;
}

void init_pad(Pad &p, const PadSpec &s)
{
    for (int i = 0; i < 4; ++i) p.macro[i] = s.macro[i];
    p.decay = s.decay; p.drive = s.drive; p.punch = s.punch; p.tune = s.tune; p.level = s.level;
    p.bd.Init(); p.sd.Init(); p.hh.Init(); p.fm.Init();
    p.fm.set_sd_range(false);
    p.live = false;
    p.dirty = true;
}

// one block of four samples at 48 kHz
void block(Pad &p, Kind k, float *out4)
{
    if (p.dirty) configure(p, k);
    peaks::GateFlags g[4];
    for (int i = 0; i < 4; ++i) {
        if (p.pending) { g[i] = peaks::GATE_FLAG_HIGH | peaks::GATE_FLAG_RISING; p.pending = false; p.gate_left = 1200; }
        else if (p.gate_left > 0) { g[i] = peaks::GATE_FLAG_HIGH; if (--p.gate_left == 0) g[i] = peaks::GATE_FLAG_FALLING; }
        else g[i] = peaks::GATE_FLAG_LOW;
    }
    int16_t o[4] = {0, 0, 0, 0};
    switch (k) {
    case BD: p.bd.Process(g, o, 4); break;
    case SD: p.sd.Process(g, o, 4); break;
    case HH: p.hh.Process(g, o, 4); break;
    case FM: p.fm.Process(g, o, 4); break;
    }
    const float dec = p.decay >= 127 ? 0.f : 1.f / ((0.004f + 1.6f * powf(p.decay / 127.f, 2.5f)) * SRC);   // per-sample decay rate
    const float drive = 1.f + p.drive * 0.06f;
    for (int i = 0; i < 4; ++i) {
        float x = o[i] / 32768.f;
        if (dec > 0.f) { x *= p.env; p.env *= 1.f - dec; }
        if (k == HH) {                                      // TONE: low-pass, HIGHS: high-pass
            p.lp += (0.15f + 0.85f * p.macro[0] / 127.f) * (x - p.lp);
            p.hp += (0.02f + 0.5f * (1.f - p.macro[1] / 127.f)) * (p.lp - p.hp);
            x = (p.lp - p.hp) * 2.5f;
        }
        if (p.drive) x = tanhf(x * drive) / tanhf(drive);
        if (p.punch && p.age < 400) x *= 1.f + 0.5f * (1.f - p.age / 400.f);
        out4[i] = x;
        ++p.age;
    }
}

float hermite(const float *y, float t)
{
    float c0 = y[1], c1 = 0.5f * (y[2] - y[0]);
    float c2 = y[0] - 2.5f * y[1] + 2.f * y[2] - 0.5f * y[3];
    float c3 = 0.5f * (y[3] - y[0]) + 1.5f * (y[1] - y[2]);
    return ((c3 * t + c2) * t + c1) * t + c0;
}

}  // namespace

extern "C" {

int sw_init(float sample_rate)
{
    if (P) return PADS;
    RATE = sample_rate > 8000.f ? sample_rate : 44100.f;
    P = new Pad[PADS];
    for (int i = 0; i < PADS; ++i) init_pad(P[i], SPEC[i]);
    return PADS;
}

int sw_voices(void) { return PADS; }

void snap_set(int pad, int what, int value)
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
    p.dirty = true;
}

void sw_trigger(int pad, int velocity)
{
    if (!P || pad < 0 || pad >= PADS || velocity <= 0) return;
    Pad &p = P[pad];
    p.gain = std::min(velocity, 127) / 127.f;
    p.pending = true;
    p.env = 1.f;
    p.age = 0;
    p.quiet = 0;
    p.live = true;
    if (pad == 4) { init_pad(P[5], SPEC[5]); }              // the closed hat chokes the open one
}

void sw_render(float *out, int frames)
{
    if (!P || frames <= 0) return;
    memset(out, 0, sizeof(float) * (size_t)frames * PADS);
    const float step = SRC / RATE;
    for (int v = 0; v < PADS; ++v) {
        Pad &p = P[v];
        if (!p.live) continue;
        const float g = p.gain * (p.level / 127.f) * 1.0f;
        for (int i = 0; i < frames; ++i) {
            while (p.pos >= 1.f) {
                p.pos -= 1.f;
                if (p.avail == 0) { block(p, SPEC[v].kind, p.buf); p.avail = 4; }
                for (int k = 0; k < 3; ++k) p.y[k] = p.y[k + 1];
                p.y[3] = p.buf[4 - p.avail];
                --p.avail;
            }
            float x = hermite(p.y, p.pos) * g;
            out[(size_t)i * PADS + v] = x;
            p.pos += step;
            if (fabsf(x) < 1e-4f) ++p.quiet; else p.quiet = 0;
        }
        if (p.quiet > (int)(RATE * 0.4f) && p.gate_left == 0) p.live = false;
        if (p.age > (int)(SRC * 6.f)) p.live = false;
    }
}

const char *snap_name(int pad) { return pad >= 0 && pad < PADS ? SPEC[pad].name : ""; }
const char *snap_short(int pad) { return pad >= 0 && pad < PADS ? SPEC[pad].shortName : ""; }
const char *snap_label(int pad, int macro)
{
    return pad >= 0 && pad < PADS && macro >= 0 && macro < 4 ? LABELS[(int)SPEC[pad].kind][macro] : "";
}
int snap_default(int pad, int what)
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
