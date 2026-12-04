# Spectral (proof of concept v2)

A small but end-to-end version of the architecture planned for the full project:

1. **Compile.** Monitors are written once in a strict subset of Python (loops, arrays, conditionals) and compiled to C++17 by
   `spectral.transpile`. A differential test proves the compiled function returns **bit-identical** results to the Python original.
2. **Run.** A lock-free single-producer/single-consumer ring buffer feeds a fixed-rate monitor thread that runs the compiled
   spectral monitor (a Goertzel single-bin DFT energy test) and a hard limit check, and sets a **latched override flag**.
3. **Record.** A flight recorder keeps the last frames of inputs, hidden activations and actions, and writes an incident file when the override trips.
4. **Explain (offline, outside the real-time path).** An analyser replays the incident, ranks which input channel and which hidden units
   drive the anomaly, and checks the answer by **ablation against random controls**. Output: `incident_report.md`.

```mermaid
flowchart LR
    P[Python policy<br/>cognitive path] -->|frames| R[(SPSC ring buffer<br/>lock-free)]
    R --> M[Monitor thread 1 kHz<br/>compiled C++17 monitors]
    M -->|latched flag| O[Override: safe fallback]
    O --> P
    P -->|inputs, activations, actions| F[Flight recorder]
    M -->|trip| F
    F --> I[(incident.npz + incident.json)]
    I --> E[Explain layer<br/>offline, Python]
    E --> Rep[incident_report.md]
    S[Strict-subset Python monitor] -->|spectral.transpile + g++| M
    S -->|reference| D{{differential test}}
    M --> D
```

## Run it (Linux or WSL2 Ubuntu on Windows; see docs/RUN_ON_WINDOWS_WSL.md)

```bash
sudo apt install -y g++ python3-pip && pip install numpy pytest matplotlib --break-system-packages
make test        # 42 tests: differential, rejection, ring buffer, runtime, explain
make demo        # full pipeline once, prints the incident report (writes ./out)
make eval        # explain layer over 12 seeds and injected channels
make results     # measures latency on YOUR machine and writes RESULTS.md
make tsan        # ThreadSanitizer stress test of the ring buffer
```

## What has been verified (reproduce with the commands above)

| Claim | Evidence |
|---|---|
| Compiled monitors match the Python reference bit for bit | `tests/test_transpile.py`: thousands of vectors incl. +/-0, +/-inf, NaN, subnormals, 1e308; 64-sample arrays |
| Unsafe code is rejected | 25 rejection cases (division, while, early return, array writes, out-of-range indexes, ...) |
| Ring buffer is correct under concurrency | `make tsan`: 2,000,000 items, strict order and content check, no ThreadSanitizer reports |
| Clean runs do not trip; faults trip fast | tests plus `make eval`: 12/12 injected faults detected, median detection delay 14 ms, max 33 ms, 0 dropped frames |
| Explain layer finds the injected channel | `make eval`: top channel correct in 12/12 runs by both ablation and spectral surge |
| Hidden-unit attribution beats random | top-3 units remove a median 69% of anomaly energy vs 10% for random triples; random-control p < 0.05 in 9 of 12 runs (worst p = 0.35) |

Numbers above are from a development sandbox. Latency depends on your machine, so run `make results` and quote **those** numbers.

## Limits (please read)

- The explain layer is validated only on a **toy untrained NumPy policy** with one injected fault type (125 Hz oscillation on one input channel).
  Ablation shows which components are sufficient to produce the anomaly in a replay. It does not prove a mechanism, and it has not been tested on a real robot policy.
- The monitor is one spectral feature (a single-bin DFT energy ratio) plus a hard limit. Multi-bin spectra, SVD and cross-channel checks are future work.
- `ratio` is in units of bin power / window energy; a pure tone at the bin scores N/2 = 32 for a 64-sample window. Calibrate it on fault-free data (the demo does).
- The runtime is not hard real time: it uses a periodic thread on a general-purpose OS. Publish-to-decision latency includes waiting for the next 1 ms tick by design.
  `monitor compute` (a few microseconds) is the time the compiled monitor needs per frame. Hardware-in-the-loop override latency is not measured here.
- The subset has no division, no integers as values, no early return, and arrays are read-only, because Python and C++ disagree on those semantics.
- Bit-exactness is tested on x86-64 with g++ and `-ffp-contract=off`. Other platforms are untested.
- Not a safety-certified component. It does not replace safety-rated controllers.

## License

GPL-3.0-or-later (see LICENSE). Decide the license and whether the repository is public before you share it, especially if you plan patent filings.
