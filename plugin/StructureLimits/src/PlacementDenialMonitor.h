#pragma once
#include <cstdint>
#include <functional>
#include <map>
#include <set>
#include <string>
#include <vector>

namespace StructureLimits {
// Value-only audit of real denials. No SDK pointers, disk, SQL or test quotas.
// Repeated denials share the original deadline; they cannot postpone verification.
class PlacementDenialMonitor {
public:
    struct Result {std::string steam,blueprint,item;std::int64_t before,after;unsigned callbacks;bool preserved;};
    bool Arm(const std::string& steam,const std::string& blueprint,const std::string& item,
             std::int64_t beforeOriginal,std::int64_t atGate,std::int64_t nowMs){
        if(steam.empty()||blueprint.empty()||item.empty()||beforeOriginal<=0||atGate!=beforeOriginal)return false;
        const auto key=std::make_pair(steam,item);
        if(auto it=pending_.find(key);it!=pending_.end()){
            if(it->second.before!=atGate||it->second.callbacks)return false;
            it->second.blueprints.insert(blueprint);return true;
        }
        if(pending_.size()>=1024)return false;
        pending_.emplace(key,Entry{blueprint,atGate,nowMs+2000,0,{blueprint}});return true;
    }
    bool Pending(const std::string& steam,const std::string& item)const{return pending_.count({steam,item})!=0;}
    void Placed(const std::string& steam,const std::string& blueprint){
        for(auto& [key,value]:pending_)if(key.first==steam&&value.blueprints.count(blueprint))++value.callbacks;
    }
    std::vector<Result> Check(std::int64_t nowMs,const std::function<std::int64_t(const std::string&,const std::string&)>& read){
        std::vector<Result> results;
        for(auto it=pending_.begin();it!=pending_.end();){
            if(nowMs<it->second.due){++it;continue;}
            const auto after=read(it->first.first,it->first.second);
            const bool ok=after==it->second.before&&!it->second.callbacks;
            results.push_back({it->first.first,it->second.blueprint,it->first.second,it->second.before,after,it->second.callbacks,ok});
            ok?++verified_:++failed_;it=pending_.erase(it);
        }
        return results;
    }
    std::size_t PendingCount()const{return pending_.size();}
    std::uint64_t Verified()const{return verified_;}
    std::uint64_t Failed()const{return failed_;}
private:
    struct Entry{std::string blueprint;std::int64_t before,due;unsigned callbacks;std::set<std::string> blueprints;};
    std::map<std::pair<std::string,std::string>,Entry> pending_;
    std::uint64_t verified_=0,failed_=0;
};
}
