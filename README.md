# HTTP Proxy Server with Caching

A multithreaded **C++17 HTTP Proxy Server** with an in-memory **LRU/LFU Cache**, **FIFO Bounded Request Queue**, **Real-Time Monitoring Dashboard**, and a **Custom Python Origin Server**, designed for a **three-laptop LAN demonstration**.

---

## 1. Project Abstract

Modern web applications suffer from high latency and redundant origin server load when multiple clients repeatedly fetch the same HTTP resources. **HTTP Proxy Server with Caching** introduces an intermediary C++17 caching proxy between clients and an origin server. Cacheable `GET`/`HEAD` responses are stored in RAM using an $O(1)$ Least Recently Used (**LRU**) policy (with optional **LFU** policy switching), TTL freshness tracking, and conditional revalidation (`If-None-Match` / `If-Modified-Since`). Repeated requests are served directly from memory without contacting the origin server, reducing network traffic and improving throughput.

---

## 2. Problem Statement

Without a caching proxy:
1. Every client request travels all the way to the origin server, even when identical responses are requested repeatedly.
2. Origin servers experience unnecessary CPU, disk, and network load.
3. High concurrency can overwhelm unbuffered backends.
4. Administrators lack visibility into hit ratios, evictions, queue length, and response latency.

---

## 3. Objectives

- Accept HTTP requests from multiple simultaneous clients over TCP sockets.
- Parse and validate HTTP/1.0 and HTTP/1.1 request lines, headers, hosts, and ports.
- Serve fresh cached responses immediately (**Cache HIT**) without contacting the origin server.
- Forward **Cache MISS** and expired (**STALE**) requests to the configured origin server.
- Enforce bounded FIFO queuing and thread-pool execution (`8` worker threads, queue capacity `100`).
- Maintain cache freshness using `Cache-Control` (`max-age`, `s-maxage`, `no-store`, `private`), `Expires`, `ETag`, and `Last-Modified`.
- Provide a live web monitoring dashboard and JSON API backed by real proxy metrics.
- Demonstrate end-to-end Client -> Proxy -> Origin Server communication across three separate laptops.

---

## 4. Three-Laptop Architecture

```text
+--------------------------+        HTTP Request         +-------------------------------+      Cache MISS / Stale      +------------------------------+
|  Laptop 2: CLIENT        | --------------------------> |  Laptop 1: C++ PROXY SERVER   | -------------------------> |  Laptop 3: ORIGIN SERVER     |
|  (curl / Web Browser)    | <-------------------------- |  Port: 8080                   | <------------------------- |  Python HTTP Server          |
|  - Sends /hello, /about  |   HIT (from RAM) or MISS    |  - 8 Worker Threads           |   HTTP Response + Headers  |  Port: 9000                  |
|  - Opens Dashboard UI    |                             |  - FIFO Bounded Queue (100)   |                            |  - Serves HTML & JSON routes |
+--------------------------+                             |  - O(1) LRU Cache (64 MB)     |                            |  - Logs every origin hit     |
                                                         |  - Monitoring UI & /api/stats |                            +------------------------------+
                                                         +-------------------------------+
```

---

## 5. Technologies Used

- **Backend Proxy Engine:** C++17, POSIX Sockets (`sys/socket.h`), `pthread`, GNU Make (`g++`)
- **Custom Origin Server:** Python 3 (`http.server.ThreadingHTTPServer`)
- **Monitoring Dashboard & Mini-Browser:** HTML5, CSS3, Vanilla JavaScript, Chart.js (optional CDN; metric cards & cache table work offline too)
- **Testing & Benchmarking:** Custom C++ unit test suite (`test_runner`), Python end-to-end integration tests (`scripts/integration_test.py`), Python benchmark runner (`benchmarks/benchmark.py`)

---

## 6. Core Algorithms & Data Structures

1. **LRU Cache (`O(1)` Lookup, Insert, Eviction):**
   - `std::list` (doubly linked list) stores cache entries in recency order (front = MRU, back = LRU).
   - `std::unordered_map` maps normalized URL keys (`http://host:port/path`) to list iterators.
   - Evicts from the back when `max_cache_entries` or `max_cache_memory_mb` is exceeded.
2. **LFU Cache (Optional Runtime Policy):**
   - Frequency buckets (`freq_map_`) and `min_freq_` pointer for $O(1)$ frequency-based eviction.
3. **FIFO Request Queue (`BoundedQueue`):**
   - Thread-safe `std::queue` guarded by `std::mutex` and two `std::condition_variable`s (`cv_not_empty_`, `cv_not_full_`).
   - Returns HTTP `503 Service Unavailable` when full beyond `queue_timeout_ms`.
4. **Worker Thread Pool (`ThreadPool`):**
   - Fixed pool of `8` worker threads pulling tasks in FIFO order.
5. **TTL Freshness & Conditional Revalidation (`CacheFreshness`):**
   - Parses `Cache-Control: s-maxage` / `max-age` and `Expires`; falls back to `default_ttl_seconds`.
   - On expired entries with `ETag` or `Last-Modified`, sends `If-None-Match` / `If-Modified-Since` and handles `304 Not Modified`.

---

## 7. Module Descriptions

| Module | Files | Responsibility |
|--------|-------|----------------|
| **Proxy Server** | `backend/src/proxy_server.cpp`, `backend/include/proxy_server.hpp` | Socket accept loop, concurrency limits, request routing, origin access control, cache workflow, response headers (`X-Proxy-Cache`, `X-Response-Time-ms`). |
| **HTTP Parser** | `backend/src/http_parser.cpp`, `backend/include/http_parser.hpp` | Parses HTTP requests/responses, validates versions/methods/ports, normalizes cache keys, decodes chunked bodies, serializes forwarded requests. |
| **Cache Manager** | `backend/src/cache_manager.cpp`, `backend/include/cache_manager.hpp`, `lru_cache.hpp`, `lfu_cache.hpp`, `cache_freshness.hpp` | Thread-safe cache operations, TTL checking, capacity & memory enforcement, LRU/LFU policy switching. |
| **Origin Client** | `backend/src/origin_client.cpp`, `backend/include/origin_client.hpp` | IPv4 TCP connection with timeouts, sends HTTP request, handles `Content-Length`, `HEAD`/`304`/`204` zero-body responses, returns `502`/`504` on errors. |
| **Concurrency** | `backend/src/thread_pool.cpp`, `backend/include/bounded_queue.hpp` | Bounded FIFO queue + 8 worker threads + backpressure metrics. |
| **Monitoring API** | `backend/src/api_handler.cpp`, `backend/src/metrics.cpp` | `/api/stats`, `/api/cache`, `/api/workers`, `/api/health`, `/api/cache/clear`, `/api/cache/policy`, and static dashboard serving. |
| **Origin Server** | `origin-server/server.py`, `origin-server/public/template.html` | Serves `/`, `/hello`, `/about`, `/products`, `/fast`, `/slow`, `/short-ttl`, `/revalidate`, `/uncacheable`, `/large` with clear request logging. |

---

## 8. Project Directory Structure

```text
minor-project/
├── backend/
│   ├── config/proxy.conf        # Proxy, origin, thread pool, and cache configuration
│   ├── include/                 # C++17 headers
│   ├── src/                     # C++17 implementation files
│   ├── tests/test_runner.cpp    # Unit & concurrency test suite (8 suites)
│   └── Makefile
├── origin-server/
│   ├── server.py                # Custom Python HTTP origin server (port 9000)
│   └── public/template.html     # Origin HTML template
├── frontend/
│   ├── index.html               # Monitoring dashboard & Mini-Browser UI
│   ├── css/styles.css
│   └── js/app.js
├── benchmarks/
│   ├── benchmark.py             # Python MISS vs HIT benchmark tool
│   └── results/                 # Generated JSON & Markdown benchmark reports
├── scripts/
│   ├── integration_test.py      # End-to-end automated verification (Tests 1-6)
│   └── mock_origin.py           # Legacy mock origin script
├── docs/
└── README.md
```

---

## 9. Build Instructions (WSL / Linux)

```bash
cd /mnt/c/Users/janag/Documents/LAB_4/minor-project/backend
make clean
make
```

This builds `backend/bin/proxy_server` and `backend/bin/load_balancer`.

---

## 10. Configuration

Edit `backend/config/proxy.conf` (or pass environment variables / CLI arguments):

```ini
port = 8080
bind_address = 0.0.0.0
origin_host = <LAPTOP3_IP>
origin_port = 9000
allow_external_origins = false
worker_threads = 8
max_queue_size = 100
max_cache_entries = 1000
max_cache_memory_mb = 64
default_ttl_seconds = 60
```

Environment variables (`ORIGIN_HOST`, `ORIGIN_PORT`, `PROXY_PORT`, `WORKER_THREADS`, `CACHE_LIMIT_MB`) and CLI flags (`-p`, `--origin-host`, `--origin-port`, `-t`, `--policy`) override `proxy.conf`.

---

## 11. Three-Laptop Execution Instructions

All three laptops must be connected to the same Wi-Fi / LAN subnet. Find IPv4 addresses using `ipconfig` (Windows) or `hostname -I` (Linux).

### Step 1: Laptop 3 – Origin Server (`0.0.0.0:9000`)

```bash
cd origin-server
python3 server.py 9000
```
*(On Windows PowerShell: `python origin-server\server.py 9000`)*

### Step 2: Laptop 1 – C++ Proxy Server (`0.0.0.0:8080`)

Inside WSL Ubuntu:
```bash
cd /mnt/c/Users/janag/Documents/LAB_4/minor-project/backend
./bin/proxy_server -p 8080 --origin-host <LAPTOP3_IP> --origin-port 9000
```

> **Windows Firewall & WSL2 Port Forwarding Note:**  
> Because `proxy_server` runs inside WSL2 on Windows, external laptops reach Laptop 1's Windows Wi-Fi IP (`<LAPTOP1_IP>`), which must forward port `8080` to the WSL IP (found via `wsl hostname -I`) and allow inbound TCP port `8080` in Windows Defender Firewall (and port `9000` on Laptop 3).  
> On Laptop 1 (Administrator PowerShell):
> ```powershell
> $wslIp = (wsl hostname -I).Trim().Split(" ")[0]
> netsh interface portproxy delete v4tov4 listenport=8080 listenaddress=0.0.0.0
> netsh interface portproxy add v4tov4 listenport=8080 listenaddress=0.0.0.0 connectport=8080 connectaddress=$wslIp
> New-NetFirewallRule -DisplayName "Proxy Server 8080" -Direction Inbound -Protocol TCP -LocalPort 8080 -Action Allow
> ```
> On Laptop 3 (Administrator PowerShell):
> ```powershell
> New-NetFirewallRule -DisplayName "Origin Server 9000" -Direction Inbound -Protocol TCP -LocalPort 9000 -Action Allow
> ```

### Step 3: Laptop 2 – Client Requests & Dashboard

**Option A – Direct Gateway Requests (Browser or `curl`):**
```bash
# 1st request -> Cache MISS (Laptop 3 logs the request)
curl -i http://<LAPTOP1_IP>:8080/hello

# 2nd request -> Cache HIT (Laptop 3 receives NO new request)
curl -i http://<LAPTOP1_IP>:8080/hello

# Different resource -> Cache MISS
curl -i http://<LAPTOP1_IP>:8080/about
```

**Option B – Standard HTTP Proxy Mode (`-x`):**
```bash
curl -i -x http://<LAPTOP1_IP>:8080 http://<LAPTOP3_IP>:9000/
curl -i -x http://<LAPTOP1_IP>:8080 http://<LAPTOP3_IP>:9000/hello
```

**Option C – Monitoring Dashboard & Mini-Browser:**
Open `http://<LAPTOP1_IP>:8080/` in Chrome/Edge on Laptop 1 or Laptop 2 to view live cache hits, misses, hit ratio, origin requests, memory used, capacity, entries, evictions, active workers, queue length, average response time, and errors.

---

## 12. Testing Instructions

### C++ Unit & Concurrency Tests (8 Suites)
```bash
cd /mnt/c/Users/janag/Documents/LAB_4/minor-project/backend
make test
```

### End-to-End Integration Tests (Tests 1–6 + Security + APIs)
```bash
cd /mnt/c/Users/janag/Documents/LAB_4/minor-project
python3 scripts/integration_test.py
```

---

## 13. Performance Evaluation

Run the benchmark script against a running proxy + origin (or self-contained via `--spawn-local`):

```bash
python3 benchmarks/benchmark.py --proxy-host <LAPTOP1_IP> --proxy-port 8080 --requests 100 --concurrency 8
```

### Measured Local Benchmark Results (`100 requests`, `8 concurrent client threads`)

| Phase | Requests | Avg Latency (ms) | P95 Latency (ms) | Throughput (req/s) | Cache Hits | Cache Misses | Hit Ratio (%) | Origin Requests |
|-------|----------|------------------|------------------|--------------------|------------|--------------|---------------|-----------------|
| Cold Cache (MISS) | 100 | 13.81 | 5.021 | 94.87 | 0 | 100 | 0.0 | 100 |
| Warm Cache (HIT - `/hello`) | 100 | 3.21 | 5.593 | 2155.13 | 100 | 0 | 100.0 | 0 |
| Warm Cache (HIT - `/slow` 200ms origin) | 50 | 2.69 | 4.001 | 2241.39 | 50 | 0 | 100.0 | 0 |

- Single `/slow` (200 ms simulated origin delay) MISS latency: **`201.529 ms`**
- Warm `/slow` average HIT latency: **`2.69 ms`** (`0` origin requests)
- **Test Condition & Limitations:** Measured over loopback in WSL2; real three-laptop Wi-Fi latency will be higher for MISSes, making the Cache HIT speedup even more pronounced.

---

## 14. Security & Error Handling

- **Open-Proxy Restriction:** By default (`allow_external_origins = false`), the proxy refuses forwarding to external internet hosts with `403 Forbidden`, permitting only the configured origin and local/LAN IP ranges (`127.0.0.0/8`, `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`).
- **Timeouts & Size Caps:** `socket_timeout_seconds = 10`, `max_request_size_bytes = 2 MB`, `max_response_size_bytes = 20 MB`, `max_concurrent_connections = 250`.
- **Backpressure:** Full queue beyond `queue_timeout_ms` returns `503 Service Unavailable`.
- **Graceful Shutdown:** Handles `SIGINT`/`SIGTERM`, ignores `SIGPIPE`, stops accepting new connections, and joins all worker threads cleanly.

---

## 15. Limitations & Future Enhancements

- **Limitations:** Plain HTTP only (`CONNECT` / HTTPS tunneling returns `501 Not Implemented`); one HTTP request per TCP connection (`Connection: close`); cache is stored in RAM (non-persistent across proxy restarts); `Vary` header caching is not implemented.
- **Future Enhancements:** Persistent disk-backed cache, HTTP keep-alive connection pooling to origin, `Vary` header support, and HTTPS/TLS termination.

---

## 16. Team Responsibilities (Suggested Split)

- **Member 1:** Core C++ Networking, Socket Server, HTTP Parser, Origin Forwarding (`proxy_server.cpp`, `http_parser.cpp`, `origin_client.cpp`).
- **Member 2:** Caching Engine, LRU/LFU Policies, TTL & ETag Revalidation (`cache_manager.cpp`, `lru_cache.hpp`, `cache_freshness.hpp`).
- **Member 3:** Thread Pool, Bounded FIFO Queue, Metrics Engine & Monitoring Dashboard (`thread_pool.cpp`, `bounded_queue.hpp`, `frontend/`).
- **Member 4:** Custom Python Origin Server, Integration Tests, Benchmarks & Three-Laptop Deployment (`origin-server/`, `benchmarks/`, `scripts/`).
