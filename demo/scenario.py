# SPDX-License-Identifier: GPL-3.0-or-later
"""End-to-end scenario: toy policy -> ring buffer -> compiled spectral monitor -> latched override -> flight recorder
-> incident file -> explain layer. Used by the demo, the tests and tools/make_results.py."""
import json
import math
import os
import tempfile
import time

import numpy as np

from monitors.monitors import band_power, breach, within
from spectral import build_shared
from spectral.explain import explain
from spectral.recorder import FlightRecorder
from spectral.runtime import Runtime, now_ns
from spectral.toy_policy import CHANNELS, ToyPolicy, inject_fault, make_inputs

FS, W, K_BIN = 1000, 64, 8
COEFF = 2 * math.cos(2 * math.pi * K_BIN / W)
_COMPILED = {}


def compiled():
    if not _COMPILED:
        d = tempfile.mkdtemp(prefix="spectral_mon_")
        _COMPILED.update(breach=build_shared(breach, d), within=build_shared(within, d))
    return _COMPILED["breach"], _COMPILED["within"]


def calibrate(policy, seed, margin=4.0):
    """Highest bin-energy ratio seen in fault-free operation, times a safety margin (uses the Python reference monitor)."""
    A, _ = policy.forward_seq(make_inputs(3000, seed=seed + 1000))
    worst = 0.0
    for c in range(A.shape[1]):
        for s in range(0, len(A) - W, 8):
            w = A[s:s + W, c].tolist()
            e = sum(v * v for v in w)
            if e > 1e-6:
                worst = max(worst, band_power(w, COEFF) / e)
    return margin * worst


def run_scenario(seed=0, fault_channel=7, amp=1.0, duration_s=2.2, onset_s=1.0, mode="sync", out_dir=None,
                 pre=256, post=128, do_explain=True, busy=False, limit=1.5):
    b, w = compiled()
    policy = ToyPolicy(seed)
    ratio = calibrate(policy, seed)
    T, onset = int(duration_s * FS), int(onset_s * FS)
    X = inject_fault(make_inputs(T, seed=seed), fault_channel, onset, amp=amp, freq=K_BIN * FS / W, fs=FS) if fault_channel is not None else make_inputs(T, seed=seed)
    out_dir = out_dir or tempfile.mkdtemp(prefix="spectral_incident_")
    rec, prev, trip_step, seen_ns = FlightRecorder(pre, post), np.zeros(4), None, None
    with Runtime(channels=4, window=W, capacity=8192, coeff=COEFF, ratio=ratio, floor=1e-6, k_trip=3, lim_mask=0b1111,
                 limit=limit, period_us=1000, busy=busy, breach=b, within=w) as rt:
        t0 = time.perf_counter()
        for t in range(T):
            a_raw, h = policy.forward(X[t])
            if rt.override():
                if trip_step is None:
                    trip_step, seen_ns = t, now_ns()
                    rec.trigger(t)
                a_exec = 0.9 * prev
            else:
                a_exec = a_raw
            prev = a_exec
            rec.record(t, X[t], h, a_raw, a_exec)
            rt.push(a_raw)
            if mode == "sync":
                rt.sync()
            else:
                while time.perf_counter() - t0 < (t + 1) / FS:
                    pass
            if rec.complete:
                break
        rt.sync()
        c, (pub_ns, dec_ns), (age, comp) = rt.counters(), rt.trip_times(), rt.stats()
    res = dict(seed=seed, fault_channel=fault_channel, tripped=trip_step is not None, onset=onset, ratio=ratio, counters=c,
               out_dir=out_dir, mode=mode)
    if age.size:
        res.update(age_us=[float(np.percentile(age, q)) / 1e3 for q in (50, 99, 100)], compute_us=[float(np.percentile(comp, q)) / 1e3 for q in (50, 99, 100)])
    if trip_step is not None:
        res.update(trip_frame=int(c["trip_seq"] - 1), detection_delay_ms=(int(c["trip_seq"] - 1) - onset) * 1000.0 / FS,
                   reason={1: "hard limit", 2: "spectral breach"}.get(int(c["trip_reason"]), "?"),
                   python_reaction_us=(seen_ns - dec_ns) / 1e3, publish_to_decision_us=(dec_ns - pub_ns) / 1e3)
        meta = dict(policy_seed=seed, window=W, fs=FS, bin=K_BIN, coeff=COEFF, ratio=ratio, floor=1e-6, k_trip=3, limit=limit,
                    channels=CHANNELS, trip_reason=res["reason"], counters={k: int(v) for k, v in c.items()})
        rec.save(out_dir, meta)
        with open(os.path.join(out_dir, "ground_truth.json"), "w") as f:   # for evaluation only; the explain layer never reads it
            json.dump(dict(fault_channel=fault_channel, onset=onset, amp=amp), f)
        if do_explain:
            res["explanation"] = explain(out_dir, k_bin=K_BIN, W=W)
    return res
