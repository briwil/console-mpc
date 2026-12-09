/* SCULPT: an S-4-style instrument for Console built on Clouds (Mutable Instruments, MIT): a sample becomes a cloud of
 * grains that the pads play in pitch. SOURCE: SAMPLE (from the library: push the wheel on its first page), RECORD (hold a
 * pad: the audio input is caught, as in CATCH; ERASE + a pad clears it), LIVE (the input, sculpted as it comes in: it
 * plays all the time, the pads transpose it) or CATCH (a CATCH pad's take, picked with CATCH PAD).
 *
 * Clouds runs at 32 kHz in blocks of 32 frames, stereo, 16-bit. Its recording buffer is sized to the sample and filled
 * with it once (LoadSample, a small addition to Clouds), then frozen: POSITION moves through the sample. The pads open
 * the grains (grain_gain, also added) and set their pitch; Clouds' reverb rings on after they let go. */
#include "../nm.h"
#include "clouds/dsp/granular_processor.h"
#include "clouds/dsp/fx/reverb.h"
#include "stmlib/dsp/filter.h"

#include <atomic>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <vector>
#include <sys/stat.h>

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

static void write_wav(const std::string &file, const std::vector<int16_t> &d)
{
    std::string tmp = file + ".tmp";
    for (size_t k = 1; k < file.size(); ++k)                  // (mkdir -p)
        if (file[k] == '/') { std::string dir = file.substr(0, k); mkdir(dir.c_str(), 0755); }
    FILE *f = fopen(tmp.c_str(), "wb");
    if (!f) return;
    uint32_t bytes = (uint32_t)(d.size() * 2), rate = 44100, br = rate * 4, v32;
    uint16_t v16;
    fwrite("RIFF", 1, 4, f); v32 = 36 + bytes; fwrite(&v32, 4, 1, f); fwrite("WAVEfmt ", 1, 8, f);
    v32 = 16; fwrite(&v32, 4, 1, f); v16 = 1; fwrite(&v16, 2, 1, f); v16 = 2; fwrite(&v16, 2, 1, f);
    fwrite(&rate, 4, 1, f); fwrite(&br, 4, 1, f); v16 = 4; fwrite(&v16, 2, 1, f); v16 = 16; fwrite(&v16, 2, 1, f);
    fwrite("data", 1, 4, f); fwrite(&bytes, 4, 1, f); fwrite(d.data(), 2, d.size(), f);
    fclose(f);
    rename(tmp.c_str(), file.c_str());
}

enum Source { SRC_SAMPLE, SRC_RECORD, SRC_LIVE, SRC_CATCH };

/* what a modulator can move (TARGET), by setting key */
static const char *const TARGETS[] = {"position", "size", "tune", "density", "texture", "spread", "feedback", "mix", "cutoff", "reso",
                                      "drive", "crush", "comp", "reverb", "decay", "tone", "width", "pan", "volume", "macro"};
static const char *const TARGET_NAMES[] = {"POSITION", "SIZE", "PITCH", "DENSITY", "TEXTURE", "SPREAD", "FEEDBACK", "MIX", "CUTOFF", "RESO",
                                           "DRIVE", "CRUSH", "COMP", "REVERB", "DECAY", "TONE", "WIDTH", "PAN", "VOLUME", "MACRO"};
constexpr int NT = sizeof TARGETS / sizeof TARGETS[0];
constexpr int MODS = 4;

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
        knob("mix", "MIX", 1.f);
        // FILTER: the filter, or (TUNED) resonators on the note's harmonics; then the color stage
        knob("cutoff", "CUTOFF", 1.f);
        knob("reso", "RESO", 0.2f);
        menu("tuned", "TUNED", {"OFF", "ON"});
        menu("ftype", "TYPE", {"LOW", "BAND", "HIGH"});
        knob("drive", "DRIVE", 0.f);
        knob("crush", "CRUSH", 0.f);
        knob("comp", "COMP", 0.f);
        knob("level", "LEVEL", 0.8f);
        // SPACE: the reverb, the pads' envelope, pan, volume
        knob("reverb", "REVERB", 0.3f);
        knob("decay", "DECAY", 0.5f);
        knob("tone", "TONE", 0.6f);
        knob("width", "WIDTH", 1.f);
        knob("attack", "ATTACK", 0.05f);
        knob("release", "RELEASE", 0.3f);
        knob("pan", "PAN", 0.5f);
        knob("volume", "VOLUME", 0.8f);
        menu("source", "SOURCE", {"SAMPLE", "RECORD", "LIVE", "CATCH"});
        menu("mode", "MODE", {"GRANULAR", "STRETCH", "LOOPING", "SPECTRAL"});
        whole("catchpad", "CATCH PAD", 1, 1, 16);
        knob("macro", "MACRO", 0.f);
        menu("freeze", "FREEZE", {"OFF", "ON"});
        page("SAMPLE", {"position", "size", "tune", "density", "texture", "spread", "feedback", "mix"});
        page("FILTER", {"cutoff", "reso", "tuned", "ftype", "drive", "crush", "comp", "level"});
        page("SPACE", {"reverb", "decay", "tone", "width", "attack", "release", "pan", "volume"});
        // MOD 1-4: a shape (WAVE, RANDOM, FOLLOW the sound's loudness, ADSR from the pads), its rate, depth and target
        static const int deftarget[MODS] = {0, 8, 1, 17};    // POSITION, CUTOFF, SIZE, PAN
        for (int k = 0; k < MODS; ++k) {
            char key[16];
            snprintf(key, sizeof key, "m%dshape", k + 1);  menu(key, "SHAPE", {"WAVE", "RANDOM", "FOLLOW", "ADSR"});
            snprintf(key, sizeof key, "m%drate", k + 1);   knob(key, "RATE", 0.3f);
            snprintf(key, sizeof key, "m%ddepth", k + 1);  whole(key, "DEPTH", 0, -100, 100);      // %
            snprintf(key, sizeof key, "m%dtarget", k + 1);
            menu(key, "TARGET", {"POSITION", "SIZE", "PITCH", "DENSITY", "TEXTURE", "SPREAD", "FEEDBACK", "MIX", "CUTOFF", "RESO",
                                 "DRIVE", "CRUSH", "COMP", "REVERB", "DECAY", "TONE", "WIDTH", "PAN", "VOLUME", "MACRO"}, deftarget[k]);   // (TARGETS, in order)
        }
        page("MORE", {"source", "mode", "catchpad", "macro", "freeze"});
        page("MOD 1-2", {"m1shape", "m1rate", "m1depth", "m1target", "m2shape", "m2rate", "m2depth", "m2target"});
        page("MOD 3-4", {"m3shape", "m3rate", "m3depth", "m3target", "m4shape", "m4rate", "m4depth", "m4target"});
        finish();
        source_i_ = index("source");
        reverb_.Init(reverb_buf_);
        for (auto &f : svf_) f.Init();
        for (auto &f : bank_) f.Init();
        init_processor(default_big_, sizeof default_big_, default_small_, sizeof default_small_, false);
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
    void all_off() override
    {
        n_ = 0; gate_ = false;
        std::lock_guard<std::mutex> g(mu_);
        if (recording_) stop_recording();
    }
    void bend(float st) override { bend_ = st; }

    void changed(int index) override
    {
        if (index == source_i_) source_changed();
    }

    /* sample: the library file (SOURCE SAMPLE). ui_take: where the RECORD take lives (the project's folder). ui_file: a file
       to use now (a CATCH pad's take). ui_recstart / ui_recstop: RECORD. ui_erase: the take off. */
    void extra_set(const char *key, const char *text) override
    {
        std::string t = text ? text : "";
        if (!strcmp(key, "sample")) {
            { std::lock_guard<std::mutex> g(mu_); if (t == sample_) return; sample_ = t; }
            if (src() == SRC_SAMPLE) load(t);
        } else if (!strcmp(key, "ui_take")) {
            { std::lock_guard<std::mutex> g(mu_); take_ = t; }
            if (src() == SRC_RECORD) load(exists(t) ? t : "");
        } else if (!strcmp(key, "ui_file")) {
            if (src() == SRC_CATCH) load(t);
        } else if (!strcmp(key, "ui_recstart")) {
            std::lock_guard<std::mutex> g(mu_);
            rec_.clear();
            rec_.reserve(44100 * 2 * 4);
            recording_ = true;
        } else if (!strcmp(key, "ui_recstop")) {
            std::lock_guard<std::mutex> g(mu_);
            if (recording_) stop_recording();
        } else if (!strcmp(key, "ui_erase")) {
            std::string take;
            { std::lock_guard<std::mutex> g(mu_); take = take_; recording_ = false; rec_.clear(); }
            if (!take.empty()) remove(take.c_str());
            load("");
        }
    }
    int extra_get(const char *key, char *buf, int len) override
    {
        std::string s;
        {
            std::lock_guard<std::mutex> g(mu_);
            char t[32];
            if (!strcmp(key, "sample")) s = sample_;
            else if (!strcmp(key, "ui_secs")) { snprintf(t, sizeof t, "%.2f", cur_ ? cur_->l.size() / CLOUDS_RATE : 0.f); s = t; }
            else if (!strcmp(key, "ui_rev")) { snprintf(t, sizeof t, "%d", rev_); s = t; }
            else if (!strcmp(key, "ui_wave")) {                    // the source as 96 peaks (two hex digits each), "" when there is none
                static const char *hx = "0123456789abcdef";
                if (cur_) {
                    size_t n = cur_->l.size();
                    for (int c = 0; c < 96; ++c) {
                        size_t a = n * c / 96, b = std::max(a + 1, n * (c + 1) / 96);
                        float pk = 0.f;
                        for (size_t i = a; i < b && i < n; i += std::max((size_t)1, (b - a) / 64))
                            pk = std::max(pk, std::max(fabsf(cur_->l[i]), fabsf(cur_->r[i])));
                        int q = std::min(255, (int)(pk * 255.f));
                        s += hx[q >> 4]; s += hx[q & 15];
                    }
                }
            }
            else if (!strcmp(key, "ui_mods")) { snprintf(t, sizeof t, "%.3f,%.3f,%.3f,%.3f", mod_[0], mod_[1], mod_[2], mod_[3]); s = t; }
            else if (!strcmp(key, "ui_full")) s = (cur_ || ready_ || busy_) ? "1" : "0";
            else if (!strcmp(key, "ui_rec")) { snprintf(t, sizeof t, "%.2f", recording_ ? rec_.size() / 2 / 44100.f : -1.f); s = t; }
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
        const int16_t *in = (nm::g_host && nm::g_host->mapped_memory)
            ? (const int16_t *)(nm::g_host->mapped_memory + nm::g_host->audio_in_offset) : nullptr;
        if (in) {
            std::unique_lock<std::mutex> g(mu_, std::try_to_lock);
            if (g.owns_lock() && recording_) {
                rec_.insert(rec_.end(), in, in + 2 * n);
                if (rec_.size() / 2 >= (size_t)(MAX_SECONDS * 44100)) stop_recording();
            }
        }
        live_ = src() == SRC_LIVE;
        if (live_ && in) {                                         // the input for Clouds (LIVE): kept until it is used
            for (int i = 0; i < n && fifo_n_ < FIFO; ++i) {
                fifo_[2 * fifo_n_] = in[2 * i] / 32768.f;
                fifo_[2 * fifo_n_ + 1] = in[2 * i + 1] / 32768.f;
                ++fifo_n_;
            }
        }
        const float lvl = 1.f;
        rs_.run(CLOUDS_RATE, l, r, n, [&](float *a, float *b) { refill(a, b); });
        for (int i = 0; i < n; ++i) { l[i] *= lvl; r[i] *= lvl; }
    }

private:
    static constexpr int FIFO = 4096;
    clouds::GranularProcessor p_;
    uint8_t default_big_[118784] = {}, default_small_[65408] = {};   // (until a sample is loaded, and for LIVE)
    std::unique_ptr<Loaded> cur_, ready_;
    bool clear_ = false, recording_ = false, busy_ = false, live_ = false, was_live_ = false;
    std::string sample_, take_, want_;
    std::vector<int16_t> rec_;
    std::mutex mu_;
    std::thread loader_;
    nm::Resample<BLOCK> rs_;
    clouds::ShortFrame in_[BLOCK] = {}, out_[BLOCK] = {};
    clouds::Reverb reverb_;
    uint16_t reverb_buf_[16384] = {};
    clouds::FloatFrame fx_[BLOCK];
    stmlib::Svf svf_[2], bank_[8];                        // the filter (L, R); TUNED: 4 harmonics x L, R
    float comp_env_ = 0.f, hold_l_ = 0.f, hold_r_ = 0.f, level_ = 0.f;
    float modsum_[NT] = {}, mod_[MODS] = {}, phase_[MODS] = {}, rnd_from_[MODS] = {}, rnd_to_[MODS] = {}, follow_[MODS] = {}, adsr_[MODS] = {};
    int stage_[MODS] = {};
    bool last_gate_ = false;
    int hold_n_ = 0;
    float fifo_[2 * FIFO];
    int fifo_n_ = 0;
    double fifo_pos_ = 0.0;
    uint8_t held_[16];
    int n_ = 0, source_i_ = 0, rev_ = 0;
    bool gate_ = false;
    float note_ = 60.f, vel_ = 0.8f, bend_ = 0.f, env_ = 0.f;

    int src() { return std::max(0, std::min(3, (int)v("source"))); }
    static bool exists(const std::string &p) { struct stat st; return !p.empty() && stat(p.c_str(), &st) == 0; }

    void source_changed()
    {
        switch (src()) {
        case SRC_SAMPLE: { std::string s; { std::lock_guard<std::mutex> g(mu_); s = sample_; } load(s); break; }
        case SRC_RECORD: { std::string t; { std::lock_guard<std::mutex> g(mu_); t = take_; } load(exists(t) ? t : ""); break; }
        default: load(""); break;                                  // LIVE: the input; CATCH: Console sends the pad's file
        }
    }

    /* the take (rec_, 44.1 kHz) becomes the source: the loading thread writes it to its file and makes it ready */
    void stop_recording()
    {
        recording_ = false;
        if (rec_.size() / 2 < 44100 / 4) { rec_.clear(); return; }     // a quick tap: nothing kept
        std::vector<int16_t> take;
        take.swap(rec_);
        std::string file = take_;
        want_ = file.empty() ? std::string("(take)") : file;
        busy_ = true;
        if (loader_.joinable()) loader_.detach();
        std::string want = want_;
        loader_ = std::thread([this, take = std::move(take), file, want]() mutable {
            if (!file.empty()) write_wav(file, take);
            std::unique_ptr<Loaded> s(new Loaded);
            size_t frames = take.size() / 2, n = (size_t)(frames * CLOUDS_RATE / 44100.0);
            s->l.resize(n); s->r.resize(n);
            for (size_t k = 0; k < n; ++k) {
                double at = k * 44100.0 / CLOUDS_RATE;
                size_t i = (size_t)at, j = std::min(i + 1, frames - 1);
                float t = (float)(at - i);
                s->l[k] = (take[2 * i] + (take[2 * j] - take[2 * i]) * t) / 32768.f;
                s->r[k] = (take[2 * i + 1] + (take[2 * j + 1] - take[2 * i + 1]) * t) / 32768.f;
            }
            ready(std::move(s), want);
        });
    }

    void ready(std::unique_ptr<Loaded> s, const std::string &want)
    {
        size_t per = (s->l.size() + ::kInterpolationTail + 64) * 2;   // 16-bit, one channel
        per = (per + 3) & ~(size_t)3;
        s->small.assign(per, 0);
        s->big.assign(per + WORKSPACE, 0);
        std::lock_guard<std::mutex> g(mu_);
        busy_ = false;
        if (want == want_) ready_ = std::move(s);
    }

    /* a file becomes the source ("": none) */
    void load(const std::string &path)
    {
        {
            std::lock_guard<std::mutex> g(mu_);
            want_ = path;
            if (path.empty()) { clear_ = true; ready_.reset(); busy_ = false; return; }
            busy_ = true;
        }
        if (loader_.joinable()) loader_.detach();
        loader_ = std::thread([this, path] {
            std::unique_ptr<Loaded> s(new Loaded);
            s->path = path;
            if (!read_wav(path, s->l, s->r)) {
                fprintf(stderr, "SCULPT: can't read %s\n", path.c_str());
                std::lock_guard<std::mutex> g(mu_);
                if (want_ == path) { busy_ = false; clear_ = true; }
                return;
            }
            ready(std::move(s), path);
        });
    }

    void init_processor(void *big, size_t big_n, void *small, size_t small_n, bool live)
    {
        memset((void *)&p_, 0, sizeof p_);                   // (the firmware relies on zeroed static memory: silence_ and the rest)
        p_.Init(big, big_n, small, small_n);
        p_.set_quality(0);                                   // stereo, 16-bit
        p_.set_playback_mode(mode(live));
        p_.Prepare();
    }

    clouds::PlaybackMode mode(bool live)
    {
        static const clouds::PlaybackMode m[4] = {clouds::PLAYBACK_MODE_GRANULAR, clouds::PLAYBACK_MODE_STRETCH,
                                                  clouds::PLAYBACK_MODE_LOOPING_DELAY, clouds::PLAYBACK_MODE_SPECTRAL};
        int k = std::max(0, std::min(3, (int)v("mode")));
        if (k == 3 && !live) k = 0;                          // (SPECTRAL works on the input as it comes: LIVE only)
        return m[k];
    }

    void take_new_sample()
    {
        std::unique_lock<std::mutex> g(mu_, std::try_to_lock);
        if (!g.owns_lock()) return;
        bool live = src() == SRC_LIVE;
        if (clear_ || live != was_live_) {
            clear_ = false;
            was_live_ = live;
            cur_.reset();
            ++rev_;
            init_processor(default_big_, sizeof default_big_, default_small_, sizeof default_small_, live);
        }
        if (!ready_ || live) return;
        cur_ = std::move(ready_);
        ++rev_;
        init_processor(cur_->big.data(), cur_->big.size(), cur_->small.data(), cur_->small.size(), false);
        p_.LoadSample(cur_->l.data(), cur_->r.data(), (int32_t)cur_->l.size());
    }

    static float sq(float x) { return x * x; }

    /* a setting with what the modulators add to it (PITCH: +-24 semitones at full depth) */
    float e(const char *key)
    {
        for (int i = 0; i < NT; ++i)
            if (!strcmp(TARGETS[i], key)) {
                if (i == 2) return std::max(-48.f, std::min(48.f, v(key) + modsum_[i] * 24.f));
                return std::max(0.f, std::min(1.f, v(key) + modsum_[i]));
            }
        return v(key);
    }

    /* the four modulators, once a block (1 ms) */
    void modulate()
    {
        const float blk = BLOCK / CLOUDS_RATE;
        for (float &m : modsum_) m = 0.f;
        bool edge = gate_ && !last_gate_;
        last_gate_ = gate_;
        for (int k = 0; k < MODS; ++k) {
            char key[16];
            snprintf(key, sizeof key, "m%dshape", k + 1);  int shape = (int)v(key);
            snprintf(key, sizeof key, "m%drate", k + 1);   float r = v(key);
            snprintf(key, sizeof key, "m%ddepth", k + 1);  float d = v(key) / 100.f;
            snprintf(key, sizeof key, "m%dtarget", k + 1); int t = std::max(0, std::min(NT - 1, (int)v(key)));
            float hz = 0.05f * powf(2.f, r * 9.f);          // 0.05 Hz (20 s) up to 25 Hz
            float &ph = phase_[k], val = 0.f;
            switch (shape) {
            case 0:                                          // WAVE: a sine
                ph += hz * blk; if (ph >= 1.f) ph -= 1.f;
                val = sinf(6.2831853f * ph);
                break;
            case 1:                                          // RANDOM: a new value each cycle, glided to
                ph += hz * blk;
                if (ph >= 1.f) { ph -= 1.f; rnd_from_[k] = rnd_to_[k]; rnd_to_[k] = (float)rand() / RAND_MAX * 2.f - 1.f; }
                { float x = ph * ph * (3.f - 2.f * ph); val = rnd_from_[k] + (rnd_to_[k] - rnd_from_[k]) * x; }
                break;
            case 2: {                                        // FOLLOW: the sound's loudness (RATE: how quickly it follows)
                float tau = 0.005f + (1.f - r) * 0.5f;
                follow_[k] += (std::min(1.f, level_ * 4.f) - follow_[k]) * (1.f - expf(-blk / tau));
                val = follow_[k];
                break;
            }
            default: {                                       // ADSR: from the pads (RATE: faster)
                float tm = 0.003f + sq(1.f - r) * 2.f;
                if (edge) stage_[k] = 1;
                if (!gate_) stage_[k] = stage_[k] ? 3 : 0;
                float &a = adsr_[k];
                if (stage_[k] == 1) { a += blk / tm; if (a >= 1.f) { a = 1.f; stage_[k] = 2; } }
                else if (stage_[k] == 2) a += (0.6f - a) * (1.f - expf(-blk / tm));
                else a += (0.f - a) * (1.f - expf(-blk / (tm * 2.f)));
                val = a;
                break;
            }
            }
            mod_[k] = val;
            modsum_[t] += d * val;
        }
    }

    /* FILTER: low / band / high with resonance; TUNED: four resonators on the playing note's harmonics instead */
    void filter(float transpose)
    {
        const float cut = e("cutoff"), res = e("reso");
        if ((int)v("tuned")) {
            float note = 60.f + transpose + e("tune");
            float f0 = 440.f * powf(2.f, (note - 69.f) / 12.f) / CLOUDS_RATE;
            float q = 4.f + res * 60.f;
            for (int h = 0; h < 4; ++h) {
                float f = std::min(0.45f, f0 * (h + 1));
                bank_[2 * h].set_f_q<stmlib::FREQUENCY_FAST>(f, q);
                bank_[2 * h + 1].set(bank_[2 * h]);
            }
            float tilt = 0.25f + cut * 0.75f;                 // CUTOFF: how much of the upper harmonics
            for (int i = 0; i < BLOCK; ++i) {
                float l = 0.f, r = 0.f, w = 1.f;
                for (int h = 0; h < 4; ++h, w *= tilt) {
                    l += w * bank_[2 * h].Process<stmlib::FILTER_MODE_BAND_PASS>(fx_[i].l);
                    r += w * bank_[2 * h + 1].Process<stmlib::FILTER_MODE_BAND_PASS>(fx_[i].r);
                }
                const float g = (1.5f + res * 2.f) * 0.35f;     // (about as loud as the plain cloud)
                fx_[i].l = l * g;
                fx_[i].r = r * g;
            }
            return;
        }
        const int type = (int)v("ftype");
        if (type == 0 && cut > 0.995f) return;               // (wide open: nothing to do)
        float f = 20.f * powf(2.f, cut * 10.f) / CLOUDS_RATE;
        f = std::min(0.45f, std::max(0.0005f, f));
        svf_[0].set_f_q<stmlib::FREQUENCY_FAST>(f, 0.5f + res * 14.f);
        svf_[1].set(svf_[0]);
        for (int i = 0; i < BLOCK; ++i) {
            if (type == 0) {
                fx_[i].l = svf_[0].Process<stmlib::FILTER_MODE_LOW_PASS>(fx_[i].l);
                fx_[i].r = svf_[1].Process<stmlib::FILTER_MODE_LOW_PASS>(fx_[i].r);
            } else if (type == 1) {
                fx_[i].l = svf_[0].Process<stmlib::FILTER_MODE_BAND_PASS>(fx_[i].l);
                fx_[i].r = svf_[1].Process<stmlib::FILTER_MODE_BAND_PASS>(fx_[i].r);
            } else {
                fx_[i].l = svf_[0].Process<stmlib::FILTER_MODE_HIGH_PASS>(fx_[i].l);
                fx_[i].r = svf_[1].Process<stmlib::FILTER_MODE_HIGH_PASS>(fx_[i].r);
            }
        }
    }

    /* COLOR: DRIVE (soft clipping), CRUSH (fewer bits, a lower rate), COMP (squashed and made up) */
    void color(float m)
    {
        const float drive = std::min(1.f, e("drive") + 0.25f * m), crush = e("crush"), comp = e("comp");
        if (drive > 0.001f) {
            const float g = 1.f + drive * 24.f, make = 1.f / (1.f + drive * 3.f);
            for (int i = 0; i < BLOCK; ++i) {
                fx_[i].l = stmlib::SoftClip(fx_[i].l * g) * (1.f + drive) * make * 1.5f;
                fx_[i].r = stmlib::SoftClip(fx_[i].r * g) * (1.f + drive) * make * 1.5f;
            }
        }
        if (crush > 0.001f) {
            const float levels = powf(2.f, 15.f - crush * 12.f);   // 15 bits down to 3
            const int hold = 1 + (int)(crush * crush * 15.f);       // 32 kHz down to 2 kHz
            for (int i = 0; i < BLOCK; ++i) {
                if (hold_n_ <= 0) {
                    hold_l_ = roundf(fx_[i].l * levels) / levels;
                    hold_r_ = roundf(fx_[i].r * levels) / levels;
                    hold_n_ = hold;
                }
                --hold_n_;
                fx_[i].l = hold_l_;
                fx_[i].r = hold_r_;
            }
        }
        if (comp > 0.001f) {
            const float thr = 0.25f - comp * 0.2f, ratio = 1.f + comp * 9.f, make = 1.f + comp * 2.f;
            for (int i = 0; i < BLOCK; ++i) {
                float x = std::max(fabsf(fx_[i].l), fabsf(fx_[i].r));
                comp_env_ += (x - comp_env_) * (x > comp_env_ ? 0.05f : 0.0005f);
                float g = comp_env_ > thr ? (thr + (comp_env_ - thr) / ratio) / comp_env_ : 1.f;
                fx_[i].l *= g * make;
                fx_[i].r *= g * make;
            }
        }
    }

    /* SPACE: the reverb (Clouds' own, here after the filter and the color) and the stereo width */
    void space(float m)
    {
        const float amt = std::min(1.f, e("reverb") + 0.4f * m);
        if (amt > 0.001f) {
            reverb_.set_amount(amt * 0.6f);
            reverb_.set_diffusion(0.7f);
            reverb_.set_time(0.35f + 0.63f * e("decay"));
            reverb_.set_input_gain(0.2f);
            reverb_.set_lp(0.3f + 0.67f * e("tone"));
            reverb_.Process(fx_, BLOCK);
        }
        const float w = e("width");
        if (w < 0.999f) {
            for (int i = 0; i < BLOCK; ++i) {
                float mid = 0.5f * (fx_[i].l + fx_[i].r), side = 0.5f * (fx_[i].l - fx_[i].r) * w;
                fx_[i].l = mid + side;
                fx_[i].r = mid - side;
            }
        }
    }

    void refill(float *a, float *b)
    {
        modulate();
        const bool live = live_;
        if (live) {                                          // 32 frames of the input at 32 kHz (from 44.1 kHz)
            const double step = 44100.0 / CLOUDS_RATE;
            for (int i = 0; i < BLOCK; ++i) {
                int k = (int)fifo_pos_;
                float t = (float)(fifo_pos_ - k), l = 0.f, r = 0.f;
                if (k + 1 < fifo_n_) {
                    l = fifo_[2 * k] + (fifo_[2 * k + 2] - fifo_[2 * k]) * t;
                    r = fifo_[2 * k + 1] + (fifo_[2 * k + 3] - fifo_[2 * k + 1]) * t;
                }
                in_[i].l = (int16_t)std::max(-32767.f, std::min(32767.f, l * 32767.f));
                in_[i].r = (int16_t)std::max(-32767.f, std::min(32767.f, r * 32767.f));
                fifo_pos_ += step;
            }
            int used = std::min((int)fifo_pos_, fifo_n_);
            if (used > 0) {
                memmove(fifo_, fifo_ + 2 * used, sizeof(float) * 2 * (size_t)(fifo_n_ - used));
                fifo_n_ -= used;
                fifo_pos_ -= used;
            }
        } else {
            memset(in_, 0, sizeof in_);
        }
        p_.set_playback_mode(mode(live));
        p_.Prepare();
        clouds::Parameters *q = p_.mutable_parameters();
        q->position = e("position");
        q->size = e("size");
        float transpose = live ? (n_ ? note_ - 60.f : 0.f) : note_ - 60.f;
        q->pitch = std::max(-48.f, std::min(48.f, transpose + e("tune") + bend_));
        q->density = e("density");
        q->texture = e("texture");
        q->stereo_spread = e("spread");
        const float m = e("macro");                          // MACRO: denser, rougher, wider, more feedback and reverb at once
        q->density = std::min(1.f, q->density + 0.3f * m);
        q->texture = std::min(1.f, q->texture + 0.3f * m);
        q->size = std::min(1.f, q->size + 0.2f * m);
        q->dry_wet = e("mix");
        q->feedback = std::min(1.f, e("feedback") + 0.3f * m);
        q->reverb = 0.f;                                     // (SCULPT's own reverb comes after the filter and the color)
        q->freeze = !live || (int)v("freeze");               // (a sample is in the buffer: nothing is recorded over it; LIVE: FREEZE holds it)
        q->trigger = false;
        q->gate = gate_;
        // the pads: a quick attack, a short release on the grains (the reverb rings on). LIVE: always on.
        const float target = live ? 1.f : (gate_ && cur_ ? vel_ : 0.f);
        const float att = 0.001f + sq(v("attack")) * 2.f, rel = 0.01f + sq(v("release")) * 4.f;   // seconds
        const float blk = BLOCK / CLOUDS_RATE;
        env_ += (target - env_) * (1.f - expf(-blk / (target > env_ ? att : rel)));
        p_.grain_gain = env_;
        p_.Process(in_, out_, BLOCK);
        for (int i = 0; i < BLOCK; ++i) {
            fx_[i].l = out_[i].l / 32768.f;
            fx_[i].r = out_[i].r / 32768.f;
        }
        { float sum = 0.f; for (int i = 0; i < BLOCK; ++i) sum += fx_[i].l * fx_[i].l + fx_[i].r * fx_[i].r; level_ = sqrtf(sum / (2 * BLOCK)); }
        filter(transpose);
        color(m);
        space(m);
        const float vol = e("volume") * v("level") * 3.2f, pan = e("pan");
        const float gl = vol * cosf(pan * 1.5707963f) * 1.41421f, gr = vol * sinf(pan * 1.5707963f) * 1.41421f;
        for (int i = 0; i < BLOCK; ++i) {
            a[i] = fx_[i].l * gl;
            b[i] = fx_[i].r * gr;
        }
    }
};

}  // namespace

NM_MODULE(Sculpt)
