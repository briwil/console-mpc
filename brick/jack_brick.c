/* A tiny stand-in for libjack for the TrimUI Brick: runs Console's sound core, plays it through ALSA,
   takes button presses as 3-byte MIDI on UDP 127.0.0.1:17901 and saves the Move screen to /tmp/console-move.bin.
   The Android app is built from this file too: there it plays through AAudio, and has neither of the last two. */
#include <dlfcn.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <pthread.h>
#include <sched.h>
#include <time.h>
#include <arpa/inet.h>
#include <sys/socket.h>
#ifdef __ANDROID__
#include <aaudio/AAudio.h>
#endif

/* Console's level is low for the Brick's small speaker: 3x louder, with the peaks rounded off instead of clipped */
static float loud(float v) {
    v *= 3.0f;
    float a = v < 0 ? -v : v;
    if (a > 0.8f) a = 0.8f + 0.2f * (a - 0.8f) / (a - 0.6f);
    return v < 0 ? -a : a;
}

#define RATE 44100
static void click(float *l, float *r);
static void from_usb(float *l, float *r);
#define PERIOD 128
#define NPORTS 8
#define NEV 128
#define STORE 4096
typedef struct { uint32_t time; size_t size; unsigned char *buffer; } event_t;
typedef int (*process_t)(uint32_t, void *);
struct port { char name[32]; int midi, nev, nstore; float audio[PERIOD]; uint32_t off[NEV], size[NEV]; unsigned char store[STORE]; };
static struct port ports[NPORTS];
static int nports, started;
static process_t callback;
static void *callback_arg;

static struct port *find(const char *n) { for (int i = 0; i < nports; i++) if (!strcmp(ports[i].name, n)) return &ports[i]; return 0; }

int jack_midi_event_write(void *b, uint32_t t, const unsigned char *d, size_t n) {
    struct port *p = b; (void)t;
    if (p->nev >= NEV || p->nstore + n > STORE) return -1;
    p->off[p->nev] = p->nstore; p->size[p->nev] = n; p->nev++;
    memcpy(p->store + p->nstore, d, n); p->nstore += n;
    return 0;
}

static void *run(void *arg) {
    (void)arg;
#ifdef __ANDROID__
    AAudioStreamBuilder *bld = 0; AAudioStream *pcm = 0;          /* (blocking writes, like ALSA's writei) */
    if (AAudio_createStreamBuilder(&bld) == AAUDIO_OK) {
        AAudioStreamBuilder_setDirection(bld, AAUDIO_DIRECTION_OUTPUT);
        AAudioStreamBuilder_setPerformanceMode(bld, AAUDIO_PERFORMANCE_MODE_LOW_LATENCY);
        AAudioStreamBuilder_setSampleRate(bld, RATE);
        AAudioStreamBuilder_setChannelCount(bld, 2);
        AAudioStreamBuilder_setFormat(bld, AAUDIO_FORMAT_PCM_I16);
        AAudioStreamBuilder_setSharingMode(bld, AAUDIO_SHARING_MODE_SHARED);
        if (AAudioStreamBuilder_openStream(bld, &pcm) != AAUDIO_OK) pcm = 0;
        AAudioStreamBuilder_delete(bld);
        if (pcm) { AAudioStream_setBufferSizeInFrames(pcm, PERIOD * 4); AAudioStream_requestStart(pcm); }
    }
#else
    void *pcm = 0;
    long (*writei)(void *, const void *, unsigned long) = 0;
    int (*recover)(void *, int, int) = 0;
    void *alsa = dlopen("libasound.so.2", RTLD_NOW);
    if (alsa) {
        int (*open_)(void **, const char *, int, int) = (int (*)(void **, const char *, int, int))dlsym(alsa, "snd_pcm_open");
        int (*params)(void *, int, int, unsigned, unsigned, int, unsigned) =
            (int (*)(void *, int, int, unsigned, unsigned, int, unsigned))dlsym(alsa, "snd_pcm_set_params");
        writei = (long (*)(void *, const void *, unsigned long))dlsym(alsa, "snd_pcm_writei");
        recover = (int (*)(void *, int, int))dlsym(alsa, "snd_pcm_recover");
        /* stream playback, S16_LE, interleaved, 2 channels, resample, 60 ms */
        if (open_(&pcm, "default", 0, 0) || params(pcm, 2, 3, 2, RATE, 1, 60000)) pcm = 0;
    }
#endif
    fprintf(stderr, "brick audio: %s\n", pcm ? "open" : "NOT open (silent)");
    struct port *l = find("out_L"), *r = find("out_R");
#ifndef __ANDROID__
    int sock = socket(AF_INET, SOCK_DGRAM, 0);
    struct sockaddr_in a = {0};
    a.sin_family = AF_INET; a.sin_port = htons(17901); a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    if (bind(sock, (struct sockaddr *)&a, sizeof a)) perror("brick input");
    struct port *in = find("controls_in"), *disp = find("display_out");
#endif
    /* ahead of the screen and everything else, so a busy moment there doesn't break up the sound */
    struct sched_param rt = { .sched_priority = 20 };
    int plain = pthread_setschedparam(pthread_self(), SCHED_FIFO, &rt);
    fprintf(stderr, "brick audio: %s priority\n", plain ? "normal" : "real-time");
    struct timespec next; clock_gettime(CLOCK_MONOTONIC, &next);
    int16_t out[PERIOD * 2];
    for (;;) {
        for (int i = 0; i < nports; i++) if (ports[i].midi) ports[i].nev = ports[i].nstore = 0;
#ifndef __ANDROID__
        unsigned char m[8];
        while (in && in->nev < NEV && recv(sock, m, sizeof m, MSG_DONTWAIT) == 3) jack_midi_event_write(in, 0, m, 3);
#endif
        struct port *usb_l = find("in_L"), *usb_r = find("in_R");
        if (usb_l && usb_r) from_usb(usb_l->audio, usb_r->audio);
        float tick[PERIOD] = {0};
        click(tick, 0);                             /* (before the callback: the frame this block starts at) */
        if (callback) callback(PERIOD, callback_arg);
#ifndef __ANDROID__
        if (disp) for (int i = 0; i < disp->nev; i++) {
            unsigned char *d = disp->store + disp->off[i];
            if (disp->size[i] == 1032 && !memcmp(d, "MOVEDISP", 8)) {
                FILE *f = fopen("/tmp/console-move.tmp", "wb");
                if (f) { fwrite(d + 8, 1, 1024, f); fclose(f); rename("/tmp/console-move.tmp", "/tmp/console-move.bin"); }
            }
        }
#endif
        for (int i = 0; i < PERIOD; i++) {
            float x = l ? l->audio[i] : 0, y = r ? r->audio[i] : 0;
            x = loud(x) + tick[i]; y = loud(y) + tick[i];
            x = x > 1 ? 1 : x < -1 ? -1 : x; y = y > 1 ? 1 : y < -1 ? -1 : y;
            out[2 * i] = x * 32767; out[2 * i + 1] = y * 32767;
        }
        static int blocks, errors, peak;
        for (int i = 0; i < PERIOD * 2; i++) if (abs(out[i]) > peak) peak = abs(out[i]);
        if (++blocks >= RATE / PERIOD * 5) {
            if (peak || errors) fprintf(stderr, "brick audio: loudest %d of 32767, %d write errors\n", peak, errors);
            blocks = errors = peak = 0;
        }
        if (pcm) {
#ifdef __ANDROID__
            if (AAudioStream_write(pcm, out, PERIOD, 100000000LL) < 0) { errors++; usleep(2000); }
#else
            long w = writei(pcm, out, PERIOD);
            if (w < 0) { errors++; recover(pcm, (int)w, 1); usleep(2000); }   /* (never a tight loop) */
#endif
        } else {
            next.tv_nsec += 1000000000L / RATE * PERIOD;
            if (next.tv_nsec >= 1000000000L) { next.tv_nsec -= 1000000000L; next.tv_sec++; }
            clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &next, 0);
        }
    }
    return 0;
}

void *jack_client_open(const char *n, int o, int *status, ...) { (void)n; (void)o; if (status) *status = 0; return ports; }
int jack_client_close(void *c) { (void)c; return 0; }
void *jack_port_register(void *c, const char *name, const char *type, unsigned long flags, unsigned long bs) {
    (void)c; (void)flags; (void)bs;
    if (nports >= NPORTS) return 0;
    struct port *p = &ports[nports++];
    snprintf(p->name, sizeof p->name, "%s", name);
    p->midi = type[0] == '8';
    return p;
}
void *jack_port_get_buffer(void *p, uint32_t n) { struct port *q = p; (void)n; return q->midi ? (void *)q : (void *)q->audio; }
int jack_set_process_callback(void *c, process_t cb, void *arg) { (void)c; callback = cb; callback_arg = arg; return 0; }
int jack_activate(void *c) { (void)c; pthread_t t; if (!started) { started = 1; pthread_create(&t, 0, run, 0); } return 0; }
int jack_deactivate(void *c) { (void)c; return 0; }
int jack_connect(void *c, const char *a, const char *b) { (void)c; (void)a; (void)b; return 0; }
uint32_t jack_get_sample_rate(void *c) { (void)c; return RATE; }
uint32_t jack_get_buffer_size(void *c) { (void)c; return PERIOD; }
float jack_cpu_load(void *c) { (void)c; return 0; }
uint32_t jack_midi_get_event_count(void *b) { return ((struct port *)b)->nev; }
int jack_midi_event_get(event_t *e, void *b, uint32_t i) {
    struct port *p = b;
    if ((int)i >= p->nev) return -1;
    e->time = 0; e->size = p->size[i]; e->buffer = p->store + p->off[i];
    return 0;
}
void jack_midi_clear_buffer(void *b) { struct port *p = b; p->nev = p->nstore = 0; }

/* ---- the metronome: clicks added to what is heard (never to what is recorded), counted in the sound core's own frames, so they
   sit exactly on the pattern's and the tape's beats. app/click.py says when. */
static uint64_t (*core_frame)(void);
static volatile int metro_on, metro_bar = 4;
static volatile double metro_beat, metro_start;
static volatile float metro_vol;
void brick_metro(int on, float vol, double beat, int bar, double start, uint64_t (*now)(void)) {
    metro_on = 0;
    __sync_synchronize();
    core_frame = now; metro_vol = vol; metro_beat = beat; metro_bar = bar < 1 ? 1 : bar; metro_start = start;
    __sync_synchronize();
    metro_on = on && now && beat > 1000;
}
static void click(float *l, float *r) {
    static int left; static float y1, y2, c2, env; (void)r;
    static double last = -1e18;                     /* where the last click was: one beat is never clicked twice */
    int at = -1, accent = 0;
    if (metro_on) {
        double beat = metro_beat, a = (double)core_frame() - metro_start;
        long long k = (long long)(a / beat);
        while (k * beat < a) k++;
        while ((k - 1) * beat >= a) k--;
        double where = k * beat;                    /* the first beat at or after the start of this block */
        if (k > 0 && a - (where - beat) < 1800 && where - beat + metro_start - last > beat / 2) { k--; where = a; }   /* (told a moment late: at once) */
        if (k >= 0 && where < a + PERIOD && (where + metro_start - last > beat / 2 || where + metro_start < last)) {
            at = (int)(where - a); accent = k % metro_bar == 0; last = where + metro_start;
        }
    }
    for (int i = 0; i < PERIOD; i++) {
        if (i == at) { left = 1100; env = 1; y2 = 0; c2 = accent ? 1.94156f : 1.97548f; y1 = accent ? 0.23983f : 0.15610f; }
        if (left > 0) {                             /* a short falling tone: 1100 Hz, 1700 Hz on the first beat of a bar */
            float y = c2 * y1 - y2; l[i] += y1 * env * metro_vol; y2 = y1; y1 = y; env *= 0.9945f; left--;
        }
    }
}

/* ---- sound coming in from a USB audio interface: read on a thread of its own into a ring, handed on block by block */
#define RING 16384
static float ring[RING][2];
static volatile unsigned ring_in, ring_out;
static volatile int usb_run;                        /* counts up: a reader whose number is old stops */
static volatile int usb_ok;
static char usb_name[64];
static void *usb_reader(void *arg) {
    int mine = (int)(long)arg; char name[64]; void *pcm = 0;
    snprintf(name, sizeof name, "%s", usb_name);
    void *alsa = dlopen("libasound.so.2", RTLD_NOW);
    if (!alsa) return 0;
    int (*open_)(void **, const char *, int, int) = (int (*)(void **, const char *, int, int))dlsym(alsa, "snd_pcm_open");
    int (*close_)(void *) = (int (*)(void *))dlsym(alsa, "snd_pcm_close");
    int (*params)(void *, int, int, unsigned, unsigned, int, unsigned) =
        (int (*)(void *, int, int, unsigned, unsigned, int, unsigned))dlsym(alsa, "snd_pcm_set_params");
    long (*readi)(void *, void *, unsigned long) = (long (*)(void *, void *, unsigned long))dlsym(alsa, "snd_pcm_readi");
    int (*recover)(void *, int, int) = (int (*)(void *, int, int))dlsym(alsa, "snd_pcm_recover");
    if (open_(&pcm, name, 1, 0)) { fprintf(stderr, "brick input: can't open %s\n", name); return 0; }
    if (params(pcm, 2, 3, 2, RATE, 1, 30000)) { fprintf(stderr, "brick input: %s won't do 44100 stereo\n", name); close_(pcm); return 0; }
    fprintf(stderr, "brick input: %s\n", name);
    int16_t b[PERIOD * 2]; int bad = 0;
    while (usb_run == mine && bad < 50) {
        long n = readi(pcm, b, PERIOD);
        if (n < 0) { bad++; if (recover(pcm, (int)n, 1) < 0) usleep(10000); continue; }
        bad = 0;
        if (n == 0) { usleep(1000); continue; }
        for (long i = 0; i < n; i++) {
            unsigned w = ring_in % RING;
            ring[w][0] = b[2 * i] / 32768.f; ring[w][1] = b[2 * i + 1] / 32768.f;
            __sync_synchronize();
            ring_in++;
        }
        usb_ok = mine;
    }
    close_(pcm);
    fprintf(stderr, "brick input: %s closed\n", name);
    return 0;
}
/* name: an ALSA device ("plughw:CARD=...": converted to what is needed), or empty for none */
void brick_input(const char *name) {
    usb_run++; usb_ok = 0;
    if (!name || !*name) return;
    snprintf(usb_name, sizeof usb_name, "%s", name);
    pthread_t t;
    if (!pthread_create(&t, 0, usb_reader, (void *)(long)usb_run)) pthread_detach(t);
}
int brick_input_ok(void) { return usb_ok && usb_ok == usb_run; }
static void from_usb(float *l, float *r) {
    static int primed;
    unsigned have = ring_in - ring_out;
    if (have > 4096) { ring_out = ring_in - 1024; have = 1024; }        /* (the two clocks drift apart: a small jump now and then) */
    if (!brick_input_ok()) primed = 0;
    if (!primed && have >= 768 && brick_input_ok()) primed = 1;
    if (!primed || have < PERIOD) { if (have < PERIOD) primed = 0; memset(l, 0, PERIOD * 4); memset(r, 0, PERIOD * 4); return; }
    for (int i = 0; i < PERIOD; i++, ring_out++) { l[i] = ring[ring_out % RING][0]; r[i] = ring[ring_out % RING][1]; }
}
