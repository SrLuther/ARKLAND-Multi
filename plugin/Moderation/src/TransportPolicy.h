#pragma once

#include <string_view>

namespace Moderation {

inline bool IsSafeApiKey(std::string_view key) noexcept {
    if (key.empty() || key.size() > 4096) return false;
    for (const unsigned char character : key)
        if (character < 0x20 || character == 0x7f) return false;
    return true;
}

inline bool IsAllowedInsecureHttpHost(std::wstring_view host,
                                      bool allowInsecureLocalTest) noexcept {
    if (!allowInsecureLocalTest) return false;
    if (host == L"127.0.0.1" || host == L"::1") return true;
    if (host.size() == 9) {
        constexpr wchar_t localhost[] = L"localhost";
        for (std::size_t index = 0; index < host.size(); ++index) {
            wchar_t character = host[index];
            if (character >= L'A' && character <= L'Z')
                character = static_cast<wchar_t>(character - L'A' + L'a');
            if (character != localhost[index]) return false;
        }
        return true;
    }
    return false;
}

} // namespace Moderation
