# Results (measured on this machine)

Machine: AMD EPYC 7763 64-Core Processor | 2 core(s) visible | Linux-6.8.0-1070-azure-x86_64-with-glibc2.39 | Python 3.14.2 | g++ (Ubuntu 13.3.0-6ubuntu2~24.04.1) 13.3.0

Paced at 1 kHz (periodic 1 ms monitor thread, no real-time scheduling, general-purpose OS).

| seed | injected channel | detection delay (ms) | publish to decision p50 / p99 / max (us) | monitor compute p50 / p99 / max (us) | dropped |
|---|---|---|---|---|---|
| 0 | 1 | 29 | 817.3 / 2697.8 / 3697.0 | 1.4 / 1.8 / 57.3 | 0 |
| 1 | 4 | 15 | 366.6 / 1874.0 / 3231.4 | 1.4 / 1.7 / 2.0 | 0 |
| 2 | 7 | 11 | 609.5 / 1487.5 / 3501.7 | 1.4 / 1.7 / 13.1 | 0 |
| 3 | 2 | 19 | 525.1 / 1715.2 / 3933.7 | 1.4 / 1.6 / 2.0 | 0 |
| 4 | 5 | 12 | 161.2 / 2021.4 / 5006.2 | 1.4 / 1.8 / 2.6 | 0 |

Mean of per-run monitor-compute p99: 1.7 us. This is the time the compiled monitor needs per frame (all 4 channels, 64-sample window).
Publish-to-decision includes waiting for the next 1 ms monitor tick by design, so its median is about half a period.

## Ring buffer stress test under ThreadSanitizer

```
FATAL: ThreadSanitizer: unexpected memory mapping 0x631a3480a000-0x631a3480c000
```

