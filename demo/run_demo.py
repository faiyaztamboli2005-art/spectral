# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the full pipeline once and print the incident report.   python -m demo.run_demo [--seed 0] [--channel 7] [--busy]"""
import argparse
import json
import os

from demo.scenario import run_scenario


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--channel", type=int, default=7, help="input channel that receives the injected fault (0-7)")
    ap.add_argument("--amp", type=float, default=1.0)
    ap.add_argument("--out", default="out")
    ap.add_argument("--busy", action="store_true", help="busy-poll monitor thread (needs 2+ free cores)")
    a = ap.parse_args()
    r = run_scenario(seed=a.seed, fault_channel=a.channel, amp=a.amp, mode="paced", out_dir=a.out, busy=a.busy)
    print(f"tripped: {r['tripped']}   frames pushed/popped/dropped: {r['counters']['pushed']}/{r['counters']['popped']}/{r['counters']['dropped']}")
    if r["tripped"]:
        print(f"fault onset frame {r['onset']}, trip frame {r['trip_frame']} -> detection delay {r['detection_delay_ms']:.0f} ms ({r['reason']})")
        print(f"publish->decision p50/p99/max (us): {r['age_us']}")
        print(f"monitor compute per frame p50/p99/max (us): {r['compute_us']}")
        print(f"python noticed the override {r['python_reaction_us']:.0f} us after the decision\n")
        print(open(os.path.join(a.out, "incident_report.md")).read())
        print(f"Incident files written to {a.out}/ (incident.npz, incident.json, explanation.json, incident_report.md)")


if __name__ == "__main__":
    main()
