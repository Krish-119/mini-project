#!/usr/bin/env python3
"""
End-to-End Integration Test Suite (Tests 1-6 + Security + Dashboard APIs)
Runs against the compiled C++ proxy_server and Python origin-server/server.py.
"""

import http.client
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ORIGIN_SCRIPT = os.path.join(ROOT_DIR, "origin-server", "server.py")
PROXY_BIN = os.path.join(ROOT_DIR, "backend", "bin", "proxy_server")
BACKEND_DIR = os.path.join(ROOT_DIR, "backend")


def wait_port(host: str, port: int, timeout: float = 5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection((host, port), timeout=0.5):
                return
        except OSError:
            time.sleep(0.1)
    raise RuntimeError(f"Timed out waiting for {host}:{port}")


def raw_http(host: str, port: int, payload: bytes) -> bytes:
    with socket.create_connection((host, port), timeout=5.0) as s:
        s.sendall(payload)
        chunks = []
        while True:
            data = s.recv(65536)
            if not data:
                break
            chunks.append(data)
        return b"".join(chunks)


def http_get_proxy(proxy_host: str, proxy_port: int, path_or_abs_url: str, method: str = "GET"):
    conn = http.client.HTTPConnection(proxy_host, proxy_port, timeout=5)
    conn.request(method, path_or_abs_url)
    resp = conn.getresponse()
    body = resp.read()
    headers = {k.lower(): v for k, v in resp.getheaders()}
    conn.close()
    return resp.status, headers, body


def start_origin(port: int):
    return subprocess.Popen(
        [sys.executable, ORIGIN_SCRIPT, str(port)],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )


def start_proxy(port: int, origin_port: int, config_path: str):
    return subprocess.Popen(
        [PROXY_BIN, "-c", config_path, "-p", str(port), "--origin-host", "127.0.0.1", "--origin-port", str(origin_port)],
        cwd=BACKEND_DIR,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )


def run_suite():
    origin_port = 19001
    proxy_port = 18081

    origin_proc = start_origin(origin_port)
    wait_port("127.0.0.1", origin_port)
    proxy_proc = start_proxy(proxy_port, origin_port, os.path.join(BACKEND_DIR, "config", "proxy.conf"))
    wait_port("127.0.0.1", proxy_port)

    try:
        print("=== Running Integration Tests 1-5 + API + Security ===")

        # Dashboard static HTML
        st, _, body = http_get_proxy("127.0.0.1", proxy_port, "/")
        assert st == 200 and b"HTTP Proxy Server with Caching" in body, f"Dashboard load failed: {st}"
        print("[PASS] Dashboard UI served on /")

        # Explicit proxy request for Origin /
        st, hdrs, body = http_get_proxy("127.0.0.1", proxy_port, f"http://127.0.0.1:{origin_port}/")
        assert st == 200 and b"Origin Server" in body, f"Origin / via proxy failed: {st}"
        assert hdrs.get("x-proxy-cache") == "MISS", f"Expected MISS for Origin /, got {hdrs.get('x-proxy-cache')}"
        print("[PASS] Explicit proxy request to Origin / forwarded (not hijacked by dashboard)")

        # Stats before Test 1
        _, _, stats_raw = http_get_proxy("127.0.0.1", proxy_port, "/api/stats")
        origin_before = json.loads(stats_raw)["origin_requests"]

        # Test 1: First request /hello -> MISS
        st, hdrs, body = http_get_proxy("127.0.0.1", proxy_port, "/hello")
        assert st == 200 and b"Hello Route (/hello)" in body
        assert hdrs.get("x-proxy-cache") == "MISS", f"Test 1 expected MISS, got {hdrs.get('x-proxy-cache')}"
        _, _, stats_raw = http_get_proxy("127.0.0.1", proxy_port, "/api/stats")
        origin_after_miss = json.loads(stats_raw)["origin_requests"]
        assert origin_after_miss == origin_before + 1, "Origin must be contacted once on MISS"
        print("[PASS] Test 1: First request /hello -> MISS (origin contacted)")

        # Test 2: Second request /hello -> HIT (same cache key via -x absolute URL too!)
        st, hdrs, body2 = http_get_proxy("127.0.0.1", proxy_port, f"http://127.0.0.1:{origin_port}/hello")
        assert st == 200 and body2 == body
        assert hdrs.get("x-proxy-cache") == "HIT", f"Test 2 expected HIT, got {hdrs.get('x-proxy-cache')}"
        _, _, stats_raw = http_get_proxy("127.0.0.1", proxy_port, "/api/stats")
        origin_after_hit = json.loads(stats_raw)["origin_requests"]
        assert origin_after_hit == origin_after_miss, "Origin must NOT be contacted on HIT"
        print("[PASS] Test 2: Second request /hello -> HIT (origin not contacted)")

        # Mini-browser /proxy?url=... endpoint hits same cache
        encoded = urllib.parse.quote(f"http://127.0.0.1:{origin_port}/hello", safe="")
        st, hdrs, _ = http_get_proxy("127.0.0.1", proxy_port, f"/proxy?url={encoded}")
        assert st == 200 and hdrs.get("x-proxy-cache") == "HIT", f"Mini-browser proxy expected HIT, got {hdrs.get('x-proxy-cache')}"
        print("[PASS] Mini-Browser /proxy?url=... shares cache HIT")

        # HEAD request should return immediately with empty body
        t0 = time.time()
        st, hdrs, hbody = http_get_proxy("127.0.0.1", proxy_port, "/products", method="HEAD")
        elapsed = time.time() - t0
        assert st == 200 and hbody == b"" and elapsed < 2.0, f"HEAD failed: status={st} len={len(hbody)} t={elapsed}"
        print(f"[PASS] HEAD /products returned cleanly in {elapsed*1000:.2f} ms")

        # Test 3: Different resource /about -> MISS
        st, hdrs, body = http_get_proxy("127.0.0.1", proxy_port, "/about")
        assert st == 200 and b"About the Project (/about)" in body
        assert hdrs.get("x-proxy-cache") == "MISS", f"Test 3 expected MISS, got {hdrs.get('x-proxy-cache')}"
        print("[PASS] Test 3: Different resource /about -> MISS")

        # Test 4: Simultaneous multiple clients
        errors = []
        results = []
        lock = threading.Lock()

        def worker(idx):
            try:
                path = "/products" if idx % 2 == 0 else "/fast"
                s, h, b = http_get_proxy("127.0.0.1", proxy_port, path)
                with lock:
                    results.append((s, h.get("x-proxy-cache"), len(b)))
            except Exception as e:
                with lock:
                    errors.append(str(e))

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(12)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert not errors and len(results) == 12 and all(r[0] == 200 for r in results), f"Concurrent failed: {errors} {results}"
        print("[PASS] Test 4: 12 simultaneous client requests handled consistently")

        # Test 5: TTL Expiration (/short-ttl has max-age=2)
        st, hdrs, _ = http_get_proxy("127.0.0.1", proxy_port, "/short-ttl")
        assert st == 200 and hdrs.get("x-proxy-cache") == "MISS"
        st, hdrs, _ = http_get_proxy("127.0.0.1", proxy_port, "/short-ttl")
        assert st == 200 and hdrs.get("x-proxy-cache") == "HIT"
        time.sleep(2.3)
        st, hdrs, _ = http_get_proxy("127.0.0.1", proxy_port, "/short-ttl")
        assert st == 200 and hdrs.get("x-proxy-cache") != "HIT", f"Expired entry must not return HIT, got {hdrs.get('x-proxy-cache')}"
        print(f"[PASS] Test 5: Short-TTL expired after 2.3s -> {hdrs.get('x-proxy-cache')}")

        # Security: reject external open-proxy request
        st, hdrs, _ = http_get_proxy("127.0.0.1", proxy_port, "http://example.com/")
        assert st == 403 and hdrs.get("x-proxy-cache") == "BLOCKED", f"Expected 403 BLOCKED, got {st} {hdrs.get('x-proxy-cache')}"
        print("[PASS] Security: External open-proxy request blocked with 403 Forbidden")

        # Error handling: malformed request returns 400
        bad_resp = raw_http("127.0.0.1", proxy_port, b"BADREQUESTLINE\r\n\r\n")
        assert b"400 Bad Request" in bad_resp, f"Expected 400 Bad Request, got {bad_resp[:100]}"
        print("[PASS] Malformed HTTP request handled with 400 Bad Request")

        # Verify /api/stats and /api/workers
        st, _, sraw = http_get_proxy("127.0.0.1", proxy_port, "/api/stats")
        stats = json.loads(sraw)
        for key in ["total_requests", "cache_hits", "cache_misses", "cache_hit_ratio_percent",
                    "origin_requests", "cache_memory_bytes", "cache_capacity_entries",
                    "cache_entries", "cache_evictions", "active_workers", "queue_length",
                    "avg_response_time_ms", "total_errors"]:
            assert key in stats, f"Missing stats key: {key}"
        print(f"[PASS] Monitoring API verified (hits={stats['cache_hits']}, misses={stats['cache_misses']}, ratio={stats['cache_hit_ratio_percent']}%)")

    finally:
        proxy_proc.terminate()
        proxy_proc.wait(timeout=5)

    # Test 6: Cache Capacity & LRU Eviction (small capacity=3 config)
    print("=== Running Integration Test 6 (LRU Capacity Eviction) ===")
    with tempfile.NamedTemporaryFile("w", suffix=".conf", delete=False) as tf:
        tf.write(
            "port = 18082\n"
            "bind_address = 0.0.0.0\n"
            "origin_host = 127.0.0.1\n"
            f"origin_port = {origin_port}\n"
            "worker_threads = 4\n"
            "max_queue_size = 50\n"
            "cache_enabled = true\n"
            "cache_policy = LRU\n"
            "max_cache_entries = 3\n"
            "max_cache_memory_mb = 8\n"
            "default_ttl_seconds = 60\n"
        )
        temp_conf = tf.name

    proxy2 = start_proxy(18082, origin_port, temp_conf)
    wait_port("127.0.0.1", 18082)
    try:
        for i in (1, 2, 3):
            st, h, _ = http_get_proxy("127.0.0.1", 18082, f"/item/{i}")
            assert st == 200 and h.get("x-proxy-cache") == "MISS"
        # Touch /item/1 so /item/2 becomes LRU
        st, h, _ = http_get_proxy("127.0.0.1", 18082, "/item/1")
        assert st == 200 and h.get("x-proxy-cache") == "HIT"
        # Insert /item/4 -> must evict /item/2
        st, h, _ = http_get_proxy("127.0.0.1", 18082, "/item/4")
        assert st == 200 and h.get("x-proxy-cache") == "MISS"

        _, _, sraw = http_get_proxy("127.0.0.1", 18082, "/api/stats")
        stats2 = json.loads(sraw)
        assert stats2["cache_evictions"] >= 1, f"Expected eviction >= 1, got {stats2['cache_evictions']}"
        assert stats2["cache_entries"] == 3, f"Expected 3 entries, got {stats2['cache_entries']}"

        # /item/1 must still be HIT; /item/2 must be MISS (evicted)
        _, h1, _ = http_get_proxy("127.0.0.1", 18082, "/item/1")
        _, h2, _ = http_get_proxy("127.0.0.1", 18082, "/item/2")
        assert h1.get("x-proxy-cache") == "HIT", f"Expected /item/1 HIT, got {h1.get('x-proxy-cache')}"
        assert h2.get("x-proxy-cache") == "MISS", f"Expected /item/2 MISS (evicted), got {h2.get('x-proxy-cache')}"
        print("[PASS] Test 6: LRU cache capacity eviction verified end-to-end")
    finally:
        proxy2.terminate()
        proxy2.wait(timeout=5)
        origin_proc.terminate()
        origin_proc.wait(timeout=5)
        os.unlink(temp_conf)

    print(">>> ALL END-TO-END INTEGRATION TESTS PASSED! <<<")


if __name__ == "__main__":
    run_suite()
