/* CATCH: sixteen pads that sample. The host starts and stops a recording of the audio input on a pad (ui_recstart / ui_recstop: Console does it while you hold an empty pad); the pad then plays what it caught.
 * Each pad has its own start and end (trim), play mode (ONE SHOT, GATE, LOOP), attack, release, level and pitch. The takes are
 * 16-bit stereo wav files, pad01.wav ... pad16.wav, in the folder the host names (ui_dir): Console puts them in the project's. */
#include "../nm.h"

#include <atomic>
#include <mutex>
#include <thread>
#include <sys/stat.h>
#include <unistd.h>

namespace {

using nm::Synth;

constexpr int PADS = 16;
constexpr int FIRST = 36;                         // pad 1 is note 36 (a Move drum rack), as in modules.py
constexpr int MAXFR = 44100 * 20;                 // 20 seconds a pad
constexpr int MINREC = 11025;                     // a take shorter than a quarter of a second is a quick tap, not a take (the pad stays as it was)

struct Take {
    std::vector<int16_t> d;                       // interleaved stereo
    bool dirty = false, gone = false;             // dirty: not on disk yet; gone: erased, its file goes at the next save
    float norm = 1.f;                             // NORMALIZE ON: the gain that brings its loudest point to full (at most 32 times, 30 dB)
    void measure() { int pk = 1; for (int16_t x : d) pk = std::max(pk, abs((int)x)); norm = std::min(32.f, 32767.f / (float)pk); }
    int frames() const { return (int)(d.size() / 2); }
};

struct Voice {
    bool on = false, held = false, rel = false;
    double pos = 0;
    float env = 0, vel = 1;
};

enum { START, END, MODE, ATTACK, RELEASE, LEVEL, PITCH, NORM, PER };

class Catch : public Synth {
public:
    Catch()
    {
        menu("input", "INPUT", {"REAR", "MIC", "USB"});
        menu("key", "KEY", {"C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"});    // KEY and SCALE are the PADS page's (Console shows them there)
        menu("scale", "SCALE", {"MAJOR", "MINOR", "DORIAN", "PHRYGIAN", "LYDIAN", "MIXOLYDIAN", "LOCRIAN", "HARM MINOR", "MEL MINOR",
                                "MAJ PENTA", "MIN PENTA", "BLUES", "CHROMATIC"}, 12);        // the right-hand pads (notes.SCALES, in its order)
        for (int p = 0; p < PADS; ++p) {
            char k[24];
            snprintf(k, sizeof k, "pad%d_start", p + 1);  knob(k, "START", 0.f);
            snprintf(k, sizeof k, "pad%d_end", p + 1);    knob(k, "END", 1.f);
            snprintf(k, sizeof k, "pad%d_mode", p + 1);   menu(k, "MODE", {"ONE SHOT", "GATE", "LOOP"});
            snprintf(k, sizeof k, "pad%d_level", p + 1);  knob(k, "LEVEL", 0.8f);                // (the page has four settings a row: START END MODE LEVEL / ATTACK RELEASE PITCH)
            snprintf(k, sizeof k, "pad%d_attack", p + 1); knob(k, "ATTACK", 0.f);
            snprintf(k, sizeof k, "pad%d_release", p + 1); knob(k, "RELEASE", 0.1f);
            snprintf(k, sizeof k, "pad%d_pitch", p + 1);  whole(k, "PITCH", 0, -96, 96);      // half semitones (a chromatic pad is 2 clicks)
            snprintf(k, sizeof k, "pad%d_norm", p + 1);   menu(k, "NORM", {"OFF", "ON"});      // ON: played as loud as its loudest point allows (the take itself is not changed)
        }
        menu("backing", "BACKING", {"SILENT", "METRONOME", "PATTERNS"});                    // what plays while a pad records (Console does it)
        for (int p = 0; p < PADS; ++p)
            for (int k = 0; k < PER; ++k) {
                static const char *names[PER] = {"start", "end", "mode", "attack", "release", "level", "pitch", "norm"};
                char key[32];
                snprintf(key, sizeof key, "pad%d_%s", p + 1, names[k]);
                at_[p][k] = index(key);
            }
        finish();
    }
    ~Catch() override
    {
        while (busy_.load() > 0) usleep(2000);
    }

    // ------------------------------------------------------------ playing and recording
    void note_on(int note, int vel) override
    {
        int p = note - FIRST;
        if (p < 0 || p >= PADS) return;
        std::lock_guard<std::mutex> g(mu_);
        if (take_[p].frames() == 0) return;                 // (an empty pad is only recorded by hand: ui_recstart, never by a sequenced hit)
        Voice &v = v_[p];
        v.on = true; v.held = true; v.rel = false;
        v.vel = 0.3f + 0.7f * (float)vel / 127.f;
        v.pos = start_frame(p);
        v.env = 0.f;
    }
    void note_off(int note) override
    {
        int p = note - FIRST;
        if (p < 0 || p >= PADS) return;
        std::lock_guard<std::mutex> g(mu_);
        if (rec_ == p) { finish_recording(); return; }
        Voice &v = v_[p];
        if (v.on && v.held) {
            v.held = false;
            if ((int)val_[at_[p][MODE]] != 0) v.rel = true;                     // ONE SHOT plays on whatever you do
        }
    }
    void all_off() override
    {
        std::lock_guard<std::mutex> g(mu_);
        if (rec_ >= 0) finish_recording();
        for (auto &v : v_) { v.on = false; v.held = false; v.rel = false; }
    }

    void render(float *l, float *r, int n) override
    {
        std::lock_guard<std::mutex> g(mu_);
        if (rec_ >= 0 && nm::g_host && nm::g_host->mapped_memory) {
            const int16_t *in = (const int16_t *)(nm::g_host->mapped_memory + nm::g_host->audio_in_offset);
            rec_buf_.insert(rec_buf_.end(), in, in + 2 * n);
            if ((int)(rec_buf_.size() / 2) >= MAXFR) finish_recording();
        }
        for (int p = 0; p < PADS; ++p) {
            Voice &vo = v_[p];
            if (!vo.on) continue;
            const Take &t = take_[p];
            int len = t.frames();
            if (len < 2) { vo.on = false; continue; }
            double a = start_frame(p), b = end_frame(p);
            double ratio = pow(2.0, (double)(int)v(at_[p][PITCH]) / 24.0);
            int mode = (int)v(at_[p][MODE]);
            float att = std::max(0.002f, sq(v(at_[p][ATTACK])) * 2.f), rel = std::max(0.005f, sq(v(at_[p][RELEASE])) * 4.f);
            float gain = v(at_[p][LEVEL]) * vo.vel * ((int)v(at_[p][NORM]) ? take_[p].norm : 1.f);
            float up = 1.f / (att * RATE), down = 1.f / (rel * RATE);
            for (int i = 0; i < n; ++i) {
                if (vo.pos >= b) {
                    if (mode == 2 && !vo.rel) vo.pos = a + (vo.pos - b);
                    else { vo.on = false; break; }
                }
                int i0 = (int)vo.pos;
                float f = (float)(vo.pos - i0);
                int i1 = std::min(i0 + 1, len - 1);
                float sl = (t.d[2 * i0] * (1.f - f) + t.d[2 * i1] * f) * (1.f / 32768.f);
                float sr = (t.d[2 * i0 + 1] * (1.f - f) + t.d[2 * i1 + 1] * f) * (1.f / 32768.f);
                if (!vo.rel && vo.env < 1.f) vo.env = std::min(1.f, vo.env + up);       // (a release only falls)
                float e = vo.env;
                if (vo.rel) {
                    vo.env -= down;
                    if (vo.env <= 0.f) { vo.on = false; break; }
                    e = vo.env;
                }
                float tail = (float)((b - vo.pos) / ratio);          // the last few ms fade, whatever the mode: no click at the end
                if (mode != 2 && tail < 220.f) e *= tail / 220.f;
                l[i] += sl * e * gain;
                r[i] += sr * e * gain;
                vo.pos += ratio;
            }
        }
    }

    // ------------------------------------------------------------ the host's own commands
    void extra_set(const char *key, const char *text) override
    {
        if (!strcmp(key, "ui_dir")) {
            std::lock_guard<std::mutex> g(mu_);
            if (dir_ != text) for (int p = 0; p < PADS; ++p) { take_[p].dirty = false; take_[p].gone = false; }     // (another folder: nothing carries over)
            dir_ = text;
        }
        else if (!strcmp(key, "ui_save")) save();
        else if (!strcmp(key, "ui_recstart") || !strcmp(key, "ui_recstop")) {
            std::lock_guard<std::mutex> g(mu_);
            if (rec_ >= 0) finish_recording();
            int p = atoi(text) - 1;
            if (!strcmp(key, "ui_recstart") && p >= 0 && p < PADS) { rec_ = p; rec_buf_.clear(); rec_buf_.reserve(44100 * 4 * 2); }
        }
        else if (!strcmp(key, "ui_load")) load();
        else if (!strcmp(key, "ui_clear")) {                       // a new, empty project: no takes at all (their files stay where they are)
            std::lock_guard<std::mutex> g(mu_);
            rec_ = -1; rec_buf_.clear();
            for (int p = 0; p < PADS; ++p) { v_[p] = Voice(); take_[p] = Take(); }
            ++rev_;
        }
        else if (!strcmp(key, "ui_erase")) {
            int p = atoi(text) - 1;
            if (p < 0 || p >= PADS) return;
            std::lock_guard<std::mutex> g(mu_);
            if (rec_ == p) { rec_ = -1; rec_buf_.clear(); }
            v_[p] = Voice();
            if (take_[p].frames() > 0) { take_[p].d.clear(); take_[p].d.shrink_to_fit(); take_[p].dirty = false; take_[p].gone = true; ++rev_; }
        }
    }
    int extra_get(const char *key, char *buf, int len) override
    {
        std::lock_guard<std::mutex> g(mu_);
        std::string s;
        if (!strcmp(key, "ui_rev")) s = std::to_string(rev_);
        else if (!strcmp(key, "ui_rec")) s = std::to_string(rec_ + 1);                  // 0: not recording
        else if (!strcmp(key, "ui_busy")) s = std::to_string(busy_.load());
        else if (!strcmp(key, "ui_full")) { for (auto &t : take_) s += t.frames() ? '1' : '0'; }
        else if (!strcmp(key, "ui_dirty")) { for (auto &t : take_) s += (t.dirty || t.gone) ? '1' : '0'; }
        else if (!strncmp(key, "ui_wave", 7)) {                                         // ui_wave<n>: pad n's take as 96 peaks, two hex digits each (00-ff)
            int p = atoi(key + 7) - 1;
            const std::vector<int16_t> *d = nullptr;
            std::vector<int16_t> snap;
            if (p >= 0 && p < PADS) d = &take_[p].d;
            int fr = d ? (int)(d->size() / 2) : 0;
            static const char *hx = "0123456789abcdef";
            for (int c = 0; c < 96; ++c) {
                int a = (int)((long long)fr * c / 96), b = std::max(a + 1, (int)((long long)fr * (c + 1) / 96));
                int pk = 0;
                for (int i = a; i < b && i < fr; i += std::max(1, (b - a) / 64)) pk = std::max(pk, std::max(abs((*d)[2 * i]), abs((*d)[2 * i + 1])));
                int q = std::min(255, pk >> 7);
                s += hx[q >> 4]; s += hx[q & 15];
            }
        }
        else if (!strncmp(key, "ui_zoom", 7)) {                                         // ui_zoom<n>_<a>_<b>: pad n from a to b (100000ths of the take) as 276 peaks, as ui_wave
            int p = -1, a0 = 0, b0 = 100000;
            sscanf(key + 7, "%d_%d_%d", &p, &a0, &b0);
            --p;
            int fr = (p >= 0 && p < PADS) ? take_[p].frames() : 0;
            const std::vector<int16_t> &d = take_[p >= 0 && p < PADS ? p : 0].d;
            static const char *hx = "0123456789abcdef";
            long long fa = (long long)fr * std::max(0, a0) / 100000, fb = (long long)fr * std::min(100000, b0) / 100000;
            for (int c = 0; c < 276; ++c) {
                long long a = fa + (fb - fa) * c / 276, b = std::max(a + 1, fa + (fb - fa) * (c + 1) / 276);
                int pk = 0;
                for (long long i = a; i < b && i < fr; i += std::max(1LL, (b - a) / 64)) pk = std::max(pk, std::max(abs(d[2 * i]), abs(d[2 * i + 1])));
                int q = std::min(255, pk >> 7);
                s += hx[q >> 4]; s += hx[q & 15];
            }
        }
        else if (!strncmp(key, "ui_secs", 7)) {                                         // ui_secs<n>: seconds of pad n's take (and of the recording)
            int p = atoi(key + 7) - 1;
            double fr = p == rec_ ? rec_buf_.size() / 2 : (p >= 0 && p < PADS ? take_[p].frames() : 0);
            char t[32]; snprintf(t, sizeof t, "%.2f", fr / 44100.0); s = t;
        }
        else return -1;
        int n = (int)std::min((size_t)len - 1, s.size());
        memcpy(buf, s.data(), (size_t)n);
        buf[n] = 0;
        return n;
    }

private:
    static float sq(float x) { return x * x; }
    double start_frame(int p) const
    {
        int len = take_[p].frames();
        return std::min((double)(len - 2), (double)v(at_[p][START]) * len);
    }
    double end_frame(int p) const
    {
        int len = take_[p].frames();
        double a = start_frame(p), b = (double)v(at_[p][END]) * len;
        return std::max(a + 64.0, std::min((double)len, b));
    }
    void finish_recording()
    {
        int p = rec_;
        rec_ = -1;
        if (p < 0) return;
        if ((int)(rec_buf_.size() / 2) >= MINREC) {
            take_[p].d.swap(rec_buf_);
            take_[p].measure();
            take_[p].dirty = true;
            take_[p].gone = false;
            val_[at_[p][START]] = 0.f;                      // (a new take is whole: no trim from the one before it)
            val_[at_[p][END]] = 1.f;
            ++rev_;
        }
        rec_buf_.clear();
        rec_buf_.shrink_to_fit();
    }

    std::string path(int p) const
    {
        char t[32];
        snprintf(t, sizeof t, "/pad%02d.wav", p + 1);
        return dir_ + t;
    }
    static void put32(FILE *f, uint32_t x) { fwrite(&x, 4, 1, f); }
    static void put16(FILE *f, uint16_t x) { fwrite(&x, 2, 1, f); }
    static void write_wav(const std::string &file, const std::vector<int16_t> &d)
    {
        std::string tmp = file + ".tmp";
        FILE *f = fopen(tmp.c_str(), "wb");
        if (!f) return;
        uint32_t bytes = (uint32_t)(d.size() * 2);
        fwrite("RIFF", 1, 4, f); put32(f, 36 + bytes); fwrite("WAVEfmt ", 1, 8, f);
        put32(f, 16); put16(f, 1); put16(f, 2); put32(f, 44100); put32(f, 44100 * 4); put16(f, 4); put16(f, 16);
        fwrite("data", 1, 4, f); put32(f, bytes);
        fwrite(d.data(), 2, d.size(), f);
        fclose(f);
        rename(tmp.c_str(), file.c_str());
    }
    static bool read_wav(const std::string &file, std::vector<int16_t> &out)
    {
        FILE *f = fopen(file.c_str(), "rb");
        if (!f) return false;
        char id[4]; uint32_t size;
        uint16_t fmt = 0, ch = 0, bits = 0;
        std::vector<uint8_t> raw;
        bool ok = false;
        if (fread(id, 1, 4, f) == 4 && !memcmp(id, "RIFF", 4)) {
            fseek(f, 8, SEEK_CUR);
            while (fread(id, 1, 4, f) == 4 && fread(&size, 4, 1, f) == 1) {
                if (!memcmp(id, "fmt ", 4) && size >= 16) {
                    fread(&fmt, 2, 1, f); fread(&ch, 2, 1, f); fseek(f, 10, SEEK_CUR); fread(&bits, 2, 1, f);
                    fseek(f, (long)size - 16 + (size & 1), SEEK_CUR);
                } else if (!memcmp(id, "data", 4)) {
                    raw.resize(size);
                    size_t got = fread(raw.data(), 1, size, f);
                    raw.resize(got);
                    ok = true;
                    break;
                } else {
                    fseek(f, (long)size + (size & 1), SEEK_CUR);
                }
            }
        }
        fclose(f);
        if (!ok || fmt != 1 || bits != 16 || (ch != 1 && ch != 2)) return false;
        size_t frames = raw.size() / (2 * ch);
        frames = std::min(frames, (size_t)MAXFR);
        out.resize(frames * 2);
        const int16_t *s = (const int16_t *)raw.data();
        for (size_t i = 0; i < frames; ++i) {
            out[2 * i] = s[i * ch];
            out[2 * i + 1] = s[i * ch + (ch - 1)];
        }
        return frames > 0;
    }
    static bool exists(const std::string &p) { struct stat st; return stat(p.c_str(), &st) == 0; }

    /* the takes that aren't on disk go to the folder (a thread writes them: the audio never waits for the card); ui_busy says when it's done */
    void save()
    {
        struct Job { std::string file; std::vector<int16_t> d; bool erase; };
        std::vector<Job> jobs;
        {
            std::lock_guard<std::mutex> g(mu_);
            if (dir_.empty()) return;
            for (int p = 0; p < PADS; ++p) {
                Take &t = take_[p];
                std::string f = path(p);
                if (t.frames() > 0 && (t.dirty || !exists(f))) { jobs.push_back({f, t.d, false}); t.dirty = false; }
                else if (t.frames() == 0 && (t.gone || exists(f))) { jobs.push_back({f, {}, true}); t.gone = false; }
            }
        }
        if (jobs.empty()) return;
        std::string dir;
        { std::lock_guard<std::mutex> g(mu_); dir = dir_; }
        busy_ += 1;
        std::thread([this, jobs, dir]() {
            for (size_t i = 1; i <= dir.size(); ++i)                       // mkdir -p
                if (i == dir.size() || dir[i] == '/') mkdir(dir.substr(0, i).c_str(), 0755);
            for (auto &j : jobs) {
                if (j.erase) remove(j.file.c_str());
                else write_wav(j.file, j.d);
            }
            busy_ -= 1;
        }).detach();
    }
    void load()
    {
        std::lock_guard<std::mutex> g(mu_);
        rec_ = -1;
        for (int p = 0; p < PADS; ++p) {
            v_[p] = Voice();
            if (take_[p].dirty || take_[p].gone) continue;      // (a take not saved yet, or one just erased, is never swapped for what is on disk)
            take_[p] = Take();
            std::vector<int16_t> d;
            if (!dir_.empty() && read_wav(path(p), d)) { take_[p].d.swap(d); take_[p].measure(); }
        }
        ++rev_;
    }

    Take take_[PADS];
    Voice v_[PADS];
    int at_[PADS][PER];
    int rec_ = -1, rev_ = 0;
    std::vector<int16_t> rec_buf_;
    std::string dir_;
    std::mutex mu_;
    std::atomic<int> busy_{0};
};

}  // namespace

NM_MODULE(Catch)
