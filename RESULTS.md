# Results (measured on this machine)

Machine: AMD EPYC 7763 64-Core Processor | 2 core(s) visible | Linux-6.8.0-1070-azure-x86_64-with-glibc2.39 | Python 3.14.2 | g++ (Ubuntu 13.3.0-6ubuntu2~24.04.1) 13.3.0

Paced at 1 kHz (periodic 1 ms monitor thread, no real-time scheduling, general-purpose OS).

| seed | injected channel | detection delay (ms) | publish to decision p50 / p99 / max (us) | monitor compute p50 / p99 / max (us) | dropped |
|---|---|---|---|---|---|
| 0 | 1 | 29 | 283.4 / 2838.0 / 4742.1 | 1.4 / 1.8 / 4.4 | 0 |
| 1 | 4 | 15 | 606.9 / 2515.6 / 4027.2 | 1.4 / 1.7 / 12.0 | 0 |
| 2 | 7 | 11 | 858.3 / 1835.5 / 2777.7 | 1.4 / 1.7 / 2.8 | 0 |
| 3 | 2 | 19 | 793.9 / 2168.4 / 6040.6 | 1.4 / 1.7 / 2.7 | 0 |
| 4 | 5 | 12 | 706.2 / 741.3 / 2048.7 | 1.4 / 1.7 / 2.1 | 0 |

Mean of per-run monitor-compute p99: 1.7 us. This is the time the compiled monitor needs per frame (all 4 channels, 64-sample window).
Publish-to-decision includes waiting for the next 1 ms monitor tick by design, so its median is about half a period.

## Ring buffer stress test under ThreadSanitizer

```
FATAL: ThreadSanitizer: unexpected memory mapping 0x627c7635c000-0x627c7635e000
```

