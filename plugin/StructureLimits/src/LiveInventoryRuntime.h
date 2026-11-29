#pragma once
#include <API/ARK/Ark.h>
#include "StructureLimitsConfig.h"
#include "InventoryJournal.h"
#include "ObservedInventory.h"
namespace StructureLimits {
void StartLiveInventory(const PluginConfiguration& config, DurableOutbox& outbox, LimitEngine& engine);
void StopLiveInventory();
void SuspendLiveInventory();
void ObserveCompletedPlacement(APrimalStructure* structure, APlayerController* player);
void ObserveLiveDestruction(APrimalStructure* structure);
void ObserveLiveSpawn(APrimalStructure* structure);
// Game-thread only. No disk/network access or retained game pointers.
bool BuildCertifiedQuotaSnapshot(WorldSnapshot& snapshot,std::map<std::string,ObservedStructure>& records,std::string& reason);
bool ValidateQuotaRegistry(const std::map<std::string,ObservedStructure>& expected,APrimalStructure* pendingPreview,std::string& reason,nlohmann::json* statistics=nullptr);
std::optional<ObservedStructure> CaptureQuotaStructure(APrimalStructure* structure);
std::string ObservedPlacementItemBlueprint(const std::string& actorBlueprint);
}
