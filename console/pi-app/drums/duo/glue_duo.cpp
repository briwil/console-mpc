/* DUO: sixteen drum pads for Console, each one voice of a two-oscillator analog-style percussion synth (Console's own
 * code, after the way Fors' Dyad is described: two slightly imperfect oscillators with through-zero linear FM between
 * them, a noise generator, a pitch envelope, a 4-pole non-linear lowpass, an exponential decay, distortion and a
 * DJ-style hi / lo-cut). Runs at the host's rate. The C functions are the ones drums.py's DUO class calls (duo_...).
 *
 * Settings, per pad (0-127):
 *   0 TUNE      64 = the pad's own pitch; a step is half a semitone
 *   1 FM        oscillator B into A's frequency, through zero (and a little of A back into B, high up)
 *   2 RATIO     B's frequency against A's (from 1/4 to 8 times; the whole ratios are easy to land on)
 *   3 NOISE     white noise mixed in before the filter
 *   4 BEND      the pitch drop at the hit (how far above the note it starts)
 *   5 CUTOFF    the 4-pole lowpass
 *   6 DECAY     how long the sound takes to die away (from about 15 ms to 5 s)
 *   7 DRIVE     distortion
 *   8 RES       the lowpass's resonance
 *   9 BEND TIME how long the pitch drop takes
 *  10 COLOR     a DJ filter: below 64 cuts the highs, above 64 the lows
 *  11 LEVEL
 * (REVERB and DELAY, 12 and 13 in Console, are Console's own sends.) */
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>

namespace {

const int PADS = 16;
const int N = 12;
const float TAU = 6.28318530718f;

struct PadSpec {
    const char *name, *shortName;
    float note;              // the pad's pitch at TUNE 64, in MIDI notes
    int v[N];
};

//                                         TUNE FM RAT NOI BND CUT DEC DRV RES BT COL LVL
const PadSpec SPEC[PADS] = {
    {"KICK",       "KICK", 33.f, { 64,   0,  40,   0,  70,  30,  58,  20,  10,  30,  64, 112}},
    {"KICK FM",    "KCK2", 31.f, { 64,  30,  40,   4,  60,  45,  54,  40,  20,  26,  64, 108}},
    {"SNARE",      "SNR",  52.f, { 64,  22,  70,  70,  30,  80,  46,  30,  16,  18,  70, 100}},
    {"SNARE NOISE","SNR2", 55.f, { 64,  10,  86,  98,  20,  92,  40,  40,  10,  14,  76,  98}},
    {"HAT",        "HAT",  88.f, { 64,  96, 112,  60,   0, 118,  22,  30,  30,  10, 100,  88}},
    {"OPEN HAT",   "OHAT", 88.f, { 64,  96, 112,  60,   0, 116,  64,  30,  30,  10, 100,  84}},
    {"TOM LOW",    "TOM1", 41.f, { 64,   8,  40,   6,  46,  50,  56,  24,  24,  30,  64, 104}},
    {"TOM HIGH",   "TOM2", 50.f, { 64,   8,  40,   6,  46,  56,  52,  24,  24,  26,  64, 102}},
    {"RIM",        "RIM",  76.f, { 64,  52,  92,  10,  20,  96,  14,  50,  50,   8,  80,  96}},
    {"COWBELL",    "BELL", 68.f, { 64,  30,  74,   0,   6, 100,  44,  36,  30,  10,  70,  90}},
    {"ZAP",        "ZAP",  60.f, { 64,  40,  56,   0, 112,  90,  40,  30,  60,  50,  64,  96}},
    {"METAL",      "METL", 72.f, { 64, 110, 101,  10,  10, 110,  56,  60,  40,  10,  84,  86}},
    {"BLIP",       "BLIP", 84.f, { 64,   0,  40,   0,  40,  90,  10,  10,  20,   6,  64,  96}},
    {"NOISE",      "NOIS", 60.f, { 64,  60,  80, 120,   0, 100,  50,  50,  40,  10,  80,  90}},
    {"BASS",       "BASS", 36.f, { 64,  14,  40,   0,   8,  46,  90,  50,  60,  20,  64, 104}},
    {"CHAOS",      "CHAO", 55.f, { 64, 127,  67,  20,  60,  84,  60,  80,  70,  40,  64,  92}},
};

const char *LABELS[N] = {"TUNE", "FM", "RATIO", "NOISE", "BEND", "CUTOFF", "DECAY", "DRIVE",
                         "RES", "BEND TIME", "COLOR", "LEVEL"};

inline float fast_tanh(float x)
{
    if (x > 3.f) return 1.f;
    if (x < -3.f) return -1.f;
    const float x2 = x * x;
    return x * (27.f + x2) / (27.f + 9.f * x2);
}

struct Rng {
    uint32_t s = 0x1234567u;
    float next() { s = s * 1664525u + 1013904223u; return (int32_t)s * (1.f / 2147483648.f); }   // -1..1
};

float RATE = 44100.f;

// sin(2 pi x) for x in [0, 1): a parabola, refined (within about 0.1 %): far cheaper than sinf on the Sample
inline float fsin(float x)
{
    float y = x < 0.5f ? 8.f * x - 16.f * x * x : -(8.f * (x - 0.5f) - 16.f * (x - 0.5f) * (x - 0.5f));
    return 0.775f * y + 0.225f * y * fabsf(y);
}

struct Pad {
    int v[N];
    float note = 60.f;
    bool live = false;
    float gain = 0.f;
    // oscillators (phase in cycles; A's phase may run backwards: through-zero FM)
    float pa = 0.f, pb = 0.f, drift_a = 0.f, drift_b = 0.f;
    // envelopes
    float amp = 0.f, pitch = 0.f, attack = 0.f;
    // the ladder and the DJ filter
    float s1 = 0.f, s2 = 0.f, s3 = 0.f, s4 = 0.f;
    float d_lp = 0.f, d_hp = 0.f;
    int quiet = 0;
    long age = 0;
    Rng rng;
};

Pad *P = nullptr;

// B's frequency ratio: 1/4 .. 8, with the whole ratios easy to land on (a little flat area around each)
float ratio(int r)
{
    static const float steps[] = {0.25f, 0.5f, 0.75f, 1.f, 1.5f, 2.f, 3.f, 4.f, 5.f, 6.f, 7.f, 8.f};
    const int n = sizeof steps / sizeof steps[0];
    const float x = r / 127.f * (n - 1);
    const int i = std::min(n - 2, (int)x);
    float f = x - i;
    f = f < 0.2f ? 0.f : f > 0.8f ? 1.f : (f - 0.2f) / 0.6f;   // (the flat areas)
    return steps[i] + (steps[i + 1] - steps[i]) * f;
}

void init_pad(Pad &p, int i)
{
    const PadSpec &s = SPEC[i];
    std::copy(s.v, s.v + N, p.v);
    p.note = s.note;
    p.live = false;
    p.rng.s = 0x9E3779B9u * (uint32_t)(i + 1);
}

void render_pad(Pad &p, float *out, int frames, int stride)
{
    const float tune = (p.v[0] - 64) * 0.5f;
    const float base = 440.f * powf(2.f, (p.note + tune - 69.f) / 12.f);
    const float fm = powf(p.v[1] / 127.f, 2.f) * 6.f;                 // depth, in multiples of A's frequency
    const float cross = std::max(0.f, p.v[1] / 127.f - 0.6f) * 1.2f;  // A back into B, high up
    const float rb = ratio(p.v[2]);
    const float noise = powf(p.v[3] / 127.f, 1.5f);
    const float bend = powf(p.v[4] / 127.f, 2.f) * 6.f;               // starts up to 6 octaves... of multiplier
    const float cut_hz = 30.f * powf(2.f, p.v[5] / 127.f * 9.4f);     // 30 Hz .. 20 kHz
    const float g = std::min(0.98f, 1.f - expf(-TAU * cut_hz / RATE));
    const float res = p.v[8] / 127.f * 3.8f;
    const float t60 = 0.015f + 5.f * powf(p.v[6] / 127.f, 3.f);          // seconds to fade by 60 dB
    const float amp_k = expf(-6.91f / (t60 * RATE));
    const float bend_s = 0.002f + 0.3f * powf(p.v[9] / 127.f, 2.f);
    const float bend_k = expf(-1.f / (bend_s * RATE));
    const float drive = 1.f + powf(p.v[7] / 127.f, 2.f) * 24.f;
    const float makeup = 1.f / fast_tanh(drive * 0.5f + 0.0001f) * 0.5f;
    const int col = p.v[10];
    const float dj_lp = col < 64 ? 1.f - expf(-TAU * (200.f * powf(100.f, col / 63.f)) / RATE) : 1.f;
    const float dj_hp = col > 64 ? 1.f - expf(-TAU * (20.f * powf(250.f, (col - 64) / 63.f)) / RATE) : 0.f;
    const float level = (p.v[11] / 127.f) * p.gain;
    const float attack_k = 1.f - expf(-1.f / (0.0004f * RATE));

    for (int i = 0; i < frames; ++i) {
        // the pitch: the note, the drop at the hit, and each oscillator's own slight drift
        const float fa = base * (1.f + bend * p.pitch) * (1.f + p.drift_a);
        const float fb = base * rb * (1.f + bend * p.pitch * 0.5f) * (1.f + p.drift_b);
        p.pitch *= bend_k;
        // B: a triangle-ish sine, bent a little by A (cross FM)
        const float b = fsin(p.pb);
        const float a_prev = fsin(p.pa);
        p.pb += (fb * (1.f + cross * a_prev)) / RATE;
        p.pb -= floorf(p.pb);
        // A: linear FM through zero: its increment can go negative, the phase then runs backwards
        p.pa += (fa + fa * fm * b) / RATE;
        p.pa -= floorf(p.pa);
        float a = fsin(p.pa);
        a = a + 0.08f * a * a * a - 0.04f;                               // (a little imperfect)
        float x = a * (1.f - 0.5f * noise) + noise * p.rng.next();
        // the 4-pole lowpass, a little non-linear, with resonance
        const float fb_in = x - res * p.s4;
        p.s1 += g * (fast_tanh(fb_in) - fast_tanh(p.s1));
        p.s2 += g * (fast_tanh(p.s1) - fast_tanh(p.s2));
        p.s3 += g * (fast_tanh(p.s2) - fast_tanh(p.s3));
        p.s4 += g * (fast_tanh(p.s3) - fast_tanh(p.s4));
        x = p.s4 * (1.f + res * 0.35f);
        // the hit's shape: a click-free start, then the decay
        p.attack += attack_k * (1.f - p.attack);
        x *= p.amp * p.attack;
        p.amp *= amp_k;
        // distortion
        x = fast_tanh(x * drive) * makeup * 2.f;
        // the DJ filter
        p.d_lp += dj_lp * (x - p.d_lp);
        x = p.d_lp;
        p.d_hp += dj_hp * (x - p.d_hp);
        x -= p.d_hp;
        x *= level;
        out[(size_t)i * stride] = x;
        if (fabsf(x) < 2e-5f) ++p.quiet; else p.quiet = 0;
        ++p.age;
    }
    if ((p.quiet > (int)(RATE * 0.25f) && p.amp < 1e-3f) || p.age > (long)(RATE * 12.f)) p.live = false;
}

}  // namespace

extern "C" {

int sw_init(float sample_rate)
{
    if (P) return PADS;
    RATE = sample_rate > 8000.f ? sample_rate : 44100.f;
    P = new Pad[PADS];
    for (int i = 0; i < PADS; ++i) init_pad(P[i], i);
    return PADS;
}

int sw_voices(void) { return PADS; }

void duo_set(int pad, int what, int value)
{
    if (!P || pad < 0 || pad >= PADS || what < 0 || what >= N) return;
    P[pad].v[what] = std::max(0, std::min(127, value));
}

void sw_trigger(int pad, int velocity)
{
    if (!P || pad < 0 || pad >= PADS || velocity <= 0) return;
    Pad &p = P[pad];
    p.gain = 0.35f + 0.65f * std::min(velocity, 127) / 127.f;
    p.amp = 1.f;
    p.pitch = 1.f;
    p.attack = 0.f;
    p.age = 0;
    p.quiet = 0;
    p.pa = 0.25f;                                          // (each hit starts on a peak: the same click every time)
    p.pb = 0.5f + 0.05f * p.rng.next();
    p.drift_a = 0.0015f * p.rng.next();                    // (imperfect: a few cents off, a little different each hit)
    p.drift_b = 0.003f * p.rng.next();
    p.live = true;
    if (pad == 4) P[5].live = false;                       // the hat chokes the open hat
}

void sw_render(float *out, int frames)
{
    if (!P || frames <= 0) return;
    memset(out, 0, sizeof(float) * (size_t)frames * PADS);
    for (int v = 0; v < PADS; ++v)
        if (P[v].live) render_pad(P[v], out + v, frames, PADS);
}

const char *duo_name(int pad) { return pad >= 0 && pad < PADS ? SPEC[pad].name : ""; }
const char *duo_short(int pad) { return pad >= 0 && pad < PADS ? SPEC[pad].shortName : ""; }
const char *duo_label(int pad, int what) { return what >= 0 && what < N ? LABELS[what] : ""; }
int duo_default(int pad, int what) { return pad >= 0 && pad < PADS && what >= 0 && what < N ? SPEC[pad].v[what] : 0; }

}
