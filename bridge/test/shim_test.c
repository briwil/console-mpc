/*
 * shim_test.c - host test for the bridge (fake hardware). Run through bridge/test/run.sh.
 *
 * A: a stand-in "core" drives the shim through the same JACK calls Console's core makes. Checks MPC input ->
 *    Move messages, Move lights -> MPC lights, the screen, and the audio loop.
 * B: Console's real core (libconsolecore) is opened on the shim, must report success, and then runs for a while.
 */
#include <dlfcn.h>
#include <stdint.h>
#include <stdio.h>
#include <time.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#define send sys_send                     /* (this file has its own send(): the system's is renamed while its header is read) */
#include <sys/socket.h>
#include <netinet/in.h>
#include <arpa/inet.h>
#undef send

typedef struct { uint32_t time; size_t size; unsigned char *buffer; } jack_midi_event_t;
typedef int (*JackProcess)(uint32_t, void *);

static volatile int keep_abs;                 /* 1: CC 115 (K1's position) is recorded too */
static void *lib;
#define FN(ret, name, args) static ret (*name) args
FN(void *, c_open, (const char *, int, int *, ...));
FN(void *, c_port, (void *, const char *, const char *, unsigned long, unsigned long));
FN(void *, c_buf, (void *, uint32_t));
FN(int, c_cb, (void *, JackProcess, void *));
FN(int, c_activate, (void *));
FN(int, c_deactivate, (void *));
FN(uint32_t, m_count, (void *));
FN(int, m_get, (jack_midi_event_t *, void *, uint32_t));
FN(void, m_clear, (void *));
FN(int, m_write, (void *, uint32_t, const unsigned char *, size_t));
static void (*inject)(const unsigned char *, int);
static void (*set_log)(FILE *);
static uint32_t *screen;
static long *frames;

static int failures;
#define CHECK(cond, msg) do { if (!(cond)) { printf("FAIL: %s\n", msg); failures++; } else printf("ok:   %s\n", msg); } while (0)

static void *cl, *p_ol, *p_or, *p_cin, *p_lights, *p_disp;
static unsigned char got[1024][3];
static volatile int ngot;
static volatile int sent_lights;
static unsigned char lightmsgs[4][3] = { { 0x9F, 68, 127 }, { 0x9F, 69, 120 }, { 0xBF, 85, 127 }, { 0x9F, 16, 120 } };

static void *p_il;
static volatile float in_seen;
static int fake_process(uint32_t n, void *arg)
{
    (void)arg;
    if (p_il) in_seen = ((float *)c_buf(p_il, n))[5];
    float *l = c_buf(p_ol, n), *r = c_buf(p_or, n);
    static float ph;
    for (uint32_t i = 0; i < n; i++) { l[i] = r[i] = 0.2f * (ph < 0.5f ? 1 : -1); ph += 440.f / 44100.f; if (ph >= 1) ph -= 1; }
    void *cin = c_buf(p_cin, n);
    uint32_t k = m_count(cin);
    for (uint32_t i = 0; i < k; i++) {
        jack_midi_event_t ev;
        if (m_get(&ev, cin, i) == 0 && ev.size == 3 && ngot < 1024) {
            if (!keep_abs && ev.buffer[0] == 0xBF && ev.buffer[1] == 115) continue;   /* (K1's position message: only the tests that ask for it count it) */
            memcpy(got[ngot], ev.buffer, 3);
            ngot++;
        }
    }
    void *lo = c_buf(p_lights, n), *dd = c_buf(p_disp, n);
    m_clear(lo);
    m_clear(dd);
    if (sent_lights == 1) {
        for (int i = 0; i < 4; i++) m_write(lo, 0, lightmsgs[i], 3);
        unsigned char d[1032];
        memset(d, 0, sizeof d);
        memcpy(d, "MOVEDISP", 8);
        d[8 + 0] = 0x01;                      /* pixel (0,0) on */
        d[8 + 128 * 7 + 127] = 0x80;          /* pixel (127,63) on */
        m_write(dd, 0, d, 1032);
        sent_lights = 2;
    }
    return 0;
}

static void send(const unsigned char *b, int n) { inject(b, n); usleep(30000); }

static volatile int fast_n, fast_voice, fast_vel_got;
static void fast_render(float *out, int n) { memset(out, 0, sizeof(float) * 8 * n); }
static void fast_trigger(int voice, int vel) { fast_voice = voice; fast_vel_got = vel; fast_n++; }

static int expect(int idx, int a, int b, int c)
{
    return idx < ngot && got[idx][0] == a && got[idx][1] == b && got[idx][2] == c;
}

int main(int argc, char **argv)
{
    if (argc < 3) { fprintf(stderr, "usage: shim_test libjack_mpc_host.so libconsolecore_host.so\n"); return 2; }
    lib = dlopen(argv[1], RTLD_NOW | RTLD_GLOBAL);
    if (!lib) { printf("dlopen: %s\n", dlerror()); return 2; }
#define G(v, n) *(void **)&v = dlsym(lib, n); if (!v) { printf("missing %s\n", n); return 2; }
    G(c_open, "jack_client_open"); G(c_port, "jack_port_register"); G(c_buf, "jack_port_get_buffer");
    G(c_cb, "jack_set_process_callback"); G(c_activate, "jack_activate"); G(c_deactivate, "jack_deactivate");
    G(m_count, "jack_midi_get_event_count"); G(m_get, "jack_midi_event_get"); G(m_clear, "jack_midi_clear_buffer");
    G(m_write, "jack_midi_event_write"); G(inject, "mpcshim_test_inject"); G(set_log, "mpcshim_test_log");
    screen = dlsym(lib, "mpcshim_test_screen"); frames = dlsym(lib, "mpcshim_test_frames");
    FILE *lg = fopen("/tmp/shim_test_leds.txt", "w");
    set_log(lg);

    int st;
    cl = c_open("t", 1, &st);
    p_ol = c_port(cl, "out_L", "32 bit float mono audio", 2, 0);
    p_or = c_port(cl, "out_R", "32 bit float mono audio", 2, 0);
    p_il = c_port(cl, "in_L", "32 bit float mono audio", 1, 0);
    c_port(cl, "in_R", "32 bit float mono audio", 1, 0);
    p_cin = c_port(cl, "controls_in", "8 bit raw midi", 1, 0);
    p_lights = c_port(cl, "lights_out", "8 bit raw midi", 2, 0);
    p_disp = c_port(cl, "display_out", "8 bit raw midi", 2, 0);
    c_cb(cl, fake_process, 0);
    CHECK(c_activate(cl) == 0, "A: activate");
    usleep(100000);
    CHECK(*frames > 1000, "A: audio loop is running");

#ifdef RETRIG_TEST
    {   /* the drum repeat in knob mode: only while a pad is held and the encoder is turning, and only on a sound page */
        { FILE *pf = fopen("/tmp/console-pagemode", "wb"); fputc('Q', pf); fclose(pf); }
        usleep(400000);
        send((unsigned char[]){ 0x99, 37, 90 }, 3);
        send((unsigned char[]){ 0x89, 37, 0 }, 3);                    /* last drum = note 68 */
        send((unsigned char[]){ 0x90, 0x00, 0x7F }, 3);
        send((unsigned char[]){ 0x80, 0x00, 0x00 }, 3);               /* knob mode on */
        send((unsigned char[]){ 0x99, 42, 80 }, 3);                   /* hold pad 3 */
        int before = ngot;
        for (int i = 0; i < 10; i++) { send((unsigned char[]){ 0xB0, 0x64, 0x01 }, 3); usleep(170000); }
        CHECK(ngot - before >= 10, "R: turning in knob mode repeats the last drum about every 0.4 s");
        usleep(1200000);
        int after = ngot;
        usleep(1000000);
        CHECK(ngot == after, "R: no repeats once the encoder stops");
        int hits = 0, offs = 0;
        for (int i = before; i < ngot; i++) if (got[i][0] == 0x9F && got[i][1] == 68 && got[i][2] == 100) hits++;
        for (int i = before; i < ngot; i++) if (got[i][0] == 0x8F && got[i][1] == 68) offs++;
        CHECK(hits >= 3 && hits <= 7 && offs == hits, "R: 3-7 repeats, and every repeat gets its note-off");
        { FILE *pf = fopen("/tmp/console-pagemode", "wb"); fputc('O', pf); fclose(pf); }   /* song, punch FX, automation ...: no repeats */
        usleep(400000);
        before = ngot;
        for (int i = 0; i < 10; i++) { send((unsigned char[]){ 0xB0, 0x64, 0x01 }, 3); usleep(170000); }
        int again = 0;
        for (int i = before; i < ngot; i++) if (got[i][0] == 0x9F && got[i][1] == 68 && got[i][2] == 100) again++;
        CHECK(again == 0, "R: no repeats on a page that is not a sound page");
        remove("/tmp/console-pagemode");
        printf(failures ? "FAILED\n" : "ALL PASSED\n");
        return failures ? 1 : 0;
    }
#endif
    /* pad 1 (bottom left) down / up -> Move pad note 68 */
    send((unsigned char[]){ 0x99, 37, 90 }, 3);
    send((unsigned char[]){ 0x89, 37, 0 }, 3);
    CHECK(expect(0, 0x9F, 68, 90) && expect(1, 0x8F, 68, 0), "A: pad 1 -> Move note 68 on/off");
    /* pad 16 (top right of the left half) -> row 3, col 3 = 68 + 24 + 3 = 95 */
    send((unsigned char[]){ 0x99, 53, 100 }, 3);
    send((unsigned char[]){ 0x89, 53, 0 }, 3);
    CHECK(expect(2, 0x9F, 95, 100) && expect(3, 0x8F, 95, 0), "A: pad 16 -> Move note 95");
    /* PLAY button */
    send((unsigned char[]){ 0x90, 0x52, 0x7F }, 3);
    send((unsigned char[]){ 0x80, 0x52, 0x00 }, 3);
    CHECK(expect(4, 0xBF, 85, 127) && expect(5, 0xBF, 85, 0), "A: PLAY -> Move Play (CC 85)");
    /* K1: first value only primes; then +5 = five clicks right */
    send((unsigned char[]){ 0xB0, 0x10, 20 }, 3);
    send((unsigned char[]){ 0xB0, 0x10, 25 }, 3);
    CHECK(ngot == 6 + 5 && expect(6, 0xBF, 71, 1) && expect(10, 0xBF, 71, 1), "A: K1 +5 -> 5 clicks right on knob 1");
    send((unsigned char[]){ 0xB0, 0x10, 23 }, 3);
    CHECK(ngot == 13 && expect(11, 0xBF, 71, 127), "A: K1 -2 -> 2 clicks left");
    /* encoder */
    send((unsigned char[]){ 0xB0, 0x64, 0x7F }, 3);
    CHECK(expect(13, 0xBF, 14, 127), "A: encoder down -> jog wheel left");
    /* KNOB FX latches knob mode: pads 1-8 = knobs 1-8 (touch + encoder), pads 9-16 silent, no pad held = jog */
    send((unsigned char[]){ 0x90, 0x00, 0x7F }, 3);
    send((unsigned char[]){ 0x80, 0x00, 0x00 }, 3);
    send((unsigned char[]){ 0x99, 42, 80 }, 3);                       /* pad 3 down */
    send((unsigned char[]){ 0xB0, 0x64, 0x01 }, 3);
    send((unsigned char[]){ 0xB0, 0x64, 0x7F }, 3);
    send((unsigned char[]){ 0x89, 42, 0 }, 3);
    CHECK(expect(14, 0x9F, 2, 127) && expect(15, 0xBF, 73, 1) && expect(16, 0xBF, 73, 127) && expect(17, 0x8F, 2, 0),
          "A: knob mode: hold pad 3 -> touch knob 3, encoder turns Move knob 3 (CC 73), release ends the touch");
    send((unsigned char[]){ 0x99, 47, 80 }, 3);                       /* pad 10: silent */
    send((unsigned char[]){ 0x89, 47, 0 }, 3);
    send((unsigned char[]){ 0xB0, 0x64, 0x01 }, 3);                   /* no pad held: jog wheel */
    CHECK(ngot == 19 && expect(18, 0xBF, 14, 1), "A: knob mode: pad 10 silent; encoder alone = jog wheel");
    send((unsigned char[]){ 0xB0, 0x64, 0x7E }, 3);                   /* a quick turn left: -2 = two clicks left, never right */
    CHECK(ngot == 21 && expect(19, 0xBF, 14, 127) && expect(20, 0xBF, 14, 127), "A: jog wheel: 7E = two clicks left");
    send((unsigned char[]){ 0xB0, 0x64, 0x03 }, 3);                   /* +3 = three clicks right */
    CHECK(ngot == 24 && expect(21, 0xBF, 14, 1) && expect(23, 0xBF, 14, 1), "A: jog wheel: 03 = three clicks right");
    ngot = 19;                                                        /* (these five clicks are not part of the count below) */
    send((unsigned char[]){ 0x99, 37, 80 }, 3);                       /* pad 1 held, then KNOB FX off: touch ends */
    send((unsigned char[]){ 0x90, 0x00, 0x7F }, 3);
    send((unsigned char[]){ 0x80, 0x00, 0x00 }, 3);
    send((unsigned char[]){ 0x89, 37, 0 }, 3);
    CHECK(expect(19, 0x9F, 0, 127) && expect(20, 0x8F, 0, 0) && ngot == 21, "A: leaving knob mode ends a touch; no stray pad note-off");
    send((unsigned char[]){ 0xB0, 0x10, 24 }, 3);                     /* K1: 23 -> 24 = one click right on knob 1 */
    CHECK(expect(21, 0xBF, 71, 1) && ngot == 22, "A: K1 is always Move knob 1");
    /* SEQ: step mode; pad 5 -> step 20 (note 16 + 4) */
    send((unsigned char[]){ 0x90, 0x07, 0x7F }, 3);
    send((unsigned char[]){ 0x80, 0x07, 0x00 }, 3);
    send((unsigned char[]){ 0x99, 40, 80 }, 3);
    send((unsigned char[]){ 0x89, 40, 0 }, 3);
    CHECK(expect(22, 0x9F, 20, 80) && expect(23, 0x8F, 20, 0), "A: step mode: pad 5 -> step button 5 (note 20)");
    /* SEQ again, PAD BANK: pad 1 -> right half, note 72 */
    send((unsigned char[]){ 0x90, 0x07, 0x7F }, 3);
    send((unsigned char[]){ 0x80, 0x07, 0x00 }, 3);
    send((unsigned char[]){ 0x90, 0x23, 0x7F }, 3);
    send((unsigned char[]){ 0x80, 0x23, 0x00 }, 3);
    send((unsigned char[]){ 0x99, 37, 70 }, 3);
    send((unsigned char[]){ 0x89, 37, 0 }, 3);
    CHECK(expect(24, 0x9F, 72, 70) && expect(25, 0x8F, 72, 0), "A: PAD BANK: pad 1 -> right half (note 72)");
    /* released after a mode change still releases the right note */
    send((unsigned char[]){ 0x99, 37, 70 }, 3);
    send((unsigned char[]){ 0x90, 0x23, 0x7F }, 3);
    send((unsigned char[]){ 0x80, 0x23, 0x00 }, 3);
    send((unsigned char[]){ 0x89, 37, 0 }, 3);
    CHECK(expect(26, 0x9F, 72, 70) && expect(27, 0x8F, 72, 0), "A: note-off matches note-on after a bank change");
    {   /* MAIN VOLUME is absolute: the first move syncs (50 down), then up to the knob's place; later moves are the difference */
        int b = ngot, down = 0, up = 0;
        send((unsigned char[]){ 0xB0, 0x13, 127 }, 3);
        for (int i = b; i < ngot; i++) { if (got[i][1] == 79 && got[i][2] == 127) down++; if (got[i][1] == 79 && got[i][2] == 1) up++; }
        CHECK(down == 50 && up == 50, "A: MAIN VOLUME first move: 50 down, then 50 up (full)");
        b = ngot; down = up = 0;
        send((unsigned char[]){ 0xB0, 0x13, 64 }, 3);                  /* halfway: 25 down from 50 */
        for (int i = b; i < ngot; i++) { if (got[i][1] == 79 && got[i][2] == 127) down++; if (got[i][1] == 79 && got[i][2] == 1) up++; }
        CHECK(down == 25 && up == 0, "A: MAIN VOLUME to half: 25 clicks down");
        b = ngot;
        send((unsigned char[]){ 0xB0, 0x14, 10 }, 3);
        send((unsigned char[]){ 0xB0, 0x14, 12 }, 3);
        { int k74 = 0, k122 = 0; for (int i = b; i < ngot; i++) { if (got[i][1] == 74) k74++; if (got[i][1] == 122) k122++; }
          CHECK(k74 == 2 && k122 == 2, "A: FADER = knob 4 (CC 74), and its position (CC 122)"); }
    }
    {   /* PLUS / MINUS = arrows; Shift + them = Move + / - (Console sees Shift released meanwhile); LOOP = Loop */
        int b = ngot;
        send((unsigned char[]){ 0x90, 0x36, 0x7F }, 3);
        send((unsigned char[]){ 0x80, 0x36, 0x00 }, 3);
        send((unsigned char[]){ 0x90, 0x37, 0x7F }, 3);
        send((unsigned char[]){ 0x80, 0x37, 0x00 }, 3);
        CHECK(expect(b, 0xBF, 63, 127) && expect(b + 2, 0xBF, 62, 127), "A: PLUS = right arrow, MINUS = left arrow");
        b = ngot;
        send((unsigned char[]){ 0x90, 0x31, 0x7F }, 3);
        send((unsigned char[]){ 0x90, 0x36, 0x7F }, 3);
        send((unsigned char[]){ 0x80, 0x36, 0x00 }, 3);
        send((unsigned char[]){ 0x80, 0x31, 0x00 }, 3);
        CHECK(expect(b, 0xBF, 49, 127) && expect(b + 1, 0xBF, 49, 0) && expect(b + 2, 0xBF, 55, 127) && expect(b + 3, 0xBF, 49, 127),
              "A: Shift + PLUS = Move + (Shift lifted for it, then back)");
        b = ngot;
        send((unsigned char[]){ 0x90, 0x4A, 0x7F }, 3);
        send((unsigned char[]){ 0x80, 0x4A, 0x00 }, 3);
        CHECK(expect(b, 0xBF, 58, 127), "A: LOOP -> Move Loop");
    }
    {   /* the audio inputs: what the capture side hears arrives on in_L */
        float *ti = dlsym(lib, "mpcshim_test_input");
        *ti = 0.25f;
        usleep(100000);
        CHECK(in_seen > 0.24f && in_seen < 0.26f, "A: the audio inputs reach in_L");
        *ti = 0.f;
    }
    {   /* the tape page (Console writes T to /tmp/console-pagemode): pads are the step buttons there */
        int b = ngot;
        FILE *pf = fopen("/tmp/console-pagemode", "wb"); fputc('T', pf); fclose(pf);
        usleep(200000);
        send((unsigned char[]){ 0x99, 37, 70 }, 3);
        send((unsigned char[]){ 0x89, 37, 0 }, 3);
        send((unsigned char[]){ 0x90, 0x31, 0x7F }, 3);
        send((unsigned char[]){ 0x99, 36, 71 }, 3);                   /* Shift + pad 2: Shift + step 2, not a pattern pad */
        send((unsigned char[]){ 0x89, 36, 0 }, 3);
        send((unsigned char[]){ 0x80, 0x31, 0x00 }, 3);
        CHECK(expect(b, 0x9F, 16, 70) && expect(b + 2, 0xBF, 49, 127) && expect(b + 3, 0x9F, 17, 71), "A: tape page: pads are the step buttons (also with Shift)");
        pf = fopen("/tmp/console-pagemode", "wb"); fputc('O', pf); fclose(pf);
        usleep(200000);
        b = ngot;
        send((unsigned char[]){ 0x99, 37, 70 }, 3);
        send((unsigned char[]){ 0x89, 37, 0 }, 3);
        CHECK(expect(b, 0x9F, 68, 70), "A: other pages: the pads are drum pads again");
        /* P: steps are selected on the sequencer page: pads are the Move pads 1-16 in order (their settings) */
        pf = fopen("/tmp/console-pagemode", "wb"); fputc('P', pf); fclose(pf);
        usleep(200000);
        b = ngot;
        send((unsigned char[]){ 0x99, 36, 70 }, 3);                   /* pad 2 -> Move pad 2 (index 1) = note 69 */
        send((unsigned char[]){ 0x89, 36, 0 }, 3);
        send((unsigned char[]){ 0x99, 48, 71 }, 3);                   /* pad 9 -> note 76 */
        send((unsigned char[]){ 0x89, 48, 0 }, 3);
        CHECK(expect(b, 0x9F, 69, 70) && expect(b + 2, 0x9F, 76, 71), "A: steps selected (P): pads are the step settings in order");
        /* ... but with Shift held they are the steps again (to add to / take off the selection), and SEQ = done */
        b = ngot;
        send((unsigned char[]){ 0x90, 0x31, 0x7F }, 3);               /* Shift down */
        send((unsigned char[]){ 0x99, 36, 70 }, 3);                   /* pad 2 -> step 2 = note 17 (Console sees Shift too) */
        send((unsigned char[]){ 0x89, 36, 0 }, 3);
        send((unsigned char[]){ 0x80, 0x31, 0x00 }, 3);               /* Shift up */
        CHECK(expect(b, 0xBF, 49, 127) && expect(b + 1, 0x9F, 17, 70) && expect(b + 2, 0x8F, 17, 0) && expect(b + 3, 0xBF, 49, 0),
              "A: steps selected + Shift held: a pad is its step (note 16 + n), not a setting");
        b = ngot;
        send((unsigned char[]){ 0x90, 0x07, 0x7F }, 3);               /* SEQ: done with the selected steps = a tap on step 1 */
        send((unsigned char[]){ 0x80, 0x07, 0x00 }, 3);
        CHECK(expect(b, 0x9F, 16, 100) && expect(b + 1, 0x8F, 16, 0) && ngot == b + 2, "A: steps selected: SEQ taps a step (done)");
        pf = fopen("/tmp/console-pagemode", "wb"); fputc('P', pf); fclose(pf);
        usleep(200000);
        b = ngot;
        send((unsigned char[]){ 0x90, 0x20, 0x7F }, 3);               /* a button with no job here: done with the steps too */
        send((unsigned char[]){ 0x80, 0x20, 0x00 }, 3);
        CHECK(expect(b, 0x9F, 16, 100) && expect(b + 1, 0x8F, 16, 0) && ngot == b + 2, "A: steps selected: any unused button finishes the selection");
        pf = fopen("/tmp/console-pagemode", "wb"); fputc('S', pf); fclose(pf);
        usleep(200000);
        b = ngot;
        send((unsigned char[]){ 0x90, 0x31, 0x7F }, 3);               /* Shift + TAP TEMPO on a sequencer page: the metronome (not Copy) */
        send((unsigned char[]){ 0x90, 0x35, 0x7F }, 3);
        send((unsigned char[]){ 0x80, 0x35, 0x00 }, 3);
        send((unsigned char[]){ 0x80, 0x31, 0x00 }, 3);
        CHECK(expect(b, 0xBF, 49, 127) && expect(b + 1, 0xBF, 108, 127) && expect(b + 2, 0xBF, 49, 0) && ngot == b + 3, "A: sequencer page: Shift + TAP TEMPO = the metronome");
        /* Oy / Ny: a synth: the note pads are in order (pad 5 = the 5th note of the scale, not the Move's second row) */
        pf = fopen("/tmp/console-pagemode", "wb"); fputs("Ny", pf); fclose(pf);
        usleep(200000);
        b = ngot;
        send((unsigned char[]){ 0x99, 40, 70 }, 3);                   /* pad 5 -> Move pad 5 (index 4) = note 72 */
        send((unsigned char[]){ 0x89, 40, 0 }, 3);
        pf = fopen("/tmp/console-pagemode", "wb"); fputc('N', pf); fclose(pf);
        usleep(200000);
        send((unsigned char[]){ 0x99, 40, 71 }, 3);                   /* a drum machine: pad 5 = the Move's second row (note 76) */
        send((unsigned char[]){ 0x89, 40, 0 }, 3);
        CHECK(expect(b, 0x9F, 72, 70) && expect(b + 2, 0x9F, 76, 71), "A: a synth (y): the note pads run in order; a drum machine keeps the 4x4");
        /* N: a page with no steps (the sound page): SEQ does nothing there, and nothing is left over on the next page */
        pf = fopen("/tmp/console-pagemode", "wb"); fputc('N', pf); fclose(pf);
        usleep(200000);
        b = ngot;
        send((unsigned char[]){ 0x90, 0x07, 0x7F }, 3);
        send((unsigned char[]){ 0x80, 0x07, 0x00 }, 3);
        send((unsigned char[]){ 0x99, 37, 70 }, 3);
        send((unsigned char[]){ 0x89, 37, 0 }, 3);
        pf = fopen("/tmp/console-pagemode", "wb"); fputc('O', pf); fclose(pf);
        usleep(200000);
        send((unsigned char[]){ 0x99, 37, 71 }, 3);
        send((unsigned char[]){ 0x89, 37, 0 }, 3);
        CHECK(expect(b, 0x9F, 68, 70) && expect(b + 2, 0x9F, 68, 71), "A: no-steps page: SEQ does nothing, the pads stay drum pads (also on the next page)");
        pf = fopen("/tmp/console-pagemode", "wb"); fputc('Q', pf); fclose(pf);      /* Q: the sound page of an instrument with a sequencer: SEQ = B1 (its sequencer) */
        usleep(200000);
        b = ngot;
        send((unsigned char[]){ 0x90, 0x07, 0x7F }, 3);
        send((unsigned char[]){ 0x80, 0x07, 0x00 }, 3);
        CHECK(expect(b, 0xBF, 43, 127) && expect(b + 1, 0xBF, 43, 0), "A: sound page with a sequencer: SEQ = B1, the sequencer");
        pf = fopen("/tmp/console-pagemode", "wb"); fputc('R', pf); fclose(pf);      /* R: an instrument's presets / LFO page: SEQ = its sequencer too */
        usleep(200000);
        b = ngot;
        send((unsigned char[]){ 0x90, 0x07, 0x7F }, 3);
        send((unsigned char[]){ 0x80, 0x07, 0x00 }, 3);
        CHECK(expect(b, 0xBF, 43, 127) && expect(b + 1, 0xBF, 43, 0), "A: presets / LFO page: SEQ = B1, the sequencer");
        b = ngot;                                                                          /* SAMPLE (0x06) on an instrument's page: page 1; Shift + SAMPLE: SETTINGS */
        send((unsigned char[]){ 0x90, 0x06, 0x7F }, 3);
        send((unsigned char[]){ 0x80, 0x06, 0x00 }, 3);
        CHECK(expect(b, 0xBF, 112, 127) && expect(b + 1, 0xBF, 112, 0), "A: SAMPLE off the tape page = page 1 of the instrument");
        b = ngot;
        send((unsigned char[]){ 0x90, 0x31, 0x7F }, 3);
        send((unsigned char[]){ 0x90, 0x06, 0x7F }, 3);
        send((unsigned char[]){ 0x80, 0x06, 0x00 }, 3);
        send((unsigned char[]){ 0x80, 0x31, 0x00 }, 3);
        { int hit = 0; for (int i = b; i < ngot; i++) if (got[i][0] == 0xBF && got[i][1] == 113 && got[i][2] == 127) hit = 1; CHECK(hit, "A: Shift + SAMPLE = SETTINGS"); }
        remove("/tmp/console-pagemode");
    }
    int s0 = ngot;
    /* Shift + SEQ: the pads are Move pads 1-32 in order (a step's settings); PAD BANK = 17-32; SEQ goes to steps */
    send((unsigned char[]){ 0x90, 0x31, 0x7F }, 3);
    send((unsigned char[]){ 0x90, 0x07, 0x7F }, 3);
    send((unsigned char[]){ 0x80, 0x07, 0x00 }, 3);
    send((unsigned char[]){ 0x80, 0x31, 0x00 }, 3);
    send((unsigned char[]){ 0x99, 37, 70 }, 3);
    send((unsigned char[]){ 0x89, 37, 0 }, 3);
    send((unsigned char[]){ 0x99, 48, 71 }, 3);                       /* pad 9 */
    send((unsigned char[]){ 0x89, 48, 0 }, 3);
    send((unsigned char[]){ 0x90, 0x23, 0x7F }, 3);
    send((unsigned char[]){ 0x80, 0x23, 0x00 }, 3);
    send((unsigned char[]){ 0x99, 37, 72 }, 3);
    send((unsigned char[]){ 0x89, 37, 0 }, 3);
    send((unsigned char[]){ 0x90, 0x23, 0x7F }, 3);
    send((unsigned char[]){ 0x80, 0x23, 0x00 }, 3);                   /* bank back */
    CHECK(expect(s0 + 2, 0x9F, 68, 70) && expect(s0 + 4, 0x9F, 76, 71) && expect(s0 + 6, 0x9F, 84, 72), "A: Shift + SEQ: pads = Move pads in order (pad 1 = 68, pad 9 = 76, bank 2: 84)");
    send((unsigned char[]){ 0x90, 0x07, 0x7F }, 3);
    send((unsigned char[]){ 0x80, 0x07, 0x00 }, 3);                   /* SEQ: back to the steps */
    send((unsigned char[]){ 0x99, 37, 70 }, 3);
    send((unsigned char[]){ 0x89, 37, 0 }, 3);
    CHECK(expect(s0 + 8, 0x9F, 16, 70), "A: SEQ from the settings pads: step mode (pad 1 = step 1)");
    send((unsigned char[]){ 0x90, 0x07, 0x7F }, 3);
    send((unsigned char[]){ 0x80, 0x07, 0x00 }, 3);                   /* SEQ: normal pads again */

    /* lights and screen */
    sent_lights = 1;
    int g0 = ngot;
    usleep(150000);
    fflush(lg);
    char cmd[256];
    CHECK(sent_lights == 2, "A: core wrote lights and a screen");
    int red = system("grep -q 'MPC<- F0 47 7F 5C 65 00 04 00 7F 00 00 F7' /tmp/shim_test_leds.txt");
    (void)cmd;
    CHECK(red == 0, "A: Move pad 68 colour 127 -> MPC pad 1 red (SysEx)");
    int play = system("grep -q 'MPC<- B0 52 02' /tmp/shim_test_leds.txt");
    CHECK(play == 0, "A: Move Play light -> MPC PLAY button light on");
    int idle = system("grep -q 'MPC<- F0 47 7F 5C 65 00 04 05 00 06 0E F7' /tmp/shim_test_leds.txt");
    CHECK(idle == 0, "A: unlit pads show the faint idle blue");
    CHECK(screen[56 * 320 + 32] == 0x00F2EBDD && screen[(56 + 1) * 320 + 33] == 0x00F2EBDD, "A: screen pixel (0,0) drawn 2x2 at (32,56)");
    CHECK(screen[(56 + 127) * 320 + 32 + 255] == 0x00F2EBDD && screen[56 * 320 + 40] == 0, "A: pixel (127,63) drawn, others dark");
    {   /* a native 320x240 frame from Console takes over the screen; deleting the file gives the Move screen back */
        static unsigned char nat[8 + 320 * 240 * 3];
        memcpy(nat, "CNAT", 4);
        nat[4] = 1;
        nat[8 + (10 * 320 + 20) * 3] = 200; nat[9 + (10 * 320 + 20) * 3] = 100; nat[10 + (10 * 320 + 20) * 3] = 50;
        FILE *nf = fopen("/tmp/console-native.rgb", "wb"); fwrite(nat, 1, sizeof nat, nf); fclose(nf);
        usleep(150000);
        CHECK(screen[10 * 320 + 20] == 0x00C86432 && screen[56 * 320 + 32] == 0, "A: native frame replaces the Move screen (colour kept)");
        nat[4] = 2;
        nat[8 + (11 * 320 + 21) * 3] = 255;
        nf = fopen("/tmp/console-native.rgb.tmp", "wb"); fwrite(nat, 1, sizeof nat, nf); fclose(nf);
        rename("/tmp/console-native.rgb.tmp", "/tmp/console-native.rgb");
        usleep(150000);
        CHECK((screen[11 * 320 + 21] >> 16) == 255, "A: a new counter value shows the new native frame");
        remove("/tmp/console-native.rgb");
        usleep(250000);
        CHECK(screen[10 * 320 + 20] == 0, "A: native file gone -> Move screen again");
    }
    /* STOP: Play is lit (the core said so above) -> STOP presses Play; Shift + STOP = Back */
    send((unsigned char[]){ 0x90, 0x51, 0x7F }, 3);
    send((unsigned char[]){ 0x80, 0x51, 0x00 }, 3);
    CHECK(expect(g0, 0xBF, 85, 127) && expect(g0 + 1, 0xBF, 85, 0), "A: STOP while playing -> Play (stops it)");
    send((unsigned char[]){ 0x90, 0x31, 0x7F }, 3);
    send((unsigned char[]){ 0x90, 0x51, 0x7F }, 3);
    send((unsigned char[]){ 0x80, 0x51, 0x00 }, 3);
    send((unsigned char[]){ 0x80, 0x31, 0x00 }, 3);
    CHECK(expect(g0 + 2, 0xBF, 49, 127) && expect(g0 + 3, 0xBF, 51, 127) && expect(g0 + 4, 0xBF, 51, 0), "A: Shift + STOP -> Back");
    /* K1 is also sent as its absolute position (CC 115) */
    {
        FILE *pf = fopen("/tmp/console-pagemode", "wb"); fputc('S', pf); fclose(pf);
        usleep(200000);
        int b = ngot;
        keep_abs = 1;
        send((unsigned char[]){ 0xB0, 0x10, 100 }, 3);
        send((unsigned char[]){ 0xB0, 0x10, 0 }, 3);
        usleep(200000);
        int abs0 = 0;
        for (int i = b; i < ngot; i++) if (got[i][0] == 0xBF && got[i][1] == 115 && got[i][2] == 0) abs0++;
        CHECK(abs0 == 1, "A: K1 also sends its absolute position (CC 115) on a sequencer page");
        pf = fopen("/tmp/console-pagemode", "wb"); fputc('O', pf); fclose(pf);   /* an FX page: the position too (the pots follow it) */
        usleep(200000);
        b = ngot;
        send((unsigned char[]){ 0xB0, 0x10, 100 }, 3);
        send((unsigned char[]){ 0xB0, 0x10, 40 }, 3);
        usleep(200000);
        abs0 = 0;
        for (int i = b; i < ngot; i++) if (got[i][0] == 0xBF && got[i][1] == 115 && got[i][2] == 40) abs0++;
        CHECK(abs0 == 1, "A: K1 also sends its absolute position (CC 115) on an FX page");
        keep_abs = 0;
    }
    /* the tape page ('A'): its own buttons */
    {
        FILE *pf = fopen("/tmp/console-pagemode", "wb"); fputc('A', pf); fclose(pf);
        usleep(250000);
        ngot = 0;                                        /* (the list of messages is nearly full by now) */
        int b = 0;
#define BTN(n, dn) send((unsigned char[]){ (dn) ? 0x90 : 0x80, (n), (dn) ? 0x7F : 0 }, 3)
        BTN(0x0B, 1); BTN(0x0B, 0);                      /* NOTE REPEAT -> Drop */
        BTN(0x37, 1); BTN(0x37, 0);                      /* MINUS -> Undo */
        BTN(0x36, 1); BTN(0x36, 0);                      /* PLUS -> 104 (redo) */
        BTN(0x09, 1); BTN(0x09, 0);                      /* ERASE -> 123 (erase, not cut), then Delete */
        BTN(0x49, 1); BTN(0x49, 0);                      /* SAMPLE REC -> 106 */
        BTN(0x35, 1); BTN(0x35, 0); BTN(0x28, 1); BTN(0x28, 0); BTN(0x01, 1); BTN(0x01, 0);   /* TAP TEMPO, 16 LEVELS, PAD FX: nothing */
        BTN(0x00, 1); BTN(0x00, 0); BTN(0x07, 1); BTN(0x07, 0); BTN(0x23, 1); BTN(0x23, 0);   /* KNOB FX, SEQ, PAD BANK: nothing */
        usleep(200000);
        CHECK(expect(b, 0xBF, 52, 127) && expect(b + 1, 0xBF, 52, 0), "tape page: NOTE REPEAT -> Drop");
        CHECK(expect(b + 2, 0xBF, 56, 127) && expect(b + 3, 0xBF, 56, 0), "tape page: MINUS -> Undo");
        CHECK(expect(b + 4, 0xBF, 104, 127) && expect(b + 5, 0xBF, 104, 0), "tape page: PLUS -> redo");
        CHECK(expect(b + 6, 0xBF, 123, 127) && expect(b + 7, 0xBF, 119, 127) && expect(b + 8, 0xBF, 119, 0), "tape page: ERASE -> erase (123, then Delete)");
        CHECK(expect(b + 9, 0xBF, 106, 127) && ngot == b + 10, "tape page: SAMPLE REC -> arm the selected track; TAP TEMPO, 16 LEVELS, PAD FX, KNOB FX, SEQ, PAD BANK send nothing");
        b = ngot;
        BTN(0x31, 1);                                    /* Shift */
        BTN(0x09, 1); BTN(0x09, 0);                      /* Shift + ERASE -> cut (Delete), without Shift */
        BTN(0x4A, 1); BTN(0x4A, 0);                      /* Shift + LOOP -> 105 */
        BTN(0x37, 1); BTN(0x37, 0);                      /* Shift + MINUS -> the Move's - (zoom) */
        BTN(0x31, 0);
        usleep(200000);
        CHECK(expect(b, 0xBF, 49, 127), "tape page: Shift goes through");
        CHECK(expect(b + 1, 0xBF, 123, 0) && expect(b + 2, 0xBF, 49, 0) && expect(b + 3, 0xBF, 119, 127) && expect(b + 4, 0xBF, 49, 127) && expect(b + 5, 0xBF, 119, 0), "tape page: Shift + ERASE -> cut");
        CHECK(expect(b + 6, 0xBF, 105, 127), "tape page: Shift + LOOP -> loop point");
        CHECK(expect(b + 7, 0xBF, 49, 0) && expect(b + 8, 0xBF, 54, 127), "tape page: Shift + MINUS -> the Move's - (zoom)");
        BTN(0x4A, 1); BTN(0x4A, 0);
        usleep(200000);
        CHECK(expect(ngot - 2, 0xBF, 58, 127) && expect(ngot - 1, 0xBF, 58, 0), "tape page: LOOP alone -> Loop on / off");
        b = ngot;
        BTN(0x31, 1); BTN(0x35, 1); BTN(0x35, 0); BTN(0x31, 0);        /* Shift + TAP TEMPO -> the metronome */
        usleep(200000);
        CHECK(expect(b + 1, 0xBF, 108, 127), "tape page: Shift + TAP TEMPO -> metronome on / off");
        b = ngot;
#define PADHIT(n) do { send((unsigned char[]){ 0x99, (n), 100 }, 3); send((unsigned char[]){ 0x89, (n), 0 }, 3); } while (0)
        BTN(0x31, 1); PADHIT(53); PADHIT(43); PADHIT(55); PADHIT(82); BTN(0x31, 0);   /* Shift + pads 16, 12, 14, 4 */
        usleep(200000);
        CHECK(expect(b + 1, 0xBF, 109, 127) && expect(b + 2, 0xBF, 109, 0), "tape page: Shift + pad 16 (PROJECT) -> the menu");
        CHECK(expect(b + 3, 0xBF, 110, 127) && expect(b + 5, 0xBF, 111, 127), "tape page: Shift + pad 12 (SONG), pad 14 (TIME CORRECT)");
        CHECK(expect(b + 7, 0x9F, 19, 100), "tape page: Shift + pad 4 still arms track 4");
        {   /* the metronome: with the file written the output clicks, without it the output is quiet */
            volatile float *peak = dlsym(lib, "mpcshim_test_click");
            *peak = 0; usleep(300000);
            CHECK(*peak == 0, "metronome: quiet without the file");
            struct timespec ts; clock_gettime(CLOCK_MONOTONIC, &ts);
            long long t0 = (long long)ts.tv_sec * 1000000000LL + ts.tv_nsec;
            for (int k = 0; k < 8; k++) {                              /* (Console rewrites it: 12000 = 120.00 bpm) */
                FILE *mf = fopen("/tmp/console-metro", "wb"); fprintf(mf, "1 100 12000 4 %lld", t0 + k * 10000000LL); fclose(mf);
                usleep(100000);
            }
            CHECK(*peak > 1.0f, "metronome: clicks while the file says on");
            remove("/tmp/console-metro"); usleep(300000);
            *peak = 0; usleep(600000);
            CHECK(*peak == 0, "metronome: quiet again once the file is gone");
        }
        pf = fopen("/tmp/console-pagemode", "wb"); fputc('S', pf); fclose(pf);
        usleep(250000);
        b = ngot;
        BTN(0x31, 1); BTN(0x37, 1); BTN(0x37, 0); BTN(0x36, 1); BTN(0x36, 0); BTN(0x31, 0);   /* sequencer: Shift + MINUS / PLUS */
        BTN(0x37, 1); BTN(0x37, 0);                                                           /* MINUS alone: still the left arrow */
        usleep(200000);
        CHECK(expect(b + 1, 0xBF, 56, 127) && expect(b + 2, 0xBF, 56, 0) && expect(b + 3, 0xBF, 104, 127) && expect(b + 4, 0xBF, 104, 0), "sequencer: Shift + MINUS -> Undo, Shift + PLUS -> redo");
        CHECK(expect(b + 6, 0xBF, 62, 127), "sequencer: MINUS alone is still the left arrow");
        pf = fopen("/tmp/console-pagemode", "wb"); fputc('O', pf); fclose(pf);
        usleep(250000);
        b = ngot;
        BTN(0x31, 1); BTN(0x0B, 1); BTN(0x0B, 0); BTN(0x31, 0);        /* Shift + NOTE REPEAT elsewhere -> triplets */
        int b16 = ngot;
        BTN(0x31, 1); BTN(0x28, 1); BTN(0x28, 0); BTN(0x31, 0);        /* Shift + 16 LEVELS elsewhere -> Undo */
        BTN(0x28, 1); BTN(0x28, 0); BTN(0x28, 1); BTN(0x28, 0);        /* 16 LEVELS: velocity pads on, off (nothing to Console) */
        usleep(200000);
        CHECK(expect(b + 1, 0xBF, 107, 127), "other pages: Shift + NOTE REPEAT -> triplets on / off");
        { int u1 = 0, u0 = 0; for (int i = b16; i < ngot; i++) { if (expect(i, 0xBF, 56, 127)) u1 = 1; if (expect(i, 0xBF, 56, 0)) u0 = 1; }
          CHECK(u1 && u0, "other pages: Shift + 16 LEVELS -> Undo"); }
        {                                                             /* 16 LEVELS: pad 3 played, then pads 1 and 16 play pad 3's sound, softest and loudest */
            send((unsigned char[]){ 0x99, 42, 90 }, 3); send((unsigned char[]){ 0x89, 42, 0 }, 3);
            usleep(100000);
            int nt = -1; for (int i = ngot - 1; i >= 0; i--) if (got[i][0] == 0x9F && got[i][2] > 0) { nt = got[i][1]; break; }
            BTN(0x28, 1); BTN(0x28, 0);
            int bl = ngot;
            send((unsigned char[]){ 0x99, 37, 50 }, 3); send((unsigned char[]){ 0x89, 37, 0 }, 3);
            send((unsigned char[]){ 0x99, 53, 50 }, 3); send((unsigned char[]){ 0x89, 53, 0 }, 3);
            usleep(150000);
            int lo = 0, hi = 0; for (int i = bl; i < ngot; i++) { if (expect(i, 0x9F, nt, 7)) lo = 1; if (expect(i, 0x9F, nt, 127)) hi = 1; }
            CHECK(nt >= 0 && lo && hi, "16 LEVELS: pad 1 = the last pad's sound at 7, pad 16 at 127");
            BTN(0x28, 1); BTN(0x28, 0);                                /* (off again) */
            usleep(100000);
        }
        pf = fopen("/tmp/console-pagemode", "wb"); fputc('O', pf); fclose(pf);
        usleep(250000);
    }
    {   /* the demo runner: lines of hex in /tmp/console-inject go in as the panel's own messages */
        remove("/tmp/console-inject");
        usleep(100000);
        int b0 = ngot;
        FILE *jf = fopen("/tmp/console-inject", "w");
        fputs("99 25 5A\n89 25 00\n", jf);                       /* pad 1 down, up */
        fclose(jf);
        usleep(200000);
        int seen_on = 0, seen_off = 0;
        for (int i = b0; i < ngot; i++) { if (expect(i, 0x9F, 68, 90)) seen_on = 1; if (expect(i, 0x8F, 68, 0)) seen_off = 1; }
        CHECK(seen_on && seen_off, "INJECT: a line in /tmp/console-inject plays pad 1 (Move note 68)");
        int b1 = ngot;
        jf = fopen("/tmp/console-inject", "a");
        fputs("99 25 40\n", jf);                                 /* appended later: only the new line */
        fclose(jf);
        usleep(200000);
        int ons = 0;
        for (int i = b1; i < ngot; i++) if (got[i][0] == 0x9F && got[i][1] == 68) ons++;
        CHECK(ons == 1, "INJECT: an appended line goes in once, the old ones aren't repeated");
        jf = fopen("/tmp/console-inject", "a"); fputs("89 25 00\n", jf); fclose(jf);
        usleep(150000);
        remove("/tmp/console-inject");
    }
    {   /* Bluetooth MIDI through the wide screen's Pi: MIDI bytes in UDP packets to port 8739 play as the MIDI IN port's */
        int s = socket(AF_INET, SOCK_DGRAM, 0);
        struct sockaddr_in a;
        memset(&a, 0, sizeof a);
        a.sin_family = AF_INET; a.sin_port = htons(8739); a.sin_addr.s_addr = htonl(0x7F000001);
        int b0 = ngot;
        unsigned char m1[] = { 0x93, 60, 100, 62, 90 };          /* note on, channel 4, then running status */
        unsigned char m2[] = { 0xF8, 0x83, 60, 0, 0x93, 62, 0 }; /* clock (skipped), note off, a note on at 0 = off */
        sendto(s, m1, sizeof m1, 0, (struct sockaddr *)&a, sizeof a);
        usleep(100000);
        sendto(s, m2, sizeof m2, 0, (struct sockaddr *)&a, sizeof a);
        usleep(150000);
        close(s);
        int on60 = 0, on62 = 0, off60 = 0, off62 = 0;
        for (int i = b0; i < ngot; i++) {
            if (expect(i, 0x90, 60, 100)) on60 = 1;
            if (expect(i, 0x90, 62, 90)) on62 = 1;
            if (expect(i, 0x80, 60, 0)) off60 = 1;
            if (expect(i, 0x80, 62, 0)) off62 = 1;
        }
        CHECK(on60 && on62, "NET MIDI: notes from the Pi reach Console on channel 1 (running status too)");
        CHECK(off60 && off62, "NET MIDI: note off, and note on at velocity 0, become note offs");
    }
    CHECK(c_deactivate(cl) == 0, "A: deactivate");

    /* B: the real core on the shim */
    void *core = dlopen(argv[2], RTLD_NOW | RTLD_GLOBAL);
    if (!core) { printf("FAIL: B: dlopen core: %s\n", dlerror()); return 1; }
    int (*core_open)(const char *, const char *) = dlsym(core, "core_open");
    void (*core_close)(void) = dlsym(core, "core_close");
    long f0 = *frames;
    int r = core_open(argv[1], "console");
    CHECK(r == 0, "B: the real core_open() succeeds on the shim");
    usleep(500000);
    CHECK(*frames - f0 > 3000, "B: the real core runs on the shim (audio frames flowing)");
    {   /* C: fast pads: the core plays a plain drum pad itself, at the frame it came in, and says so to Python */
        int (*add_engine)(void *, void *, int) = dlsym(core, "core_add_engine");
        void (*src_on)(int, int) = dlsym(core, "core_source_on");
        void (*fp_set)(int, int, int, int) = dlsym(core, "core_fastpad_set");
        void (*fp_vel)(const unsigned char *) = dlsym(core, "core_fastpad_vel");
        void (*fp_enable)(int) = dlsym(core, "core_fastpad_enable");
        unsigned (*fp_played)(void) = dlsym(core, "core_fastpad_played");
        int (*read_midi)(unsigned char *, int) = dlsym(core, "core_read_midi");
        CHECK(add_engine && fp_set && fp_vel && fp_enable && fp_played && read_midi && src_on, "C: the core has the fast pad calls");
        if (add_engine && fp_set && fp_vel && fp_enable && fp_played && read_midi && src_on) {
            static void (*dummy)(float *, int);
            (void)dummy;
            int src = add_engine((void *)fast_render, (void *)fast_trigger, 8);
            src_on(src, 1);
            unsigned char map[128];
            for (int i = 0; i < 128; i++) map[i] = (unsigned char)i;
            map[90] = 45;                                              /* the velocity curve: 90 plays as 45 */
            fp_vel(map);
            fp_set(0, 1, src, 5);                                      /* pad 1 plays voice 5 */
            unsigned char buf[12 * 256];
            while (read_midi(buf, 256) == 256) { }
            fast_n = 0;
            send((unsigned char[]){ 0x99, 37, 90 }, 3);                /* off: the core leaves it alone */
            send((unsigned char[]){ 0x89, 37, 0 }, 3);
            CHECK(fast_n == 0 && fp_played() == 0, "C: not enabled: the core plays nothing");
            while (read_midi(buf, 256) == 256) { }
            fp_enable(1);
            send((unsigned char[]){ 0x99, 37, 90 }, 3);                /* pad 1 down */
            CHECK(fast_n == 1 && fast_voice == 5 && fast_vel_got == 45, "C: pad 1 plays voice 5 at the curved velocity");
            send((unsigned char[]){ 0x89, 37, 0 }, 3);
            CHECK(fast_n == 1, "C: the release plays nothing");
            int k = read_midi(buf, 256), flagged = -1;
            for (int i = 0; i < k; i++)
                if (buf[12 * i + 8] == 0x9F && buf[12 * i + 9] == 68) flagged = buf[12 * i + 11];
            CHECK(flagged == 1, "C: Python is told the pad was played (4th byte 1)");
            send((unsigned char[]){ 0x99, 42, 90 }, 3);                /* pad 3: nothing set */
            send((unsigned char[]){ 0x89, 42, 0 }, 3);
            CHECK(fast_n == 1, "C: a pad with nothing set plays nothing");
            send((unsigned char[]){ 0x90, 0x31, 127 }, 3);             /* Shift down: a Shift + pad is not a drum */
            send((unsigned char[]){ 0x99, 37, 90 }, 3);
            send((unsigned char[]){ 0x89, 37, 0 }, 3);
            send((unsigned char[]){ 0x80, 0x31, 0 }, 3);
            CHECK(fast_n == 1, "C: Shift + pad plays nothing");
            fp_enable(0);
            send((unsigned char[]){ 0x99, 37, 90 }, 3);
            send((unsigned char[]){ 0x89, 37, 0 }, 3);
            CHECK(fast_n == 1, "C: switched off again: plays nothing");
        }
    }
    if (core_close) core_close();
    printf("%s (%d failures)\n", failures ? "FAILED" : "ALL PASSED", failures);
    return failures != 0;
}
