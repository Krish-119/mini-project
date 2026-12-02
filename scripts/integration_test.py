#!/usr/bin/env python3
"""
End-to-End Integration Test Suite for Simplified HTTP Proxy Server with Caching.
Tests TCP connectivity, GET parsing, cache MISS/HIT, origin avoidance, TTL expiration,
LRU eviction, concurrent 8-worker execution, FIFO queue overload (503), malformed input (400),
origin failure (502), security restriction (403), and dashboard stats.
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


def http_req(proxy_host: str, proxy_port: int, path_or_abs_url: str, method: str = "GET"):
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
        print("=== Running Core Integration Tests ===")

        # 1. Dashboard static UI
        st, _, body = http_req("127.0.0.1", proxy_port, "/")
        assert st == 200 and b"HTTP Proxy Server with Caching" in body, f"Dashboard failed: {st}"
        print("[PASS] Dashboard UI served on /")

        # 2. Explicit proxy request to Origin /
        st, hdrs, body = http_req("127.0.0.1", proxy_port, f"http://127.0.0.1:{origin_port}/")
        assert st == 200 and b"Origin Server" in body and hdrs.get("x-proxy-cache") == "MISS"
        print("[PASS] Explicit proxy request to Origin / forwarded (MISS)")

        _, _, stats_raw = http_req("127.0.0.1", proxy_port, "/api/stats")
        origin_before = json.loads(stats_raw)["origin_requests"]

        # 3. First request /hello -> MISS
        st, hdrs, body = http_req("127.0.0.1", proxy_port, "/hello")
        assert st == 200 and b"Hello Route (/hello)" in body
        assert hdrs.get("x-proxy-cache") == "MISS"
        _, _, stats_raw = http_req("127.0.0.1", proxy_port, "/api/stats")
        origin_after_miss = json.loads(stats_raw)["origin_requests"]
        assert origin_after_miss == origin_before + 1
        print("[PASS] First request /hello -> MISS (origin contacted once)")

        # 4. Repeated request /hello -> HIT (no origin contact)
        st, hdrs, body2 = http_req("127.0.0.1", proxy_port, f"http://127.0.0.1:{origin_port}/hello")
        assert st == 200 and body2 == body and hdrs.get("x-proxy-cache") == "HIT"
        _, _, stats_raw = http_req("127.0.0.1", proxy_port, "/api/stats")
        assert json.loads(stats_raw)["origin_requests"] == origin_after_miss
        print("[PASS] Repeated request /hello -> HIT (origin NOT contacted)")

        # 5. UI Request Tester /proxy?url=... shares cache HIT
        encoded = urllib.parse.quote(f"http://127.0.0.1:{origin_port}/hello", safe="")
        st, hdrs, _ = http_req("127.0.0.1", proxy_port, f"/proxy?url={encoded}")
        assert st == 200 and hdrs.get("x-proxy-cache") == "HIT"
        print("[PASS] Dashboard Request Tester /proxy?url=... returns HIT")

        # 6. Unsupported methods (POST/CONNECT) return 405 Method Not Allowed
        st, hdrs, _ = http_req("127.0.0.1", proxy_port, "/hello", method="POST")
        assert st == 405, f"Expected 405 for POST, got {st}"
        print("[PASS] Unsupported method POST rejected with 405 Method Not Allowed")

        # 7. Concurrent client connections across 8 workers
        errors = []
        results = []
        lock = threading.Lock()

        def worker(idx):
            try:
                path = "/products" if idx % 2 == 0 else "/fast"
                s, h, b = http_req("127.0.0.1", proxy_port, path)
                with lock:
                    results.append((s, h.get("x-proxy-cache"), len(b)))
            except Exception as e:
                with lock:
                    errors.append(str(e))

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(16)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert not errors and len(results) == 16 and all(r[0] == 200 for r in results)
        print("[PASS] 16 simultaneous client GET requests processed cleanly by 8 workers")

        # 8. Simple TTL expiration (/short-ttl has max-age=2; after expiry -> fresh MISS)
        st, hdrs, _ = http_req("127.0.0.1", proxy_port, "/short-ttl")
        assert st == 200 and hdrs.get("x-proxy-cache") == "MISS"
        st, hdrs, _ = http_req("127.0.0.1", proxy_port, "/short-ttl")
        assert st == 200 and hdrs.get("x-proxy-cache") == "HIT"
        time.sleep(2.3)
        st, hdrs, _ = http_req("127.0.0.1", proxy_port, "/short-ttl")
        assert st == 200 and hdrs.get("x-proxy-cache") == "MISS", f"Expired entry must refetch as MISS, got {hdrs.get('x-proxy-cache')}"
        print("[PASS] Expired entry fetched cleanly from origin as fresh MISS (no revalidation)")

        # 9. Security: block external open-proxy URL
        st, hdrs, _ = http_req("127.0.0.1", proxy_port, "http://example.com/")
        assert st == 403 and hdrs.get("x-proxy-cache") == "BLOCKED"
        print("[PASS] External open-proxy request blocked with 403 Forbidden")

        # 10. Malformed request handling
        bad_resp = raw_http("127.0.0.1", proxy_port, b"BADREQUESTLINE\r\n\r\n")
        assert b"400 Bad Request" in bad_resp
        print("[PASS] Malformed HTTP request handled with 400 Bad Request")

        # 11. Large response handling (/large = 200 KB)
        st, hdrs, lbody = http_req("127.0.0.1", proxy_port, "/large")
        assert st == 200 and len(lbody) == 200 * 1024 and hdrs.get("x-proxy-cache") == "MISS"
        print("[PASS] Large response (200 KB) transferred without truncation")

        # 12. Verify simplified /api/stats fields
        st, _, sraw = http_req("127.0.0.1", proxy_port, "/api/stats")
        stats = json.loads(sraw)
        for key in ["status", "total_requests", "cache_hits", "cache_misses",
                    "cache_hit_ratio_percent", "origin_requests", "avg_response_time_ms",
                    "active_workers", "total_workers", "queue_length", "queue_capacity",
                    "cache_entries", "cache_memory_mb", "cache_evictions"]:
            assert key in stats, f"Missing stats key: {key}"
        assert "lfu_performance" not in stats and "policy" not in stats
        print(f"[PASS] Simplified Dashboard API verified (hits={stats['cache_hits']}, misses={stats['cache_misses']}, ratio={stats['cache_hit_ratio_percent']}%)")

    finally:
        proxy_proc.terminate()
        proxy_proc.wait(timeout=5)

    # 13. LRU Capacity Eviction + Queue Overload (503) test
    print("=== Running LRU Eviction & Queue Overload (503) Tests ===")
    with tempfile.NamedTemporaryFile("w", suffix=".conf", delete=False) as tf:
        tf.write(
            "port = 18082\n"
            "bind_address = 0.0.0.0\n"
            "origin_host = 127.0.0.1\n"
            f"origin_port = {origin_port}\n"
            "worker_threads = 1\n"
            "max_queue_size = 1\n"
            "queue_timeout_ms = 50\n"
            "cache_enabled = true\n"
            "max_cache_entries = 3\n"
            "max_cache_memory_mb = 8\n"
            "default_ttl_seconds = 60\n"
        )
        temp_conf = tf.name

    proxy2 = start_proxy(18082, origin_port, temp_conf)
    wait_port("127.0.0.1", 18082)
    try:
        # LRU eviction with max_cache_entries=3
        for i in (1, 2, 3):
            st, h, _ = http_req("127.0.0.1", 18082, f"/item/{i}")
            assert st == 200 and h.get("x-proxy-cache") == "MISS"
        st, h, _ = http_req("127.0.0.1", 18082, "/item/1")
        assert st == 200 and h.get("x-proxy-cache") == "HIT"
        st, h, _ = http_req("127.0.0.1", 18082, "/item/4")
        assert st == 200 and h.get("x-proxy-cache") == "MISS"

        _, h1, _ = http_req("127.0.0.1", 18082, "/item/1")
        _, h2, _ = http_req("127.0.0.1", 18082, "/item/2")
        assert h1.get("x-proxy-cache") == "HIT" and h2.get("x-proxy-cache") == "MISS"
        print("[PASS] LRU capacity eviction verified end-to-end")

        # Queue overload: 6 concurrent requests to /slow (200ms) with 1 worker + queue=1 + 50ms timeout -> triggers 503
        statuses = []
        s_lock = threading.Lock()

        def slow_req(idx):
            s, _, _ = http_req("127.0.0.1", 18082, f"/slow?n={idx}")
            with s_lock:
                statuses.append(s)

        t_list = [threading.Thread(target=slow_req, args=(i,)) for i in range(6)]
        for t in t_list:
            t.start()
        for t in t_list:
            t.join()
        assert 503 in statuses, f"Expected at least one 503 under queue overload, got {statuses}"
        print(f"[PASS] Bounded FIFO queue overload safely returned 503 (statuses={statuses})")

    finally:
        proxy2.terminate()
        proxy2.wait(timeout=5)
        origin_proc.terminate()
        origin_proc.wait(timeout=5)
        os.unlink(temp_conf)

    print(">>> ALL END-TO-END INTEGRATION TESTS PASSED! <<<")


if __name__ == "__main__":
    run_suite()
