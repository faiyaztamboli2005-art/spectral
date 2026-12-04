# SPDX-License-Identifier: GPL-3.0-or-later
"""Evaluate the explain layer over many seeds and injected channels (deterministic, no wall-clock dependence).
python -m tools.eval_explain [n_seeds=12]  -> prints a Markdown summary and writes out/eval_explain.json"""
import json
import os
import sys

import numpy as np

from demo.scenario import run_scenario


def main(n=12):
    rows = []
    for s in range(n):
        ch = (s * 3 + 1) % 8
        r = run_scenario(seed=s, fault_channel=ch)
        if not r["tripped"]:
            rows.append(dict(seed=s, channel=ch, tripped=False)); continue
        e = r["explanation"]
        rows.append(dict(seed=s, channel=ch, tripped=True, delay_ms=r["detection_delay_ms"], top=e["top_input_index"], spectral_top=e["spectral_top_input_index"],
                         abl=e["input_ranking"][0]["ablation_reduction"], topk=e["topk_reduction"], rand=e["random_topk_median_reduction"], p=e["random_topk_p_value"]))
    t = [r for r in rows if r["tripped"]]
    acc = sum(r["top"] == r["channel"] for r in t) / max(len(t), 1)
    sp = sum(r["spectral_top"] == r["channel"] for r in t) / max(len(t), 1)
    print(f"Runs: {len(rows)}, tripped: {len(t)}")
    print(f"Top input channel correct (ablation): {100 * acc:.0f}%   (spectral surge): {100 * sp:.0f}%")
    print(f"Detection delay ms: median {np.median([r['delay_ms'] for r in t]):.0f}, max {max(r['delay_ms'] for r in t):.0f}")
    print(f"Single-channel ablation removes: median {100 * np.median([r['abl'] for r in t]):.0f}% of anomaly energy")
    print(f"Top-3 hidden units remove {100 * np.median([r['topk'] for r in t]):.0f}% vs random triples {100 * np.median([r['rand'] for r in t]):.0f}% (median)")
    print(f"Random-control p-values: median {np.median([r['p'] for r in t]):.3f}, worst {max(r['p'] for r in t):.3f}, runs with p<0.05: {sum(r['p'] < 0.05 for r in t)}/{len(t)}")
    os.makedirs("out", exist_ok=True)
    json.dump(rows, open("out/eval_explain.json", "w"), indent=1)


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 12)
