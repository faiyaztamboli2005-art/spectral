# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline explain layer. Given an incident file it answers: which input channel and which hidden units are responsible
for the abnormal high-frequency behaviour, and checks the answer by intervention (ablation) against random controls.

Limits: evidence from replaying a recorded incident through the same policy. It shows which components are sufficient to
produce the anomaly in this replay. It does not prove a mechanism, and it has only been validated on a toy policy."""
import json
import os

import numpy as np

from .toy_policy import CHANNELS, ToyPolicy


def bin_power(x, k, W):
    """Power of DFT bin k (for a W-point window) of a (L, C) segment, normalised by length."""
    n = np.arange(len(x))
    e = np.exp(-2j * np.pi * k * n / W)
    return np.abs(e @ x) ** 2 / len(x)


def explain(out_dir, k_bin=8, W=64, topk=3, n_random=300, seed=0):
    meta = json.load(open(os.path.join(out_dir, "incident.json")))
    d = np.load(os.path.join(out_dir, "incident.npz"))
    X, raw, h1, h2, steps = d["x"], d["raw"], d["h1"], d["h2"], d["steps"]
    tr = int(np.where(steps == meta["trip_step"])[0][0])
    pre_end, post_start = max(tr - W, 8), max(tr - W // 2, 0)
    pre, post = slice(0, pre_end), slice(post_start, len(steps))
    policy = ToyPolicy(meta["policy_seed"])
    rng = np.random.default_rng(seed)

    def post_energy(A):
        return float(bin_power(A[post], k_bin, W).sum())

    base = post_energy(raw)
    # 1) spectral evidence: how much did each input channel's bin power rise after the trip region began?
    surge = bin_power(X[post], k_bin, W) / (bin_power(X[pre], k_bin, W) + 1e-12)
    # 2) causal ablation of input channels (replace by pre-fault mean)
    inp = []
    for c in range(X.shape[1]):
        Y = X.copy(); Y[:, c] = X[pre, c].mean()
        a, _ = policy.forward_seq(Y)
        inp.append(1 - post_energy(a) / base)
    inp = np.array(inp)
    # 3) causal ablation of hidden units (clamp to pre-fault mean activation)
    means = [h1[pre].mean(0), h2[pre].mean(0)]
    units = [(l, u) for l in (0, 1) for u in range(policy.hidden)]
    red = {}
    for l, u in units:
        a, _ = policy.forward_seq(X, clamp={l: {u: means[l][u]}})
        red[(l, u)] = 1 - post_energy(a) / base
    ranked = sorted(units, key=lambda t: -red[t])
    top = ranked[:topk]
    a, _ = policy.forward_seq(X, clamp={l: {u: means[l][u] for (ll, u) in top if ll == l} for l in (0, 1)})
    top_red = 1 - post_energy(a) / base
    rand_red = []
    for _ in range(n_random):
        pick = [units[i] for i in rng.choice(len(units), topk, replace=False)]
        a, _ = policy.forward_seq(X, clamp={l: {u: means[l][u] for (ll, u) in pick if ll == l} for l in (0, 1)})
        rand_red.append(1 - post_energy(a) / base)
    p = (1 + sum(r >= top_red for r in rand_red)) / (1 + n_random)
    order = np.argsort(-inp)
    rep = dict(
        trip_step=meta["trip_step"], post_fault_bin_energy=base,
        input_ranking=[dict(channel=CHANNELS[i], index=int(i), ablation_reduction=float(inp[i]), spectral_surge_x=float(surge[i])) for i in order],
        top_input=CHANNELS[order[0]], top_input_index=int(order[0]),
        spectral_top_input_index=int(np.argmax(surge)),
        methods_agree=bool(order[0] == np.argmax(surge)),
        top_hidden_units=[dict(layer=l + 1, unit=u, ablation_reduction=float(red[(l, u)])) for l, u in top],
        topk=topk, topk_reduction=float(top_red), random_topk_median_reduction=float(np.median(rand_red)),
        random_topk_p_value=float(p), n_random=n_random)
    with open(os.path.join(out_dir, "explanation.json"), "w") as f:
        json.dump(rep, f, indent=2)
    with open(os.path.join(out_dir, "incident_report.md"), "w") as f:
        f.write(render(rep))
    return rep


def render(r):
    s = [f"# Incident report (trip at step {r['trip_step']})", "",
         f"**Most likely faulty input:** `{r['top_input']}` (index {r['top_input_index']}). "
         f"Replacing it with its pre-fault mean removes {100 * r['input_ranking'][0]['ablation_reduction']:.0f}% of the abnormal high-frequency action energy.",
         f"Spectral-surge method and ablation method agree on the top channel: **{r['methods_agree']}**.", "",
         "| input channel | ablation reduction | spectral surge (x) |", "|---|---|---|"]
    s += [f"| {i['channel']} | {100 * i['ablation_reduction']:.0f}% | {i['spectral_surge_x']:.1f} |" for i in r["input_ranking"]]
    s += ["", f"**Top-{r['topk']} hidden units by ablation:** " + ", ".join(f"L{u['layer']}.u{u['unit']} ({100 * u['ablation_reduction']:.0f}%)" for u in r["top_hidden_units"]),
          f"Ablating those {r['topk']} units together removes {100 * r['topk_reduction']:.0f}% of the anomaly energy, against a median of "
          f"{100 * r['random_topk_median_reduction']:.0f}% for random sets of {r['topk']} (p = {r['random_topk_p_value']:.3f}, {r['n_random']} random sets).", "",
          "**Limits.** This is replay-and-ablation evidence on a toy untrained policy with one injected fault type. It shows which components are",
          "sufficient to produce the anomaly in this replay. It does not prove a mechanism and has not been validated on real robot policies."]
    return "\n".join(s) + "\n"
