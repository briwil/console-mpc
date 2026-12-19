/*
 * jackshim.c - a tiny stand-in for libjack that runs Console's sound core on the Akai MPC Sample.
 *
 * Console's C core (pi-app/core/core.c) dlopen()s a libjack and uses ~15 functions. This library provides
 * exactly those, so the core runs unchanged:
 *     core_open("/path/to/libjack_mpc.so", "console")
 *
 *   audio out      the core's out_L / out_R -> ALSA hw:2,0 (stereo, 44100, S32_LE), 128 frames at a time
 *   audio in       silence for now (in_L / in_R)
 *   controls_in    the MPC's pads / buttons / knobs, turned into the Move's MIDI by mapping.h
 *   lights_out     the Move's pad / button lights, turned into MPC lights by mapping.h
 *   display_out    the Move's 128x64 1-bit screen ("MOVEDISP" + 1024 bytes), drawn 2x on the MPC's 320x240 screen
 *                  (draw_move_display). A native 320x240 interface can replace that one function later.
 *
 * The whole thing runs in one real-time thread (ALSA's blocking write paces it); the screen has its own thread.
 *
 * Built with no ARM headers: see build.sh. Host test: -DHOST_TEST (fake hardware), see test/.
 */
#include <stdint.h>
#include <stddef.h>

#ifdef HOST_TEST
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <pthread.h>
#include <unistd.h>
#include <fcntl.h>
#include <sys/socket.h>
#define EXPORT __attribute__((visibility("default")))
#else
#define EXPORT __attribute__((visibility("default")))
extern int open(const char *, int, ...);
extern int close(int);
extern long read(int, void *, unsigned long);
extern long write(int, const void *, unsigned long);
extern int ioctl(int, unsigned long, ...);
extern int access(const char *, int);
extern long lseek(int, long, int);
extern int usleep(unsigned);
extern int pthread_create(unsigned long *, const void *, void *(*)(void *), void *);
extern int pthread_join(unsigned long, void **);
struct sched_param_ { int prio; };
extern int sched_setscheduler(int, int, const struct sched_param_ *);
extern int snd_pcm_open(void **, const char *, int, int);
extern int snd_pcm_set_params(void *, int, int, unsigned, unsigned, int, unsigned);
extern long snd_pcm_writei(void *, const void *, unsigned long);
extern long snd_pcm_readi(void *, void *, unsigned long);
extern int snd_pcm_recover(void *, int, int);
extern int snd_pcm_close(void *);
extern int snd_pcm_start(void *);
extern int snd_pcm_prepare(void *);
extern void *memcpy(void *, const void *, unsigned long);
extern void *memset(void *, int, unsigned long);
extern int memcmp(const void *, const void *, unsigned long);
extern int socket(int, int, int);
extern int bind(int, const void *, unsigned);
extern long recv(int, void *, unsigned long, int);
#endif

#define O_RDWR_ 2
#define O_WRONLY_ 1
#define O_NONBLOCK_ 04000
#define FBIOGET_VSCREENINFO 0x4600
#define FBIOGET_FSCREENINFO 0x4602

#define RATE 44100
#define PERIOD 128
#define NPORTS 8
#define MIDI_STORE 4096
#define MIDI_EVENTS 128

/* ---------------------------------------------------------------- JACK-shaped data */

typedef struct { uint32_t time; size_t size; unsigned char *buffer; } jack_midi_event_t;
typedef int (*JackProcess)(uint32_t, void *);

struct mev { uint32_t time; uint32_t size; uint32_t off; };
struct port {
    char name[32];
    int midi, input, used;
    float audio[PERIOD * 2];
    struct mev ev[MIDI_EVENTS];
    int nev, nstore;
    unsigned char store[MIDI_STORE];
};

static struct port ports[NPORTS];
static int nports;
static JackProcess callback;
static void *callback_arg;
static volatile int running;
static unsigned long audio_thread, display_thread;
static int threads_started;

static int streq(const char *a, const char *b)
{
    while (*a && *a == *b) { a++; b++; }
    return *a == *b;
}

static struct port *find(const char *name)
{
    for (int i = 0; i < nports; i++)
        if (streq(ports[i].name, name)) return &ports[i];
    return 0;
}

/* ---------------------------------------------------------------- hardware (small, replaceable) */

static int midifd = -1, fbfd = -1;
static void *pcm;
static void *pcm_in;                                  /* the capture side (the mic / line inputs) of the same I2S card; NULL = no input */
static uint32_t fbw = 320, fbh = 240, fbstride = 1280, roff = 16, goff = 8, boff = 0;

struct fb_bitfield { uint32_t offset, length, msb_right; };
struct fb_var {
    uint32_t xres, yres, xres_virtual, yres_virtual, xoffset, yoffset, bits_per_pixel, grayscale;
    struct fb_bitfield red, green, blue, transp;
    uint32_t rest[20];
};
struct fb_fix { char id[16]; unsigned long smem_start; uint32_t smem_len, type, type_aux, visual;
                uint16_t xpanstep, ypanstep, ywrapstep; uint32_t line_length; unsigned long mmio_start;
                uint32_t mmio_len, accel; uint16_t caps, reserved[2]; };

#ifdef HOST_TEST
static int host_midi_inject_n;
static unsigned char host_midi_inject[1024];
static pthread_mutex_t host_lock = PTHREAD_MUTEX_INITIALIZER;
static FILE *host_log;
EXPORT void mpcshim_test_inject(const unsigned char *b, int n)
{
    pthread_mutex_lock(&host_lock);
    for (int i = 0; i < n && host_midi_inject_n < 1024; i++) host_midi_inject[host_midi_inject_n++] = b[i];
    pthread_mutex_unlock(&host_lock);
}
EXPORT void mpcshim_test_log(FILE *f) { host_log = f; }
EXPORT uint32_t mpcshim_test_screen[320 * 240];
EXPORT long mpcshim_test_frames;
EXPORT volatile int32_t mpcshim_test_peak;                /* the loudest output sample since the test last cleared it */
EXPORT volatile float mpcshim_test_click;                 /* how much the metronome has added */
#endif

/* a line in console/input-status.txt (added to; the file is small): "<a> <x> <b> <y>" */
static void in_status(const char *a, int x, const char *b, int y)
{
#ifndef HOST_TEST
    char t[160]; int n = 0;
    const char *w[2] = { a, b }; int v[2] = { x, y };
    for (int j = 0; j < 2; j++) {
        for (const char *q = w[j]; *q && n < 60 + j * 60; q++) t[n++] = *q;
        t[n++] = ' ';
        int z = v[j]; unsigned u = z < 0 ? (unsigned)(-(long)z) : (unsigned)z;
        if (z < 0) t[n++] = '-';
        char d[12]; int m = 0;
        do { d[m++] = (char)('0' + u % 10); u /= 10; } while (u);
        while (m) t[n++] = d[--m];
        t[n++] = j ? '\n' : ' ';
    }
    int fd = open("/data/UserData/console/input-status.txt", 01 | 0100 | 02000, 0644);      /* write, create, append */
    if (fd >= 0) { write(fd, t, (unsigned long)n); close(fd); }
#endif
}

static int hw_audio_open(void)
{
#ifdef HOST_TEST
    return 0;
#else
    for (int tries = 0; tries < 25; tries++) {
        if (snd_pcm_open(&pcm, "hw:2,0", 0, 0) == 0) {
            /* S32_LE = 10, RW_INTERLEAVED = 3, stereo, 44100, no resampling, 9 ms buffer */
            if (snd_pcm_set_params(pcm, 10, 3, 2, RATE, 0, 9000) == 0) {
                /* the inputs: SND_PCM_STREAM_CAPTURE = 1; if it can't be opened Console simply hears silence there */
                /* ON, unless the file /data/UserData/console/DISABLE_INPUT exists (a way back if the inputs ever upset the audio output) */
                /* Opened NON-BLOCKING (mode 1) and only ever read without waiting (hw_audio_read): whatever the inputs do,
                   the output's timing is never held up by them. What happened is written to console/input-status.txt. */
                int want_in = access("/data/UserData/console/DISABLE_INPUT", 0) != 0;
                pcm_in = 0;
                if (want_in) {
                    int ro = snd_pcm_open(&pcm_in, "hw:2,0", 1, 1), rp = -999;
                    if (ro == 0) {
                        rp = snd_pcm_set_params(pcm_in, 10, 3, 2, RATE, 0, 20000);
                        if (rp != 0) { snd_pcm_close(pcm_in); pcm_in = 0; }
                        else snd_pcm_start(pcm_in);
                    } else pcm_in = 0;
                    in_status("open", ro, "params", rp);
                }
                return 0;
            }
            snd_pcm_close(pcm);
            return -1;
        }
        usleep(200000);
    }
    return -1;
#endif
}

#ifdef HOST_TEST
EXPORT float mpcshim_test_input = 0.f;                   /* what the fake inputs hear */
#endif

/* one period of the inputs into in_L / in_R (silence when there is no capture device, it failed, or nothing has arrived yet).
   Never waits: it takes what the card has ready into a small queue and hands a period out of that.
   Two sources: the codec (hw:2,0: the built-in mic or the jacks on the back, whichever Console's INPUT setting switched on) and
   USB (hw:3,0: what the computer plays to "MPC Sample Audio"). /tmp/console-input holds "u" while USB is the one wanted. USB is
   only opened the first time it is asked for. Its clock is the computer's, not ours: the queue drops or waits a little now and
   then to stay in step. */
#define IN_RING 2048                                     /* frames (a power of two) */
struct capture { void *pcm; int32_t ring[IN_RING * 2]; int rd, fill, fails; long total, rest; };   /* fails: in a row; rest: periods to leave it alone */
static struct capture cap_main, cap_usb;
static volatile int in_usb;                              /* 1: the inputs are USB */

#ifndef HOST_TEST
static void cap_pump(struct capture *c, const char *name)
{
    static int32_t tmp[PERIOD * 4];
    if (!c->pcm) return;
    if (c->rest > 0) { c->rest--; return; }
    for (int pass = 0; pass < 6; pass++) {
        long k = snd_pcm_readi(c->pcm, tmp, PERIOD * 2);
        if (k == -11 || k == 0) break;                   /* EAGAIN: nothing ready */
        if (k < 0) {
            /* an overrun (or a suspend): start again. 400 failures in a row: leave it alone for 5 seconds, then try again.
               (Never closed here and never given up for good: a busy moment used to switch the inputs off until the next start.) */
            if (++c->fails > 400) { in_status(name, (int)k, "resting-after-frames", (int)c->total); c->fails = 0; c->rest = 1723; return; }
            snd_pcm_prepare(c->pcm);
            snd_pcm_start(c->pcm);
            break;
        }
        c->fails = 0;
        for (long i = 0; i < k; i++) {
            int w = (c->rd + c->fill) & (IN_RING - 1);
            c->ring[w * 2] = tmp[i * 2]; c->ring[w * 2 + 1] = tmp[i * 2 + 1];
            if (c->fill < IN_RING) c->fill++; else c->rd = (c->rd + 1) & (IN_RING - 1);
        }
        c->total += k;
        if (k < PERIOD * 2) break;
    }
    if (c->fill > PERIOD * 6) { int drop = c->fill - PERIOD * 2; c->rd = (c->rd + drop) & (IN_RING - 1); c->fill -= drop; }   /* fallen behind: catch up */
}

static void cap_take(struct capture *c, float *l, float *r)
{
    if (c->fill < PERIOD) return;                        /* (silence this period) */
    for (int i = 0; i < PERIOD; i++) {
        int k = (c->rd + i) & (IN_RING - 1);
        l[i] = (float)c->ring[k * 2] * (1.0f / 2147483648.0f);
        r[i] = (float)c->ring[k * 2 + 1] * (1.0f / 2147483648.0f);
    }
    c->rd = (c->rd + PERIOD) & (IN_RING - 1); c->fill -= PERIOD;
}
#endif

static void hw_audio_read(float *l, float *r)
{
#ifdef HOST_TEST
    for (int i = 0; i < PERIOD; i++) l[i] = r[i] = mpcshim_test_input * (in_usb ? 0.5f : 1.0f);
#else
    static long calls, usb_try;
    cap_main.pcm = pcm_in;
    if (!pcm_in) return;                                 /* the inputs are off (DISABLE_INPUT) */
    calls++;
    if (in_usb && !cap_usb.pcm && calls >= usb_try) {    /* USB wanted and not open: open it (again every 5 s if it can't be) */
        usb_try = calls + 1723;
        void *u = 0;
        int ro = snd_pcm_open(&u, "hw:3,0", 1, 1), rp = -999;
        if (ro == 0) {
            rp = snd_pcm_set_params(u, 10, 3, 2, RATE, 0, 9000);
            if (rp != 0) snd_pcm_close(u);
            else { snd_pcm_start(u); cap_usb.pcm = u; cap_usb.rd = cap_usb.fill = cap_usb.fails = 0; }
        }
        in_status("usb-open", ro, "params", rp);
    }
    cap_pump(&cap_main, "codec");
    pcm_in = cap_main.pcm;
    cap_pump(&cap_usb, "usb");
    if (calls == 1723) in_status("after-5s-frames", (int)cap_main.total, "errors", cap_main.fails);      /* about 5 s in: is anything arriving? */
    if (in_usb) { cap_main.rd = (cap_main.rd + cap_main.fill) & (IN_RING - 1); cap_main.fill = 0; cap_take(&cap_usb, l, r); }
    else { cap_usb.rd = (cap_usb.rd + cap_usb.fill) & (IN_RING - 1); cap_usb.fill = 0; cap_take(&cap_main, l, r); }
#endif
}

static void hw_audio_write(const int32_t *fr, int n)
{
#ifdef HOST_TEST
    for (int i = 0; i < n * 2; i++) { int32_t a = fr[i] < 0 ? -fr[i] : fr[i]; if (a > mpcshim_test_peak) mpcshim_test_peak = a; }
    mpcshim_test_frames += n;
    usleep(2900);
#else
    while (n > 0) {
        long r = snd_pcm_writei(pcm, fr, (unsigned long)n);
        if (r < 0) {
            if (snd_pcm_recover(pcm, (int)r, 1) < 0) return;
            continue;
        }
        fr += r * 2;
        n -= (int)r;
    }
#endif
}

static void dbg(char dir, const uint8_t *b, int n);

/* The panel's MIDI port is not always card 0: at some boots the DIN "External MIDI" is, and the panel is card 1 (the cards are numbered in the
   order they appear). Find it by its name, "Control Surface", in /proc/asound/cardN/midi0. -1: not there (yet). */
static int panel_card(void)
{
    char path[] = "/proc/asound/card0/midi0";
    for (int c = 0; c < 8; c++) {
        path[17] = (char)('0' + c);
        int fd = open(path, 0);
        if (fd < 0) continue;
        char b[32];
        long n = read(fd, b, sizeof b);
        close(fd);
        if (n >= 15 && memcmp(b, "Control Surface", 15) == 0) return c;
    }
    return -1;
}

static int hw_midi_open(void)
{
#ifdef HOST_TEST
    return 0;
#else
    for (int tries = 0; tries < 25; tries++) {
        {
            char dev[] = "/dev/snd/midiC0D0";
            int pc = panel_card();
            if (pc >= 0) dev[14] = (char)('0' + pc);
            midifd = pc >= 0 ? open(dev, O_RDWR_ | O_NONBLOCK_) : -1;
        }
        if (midifd >= 0) {
            /* The stock app asks for timestamped records (32-byte frames) and the kernel remembers that after it
               stops. We want plain MIDI bytes: SNDRV_RAWMIDI_IOCTL_PARAMS, stream = input, mode = 0 (no framing). */
            uint64_t p[6];
            memset(p, 0, sizeof p);
            ((int *)p)[0] = 1;            /* stream: input */
            p[1] = 4096;                  /* buffer_size */
            p[2] = 1;                     /* avail_min */
            int r = ioctl(midifd, 0xC0305710UL, p);
            if (r != 0) { uint8_t e = (uint8_t)(-r); dbg('E', &e, 1); }
            return 0;
        }
        usleep(200000);
    }
    return -1;
#endif
}

/* Debug log: only if the file /tmp/mpcbridge.log exists (touch it first). Lines: "I <hex bytes>" from the MPC, "O <hex bytes>" to it. */
#ifndef HOST_TEST
static int dbgfd = -2;
static void dbg(char dir, const uint8_t *b, int n)
{
    if (dbgfd == -2) dbgfd = open("/tmp/mpcbridge.log", O_WRONLY_ | 02000);
    if (dbgfd < 0) return;
    char line[200];
    int k = 0;
    line[k++] = dir;
    for (int i = 0; i < n && k < 190; i++) {
        static const char hx[] = "0123456789ABCDEF";
        line[k++] = ' '; line[k++] = hx[b[i] >> 4]; line[k++] = hx[b[i] & 15];
    }
    line[k++] = '\n';
    write(dbgfd, line, (unsigned long)k);
}
#else
static void dbg(char dir, const uint8_t *b, int n) { (void)dir; (void)b; (void)n; }
#endif

/* ---- the MIDI IN port (3.5 mm TRS, card "External MIDI"): a keyboard's notes go to Console on channel 1
   (the panel's are on channel 16), so Console plays them on the instrument you're on (mpcui/extmidi.py). ---- */
static void to_console(const uint8_t *m, int n);
static int extfd = -1;
static long ext_tries;

/* a MIDI byte stream to Note On / Note Off for Console (running status, realtime and sysex skipped); one per source,
   so the TRS port and the Pi (Bluetooth MIDI, below) never mix a message's bytes */
struct ext_parse { uint8_t st, d[2]; int n; };
static struct ext_parse ext_trs, ext_net;

static void ext_feed(struct ext_parse *p, const uint8_t *b, long r)
{
    for (long i = 0; i < r; i++) {
        uint8_t x = b[i];
        if (x >= 0xF8) continue;                               /* clock, active sensing ... */
        if (x & 0x80) { p->st = x >= 0xF0 ? 0 : x; p->n = 0; continue; }
        if (!p->st) continue;
        p->d[p->n++] = x;
        int need = ((p->st & 0xF0) == 0xC0 || (p->st & 0xF0) == 0xD0) ? 1 : 2;
        if (p->n < need) continue;
        p->n = 0;
        uint8_t k = p->st & 0xF0;
        if (k == 0x90 || k == 0x80) {
            uint8_t m[3] = { (uint8_t)(k == 0x90 && p->d[1] ? 0x90 : 0x80), p->d[0], k == 0x90 ? p->d[1] : 0 };
            to_console(m, 3);
        }
    }
}

/* MIDI from the wide screen's Pi over the USB cable (Bluetooth MIDI keyboards it is connected to: wide/btmidi.py):
   plain MIDI bytes in UDP packets to port 8739, treated as the MIDI IN port's */
#define NET_MIDI_PORT 8739
static int netfd = -2;
struct net_addr { uint16_t family, port; uint32_t addr; uint8_t zero[8]; };   /* (an IPv4 socket address, as Linux lays it out) */

static void net_poll(void)
{
    if (netfd == -2) {
        netfd = socket(2 /* AF_INET */, 2 /* SOCK_DGRAM */ | 04000 /* SOCK_NONBLOCK */, 0);
        if (netfd >= 0) {
            struct net_addr a;
            memset(&a, 0, sizeof a);
            a.family = 2;
            a.port = (uint16_t)((NET_MIDI_PORT >> 8) | ((NET_MIDI_PORT & 0xFF) << 8));     /* (big-endian) */
            a.addr = 0;                                                                  /* any address */
            if (bind(netfd, (void *)&a, sizeof a) < 0) { close(netfd); netfd = -1; }
        }
    }
    if (netfd < 0) return;
    uint8_t b[512];
    long r;
    while ((r = recv(netfd, b, sizeof b, 0)) > 0)
        ext_feed(&ext_net, b, r);
}

static int ext_card(void)
{
#ifdef HOST_TEST
    return -1;
#else
    char path[] = "/proc/asound/card0/midi0";
    for (int c = 0; c < 8; c++) {
        path[17] = (char)('0' + c);
        int fd = open(path, 0);
        if (fd < 0) continue;
        char b[32];
        long n = read(fd, b, sizeof b);
        close(fd);
        if (n >= 8 && memcmp(b, "External", 8) == 0) return c;
    }
    return -1;
#endif
}

static void ext_poll(void)
{
    net_poll();
#ifndef HOST_TEST
    if (extfd < 0) {
        if (ext_tries++ % 700) return;                       /* (about every 2 s until it is there) */
        int c = ext_card();
        if (c < 0) return;
        char dev[] = "/dev/snd/midiC0D0";
        dev[14] = (char)('0' + c);
        extfd = open(dev, 0 | O_NONBLOCK_);
        if (extfd < 0) return;
        uint64_t p[6];
        memset(p, 0, sizeof p);
        ((int *)p)[0] = 1; p[1] = 4096; p[2] = 1;            /* input, plain bytes (no timestamp framing) */
        ioctl(extfd, 0xC0305710UL, p);
        { int lf = open("/tmp/console-extmidi.txt", O_WRONLY_ | 0100 | 01000, 0644);
          if (lf >= 0) { char m[] = "MIDI IN open on card ?\n"; m[21] = dev[14]; write(lf, m, sizeof m - 1); close(lf); } }
    }
    uint8_t b[64];
    long r;
    while ((r = read(extfd, b, sizeof b)) > 0)
        ext_feed(&ext_trs, b, r);
#endif
}

static int hw_midi_read(uint8_t *b, int max)
{
#ifdef HOST_TEST
    pthread_mutex_lock(&host_lock);
    int n = host_midi_inject_n < max ? host_midi_inject_n : max;
    memcpy(b, host_midi_inject, (size_t)n);
    memmove(host_midi_inject, host_midi_inject + n, (size_t)(host_midi_inject_n - n));
    host_midi_inject_n -= n;
    pthread_mutex_unlock(&host_lock);
    return n;
#else
    long r = read(midifd, b, (unsigned long)max);
    if (r > 0) dbg('I', b, (int)r);
    return r > 0 ? (int)r : 0;
#endif
}

static void hw_midi_write(const uint8_t *b, int n)
{
#ifdef HOST_TEST
    if (host_log) {
        fputs("MPC<- ", host_log);
        for (int i = 0; i < n; i++) fprintf(host_log, "%02X ", b[i]);
        fputc('\n', host_log);
    }
#else
    dbg('O', b, n);
    int off = 0, spins = 0;
    while (off < n && spins < 200) {
        long r = write(midifd, b + off, (unsigned long)(n - off));
        if (r > 0) off += (int)r;
        else { usleep(300); spins++; }
    }
#endif
}

static int hw_fb_open(void)
{
#ifdef HOST_TEST
    return 0;
#else
    fbfd = open("/dev/fb0", O_RDWR_);
    if (fbfd < 0) return -1;
    struct fb_var v;
    struct fb_fix f;
    if (ioctl(fbfd, FBIOGET_VSCREENINFO, &v) == 0) {
        if (v.xres != 320 || v.yres != 240 || v.bits_per_pixel != 32) { close(fbfd); fbfd = -1; return -1; }
        roff = v.red.offset; goff = v.green.offset; boff = v.blue.offset;
    }
    fbstride = 1280;
    if (ioctl(fbfd, FBIOGET_FSCREENINFO, &f) == 0 && f.line_length) fbstride = f.line_length;
    int b = open("/sys/class/graphics/fb0/blank", O_WRONLY_);
    if (b >= 0) { write(b, "1", 1); write(b, "0", 1); close(b); }
    return 0;
#endif
}

/* ---------------------------------------------------------------- the host side of mapping.h */

#include "mapping.h"

#define PEND 256
static uint8_t pend[PEND][3];
static int npend;

static void to_console(const uint8_t *m, int n)
{
    if (npend >= PEND || n != 3) return;
    pend[npend][0] = m[0]; pend[npend][1] = m[1]; pend[npend][2] = m[2];
    npend++;
}

static void rec_light(int kind, int a, int r, int g, int b);          /* the screen recorder (screenrec.h) logs every light */

static void mpc_pad_light(int pad, int r, int g, int b)
{
    rec_light('P', pad, r, g, b);
    uint8_t m[12] = { 0xF0, 0x47, 0x7F, 0x5C, 0x65, 0x00, 0x04, (uint8_t)pad, (uint8_t)r, (uint8_t)g, (uint8_t)b, 0xF7 };
    hw_midi_write(m, 12);
}

static void mpc_btn_light(int note, int on)
{
    rec_light('B', note, on ? 2 : 0, 0, 0);
    uint8_t m[3] = { 0xB0, (uint8_t)note, (uint8_t)(on ? 0x02 : 0x00) };   /* 0 off, 1 lit, 2 brighter (7F is not "on" for most buttons) */
    hw_midi_write(m, 3);
}

/* ---------------------------------------------------------------- the screen */

/* The Move's screen as Console draws it: "MOVEDISP" + 1024 bytes, 8 strips of 128 bytes, bit 0 = top.
   Latest frame is handed to the screen thread; it never blocks the audio thread. */
static uint8_t frame[2][1024];
static volatile int frame_new = -1, frame_busy, frame_last = -1;
static uint32_t shadow[320 * 240], outbuf[320 * 240];

/* THE place to swap in a native 320x240 interface: this turns the Move's 1-bit screen into pixels.
   Today: each Move pixel becomes a 2x2 square, centred (256x128 of the 320x240). */
static void draw_move_display(const uint8_t *d)
{
    const uint32_t on = 0x00F2EBDD, off = 0x00000000;
    for (int y = 0; y < 128; y++) {
        for (int x = 0; x < 256; x++) {
            int sx = x / 2, sy = y / 2;
            int bit = (d[(sy / 8) * 128 + sx] >> (sy & 7)) & 1;
            shadow[(56 + y) * 320 + 32 + x] = bit ? on : off;
        }
    }
}

static void fb_flush(void)
{
#ifndef HOST_TEST
    if (fbfd < 0) return;
#endif
    for (uint32_t i = 0; i < 320 * 240; i++) {
        uint32_t c = shadow[i];
        outbuf[i] = (((c >> 16) & 255) << roff) | (((c >> 8) & 255) << goff) | ((c & 255) << boff);
    }
#ifdef HOST_TEST
    memcpy(mpcshim_test_screen, shadow, sizeof shadow);
#else
    if (fbstride == 1280) {
        lseek(fbfd, 0, 0);
        write(fbfd, outbuf, 320 * 240 * 4);
    } else {
        for (uint32_t y = 0; y < 240; y++) {
            lseek(fbfd, (long)(y * fbstride), 0);
            write(fbfd, &outbuf[y * 320], 320 * 4);
        }
    }
#endif
}

/* A native 320x240 screen from Console (mpcui/native.py): the file /tmp/console-native.rgb = "CNAT", a 32-bit counter,
   then 320*240 RGB bytes. Present = it is the screen (the Move's 1-bit frames are ignored); absent = the scaled Move screen. */
#define NATIVE_PATH "/tmp/console-native.rgb"
static uint32_t native_seq = 0xFFFFFFFFu;
static uint8_t nbuf[8 + 320 * 240 * 3];

static int was_native;

/* /tmp/console-pagemode: one letter from Console (and a second, y, while the instrument is a synth): T = the tape page (the pads are the step buttons there), P = steps selected, N = a page with no steps (SEQ does nothing), L = the roll sequencer (like N, but Undo / Redo and the metronome work), anything else = not */
static void pagemode_poll(void)
{
    {   /* /tmp/console-input: "u" = the inputs are USB (mpcui/inputsrc.py) */
        int fi = open("/tmp/console-input", 0);
        char w = 0;
        if (fi >= 0) { if (read(fi, &w, 1) != 1) w = 0; close(fi); }
        in_usb = (w == 'u');
    }
    int fd = open("/tmp/console-pagemode", 0);
    if (fd < 0) { page_tape = 0; page_tapeonly = 0; page_param = 0; page_nostep = 0; page_roll = 0; page_sound = 0; page_retrig = 0; page_seq = 0; page_song = 0; page_k1 = 0; page_arp = 0; page_padsn = 0; page_popn = 8; page_popmask = 0xFF; page_linear = 0; page_extra = 0; return; }
    char two[8] = { 0, 0, 0, 0, 0, 0, 0, 0 };
    long n = read(fd, two, 8);
    char ch = two[0];
    close(fd);
    int knobs_mask = 0xFF;                                           /* (m<2 hex digits>: which pads are settings, when they are not the first k) */
    int knobs_n = 8;                                                 /* (8: every pad is a knob, unless the page says fewer) */
    page_linear = 0;
    page_extra = 0;
    for (int i = 1; i < n; i++) {                                    /* the letters after the page's: y = a synth (the note pads run in order); n<k> = k settings on the page */
        if (two[i] == 'y') page_linear = 1;
        else if (two[i] == 'c') page_extra = 1;
        else if (two[i] == 'n' && i + 1 < n && two[i + 1] >= '0' && two[i + 1] <= '8') { knobs_n = two[i + 1] - '0'; i++; }
        else if (two[i] == 'm' && i + 2 < n) {
            int hi = two[i + 1] <= '9' ? two[i + 1] - '0' : two[i + 1] - 'a' + 10, lo = two[i + 2] <= '9' ? two[i + 2] - '0' : two[i + 2] - 'a' + 10;
            if (hi >= 0 && hi < 16 && lo >= 0 && lo < 16) knobs_mask = hi * 16 + lo;
            i += 2;
        }
    }
    if (n >= 1) { page_tape = (ch == 'T' || ch == 'A' || ch == 'W'); page_song = (ch == 'W'); page_song_n = (ch == 'W' && n >= 2 && two[1] >= '0' && two[1] <= '9') ? two[1] - '0' : 8; page_tapeonly = (ch == 'A'); page_param = (ch == 'P'); page_nostep = (ch == 'N' || ch == 'Q' || ch == 'R' || ch == 'L'); page_roll = (ch == 'L'); page_sound = (ch == 'Q' || ch == 'R'); page_retrig = (ch == 'Q' || ch == 'P'); page_seq = (ch == 'S' || ch == 'P' || ch == 'U' || ch == 'B' || ch == 'V' || ch == 'L'); page_padsn = (ch == 'X') ? 5 : (ch == 'Z') ? 4 : 0; page_popn = (ch == 'U') ? 7 : (ch == 'B') ? 3 : page_padsn ? page_padsn : knobs_n; page_arp = (ch == 'U' || ch == 'B' || page_padsn > 0); page_k1 = (ch == 'Q'); page_popmask = knobs_mask; }
}

/* ---- the metronome: /tmp/console-metro = "on volume bpm*100 beats-per-bar t0_ns" (Console writes it while recording; t0 = a bar's start on CLOCK_MONOTONIC) ---- */
struct mts { long tv_sec; long tv_nsec; };
extern int mpc_clock(int, void *) __asm__("clock_gettime");
static volatile int metro_on, metro_vol;
static volatile long long metro_beat_ns, metro_t0;
static volatile int metro_bar = 4;
static void metro_poll(void)
{
    int fd = open("/tmp/console-metro", 0);
    if (fd < 0) { metro_on = 0; return; }
    char b[96];
    long n = read(fd, b, sizeof b - 1);
    close(fd);
    if (n <= 0) { metro_on = 0; return; }
    b[n] = 0;
    long long v[6] = { 0, 0, 0, 0, 0, 0 };
    int k = 0;
    for (long i = 0; i < n && k < 6; i++) {
        if (b[i] >= '0' && b[i] <= '9') v[k] = v[k] * 10 + (b[i] - '0');
        else if (i > 0 && b[i - 1] >= '0' && b[i - 1] <= '9') k++;
    }
    if (v[2] < 3000 || v[2] > 30000 || v[3] < 1) { metro_on = 0; return; }
    metro_vol = (int)(v[1] > 100 ? 100 : v[1]);
    metro_beat_ns = 6000000000000LL / v[2];
    metro_bar = (int)v[3];
    metro_t0 = v[4];
    {   /* Console rewrites the file every few tenths of a second while it is recording; if that stops, so do the clicks */
        static long long last_t0, last_beat, last_change;
        struct mts ts;
        mpc_clock(1, &ts);
        long long now = (long long)ts.tv_sec * 1000000000LL + ts.tv_nsec;
        if (v[4] != last_t0 || v[5] != last_beat) { last_t0 = v[4]; last_beat = v[5]; last_change = now; }      /* (v[5]: a count Console adds each time it writes) */
        metro_on = (v[0] && now - last_change < 1500000000LL) ? 1 : 0;
    }
}

/* the click: a short sine burst (a rotating oscillator: no libm), 1100 Hz, 1700 Hz on the first beat of a bar */
static int click_left;
static float click_y1, click_y2, click_c2, click_env;
static void click_start(int accent)
{
    click_left = 1100;
    click_env = 1.f;
    click_c2 = accent ? 1.94156f : 1.97548f;           /* 2 * cos(2 pi f / 44100) */
    click_y2 = 0.f;
    click_y1 = accent ? 0.23983f : 0.15610f;            /* sin(w) */
}

static void metro_mix(float *l, float *r)
{
    if (!metro_on && !click_left) return;
    struct mts ts;
    mpc_clock(1, &ts);
    long long now = (long long)ts.tv_sec * 1000000000LL + ts.tv_nsec;
    int next_i = -1; long long next_at = 0;
    static long long last_beat; static int primed;
    if (!metro_on) primed = 0;
    if (metro_on && metro_beat_ns > 0) {
        /* the newest beat that falls before the end of this block. A beat that came while this thread was late (the blocks are not
           perfectly even) is still clicked, a moment late, instead of being stepped over. */
        long long span = (long long)PERIOD * 1000000000LL / RATE;
        long long rel = now + span - 1 - metro_t0;
        long long m = rel / metro_beat_ns;
        if (rel % metro_beat_ns < 0) m--;                           /* (round down, also before t0) */
        long long at = metro_t0 + m * metro_beat_ns;
        if (!primed) { primed = 1; last_beat = (at >= now || now - at < 150000000LL) ? m - 1 : m; }     /* (just switched on: the beat that started it is still clicked, if it was only a moment ago) */
        if (m < last_beat) last_beat = m;                           /* (the grid was moved back: carry on from here) */
        if (m > last_beat) {
            next_i = at >= now ? (int)((at - now) * RATE / 1000000000LL) : 0;
            long long bm = m % metro_bar; if (bm < 0) bm += metro_bar;
            next_at = bm == 0;
            last_beat = m;
        }
    }
    float gain = metro_vol / 100.f * 0.5f;
    for (int i = 0; i < PERIOD; i++) {
        if (i == next_i) click_start((int)next_at);
        if (click_left > 0) {
            float y = click_y1;
            float ny = click_c2 * click_y1 - click_y2;
            click_y2 = click_y1; click_y1 = ny;
            float o = y * click_env * gain;
#ifdef HOST_TEST
            mpcshim_test_click += o < 0 ? -o : o;
#endif
            click_env *= 0.9945f;
            click_left--;
            if (l) l[i] += o;
            if (r) r[i] += o;
        }
    }
}

#include "screenrec.h"

static int native_poll(void)
{
    int fd = open(NATIVE_PATH, 0);
    if (fd < 0) { native_seq = 0xFFFFFFFFu; return 0; }
    long n = read(fd, nbuf, 8);
    if (n != 8 || memcmp(nbuf, "CNAT", 4) != 0) { close(fd); return 0; }
    uint32_t seq;
    memcpy(&seq, nbuf + 4, 4);
    if (seq != native_seq) {
        long got = 0;
        while (got < 320 * 240 * 3) {
            long r = read(fd, nbuf + 8 + got, (unsigned long)(320 * 240 * 3 - got));
            if (r <= 0) break;
            got += r;
        }
        if (got == 320 * 240 * 3) {
            for (int i = 0; i < 320 * 240; i++)
                shadow[i] = ((uint32_t)nbuf[8 + i * 3] << 16) | ((uint32_t)nbuf[9 + i * 3] << 8) | nbuf[10 + i * 3];
            native_seq = seq;
            fb_flush();
            rec_frame(shadow);
        }
    }
    close(fd);
    return 1;
}

/* ---- the demo runner (tools/demo): /tmp/console-inject = lines of panel messages in hex ("90 0C 7F"), appended as they are
   due. They go in as if the panel had sent them (the mapping, the screen recorder's controls.txt), so a scripted demo looks
   and records like a person playing. The display thread reads the new lines; the audio thread takes them from a ring. ---- */
#define INJECT_PATH "/tmp/console-inject"
#define INJ_RING 4096
static uint8_t inj_ring[INJ_RING];
static unsigned inj_w, inj_r;                 /* written by the display thread, read by the audio thread */
static long inj_off;
static char inj_line[256];
static int inj_len;
static int inj_started;                       /* the first look has been made */

static int hexval(char c)
{
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
}

static void inject_line(const char *l, int n)
{
    uint8_t b[64];
    int k = 0, v = -1;
    for (int i = 0; i <= n && k < 64; i++) {
        int h = i < n ? hexval(l[i]) : -1;
        if (h >= 0) v = v < 0 ? h : (v << 4 | h);
        else if (v >= 0) { b[k++] = (uint8_t)v; v = -1; }
    }
    unsigned w = inj_w, rd = __atomic_load_n(&inj_r, __ATOMIC_ACQUIRE);
    if (k == 0 || INJ_RING - (w - rd) < (unsigned)k) return;             /* (full: dropped whole, never half a message) */
    for (int i = 0; i < k; i++) inj_ring[(w + (unsigned)i) & (INJ_RING - 1)] = b[i];
    __atomic_store_n(&inj_w, w + (unsigned)k, __ATOMIC_RELEASE);
}

static void inject_poll(void)
{
    int fd = open(INJECT_PATH, 0);
    if (fd < 0) { inj_off = 0; inj_len = 0; inj_started = 1; return; }
    long end = lseek(fd, 0, 2);
    if (!inj_started) { inj_started = 1; inj_off = end; }                  /* a file left from before Console started: not replayed */
    if (end < inj_off) { inj_off = 0; inj_len = 0; }                       /* a new file: from its start */
    if (end > inj_off && lseek(fd, inj_off, 0) == inj_off) {
        char buf[1024];
        long r;
        while ((r = read(fd, buf, sizeof buf)) > 0) {
            inj_off += r;
            for (long i = 0; i < r; i++) {
                if (buf[i] == '\n') { inject_line(inj_line, inj_len); inj_len = 0; }
                else if (inj_len < (int)sizeof inj_line) inj_line[inj_len++] = buf[i];
            }
        }
    }
    close(fd);
}

/* the audio thread: whatever has come in, as panel bytes */
static int inject_take(uint8_t *b, int max)
{
    unsigned rd = inj_r, w = __atomic_load_n(&inj_w, __ATOMIC_ACQUIRE);
    int n = 0;
    while (rd != w && n < max) b[n++] = inj_ring[rd++ & (INJ_RING - 1)];
    __atomic_store_n(&inj_r, rd, __ATOMIC_RELEASE);
    return n;
}

static void *display_main(void *arg)
{
    (void)arg;
    while (running) {
        pagemode_poll();
        inject_poll();
        metro_poll();
        rec_poll();
        if (native_poll()) { frame_new = -1; was_native = 1; usleep(16000); continue; }
        if (was_native) { was_native = 0; memset(shadow, 0, sizeof shadow); if (frame_last >= 0) frame_new = frame_last; }     /* back to the Move screen */
        int f = frame_new;
        if (f >= 0) {
            frame_busy = f;
            frame_new = -1;
            draw_move_display(frame[f]);
            fb_flush();
            rec_frame(shadow);
        }
        usleep(16000);
    }
    return 0;
}

/* ---------------------------------------------------------------- the audio thread */

static int32_t outbuf32[PERIOD * 2];

/* The sound core hands over its sound before the volume knob (and the knob's level) each block: the screen recorder records that,
   so a recording is never quieter, or silent, because the volume knob was down. The metronome follows the knob only in what you hear. */
static float pre_l[PERIOD], pre_r[PERIOD], pre_master = 1.f;
static int pre_ok;
EXPORT void mpcshim_rec_premaster(const float *l, const float *r, int n, float master)
{
    if (n != PERIOD || !l || !r) return;
    memcpy(pre_l, l, sizeof pre_l);
    memcpy(pre_r, r, sizeof pre_r);
    pre_master = master;
    pre_ok = 1;
}

static void handle_outputs(void)
{
    struct port *lights = find("lights_out"), *disp = find("display_out");
    if (lights) {
        for (int i = 0; i < lights->nev; i++)
            lights_from_console(lights->store + lights->ev[i].off, (int)lights->ev[i].size);
    }
    if (disp) {
        for (int i = 0; i < disp->nev; i++) {
            if (disp->ev[i].size == 1032 && memcmp(disp->store + disp->ev[i].off, "MOVEDISP", 8) == 0) {
                int slot = frame_busy ? 0 : 1;
                memcpy(frame[slot], disp->store + disp->ev[i].off + 8, 1024);
                frame_last = slot;
                frame_new = slot;
            }
        }
    }
}

static void *audio_main(void *arg)
{
    (void)arg;
#ifndef HOST_TEST
    struct sched_param_ sp = { 80 };
    sched_setscheduler(0, 1, &sp);                       /* SCHED_FIFO; fine if it is refused */
#endif
    struct port *cin = find("controls_in"), *ol = find("out_L"), *orr = find("out_R");
    struct port *il = find("in_L"), *ir = find("in_R");
    mapping_init();
    int heard = 0, hello_n = 0;
    (void)hello_n;
#ifndef HOST_TEST
    /* The panel's start-up handshake, exactly what the stock app sends when it starts (recorded with panelsniff): an Identity
       Request, then the message F0 47 7F 5C 42 00 00 F7 (the panel answers with its knob positions). Without it, a panel whose
       stock app was stopped too early stays silent. Harmless if it has been done already. */
    {
        static const uint8_t ident[6] = { 0xF0, 0x7E, 0x00, 0x06, 0x01, 0xF7 };
        static const uint8_t start[8] = { 0xF0, 0x47, 0x7F, 0x5C, 0x42, 0x00, 0x00, 0xF7 };
        hw_midi_write(ident, 6);
        usleep(150000);
        hw_midi_write(start, 8);
        usleep(150000);
    }
#endif
    while (running) {
        uint8_t raw[64];
        int n;
        while ((n = hw_midi_read(raw, sizeof raw)) > 0) {
            heard = 1;
            rec_midi(raw, n);
            for (int i = 0; i < n; i++) mpc_midi_byte(raw[i]);
        }
        while ((n = inject_take(raw, sizeof raw)) > 0) {                      /* the demo runner's presses, as the panel's */
            rec_midi(raw, n);
            for (int i = 0; i < n; i++) mpc_midi_byte(raw[i]);
        }
#ifndef HOST_TEST
        /* nothing from the panel yet: it may still be starting up and have missed the handshake: send it again, about once a
           second, for up to a minute (two messages a few cycles apart) */
        if (!heard && hello_n < 20000) {
            hello_n++;
            if (hello_n % 344 == 0) {
                static const uint8_t ident2[6] = { 0xF0, 0x7E, 0x00, 0x06, 0x01, 0xF7 };
                hw_midi_write(ident2, 6);
            } else if (hello_n % 344 == 50) {
                static const uint8_t start2[8] = { 0xF0, 0x47, 0x7F, 0x5C, 0x42, 0x00, 0x00, 0xF7 };
                hw_midi_write(start2, 8);
                refresh_pads(); refresh_buttons();          /* and the lights again, in case it missed those too */
            }
        }
#endif
        mapping_tick();
        ext_poll();

        if (il) memset(il->audio, 0, sizeof il->audio);
        if (ir) memset(ir->audio, 0, sizeof ir->audio);
        if (il && ir) hw_audio_read(il->audio, ir->audio);
        for (int i = 0; i < nports; i++)
            if (ports[i].midi && !ports[i].input) { ports[i].nev = 0; ports[i].nstore = 0; }
        if (cin) {
            cin->nev = 0; cin->nstore = 0;
            for (int i = 0; i < npend && cin->nev < MIDI_EVENTS; i++) {
                struct mev *e = &cin->ev[cin->nev++];
                e->time = 0; e->size = 3; e->off = (uint32_t)cin->nstore;
                memcpy(cin->store + cin->nstore, pend[i], 3);
                cin->nstore += 3;
            }
            npend = 0;
        }
        pre_ok = 0;
        if (callback) callback(PERIOD, callback_arg);
        handle_outputs();

        static float clk[PERIOD];
        memset(clk, 0, sizeof clk);
        metro_mix(clk, 0);                                   /* the click alone, at its own level */
        {
            float g = pre_ok ? pre_master : 1.f;             /* (what you hear: under the volume knob, as the instruments are) */
            for (int i = 0; i < PERIOD; i++) {
                if (ol) ol->audio[i] += clk[i] * g;
                if (orr) orr->audio[i] += clk[i] * g;
            }
        }
        for (int i = 0; i < PERIOD; i++) {
            float l = ol ? ol->audio[i] : 0, r = orr ? orr->audio[i] : 0;
            if (l > 1.f) l = 1.f; else if (l < -1.f) l = -1.f;
            if (r > 1.f) r = 1.f; else if (r < -1.f) r = -1.f;
            outbuf32[i * 2] = (int32_t)(l * 2147483520.f);
            outbuf32[i * 2 + 1] = (int32_t)(r * 2147483520.f);
            if (ol) ol->audio[i] = l;
            if (orr) orr->audio[i] = r;
        }
        if (pre_ok) {                                        /* record the sound before the volume knob */
            static float rl[PERIOD], rr[PERIOD];
            for (int i = 0; i < PERIOD; i++) {
                float l = pre_l[i] + clk[i], r = pre_r[i] + clk[i];
                rl[i] = l > 1.f ? 1.f : l < -1.f ? -1.f : l;
                rr[i] = r > 1.f ? 1.f : r < -1.f ? -1.f : r;
            }
            rec_audio(rl, rr, PERIOD);
        } else
            rec_audio(ol ? ol->audio : 0, orr ? orr->audio : 0, PERIOD);
        hw_audio_write(outbuf32, PERIOD);
    }
    return 0;
}

/* ---------------------------------------------------------------- the JACK functions Console's core uses */

EXPORT void *jack_client_open(const char *name, int options, int *status, ...)
{
    (void)name; (void)options;
    if (status) *status = 0;
    nports = 0;
    memset(ports, 0, sizeof ports);
    return (void *)&ports[0];                            /* any non-NULL handle */
}

EXPORT int jack_client_close(void *c) { (void)c; return 0; }

EXPORT void *jack_port_register(void *c, const char *name, const char *type, unsigned long flags, unsigned long bs)
{
    (void)c; (void)bs;
    if (nports >= NPORTS) return 0;
    struct port *p = &ports[nports++];
    int i = 0;
    while (name[i] && i < 31) { p->name[i] = name[i]; i++; }
    p->name[i] = 0;
    p->midi = type[0] == '8';                           /* "8 bit raw midi" vs "32 bit float mono audio" */
    p->input = (flags & 1) != 0;
    p->used = 1;
    return p;
}

EXPORT void *jack_port_get_buffer(void *p, uint32_t n)
{
    (void)n;
    struct port *q = p;
    return q->midi ? (void *)q : (void *)q->audio;
}

EXPORT int jack_set_process_callback(void *c, JackProcess cb, void *arg)
{
    (void)c;
    callback = cb; callback_arg = arg;
    return 0;
}

EXPORT int jack_connect(void *c, const char *a, const char *b) { (void)c; (void)a; (void)b; return 0; }
EXPORT uint32_t jack_get_sample_rate(void *c) { (void)c; return RATE; }
EXPORT uint32_t jack_get_buffer_size(void *c) { (void)c; return PERIOD; }
EXPORT float jack_cpu_load(void *c) { (void)c; return 0.f; }

EXPORT uint32_t jack_midi_get_event_count(void *b) { return (uint32_t)((struct port *)b)->nev; }

EXPORT int jack_midi_event_get(jack_midi_event_t *ev, void *b, uint32_t i)
{
    struct port *p = b;
    if ((int)i >= p->nev) return -1;
    ev->time = p->ev[i].time;
    ev->size = p->ev[i].size;
    ev->buffer = p->store + p->ev[i].off;
    return 0;
}

EXPORT void jack_midi_clear_buffer(void *b)
{
    struct port *p = b;
    p->nev = 0;
    p->nstore = 0;
}

EXPORT int jack_midi_event_write(void *b, uint32_t time, const unsigned char *data, size_t size)
{
    struct port *p = b;
    if (p->nev >= MIDI_EVENTS || p->nstore + (int)size > MIDI_STORE) return -1;
    struct mev *e = &p->ev[p->nev++];
    e->time = time; e->size = (uint32_t)size; e->off = (uint32_t)p->nstore;
    memcpy(p->store + p->nstore, data, size);
    p->nstore += (int)size;
    return 0;
}

EXPORT int jack_activate(void *c)
{
    (void)c;
    if (threads_started) return 0;
    if (hw_audio_open() != 0) return -1;
    if (hw_midi_open() != 0) return -2;
    hw_fb_open();                                        /* no screen is not fatal */
    running = 1;
#ifdef HOST_TEST
    pthread_t a, d, w;
    pthread_create(&a, 0, audio_main, 0);
    pthread_create(&d, 0, display_main, 0);
    rec_thread_started = pthread_create(&w, 0, rec_main, 0) == 0;
    audio_thread = (unsigned long)a;
    display_thread = (unsigned long)d;
    rec_thread = (unsigned long)w;
#else
    if (pthread_create(&audio_thread, 0, audio_main, 0)) return -3;
    pthread_create(&display_thread, 0, display_main, 0);
    rec_thread_started = pthread_create(&rec_thread, 0, rec_main, 0) == 0;   /* the screen recorder's writer (idle until it is switched on) */
#endif
    threads_started = 1;
    return 0;
}

EXPORT int jack_deactivate(void *c)
{
    (void)c;
    if (!threads_started) return 0;
    running = 0;
#ifdef HOST_TEST
    pthread_join((pthread_t)audio_thread, 0);
    pthread_join((pthread_t)display_thread, 0);
    if (rec_thread_started) pthread_join((pthread_t)rec_thread, 0);
#else
    pthread_join(audio_thread, 0);
    pthread_join(display_thread, 0);
    if (rec_thread_started) pthread_join(rec_thread, 0);           /* (it finishes a recording that was still going: Console was quit) */
#endif
    rec_thread_started = 0;
    threads_started = 0;
    for (int i = 0; i < 16; i++) mpc_pad_light(i, 0, 0, 0);
    return 0;
}
