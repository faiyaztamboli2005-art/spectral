# SPDX-License-Identifier: GPL-3.0-or-later
import json
import os

import pytest

from demo.scenario import run_scenario


@pytest.mark.parametrize("seed,channel", [(0, 7), (1, 6), (2, 4)])
def test_pipeline_trips_and_explain_finds_the_injected_channel(seed, channel):
    r = run_scenario(seed=seed, fault_channel=channel)
    assert r["tripped"] and 0 <= r["detection_delay_ms"] < 300
    e = r["explanation"]
    assert e["top_input_index"] == channel and e["spectral_top_input_index"] == channel and e["methods_agree"]
    assert e["input_ranking"][0]["ablation_reduction"] > 0.5
    assert e["topk_reduction"] - e["random_topk_median_reduction"] > 0.3 and e["random_topk_p_value"] < 0.10
    for f in ("incident.npz", "incident.json", "explanation.json", "incident_report.md"):
        assert os.path.exists(os.path.join(r["out_dir"], f))
    meta = json.load(open(os.path.join(r["out_dir"], "incident.json")))
    assert meta["policy_seed"] == seed and len(meta["npz_sha256"]) == 64


def test_clean_run_does_not_trip():
    r = run_scenario(seed=3, fault_channel=None, duration_s=1.6)
    assert not r["tripped"] and r["counters"]["dropped"] == 0
