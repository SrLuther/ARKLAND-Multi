#include "InventoryJournal.h"
#include <chrono>
#include <stdexcept>
#include <array>
#include <bit>
#ifdef _WIN32
#define NOMINMAX
#include <Windows.h>
#include <objbase.h>
#include <bcrypt.h>
#endif

namespace StructureLimits {
namespace {
std::string Bits(double value){
    const auto bits=std::bit_cast<std::uint64_t>(value);std::string result(16,'0');
    for(unsigned i=0;i<16;++i)result[i]="0123456789abcdef"[(bits>>((15-i)*4))&15];return result;
}
std::string OwnedDigest(const std::map<std::string,nlohmann::json>& records){
#ifdef _WIN32
    auto identities=nlohmann::json::array();
    for(const auto& [id,r]:records){
        const bool located=r.at("coordinates_available").get<bool>();
        identities.push_back(nlohmann::json::array({id,r.at("blueprint"),r.at("targeting_team").get<std::uint32_t>(),
            r.at("player_data_id").get<std::uint32_t>(),r.at("tribe_id"),r.at("steam_id"),r.at("actor_name"),located,
            Bits(located?r.at("position").at("x").get<double>():0),
            Bits(located?r.at("position").at("y").get<double>():0),Bits(located?r.at("position").at("z").get<double>():0)}));
    }
    const auto bytes=identities.dump();if(bytes.size()>16*1024*1024)throw std::runtime_error("inventory_digest_capacity");
    BCRYPT_ALG_HANDLE algorithm=nullptr;std::array<unsigned char,32> digest{};
    if(BCryptOpenAlgorithmProvider(&algorithm,BCRYPT_SHA256_ALGORITHM,nullptr,0)<0)throw std::runtime_error("inventory_digest_provider");
    const auto status=BCryptHash(algorithm,nullptr,0,reinterpret_cast<PUCHAR>(const_cast<char*>(bytes.data())),static_cast<ULONG>(bytes.size()),digest.data(),32);
    BCryptCloseAlgorithmProvider(algorithm,0);if(status<0)throw std::runtime_error("inventory_digest_hash");
    std::string result;for(auto byte:digest){result+="0123456789abcdef"[byte>>4];result+="0123456789abcdef"[byte&15];}return result;
#else
    throw std::runtime_error("inventory_digest_requires_windows");
#endif
}
void AtomicState(const std::filesystem::path& path,const std::string& text) {
#ifdef _WIN32
    const auto temp=std::filesystem::path(path.wstring()+L".tmp");
    HANDLE file=CreateFileW(temp.c_str(),GENERIC_WRITE,0,nullptr,CREATE_ALWAYS,FILE_ATTRIBUTE_NORMAL,nullptr);
    if(file==INVALID_HANDLE_VALUE) throw std::runtime_error("Cannot create observed inventory state");
    DWORD written=0;
    const bool ok=text.size()<=MAXDWORD && WriteFile(file,text.data(),static_cast<DWORD>(text.size()),&written,nullptr) &&
        written==text.size() && FlushFileBuffers(file);
    CloseHandle(file);
    if(!ok)throw std::runtime_error("Cannot flush observed inventory state");
    DWORD error=0;
    for(int attempt=0;attempt<20;++attempt){
        if(MoveFileExW(temp.c_str(),path.c_str(),MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH))return;
        error=GetLastError();
        if(error!=ERROR_SHARING_VIOLATION&&error!=ERROR_LOCK_VIOLATION&&error!=ERROR_ACCESS_DENIED)break;
        // Readers may open the projection without FILE_SHARE_DELETE. Retry on
        // this worker only; neither a reader nor a transient lock loses events.
        std::this_thread::sleep_for(std::chrono::milliseconds(25));
    }
    throw std::runtime_error("Cannot publish observed inventory state: Windows error "+std::to_string(error));
#else
    throw std::runtime_error("Inventory journal requires Windows");
#endif
}
}
InventoryJournal::InventoryJournal(DurableOutbox& outbox,std::filesystem::path stateFile):outbox_(outbox),stateFile_(std::move(stateFile)) {
#ifdef _WIN32
    GUID guid{};if(FAILED(CoCreateGuid(&guid)))throw std::runtime_error("Cannot create inventory boot ID");
    wchar_t value[40]{};StringFromGUID2(guid,value,40);
    for(auto ch:std::wstring(value))if(ch!=L'{'&&ch!=L'}')boot_+=static_cast<char>(ch);
#endif
    thread_=std::thread(&InventoryJournal::Run,this);
}
InventoryJournal::~InventoryJournal(){
    {std::lock_guard lock(mutex_);stopping_=true;}wake_.notify_all();
    if(thread_.joinable())thread_.join();
}
bool InventoryJournal::Event(nlohmann::json payload){
    std::lock_guard lock(mutex_);
    if(events_.size()>=4096){fatal_=true;healthy_=false;lastError_="event_queue_capacity";return false;}
    const auto id=boot_+"-"+std::to_string(++sequence_);
    payload["event_id"]=id;
    payload["occurred_at_unix"]=std::chrono::duration_cast<std::chrono::seconds>(std::chrono::system_clock::now().time_since_epoch()).count();
    events_.push_back({id,payload.dump()});wake_.notify_all();return true;
}
void InventoryJournal::State(nlohmann::json payload){std::lock_guard lock(mutex_);state_=std::move(payload);wake_.notify_all();}
void InventoryJournal::Record(const std::string& id,nlohmann::json payload,std::uint64_t inventoryRevision){
    std::lock_guard lock(mutex_);
    if(recordUpdates_.size()>=16384&&!recordUpdates_.count(id)){fatal_=true;healthy_=false;lastError_="record_queue_capacity";return;}
    recordUpdates_[id]={std::move(payload),inventoryRevision};wake_.notify_all();
}
std::size_t InventoryJournal::Pending()const{std::lock_guard lock(mutex_);return events_.size();}
std::string InventoryJournal::LastError()const{std::lock_guard lock(mutex_);return lastError_;}
void InventoryJournal::ClassRecord(const std::string& key,nlohmann::json payload){
    std::lock_guard lock(mutex_);
    if(classUpdates_.size()>=8192&&!classUpdates_.count(key)){fatal_=true;healthy_=false;lastError_="class_queue_capacity";return;}
    classUpdates_[key]=std::move(payload);wake_.notify_all();
}
std::string InventoryJournal::DigestForRevision(std::uint64_t revision)const{
    std::lock_guard lock(mutex_);return revision==digestRevision_?publishedDigest_:std::string();
}
void InventoryJournal::Run(){
    std::map<std::string,nlohmann::json> records,classes;
    std::uint64_t appliedRevision=0;
    for(;;){
        std::optional<OutboxEvent> event;std::optional<nlohmann::json> state;bool stopping;
        std::map<std::string,RecordUpdate> updates;
        std::map<std::string,nlohmann::json> classUpdates;
        {std::unique_lock lock(mutex_);wake_.wait(lock,[&]{return stopping_||!events_.empty()||state_.has_value()||!recordUpdates_.empty()||!classUpdates_.empty();});
         stopping=stopping_;if(!events_.empty())event=events_.front();if(state_)state=std::move(state_);state_.reset();updates.swap(recordUpdates_);classUpdates.swap(classUpdates_);}
        bool success=true,recoverableIo=false;
        try{
            for(auto& [key,value]:classUpdates){
                if(classes.size()>=8192&&!classes.count(key))throw std::runtime_error("class_catalog_capacity");
                classes[key]=std::move(value);
            }
            for(auto& [id,value]:updates){
                if(value.payload.is_null())records.erase(id);else records[id]=std::move(value.payload);
                if(value.revision>appliedRevision)appliedRevision=value.revision;
            }
            if(event){std::string error;recoverableIo=true;if(!outbox_.Enqueue(event->eventId,event->payload,&error))throw std::runtime_error(error);recoverableIo=false;
                std::lock_guard lock(mutex_);events_.pop_front();}
            if(state){(*state)["structures"]=nlohmann::json::array();
                // Values only: no engine pointers or SDK access on this worker.
                // Merge class deltas once and assemble the large catalog here,
                // rather than rebuilding it on Ark's main thread every 5 s.
                if(!classes.empty()){
                    (*state)["class_catalog"]=nlohmann::json::array();
                    for(const auto& [key,value]:classes)(*state)["class_catalog"].push_back(value);
                    (*state)["class_catalog_count"]=classes.size();
                }
                (*state)["journal_applied_revision"]=appliedRevision;
                const bool coherent=state->value("inventory_revision",std::uint64_t(0))==appliedRevision;
                (*state)["journal_state_revision_match"]=coherent;
                const auto digest=coherent&&state->value("ownership_scope",std::string())=="player_ownership_and_verified_unowned_v1"?OwnedDigest(records):std::string();
                (*state)["inventory_digest"]=digest;
                for(const auto& [id,value]:records)(*state)["structures"].push_back(value);
                const auto text=state->dump();recoverableIo=true;AtomicState(stateFile_,text);recoverableIo=false;
                if(!digest.empty()){std::lock_guard lock(mutex_);digestRevision_=appliedRevision;publishedDigest_=digest;}
            }
            {std::lock_guard lock(mutex_);healthy_=!fatal_;}
        }catch(const std::exception& error){
            success=false;std::lock_guard lock(mutex_);healthy_=false;
            if(!fatal_)lastError_=error.what();
            if(recoverableIo)++ioFailures_;else fatal_=true;
            if(state&&!state_)state_=std::move(state);
        }catch(...){
            success=false;std::lock_guard lock(mutex_);healthy_=false;fatal_=true;lastError_="journal_unknown_failure";
            if(state&&!state_)state_=std::move(state);
        }
        // On an unrecoverable disk failure do not hang Ark's shutdown forever.
        // The last durable state remains a candidate, never authoritative.
        if(stopping){std::lock_guard lock(mutex_);if(!success||(events_.empty()&&!state_&&recordUpdates_.empty()&&classUpdates_.empty()))break;}
        if(!success){std::unique_lock lock(mutex_);wake_.wait_for(lock,std::chrono::seconds(2),[&]{return stopping_;});}
    }
}
}
