# Architecture — HTTP Proxy Server with Caching

## 1. Four-Subsystem Architecture

The C++17 proxy server is organized into four clean, student-friendly subsystems:

| Subsystem | Role | Files |
|---|---|---|
| **E1 — Request Handling** | TCP socket accept, HTTP GET request parsing, validation, response serialization | `proxy_server.cpp`, `http_parser.cpp`, `api_handler.cpp` |
| **E2 — Cache Management** | O(1) LRU cache (`std::unordered_map` + `std::list`), memory/entry caps, simple TTL expiration | `lru_cache.hpp`, `cache_manager.cpp`, `cache_freshness.hpp`, `cache_entry.hpp` |
| **E3 — Origin Communication** | IPv4 TCP connection to Origin Server, request forwarding, timeouts, `502`/`504` error handling | `origin_client.cpp` |
| **E4 — Concurrency & Reliability** | Producer-consumer model with 100-slot bounded FIFO queue, 8 worker threads, mutexes, condition variables, `503` overload protection | `bounded_queue.hpp`, `thread_pool.cpp`, `metrics.cpp` |

---

## 2. Three-Laptop Deployment Architecture

```text
+---------------------------+     HTTP GET / TCP      +-------------------------------+     Cache MISS (TCP)     +----------------------------+
|  Laptop 1 — Client        | ----------------------> |  Laptop 2 — Proxy Server      | -----------------------> |  Laptop 3 — Origin Server  |
|  curl / Web Browser       | <---------------------- |  C++17 on 0.0.0.0:8080        | <----------------------- |  Python on 0.0.0.0:9000    |
|  Sends requests &         |   X-Proxy-Cache: HIT    |  - Bounded FIFO Queue (100)   |   HTTP Response + TTL    |  Serves HTML, text & JSON  |
|  views Dashboard UI       |   or X-Proxy-Cache: MISS|  - 8 Worker Threads           |                          |  Logs every origin hit     |
+---------------------------+                         |  - 64 MB / 1000-entry LRU     |                          +----------------------------+
                                                      +-------------------------------+
```

---

## 3. Sequence Diagram (Cache MISS vs Cache HIT)

```text
Client (Laptop 1)           Proxy (Laptop 2 :8080)              Origin (Laptop 3 :9000)
       |                              |                                    |
       |--- GET /hello -------------->|                                    |
       |                              | [Queue -> Worker -> LRU Lookup]    |
       |                              | Cache MISS                         |
       |                              |--- GET /hello -------------------->|
       |                              |<-- 200 OK (max-age=60) ------------|
       |                              | [Insert into LRU Cache]            |
       |<-- 200 OK (X-Proxy-Cache: MISS)                                   |
       |                              |                                    |
       |--- GET /hello -------------->|                                    |
       |                              | [Queue -> Worker -> LRU HIT]       |
       |<-- 200 OK (X-Proxy-Cache: HIT)   (No Origin TCP Connection!)      |
```

---

## 4. Request Flowchart

```text
Accept TCP Socket
       |
       v
Bounded FIFO Queue (capacity = 100, timeout = 2000 ms)
  |-- Full after timeout --> Send HTTP 503 & Close
  v
Worker Thread (pool of 8 threads)
       |
       v
Parse & Validate HTTP GET Request
  |-- Malformed / Invalid --> Send HTTP 400
  |-- Non-GET Method      --> Send HTTP 405
  |-- Disallowed Host     --> Send HTTP 403
  v
Lookup Normalized Key in LRU Cache (mutex locked briefly)
  |-- HIT (Present & Fresh) -----> Promote to MRU -> Unlock -> Send X-Proxy-Cache: HIT
  |-- MISS (Absent or Expired) --> Unlock -> Connect to Origin over TCP
                                         |
                                         v
                               Receive Origin Response
                                 |-- Eligible 200 OK --> Lock -> Insert (evict LRU if full) -> Unlock
                                 v
                               Send Response to Client (X-Proxy-Cache: MISS or ORIGIN_ERROR)
```
