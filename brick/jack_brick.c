/* A tiny stand-in for libjack for the TrimUI Brick: runs Console's sound core, plays it through ALSA,
   takes button presses as 3-byte MIDI on UDP 127.0.0.1:17901 and saves the Move screen to /tmp/console-move.bin. */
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

/* Console's level is low for the Brick's small speaker: 3x louder, with the peaks rounded off instead of clipped */
static float loud(float v) {
    v *= 3.0f;
    float a = v < 0 ? -v : v;
    if (a > 0.8f) a = 0.8f + 0.2f * (a - 0.8f) / (a - 0.6f);
    return v < 0 ? -a : a;
}

#define RATE 44100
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
    fprintf(stderr, "brick audio: %s\n", pcm ? "open" : "NOT open (silent)");
    int sock = socket(AF_INET, SOCK_DGRAM, 0);
    struct sockaddr_in a = {0};
    a.sin_family = AF_INET; a.sin_port = htons(17901); a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    if (bind(sock, (struct sockaddr *)&a, sizeof a)) perror("brick input");
    struct port *in = find("controls_in"), *disp = find("display_out"), *l = find("out_L"), *r = find("out_R");
    /* ahead of the screen and everything else, so a busy moment there doesn't break up the sound */
    struct sched_param rt = { .sched_priority = 20 };
    int plain = pthread_setschedparam(pthread_self(), SCHED_FIFO, &rt);
    fprintf(stderr, "brick audio: %s priority\n", plain ? "normal" : "real-time");
    struct timespec next; clock_gettime(CLOCK_MONOTONIC, &next);
    int16_t out[PERIOD * 2];
    for (;;) {
        for (int i = 0; i < nports; i++) if (ports[i].midi) ports[i].nev = ports[i].nstore = 0;
        unsigned char m[8];
        while (in && in->nev < NEV && recv(sock, m, sizeof m, MSG_DONTWAIT) == 3) jack_midi_event_write(in, 0, m, 3);
        if (callback) callback(PERIOD, callback_arg);
        if (disp) for (int i = 0; i < disp->nev; i++) {
            unsigned char *d = disp->store + disp->off[i];
            if (disp->size[i] == 1032 && !memcmp(d, "MOVEDISP", 8)) {
                FILE *f = fopen("/tmp/console-move.tmp", "wb");
                if (f) { fwrite(d + 8, 1, 1024, f); fclose(f); rename("/tmp/console-move.tmp", "/tmp/console-move.bin"); }
            }
        }
        for (int i = 0; i < PERIOD; i++) {
            float x = l ? l->audio[i] : 0, y = r ? r->audio[i] : 0;
            x = loud(x); y = loud(y);
            out[2 * i] = x * 32767; out[2 * i + 1] = y * 32767;
        }
        static int blocks, errors, peak;
        for (int i = 0; i < PERIOD * 2; i++) if (abs(out[i]) > peak) peak = abs(out[i]);
        if (++blocks >= RATE / PERIOD * 5) {
            if (peak || errors) fprintf(stderr, "brick audio: loudest %d of 32767, %d write errors\n", peak, errors);
            blocks = errors = peak = 0;
        }
        if (pcm) {
            long w = writei(pcm, out, PERIOD);
            if (w < 0) { errors++; recover(pcm, (int)w, 1); usleep(2000); }   /* (never a tight loop) */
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
