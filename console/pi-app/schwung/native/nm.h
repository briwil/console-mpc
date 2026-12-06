/* nm.h: the glue Console's own synth modules share (modal, reso, chipfm).
 *
 * A module here is a Schwung sound generator (plugin API v2, ../plugin_api_v1.h) written in C++ against
 * this small base class, so Console loads it exactly as it loads the ones from Schwung's catalog
 * (libschwunghost.so, modules.py): its settings come from chain_params, its pages from ui_hierarchy, its
 * keys are notes, its presets are the "preset" menu. A module declares its settings, its pages and its
 * presets, and says how to play and render; everything else is here.
 *
 *   class MySynth : public nm::Synth {
 *       MySynth() { knob("tone", "TONE", 0.5f); page("SOUND", {"tone"}); preset("INIT", {{"tone", 0.5f}}); }
 *       void note_on(int note, int vel) override; void note_off(int note) override; void all_off() override;
 *       void render(float *l, float *r, int n) override;     // n <= 128 frames at 44.1 kHz
 *   };
 *   NM_MODULE(MySynth)
 */
#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <initializer_list>
#include <string>
#include <utility>
#include <vector>

#include <cstddef>
#define _Static_assert static_assert   /* the C header uses the C11 spelling */
#include "../plugin_api_v1.h"
#undef _Static_assert

namespace nm {

static const host_api_v1_t *g_host = nullptr;                 // what Console's module host gave at start-up (the audio input block lives in its mapped memory)

enum Kind { FLOAT, INT, ENUM };

struct Param {
    std::string key, name;
    Kind kind;
    float lo, hi, def, step;
    std::vector<std::string> opts;
};

struct Page {
    std::string name;
    std::vector<std::string> keys;
};

struct Preset {
    std::string name;
    std::vector<std::pair<std::string, float>> values;       // settings not listed go back to their defaults
};

class Synth {
public:
    static constexpr float RATE = 44100.f;

    virtual ~Synth() {}
    virtual void note_on(int note, int vel) = 0;
    virtual void note_off(int note) = 0;
    virtual void all_off() = 0;
    virtual void render(float *l, float *r, int n) = 0;
    virtual void changed(int /*index*/) {}                    // setting `index` now has value val[index]
    virtual void bend(float /*semitones*/) {}
    /* settings that are not knobs (the host's own commands, keys starting "ui_"): set(key, text) / get(key) for a key not declared */
    virtual void extra_set(const char * /*key*/, const char * /*text*/) {}
    virtual int extra_get(const char * /*key*/, char * /*buf*/, int /*len*/) { return -1; }

    std::string error;

    // ------------------------------------------------------------ declaring
    void knob(const char *key, const char *name, float def, float lo = 0.f, float hi = 1.f)
    {
        add({key, name, FLOAT, lo, hi, def, 0.f, {}});
    }
    void whole(const char *key, const char *name, int def, int lo, int hi)
    {
        add({key, name, INT, (float)lo, (float)hi, (float)def, 1.f, {}});
    }
    void menu(const char *key, const char *name, std::initializer_list<const char *> opts, int def = 0)
    {
        Param p{key, name, ENUM, 0.f, (float)(opts.size() - 1), (float)def, 1.f, {}};
        for (auto o : opts) p.opts.push_back(o);
        add(p);
    }
    void page(const char *name, std::initializer_list<const char *> keys)
    {
        Page p{name, {}};
        for (auto k : keys) p.keys.push_back(k);
        pages_.push_back(p);
    }
    void preset(const char *name, std::initializer_list<std::pair<const char *, float>> values)
    {
        Preset p{name, {}};
        for (auto &v : values) p.values.push_back({v.first, v.second});
        presets_.push_back(p);
    }
    /* once everything is declared: adds the "preset" menu (first on its own page when there are presets) */
    void finish()
    {
        if (presets_.empty()) return;
        Param p{"preset", "PRESET", ENUM, 0.f, (float)(presets_.size() - 1), 0.f, 1.f, {}};
        for (auto &pr : presets_) p.opts.push_back(pr.name);
        add(p);
        pages_.insert(pages_.begin(), Page{"PRESET", {"preset"}});
        preset_index_ = (int)params_.size() - 1;
    }

    // ------------------------------------------------------------ reading
    float v(const char *key) const { int i = find(key); return i >= 0 ? val_[i] : 0.f; }
    float v(int i) const { return val_[i]; }
    int index(const char *key) const { return find(key); }

    // ------------------------------------------------------------ the plugin API's side
    void set(const char *key, const char *text)
    {
        int i = find(key);
        if (i < 0) { extra_set(key, text); return; }
        const Param &p = params_[i];
        float x = 0.f;
        if (p.kind == ENUM) {
            int n = -1;
            for (size_t k = 0; k < p.opts.size(); ++k)
                if (same(p.opts[k], text)) n = (int)k;
            x = n >= 0 ? (float)n : (float)atof(text);
        } else {
            x = (float)atof(text);
        }
        x = std::max(p.lo, std::min(p.hi, x));
        if (p.kind != FLOAT) x = std::floor(x + 0.5f);
        if (i == preset_index_) {
            apply((int)x);
            return;
        }
        val_[i] = x;
        changed(i);
    }

    int get(const char *key, char *buf, int len)
    {
        if (!strcmp(key, "chain_params")) return copy(chain_json(), buf, len);
        if (!strcmp(key, "ui_hierarchy")) return copy(ui_json(), buf, len);
        int i = find(key);
        if (i < 0) return extra_get(key, buf, len);
        const Param &p = params_[i];
        char t[64];
        if (p.kind == ENUM) return copy(p.opts[(size_t)val_[i]], buf, len);
        if (p.kind == INT) snprintf(t, sizeof t, "%d", (int)val_[i]);
        else snprintf(t, sizeof t, "%.4f", val_[i]);
        return copy(t, buf, len);
    }

    void block(int16_t *out, int frames)
    {
        float l[128], r[128];
        for (int done = 0; done < frames;) {
            int n = std::min(128, frames - done);
            memset(l, 0, sizeof l);
            memset(r, 0, sizeof r);
            render(l, r, n);
            for (int i = 0; i < n; ++i) {
                out[2 * (done + i)] = pcm(l[i]);
                out[2 * (done + i) + 1] = pcm(r[i]);
            }
            done += n;
        }
    }

    void midi(const uint8_t *m, int len)
    {
        if (len < 2) return;
        int s = m[0] & 0xF0, a = m[1], b = len > 2 ? m[2] : 0;
        if (s == 0x90 && b > 0) note_on(a, b);
        else if (s == 0x80 || s == 0x90) note_off(a);
        else if (s == 0xB0 && (a == 123 || a == 120)) all_off();
        else if (s == 0xE0 && len > 2) bend(((b << 7 | a) - 8192) / 8192.f * 2.f);
    }

    void apply(int n)
    {
        if (n < 0 || n >= (int)presets_.size()) return;
        for (size_t i = 0; i < params_.size(); ++i)
            if ((int)i != preset_index_) val_[i] = params_[i].def;
        for (auto &kv : presets_[n].values) {
            int i = find(kv.first.c_str());
            if (i >= 0) val_[i] = std::max(params_[i].lo, std::min(params_[i].hi, kv.second));
        }
        if (preset_index_ >= 0) val_[preset_index_] = (float)n;
        for (size_t i = 0; i < params_.size(); ++i) changed((int)i);
    }

    const std::vector<Param> &params() const { return params_; }

protected:
    std::vector<Param> params_;
    std::vector<float> val_;
    std::vector<Page> pages_;
    std::vector<Preset> presets_;
    int preset_index_ = -1;

private:
    std::string chain_cache_, ui_cache_;

    void add(const Param &p)
    {
        params_.push_back(p);
        val_.push_back(p.def);
    }
    int find(const char *key) const
    {
        for (size_t i = 0; i < params_.size(); ++i)
            if (params_[i].key == key) return (int)i;
        return -1;
    }
    static bool same(const std::string &a, const char *b)
    {
        size_t n = strlen(b);
        if (a.size() != n) return false;
        for (size_t i = 0; i < n; ++i)
            if (tolower((unsigned char)a[i]) != tolower((unsigned char)b[i])) return false;
        return true;
    }
    static int copy(const std::string &s, char *buf, int len)
    {
        if (len <= 0) return -1;
        int n = (int)std::min((size_t)len - 1, s.size());
        memcpy(buf, s.data(), (size_t)n);
        buf[n] = 0;
        return n;
    }
    static int16_t pcm(float x)
    {
        const float k = 0.9f;                                  // linear to 0.9, then a soft knee to the top
        float a = fabsf(x);
        if (a > k) a = k + (1.f - k) * tanhf((a - k) / (1.f - k));
        a = std::min(a, 1.f);
        return (int16_t)lrintf((x < 0 ? -a : a) * 32767.f);
    }
    static std::string quote(const std::string &s)
    {
        std::string o = "\"";
        for (char c : s) {
            if (c == '"' || c == '\\') o += '\\';
            o += c;
        }
        return o + "\"";
    }
    const std::string &chain_json()
    {
        if (!chain_cache_.empty()) return chain_cache_;
        std::string o = "[";
        for (size_t i = 0; i < params_.size(); ++i) {
            const Param &p = params_[i];
            char t[200];
            if (i) o += ",";
            o += "{\"key\":" + quote(p.key) + ",\"name\":" + quote(p.name);
            if (p.kind == ENUM) {
                o += ",\"type\":\"enum\",\"options\":[";
                for (size_t k = 0; k < p.opts.size(); ++k) o += (k ? "," : "") + quote(p.opts[k]);
                o += "]";
            } else {
                snprintf(t, sizeof t, ",\"type\":\"%s\",\"min\":%g,\"max\":%g,\"default\":%g", p.kind == INT ? "int" : "float",
                         p.lo, p.hi, p.def);
                o += t;
                if (p.kind == INT) o += ",\"step\":1";
            }
            o += "}";
        }
        return chain_cache_ = o + "]";
    }
    const std::string &ui_json()
    {
        if (!ui_cache_.empty()) return ui_cache_;
        std::string o = "{\"levels\":{";
        for (size_t i = 0; i < pages_.size(); ++i) {
            char id[24];
            snprintf(id, sizeof id, "page%zu", i);
            o += (i ? "," : "") + quote(id) + ":{\"name\":" + quote(pages_[i].name) + ",\"knobs\":[";
            for (size_t k = 0; k < pages_[i].keys.size(); ++k) o += (k ? "," : "") + quote(pages_[i].keys[k]);
            o += "]}";
        }
        return ui_cache_ = o + "}}";
    }
};

/* An engine that renders in small blocks at its own sample rate: turns them into 44.1 kHz (cubic Hermite).
 *   nm::Resample<16> rs;  rs.run(32000.f, l, r, n, [&](float *a, float *b) { engine.Process(..., a, b, 16); });  */
template <int BLK>
struct Resample {
    float a[BLK] = {}, b[BLK] = {};
    float hl[4] = {0, 0, 0, 0}, hr[4] = {0, 0, 0, 0};
    float pos = 1.f;
    int avail = 0;

    static float hermite(const float *y, float t)
    {
        float c0 = y[1], c1 = 0.5f * (y[2] - y[0]);
        float c2 = y[0] - 2.5f * y[1] + 2.f * y[2] - 0.5f * y[3];
        float c3 = 0.5f * (y[3] - y[0]) + 1.5f * (y[1] - y[2]);
        return ((c3 * t + c2) * t + c1) * t + c0;
    }
    template <class F>
    void run(float rate, float *l, float *r, int n, F refill)
    {
        const float step = rate / Synth::RATE;
        for (int i = 0; i < n; ++i) {
            while (pos >= 1.f) {
                pos -= 1.f;
                if (avail == 0) {
                    refill(a, b);
                    avail = BLK;
                }
                for (int k = 0; k < 3; ++k) { hl[k] = hl[k + 1]; hr[k] = hr[k + 1]; }
                hl[3] = a[BLK - avail];
                hr[3] = b[BLK - avail];
                --avail;
            }
            l[i] = hermite(hl, pos);
            r[i] = hermite(hr, pos);
            pos += step;
        }
    }
};

}  // namespace nm

/* the plugin API v2 entry point for a module class */
#define NM_MODULE(CLASS)                                                                                      \
    static void *nm_create(const char *, const char *) { return static_cast<nm::Synth *>(new CLASS()); }       \
    static void nm_destroy(void *i) { delete static_cast<nm::Synth *>(i); }                                    \
    static void nm_midi(void *i, const uint8_t *m, int n, int) { static_cast<nm::Synth *>(i)->midi(m, n); }    \
    static void nm_set(void *i, const char *k, const char *v) { static_cast<nm::Synth *>(i)->set(k, v); }      \
    static int nm_get(void *i, const char *k, char *b, int n)                                                  \
    {                                                                                                          \
        return i ? static_cast<nm::Synth *>(i)->get(k, b, n) : -1;                                             \
    }                                                                                                          \
    static int nm_error(void *i, char *b, int n)                                                               \
    {                                                                                                          \
        if (!i || n <= 0) return 0;                                                                            \
        const std::string &e = static_cast<nm::Synth *>(i)->error;                                             \
        snprintf(b, (size_t)n, "%s", e.c_str());                                                               \
        return (int)e.size();                                                                                  \
    }                                                                                                          \
    static void nm_render(void *i, int16_t *o, int f) { static_cast<nm::Synth *>(i)->block(o, f); }            \
    static plugin_api_v2_t nm_api = {MOVE_PLUGIN_API_VERSION_2, nm_create, nm_destroy, nm_midi,                \
                                     nm_set,                    nm_get,    nm_error,   nm_render};             \
    extern "C" __attribute__((visibility("default"))) plugin_api_v2_t *move_plugin_init_v2(const host_api_v1_t *h) \
    {                                                                                                          \
        nm::g_host = h;                                                                                        \
        return &nm_api;                                                                                        \
    }
