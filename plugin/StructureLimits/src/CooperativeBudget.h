#pragma once
#include <chrono>
#include <cstddef>

namespace StructureLimits {
// A cooperative limit: a single native call cannot be preempted. Check again
// before every entry; report actual time so overruns remain visible.
class CooperativeBudget {
public:
    using Clock=std::chrono::steady_clock;
    CooperativeBudget(Clock::time_point deadline,std::size_t entries):deadline_(deadline),limit_(entries){}
    bool Take(Clock::time_point now=Clock::now()){
        if(now>=deadline_||used_>=limit_)return false;
        ++used_;return true;
    }
    std::size_t Used() const{return used_;}
private:
    Clock::time_point deadline_;
    std::size_t limit_,used_=0;
};
}
