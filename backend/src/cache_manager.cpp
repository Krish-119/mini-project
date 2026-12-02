#include "cache_manager.hpp"
#include <iostream>
#include <sstream>

CacheManager::CacheManager(const ProxyConfig& config)
    : max_entries_(config.max_cache_entries),
      max_memory_bytes_(config.max_cache_memory_mb * 1024 * 1024),
      max_object_size_bytes_(config.max_cache_object_size_kb * 1024),
      default_ttl_seconds_(config.default_ttl_seconds),
      enabled_(config.cache_enabled) {
    lru_ = std::make_unique<LruCache>();
    MetricsEngine::instance().update_cache_storage(0, 0);
}

void CacheManager::enforce_capacity_under_lock(size_t incoming_bytes) {
    while (lru_->entry_count() > 0 &&
          (lru_->entry_count() >= max_entries_ ||
           (current_memory_bytes_ + incoming_bytes > max_memory_bytes_))) {
        std::string evicted_key;
        size_t freed = 0;
        if (lru_->evict_one(evicted_key, freed)) {
            current_memory_bytes_ = (freed <= current_memory_bytes_) ? (current_memory_bytes_ - freed) : 0;
            MetricsEngine::instance().record_cache_eviction();
            std::cout << "[Cache] Evicted LRU key: " << evicted_key << " (" << freed << " bytes freed)" << std::endl;
        } else {
            break;
        }
    }
}

CacheLookupResult CacheManager::lookup(const std::string& key, CacheEntry& out_entry) {
    if (!enabled_) {
        return CacheLookupResult::MISS;
    }

    std::lock_guard<std::mutex> lock(mutex_);
    if (!lru_->lookup(key, out_entry)) {
        MetricsEngine::instance().record_cache_miss();
        return CacheLookupResult::MISS;
    }

    // Simple TTL expiration: remove expired entry and trigger a fresh origin fetch
    if (out_entry.is_expired()) {
        size_t freed = 0;
        if (lru_->remove(key, freed)) {
            current_memory_bytes_ = (freed <= current_memory_bytes_) ? (current_memory_bytes_ - freed) : 0;
            MetricsEngine::instance().update_cache_storage(lru_->entry_count(), current_memory_bytes_);
        }
        MetricsEngine::instance().record_cache_expired();
        MetricsEngine::instance().record_cache_miss();
        return CacheLookupResult::MISS;
    }

    MetricsEngine::instance().record_cache_hit(out_entry.body.size());
    return CacheLookupResult::HIT;
}

bool CacheManager::insert(const std::string& key, CacheEntry& entry) {
    if (!enabled_) {
        return false;
    }

    entry.calculate_memory_size();
    if (entry.memory_bytes > max_object_size_bytes_) {
        std::cout << "[Cache] Object size " << entry.memory_bytes
                  << " bytes exceeds max object size limit (" << max_object_size_bytes_ << "). Skipping cache." << std::endl;
        return false;
    }

    std::lock_guard<std::mutex> lock(mutex_);
    size_t old_freed = 0;
    if (lru_->remove(key, old_freed)) {
        current_memory_bytes_ = (old_freed <= current_memory_bytes_) ? (current_memory_bytes_ - old_freed) : 0;
    }

    enforce_capacity_under_lock(entry.memory_bytes);

    lru_->insert(key, entry);
    current_memory_bytes_ += entry.memory_bytes;
    MetricsEngine::instance().update_cache_storage(lru_->entry_count(), current_memory_bytes_);
    return true;
}

bool CacheManager::remove(const std::string& key) {
    std::lock_guard<std::mutex> lock(mutex_);
    size_t freed = 0;
    if (lru_->remove(key, freed)) {
        current_memory_bytes_ = (freed <= current_memory_bytes_) ? (current_memory_bytes_ - freed) : 0;
        MetricsEngine::instance().update_cache_storage(lru_->entry_count(), current_memory_bytes_);
        return true;
    }
    return false;
}

void CacheManager::clear() {
    std::lock_guard<std::mutex> lock(mutex_);
    lru_->clear();
    current_memory_bytes_ = 0;
    MetricsEngine::instance().update_cache_storage(0, 0);
}

size_t CacheManager::get_entry_count() {
    std::lock_guard<std::mutex> lock(mutex_);
    return lru_->entry_count();
}

size_t CacheManager::get_memory_bytes() {
    std::lock_guard<std::mutex> lock(mutex_);
    return current_memory_bytes_;
}

std::string CacheManager::get_entries_json() {
    std::lock_guard<std::mutex> lock(mutex_);
    auto entries = lru_->get_all_entries();
    auto now = std::chrono::system_clock::now();

    std::ostringstream oss;
    oss << "[\n";
    for (size_t i = 0; i < entries.size(); ++i) {
        const auto& e = entries[i];
        oss << "  {\n";
        oss << "    \"key\": \"" << e.key << "\",\n";
        oss << "    \"status_code\": " << e.status_code << ",\n";
        oss << "    \"memory_bytes\": " << e.memory_bytes << ",\n";
        oss << "    \"ttl_seconds\": " << e.ttl_seconds << ",\n";
        oss << "    \"age_seconds\": " << e.get_age_seconds(now) << ",\n";
        oss << "    \"is_expired\": " << (e.is_expired(now) ? "true" : "false") << ",\n";
        oss << "    \"access_count\": " << e.access_count << "\n";
        oss << "  }" << (i + 1 < entries.size() ? "," : "") << "\n";
    }
    oss << "]";
    return oss.str();
}
