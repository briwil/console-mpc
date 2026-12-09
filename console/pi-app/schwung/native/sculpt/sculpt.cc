/* SCULPT: an S-4-style instrument for Console built on Clouds (Mutable Instruments, MIT): a sample becomes a cloud of
 * grains that the pads play in pitch. Step 1: the source is a sample from the library (push the wheel on its first
 * page); the cloud's settings, its mode (GRANULAR, STRETCH, LOOPING) and a short envelope on the pads.
 *
 * Clouds runs at 32 kHz in blocks of 32 frames, stereo, 16-bit. Its recording buffer is sized to the sample and filled
 * with it once (LoadSample, a small addition to Clouds), then frozen: POSITION moves through the sample. The pads open
 * the grains (grain_gain, also added) and set their pitch; Clouds' reverb rings on after they let go. */
#include "../nm.h"
#include "clouds/dsp/granular_processor.h"

#include <atomic>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

namespace {

using nm::Synth;

constexpr float CLOUDS_RATE = 32000.f;
constexpr int BLOCK = 32;
constexpr int MAX_SECONDS = 30;
constexpr size_t WORKSPACE = 118784 - 65408;          // Clouds' FX workspace in the large buffer (as on the module)

struct Loaded {                                        // a sample read and made ready by the loading thread
    std::vector<float> l, r;                           // 32 kHz
    std::vector<uint8_t> big, small;                   // Clouds' two buffers, sized for it
    std::string path;
};

static uint32_t rd32(const uint8_t *p) { return p[0] | (p[1] << 8) | (p[2] << 16) | ((uint32_t)p[3] << 24); }
static uint16_t rd16(const uint8_t *p) { return (uint16_t)(p[0] | (p[1] << 8)); }

/* A WAV file (PCM 8/16/24/32 bit or 32-bit float, any channels, any rate) as stereo floats at 32 kHz, at most MAX_SECONDS. */
static bool read_wav(const std::string &file, std::vector<float> &L, std::vector<float> &R)
{
    FILE *f = fopen(file.c_str(), "rb");
    if (!f) return false;
    std::vector<uint8_t> data;
    uint8_t buf[65536];
    size_t got;
    while ((got = fread(buf, 1, sizeof buf, f)) > 0 && data.size() < (size_t)200 << 20) data.insert(data.end(), buf, buf + got);
    fclose(f);
    if (data.size() < 12 || memcmp(data.data(), "RIFF", 4) || memcmp(data.data() + 8, "WAVE", 4)) return false;
    int fmt = 0, ch = 0, bits = 0;
    uint32_t rate = 0;
    const uint8_t *pcm = nullptr;
    size_t pcm_n = 0;
    for (size_t pos = 12; pos + 8 <= data.size();) {
        const uint8_t *c = data.data() + pos;
        uint32_t size = rd32(c + 4);
        const uint8_t *body = c + 8;
        size_t room = data.size() - pos - 8;
        if (!memcmp(c, "fmt ", 4) && size >= 16 && room >= 16) {
            fmt = rd16(body); ch = rd16(body + 2); rate = rd32(body + 4); bits = rd16(body + 14);
            if (fmt == 0xFFFE && size >= 26 && room >= 26) fmt = rd16(body + 24);
        } else if (!memcmp(c, "data", 4)) {
            pcm = body;
            pcm_n = std::min((size_t)size, room);
        }
        pos += 8 + (size_t)size + (size & 1);
    }
    if (!pcm || ch < 1 || rate < 1000 || !(fmt == 1 || (fmt == 3 && bits == 32))) return false;
    int bps = bits / 8;
    if (bps < 1 || bps > 4) return false;
    size_t frames = pcm_n / (size_t)(bps * ch);
    if (!frames) return false;
    auto sample = [&](size_t i, int c) -> float {
        const uint8_t *p = pcm + (i * ch + c) * bps;
        if (fmt == 3) { float x; memcpy(&x, p, 4); return x; }
        switch (bps) {
        case 1: return (p[0] - 128) / 128.f;
        case 2: return (int16_t)rd16(p) / 32768.f;
        case 3: return (int32_t)((p[0] << 8) | (p[1] << 16) | ((uint32_t)p[2] << 24)) / 2147483648.f;
        default: return (int32_t)rd32(p) / 2147483648.f;
        }
    };
    double step = (double)rate / CLOUDS_RATE;
    size_t n = std::min((size_t)(frames / step), (size_t)(MAX_SECONDS * CLOUDS_RATE));
    if (n < BLOCK) return false;
    L.resize(n); R.resize(n);
    for (size_t k = 0; k < n; ++k) {
        double at = k * step;
        size_t i = (size_t)at;
        float t = (float)(at - i);
        size_t j = std::min(i + 1, frames - 1);
        int cr = ch > 1 ? 1 : 0;
        L[k] = sample(i, 0) + (sample(j, 0) - sample(i, 0)) * t;
        R[k] = sample(i, cr) + (sample(j, cr) - sample(i, cr)) * t;
    }
    return true;
}

class Sculpt : public Synth {
public:
    Sculpt()
    {
        knob("position", "POSITION", 0.35f);
        knob("size", "SIZE", 0.5f);
        whole("tune", "PITCH", 0, -24, 24);
        knob("density", "DENSITY", 0.7f);
        knob("texture", "TEXTURE", 0.5f);
        knob("spread", "SPREAD", 0.5f);
        knob("feedback", "FEEDBACK", 0.f);
        knob("reverb", "REVERB", 0.3f);
        menu("mode", "MODE", {"GRANULAR", "STRETCH", "LOOPING"});
        knob("level", "LEVEL", 0.8f);
        page("SAMPLE", {"position", "size", "tune", "density", "texture", "spread", "feedback", "reverb"});
        page("MORE", {"mode", "level"});
        finish();

        init_processor(default_big_, sizeof default_big_, default_small_, sizeof default_small_);
    }

    ~Sculpt() override
    {
        if (loader_.joinable()) loader_.join();
    }

    void note_on(int note, int vel) override
    {
        for (int i = 0; i < n_; ++i)
            if (held_[i] == note) { memmove(held_ + i, held_ + i + 1, (size_t)(n_ - i - 1)); --n_; break; }
        if (n_ < 16) held_[n_++] = (uint8_t)note;
        note_ = (float)note;
        vel_ = std::max(0.1f, vel / 127.f);
        gate_ = true;
    }
    void note_off(int note) override
    {
        for (int i = 0; i < n_; ++i)
            if (held_[i] == note) { memmove(held_ + i, held_ + i + 1, (size_t)(n_ - i - 1)); --n_; break; }
        if (n_ == 0) gate_ = false;
        else note_ = (float)held_[n_ - 1];
    }
    void all_off() override { n_ = 0; gate_ = false; }
    void bend(float st) override { bend_ = st; }

    /* "sample": a file to load (Console's sample browser sets it, as for MrSample) */
    void extra_set(const char *key, const char *text) override
    {
        if (strcmp(key, "sample") != 0) return;
        std::string path = text ? text : "";
        {
            std::lock_guard<std::mutex> g(mu_);
            if (path == path_) return;
            path_ = path;
        }
        if (loader_.joinable()) loader_.join();
        if (path.empty()) {
            std::lock_guard<std::mutex> g(mu_);
            clear_ = true;
            return;
        }
        loader_ = std::thread([this, path] {
            std::unique_ptr<Loaded> s(new Loaded);
            s->path = path;
            if (!read_wav(path, s->l, s->r)) {
                fprintf(stderr, "SCULPT: can't read %s\n", path.c_str());
                return;
            }
            size_t per = (s->l.size() + ::kInterpolationTail + 64) * 2;   // 16-bit, one channel
            per = (per + 3) & ~(size_t)3;
            s->small.assign(per, 0);
            s->big.assign(per + WORKSPACE, 0);
            std::lock_guard<std::mutex> g(mu_);
            if (path == path_) ready_ = std::move(s);
        });
    }
    int extra_get(const char *key, char *buf, int len) override
    {
        std::string s;
        {
            std::lock_guard<std::mutex> g(mu_);
            if (!strcmp(key, "sample")) s = path_;
            else if (!strcmp(key, "ui_secs")) { char t[32]; snprintf(t, sizeof t, "%.2f", cur_ ? cur_->l.size() / CLOUDS_RATE : 0.f); s = t; }
            else return -1;
        }
        int n = (int)std::min((size_t)len - 1, s.size());
        memcpy(buf, s.data(), (size_t)n);
        buf[n] = 0;
        return n;
    }

    void render(float *l, float *r, int n) override
    {
        take_new_sample();
        const float lvl = v("level");
        rs_.run(CLOUDS_RATE, l, r, n, [&](float *a, float *b) { refill(a, b); });
        for (int i = 0; i < n; ++i) { l[i] *= lvl; r[i] *= lvl; }
    }

private:
    clouds::GranularProcessor p_;
    uint8_t default_big_[118784] = {}, default_small_[65408] = {};   // (until a sample is loaded)
    std::unique_ptr<Loaded> cur_, ready_;
    bool clear_ = false;
    std::string path_;
    std::mutex mu_;
    std::thread loader_;
    nm::Resample<BLOCK> rs_;
    clouds::ShortFrame in_[BLOCK] = {}, out_[BLOCK] = {};
    uint8_t held_[16];
    int n_ = 0;
    bool gate_ = false;
    float note_ = 60.f, vel_ = 0.8f, bend_ = 0.f, env_ = 0.f;

    void init_processor(void *big, size_t big_n, void *small, size_t small_n)
    {
        memset((void *)&p_, 0, sizeof p_);                   // (the firmware relies on zeroed static memory: silence_ and the rest)
        p_.Init(big, big_n, small, small_n);
        p_.set_quality(0);                                   // stereo, 16-bit
        p_.set_playback_mode(mode());
        p_.Prepare();
    }

    clouds::PlaybackMode mode()
    {
        static const clouds::PlaybackMode m[3] = {clouds::PLAYBACK_MODE_GRANULAR, clouds::PLAYBACK_MODE_STRETCH,
                                                  clouds::PLAYBACK_MODE_LOOPING_DELAY};
        int k = std::max(0, std::min(2, (int)v("mode")));
        return m[k];
    }

    void take_new_sample()
    {
        std::unique_lock<std::mutex> g(mu_, std::try_to_lock);
        if (!g.owns_lock()) return;
        if (clear_) {
            clear_ = false;
            cur_.reset();
            init_processor(default_big_, sizeof default_big_, default_small_, sizeof default_small_);
        }
        if (!ready_) return;
        cur_ = std::move(ready_);
        init_processor(cur_->big.data(), cur_->big.size(), cur_->small.data(), cur_->small.size());
        p_.LoadSample(cur_->l.data(), cur_->r.data(), (int32_t)cur_->l.size());
    }

    void refill(float *a, float *b)
    {
        p_.set_playback_mode(mode());
        p_.Prepare();
        clouds::Parameters *q = p_.mutable_parameters();
        q->position = v("position");
        q->size = v("size");
        q->pitch = std::max(-48.f, std::min(48.f, note_ - 60.f + v("tune") + bend_));
        q->density = v("density");
        q->texture = v("texture");
        q->dry_wet = 1.f;
        q->stereo_spread = v("spread");
        q->feedback = v("feedback");
        q->reverb = v("reverb");
        q->freeze = true;                                    // (the buffer holds the sample: nothing is recorded over it)
        q->trigger = false;
        q->gate = gate_;
        // the pads: a quick attack, a short release on the grains (the reverb rings on)
        const float target = gate_ && cur_ ? vel_ : 0.f;
        const float k = target > env_ ? 0.15f : 0.01f;     // per 1 ms block: ~6 ms up, ~100 ms down
        env_ += (target - env_) * k;
        p_.grain_gain = env_;
        p_.Process(in_, out_, BLOCK);
        for (int i = 0; i < BLOCK; ++i) {
            a[i] = out_[i].l / 32768.f;
            b[i] = out_[i].r / 32768.f;
        }
    }
};

}  // namespace

NM_MODULE(Sculpt)
