#ifndef LRU_CACHE_HPP
#define LRU_CACHE_HPP

#include "cache_entry.hpp"
#include <list>
#include <string>
#include <unordered_map>
#include <vector>

/**
 * In-memory O(1) Least Recently Used (LRU) Cache.
 * - Front of items_ = Most Recently Used (MRU)
 * - Back  of items_ = Least Recently Used (LRU)
 * - map_ maps cache key -> iterator into items_ for O(1) lookup and promotion.
 */
class LruCache {
private:
    using Item = std::pair<std::string, CacheEntry>;
    std::list<Item> items_;
    std::unordered_map<std::string, std::list<Item>::iterator> map_;

public:
    LruCache() = default;

    bool lookup(const std::string& key, CacheEntry& out_entry) {
        auto it = map_.find(key);
        if (it == map_.end()) {
            return false;
        }

        // Promote accessed entry to MRU front in O(1)
        items_.splice(items_.begin(), items_, it->second);
        it->second->second.last_accessed_time = std::chrono::system_clock::now();
        it->second->second.access_count++;
        out_entry = it->second->second;
        return true;
    }

    void insert(const std::string& key, const CacheEntry& entry) {
        auto it = map_.find(key);
        if (it != map_.end()) {
            it->second->second = entry;
            it->second->second.last_accessed_time = std::chrono::system_clock::now();
            it->second->second.access_count++;
            items_.splice(items_.begin(), items_, it->second);
        } else {
            items_.push_front({key, entry});
            map_[key] = items_.begin();
        }
    }

    bool evict_one(std::string& evicted_key, size_t& freed_bytes) {
        if (items_.empty()) return false;

        // Evict LRU entry at the back of the list in O(1)
        auto last = --items_.end();
        evicted_key = last->first;
        freed_bytes = last->second.memory_bytes;

        map_.erase(last->first);
        items_.pop_back();
        return true;
    }

    bool remove(const std::string& key, size_t& freed_bytes) {
        auto it = map_.find(key);
        if (it == map_.end()) return false;

        freed_bytes = it->second->second.memory_bytes;
        items_.erase(it->second);
        map_.erase(it);
        return true;
    }

    void clear() {
        items_.clear();
        map_.clear();
    }

    size_t entry_count() const {
        return map_.size();
    }

    std::vector<CacheEntry> get_all_entries() const {
        std::vector<CacheEntry> list;
        list.reserve(items_.size());
        for (const auto& item : items_) {
            list.push_back(item.second);
        }
        return list;
    }
};

#endif // LRU_CACHE_HPP
