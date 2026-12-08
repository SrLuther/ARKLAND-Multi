#include "Moderation.h"
#include <charconv>
#include <chrono>
#include <sstream>
#include <unordered_set>
#include <vector>
#include <unordered_map>

// Intercept the native entry before ArkApi's list of callbacks: that list invokes
// EVERY callback even when one consumes the message, which would leak to relay.
DECLARE_HOOK(Moderation_SendChat, void, AShooterPlayerController*, FString*, EChatSendMode::Type);
namespace Moderation::ItemManager {
using Clock = std::chrono::steady_clock;
struct Candidate {
    std::string name;
    std::string class_path;
};
struct Session {
    Json snapshot;
    Clock::time_point expires;
    AShooterPlayerController* controller;
    std::vector<Candidate> choices;
};
std::unordered_map<uint64, Session> sessions;
std::unordered_map<uint64, Clock::time_point> cooldowns;
bool initialized = false;
void Tell(AShooterPlayerController* p, const std::string& msg) {
    ArkApi::GetApiUtils().SendChatMessage(p, L"Moderation", "{}", msg);
}
std::string ClassPath(UClass* item_class) {
    FString full_name;
    item_class->GetFullName(&full_name, nullptr);
    const auto qualified = full_name.ToString();
    const auto start = qualified.find('/');
    if (start == std::string::npos || !qualified.ends_with("_C")) return {};
    return qualified.substr(start);
}
bool IsReportableInventoryItem(UPrimalItem* item) {
    return item && item->IsValidLowLevelFast(false) &&
        !item->bIsEngram().Get() && !item->bIsBlueprint().Get();
}
FString CompactPrefix(const FString& text, int limit) {
    FString prefix;
    for (int index = 0; index < text.Len() && prefix.Len() < limit; ++index) {
        if (!FChar::IsWhitespace(text[index])) prefix.AppendChar(text[index]);
    }
    return prefix;
}
std::vector<Candidate> FindChoices(UPrimalInventoryComponent* inventory, const FString& query) {
    std::vector<Candidate> choices;
    std::unordered_set<std::string> seen;
    const bool substrate_prefix = FString(L"Substrato").StartsWith(query, ESearchCase::IgnoreCase);
    for (auto* item : inventory->InventoryItemsField()) {
        if (!IsReportableInventoryItem(item)) continue;
        auto* item_class = item->ClassField();
        if (!item_class) continue;
        const auto& name = item->DescriptiveNameBaseField();
        const bool substrate = substrate_prefix &&
            item_class->NameField().ToString().Equals(L"PrimalItemResource_SubstrateAbsorbent_C");
        if (!substrate && !CompactPrefix(name, query.Len()).Equals(query, ESearchCase::IgnoreCase)) continue;
        auto path = ClassPath(item_class);
        if (path.empty() || item->GetItemQuantity() <= 0 || !seen.insert(path).second) continue;
        choices.push_back({substrate ? "Substrato Absorvente" : name.ToString(), std::move(path)});
    }
    return choices;
}
UPrimalItem* ResolveChoice(UPrimalInventoryComponent* inventory, const Candidate& choice) {
    for (auto* item : inventory->InventoryItemsField()) {
        if (!IsReportableInventoryItem(item)) continue;
        auto* item_class = item->ClassField();
        if (item_class && ClassPath(item_class) == choice.class_path && item->GetItemQuantity() > 0) return item;
    }
    throw std::runtime_error("Item selecionado nao esta mais no inventario. Use /item novamente.");
}
Json SnapshotItem(AShooterPlayerController* player, uint64 sid, UPrimalItem* first,
                  const std::string& selected_name = {}) {
    const char* slot_help = "Use /item no slot 1 ou /item seguido de 1 a 4 letras do inicio do nome.";
    if (!first || first->bIsEngram().Get()) throw std::runtime_error(slot_help);
    const int quantity = first->GetItemQuantity();
    if (quantity <= 0) throw std::runtime_error(slot_help);
    auto* item_class = first->ClassField();
    const auto class_path = item_class ? ClassPath(item_class) : std::string{};
    if (class_path.empty()) throw std::runtime_error("Blueprint do item indisponivel.");
    auto& api = ArkApi::GetApiUtils();
    auto* world = api.GetWorld();
    if (!world) throw std::runtime_error("Mapa ainda indisponivel.");
    const int max_quantity = first->GetMaxItemQuantity(world);
    const float durability = first->ItemDurabilityField();
    auto* game_mode = api.GetShooterGameMode();
    if (!game_mode) throw std::runtime_error("Mapa ainda indisponivel.");
    FString map;
    game_mode->GetMapName(&map);
    return {{"player_name", api.GetCharacterName(player).ToString()},
        {"steam_id", std::to_string(sid)}, {"player_id", std::to_string(api.GetPlayerID(player))},
        {"server_id", config.at("ServerId")}, {"server_name", config.at("ServerName")}, {"map_name", map.ToString()},
        {"item_name", selected_name.empty() ? first->DescriptiveNameBaseField().ToString() : selected_name}, {"class_path", class_path},
        {"quantity", quantity}, {"stacks", 1}, {"is_blueprint", first->bIsBlueprint()()},
        {"properties", {{"max_quantity", max_quantity}, {"base_unit_weight", first->BaseItemWeightField()},
            {"effective_unit_weight", first->GetItemWeight(true, false)}, {"current_durability", durability},
            {"minimum_use_interval", first->MinimumUseIntervalField()}}}};
}
void BeginDescription(AShooterPlayerController* player, uint64 sid, UPrimalItem* first,
                      const std::string& selected_name = {}) {
    auto snapshot = SnapshotItem(player, sid, first, selected_name);
    sessions.insert_or_assign(sid, Session{snapshot, Clock::now()+std::chrono::seconds(60), player, {}});
    const auto max_quantity = snapshot.at("properties").at("max_quantity").get<int>();
    const char* stack_status = max_quantity > 1 ? "Empilhavel" : max_quantity == 1 ? "Nao empilhavel" : "Limite desconhecido";
    Tell(player,"Item identificado: " + snapshot["item_name"].get<std::string>() + " (" + stack_status + "). Descreva o problema no chat em ate 60 segundos. A descricao sera privada. /item cancelar para sair.");
}
void InspectAdminInventory(RCONClientConnection* connection, RCONPacket* packet, UWorld*) {
    Json result;
    try {
        std::istringstream input(packet->Body.ToString());
        std::string command, steam, name;
        input >> command >> steam;
        std::getline(input >> std::ws, name);
        const auto& admins = config.at("AdminSteamIds");
        if (steam.size() != 17 || steam.find_first_not_of("0123456789") != std::string::npos ||
            std::find(admins.begin(), admins.end(), Json(steam)) == admins.end() ||
            name.empty() || name.size() > 100) throw std::runtime_error("Consulta administrativa invalida.");
        const auto sid = std::stoull(steam);
        auto* player = ArkApi::GetApiUtils().FindPlayerFromSteamId(sid);
        auto* inventory = player ? player->GetPlayerInventoryComponent() : nullptr;
        if (!inventory) throw std::runtime_error("Administrador precisa estar online neste mapa.");
        const auto utf16 = ArkApi::Tools::Utf8Decode(name);
        const FString query(utf16.c_str());
        std::unordered_set<std::string> seen;
        auto items = Json::array();
        for (auto* item : inventory->InventoryItemsField()) {
            if (!IsReportableInventoryItem(item) || !item->DescriptiveNameBaseField().Equals(query, ESearchCase::IgnoreCase) ||
                item->GetItemQuantity() <= 0) continue;
            auto* type = item->ClassField();
            if (!type) continue;
            const auto path = ClassPath(type);
            if (path.empty() || !seen.insert(path).second) continue;
            if (items.size() >= 4) throw std::runtime_error("Nome de item ambiguo.");
            auto snapshot = SnapshotItem(player, sid, item);
            snapshot["description"] = "Inventario administrativo: coleta para ajuste de atributos.";
            items.push_back(std::move(snapshot));
        }
        result = {{"ok", true}, {"items", std::move(items)}};
    } catch (const std::exception& error) {
        result = {{"ok", false}, {"error", error.what()}};
    }
    const auto text = ArkApi::Tools::Utf8Decode(result.dump());
    FString response(text.c_str());
    connection->SendMessageW(packet->Id, 0, &response);
}
void Command(AShooterPlayerController* player, FString* command, EChatSendMode::Type) {
    if (!player) return;
    auto& api = ArkApi::GetApiUtils();
    const auto sid = api.GetSteamIdFromController(player);
    const FString argument = command ? command->TrimStartAndEnd().Mid(5).TrimStartAndEnd() : FString{};
    if (argument.Equals(L"cancelar", ESearchCase::IgnoreCase)) {
        sessions.erase(sid);
        Tell(player, "Sessao cancelada. Nenhum relatorio foi enviado.");
        return;
    }
    const auto active = sessions.find(sid);
    if (active != sessions.end()) {
        if (active->second.controller != player || Clock::now() >= active->second.expires) {
            sessions.erase(active);
        } else {
            Tell(player, active->second.choices.empty()
                ? "Descreva o problema ou use /item cancelar."
                : "Informe o numero da lista ou use /item cancelar.");
            return;
        }
    }
    if (cooldowns.count(sid) && cooldowns[sid] > Clock::now()) {
        Tell(player, "Aguarde 60 segundos entre os relatorios.");
        return;
    }
    const FString query = CompactPrefix(argument, 5);
    if (query.Len() > 4) {
        Tell(player, "Use de 1 a 4 letras do inicio do nome. Exemplo: /item setf para Set Fragments.");
        return;
    }
    try {
        auto* inventory = player->GetPlayerInventoryComponent();
        if (!inventory) throw std::runtime_error("Inventario indisponivel.");
        if (query.IsEmpty()) {
            const auto& slots = inventory->ItemSlotsField();
            BeginDescription(player, sid, slots.IsValidIndex(0) ? slots[0] : nullptr);
            return;
        }
        auto choices = FindChoices(inventory, query);
        if (choices.empty()) throw std::runtime_error("Nenhum item com esse prefixo no inventario pessoal.");
        if (choices.size() == 1) {
            BeginDescription(player, sid, ResolveChoice(inventory, choices.front()), choices.front().name);
            return;
        }
        std::unordered_map<std::string, size_t> name_counts;
        for (const auto& choice : choices) ++name_counts[choice.name];
        Tell(player, "Mais de um item encontrado. Digite o numero em ate 60 segundos:");
        for (size_t index = 0; index < choices.size(); ++index) {
            const auto& choice = choices[index];
            const auto label = name_counts.at(choice.name) > 1
                ? choice.name + " [" + choice.class_path + "]" : choice.name;
            Tell(player, std::to_string(index + 1) + ". " + label);
        }
        sessions.emplace(sid, Session{{}, Clock::now()+std::chrono::seconds(60), player, std::move(choices)});
    } catch (const std::exception& e) { Tell(player,e.what()); }
}
bool Consume(AShooterPlayerController* player, FString* message) {
    if (!player || !message) return false;
    auto sid = ArkApi::GetApiUtils().GetSteamIdFromController(player);
    auto it = sessions.find(sid);
    if (it == sessions.end()) return false;
    // A new controller means reconnect/transfer: never reuse the old session.
    if (it->second.controller != player) { sessions.erase(it); return false; }
    const auto text = message->ToString();
    if (text.empty() || text.front() == '/' || text.front() == '!') return false;
    if (Clock::now() >= it->second.expires) { sessions.erase(it); Tell(player,"Prazo expirado. Execute /item novamente. Esta mensagem nao foi publicada."); return true; }
    if (!it->second.choices.empty()) {
        const auto number = message->TrimStartAndEnd().ToString();
        const auto* end = number.data() + number.size();
        size_t index = 0;
        const auto parsed = std::from_chars(number.data(), end, index);
        if (parsed.ec != std::errc{} || parsed.ptr != end || index == 0 || index > it->second.choices.size()) {
            Tell(player, "Digite um numero de 1 a " + std::to_string(it->second.choices.size()) +
                " ou use /item cancelar.");
            return true;
        }
        try {
            auto* inventory = player->GetPlayerInventoryComponent();
            if (!inventory) throw std::runtime_error("Inventario indisponivel. Use /item novamente.");
            const auto& choice = it->second.choices[index - 1];
            BeginDescription(player, sid, ResolveChoice(inventory, choice), choice.name);
        } catch (const std::exception& e) {
            sessions.erase(sid);
            Tell(player, e.what());
        }
        return true;
    }
    if (text.size() > 2000 || text.find_first_not_of(" \t\r\n") == std::string::npos) { Tell(player,"Descreva o problema em 1 a 2000 bytes de texto."); return true; }
    auto snapshot = it->second.snapshot; snapshot["description"] = text;
    if (!SubmitItem(std::to_string(sid), snapshot)) { Tell(player,"Fila ocupada. Tente enviar sua descricao novamente dentro do prazo."); return true; }
    sessions.erase(it); cooldowns[sid] = Clock::now()+std::chrono::seconds(60);
    Tell(player,"Descricao recebida de forma privada. Aguarde a confirmacao de armazenamento.");
    return true;
}
void Tick() {
    auto& api = ArkApi::GetApiUtils();
    for (auto it = sessions.begin(); it != sessions.end();) {
        auto* online = api.FindPlayerFromSteamId(it->first);
        if (online != it->second.controller || Clock::now() >= it->second.expires) {
            if (online == it->second.controller) Tell(online,"O prazo expirou. Execute /item novamente.");
            it = sessions.erase(it);
        } else ++it;
    }
    for(auto it=cooldowns.begin();it!=cooldowns.end();) { if(it->second<=Clock::now())it=cooldowns.erase(it);else ++it; }
}
}
void Hook_Moderation_SendChat(AShooterPlayerController* p, FString* msg, EChatSendMode::Type mode) {
    if (!Moderation::ItemManager::Consume(p,msg)) Moderation_SendChat_original(p,msg,mode);
}
namespace Moderation::ItemManager {
void Init() {
    if (!ArkApi::GetHooks().SetHook("AShooterPlayerController.ServerSendChatMessage_Implementation",
                                   &Hook_Moderation_SendChat, &Moderation_SendChat_original)) {
        Log::GetLog()->error("ItemManager was not enabled: private chat hook installation failed");
        return;
    }
    ArkApi::GetCommands().AddChatCommand(L"/item", &Command);
    ArkApi::GetCommands().AddRconCommand(L"Moderation.InspectAdminItem", &InspectAdminInventory);
    ArkApi::GetCommands().AddOnTimerCallback(L"Moderation.ItemSessions", &Tick);
    initialized = true;
    Log::GetLog()->info("ItemManager reports enabled: /item (hotbar) or /item <1-4 letters> (ignoring spaces).");
}
void Shutdown() {
    if (!initialized) return;
    ArkApi::GetCommands().RemoveChatCommand(L"/item");
    ArkApi::GetCommands().RemoveRconCommand(L"Moderation.InspectAdminItem");
    ArkApi::GetCommands().RemoveOnTimerCallback(L"Moderation.ItemSessions");
    ArkApi::GetHooks().DisableHook("AShooterPlayerController.ServerSendChatMessage_Implementation", &Hook_Moderation_SendChat);
    sessions.clear(); cooldowns.clear(); initialized = false;
}
}
