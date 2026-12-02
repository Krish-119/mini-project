# Benchmark Results – HTTP Proxy Server with Caching

- **Proxy Target:** `127.0.0.1:18083`
- **Timestamp:** 2026-12-02 18:46:50
- **Concurrency:** 8 client threads | **Requests/phase:** 100

| Phase | Requests | Avg Latency (ms) | P95 Latency (ms) | Throughput (req/s) | Cache Hits | Cache Misses | Hit Ratio (%) | Origin Requests |
|-------|----------|------------------|------------------|--------------------|------------|--------------|---------------|-----------------|
| Cold Cache (MISS) | 100 | 14.225 | 10.082 | 93.39 | 0 | 100 | 0.0 | 100 |
| Warm Cache (HIT - /hello) | 100 | 3.394 | 6.778 | 2159.46 | 100 | 0 | 100.0 | 0 |
| Warm Cache (HIT - /slow 200ms origin) | 50 | 3.516 | 6.678 | 1842.55 | 50 | 0 | 100.0 | 0 |

- **Single `/slow` (200ms simulated origin delay) MISS Latency:** `202.029 ms`
- **Warm `/slow` Average HIT Latency:** `3.516 ms`
