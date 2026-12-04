// SPDX-License-Identifier: GPL-3.0-or-later
// Stress test for the SPSC ring under ThreadSanitizer: one producer thread, one consumer thread, strict ordering check.
#include <cstdio>
#include <thread>
#define main spectral_rt_unused_main
#include "spectral_rt.cpp"
#undef main
int main() {
    const uint64_t N = 2000000; Spsc ring(1024); uint64_t bad = 0, got = 0;
    std::thread prod([&] { for (uint64_t i = 1; i <= N;) { Frame f{}; f.seq = i; f.v[0] = (double)i; if (ring.push(f)) ++i; } });
    std::thread cons([&] { uint64_t last = 0; Frame f; while (got < N) if (ring.pop(f)) { if (f.seq != last + 1 || f.v[0] != (double)f.seq) ++bad; last = f.seq; ++got; } });
    prod.join(); cons.join();
    std::printf("items %llu, order/content errors %llu\n", (unsigned long long)got, (unsigned long long)bad);
    return bad ? 1 : 0;
}
