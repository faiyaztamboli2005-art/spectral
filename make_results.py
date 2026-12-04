# SPDX-License-Identifier: GPL-3.0-or-later
"""Measure on THIS machine and write RESULTS.md (nothing is hard-coded).   python -m tools.make_results"""
import os
import platform
import subprocess
import sys

import numpy as np

from demo.scenario import run_scenario


def cpu():
    try:
        return next(l.split(":", 1)[1].strip() for l in open("/proc/cpuinfo") if l.startswith("model name"))
    except Exception:
        return platform.processor() or "unknown"


def main():
    runs = [run_scenario(seed=s, fault_channel=(s * 3 + 1) % 8, mode="paced", do_explain=False) for s in range(5)]
    cores = len(os.sched_getaffinity(0))
    gxx = subprocess.run(["g++", "--version"], capture_output=True, text=True).stdout.splitlines()[0]
    out = ["# Results (measured on this machine)", "",
           f"Machine: {cpu()} | {cores} core(s) visible | {platform.platform()} | Python {platform.python_version()} | {gxx}", "",
           "Paced at 1 kHz (periodic 1 ms monitor thread, no real-time scheduling, general-purpose OS).", "",
           "| seed | injected channel | detection delay (ms) | publish to decision p50 / p99 / max (us) | monitor compute p50 / p99 / max (us) | dropped |",
           "|---|---|---|---|---|---|"]
    for r in runs:
        f = lambda v: " / ".join(f"{x:.1f}" for x in v)
        out.append(f"| {r['seed']} | {r['fault_channel']} | {r.get('detection_delay_ms', float('nan')):.0f} | {f(r['age_us'])} | {f(r['compute_us'])} | {r['counters']['dropped']} |")
    comp99 = np.mean([r["compute_us"][1] for r in runs])
    out += ["", f"Mean of per-run monitor-compute p99: {comp99:.1f} us. This is the time the compiled monitor needs per frame (all 4 channels, 64-sample window).",
            "Publish-to-decision includes waiting for the next 1 ms monitor tick by design, so its median is about half a period.", ""]
    ts = subprocess.run("g++ -std=c++17 -O1 -g -fsanitize=thread -pthread -o /tmp/ring_tsan runtime/test_ring_tsan.cpp && /tmp/ring_tsan",
                        shell=True, capture_output=True, text=True)
    out += ["## Ring buffer stress test under ThreadSanitizer", "", "```", (ts.stdout + ts.stderr).strip()[-600:] or "not run", "```", ""]
    open("RESULTS.md", "w").write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    main()
