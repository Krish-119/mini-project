#include "proxy_server.hpp"
#include "cache_freshness.hpp"
#include <sys/types.h>
#include <sys/socket.h>
#include <netinet/in.h>
#include <arpa/inet.h>
#include <unistd.h>
#include <cstring>
#include <iostream>
#include <chrono>
#include <sstream>

static std::string decode_query_param(const std::string& in) {
    std::string out;
    out.reserve(in.size());
    for (size_t i = 0; i < in.size(); ++i) {
        if (in[i] == '%' && i + 2 < in.size()) {
            int hex_val = 0;
            std::istringstream hs(in.substr(i + 1, 2));
            if (hs >> std::hex >> hex_val) {
                out += static_cast<char>(hex_val);
                i += 2;
            } else {
                out += in[i];
            }
        } else if (in[i] == '+') {
            out += ' ';
        } else {
            out += in[i];
        }
    }
    return out;
}

ProxyServer::ProxyServer(const ProxyConfig& config)
    : config_(config) {
    cache_mgr_ = std::make_unique<CacheManager>(config_);
    thread_pool_ = std::make_unique<ThreadPool>(config_.worker_threads, config_.max_queue_size);
    origin_client_ = std::make_unique<OriginClient>(config_.socket_timeout_seconds, config_.max_response_size_bytes);
    api_handler_ = std::make_unique<ApiHandler>(*cache_mgr_, *thread_pool_, config_);
    MetricsEngine::instance().set_runtime_info(
        config_.origin_host, config_.origin_port, config_.worker_threads,
        config_.max_cache_entries, config_.max_cache_memory_mb);
}

ProxyServer::~ProxyServer() {
    stop();
}

void ProxyServer::stop() {
    if (!is_running_.exchange(false)) {
        return;
    }
    std::cout << "[ProxyServer] Initiating graceful shutdown..." << std::endl;
    if (server_sock_ != -1) {
        shutdown(server_sock_, SHUT_RDWR);
        close(server_sock_);
        server_sock_ = -1;
    }
    if (thread_pool_) {
        thread_pool_->shutdown();
    }
    std::cout << "[ProxyServer] Shutdown complete." << std::endl;
}

bool ProxyServer::start() {
    server_sock_ = socket(AF_INET, SOCK_STREAM, 0);
    if (server_sock_ < 0) {
        std::cerr << "[ProxyServer] Failed to create socket: " << strerror(errno) << std::endl;
        return false;
    }

    int opt = 1;
    setsockopt(server_sock_, SOL_SOCKET, SO_REUSEADDR, &opt, sizeof(opt));

    struct sockaddr_in address;
    std::memset(&address, 0, sizeof(address));
    address.sin_family = AF_INET;
    address.sin_port = htons(config_.port);
    if (inet_pton(AF_INET, config_.bind_address.c_str(), &address.sin_addr) <= 0) {
        address.sin_addr.s_addr = INADDR_ANY;
    }

    if (bind(server_sock_, (struct sockaddr*)&address, sizeof(address)) < 0) {
        std::cerr << "[ProxyServer] Failed to bind to " << config_.bind_address << ":" << config_.port
                  << " (" << strerror(errno) << ")" << std::endl;
        close(server_sock_);
        server_sock_ = -1;
        return false;
    }

    if (listen(server_sock_, config_.backlog) < 0) {
        std::cerr << "[ProxyServer] Failed to listen on socket: " << strerror(errno) << std::endl;
        close(server_sock_);
        server_sock_ = -1;
        return false;
    }

    is_running_.store(true);
    std::cout << "==================================================" << std::endl;
    std::cout << "  HTTP Proxy Server with Caching" << std::endl;
    std::cout << "  Listening on: " << config_.bind_address << ":" << config_.port << std::endl;
    std::cout << "  Origin Server: " << config_.origin_host << ":" << config_.origin_port << std::endl;
    std::cout << "  Worker Threads: " << config_.worker_threads << " | FIFO Queue Capacity: " << config_.max_queue_size << std::endl;
    std::cout << "  Cache Policy: LRU (" << (config_.cache_enabled ? "ENABLED" : "DISABLED")
              << ") | Limits: " << config_.max_cache_entries << " entries, " << config_.max_cache_memory_mb << " MB" << std::endl;
    std::cout << "  Dashboard UI: http://localhost:" << config_.port << "/" << std::endl;
    std::cout << "==================================================" << std::endl;

    // Producer-Consumer accept loop: push accepted client sockets into FIFO BoundedQueue
    while (is_running_.load()) {
        struct sockaddr_in client_addr;
        socklen_t client_len = sizeof(client_addr);
        int client_fd = accept(server_sock_, (struct sockaddr*)&client_addr, &client_len);

        if (client_fd < 0) {
            if (!is_running_.load()) break;
            std::cerr << "[ProxyServer] accept() error: " << strerror(errno) << std::endl;
            continue;
        }

        if (MetricsEngine::instance().get_active_connections() >= config_.max_concurrent_connections) {
            send_503_rejection(client_fd, "Maximum concurrent connections reached.");
            close(client_fd);
            continue;
        }

        bool submitted = thread_pool_->submit([this, client_fd]() {
            handle_client_connection(client_fd);
        }, config_.queue_timeout_ms);

        if (!submitted) {
            send_503_rejection(client_fd, "Proxy request queue is full. Try again later.");
            close(client_fd);
        }
    }

    return true;
}

bool ProxyServer::is_allowed_origin(const std::string& host, int port) const {
    if (host.empty() || port < 1 || port > 65535) return false;
    if (config_.allow_external_origins) return true;

    std::string lower_host = HttpParser::to_lower(host);
    if (lower_host == HttpParser::to_lower(config_.origin_host) && port == config_.origin_port) {
        return true;
    }
    if (lower_host == "localhost" || lower_host == "127.0.0.1" || lower_host == "::1") {
        return true;
    }

    struct in_addr ipv4;
    if (inet_pton(AF_INET, host.c_str(), &ipv4) == 1) {
        uint32_t ip = ntohl(ipv4.s_addr);
        uint8_t b1 = (ip >> 24) & 0xFF;
        uint8_t b2 = (ip >> 16) & 0xFF;
        // Restrict to loopback and private RFC1918 LAN subnets
        if (b1 == 127 || b1 == 10 || (b1 == 192 && b2 == 168) ||
            (b1 == 172 && b2 >= 16 && b2 <= 31) || (b1 == 169 && b2 == 254)) {
            return true;
        }
    }
    return false;
}

void ProxyServer::send_503_rejection(int client_fd, const std::string& reason) {
    MetricsEngine::instance().record_rejected_request();
    std::string body = "503 Service Unavailable: " + reason + "\r\n";
    std::vector<std::pair<std::string, std::string>> headers = {
        {"Retry-After", "3"}
    };
    std::string resp = HttpParser::build_response(503, "Service Unavailable", "text/plain", body, headers);
    send(client_fd, resp.c_str(), resp.size(), 0);
}

void ProxyServer::send_response(int client_fd, const HttpResponse& res, const std::string& cache_status, double latency_ms) {
    HttpResponse final_res = res;
    final_res.remove_header("transfer-encoding");
    final_res.set_header("Connection", "close");
    final_res.set_header("X-Proxy-Cache", cache_status);
    final_res.set_header("X-Response-Time-ms", std::to_string(latency_ms));
    final_res.set_header("Access-Control-Allow-Origin", "*");
    final_res.set_header("Access-Control-Allow-Methods", "GET");
    final_res.set_header("Access-Control-Allow-Headers", "Content-Type");
    final_res.set_header("Access-Control-Expose-Headers", "X-Proxy-Cache, X-Response-Time-ms, Age");

    if (final_res.status_code != 204) {
        final_res.set_header("Content-Length", std::to_string(final_res.body.size()));
    }

    std::string serialized = final_res.serialize();
    size_t sent = 0;
    while (sent < serialized.size()) {
        ssize_t n = send(client_fd, serialized.c_str() + sent, serialized.size() - sent, 0);
        if (n <= 0) break;
        sent += n;
    }
}

void ProxyServer::handle_client_connection(int client_fd) {
    MetricsEngine::instance().increment_connections();
    auto start_time = std::chrono::steady_clock::now();

    // Configure receive/send socket timeouts so slow/dead peers do not block workers
    struct timeval tv;
    tv.tv_sec = config_.socket_timeout_seconds;
    tv.tv_usec = 0;
    setsockopt(client_fd, SOL_SOCKET, SO_RCVTIMEO, (const char*)&tv, sizeof(tv));
    setsockopt(client_fd, SOL_SOCKET, SO_SNDTIMEO, (const char*)&tv, sizeof(tv));

    std::string raw_request;
    char buffer[4096];
    ssize_t bytes_read = 0;

    while ((bytes_read = recv(client_fd, buffer, sizeof(buffer), 0)) > 0) {
        raw_request.append(buffer, bytes_read);
        if (raw_request.find("\r\n\r\n") != std::string::npos) {
            break;
        }
        if (raw_request.size() > config_.max_request_size_bytes) {
            break;
        }
    }

    if (raw_request.empty()) {
        close(client_fd);
        MetricsEngine::instance().decrement_connections();
        return;
    }

    MetricsEngine::instance().record_request();
    HttpRequest req = HttpParser::parse_request(raw_request);

    if (!req.is_valid) {
        MetricsEngine::instance().record_error();
        HttpResponse bad_req;
        bad_req.status_code = 400;
        bad_req.status_text = "Bad Request";
        bad_req.body = "400 Bad Request: " + (req.reject_reason.empty() ? "Malformed HTTP request" : req.reject_reason) + "\r\n";
        bad_req.set_header("Content-Type", "text/plain");
        send_response(client_fd, bad_req, "INVALID", 0.1);
        close(client_fd);
        MetricsEngine::instance().decrement_connections();
        return;
    }

    HttpResponse res;
    std::string cache_status = "BYPASS";

    // Only plain HTTP GET is supported
    if (req.method != "GET") {
        MetricsEngine::instance().record_error();
        res.status_code = 405;
        res.status_text = "Method Not Allowed";
        res.body = "405 Method Not Allowed: Only HTTP GET requests are supported.\r\n";
        res.set_header("Content-Type", "text/plain");
        res.set_header("Allow", "GET");
        cache_status = "UNSUPPORTED_METHOD";
    }
    // Monitoring API routes (/api/*)
    else if (req.is_api_request && (!req.is_absolute_uri || req.port == config_.port)) {
        api_handler_->handle_api_request(req, res);
        cache_status = "API";
    }
    // Dashboard static files (/, /index.html, /css/*, /js/*)
    else if (req.is_static_request && (!req.is_absolute_uri || req.port == config_.port)) {
        api_handler_->handle_static_request(req, res);
        cache_status = "STATIC";
    }
    // Proxy request handling (direct gateway paths, -x absolute URLs, or /proxy?url=... from UI)
    else {
        bool target_ok = true;

        if (req.is_proxy_fetch) {
            size_t u_pos = req.query.find("url=");
            if (u_pos == std::string::npos) {
                target_ok = false;
                MetricsEngine::instance().record_error();
                res.status_code = 400;
                res.status_text = "Bad Request";
                res.body = "400 Bad Request: Missing 'url' parameter on /proxy\r\n";
                res.set_header("Content-Type", "text/plain");
                cache_status = "INVALID";
            } else {
                std::string raw_u = req.query.substr(u_pos + 4);
                size_t amp = raw_u.find('&');
                if (amp != std::string::npos) raw_u = raw_u.substr(0, amp);
                std::string target_url = decode_query_param(raw_u);

                if (!target_url.empty() && target_url[0] == '/') {
                    req.scheme = "http";
                    req.host = config_.origin_host;
                    req.port = config_.origin_port;
                    req.path = target_url;
                    req.is_absolute_uri = true;
                    HttpParser::rebuild_cache_key(req);
                } else if (!HttpParser::parse_url_target(target_url, req.scheme, req.host, req.port, req.path) || req.scheme != "http") {
                    target_ok = false;
                    MetricsEngine::instance().record_error();
                    res.status_code = 400;
                    res.status_text = "Bad Request";
                    res.body = "400 Bad Request: Invalid http:// target URL\r\n";
                    res.set_header("Content-Type", "text/plain");
                    cache_status = "INVALID";
                } else {
                    req.is_absolute_uri = true;
                    HttpParser::rebuild_cache_key(req);
                }
            }
        } else if (!req.is_absolute_uri) {
            // Route origin-form request (e.g. GET /hello) to configured Origin Server
            req.scheme = "http";
            req.host = config_.origin_host;
            req.port = config_.origin_port;
            HttpParser::rebuild_cache_key(req);
        }

        if (target_ok && !is_allowed_origin(req.host, req.port)) {
            target_ok = false;
            MetricsEngine::instance().record_error();
            res.status_code = 403;
            res.status_text = "Forbidden";
            res.body = "403 Forbidden: Forwarding restricted to configured origin and local/LAN hosts.\r\n";
            res.set_header("Content-Type", "text/plain");
            cache_status = "BLOCKED";
        }

        if (target_ok) {
            bool cacheable_req = config_.cache_enabled && CacheFreshness::is_request_cacheable(req);

            if (cacheable_req) {
                CacheEntry cached;
                CacheLookupResult lookup_res = cache_mgr_->lookup(req.full_cache_key, cached);

                if (lookup_res == CacheLookupResult::HIT) {
                    // CACHE HIT: return fresh response directly from RAM without contacting origin
                    cache_status = "HIT";
                    res.status_code = cached.status_code;
                    res.status_text = cached.status_text;
                    res.raw_headers = cached.raw_headers;
                    res.headers = cached.headers;
                    res.body = cached.body;
                    res.set_header("Age", std::to_string(cached.get_age_seconds()));
                } else {
                    // CACHE MISS (absent or expired): fetch fresh copy from Origin Server over TCP
                    // Notice the cache mutex is NOT held during origin network communication.
                    HttpResponse origin_res = origin_client_->forward(req);
                    res = origin_res;

                    if (origin_res.status_code == 502 || origin_res.status_code == 504) {
                        cache_status = "ORIGIN_ERROR";
                    } else if (CacheFreshness::is_response_cacheable(origin_res, config_.max_cache_object_size_kb * 1024)) {
                        cache_status = "MISS";
                        CacheEntry new_entry;
                        new_entry.key = req.full_cache_key;
                        new_entry.status_code = origin_res.status_code;
                        new_entry.status_text = origin_res.status_text;
                        new_entry.raw_headers = origin_res.raw_headers;
                        new_entry.headers = origin_res.headers;
                        new_entry.body = origin_res.body;
                        new_entry.ttl_seconds = CacheFreshness::calculate_ttl(origin_res, config_.default_ttl_seconds);
                        new_entry.creation_time = std::chrono::system_clock::now();
                        new_entry.last_accessed_time = new_entry.creation_time;
                        cache_mgr_->insert(req.full_cache_key, new_entry);
                    } else {
                        cache_status = "BYPASS";
                    }
                }
            } else {
                // Request asked not to store/cache (e.g. Cache-Control: no-store)
                HttpResponse origin_res = origin_client_->forward(req);
                res = origin_res;
                cache_status = (origin_res.status_code == 502 || origin_res.status_code == 504) ? "ORIGIN_ERROR" : "BYPASS";
            }
        }
    }

    auto end_time = std::chrono::steady_clock::now();
    double latency_ms = std::chrono::duration_cast<std::chrono::microseconds>(end_time - start_time).count() / 1000.0;
    MetricsEngine::instance().record_latency(latency_ms);

    send_response(client_fd, res, cache_status, latency_ms);
    close(client_fd);
    MetricsEngine::instance().decrement_connections();
}
