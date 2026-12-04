# SPDX-License-Identifier: GPL-3.0-or-later
"""Monitors written in the strict subset. These exact functions run in Python (reference) and as compiled C++17."""


def breach(x: "float[64]", coeff: float, ratio: float, floor: float) -> bool:
    """Single-bin DFT (Goertzel) energy test over a 64-sample window.
    True when the window has real energy (> floor) and the chosen frequency bin holds more than `ratio` of it."""
    s0 = 0.0
    s1 = 0.0
    s2 = 0.0
    energy = 0.0
    for i in range(64):
        s0 = x[i] + coeff * s1 - s2
        s2 = s1
        s1 = s0
        energy += x[i] * x[i]
    power = s1 * s1 + s2 * s2 - coeff * s1 * s2
    return energy > floor and power > ratio * energy


def within(v: float, limit: float) -> bool:
    """Hard limit on a commanded value. NaN fails closed (returns False)."""
    return abs(v) <= limit


def band_power(x: "float[64]", coeff: float) -> float:
    """Goertzel bin power (same arithmetic as breach, returned as a number for offline analysis)."""
    s0 = 0.0
    s1 = 0.0
    s2 = 0.0
    for i in range(64):
        s0 = x[i] + coeff * s1 - s2
        s2 = s1
        s1 = s0
    return s1 * s1 + s2 * s2 - coeff * s1 * s2


def jerk_peak_ok(x: "float[64]", limit: float) -> bool:
    """True when no sample-to-sample step in the window exceeds `limit` (uses index arithmetic)."""
    ok = True
    d = 0.0
    for i in range(63):
        d = x[i + 1] - x[i]
        if abs(d) > limit:
            ok = False
    return ok


def soft_clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)
