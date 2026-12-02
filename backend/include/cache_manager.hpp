#ifndef CACHE_MANAGER_HPP
#define CACHE_MANAGER_HPP

#include "cache_entry.hpp"
#include "lru_cache.hpp"
#include "config.hpp"
#include "metrics.hpp"
#include <memory>
#include <mutex>
#include <string>

enum class CacheLookupResult {
    HIT,
    MISS
};

class CacheManager {
private:
    std::unique_ptr<LruCache> lru_;
    std::mutex mutex_;

    size_t max_entries_;
    size_t max_memory_bytes_;
    size_t max_object_size_bytes_;
    int default_ttl_seconds_;
    size_t current_memory_bytes_ = 0;
    bool enabled_ = true;

    void enforce_capacity_under_lock(size_t incoming_bytes);

public:
    explicit CacheManager(const ProxyConfig& config);

    bool is_enabled() const { return enabled_; }
    void set_enabled(bool enabled) { enabled_ = enabled; }

    CacheLookupResult lookup(const std::string& key, CacheEntry& out_entry);
    bool insert(const std::string& key, CacheEntry& entry);
    bool remove(const std::string& key);
    void clear();

    size_t get_entry_count();
    size_t get_memory_bytes();

    std::string get_entries_json();
};

#endif // CACHE_MANAGER_HPP
