/* CHIPFM: a sound generator for Console built on ymfm (Aaron Giles, BSD-3), which emulates the FM chips of the
 * Sega Genesis (YM2612, four operators a voice, six voices) and the AdLib / Sound Blaster (YMF262 "OPL3", two
 * operators a voice, nine voices). The knobs write the chip's own registers. */
#include "../nm.h"
#include "ymfm_opl.h"
#include "ymfm_opn.h"

namespace {

using nm::Synth;

struct Intf : ymfm::ymfm_interface {};

const uint32_t OPN_CLOCK = 7670454;      // a Genesis (NTSC)
const uint32_t OPL_CLOCK = 14318181;     // an OPL3 card

class ChipFM : public Synth {
public:
    ChipFM() : opn_(intf_), opl_(intf_)
    {
        opn_rate_ = (float)opn_.sample_rate(OPN_CLOCK);
        opl_rate_ = (float)opl_.sample_rate(OPL_CLOCK);

        menu("chip", "CHIP", {"GENESIS", "ADLIB"});
        whole("algo", "ALGORITHM", 4, 0, 7);
        whole("fb", "FEEDBACK", 3, 0, 7);
        menu("ratio", "MOD RATIO", {"0.5", "1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "12", "14", "15"}, 2);
        menu("cmul", "CARRIER RATIO", {"0.5", "1", "2", "3", "4", "5", "6", "7"}, 1);
        knob("mod", "MOD LEVEL", 0.6f);
        whole("wave", "WAVE (ADLIB)", 0, 0, 7);
        knob("attack", "ATTACK", 0.05f);
        knob("decay", "DECAY", 0.5f);
        knob("sustain", "SUSTAIN", 0.4f);
        knob("release", "RELEASE", 0.4f);
        knob("velmod", "VEL > TONE", 0.5f);
        knob("velvol", "VEL > LEVEL", 0.4f);
        knob("level", "LEVEL", 0.8f);
        knob("tune", "TUNE", 0.f, -12.f, 12.f);

        page("VOICE", {"chip", "algo", "fb", "ratio", "cmul", "mod", "wave"});
        page("ENVELOPE", {"attack", "decay", "sustain", "release", "velmod", "velvol"});
        page("OUTPUT", {"level", "tune"});

        preset("INIT", {});
        preset("GENESIS BASS", {{"algo", 0.f}, {"fb", 5.f}, {"ratio", 1.f}, {"mod", 0.55f}, {"attack", 0.f}, {"decay", 0.45f}, {"sustain", 0.5f}, {"release", 0.3f}});
        preset("SLAP BASS", {{"algo", 4.f}, {"fb", 6.f}, {"ratio", 2.f}, {"mod", 0.75f}, {"attack", 0.f}, {"decay", 0.3f}, {"sustain", 0.2f}, {"release", 0.25f}});
        preset("E-PIANO", {{"algo", 5.f}, {"fb", 2.f}, {"ratio", 5.f}, {"mod", 0.45f}, {"attack", 0.02f}, {"decay", 0.35f}, {"sustain", 0.15f}, {"release", 0.45f}, {"velmod", 0.8f}});
        preset("BRASS", {{"algo", 4.f}, {"fb", 4.f}, {"ratio", 1.f}, {"mod", 0.6f}, {"attack", 0.35f}, {"decay", 0.4f}, {"sustain", 0.75f}, {"release", 0.3f}});
        preset("BELLS", {{"algo", 4.f}, {"fb", 0.f}, {"ratio", 7.f}, {"cmul", 1.f}, {"mod", 0.5f}, {"attack", 0.f}, {"decay", 0.2f}, {"sustain", 0.f}, {"release", 0.15f}});
        preset("SYNTH LEAD", {{"algo", 7.f}, {"fb", 6.f}, {"ratio", 3.f}, {"mod", 0.7f}, {"attack", 0.05f}, {"decay", 0.5f}, {"sustain", 0.8f}, {"release", 0.3f}});
        preset("FLUTE", {{"algo", 4.f}, {"fb", 1.f}, {"ratio", 1.f}, {"mod", 0.3f}, {"attack", 0.4f}, {"decay", 0.5f}, {"sustain", 0.85f}, {"release", 0.4f}});
        preset("ADLIB ORGAN", {{"chip", 1.f}, {"algo", 1.f}, {"fb", 1.f}, {"ratio", 2.f}, {"mod", 0.5f}, {"attack", 0.05f}, {"decay", 0.5f}, {"sustain", 1.f}, {"release", 0.25f}});
        preset("ADLIB PLUCK", {{"chip", 1.f}, {"algo", 0.f}, {"fb", 3.f}, {"ratio", 3.f}, {"mod", 0.55f}, {"attack", 0.f}, {"decay", 0.35f}, {"sustain", 0.f}, {"release", 0.3f}});
        preset("ADLIB BELL", {{"chip", 1.f}, {"algo", 0.f}, {"fb", 0.f}, {"ratio", 7.f}, {"mod", 0.45f}, {"attack", 0.f}, {"decay", 0.25f}, {"sustain", 0.f}, {"release", 0.2f}});
        preset("ADLIB PAD", {{"chip", 1.f}, {"algo", 0.f}, {"fb", 2.f}, {"ratio", 1.f}, {"mod", 0.4f}, {"attack", 0.5f}, {"decay", 0.6f}, {"sustain", 0.8f}, {"release", 0.6f}, {"wave", 1.f}});
        finish();

        opl_hi(0x05, 0x01);                                         // OPL3 mode (stereo, 18 voices)
        opn_reg(0, 0x22, 0x00);                                     // LFO off
        apply(0);
    }

    void note_on(int note, int vel) override
    {
        int n = voices();
        int k = -1;
        for (int i = 0; i < n; ++i)
            if (!slot_[i].on && (k < 0 || slot_[i].age < slot_[k].age)) k = i;     // a free voice, the one idle longest
        if (k < 0)
            for (int i = 0; i < n; ++i)
                if (k < 0 || slot_[i].age < slot_[k].age) k = i;                    // else the oldest
        Slot &s = slot_[k];
        if (s.on) key(k, false);
        s.note = note;
        s.vel = vel / 127.f;
        s.on = true;
        s.age = ++clock_;
        levels(k);
        freq(k, true);
    }
    void note_off(int note) override
    {
        for (int i = 0; i < voices(); ++i)
            if (slot_[i].on && slot_[i].note == note) {
                slot_[i].on = false;
                slot_[i].age = ++clock_;
                key(i, false);
            }
    }
    void all_off() override
    {
        for (int i = 0; i < 9; ++i)
            if (slot_[i].on) { slot_[i].on = false; key(i, false); }
    }
    void bend(float st) override
    {
        bend_ = st;
        for (int i = 0; i < voices(); ++i)
            if (slot_[i].on) freq(i, true);
    }
    void changed(int index) override
    {
        if (params_[index].key == "chip" && chip() != last_chip_) { all_off(); last_chip_ = chip(); }
        program();
        for (int i = 0; i < voices(); ++i)
            if (slot_[i].on) { levels(i); freq(i, true); }
    }

    void render(float *l, float *r, int n) override
    {
        const float lvl = v("level") * 2.4f;
        if (chip() == 0)
            rs_.run(opn_rate_, l, r, n, [&](float *a, float *b) {
                ymfm::ym2612::output_data o[16];
                opn_.generate(o, 16);
                for (int i = 0; i < 16; ++i) { a[i] = o[i].data[0] / 32768.f; b[i] = o[i].data[1] / 32768.f; }
            });
        else
            rs_.run(opl_rate_, l, r, n, [&](float *a, float *b) {
                ymfm::ymf262::output_data o[16];
                opl_.generate(o, 16);
                for (int i = 0; i < 16; ++i) { a[i] = o[i].data[0] / 32768.f; b[i] = o[i].data[1] / 32768.f; }
            });
        for (int i = 0; i < n; ++i) { l[i] *= lvl; r[i] *= lvl; }
    }

private:
    struct Slot {
        int note = 0;
        float vel = 0.8f;
        bool on = false;
        unsigned age = 0;
    };

    Intf intf_;
    ymfm::ym2612 opn_;
    ymfm::ymf262 opl_;
    float opn_rate_ = 53267.f, opl_rate_ = 49716.f;
    Slot slot_[9];
    unsigned clock_ = 0;
    float bend_ = 0.f;
    int last_chip_ = 0;
    nm::Resample<16> rs_;

    int chip() const { return (int)v("chip"); }
    int voices() const { return chip() == 0 ? 6 : 9; }

    // ------------------------------------------------------------ chip access
    void opn_reg(int part, int reg, int val)
    {
        if (part) opn_.write_address_hi((uint8_t)reg); else opn_.write_address((uint8_t)reg);
        if (part) opn_.write_data_hi((uint8_t)val); else opn_.write_data((uint8_t)val);
    }
    void opl_reg(int reg, int val)                                  // reg 0x000-0x0FF: the first register set; 0x100-0x1FF: the second
    {
        if (reg >= 0x100) opl_.write_address_hi((uint8_t)(reg & 0xFF)); else opl_.write_address((uint8_t)reg);
        opl_.write_data((uint8_t)val);
    }
    void opl_hi(int reg, int val) { opl_reg(0x100 | reg, val); }

    // OPN: channel c of 0-5 -> (register set, channel within it); operator o (1-4) -> register offset (S1, S2, S3, S4 sit at 0, 8, 4, 12)
    static int opn_part(int c) { return c / 3; }
    static int opn_ch(int c) { return c % 3; }
    static int opn_off(int o) { static const int t[4] = {0, 8, 4, 12}; return t[o - 1]; }
    static bool opn_carrier(int algo, int o)
    {
        switch (algo) {
        case 4: return o == 2 || o == 4;
        case 5: case 6: return o >= 2;
        case 7: return true;
        default: return o == 4;
        }
    }
    // OPL: channel c of 0-8 -> operator register offset (modulator; the carrier is +3), within register set 0
    static int opl_off(int c) { return (c / 3) * 8 + (c % 3); }

    // ------------------------------------------------------------ the patch
    int clampi(float x, int lo, int hi) const { int i = (int)lrintf(x); return std::max(lo, std::min(hi, i)); }

    void program()
    {
        const int algo = (int)v("algo"), fb = (int)v("fb");
        const int ratio = (int)v("ratio"), cmul = (int)v("cmul");
        const float at = v("attack"), de = v("decay"), su = v("sustain"), re = v("release");
        if (chip() == 0) {
            const int ar = clampi(31 - at * 29.f, 2, 31), d1r = clampi(31 - de * 30.f, 1, 31);
            const int sl = clampi(15 - su * 15.f, 0, 15), rr = clampi(15 - re * 14.f, 1, 15);
            for (int c = 0; c < 6; ++c) {
                const int p = opn_part(c), ch = opn_ch(c);
                for (int o = 1; o <= 4; ++o) {
                    const int a = ch + opn_off(o);
                    const bool car = opn_carrier(algo, o);
                    const int mul = car ? (cmul == 0 ? 0 : cmul) : (ratio == 0 ? 0 : std::min(ratio, 15));
                    opn_reg(p, 0x30 + a, mul & 15);
                    opn_reg(p, 0x50 + a, ar);
                    opn_reg(p, 0x60 + a, d1r);
                    opn_reg(p, 0x70 + a, 0);
                    opn_reg(p, 0x80 + a, (sl << 4) | rr);
                }
                opn_reg(p, 0xB0 + ch, (fb << 3) | algo);
                opn_reg(p, 0xB4 + ch, 0xC0);
            }
        } else {
            const int con = algo & 1;
            const int ar = clampi(15 - at * 13.f, 2, 15), dr = clampi(15 - de * 14.f, 1, 15);
            const int sl = clampi(15 - su * 15.f, 0, 15), rr = clampi(15 - re * 14.f, 1, 15);
            const int egt = su > 0.02f ? 0x20 : 0;                                   // sustained, or a percussive voice that keeps fading
            static const int mults[14] = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 12, 15};
            const int mm = mults[std::min(ratio, 13)];
            const int cm = cmul == 0 ? 0 : cmul;
            const int wave = (int)v("wave");
            for (int c = 0; c < 9; ++c) {
                const int o = opl_off(c);
                opl_reg(0x20 + o, egt | mm);
                opl_reg(0x23 + o, egt | cm);
                opl_reg(0x60 + o, (ar << 4) | dr);
                opl_reg(0x63 + o, (ar << 4) | dr);
                opl_reg(0x80 + o, (sl << 4) | rr);
                opl_reg(0x83 + o, (sl << 4) | rr);
                opl_reg(0xE0 + o, wave);
                opl_reg(0xE3 + o, wave);
                opl_reg(0xC0 + c, 0x30 | ((fb & 7) << 1) | con);
            }
        }
    }

    // total levels from the mod knob and the velocity of the note in voice k
    void levels(int k)
    {
        const float vel = slot_[k].vel, inv = 1.f - vel;
        const float mod = std::max(0.f, std::min(1.f, v("mod") * (1.f - v("velmod") * inv)));   // a soft touch is a duller sound
        const int vol = (int)lrintf(inv * v("velvol") * 40.f);
        if (chip() == 0) {
            const int algo = (int)v("algo"), p = opn_part(k), ch = opn_ch(k);
            for (int o = 1; o <= 4; ++o) {
                const bool car = opn_carrier(algo, o);
                opn_reg(p, 0x40 + ch + opn_off(o), car ? std::min(127, vol) : clampi(127.f * (1.f - mod), 0, 127));
            }
        } else {
            const int off = opl_off(k);
            opl_reg(0x40 + off, clampi(63.f * (1.f - mod), 0, 63));
            opl_reg(0x43 + off, std::min(63, vol / 2));
        }
    }

    void freq(int k, bool keyon)
    {
        const float semis = (float)slot_[k].note + bend_ + v("tune");
        const double hz = 440.0 * pow(2.0, (semis - 69.0) / 12.0);
        if (chip() == 0) {
            const double base = hz * 144.0 * (1 << 20) / OPN_CLOCK;       // (fnum = base / 2^(block-1))
            int block = 0;
            double fnum = base * 2.0;
            while (fnum >= 2048.0 && block < 7) { ++block; fnum *= 0.5; }
            const int f = std::max(1, std::min(2047, (int)lrint(fnum)));
            const int p = opn_part(k), ch = opn_ch(k);
            opn_reg(p, 0xA4 + ch, (block << 3) | (f >> 8));
            opn_reg(p, 0xA0 + ch, f & 255);
            if (keyon) { key(k, false); key(k, true); }
        } else {
            const double rate = (double)OPL_CLOCK / 288.0;
            int block = 0;
            double fnum = hz * (double)(1 << 20) / rate;
            while (fnum >= 1024.0 && block < 7) { ++block; fnum *= 0.5; }
            const int f = std::max(1, std::min(1023, (int)lrint(fnum)));
            opl_reg(0xA0 + k, f & 255);
            opl_reg(0xB0 + k, (slot_[k].on ? 0x20 : 0) | (block << 2) | (f >> 8));
        }
    }

    void key(int k, bool on)
    {
        if (chip() == 0) {
            const int c = k < 3 ? k : k + 1;                              // channel code: 0-2, 4-6
            opn_reg(0, 0x28, (on ? 0xF0 : 0x00) | c);
        } else {
            const float semis = (float)slot_[k].note + bend_ + v("tune");
            const double hz = 440.0 * pow(2.0, (semis - 69.0) / 12.0);
            const double rate = (double)OPL_CLOCK / 288.0;
            int block = 0;
            double fnum = hz * (double)(1 << 20) / rate;
            while (fnum >= 1024.0 && block < 7) { ++block; fnum *= 0.5; }
            const int f = std::max(1, std::min(1023, (int)lrint(fnum)));
            opl_reg(0xB0 + k, (on ? 0x20 : 0) | (block << 2) | (f >> 8));
        }
    }
};

}  // namespace

NM_MODULE(ChipFM)
