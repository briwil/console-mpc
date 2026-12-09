// Speed test: how much of one processor core Mutable Instruments Clouds needs to run in real time (tools/bench/bench.py).
// Built for the Sample by the "Build MPC bridge" workflow (libcloudsbench.so). Clouds is MIT (see its files' headers).
#include "clouds/dsp/granular_processor.h"
#include <chrono>
#include <cmath>

using namespace clouds;

static uint8_t big_buf[118784], small_buf[65536 - 128];

// mode: 0 granular, 1 spectral, 2 looping delay, 3 stretch. Runs secs of audio at Clouds' 32 kHz (stereo, best quality)
// and returns the time it took divided by secs (1.0 = a whole core, just keeping up).
extern "C" __attribute__((visibility("default"))) double clouds_bench(int mode, double secs)
{
    static GranularProcessor p;
    p.Init(big_buf, sizeof big_buf, small_buf, sizeof small_buf);
    p.set_playback_mode((PlaybackMode)mode);
    p.set_quality(0);
    Parameters *q = p.mutable_parameters();
    q->position = 0.3f; q->size = 0.6f; q->pitch = 0.f; q->density = 0.9f; q->texture = 0.6f; q->dry_wet = 1.f;
    q->stereo_spread = 0.5f; q->feedback = 0.3f; q->reverb = 0.6f; q->freeze = false; q->trigger = false; q->gate = false;
    q->granular.overlap = 0.9f; q->granular.window_shape = 0.5f; q->granular.stereo_spread = 0.5f;
    q->granular.use_deterministic_seed = false;
    q->spectral.quantization = 0.5f; q->spectral.refresh_rate = 0.5f; q->spectral.phase_randomization = 0.2f; q->spectral.warp = 0.3f;
    ShortFrame in[32], out[32];
    long blocks = (long)(secs * 32000 / 32);
    auto t0 = std::chrono::steady_clock::now();
    for (long b = 0; b < blocks; ++b) {
        for (int i = 0; i < 32; ++i) {
            int16_t v = (int16_t)(8000 * sinf((float)(b * 32 + i) * 0.03f));
            in[i].l = v; in[i].r = v;
        }
        p.Prepare();
        p.Process(in, out, 32);
    }
    return std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count() / secs;
}
