# SPDX-License-Identifier: GPL-3.0-or-later
"""Flight recorder: keeps the last `pre` frames of inputs, hidden activations and actions; when the override trips it
keeps `post` more frames and writes an incident file (arrays + JSON metadata) for offline explanation."""
import hashlib
import json
import os
import time
from collections import deque

import numpy as np


class FlightRecorder:
    def __init__(self, pre=256, post=128):
        self.pre, self.post, self.buf, self.trip_step, self.after = pre, post, deque(maxlen=pre + post), None, 0

    def record(self, step, x, hidden, raw, executed):
        self.buf.append((step, np.array(x), np.array(hidden[0]), np.array(hidden[1]), np.array(raw), np.array(executed)))
        if self.trip_step is not None:
            self.after += 1

    def trigger(self, step):
        if self.trip_step is None:
            self.trip_step = step

    @property
    def complete(self):
        return self.trip_step is not None and self.after >= self.post

    def save(self, out_dir, meta):
        os.makedirs(out_dir, exist_ok=True)
        steps, x, h1, h2, raw, ex = (np.array(c) for c in zip(*self.buf))
        npz = os.path.join(out_dir, "incident.npz")
        np.savez_compressed(npz, steps=steps, x=x, h1=h1, h2=h2, raw=raw, executed=ex)
        meta = dict(meta, trip_step=int(self.trip_step), frames=int(len(steps)), created_unix=int(time.time()),
                    npz_sha256=hashlib.sha256(open(npz, "rb").read()).hexdigest())
        with open(os.path.join(out_dir, "incident.json"), "w") as f:
            json.dump(meta, f, indent=2)
        return npz
