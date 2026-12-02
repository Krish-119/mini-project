#include "metrics.hpp"
#include <iomanip>
#include <sstream>

std::string MetricsEngine::to_json_string() const {
    uint64_t total = total_requests_.load();
    uint64_t hits = cache_hits_.load();
    uint64_t misses = cache_misses_.load();
    uint64_t evicts = cache_evictions_.load();
    uint64_t expired = cache_expired_.load();
    uint64_t mem_bytes = cache_memory_bytes_.load();
    size_t entries = cache_entries_.load();

    uint64_t cache_attempts = hits + misses;
    double hit_ratio = (cache_attempts > 0) ? (static_cast<double>(hits) / cache_attempts) * 100.0 : 0.0;

    uint64_t orig_req = origin_requests_.load();
    uint64_t rej_503 = rejected_requests_503_.load();
    uint64_t errs = total_errors_.load();

    double avg_latency = get_avg_latency();
    double rps = get_throughput_rps();

    std::ostringstream json;
    json << std::fixed << std::setprecision(2);
    json << "{\n";
    json << "  \"status\": \"healthy\",\n";
    json << "  \"origin_host\": \"" << origin_host_ << "\",\n";
    json << "  \"origin_port\": " << origin_port_ << ",\n";
    json << "  \"uptime_seconds\": " << get_uptime_seconds() << ",\n";
    json << "  \"total_requests\": " << total << ",\n";
    json << "  \"origin_requests\": " << orig_req << ",\n";
    json << "  \"cache_hits\": " << hits << ",\n";
    json << "  \"cache_misses\": " << misses << ",\n";
    json << "  \"cache_hit_ratio_percent\": " << hit_ratio << ",\n";
    json << "  \"cache_memory_bytes\": " << mem_bytes << ",\n";
    json << "  \"cache_memory_mb\": " << (static_cast<double>(mem_bytes) / (1024.0 * 1024.0)) << ",\n";
    json << "  \"cache_capacity_entries\": " << max_cache_entries_ << ",\n";
    json << "  \"cache_capacity_mb\": " << max_cache_memory_mb_ << ",\n";
    json << "  \"cache_entries\": " << entries << ",\n";
    json << "  \"cache_evictions\": " << evicts << ",\n";
    json << "  \"cache_expired_count\": " << expired << ",\n";
    json << "  \"active_connections\": " << active_connections_.load() << ",\n";
    json << "  \"total_workers\": " << total_workers_.load() << ",\n";
    json << "  \"active_workers\": " << active_workers_.load() << ",\n";
    json << "  \"idle_workers\": " << idle_workers_.load() << ",\n";
    json << "  \"queue_length\": " << current_queue_length_.load() << ",\n";
    json << "  \"queue_capacity\": " << queue_capacity_.load() << ",\n";
    json << "  \"avg_queue_wait_ms\": " << avg_queue_wait_ms_.load() << ",\n";
    json << "  \"rejected_requests_503\": " << rej_503 << ",\n";
    json << "  \"total_errors\": " << errs << ",\n";
    json << "  \"avg_response_time_ms\": " << avg_latency << ",\n";
    json << "  \"throughput_rps\": " << rps << "\n";
    json << "}";

    return json.str();
}
