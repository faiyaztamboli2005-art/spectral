# SPDX-License-Identifier: GPL-3.0-or-later
"""A tiny, untrained NumPy policy used to exercise the monitor and the explain layer.
It is NOT a real robot policy. Inputs: 4 joint-state channels, 2 camera-feature channels, 2 radar-feature channels."""
import numpy as np

CHANNELS = ["joint0", "joint1", "joint2", "joint3", "camera0", "camera1", "radar0", "radar1"]


class ToyPolicy:
    def __init__(self, seed=0, n_in=8, hidden=24, n_out=4):
        r = np.random.default_rng(seed)
        self.seed, self.n_in, self.hidden, self.n_out = seed, n_in, hidden, n_out
        self.W1 = r.normal(0, 1.4 / np.sqrt(n_in), (hidden, n_in)); self.b1 = r.normal(0, 0.1, hidden)
        self.W2 = r.normal(0, 1.2 / np.sqrt(hidden), (hidden, hidden)); self.b2 = r.normal(0, 0.1, hidden)
        self.W3 = r.normal(0, 1.0 / np.sqrt(hidden), (n_out, hidden))

    def forward_seq(self, X, clamp=None):
        """X: (T, n_in). clamp: {layer(0|1): {unit: value}} forces hidden units to constants (ablation).
        Returns actions (T, n_out) and [h1 (T, hidden), h2 (T, hidden)]."""
        h1 = np.tanh(X @ self.W1.T + self.b1)
        for u, v in (clamp or {}).get(0, {}).items():
            h1[:, u] = v
        h2 = np.tanh(h1 @ self.W2.T + self.b2)
        for u, v in (clamp or {}).get(1, {}).items():
            h2[:, u] = v
        return np.tanh(h2 @ self.W3.T), [h1, h2]

    def forward(self, x):
        a, h = self.forward_seq(x[None, :])
        return a[0], [h[0][0], h[1][0]]


def make_inputs(T, seed=0, fs=1000):
    """Smooth reference signals (1-4 Hz sinusoids) plus a little sensor noise."""
    r = np.random.default_rng(seed)
    t = np.arange(T) / fs
    X = np.zeros((T, 8))
    for c in range(8):
        X[:, c] = 0.5 * np.sin(2 * np.pi * r.uniform(1, 2) * t + r.uniform(0, 6.28)) + 0.3 * np.sin(2 * np.pi * r.uniform(2, 4) * t + r.uniform(0, 6.28))
    return X + r.normal(0, 0.003, X.shape)


def inject_fault(X, channel, onset, amp=1.0, freq=125.0, fs=1000):
    """Add a high-frequency oscillation to one input channel from sample `onset` on (a sensor-channel fault)."""
    Y = X.copy()
    n = np.arange(len(X) - onset)
    Y[onset:, channel] += amp * np.sin(2 * np.pi * freq * n / fs)
    return Y
