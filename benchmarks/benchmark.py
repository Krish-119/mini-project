#!/usr/bin/env python3
"""
Performance Benchmark Script for HTTP Proxy Server with Caching
Measures Cache MISS vs Cache HIT latency, throughput (RPS), hit ratio,
and origin request count against a running Proxy Server + Origin Server.
"""

import argparse
import concurrent.futures
import http.client
import json
import os
import socket
import statistics
import subprocess
import sys
import time

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS_DIR = os.path.join(ROOT_DIR, "benchmarks", "results")


def send_one(proxy_host: str, proxy_port: int, path: str):
    t0 = time.perf_counter()
    conn = http.client.HTTPConnection(proxy_host, proxy_port, timeout=10)
    conn.request("GET", path)
    resp = conn.getresponse()
    body = resp.read()
    cache_hdr = resp.getheader("X-Proxy-Cache", "UNKNOWN")
    status = resp.status
    conn.close()
    dt_ms = (time.perf_counter() - t0) * 1000.0
    return status, cache_hdr, dt_ms, len(body)


def get_stats(proxy_host: str, proxy_port: int) -> dict:
    conn = http.client.HTTPConnection(proxy_host, proxy_port, timeout=5)
    conn.request("GET", "/api/stats")
    resp = conn.getresponse()
    data = json.loads(resp.read().decode("utf-8"))
    conn.close()
    return data


def clear_cache(proxy_host: str, proxy_port: int):
    conn = http.client.HTTPConnection(proxy_host, proxy_port, timeout=5)
    conn.request("GET", "/api/cache/clear")
    resp = conn.getresponse()
    resp.read()
    conn.close()


def run_phase(name: str, proxy_host: str, proxy_port: int, paths: list, concurrency: int):
    before = get_stats(proxy_host, proxy_port)
    latencies = []
    statuses = []
    cache_headers = {}

    t_start = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as pool:
        futures = [pool.submit(send_one, proxy_host, proxy_port, p) for p in paths]
        for f in concurrent.futures.as_completed(futures):
            st, ch, dt_ms, _ = f.result()
            statuses.append(st)
            latencies.append(dt_ms)
            cache_headers[ch] = cache_headers.get(ch, 0) + 1
    total_wall_s = time.perf_counter() - t_start
    after = get_stats(proxy_host, proxy_port)

    ok_count = sum(1 for s in statuses if s == 200)
    avg_ms = statistics.mean(latencies) if latencies else 0.0
    p95_ms = sorted(latencies)[int(0.95 * (len(latencies) - 1))] if latencies else 0.0
    rps = len(paths) / total_wall_s if total_wall_s > 0 else 0.0
    origin_delta = after["origin_requests"] - before["origin_requests"]
    hits_delta = after["cache_hits"] - before["cache_hits"]
    misses_delta = after["cache_misses"] - before["cache_misses"]
    total_cm = hits_delta + misses_delta
    hit_ratio = (hits_delta / total_cm * 100.0) if total_cm > 0 else 0.0

    return {
        "phase": name,
        "requests": len(paths),
        "success_200": ok_count,
        "concurrency": concurrency,
        "wall_time_s": round(total_wall_s, 4),
        "avg_latency_ms": round(avg_ms, 3),
        "p95_latency_ms": round(p95_ms, 3),
        "throughput_rps": round(rps, 2),
        "cache_hits": hits_delta,
        "cache_misses": misses_delta,
        "hit_ratio_percent": round(hit_ratio, 2),
        "origin_requests": origin_delta,
        "header_breakdown": cache_headers,
    }


def wait_port(host: str, port: int, timeout: float = 5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection((host, port), timeout=0.5):
                return
        except OSError:
            time.sleep(0.1)
    raise RuntimeError(f"Timed out waiting for {host}:{port}")


def main():
    parser = argparse.ArgumentParser(description="Benchmark HTTP Proxy Server with Caching")
    parser.add_argument("--proxy-host", default="127.0.0.1", help="Proxy server IP/host")
    parser.add_argument("--proxy-port", type=int, default=8080, help="Proxy server port")
    parser.add_argument("--requests", type=int, default=100, help="Number of requests per phase")
    parser.add_argument("--concurrency", type=int, default=8, help="Concurrent client threads")
    parser.add_argument("--spawn-local", action="store_true", help="Spawn temporary local origin & proxy for self-contained benchmark")
    args = parser.parse_args()

    orig_proc = None
    proxy_proc = None
    if args.spawn_local:
        orig_port = 19002
        args.proxy_host = "127.0.0.1"
        args.proxy_port = 18083
        orig_proc = subprocess.Popen(
            [sys.executable, os.path.join(ROOT_DIR, "origin-server", "server.py"), str(orig_port)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        wait_port("127.0.0.1", orig_port)
        proxy_proc = subprocess.Popen(
            [os.path.join(ROOT_DIR, "backend", "bin", "proxy_server"),
             "-p", str(args.proxy_port), "--origin-host", "127.0.0.1", "--origin-port", str(orig_port)],
            cwd=os.path.join(ROOT_DIR, "backend"),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        wait_port("127.0.0.1", args.proxy_port)

    try:
        clear_cache(args.proxy_host, args.proxy_port)

        # Phase 1: Unique URLs -> 100% Cache MISS
        miss_paths = [f"/item/bench_{int(time.time())}_{i}" for i in range(args.requests)]
        miss_res = run_phase("Cold Cache (MISS)", args.proxy_host, args.proxy_port, miss_paths, args.concurrency)

        # Phase 2: Repeated requests to /hello -> Cache HIT
        send_one(args.proxy_host, args.proxy_port, "/hello")
        hit_paths = ["/hello"] * args.requests
        hit_res = run_phase("Warm Cache (HIT - /hello)", args.proxy_host, args.proxy_port, hit_paths, args.concurrency)

        # Phase 3: Slow Origin Endpoint (/slow = 200ms delay on origin) -> 1 MISS vs N HITs
        clear_cache(args.proxy_host, args.proxy_port)
        _, _, slow_miss_ms, _ = send_one(args.proxy_host, args.proxy_port, "/slow")
        slow_hit_paths = ["/slow"] * min(args.requests, 50)
        slow_hit_res = run_phase("Warm Cache (HIT - /slow 200ms origin)", args.proxy_host, args.proxy_port, slow_hit_paths, args.concurrency)
    finally:
        if proxy_proc:
            proxy_proc.terminate()
            proxy_proc.wait(timeout=5)
        if orig_proc:
            orig_proc.terminate()
            orig_proc.wait(timeout=5)

    results = {
        "proxy": f"{args.proxy_host}:{args.proxy_port}",
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "conditions": {
            "requests_per_phase": args.requests,
            "concurrency": args.concurrency,
        },
        "phases": [miss_res, hit_res, slow_hit_res],
        "slow_endpoint_single_miss_ms": round(slow_miss_ms, 3),
    }

    os.makedirs(RESULTS_DIR, exist_ok=True)
    json_path = os.path.join(RESULTS_DIR, "latest_benchmark.json")
    md_path = os.path.join(RESULTS_DIR, "latest_benchmark.md")

    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)

    lines = [
        "# Benchmark Results – HTTP Proxy Server with Caching",
        "",
        f"- **Proxy Target:** `{args.proxy_host}:{args.proxy_port}`",
        f"- **Timestamp:** {results['timestamp']}",
        f"- **Concurrency:** {args.concurrency} client threads | **Requests/phase:** {args.requests}",
        "",
        "| Phase | Requests | Avg Latency (ms) | P95 Latency (ms) | Throughput (req/s) | Cache Hits | Cache Misses | Hit Ratio (%) | Origin Requests |",
        "|-------|----------|------------------|------------------|--------------------|------------|--------------|---------------|-----------------|",
    ]
    for p in results["phases"]:
        lines.append(
            f"| {p['phase']} | {p['requests']} | {p['avg_latency_ms']} | {p['p95_latency_ms']} | "
            f"{p['throughput_rps']} | {p['cache_hits']} | {p['cache_misses']} | {p['hit_ratio_percent']} | {p['origin_requests']} |"
        )
    lines.extend([
        "",
        f"- **Single `/slow` (200ms simulated origin delay) MISS Latency:** `{results['slow_endpoint_single_miss_ms']} ms`",
        f"- **Warm `/slow` Average HIT Latency:** `{slow_hit_res['avg_latency_ms']} ms`",
    ])

    report = "\n".join(lines) + "\n"
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(report)

    print(report)
    print(f"Saved results to:\n  {json_path}\n  {md_path}")


if __name__ == "__main__":
    main()
