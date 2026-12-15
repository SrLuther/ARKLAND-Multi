#pragma once
#include "DurableOutbox.h"
#include <json.hpp>
#include <atomic>
#include <condition_variable>
#include <deque>
#include <mutex>
#include <map>
#include <optional>
#include <thread>

namespace StructureLimits {
// Owns no game pointers. All disk I/O runs on its worker. Event failures retain
// the head of the queue; snapshots are derived data and may be coalesced.
class InventoryJournal {
public:
    InventoryJournal(DurableOutbox& outbox, std::filesystem::path stateFile);
    ~InventoryJournal();
    bool Event(nlohmann::json payload);
    void State(nlohmann::json payload);
    void Record(const std::string& id,nlohmann::json payload,std::uint64_t inventoryRevision);
    void ClassRecord(const std::string& key,nlohmann::json payload);
    bool Healthy() const { return healthy_; }
    const std::string& RunId() const { return boot_; }
    std::string DigestForRevision(std::uint64_t revision) const;
    std::size_t Pending() const;
    std::string LastError() const;
    std::uint64_t IoFailures() const {return ioFailures_.load();}
private:
    void Run();
    DurableOutbox& outbox_;
    std::filesystem::path stateFile_;
    mutable std::mutex mutex_;
    std::condition_variable wake_;
    std::deque<OutboxEvent> events_;
    std::optional<nlohmann::json> state_;
    struct RecordUpdate { nlohmann::json payload; std::uint64_t revision; };
    std::map<std::string,RecordUpdate> recordUpdates_;
    std::map<std::string,nlohmann::json> classUpdates_;
    std::thread thread_;
    std::atomic<bool> healthy_{true};
    std::atomic<std::uint64_t> ioFailures_{0};
    bool fatal_=false; // protected by mutex_; dropped data cannot self-recover
    std::string lastError_;
    bool stopping_ = false;
    std::string boot_;
    std::uint64_t sequence_ = 0;
    std::uint64_t digestRevision_ = ~std::uint64_t(0);
    std::string publishedDigest_;
};
}
