# SPDX-License-Identifier: GPL-3.0-or-later
"""ctypes wrapper around runtime/spectral_rt.cpp: lock-free SPSC ring + fixed-rate monitor thread + latched override."""
import ctypes
import os
import subprocess
import tempfile
import time

import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))
_SRC = os.path.join(_HERE, "..", "runtime", "spectral_rt.cpp")
_LIB = None


def _lib():
    global _LIB
    if _LIB is None:
        out = os.path.join(tempfile.gettempdir(), f"libspectral_rt_{os.getuid()}_{int(os.path.getmtime(_SRC))}.so")
        if not os.path.exists(out):
            subprocess.run(["g++", "-std=c++17", "-O2", "-shared", "-fPIC", "-pthread", "-o", out, _SRC], check=True)
        L = ctypes.CDLL(out)
        L.sp_create.restype = ctypes.c_void_p
        L.sp_create.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_double, ctypes.c_double, ctypes.c_double,
                                ctypes.c_int, ctypes.c_uint, ctypes.c_uint, ctypes.c_double, ctypes.c_int, ctypes.c_int, ctypes.c_int]
        for n in ("sp_start", "sp_stop", "sp_destroy", "sp_reset"):
            getattr(L, n).argtypes = [ctypes.c_void_p]
        L.sp_set_monitors.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
        L.sp_push.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_double), ctypes.c_int]
        L.sp_override.argtypes = [ctypes.c_void_p]
        L.sp_counters.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint64)]
        L.sp_trip_times.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_int64)]
        L.sp_stats.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_int64), ctypes.POINTER(ctypes.c_int64), ctypes.c_int]
        _LIB = L
    return _LIB


def now_ns():
    return time.clock_gettime_ns(time.CLOCK_MONOTONIC)


class Runtime:
    """Monitors are CompiledFn objects built by spectral.build_shared (breach and/or within)."""

    def __init__(self, channels, window=64, capacity=8192, coeff=1.4142135623730951, ratio=0.5, floor=1e-6, k_trip=3,
                 mon_mask=None, lim_mask=0, limit=1e9, period_us=1000, busy=False, max_stats=200_000, breach=None, within=None):
        self.L = _lib()
        mon_mask = (1 << channels) - 1 if mon_mask is None else mon_mask
        self.h = self.L.sp_create(channels, window, capacity, coeff, ratio, floor, k_trip, mon_mask, lim_mask, limit,
                                  period_us, 1 if busy else 0, max_stats)
        if not self.h:
            raise ValueError("invalid runtime configuration (capacity must be a power of two, channels <= 16)")
        self._keep = (breach, within)
        self.L.sp_set_monitors(self.h, breach.address if breach else None, within.address if within else None)
        self.channels = channels
        self.L.sp_start(self.h)

    def push(self, vec):
        a = np.ascontiguousarray(vec, dtype=np.float64)
        return bool(self.L.sp_push(self.h, a.ctypes.data_as(ctypes.POINTER(ctypes.c_double)), len(a)))

    def override(self):
        return bool(self.L.sp_override(self.h))

    def reset(self):
        self.L.sp_reset(self.h)

    def counters(self):
        a = (ctypes.c_uint64 * 6)()
        self.L.sp_counters(self.h, a)
        return dict(zip(("pushed", "popped", "dropped", "out_of_order", "trip_seq", "trip_reason"), list(a)))

    def trip_times(self):
        a = (ctypes.c_int64 * 2)()
        self.L.sp_trip_times(self.h, a)
        return a[0], a[1]

    def sync(self, timeout=2.0):
        """Block until the monitor thread has consumed every pushed frame (used by deterministic tests)."""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            c = self.counters()
            if c["popped"] >= c["pushed"]:
                return True
            time.sleep(0.0002)
        return False

    def stats(self):
        n = 200_000
        age, comp = (ctypes.c_int64 * n)(), (ctypes.c_int64 * n)()
        k = self.L.sp_stats(self.h, age, comp, n)
        return np.array(age[:k]), np.array(comp[:k])

    def close(self):
        if self.h:
            self.L.sp_destroy(self.h)
            self.h = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
