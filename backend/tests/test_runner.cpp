#include "http_parser.hpp"
#include "lru_cache.hpp"
#include "cache_freshness.hpp"
#include "cache_manager.hpp"
#include "bounded_queue.hpp"
#include "origin_client.hpp"
#include <iostream>
#include <thread>
#include <chrono>
#include <vector>

#define TEST_ASSERT(cond, msg) \
    do { \
        if (!(cond)) { \
            std::cerr << "[-] Assertion FAILED: " << msg << " (" << __FILE__ << ":" << __LINE__ << ")" << std::endl; \
            return false; \
        } \
    } while (0)

bool test_http_parser() {
    std::cout << "[Test 1] Testing HTTP GET Request & Response Parser..." << std::endl;

    std::string raw_req = "GET /index.html?user=alice HTTP/1.1\r\nHost: example.com:8080\r\nUser-Agent: TestClient\r\n\r\n";
    HttpRequest req = HttpParser::parse_request(raw_req);
    TEST_ASSERT(req.is_valid, "Request should be valid");
    TEST_ASSERT(req.method == "GET", "Method must be GET");
    TEST_ASSERT(req.path == "/index.html?user=alice", "Path must match");
    TEST_ASSERT(req.host == "example.com", "Host must be parsed");
    TEST_ASSERT(req.port == 8080, "Port must be 8080");
    TEST_ASSERT(req.query == "user=alice", "Query must match");
    TEST_ASSERT(req.full_cache_key == "http://example.com:8080/index.html?user=alice", "Cache key match");

    std::string raw_res = "HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: 13\r\nCache-Control: max-age=60\r\n\r\nHello, World!";
    HttpResponse res = HttpParser::parse_response(raw_res);
    TEST_ASSERT(res.is_valid, "Response should be valid");
    TEST_ASSERT(res.status_code == 200, "Status must be 200");
    TEST_ASSERT(res.status_text == "OK", "Status text must be OK");
    TEST_ASSERT(res.body == "Hello, World!", "Body must match");
    TEST_ASSERT(res.get_header("content-length") == "13", "Header must match");

    std::string abs_req_str = "GET http://192.168.1.30:9000/hello HTTP/1.1\r\nHost: 192.168.1.30:9000\r\n\r\n";
    HttpRequest abs_req = HttpParser::parse_request(abs_req_str);
    TEST_ASSERT(abs_req.is_valid && abs_req.is_absolute_uri, "Absolute proxy URI must parse");
    TEST_ASSERT(abs_req.host == "192.168.1.30" && abs_req.port == 9000 && abs_req.path == "/hello", "Target extracted");
    TEST_ASSERT(abs_req.full_cache_key == "http://192.168.1.30:9000/hello", "Absolute cache key match");

    HttpRequest bad_port = HttpParser::parse_request("GET http://192.168.1.30:99999/hello HTTP/1.1\r\n\r\n");
    TEST_ASSERT(!bad_port.is_valid, "Out-of-range port must be rejected");

    res.set_header("X-Proxy-Cache", "MISS");
    res.set_header("X-Proxy-Cache", "HIT");
    int xpc_count = 0;
    for (const auto& kv : res.raw_headers) {
        if (HttpParser::to_lower(kv.first) == "x-proxy-cache") xpc_count++;
    }
    TEST_ASSERT(xpc_count == 1 && res.get_header("x-proxy-cache") == "HIT", "set_header must overwrite without duplicate");

    std::string chunked_raw = "HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n5\r\nHello\r\n0\r\n\r\n";
    HttpResponse chunked_res = HttpParser::parse_response(chunked_raw);
    TEST_ASSERT(chunked_res.body == "Hello", "Chunked body decoded");
    TEST_ASSERT(chunked_res.get_header("transfer-encoding").empty(), "Transfer-Encoding removed after decoding");
    TEST_ASSERT(chunked_res.get_header("content-length") == "5", "Content-Length set after decoding");

    std::cout << "  [PASS] HTTP Parser works correctly." << std::endl;
    return true;
}

bool test_lru_cache() {
    std::cout << "[Test 2] Testing LRU Cache Replacement Policy..." << std::endl;

    LruCache lru;
    CacheEntry e1, e2, e3, out;
    e1.key = "http://site.com/1"; e1.body = "Page 1"; e1.calculate_memory_size();
    e2.key = "http://site.com/2"; e2.body = "Page 2"; e2.calculate_memory_size();
    e3.key = "http://site.com/3"; e3.body = "Page 3"; e3.calculate_memory_size();

    lru.insert(e1.key, e1);
    lru.insert(e2.key, e2);
    lru.insert(e3.key, e3);
    TEST_ASSERT(lru.entry_count() == 3, "LRU entry count should be 3");

    bool found = lru.lookup(e1.key, out);
    TEST_ASSERT(found && out.body == "Page 1", "Page 1 lookup should succeed");

    std::string evicted_key;
    size_t freed = 0;
    TEST_ASSERT(lru.evict_one(evicted_key, freed), "Eviction should succeed");
    TEST_ASSERT(evicted_key == e2.key, "LRU must evict Page 2");

    TEST_ASSERT(lru.evict_one(evicted_key, freed), "Eviction should succeed");
    TEST_ASSERT(evicted_key == e3.key, "LRU must evict Page 3 next");

    TEST_ASSERT(lru.entry_count() == 1, "Only 1 item should remain");
    TEST_ASSERT(lru.lookup(e1.key, out), "Page 1 should still exist");

    std::cout << "  [PASS] LRU Cache eviction order verified." << std::endl;
    return true;
}

bool test_cache_freshness_and_ttl() {
    std::cout << "[Test 3] Testing Cache Freshness & Simple TTL Expiration..." << std::endl;

    HttpResponse res1;
    res1.status_code = 200;
    res1.set_header("Cache-Control", "public, max-age=10");
    TEST_ASSERT(CacheFreshness::calculate_ttl(res1, 60) == 10, "TTL from max-age must be 10");

    HttpResponse res2;
    res2.status_code = 200;
    res2.set_header("Cache-Control", "no-store");
    TEST_ASSERT(!CacheFreshness::is_response_cacheable(res2, 1024 * 1024), "no-store must NOT be cacheable");

    HttpResponse res3;
    res3.status_code = 200;
    res3.set_header("Cache-Control", "private");
    TEST_ASSERT(!CacheFreshness::is_response_cacheable(res3, 1024 * 1024), "private response must NOT be cached");

    HttpResponse res4;
    res4.status_code = 500;
    TEST_ASSERT(!CacheFreshness::is_response_cacheable(res4, 1024 * 1024), "500 must NOT be cacheable");

    ProxyConfig cfg;
    cfg.default_ttl_seconds = 60;
    CacheManager mgr(cfg);
    CacheEntry expired;
    expired.key = "http://test.com/exp";
    expired.body = "stale-data";
    expired.ttl_seconds = 1;
    expired.creation_time = std::chrono::system_clock::now() - std::chrono::seconds(2);
    mgr.insert(expired.key, expired);

    CacheEntry out;
    TEST_ASSERT(mgr.lookup(expired.key, out) == CacheLookupResult::MISS, "Expired entry must return MISS and be evicted");
    TEST_ASSERT(mgr.get_entry_count() == 0, "Expired entry should be removed from cache");

    std::cout << "  [PASS] Cache Freshness & TTL expiration verified." << std::endl;
    return true;
}

bool test_bounded_queue_backpressure() {
    std::cout << "[Test 4] Testing Bounded FIFO Queue & Backpressure Rejection..." << std::endl;

    BoundedQueue<int> queue(3);
    TEST_ASSERT(queue.try_push(10, 0), "Push 1 should succeed");
    TEST_ASSERT(queue.try_push(20, 0), "Push 2 should succeed");
    TEST_ASSERT(queue.try_push(30, 0), "Push 3 should succeed");

    bool rejected = !queue.try_push(40, 10);
    TEST_ASSERT(rejected, "Push 4 should be rejected when queue is full");
    TEST_ASSERT(queue.get_total_rejected() == 1, "Rejected counter should be 1");

    int item = 0;
    TEST_ASSERT(queue.pop(item) && item == 10, "Pop should return item 10 (FIFO)");
    TEST_ASSERT(queue.pop(item) && item == 20, "Pop should return item 20 (FIFO)");
    TEST_ASSERT(queue.pop(item) && item == 30, "Pop should return item 30 (FIFO)");
    TEST_ASSERT(queue.try_push(50, 0), "Push should succeed after pop");
    TEST_ASSERT(queue.pop(item) && item == 50, "Pop should return item 50");

    std::cout << "  [PASS] Bounded FIFO Queue & Backpressure Rejection verified." << std::endl;
    return true;
}

bool test_origin_failure_handling() {
    std::cout << "[Test 5] Testing Origin Failure Resilience (502 Bad Gateway)..." << std::endl;

    OriginClient client(1, 1024 * 1024);
    HttpRequest req;
    req.method = "GET";
    req.host = "127.0.0.1";
    req.port = 59999;
    req.path = "/test";

    HttpResponse res = client.forward(req);
    TEST_ASSERT(res.is_valid, "Client must return valid response structure");
    TEST_ASSERT(res.status_code == 502, "Must return 502 Bad Gateway when origin is unreachable");
    TEST_ASSERT(res.body.find("502 Bad Gateway") != std::string::npos, "Body should explain 502 Bad Gateway");

    std::cout << "  [PASS] Origin failure gracefully handled with 502 Bad Gateway." << std::endl;
    return true;
}

bool test_cache_capacity_and_thread_safety() {
    std::cout << "[Test 6] Testing Cache Capacity Eviction & Multi-Threaded Synchronization..." << std::endl;

    ProxyConfig cfg;
    cfg.cache_enabled = true;
    cfg.max_cache_entries = 3;
    cfg.max_cache_memory_mb = 10;
    cfg.default_ttl_seconds = 60;

    CacheManager mgr(cfg);
    for (int i = 1; i <= 4; ++i) {
        CacheEntry e;
        e.key = "http://origin:9000/item/" + std::to_string(i);
        e.body = "data-" + std::to_string(i);
        e.ttl_seconds = 60;
        e.creation_time = std::chrono::system_clock::now();
        mgr.insert(e.key, e);
    }
    TEST_ASSERT(mgr.get_entry_count() == 3, "Entry count must not exceed max_cache_entries=3");
    CacheEntry out;
    TEST_ASSERT(mgr.lookup("http://origin:9000/item/1", out) == CacheLookupResult::MISS, "Oldest entry /item/1 must be evicted");
    TEST_ASSERT(mgr.lookup("http://origin:9000/item/4", out) == CacheLookupResult::HIT, "Newest entry /item/4 must be present");

    std::vector<std::thread> workers;
    for (int t = 0; t < 8; ++t) {
        workers.emplace_back([&mgr, t]() {
            for (int k = 0; k < 50; ++k) {
                CacheEntry ce;
                ce.key = "http://origin:9000/thread/" + std::to_string((t + k) % 5);
                ce.body = "payload-" + std::to_string(t);
                ce.ttl_seconds = 60;
                ce.creation_time = std::chrono::system_clock::now();
                mgr.insert(ce.key, ce);
                CacheEntry got;
                mgr.lookup(ce.key, got);
            }
        });
    }
    for (auto& w : workers) w.join();
    TEST_ASSERT(mgr.get_entry_count() <= 3, "Concurrent access must respect capacity without corruption");

    std::cout << "  [PASS] Cache capacity eviction & thread synchronization verified." << std::endl;
    return true;
}

int main() {
    std::cout << "==================================================" << std::endl;
    std::cout << "  HTTP Proxy Server with Caching - Unit Tests" << std::endl;
    std::cout << "==================================================" << std::endl;

    bool all_passed = true;
    all_passed &= test_http_parser();
    all_passed &= test_lru_cache();
    all_passed &= test_cache_freshness_and_ttl();
    all_passed &= test_bounded_queue_backpressure();
    all_passed &= test_origin_failure_handling();
    all_passed &= test_cache_capacity_and_thread_safety();

    std::cout << "==================================================" << std::endl;
    if (all_passed) {
        std::cout << ">>> ALL 6 TEST SUITES PASSED SUCCESSFULLY! <<<" << std::endl;
        return 0;
    } else {
        std::cerr << ">>> SOME TESTS FAILED! <<<" << std::endl;
        return 1;
    }
}
