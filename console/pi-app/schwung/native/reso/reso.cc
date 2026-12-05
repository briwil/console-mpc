/* RESO: a sound generator for Console built on Rings' resonator engine (Mutable Instruments, MIT).
 * Plucked and struck resonators: modal bodies, strings, sympathetic strings, an FM voice. Up to four notes at once. */
#include "../nm.h"
#include "rings/dsp/part.h"

namespace {

using nm::Synth;

class Reso : public Synth {
public:
    Reso()
    {
        memset(reverb_, 0, sizeof reverb_);
        memset((void *)&part_, 0, sizeof part_);                   // (the firmware relies on zeroed static memory)
        part_.Init(reverb_);
        memset(zero_, 0, sizeof zero_);

        menu("model", "MODEL", {"MODAL", "SYMPATHETIC", "STRING", "FM", "CHORD STRINGS", "STRING+VERB"});
        knob("structure", "STRUCTURE", 0.25f);
        knob("bright", "BRIGHTNESS", 0.5f);
        knob("damping", "DAMPING", 0.5f);
        knob("position", "POSITION", 0.5f);
        whole("poly", "VOICES", 4, 1, 4);
        whole("chord", "CHORD", 0, 0, 10);
        knob("fm", "DETUNE", 0.f, -12.f, 12.f);
        knob("level", "LEVEL", 0.8f);
        knob("tune", "TUNE", 0.f, -12.f, 12.f);

        page("RESONATOR", {"model", "structure", "bright", "damping", "position", "poly", "chord", "fm"});
        page("OUTPUT", {"level", "tune"});

        preset("INIT", {});
        preset("MARIMBA", {{"structure", 0.2f}, {"bright", 0.45f}, {"damping", 0.6f}, {"position", 0.35f}});
        preset("BELL", {{"structure", 0.62f}, {"bright", 0.75f}, {"damping", 0.8f}, {"position", 0.6f}});
        preset("GLASS", {{"structure", 0.85f}, {"bright", 0.9f}, {"damping", 0.7f}, {"position", 0.3f}});
        preset("GUITAR", {{"model", 2.f}, {"structure", 0.3f}, {"bright", 0.55f}, {"damping", 0.6f}, {"position", 0.2f}});
        preset("HARP", {{"model", 2.f}, {"structure", 0.55f}, {"bright", 0.65f}, {"damping", 0.7f}, {"position", 0.4f}});
        preset("SITAR", {{"model", 1.f}, {"structure", 0.4f}, {"bright", 0.6f}, {"damping", 0.55f}, {"position", 0.25f}, {"chord", 3.f}});
        preset("DRONE", {{"model", 4.f}, {"structure", 0.5f}, {"bright", 0.5f}, {"damping", 0.9f}, {"position", 0.5f}, {"chord", 4.f}, {"poly", 2.f}});
        preset("FM PLUCK", {{"model", 3.f}, {"structure", 0.4f}, {"bright", 0.6f}, {"damping", 0.5f}, {"position", 0.5f}});
        preset("ROOM", {{"model", 5.f}, {"structure", 0.35f}, {"bright", 0.55f}, {"damping", 0.75f}, {"position", 0.4f}});
        finish();
        apply(0);
    }

    void note_on(int note, int vel) override
    {
        pitch_ = (float)note;
        strum_ = true;
        if (vel > 0) accent_ = std::max(0.2f, vel / 127.f);
    }
    void note_off(int) override {}
    void all_off() override {}
    void bend(float st) override { bend_ = st; }
    void changed(int) override { push(); }

    void render(float *l, float *r, int n) override
    {
        const float lvl = v("level") * gain_;
        rs_.run(48000.f, l, r, n, [&](float *a, float *b) { refill(a, b); });
        for (int i = 0; i < n; ++i) { l[i] *= lvl; r[i] *= lvl; }
    }

private:
    rings::Part part_;
    rings::Patch patch_;
    uint16_t reverb_[32768];
    float zero_[24];
    nm::Resample<24> rs_;
    float pitch_ = 60.f, bend_ = 0.f, accent_ = 0.8f;
    float gain_ = 0.9f;
    bool strum_ = false;

    void refill(float *out, float *aux)
    {
        rings::PerformanceState s;
        s.strum = strum_;
        s.internal_exciter = true;
        s.internal_strum = false;
        s.internal_note = false;
        s.tonic = 0.f;
        s.note = pitch_ + bend_ + v("tune");
        s.fm = v("fm");
        s.chord = (int32_t)v("chord");
        strum_ = false;
        part_.Process(s, patch_, zero_, out, aux, 24);
    }

    void push()
    {
        patch_.structure = v("structure");
        patch_.brightness = v("bright");
        patch_.damping = v("damping");
        patch_.position = v("position");
        part_.set_polyphony((int)v("poly"));
        part_.set_model((rings::ResonatorModel)(int)v("model"));
    }
};

}  // namespace

NM_MODULE(Reso)
