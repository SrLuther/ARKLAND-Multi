#pragma once
#include <json.hpp>
#include <filesystem>
#include <memory>
#include <mutex>
#include <condition_variable>
#include <thread>
#include <map>
#include <vector>

namespace StructureLimits {
struct LicenseSnapshot {
    bool healthy=false;
    std::string error="not_loaded",digest;
    std::uint64_t revision=0;
    std::map<std::string,std::int64_t> licenses;
    std::int64_t Expiry(const std::string& steam) const {
        const auto it=licenses.find(steam);return it==licenses.end()?0:it->second;
    }
};
LicenseSnapshot ParseLicenseSnapshot(const std::string& text,const std::string& instance);
// Owns only plain values. The game thread takes a shared snapshot; file parsing
// and reads are confined to the worker. No license can enable enforcement.
class PersistentLicenses {
public:
    PersistentLicenses(std::filesystem::path file,std::string instance);
    ~PersistentLicenses();
    std::shared_ptr<const LicenseSnapshot> Snapshot() const;
private:
    void Run();
    std::filesystem::path file_;
    std::string instance_;
    mutable std::mutex mutex_;
    std::condition_variable wake_;
    bool stop_=false;
    std::shared_ptr<const LicenseSnapshot> snapshot_=std::make_shared<LicenseSnapshot>();
    std::thread worker_;
};
}
