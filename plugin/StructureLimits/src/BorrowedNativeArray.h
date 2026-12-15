#pragma once
#include <cstddef>
#include <cstdint>
#include <limits>
#include <type_traits>

namespace StructureLimits {
// SDK record types can be opaque (sizeof(T)==1). Native arrays must use the
// reflected game stride, without copying, constructing or destroying records.
template<class T>
bool ValidBorrowedNativeArray(void* data,int count,int capacity,int stride){
    if(count<0||capacity<count||capacity>65536||stride<static_cast<int>(sizeof(T))||stride>65536||
       (std::is_empty_v<T>&&stride<=1))return false;
    if(!count)return true;
    if(!data||static_cast<std::size_t>(count)>64*1024*1024/static_cast<std::size_t>(stride))return false;
    const auto address=reinterpret_cast<std::uintptr_t>(data);
    const auto bytes=static_cast<std::size_t>(count)*static_cast<std::size_t>(stride);
    if(address>(std::numeric_limits<std::uintptr_t>::max)()-bytes)return false;
    return true;
}
template<class T>
T* BorrowedNativeArrayAt(void* data,int count,int capacity,int stride,int index){
    if(index<0||index>=count||!ValidBorrowedNativeArray<T>(data,count,capacity,stride))return nullptr;
    return reinterpret_cast<T*>(static_cast<std::byte*>(data)+static_cast<std::size_t>(index)*stride);
}
template<class T,class Visit>
bool VisitBorrowedNativeArray(void* data,int count,int capacity,int stride,Visit&& visit){
    if(!ValidBorrowedNativeArray<T>(data,count,capacity,stride))return false;
    auto* first=static_cast<std::byte*>(data);
    for(int i=0;i<count;++i)visit(reinterpret_cast<T*>(first+static_cast<std::size_t>(i)*stride));
    return true;
}
}
