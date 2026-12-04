# SPDX-License-Identifier: GPL-3.0-or-later
"""Differential tests (compiled C++17 vs Python reference, bit for bit) and rejection tests for the v2 subset."""
import itertools
import math
import random
import struct

import pytest

from monitors.monitors import band_power, breach, jerk_peak_ok, soft_clamp, within
from spectral import TranspileError, build_shared, transpile_source

EDGE = [0.0, -0.0, 1.0, -1.0, 0.5, 0.1, 1e-308, 5e-324, -5e-324, 1e308, -1e308, 2.0 ** 53, float("inf"), -float("inf"), float("nan")]


def same(a, b):
    if isinstance(a, bool) or isinstance(b, bool):
        return bool(a) == bool(b)
    return (math.isnan(a) and math.isnan(b)) or struct.pack("<d", a) == struct.pack("<d", b)


def floats(rng, n):
    return [rng.choice([-1, 1]) * rng.random() * 10.0 ** rng.randint(-20, 20) for _ in range(n)]


def arrays(rng, n=64, count=300):
    out = [[0.0] * n, [1.0] * n, [1e308] * n, [float(i) for i in range(n)]]
    for e in EDGE:
        a = floats(rng, n); a[rng.randrange(n)] = e; out.append(a)
    out += [floats(rng, n) for _ in range(count)]
    out += [[math.sin(2 * math.pi * 8 * i / 64) * rng.random() for i in range(n)] for _ in range(100)]
    return out


@pytest.fixture(scope="module")
def build(tmp_path_factory):
    d = str(tmp_path_factory.mktemp("b"))
    return lambda f: build_shared(f, d)


def test_scalar_functions_match(build):
    rng = random.Random(5)
    c_within, c_clamp = build(within), build(soft_clamp)
    vals = EDGE + floats(rng, 60)
    n = 0
    for v, m in itertools.product(vals, repeat=2):
        assert same(within(v, m), c_within(v, m)), (v, m); n += 1
    for v, lo, hi in [(rng.choice(vals), rng.choice(vals), rng.choice(vals)) for _ in range(3000)]:
        assert same(soft_clamp(v, lo, hi), c_clamp(v, lo, hi)), (v, lo, hi); n += 1
    assert n >= 1000


def test_breach_matches(build):
    cb, rng = build(breach), random.Random(11)
    for x in arrays(rng):
        for coeff, ratio, floor in [(1.4142135623730951, 0.3, 1e-6), (1.4142135623730951, 0.0, 0.0), (-0.5, 2.0, 1.0), (2.0, 0.1, 1e-9)]:
            assert same(breach(x, coeff, ratio, floor), cb(x, coeff, ratio, floor)), (coeff, ratio, floor)


def test_band_power_matches_bitwise(build):
    cp, rng = build(band_power), random.Random(12)
    for x in arrays(rng):
        assert same(band_power(x, 1.4142135623730951), cp(x, 1.4142135623730951))


def test_index_arithmetic_function_matches(build):
    cj, rng = build(jerk_peak_ok), random.Random(13)
    for x in arrays(rng):
        for lim in (0.0, 0.5, 10.0, float("inf"), float("nan")):
            assert same(jerk_peak_ok(x, lim), cj(x, lim)), lim


def test_wrong_array_length_rejected_at_call(build):
    with pytest.raises(ValueError):
        build(breach)([0.0] * 10, 1.0, 1.0, 1.0)


HEAD = "def f(x: \"float[8]\", a: float) -> float:\n"
BAD = [
    "def f(a: float, b: float) -> float:\n    return a / b",
    "def f(a: float, b: float) -> float:\n    return a % b",
    "def f(a: float, b: float) -> float:\n    return a ** b",
    "def f(a: float) -> float:\n    while a < 1.0:\n        a = a + 1.0\n    return a",
    "def f(a: float) -> float:\n    return max(a, 1.0)",
    "def f(a: float) -> float:\n    import math\n    return a",
    "def f(a: float) -> float:\n    return math.pi * a",
    "def f(a: int) -> bool:\n    return a < 1",
    "def f(a: float) -> bool:\n    return a",
    "def f(a: float, ok: bool) -> bool:\n    return a and ok",
    "def f(a: float) -> bool:\n    return a < 1152921504606846976",
    "def f(new: float) -> bool:\n    return new < 1.0",
    "def f(a: float) -> float:\n    if a < 1.0:\n        return 1.0\n    return a",           # early return
    "def f(a: float) -> float:\n    a = 2.0\n    return a",                                      # assigning to a parameter
    HEAD + "    x[0] = 1.0\n    return a",                                                       # writing an array
    HEAD + "    s = 0.0\n    for i in range(8):\n        s += x[i + 1]\n    return s",           # may read past the end
    HEAD + "    s = 0.0\n    for i in range(9):\n        s += x[i]\n    return s",               # loop longer than the array
    HEAD + "    s = 0.0\n    for i in range(8):\n        s += x[i - 1]\n    return s",           # may read before the start
    HEAD + "    s = 0.0\n    for i in range(8):\n        s += i\n    return s",                  # loop var used as a value
    HEAD + "    for i in range(8):\n        t = x[i]\n    return a",                             # first assignment inside a loop
    HEAD + "    n = 3\n    for i in range(n):\n        a += 1.0\n    return a",                   # non-literal loop bound
    HEAD + "    s = 0.0\n    for i in range(8):\n        s += x[a]\n    return s",                # float index
    HEAD + "    return x",                                                                      # array used as a value
    HEAD + "    k = 0.0\n    k = True\n    return k",                                            # type change
    "x = 1\ndef f(a: float) -> bool:\n    return a < 1.0",
]


@pytest.mark.parametrize("src", BAD)
def test_unsupported_is_rejected(src):
    with pytest.raises(TranspileError):
        transpile_source(src)


def test_generated_loop_shape():
    cpp = transpile_source(HEAD + "    s = 0.0\n    for i in range(8):\n        s += x[i]\n    return s")[0]
    assert "const double* x" in cpp and "for (int i = 0; i < 8; ++i)" in cpp and "s += x[i];" in cpp
