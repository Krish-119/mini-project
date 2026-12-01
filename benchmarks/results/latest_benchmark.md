# Benchmark Results – HTTP Proxy Server with Caching

- **Proxy Target:** `127.0.0.1:18083`
- **Timestamp:** 2026-12-01 14:44:27
- **Concurrency:** 8 client threads | **Requests/phase:** 100

| Phase | Requests | Avg Latency (ms) | P95 Latency (ms) | Throughput (req/s) | Cache Hits | Cache Misses | Hit Ratio (%) | Origin Requests |
|-------|----------|------------------|------------------|--------------------|------------|--------------|---------------|-----------------|
| Cold Cache (MISS) | 100 | 13.81 | 5.021 | 94.87 | 0 | 100 | 0.0 | 100 |
| Warm Cache (HIT - /hello) | 100 | 3.21 | 5.593 | 2155.13 | 100 | 0 | 100.0 | 0 |
| Warm Cache (HIT - /slow 200ms origin) | 50 | 2.69 | 4.001 | 2241.39 | 50 | 0 | 100.0 | 0 |

- **Single `/slow` (200ms simulated origin delay) MISS Latency:** `201.529 ms`
- **Warm `/slow` Average HIT Latency:** `2.69 ms`
