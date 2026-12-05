/* MODAL: a sound generator for Console built on Elements' modal-synthesis engine (Mutable Instruments, MIT).
 * A struck, bowed or blown resonating object: strings, bars, bells, tubes, glass, plates. One note at a time. */
#include "../nm.h"
#include "elements/dsp/part.h"

namespace {

using nm::Synth;

class Modal : public Synth {
public:
    Modal()
    {
        memset(reverb_, 0, sizeof reverb_);
        memset((void *)&part_, 0, sizeof part_);                   // (the firmware relies on zeroed static memory)
        part_.Init(reverb_);
        memset(zero_, 0, sizeof zero_);

        knob("contour", "CONTOUR", 0.5f);
        knob("bow", "BOW", 0.f);
        knob("blow", "BLOW", 0.f);
        knob("strike", "STRIKE", 0.8f);
        knob("flow", "FLOW", 0.5f);
        knob("mallet", "MALLET", 0.5f);
        knob("bowtim", "BOW TIMBRE", 0.5f);
        knob("blowtim", "BLOW TIMBRE", 0.5f);
        knob("striketim", "STRIKE TIMBRE", 0.5f);
        knob("geometry", "GEOMETRY", 0.2f);
        knob("bright", "BRIGHTNESS", 0.5f);
        knob("damping", "DAMPING", 0.25f);
        knob("position", "POSITION", 0.3f);
        knob("space", "SPACE", 0.5f);
        knob("signature", "SIGNATURE", 0.f);
        menu("model", "RESONATOR", {"MODAL", "STRING", "STRINGS"});
        knob("level", "LEVEL", 0.8f);
        knob("tune", "TUNE", 0.f, -12.f, 12.f);

        page("EXCITER", {"contour", "bow", "blow", "strike", "flow", "mallet", "bowtim", "blowtim"});
        page("RESONATOR", {"striketim", "geometry", "bright", "damping", "position", "space", "signature", "model"});
        page("OUTPUT", {"level", "tune"});

        preset("INIT", {});
        preset("MARIMBA", {{"strike", 0.8f}, {"mallet", 0.3f}, {"geometry", 0.2f}, {"bright", 0.4f}, {"damping", 0.35f}, {"position", 0.25f}, {"space", 0.3f}});
        preset("BELL", {{"strike", 0.9f}, {"mallet", 0.8f}, {"striketim", 0.7f}, {"geometry", 0.65f}, {"bright", 0.8f}, {"damping", 0.78f}, {"position", 0.5f}, {"space", 0.65f}});
        preset("GLASS", {{"strike", 0.6f}, {"mallet", 0.9f}, {"geometry", 0.8f}, {"bright", 0.9f}, {"damping", 0.7f}, {"position", 0.6f}, {"space", 0.7f}});
        preset("PLUCK", {{"model", 1.f}, {"strike", 0.8f}, {"mallet", 0.55f}, {"geometry", 0.4f}, {"bright", 0.55f}, {"damping", 0.55f}, {"position", 0.2f}, {"space", 0.3f}});
        preset("HARP", {{"model", 2.f}, {"strike", 0.7f}, {"mallet", 0.5f}, {"geometry", 0.45f}, {"bright", 0.6f}, {"damping", 0.6f}, {"position", 0.35f}, {"space", 0.5f}});
        preset("BOWED", {{"contour", 0.8f}, {"bow", 0.8f}, {"strike", 0.f}, {"bowtim", 0.55f}, {"geometry", 0.3f}, {"bright", 0.45f}, {"damping", 0.5f}, {"space", 0.5f}});
        preset("FLUTE", {{"contour", 0.75f}, {"blow", 0.8f}, {"strike", 0.f}, {"flow", 0.6f}, {"blowtim", 0.55f}, {"geometry", 0.15f}, {"bright", 0.35f}, {"damping", 0.55f}, {"space", 0.45f}});
        preset("DRUM", {{"strike", 0.9f}, {"mallet", 0.1f}, {"geometry", 0.55f}, {"bright", 0.2f}, {"damping", 0.15f}, {"position", 0.7f}, {"space", 0.25f}});
        preset("GHOST", {{"bow", 0.5f}, {"blow", 0.4f}, {"strike", 0.f}, {"contour", 0.9f}, {"geometry", 0.9f}, {"bright", 0.7f}, {"damping", 0.85f}, {"space", 0.95f}, {"signature", 0.6f}});
        finish();
        apply(0);
        push();
    }

    void note_on(int note, int vel) override
    {
        for (int i = 0; i < n_; ++i)
            if (held_[i] == note) { memmove(held_ + i, held_ + i + 1, (size_t)(n_ - i - 1)); --n_; break; }
        if (n_ < 16) held_[n_++] = (uint8_t)note;
        strength_ = std::max(0.1f, vel / 127.f);
        retrigger_ = gate_;
        gate_ = true;
        pitch_ = (float)note;
    }
    void note_off(int note) override
    {
        for (int i = 0; i < n_; ++i)
            if (held_[i] == note) { memmove(held_ + i, held_ + i + 1, (size_t)(n_ - i - 1)); --n_; break; }
        if (n_ == 0) gate_ = false;
        else pitch_ = (float)held_[n_ - 1];                  // fall back to the key still held
    }
    void all_off() override { n_ = 0; gate_ = false; }
    void bend(float st) override { bend_ = st; }
    void changed(int) override { push(); }

    void render(float *l, float *r, int n) override
    {
        const float step = 32000.f / RATE;
        const float lvl = v("level") * 0.7f;
        for (int i = 0; i < n; ++i) {
            while (pos_ >= 1.f) {                                  // slide the window one source sample
                pos_ -= 1.f;
                if (avail_ == 0) refill();
                for (int k = 0; k < 3; ++k) { ml_[k] = ml_[k + 1]; mr_[k] = mr_[k + 1]; }
                ml_[3] = main_[16 - avail_];
                mr_[3] = aux_[16 - avail_];
                --avail_;
            }
            l[i] = hermite(ml_, pos_) * lvl;
            r[i] = hermite(mr_, pos_) * lvl;
            pos_ += step;
        }
    }

private:
    elements::Part part_;
    uint16_t reverb_[32768];
    float zero_[16], main_[16], aux_[16];
    float ml_[4] = {0, 0, 0, 0}, mr_[4] = {0, 0, 0, 0};
    float pos_ = 1.f;
    int avail_ = 0;
    uint8_t held_[16];
    int n_ = 0;
    bool gate_ = false, retrigger_ = false;
    float pitch_ = 69.f, strength_ = 0.8f, bend_ = 0.f;

    static float hermite(const float *y, float t)
    {
        float c0 = y[1], c1 = 0.5f * (y[2] - y[0]);
        float c2 = y[0] - 2.5f * y[1] + 2.f * y[2] - 0.5f * y[3];
        float c3 = 0.5f * (y[3] - y[0]) + 1.5f * (y[1] - y[2]);
        return ((c3 * t + c2) * t + c1) * t + c0;
    }

    void refill()
    {
        elements::PerformanceState s;
        s.gate = gate_ && !retrigger_;                             // drop the gate for one block to restrike
        s.note = pitch_ + bend_ + v("tune");
        s.modulation = 0.f;
        s.strength = strength_;
        retrigger_ = false;
        part_.Process(s, zero_, zero_, main_, aux_, 16);
        avail_ = 16;
    }

    void push()
    {
        elements::Patch *p = part_.mutable_patch();
        p->exciter_envelope_shape = v("contour");
        p->exciter_bow_level = v("bow");
        p->exciter_bow_timbre = v("bowtim");
        p->exciter_blow_level = v("blow");
        p->exciter_blow_meta = v("flow");
        p->exciter_blow_timbre = v("blowtim");
        p->exciter_strike_level = v("strike");
        p->exciter_strike_meta = v("mallet");
        p->exciter_strike_timbre = v("striketim");
        p->exciter_signature = v("signature");
        p->resonator_geometry = v("geometry");
        p->resonator_brightness = v("bright");
        p->resonator_damping = v("damping");
        p->resonator_position = v("position");
        p->space = v("space");
        part_.set_resonator_model((elements::ResonatorModel)(int)v("model"));
    }
};

}  // namespace

NM_MODULE(Modal)
