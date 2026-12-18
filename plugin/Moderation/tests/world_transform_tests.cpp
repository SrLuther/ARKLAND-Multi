#include "../src/WorldPosition.h"
#include "../src/TransportPolicy.h"

#include <iostream>
#include <string>

#define CHECK(condition) do { \
    if (!(condition)) { \
        std::cerr << "Check failed: " #condition << " at line " << __LINE__ << '\n'; \
        return 1; \
    } \
} while (false)

int main() {
    FTransform transform{};
    transform.Translation = _mm_set_ps(1.0F, 30.0F, 20.0F, 10.0F);

    const FVector worldPosition = Moderation::WorldPosition(transform);
    CHECK(worldPosition.X == 10.0F);
    CHECK(worldPosition.Y == 20.0F);
    CHECK(worldPosition.Z == 30.0F);

    CHECK(Moderation::IsSafeApiKey("valid-key_123"));
    CHECK(!Moderation::IsSafeApiKey("key\r\ninjected: true"));
    CHECK(!Moderation::IsSafeApiKey(std::string(4097, 'x')));
    CHECK(!Moderation::IsSafeApiKey(""));
    CHECK(Moderation::IsAllowedInsecureHttpHost(L"localhost", true));
    CHECK(Moderation::IsAllowedInsecureHttpHost(L"LOCALHOST", true));
    CHECK(Moderation::IsAllowedInsecureHttpHost(L"127.0.0.1", true));
    CHECK(Moderation::IsAllowedInsecureHttpHost(L"::1", true));
    CHECK(!Moderation::IsAllowedInsecureHttpHost(L"example.com", true));
    CHECK(!Moderation::IsAllowedInsecureHttpHost(L"127.0.0.1", false));
}
