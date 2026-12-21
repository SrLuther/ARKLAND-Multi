#include "Moderation.h"
#include "WorldPosition.h"
#include <stdexcept>

namespace Moderation {
Json Collect(AShooterPlayerController* player) {
    if (!player) throw std::runtime_error("Jogador indisponivel para coleta.");
    auto& api = ArkApi::GetApiUtils();
    if (api.GetStatus() != ArkApi::ServerStatus::Ready)
        throw std::runtime_error("O mundo ainda nao esta pronto.");
    UActorComponent* component = nullptr;
    int hit = 0;
    auto* actor = player->GetAimedUseActor(&component, &hit, false);
    if (!actor || !actor->IsA(APrimalStructure::StaticClass()))
        throw std::runtime_error("Olhe para uma estrutura proxima pertencente a uma tribo.");
    auto* structure = static_cast<APrimalStructure*>(actor);
    const int tribe_id = structure->TargetingTeamField();
    if (tribe_id <= 0) throw std::runtime_error("Estrutura sem tribo valida.");
    auto* mode = api.GetShooterGameMode();
    if (!mode || !structure->RootComponentField()) throw std::runtime_error("Dados do mundo indisponiveis.");
    // SDK wrappers are not native-sized structs. Walk the native array using
    // reflected stride, not sizeof(FTribeData), and never copy/mutate its data.
    auto& tribes = mode->TribesDataField();
    const int stride = GetStructSize<FTribeData>();
    const int tribeCount = tribes.Num();
    auto* tribeData = tribes.GetData();
    if (stride <= 0 || stride > 1024 * 1024 || tribeCount < 0 ||
        tribeCount > 65536 || tribeCount > tribes.Max() ||
        (tribeCount > 0 && !tribeData))
        throw std::runtime_error("Lista nativa de tribos indisponivel ou inconsistente.");
    FTribeData* tribe = nullptr;
    for (int i = 0; i < tribeCount; ++i) {
        auto* candidate = reinterpret_cast<FTribeData*>(reinterpret_cast<unsigned char*>(tribeData) + i * stride);
        if (candidate->TribeIDField() == tribe_id) { tribe = candidate; break; }
    }
    if (!tribe) throw std::runtime_error("Tribo nao encontrada no cache nativo. Nenhuma coleta parcial foi enviada.");
    auto& ids = tribe->MembersPlayerDataIDField();
    auto& names = tribe->MembersPlayerNameField();
    if (ids.Num() <= 0 || ids.Num() > 1000 || names.Num() != ids.Num())
        throw std::runtime_error("Lista de integrantes incompleta; tente novamente.");
    Json members = Json::array(), owner;
    for (int i = 0; i < ids.Num(); ++i) {
        const auto sid = api.GetSteamIDForPlayerID(static_cast<int>(ids[i]));
        Json person = {{"name", names[i].ToString()}, {"player_id", std::to_string(ids[i])},
                       {"steam_id", sid ? std::to_string(sid) : ""}};
        members.push_back(person);
        if (ids[i] == tribe->OwnerPlayerDataIDField()) owner = person;
    }
    if (owner.is_null()) throw std::runtime_error("Proprietario ausente da lista; coleta cancelada.");
    // RelativeLocation is local to the attachment parent (for example, a
    // platform saddle or raft). Moderation reports need map/world coordinates.
    auto* root = structure->RootComponentField();
    if (!root || !root->IsValidLowLevelFast(false))
        throw std::runtime_error("Componente raiz da estrutura indisponivel.");
    const FVector location = WorldPosition(root->ComponentToWorldField());
    const auto coords = api.FVectorToCoords(location);
    FString map;
    mode->GetMapName(&map);
    return {{"tribe_id", std::to_string(tribe_id)}, {"tribe_name", tribe->TribeNameField().ToString()},
        {"server_id", config.at("ServerId")}, {"server_name", config.at("ServerName")},
        {"map_name", map.ToString()}, {"admin_steam_id", std::to_string(api.GetSteamIdFromController(player))},
        {"owner", owner}, {"members", members}, {"latitude", coords.y}, {"longitude", coords.x},
        {"world_x", location.X}, {"world_y", location.Y}, {"world_z", location.Z}};
}
}
