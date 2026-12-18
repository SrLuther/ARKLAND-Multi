#pragma once

#include <API/ARK/Ark.h>
#include <immintrin.h>

namespace Moderation {

inline FVector WorldPosition(const FTransform& componentToWorld) {
    float coordinates[4]{};
    _mm_storeu_ps(coordinates, componentToWorld.Translation);
    return FVector(coordinates[0], coordinates[1], coordinates[2]);
}

} // namespace Moderation
