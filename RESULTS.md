# Results (measured on this machine)

Machine: AMD EPYC 7763 64-Core Processor | 2 core(s) visible | Linux-6.8.0-1070-azure-x86_64-with-glibc2.39 | Python 3.14.2 | g++ (Ubuntu 13.3.0-6ubuntu2~24.04.1) 13.3.0

Paced at 1 kHz (periodic 1 ms monitor thread, no real-time scheduling, general-purpose OS).

| seed | injected channel | detection delay (ms) | publish to decision p50 / p99 / max (us) | monitor compute p50 / p99 / max (us) | dropped |
|---|---|---|---|---|---|
| 0 | 1 | 29 | 627.5 / 2410.5 / 3812.1 | 1.4 / 1.7 / 187.5 | 0 |
| 1 | 4 | 15 | 356.6 / 2136.4 / 3655.5 | 1.4 / 1.6 / 13.0 | 0 |
| 2 | 7 | 11 | 816.0 / 2688.2 / 4604.4 | 1.4 / 1.8 / 21.4 | 0 |
| 3 | 2 | 19 | 487.8 / 893.7 / 2547.9 | 1.4 / 1.7 / 12.4 | 0 |
| 4 | 5 | 12 | 330.6 / 1210.5 / 3174.4 | 1.4 / 1.7 / 2.2 | 0 |

Mean of per-run monitor-compute p99: 1.7 us. This is the time the compiled monitor needs per frame (all 4 channels, 64-sample window).
Publish-to-decision includes waiting for the next 1 ms monitor tick by design, so its median is about half a period.

## Ring buffer stress test under ThreadSanitizer

```
FATAL: ThreadSanitizer: unexpected memory mapping 0x639bb7c47000-0x639bb7c49000
```

