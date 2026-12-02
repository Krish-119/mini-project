# Algorithms & Synchronization — HTTP Proxy Server with Caching

## 1. LRU (Least Recently Used) Cache Replacement

### Data Structures (`backend/include/lru_cache.hpp`)
- `std::list<std::pair<std::string, CacheEntry>> items_` — doubly linked list storing cached items in recency order:
  - **Front (`items_.begin()`):** Most Recently Used (MRU)
  - **Back (`--items_.end()`):** Least Recently Used (LRU)
- `std::unordered_map<std::string, std::list<Item>::iterator> map_` — hash map from normalized URL key (e.g., `http://192.168.1.30:9000/hello`) to its node iterator in `items_`.

### Complexity
- **Lookup:** $O(1)$ average time (`map_.find` + `items_.splice`).
- **Insertion:** $O(1)$ average time (`items_.push_front` + `map_[key]`).
- **Eviction:** $O(1)$ time (`items_.pop_back` + `map_.erase`).

### Pseudocode

```text
FUNCTION cache_lookup(key):
    LOCK(cache_mutex)
    IF key NOT IN map:
        miss_count++
        UNLOCK(cache_mutex)
        RETURN MISS

    node = map[key]
    IF current_time - node.creation_time >= node.ttl_seconds:
        REMOVE node from list and map
        subtract node.memory_bytes from total_memory
        miss_count++
        UNLOCK(cache_mutex)
        RETURN MISS

    MOVE node to front of list (MRU)
    hit_count++
    copy = node.entry
    UNLOCK(cache_mutex)
    RETURN HIT, copy

FUNCTION cache_insert(key, entry):
    LOCK(cache_mutex)
    IF key IN map:
        REMOVE old node and subtract its memory_bytes

    WHILE entry_count >= max_entries OR (total_memory + entry.size > max_memory_bytes):
        victim = back of list (LRU)
        REMOVE victim from list and map
        subtract victim.memory_bytes from total_memory
        eviction_count++

    PUSH (key, entry) to front of list (MRU)
    map[key] = front iterator
    ADD entry.memory_bytes to total_memory
    UNLOCK(cache_mutex)
```

---

## 2. Freshness & TTL Handling (`backend/include/cache_freshness.hpp`)

- **Cacheability:** Only `GET` requests without `Cache-Control: no-store` and `200 OK` / `301` origin responses without `Cache-Control: no-store` or `private` are cached.
- **TTL Calculation:** Reads `Cache-Control: max-age=<N>` (or `s-maxage`), otherwise `Expires`, otherwise falls back to `default_ttl_seconds = 60`.
- **Expiration:** When an entry's age reaches `ttl_seconds`, it is treated as a **MISS**, evicted, and fetched fresh from the Origin Server over TCP.

---

## 3. Producer-Consumer Thread Pool & FIFO Queue (`bounded_queue.hpp`, `thread_pool.cpp`)

- **Producer (Main Thread):** Accepts TCP sockets and pushes tasks into `BoundedQueue` (`capacity = 100`). If the queue stays full longer than `queue_timeout_ms` (`2000 ms`), `try_push` returns `false` and the proxy responds with **HTTP 503 Service Unavailable**.
- **Consumers (8 Worker Threads):** Each worker blocks on `cv_not_empty_` inside `BoundedQueue::pop()` until a task is available, handles one client connection completely, updates metrics, and returns to wait for the next queued task.
- **Synchronization Safety:**
  - `queue_mutex_` + `cv_not_empty_` / `cv_not_full_` protect queue operations.
  - `cache_mutex_` in `CacheManager` protects only in-memory LRU map/list updates and is **never held** while waiting on client or origin TCP sockets (preventing head-of-line blocking and deadlocks).
