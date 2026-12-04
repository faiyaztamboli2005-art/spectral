// SPDX-License-Identifier: GPL-3.0-or-later
// Spectral runtime: lock-free SPSC ring buffer + fixed-rate monitor thread + latched override flag.
// The monitor functions are the compiler-generated C++17 functions, registered as plain function pointers.
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstdint>
#include <cstring>
#include <ctime>
#include <thread>
#include <vector>

namespace {
constexpr int MAXC = 16;
inline int64_t now_ns() { timespec ts; clock_gettime(CLOCK_MONOTONIC, &ts); return ts.tv_sec * 1000000000LL + ts.tv_nsec; }

struct Frame { uint64_t seq; int64_t t_pub_ns; double v[MAXC]; };

class Spsc {  // single producer, single consumer; capacity must be a power of two
public:
    explicit Spsc(size_t cap) : buf_(cap), mask_(cap - 1) {}
    bool push(const Frame& f) {
        size_t h = head_.load(std::memory_order_relaxed), t = tail_.load(std::memory_order_acquire);
        if (h - t >= buf_.size()) return false;
        buf_[h & mask_] = f;
        head_.store(h + 1, std::memory_order_release);
        return true;
    }
    bool pop(Frame& f) {
        size_t t = tail_.load(std::memory_order_relaxed), h = head_.load(std::memory_order_acquire);
        if (t == h) return false;
        f = buf_[t & mask_];
        tail_.store(t + 1, std::memory_order_release);
        return true;
    }
private:
    std::vector<Frame> buf_;
    size_t mask_;
    alignas(64) std::atomic<size_t> head_{0};
    alignas(64) std::atomic<size_t> tail_{0};
};

typedef bool (*breach_fn)(const double*, double, double, double);
typedef bool (*limit_fn)(double, double);

struct Rt {
    int channels, window;
    double coeff, ratio, floor_, limit;
    int k_trip; uint32_t mon_mask, lim_mask;
    breach_fn breach = nullptr; limit_fn within = nullptr;
    Spsc ring; int64_t period_ns; bool busy;
    std::thread th; std::atomic<bool> run{false};
    std::atomic<bool> override_{false};
    std::atomic<uint64_t> pushed{0}, popped{0}, dropped{0}, out_of_order{0}, trip_seq{0}, trip_reason{0};
    std::atomic<int64_t> trip_pub_ns{0}, trip_decision_ns{0};
    std::vector<std::vector<double>> win; std::vector<double> tmp; std::vector<int64_t> age_ns, compute_ns;
    std::atomic<size_t> nstats{0}; size_t max_stats;
    Rt(int c, int w, size_t cap, size_t ms) : channels(c), window(w), ring(cap), win(c, std::vector<double>(w, 0.0)), tmp(w), age_ns(ms), compute_ns(ms), max_stats(ms) {}
};

void process(Rt& r, const Frame& f, uint64_t& filled, uint64_t& last_seq, int& consec, size_t& pos) {
    int64_t t0 = now_ns();
    if (last_seq != 0 && f.seq != last_seq + 1) r.out_of_order.fetch_add(1, std::memory_order_relaxed);
    last_seq = f.seq;
    for (int c = 0; c < r.channels; ++c) r.win[c][pos] = f.v[c];
    pos = (pos + 1) % r.window; if (filled < (uint64_t)r.window) ++filled;
    bool trip = false; uint64_t reason = 0;
    for (int c = 0; c < r.channels && !trip; ++c)
        if (r.within && ((r.lim_mask >> c) & 1) && !r.within(f.v[c], r.limit)) { trip = true; reason = 1; }
    bool breach = false;
    if (!trip && r.breach && filled >= (uint64_t)r.window) {
        for (int c = 0; c < r.channels && !breach; ++c) {
            if (!((r.mon_mask >> c) & 1)) continue;
            for (int i = 0; i < r.window; ++i) r.tmp[i] = r.win[c][(pos + i) % r.window];  // time order, oldest first
            if (r.breach(r.tmp.data(), r.coeff, r.ratio, r.floor_)) breach = true;
        }
        consec = breach ? consec + 1 : 0;
        if (consec >= r.k_trip) { trip = true; reason = 2; }
    }
    int64_t t1 = now_ns();
    if (trip && !r.override_.load(std::memory_order_relaxed)) {
        r.trip_seq.store(f.seq, std::memory_order_relaxed); r.trip_pub_ns.store(f.t_pub_ns, std::memory_order_relaxed);
        r.trip_decision_ns.store(t1, std::memory_order_relaxed); r.trip_reason.store(reason, std::memory_order_relaxed);
        r.override_.store(true, std::memory_order_release);  // latched until sp_reset()
    }
    size_t n = r.nstats.load(std::memory_order_relaxed);
    if (n < r.max_stats) { r.age_ns[n] = t1 - f.t_pub_ns; r.compute_ns[n] = t1 - t0; r.nstats.store(n + 1, std::memory_order_release); }
    r.popped.fetch_add(1, std::memory_order_relaxed);
}

void loop(Rt* rp) {
    Rt& r = *rp; uint64_t filled = 0, last = 0; int consec = 0; size_t pos = 0; Frame f;
    int64_t next = now_ns() + r.period_ns;
    while (r.run.load(std::memory_order_acquire)) {
        while (r.ring.pop(f)) process(r, f, filled, last, consec, pos);
        if (r.busy) { std::this_thread::yield(); continue; }
        timespec ts; ts.tv_sec = next / 1000000000LL; ts.tv_nsec = next % 1000000000LL;
        clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &ts, nullptr);
        next += r.period_ns; int64_t n = now_ns(); if (next < n) next = n + r.period_ns;
    }
    while (r.ring.pop(f)) process(r, f, filled, last, consec, pos);
}
}  // namespace

extern "C" {
void* sp_create(int channels, int window, int capacity_pow2, double coeff, double ratio, double floor_, int k_trip,
                unsigned mon_mask, unsigned lim_mask, double limit, int period_us, int busy, int max_stats) {
    if (channels < 1 || channels > MAXC || window < 2 || capacity_pow2 < 2 || (capacity_pow2 & (capacity_pow2 - 1))) return nullptr;
    Rt* r = new Rt(channels, window, (size_t)capacity_pow2, (size_t)max_stats);
    r->coeff = coeff; r->ratio = ratio; r->floor_ = floor_; r->k_trip = k_trip; r->mon_mask = mon_mask; r->lim_mask = lim_mask;
    r->limit = limit; r->period_ns = (int64_t)period_us * 1000; r->busy = busy != 0;
    return r;
}
void sp_set_monitors(void* h, void* breach, void* within) { Rt* r = (Rt*)h; r->breach = (breach_fn)breach; r->within = (limit_fn)within; }
void sp_start(void* h) { Rt* r = (Rt*)h; r->run.store(true); r->th = std::thread(loop, r); }
void sp_stop(void* h) { Rt* r = (Rt*)h; r->run.store(false); if (r->th.joinable()) r->th.join(); }
void sp_destroy(void* h) { sp_stop(h); delete (Rt*)h; }
int sp_push(void* h, const double* v, int n) {
    Rt* r = (Rt*)h; Frame f; f.seq = r->pushed.load(std::memory_order_relaxed) + 1; f.t_pub_ns = now_ns();
    std::memset(f.v, 0, sizeof f.v); std::memcpy(f.v, v, sizeof(double) * (size_t)std::min(n, MAXC));
    if (!r->ring.push(f)) { r->dropped.fetch_add(1, std::memory_order_relaxed); return 0; }
    r->pushed.fetch_add(1, std::memory_order_relaxed); return 1;
}
int sp_override(void* h) { return ((Rt*)h)->override_.load(std::memory_order_acquire) ? 1 : 0; }
void sp_reset(void* h) { ((Rt*)h)->override_.store(false, std::memory_order_release); }
void sp_counters(void* h, uint64_t* out) {  // pushed, popped, dropped, out_of_order, trip_seq, trip_reason
    Rt* r = (Rt*)h; out[0] = r->pushed; out[1] = r->popped; out[2] = r->dropped; out[3] = r->out_of_order; out[4] = r->trip_seq; out[5] = r->trip_reason;
}
void sp_trip_times(void* h, int64_t* out) { Rt* r = (Rt*)h; out[0] = r->trip_pub_ns; out[1] = r->trip_decision_ns; }
int sp_stats(void* h, int64_t* age, int64_t* comp, int cap) {
    Rt* r = (Rt*)h; int n = (int)std::min<size_t>(r->nstats.load(std::memory_order_acquire), (size_t)cap);
    std::memcpy(age, r->age_ns.data(), sizeof(int64_t) * n); std::memcpy(comp, r->compute_ns.data(), sizeof(int64_t) * n); return n;
}
}
