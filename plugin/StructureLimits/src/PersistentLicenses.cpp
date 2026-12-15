#include "PersistentLicenses.h"
#include <fstream>
#include <chrono>
#include <set>
#include <stdexcept>
#include <algorithm>
#include <cctype>
#include <array>
#ifdef _WIN32
#define NOMINMAX
#include <Windows.h>
#include <bcrypt.h>
#endif

namespace StructureLimits {
namespace {
std::string PathKey(std::string value){
    std::replace(value.begin(),value.end(),'\\','/');
    while(!value.empty()&&value.back()=='/')value.pop_back();
    std::transform(value.begin(),value.end(),value.begin(),[](unsigned char c){return static_cast<char>(std::tolower(c));});return value;
}
}
LicenseSnapshot ParseLicenseSnapshot(const std::string& text,const std::string& instance){
    if(text.size()>4*1024*1024)throw std::runtime_error("license_snapshot_capacity");
    std::vector<std::set<std::string>> keys;
    auto root=nlohmann::json::parse(text,[&](int depth,nlohmann::json::parse_event_t event,nlohmann::json& value){
        if(depth>8)throw std::runtime_error("license_snapshot_depth");
        using E=nlohmann::json::parse_event_t;
        if(event==E::object_start)keys.emplace_back();
        if(event==E::key&&!keys.back().insert(value.get<std::string>()).second)throw std::runtime_error("license_duplicate_key");
        if(event==E::object_end)keys.pop_back();return true;
    });
    if(root.at("format")!="arkland-structure-licenses-v1"||
       PathKey(root.at("canonical_instance_path").get<std::string>())!=PathKey(instance))throw std::runtime_error("license_instance_mismatch");
    if(!root.at("revision").is_number_unsigned()||!root.at("licenses").is_object()||root.at("licenses").size()>32768)
        throw std::runtime_error("license_snapshot_invalid");
    LicenseSnapshot result;result.revision=root.at("revision").get<std::uint64_t>();result.digest=root.at("digest").get<std::string>();
    if(result.digest.size()!=64||result.digest.find_first_not_of("0123456789abcdef")!=std::string::npos)throw std::runtime_error("license_digest_invalid");
#ifdef _WIN32
    auto content=root;content.erase("digest");const auto bytes=content.dump(-1,' ',true);
    BCRYPT_ALG_HANDLE algorithm=nullptr;std::array<unsigned char,32> digest{};
    if(BCryptOpenAlgorithmProvider(&algorithm,BCRYPT_SHA256_ALGORITHM,nullptr,0)<0)throw std::runtime_error("license_hash_provider");
    const auto status=BCryptHash(algorithm,nullptr,0,reinterpret_cast<PUCHAR>(const_cast<char*>(bytes.data())),static_cast<ULONG>(bytes.size()),digest.data(),32);
    BCryptCloseAlgorithmProvider(algorithm,0);if(status<0)throw std::runtime_error("license_hash_failed");
    std::string actual;for(auto byte:digest){actual+="0123456789abcdef"[byte>>4];actual+="0123456789abcdef"[byte&15];}
    if(actual!=result.digest)throw std::runtime_error("license_digest_mismatch");
#else
    throw std::runtime_error("license_hash_requires_windows");
#endif
    for(auto it=root.at("licenses").begin();it!=root.at("licenses").end();++it){
        if(it.key().size()!=17||it.key().find_first_not_of("0123456789")!=std::string::npos||!it.value().is_number_unsigned())throw std::runtime_error("license_entry_invalid");
        const auto expiry=it.value().get<std::uint64_t>();
        if(expiry>253402300799ULL)throw std::runtime_error("license_expiry_invalid");
        result.licenses.emplace(it.key(),static_cast<std::int64_t>(expiry));
    }
    result.healthy=true;result.error.clear();return result;
}
PersistentLicenses::PersistentLicenses(std::filesystem::path file,std::string instance):file_(std::move(file)),instance_(std::move(instance)){
    worker_=std::thread(&PersistentLicenses::Run,this);
}
PersistentLicenses::~PersistentLicenses(){
    {std::lock_guard lock(mutex_);stop_=true;}wake_.notify_all();if(worker_.joinable())worker_.join();
}
std::shared_ptr<const LicenseSnapshot> PersistentLicenses::Snapshot() const {std::lock_guard lock(mutex_);return snapshot_;}
void PersistentLicenses::Run(){
    std::uint64_t highWater=0;std::string lastDigest;
    // Keep a worker-owned reference until readers finish. The last shared_ptr
    // release on Ark's thread must never destroy a large license map there.
    std::vector<std::shared_ptr<const LicenseSnapshot>> retired;
    for(;;){
        auto next=std::make_shared<LicenseSnapshot>();
        try{
            std::ifstream file(file_,std::ios::binary);if(!file)throw std::runtime_error("license_snapshot_missing");
            std::string bytes(4*1024*1024+1,'\0');file.read(bytes.data(),bytes.size());bytes.resize(static_cast<std::size_t>(file.gcount()));
            if(file.bad())throw std::runtime_error("license_snapshot_read_failed");
            *next=ParseLicenseSnapshot(bytes,instance_);
            if(next->revision<highWater||(next->revision==highWater&&!lastDigest.empty()&&next->digest!=lastDigest))throw std::runtime_error("license_snapshot_rollback");
            highWater=next->revision;lastDigest=next->digest;
        }catch(const std::exception& error){next=std::make_shared<LicenseSnapshot>();const std::string message=error.what();next->error=message.rfind("license_",0)==0?message:"license_snapshot_invalid";}
        std::unique_lock lock(mutex_);retired.push_back(snapshot_);snapshot_=std::move(next);
        lock.unlock();
        retired.erase(std::remove_if(retired.begin(),retired.end(),[](const auto& value){return value.use_count()==1;}),retired.end());
        lock.lock();
        if(wake_.wait_for(lock,std::chrono::seconds(1),[&]{return stop_;}))break;
    }
}
}
