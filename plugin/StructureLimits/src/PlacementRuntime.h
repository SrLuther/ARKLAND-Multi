#pragma once
#include <API/ARK/Ark.h>
#include "StructureLimitsConfig.h"
#include "InventoryJournal.h"

namespace StructureLimits {
void StartPlacementRuntime(const PluginConfiguration&, LimitEngine&, InventoryJournal&);
void StopPlacementRuntime();
void SuspendPlacementRuntime(const std::string& reason);
struct PlacementProbe {std::string item;std::int64_t beforeOriginal=-1;};
PlacementProbe ProbeBeforePlacement(APrimalStructure*,APlayerController*,bool finalPlacement);
int CheckPlacementGate(APrimalStructure*, APlayerController*, const FVector&, bool finalPlacement, int originalResult,const PlacementProbe& probe);
void CompletePlacementGate(APrimalStructure*, APlayerController*, bool placed);
void RemovePlacementGate(APrimalStructure*);
void ReleasePlacementCount(const std::string& structureId);
nlohmann::json PlacementRuntimeStatus();
std::string PlacementPilotMessage(const std::string& steamId);
std::string QuotaPilotMessage(const std::string& steamId);
bool QuotaPilotActive();
bool ReloadPlacementConfiguration(Configuration limits);
bool ScopedEnforcementActive();
bool GeneralEnforcementActive();
bool GeneralRetentionVerified();
std::string ScopedEnforcementMessage();
}
