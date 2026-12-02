# HTTP Proxy Server with Caching

A clean, undergraduate-level **C++17 TCP HTTP Proxy Server** with an **$O(1)$ in-memory LRU Cache**, **8-worker Producer-Consumer Thread Pool**, **100-slot Bounded FIFO Queue**, **Python 3 Origin Server**, and **Simplified Monitoring Dashboard**, designed for a **three-laptop LAN demonstration**.

---

## 1. Problem Statement

Without a caching proxy server:
1. Every repeated client HTTP `GET` request travels over the network to the origin server.
2. The origin server wastes CPU and bandwidth regenerating identical responses.
3. Network latency increases for clients when fetching the same resource repeatedly.
4. High client concurrency without a bounded queue can overload the server.

---

## 2. Project Objectives

- Act as an intermediary TCP proxy between clients and an origin server for plain HTTP `GET` requests.
- Return fresh cached responses directly from RAM (**Cache HIT**, `X-Proxy-Cache: HIT`) without contacting the origin server.
- Forward **Cache MISS** and expired requests (`X-Proxy-Cache: MISS`) to the origin server over TCP and store eligible responses.
- Manage cache memory (`64 MB`) and entry count (`1,000`) using **LRU (Least Recently Used)** eviction.
- Process multiple simultaneous client requests safely using **8 worker threads** and a **100-slot FIFO queue**.

---

## 3. Requirements

### Functional Requirements
- Accept incoming TCP client connections on `0.0.0.0:8080`.
- Parse and validate HTTP `GET` request lines, headers, host, port, and resource path.
- Compute a normalized cache key (`http://<host>:<port><path>`).
- Serve fresh cached responses on HIT; fetch from origin on MISS or TTL expiration.
- Respect `Cache-Control: no-store` and `private` directives (do not cache).
- Expose basic monitoring statistics and cache entries via JSON API and a lightweight browser dashboard.

### Non-Functional Requirements
- **Concurrency:** Producer-consumer model with fixed `8` worker threads and `100` queue capacity; HTTP `503` backpressure on queue timeout (`2000 ms`).
- **Thread Safety:** Mutexes and condition variables protect shared queue and cache state; cache mutex is never held during network I/O.
- **Fault Tolerance:** Socket timeouts (`10 s`), `400` on malformed requests, `405` on non-GET methods, `403` open-proxy restriction to configured origin/LAN, `502`/`504` when origin is unreachable, and graceful `SIGINT`/`SIGTERM` shutdown.
- **Offline Operation:** Works on a local LAN/Wi-Fi without internet access.

---

## 4. Four-Subsystem Architecture

| Subsystem | Responsibility | Implementation Files |
|---|---|---|
| **E1 — Request Handling** | Socket create/bind/listen/accept, HTTP `GET` parsing, validation, response sending | `backend/src/proxy_server.cpp`, `backend/src/http_parser.cpp`, `backend/src/api_handler.cpp` |
| **E2 — Cache Management** | O(1) LRU cache (`std::unordered_map` + `std::list`), 64 MB / 1,000 entry limits, 60 s default TTL | `backend/include/lru_cache.hpp`, `backend/src/cache_manager.cpp`, `backend/include/cache_freshness.hpp`, `backend/include/cache_entry.hpp` |
| **E3 — Origin Communication** | IPv4 TCP connection to Origin Server, HTTP `GET` forwarding, `Content-Length` / chunked response reading, `502`/`504` handling | `backend/src/origin_client.cpp` |
| **E4 — Concurrency & Reliability** | Producer-consumer `BoundedQueue` (FIFO, cap 100), 8-worker `ThreadPool`, mutexes, condition variables, `503` overload rejection | `backend/include/bounded_queue.hpp`, `backend/src/thread_pool.cpp`, `backend/src/metrics.cpp` |

---

## 5. Three-Laptop Deployment Architecture

```text
+---------------------------+     HTTP GET / TCP      +-------------------------------+     Cache MISS (TCP)     +----------------------------+
|  Laptop 1 — Client        | ----------------------> |  Laptop 2 — Proxy Server      | -----------------------> |  Laptop 3 — Origin Server  |
|  Browser or curl          | <---------------------- |  C++17 on 0.0.0.0:8080        | <----------------------- |  Python on 0.0.0.0:9000    |
|  Sends GET requests &     |   X-Proxy-Cache: HIT    |  - Bounded FIFO Queue (100)   |   HTTP Response + TTL    |  Serves HTML, text & JSON  |
|  views Dashboard UI       |   or X-Proxy-Cache: MISS|  - 8 Worker Threads           |                          |  Logs every origin request |
+---------------------------+                         |  - 64 MB / 1000-entry LRU     |                          +----------------------------+
                                                      +-------------------------------+
```

---

## 6. Cache HIT and MISS Workflow

### Sequence Diagram

```text
Client (Laptop 1)           Proxy (Laptop 2 :8080)              Origin (Laptop 3 :9000)
       |                              |                                    |
       |--- GET /hello -------------->|                                    |
       |                              | [Queue -> Worker -> LRU Lookup]    |
       |                              | MISS (not in cache / expired)      |
       |                              |--- GET /hello -------------------->|
       |                              |<-- 200 OK (max-age=60) ------------|
       |                              | [Insert into LRU Cache]            |
       |<-- 200 OK (X-Proxy-Cache: MISS)                                   |
       |                              |                                    |
       |--- GET /hello -------------->|                                    |
       |                              | [Queue -> Worker -> LRU HIT]       |
       |<-- 200 OK (X-Proxy-Cache: HIT)   (Origin NOT contacted!)          |
```

### Flow Diagram

```text
Accept TCP Socket -> Push to Bounded FIFO Queue (100)
                       |-- Full > 2000 ms --> HTTP 503 Service Unavailable
                       v
                  Worker Thread (1 of 8) Pops Task
                       |
                       v
                  Parse & Validate HTTP GET
                       |-- Malformed --> HTTP 400 | Non-GET --> HTTP 405 | External --> HTTP 403
                       v
                  LRU Cache Lookup (cache_mutex locked briefly)
                       |-- Fresh HIT  --> Move to MRU front -> Unlock -> Send X-Proxy-Cache: HIT
                       |-- MISS/Expired -> Unlock -> TCP Fetch Origin -> Cache if eligible -> Send X-Proxy-Cache: MISS
```

---

## 7. LRU Algorithm & Synchronization

### LRU Data Structures (`backend/include/lru_cache.hpp`)
- **`std::list<std::pair<std::string, CacheEntry>>`**: doubly linked list keeping recency order (**front = Most Recently Used**, **back = Least Recently Used**).
- **`std::unordered_map<std::string, list::iterator>`**: hash map giving **$O(1)$ average lookup**, **$O(1)$ promotion** (`std::list::splice`), and **$O(1)$ eviction** (`pop_back`).

### LRU Pseudocode

```text
lookup(key):
    lock(cache_mutex)
    if key not in map:
        miss_count += 1
        unlock(cache_mutex)
        return MISS
    node = map[key]
    if now - node.creation_time >= node.ttl_seconds:
        erase node from list and map
        current_memory -= node.memory_bytes
        miss_count += 1
        unlock(cache_mutex)
        return MISS
    move node to front of list (MRU)
    hit_count += 1
    copy = node.entry
    unlock(cache_mutex)
    return HIT, copy

insert(key, entry):
    lock(cache_mutex)
    if key in map:
        remove existing node and subtract its memory
    while entry_count >= 1000 or (current_memory + entry.size > 64 MB):
        evict back node of list (LRU) and subtract its memory
    push_front(key, entry) and store iterator in map
    current_memory += entry.memory_bytes
    unlock(cache_mutex)
```

### Thread Pool & Synchronization (`bounded_queue.hpp`, `thread_pool.cpp`)
- **Producer (Accept Thread)** pushes accepted `client_fd` sockets into `BoundedQueue` (`std::mutex` + `cv_not_full_`).
- **Consumers (`8` Worker Threads)** wait on `cv_not_empty_`, pop one connection at a time, process it end-to-end, and loop back.
- **No Deadlocks:** `cache_mutex` is locked only for fast in-memory hash/list operations and is always released before reading/writing network sockets.

---

## 8. Default Configuration (`backend/config/proxy.conf`)

| Parameter | Default Value |
|---|---|
| Proxy Port | `8080` |
| Origin Port | `9000` |
| Worker Threads | `8` |
| Pending Queue Capacity | `100` |
| Cache Policy | `LRU` only |
| Cache Memory Limit | `64 MB` |
| Maximum Cache Entries | `1000` |
| Default TTL | `60 seconds` |
| Max Concurrent Connections | `250` |
| Queue Timeout | `2000 ms` |
| Socket Timeout | `10 seconds` |
| Protocol / Primary Method | Plain HTTP over TCP / `GET` |

---

## 9. Source-Code Folder Structure

```text
minor-project/
├── backend/
│   ├── Makefile                    # Builds proxy_server and test_runner
│   ├── config/proxy.conf           # Runtime configuration
│   ├── docs/quick_start.md         # Quick-start commands
│   ├── include/                    # C++17 headers (config, http_parser, lru_cache, cache_manager, cache_freshness, cache_entry, bounded_queue, thread_pool, origin_client, api_handler, metrics, proxy_server)
│   ├── src/                        # C++17 implementations
│   └── tests/test_runner.cpp       # 6 unit/concurrency test suites
├── origin-server/
│   ├── server.py                   # Python HTTP Origin Server (0.0.0.0:9000)
│   └── public/template.html        # HTML page template
├── frontend/
│   ├── index.html                  # Simplified Monitoring Dashboard & Request Tester
│   ├── css/styles.css
│   └── js/app.js
├── benchmarks/
│   ├── benchmark.py                # HIT vs MISS performance benchmark script
│   └── results/latest_benchmark.*  # Measured benchmark output
├── scripts/
│   └── integration_test.py         # End-to-end automated verification script
├── docs/
│   ├── architecture.md
│   └── algorithms.md
└── README.md
```

---

## 10. Compilation Instructions (Ubuntu / WSL)

```bash
cd /mnt/c/Users/janag/Documents/LAB_4/minor-project/backend
make clean
make
```

This produces `backend/bin/proxy_server`.

---

## 11. Step-by-Step Three-Laptop Setup

Connect all three laptops to the **same Wi-Fi or hotspot**. Find IPv4 addresses with `ipconfig` (Windows) or `hostname -I` (Linux).

### 1. Laptop 3 — Origin Server (`0.0.0.0:9000`)
```bash
cd origin-server
python3 server.py 9000
```
*(On Windows PowerShell: `python origin-server\server.py 9000`. If Windows Firewall blocks port `9000`, allow it in Administrator PowerShell: `New-NetFirewallRule -DisplayName "Origin 9000" -Direction Inbound -Protocol TCP -LocalPort 9000 -Action Allow`.)*

### 2. Laptop 2 — C++ Proxy Server (`0.0.0.0:8080`, WSL/Ubuntu)
```bash
cd /mnt/c/Users/janag/Documents/LAB_4/minor-project/backend
./bin/proxy_server -p 8080 --origin-host <LAPTOP3_IP> --origin-port 9000
```
*(If Laptop 2 uses Windows + WSL2, forward Windows port `8080` to the WSL IP and allow port `8080` in Administrator PowerShell:)*
```powershell
$wslIp = (wsl hostname -I).Trim().Split(" ")[0]
netsh interface portproxy delete v4tov4 listenport=8080 listenaddress=0.0.0.0
netsh interface portproxy add v4tov4 listenport=8080 listenaddress=0.0.0.0 connectport=8080 connectaddress=$wslIp
New-NetFirewallRule -DisplayName "Proxy 8080" -Direction Inbound -Protocol TCP -LocalPort 8080 -Action Allow
```

### 3. Laptop 1 — Client Requests & Dashboard
```bash
# 1st request -> X-Proxy-Cache: MISS (Laptop 3 logs the request)
curl -i http://<LAPTOP2_IP>:8080/hello

# 2nd request -> X-Proxy-Cache: HIT (Laptop 3 logs NOTHING new)
curl -i http://<LAPTOP2_IP>:8080/hello

# Different resources
curl -i http://<LAPTOP2_IP>:8080/about
curl -i http://<LAPTOP2_IP>:8080/products
curl -i -x http://<LAPTOP2_IP>:8080 http://<LAPTOP3_IP>:9000/
```
Open `http://<LAPTOP2_IP>:8080/` in any browser on Laptop 1 or Laptop 2 to see the live **Dashboard**, **Request Tester**, and **Cache Entries** table.

---

## 12. Testing & Benchmark Instructions

### Unit Tests (6 Suites)
```bash
cd /mnt/c/Users/janag/Documents/LAB_4/minor-project/backend
make test
```

### End-to-End Integration Tests
```bash
cd /mnt/c/Users/janag/Documents/LAB_4/minor-project
python3 scripts/integration_test.py
```

### Performance Benchmark
```bash
python3 benchmarks/benchmark.py --spawn-local --requests 100 --concurrency 8
# Or against Laptop 2 across LAN:
python3 benchmarks/benchmark.py --proxy-host <LAPTOP2_IP> --proxy-port 8080 --requests 100 --concurrency 8
```

### Actual Measured Benchmark Results (WSL Loopback, 100 Requests, 8 Concurrent Client Threads)

| Phase | Requests | Avg Latency (ms) | P95 Latency (ms) | Throughput (req/s) | Cache Hits | Cache Misses | Hit Ratio (%) | Origin Requests |
|-------|----------|------------------|------------------|--------------------|------------|--------------|---------------|-----------------|
| Cold Cache (MISS) | 100 | 14.225 | 10.082 | 93.39 | 0 | 100 | 0.0 | 100 |
| Warm Cache (HIT - `/hello`) | 100 | 3.394 | 6.778 | 2159.46 | 100 | 0 | 100.0 | 0 |
| Warm Cache (HIT - `/slow` 200ms origin) | 50 | 3.516 | 6.678 | 1842.55 | 50 | 0 | 100.0 | 0 |

- Single `/slow` (200 ms origin delay) MISS latency: **`202.029 ms`**
- Warm `/slow` average HIT latency: **`3.516 ms`** (`0` origin requests)

---

## 13. Limitations

- Supports plain **HTTP `GET`** over TCP only (`POST`, `PUT`, `DELETE` return `405`; HTTPS/`CONNECT` is not supported).
- Uses `Connection: close` per request (one HTTP transaction per TCP connection).
- Cache is stored purely in RAM (non-persistent across proxy restarts).
- Simple TTL freshness only (expired items trigger a fresh origin fetch; no conditional revalidation).

---

## 14. Viva Questions & Answers

1. **Why use a hash map + doubly linked list for LRU?**  
   A hash map alone gives $O(1)$ lookup but cannot track recency order; a linked list alone tracks recency but takes $O(n)$ to search. Combining both gives $O(1)$ lookup, promotion to front, and tail eviction.
2. **Why use a fixed pool of 8 worker threads with a bounded FIFO queue instead of spawning one thread per client?**  
   Creating unbounded threads wastes OS memory and causes context-switching thrashing under high load. A bounded FIFO queue (`100`) with `8` workers bounds memory/CPU usage and returns `503 Service Unavailable` gracefully under overload.
3. **Why must the cache mutex NOT be held during origin network calls?**  
   Origin TCP I/O can take milliseconds to seconds. Holding `cache_mutex` during network I/O would block all other 7 worker threads from serving fast Cache HITs.
4. **How does the proxy avoid serving stale/expired data?**  
   Each `CacheEntry` stores `creation_time` and `ttl_seconds` (from `Cache-Control: max-age`, `Expires`, or default `60 s`). On lookup, if `age >= ttl_seconds`, the entry is removed and treated as a `MISS`, fetching fresh data from the origin.
5. **Why does Laptop 3 show no log entry on a Cache HIT?**  
   Because Laptop 2 serves the response directly from RAM without opening a TCP connection to Laptop 3.
