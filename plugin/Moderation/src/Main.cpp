#include "Moderation.h"
#include "TransportPolicy.h"
#include "plugin_version.h"
#include <algorithm>
#include <fstream>
#include <stdexcept>

namespace Moderation {
Json config;
void Command(AShooterPlayerController* player, FString*, EChatSendMode::Type) {
    if (!player) return;
    auto& api = ArkApi::GetApiUtils();
    const auto steam = std::to_string(api.GetSteamIdFromController(player));
    const auto& admins = config.at("AdminSteamIds");
    if (!player->bIsAdmin()() || std::find(admins.begin(), admins.end(), Json(steam)) == admins.end()) {
        api.SendChatMessage(player, L"Moderation", "Sem permissao para executar /tribo."); return;
    }
    try {
        auto snapshot = Collect(player);
        if (!Submit(steam, snapshot)) throw std::runtime_error("Ja existe coleta pendente ou fila cheia.");
        api.SendChatMessage(player, L"Moderation", "Coleta enviada para processamento. Aguarde a confirmacao privada.");
    } catch (const std::exception& e) { api.SendChatMessage(player, L"Moderation", "{}", e.what()); }
}
}
extern "C" __declspec(dllexport) void Plugin_Init() {
    Log::Get().Init("Moderation");
    try {
        std::ifstream file(ArkApi::Tools::GetCurrentDir() + "/ArkApi/Plugins/Moderation/config.json");
        if (!file) throw std::runtime_error("config.json ausente");
        file >> Moderation::config;
        const auto& cfg = Moderation::config;
        for (const auto* key : {"WebUrl", "ApiKey", "ServerId", "ServerName"})
            if (!cfg.contains(key) || !cfg[key].is_string() || cfg[key].get<std::string>().empty())
                throw std::runtime_error(std::string("Configure ") + key);
        const auto apiKey = cfg.at("ApiKey").get<std::string>();
        if (!Moderation::IsSafeApiKey(apiKey))
            throw std::runtime_error("ApiKey contem caracteres invalidos ou excede o limite");
        if (cfg.at("WebUrl").get<std::string>().size() > 2048)
            throw std::runtime_error("WebUrl excede o limite de tamanho");
        if (!cfg.contains("AdminSteamIds") || !cfg["AdminSteamIds"].is_array())
            throw std::runtime_error("Configure AdminSteamIds");
        Moderation::StartTransport();
        if (cfg.value("EnableTribeNotices", false))
            Log::GetLog()->info("Moderation private tribe notice delivery enabled");
        ArkApi::GetCommands().AddChatCommand(L"/tribo", &Moderation::Command);
        ArkApi::GetCommands().AddOnTimerCallback(L"Moderation.Results", &Moderation::DeliverResults);
        if (cfg.value("EnableItemManager", false)) Moderation::ItemManager::Init();
        else Log::GetLog()->info("ItemManager disabled by configuration");
        try {
            Moderation::ItemAttributes::Init();
        } catch (const std::exception& e) {
            Log::GetLog()->error("ItemAttributes disabled: {}", e.what());
        }
        Log::GetLog()->info("Moderation {} ready: /tribo (draft collection only)", ARKLAND_PLUGIN_VERSION);
    } catch (const std::exception& e) {
        Moderation::StopTransport();
        Log::GetLog()->critical("Moderation init failed: {}", e.what());
    }
}
extern "C" __declspec(dllexport) void Plugin_Unload() {
    Moderation::ItemAttributes::Shutdown();
    Moderation::ItemManager::Shutdown();
    ArkApi::GetCommands().RemoveChatCommand(L"/tribo");
    ArkApi::GetCommands().RemoveOnTimerCallback(L"Moderation.Results");
    Moderation::StopTransport();
}
