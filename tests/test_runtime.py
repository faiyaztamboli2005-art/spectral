# SPDX-License-Identifier: GPL-3.0-or-later
import math

import numpy as np
import pytest

from demo.scenario import COEFF, W, compiled
from spectral.runtime import Runtime


def make(**kw):
    b, w = compiled()
    args = dict(channels=2, window=W, capacity=4096, coeff=COEFF, ratio=8.0, floor=1e-6, k_trip=3, lim_mask=0b11, limit=5.0, breach=b, within=w)
    args.update(kw)
    return Runtime(**args)


def feed(rt, n, f):
    for i in range(n):
        rt.push(f(i)); rt.sync()


def test_ring_accounting_no_loss_in_order():
    with make(breach=None, within=None) as rt:
        for i in range(5000):
            assert rt.push([float(i), 0.0])
            if i % 1000 == 999:
                rt.sync()
        rt.sync()
        c = rt.counters()
    assert c["pushed"] == c["popped"] == 5000 and c["dropped"] == 0 and c["out_of_order"] == 0


def test_full_ring_drops_and_counts():
    b, w = compiled()
    rt = Runtime(channels=2, window=W, capacity=8, period_us=200000, breach=None, within=None)
    ok = [rt.push([1.0, 1.0]) for _ in range(200)]
    c = rt.counters(); rt.close()
    assert c["dropped"] > 0 and c["pushed"] + c["dropped"] == 200 and ok.count(True) == c["pushed"]


def test_no_trip_on_slow_clean_signal():
    with make() as rt:
        feed(rt, 600, lambda i: [math.sin(2 * math.pi * 3 * i / 1000), 0.5 * math.cos(2 * math.pi * 2 * i / 1000)])
        assert not rt.override()


def test_trip_on_target_frequency_after_onset():
    onset = 300
    with make() as rt:
        feed(rt, 700, lambda i: [math.sin(2 * math.pi * 3 * i / 1000) + (math.sin(2 * math.pi * 125 * i / 1000) if i >= onset else 0.0), 0.0])
        c = rt.counters()
        assert rt.override() and c["trip_reason"] == 2
        assert onset <= c["trip_seq"] - 1 < onset + 120


def test_hard_limit_trips_immediately_and_latches_until_reset():
    with make() as rt:
        feed(rt, 50, lambda i: [0.1, 0.1])
        assert not rt.override()
        feed(rt, 1, lambda i: [9.0, 0.0])
        assert rt.override() and rt.counters()["trip_reason"] == 1
        feed(rt, 50, lambda i: [0.1, 0.1])
        assert rt.override()          # latched
        rt.reset()
        assert not rt.override()


def test_nan_fails_closed():
    with make() as rt:
        feed(rt, 10, lambda i: [0.1, 0.1])
        feed(rt, 1, lambda i: [float("nan"), 0.0])
        assert rt.override()


def test_bad_config_rejected():
    with pytest.raises(ValueError):
        Runtime(channels=2, capacity=1000)   # not a power of two
