#include "LiveInventoryRuntime.h"
#include "ObservedInventory.h"
#include "OwnerDirectory.h"
#include "PlacementRuntime.h"
#include "plugin_version.h"
#include "BorrowedNativeArray.h"
#include "CooperativeBudget.h"
#include <chrono>
#include <immintrin.h>
#include <unordered_map>
#include <array>
#include <algorithm>
#include <tuple>
#include <regex>
#include <set>
#include <future>
#include <cmath>
#include <cstddef>
#include <sstream>

namespace StructureLimits {
namespace {
using Json=nlohmann::json;
ObservedInventory inventory;
PluginConfiguration configuration;
std::unique_ptr<InventoryJournal> journal;
std::unique_ptr<OwnerDirectoryStore> ownerDirectory;
UClass* supplyClass=nullptr;
bool installed=false,scanning=false,dirty=false;
bool runtimeHealthy=true;
bool acceptingEvents=false;
int stage=0,levelIndex=0,actorIndex=0;
std::size_t scanned=0,excluded=0,duplicates=0,scans=0;
struct ScanReference { AActor* actor; unsigned sources; };
struct ClassEvidence { std::string blueprint, shortName; bool structure=false, supplyCrate=false; };
std::unordered_map<std::string,ScanReference> scanIds;
std::unordered_map<UClass*,ClassEvidence> classEvidence;
std::map<std::string,std::string> observedStructureNames;
bool classCatalogOverflow=false;
bool residentTypeCatalogComplete=false;
std::array<std::size_t,3> sourceEntries{},sourceStructures{};
std::unordered_map<ULevel*,int> collectionSizes;
int initialLevelCount=0,priorStasisSize=-1;
std::size_t collectionMutations=0;
Json lastCompletedScan=nullptr;
std::map<std::string,ObservedStructure> currentStructureScan,lastStructureScan;
std::uint64_t stableStructureScans=0;
Json certificate=nullptr;
Json reloadState={{"state","idle"},{"request_id",0}};
Json tribeDirectory=Json::object(),playerMemberships=Json::array();
std::future<PluginConfiguration> reloadFuture;
std::optional<PluginConfiguration> reloadCandidate;
std::uint64_t reloadSequence=0;
std::chrono::steady_clock::time_point reloadDeadline;
std::set<std::string> playerPlacedWithoutOwner;
std::map<std::string,TWeakObjectPtr<APrimalStructure>> watchedActors;
bool actorWatchOverflow=false;
std::map<std::string,Json> scanExcluded,lastExcluded;
bool exclusionOverflow=false;
MapCalibration gpsCalibration;
std::unordered_map<int,std::string> teamTribes,playerSteam;
std::string ownerSnapshotStamp;
std::unordered_map<int,std::string> teamProofs,playerProofs;
std::unordered_map<int,int> playerTeams;
std::chrono::steady_clock::time_point nextScan,nextPublish;
struct WorkTiming {
    std::uint64_t slices=0,lastUs=0,maxUs=0;
    void Record(std::chrono::steady_clock::time_point start){
        lastUs=std::chrono::duration_cast<std::chrono::microseconds>(std::chrono::steady_clock::now()-start).count();
        maxUs=(std::max)(maxUs,lastUs);++slices;
    }
    Json Status() const{return {{"calls",slices},{"last_us",lastUs},{"max_us",maxUs}};}
};
struct TimedWork {
    WorkTiming& timing;std::chrono::steady_clock::time_point start=std::chrono::steady_clock::now();
    ~TimedWork(){timing.Record(start);}
};
WorkTiming ownerSliceTiming,ownerImmediateTiming,actorSliceTiming,statusTiming;
Json lastQuotaRegistryStatistics={{"valid",false},{"reason","not_checked"},{"diagnostic_only",true}};
struct OwnerCandidate {
    Json tribes=Json::object(),memberships=Json::array();
    std::unordered_map<int,std::string> teams,players,teamProofs,playerProofs;
    std::unordered_map<int,int> playerTeams;
};
struct OwnerNativeShape {
    void *world=nullptr,*mode=nullptr,*tribes=nullptr,*players=nullptr;
    int count=0,capacity=0,stride=0,playerCount=0;
    bool operator==(const OwnerNativeShape&) const=default;
};
struct OwnerRefreshWork {
    OwnerCandidate candidate;
    std::shared_ptr<const OwnerDirectory> offline;
    std::map<std::uint32_t,std::string>::const_iterator tribe,solo;
    OwnerNativeShape shape;
    std::string stamp,reason="not_started";
    bool active=false;
    int phase=0,index=0;
    std::uint64_t completed=0,restarted=0,entries=0,lastSliceEntries=0;
} ownerRefresh;
std::chrono::steady_clock::time_point nextOwnerRefresh;
bool Ready(){return ArkApi::GetApiUtils().GetStatus()==ArkApi::ServerStatus::Ready;}
std::string Text(const FString& value){return value.IsEmpty()?"":value.ToString();}
std::string ShortName(const std::string& value){const auto split=value.find_last_of('.');return split==std::string::npos?value:value.substr(split+1);}
const ClassEvidence* Classify(AActor* actor){
    if(!actor||!actor->ClassField())return nullptr;
    auto* cls=actor->ClassField();const auto found=classEvidence.find(cls);if(found!=classEvidence.end())return &found->second;
    if(classEvidence.size()>=8192){classCatalogOverflow=true;return nullptr;}
    FString full;cls->GetFullName(&full,nullptr);const auto name=Text(full);
    ClassEvidence value{NormalizeBlueprintKey(name),ShortName(name),actor->IsA(APrimalStructure::GetPrivateStaticClass()),supplyClass&&actor->IsA(supplyClass)};
    if(journal)journal->ClassRecord(value.blueprint+":"+value.shortName,
        {{"class_name",value.shortName},{"blueprint",value.blueprint},{"is_structure",value.structure},{"is_supply_crate",value.supplyCrate}});
    return &classEvidence.emplace(cls,std::move(value)).first->second;
}
bool DeathCache(APrimalStructure* structure){
    if(!structure||!structure->IsA(APrimalStructureItemContainer::GetPrivateStaticClass()))return false;
    auto* container=static_cast<APrimalStructureItemContainer*>(structure);
    return IsGeneratedDeathCache(container->bUseDeathCacheCharacterID().Get(),static_cast<double>(container->DeathCacheCreationTimeField()));
}
std::string ActorName(AActor* actor){FString name;if(actor)actor->GetFullName(&name,nullptr);return Text(name);}
void WatchActor(APrimalStructure* structure){
    if(!structure||structure->IsPendingKillPending())return;
    const auto name=ActorName(structure);
    if(watchedActors.size()>=65536&&!watchedActors.count(name)){actorWatchOverflow=true;SuspendPlacementRuntime("actor_watch_capacity");return;}
    watchedActors.insert_or_assign(name,GetWeakReference(structure));
}
bool PlayerReference(AActor* actor){
    // Native wild creatures can have a nonzero NPC team. Query the engine's
    // tame state and follow both links; never treat an NPC team as a player ID.
    std::array<AActor*,8> links{};unsigned count=0;if(actor)links[count++]=actor;
    for(unsigned index=0;index<count;++index){
        auto* current=links[index];
        if(current->IsA(AShooterPlayerController::GetPrivateStaticClass())||current->IsA(AShooterCharacter::GetPrivateStaticClass()))return true;
        if(current->IsA(APrimalDinoCharacter::GetPrivateStaticClass())){
            auto* dino=static_cast<APrimalDinoCharacter*>(current);
            if(dino->BPIsTamed()||dino->TamingTeamIDField()!=0)return true;
        }else if(current->TargetingTeamField()!=0)return true;
        for(auto* next:{current->OwnerField(),static_cast<AActor*>(current->InstigatorField())})if(next){
            bool seen=false;for(unsigned prior=0;prior<count;++prior)if(links[prior]==next){seen=true;break;}
            if(!seen){if(count==links.size())return true;links[count++]=next;}
        }
    }
    return false;
}
Json ReferenceEvidence(AActor* actor){
    if(!actor)return nullptr;
    Json result={{"targeting_team",actor->TargetingTeamField()}};
    if(actor->IsA(APrimalDinoCharacter::GetPrivateStaticClass())){
        auto* dino=static_cast<APrimalDinoCharacter*>(actor);
        result["is_tamed"]=dino->BPIsTamed();result["taming_team_id"]=dino->TamingTeamIDField();
    }
    return result;
}
Json PlacementItemEvidence(APrimalStructure* structure){
    Json result={{"item_structure_blueprint",nullptr},{"matches_item_structure",nullptr}};
    auto* itemClass=structure->ConsumesPrimalItemField().uClass;
    if(!itemClass)return result;
    // Only inspect an already loaded CDO. Nulls and mod overrides remain
    // unknown evidence; a mismatch never excludes an actor automatically.
    auto* item=itemClass->GetDefaultObject(false);
    if(!item||!item->IsA(UPrimalItem::GetPrivateStaticClass()))return result;
    auto* actorClass=static_cast<UPrimalItem*>(item)->StructureToBuildField().uClass;
    if(!actorClass)return result;
    FString name;actorClass->GetFullName(&name,nullptr);
    result["item_structure_blueprint"]=NormalizeBlueprintKey(Text(name));
    result["matches_item_structure"]=structure->IsA(actorClass);
    return result;
}
Json Record(const ObservedStructure& record){
    Json result={{"structure_id",record.id},{"blueprint",record.blueprint},{"targeting_team",record.targetingTeam},
        {"player_data_id",static_cast<std::uint32_t>(record.playerId)},{"steam_id",record.steamId},{"tribe_id",record.tribeId},
        {"placement_confirmed",record.placementConfirmed},{"coordinates_available",record.hasCoordinates},{"owner_source",record.ownerSource},
        {"actor_name",record.actorName},{"actor_full_name",record.actorFullName},{"observed_sources",record.observedSources}};
    if(record.hasCoordinates)result["position"]={{"x",record.x},{"y",record.y},{"z",record.z},{"latitude",record.latitude},{"longitude",record.longitude}};
    return result;
}
// Exact physical/ownership identity, independent of transient source flags and
// placement callbacks. Equal totals alone cannot certify a census.
auto CensusIdentity(const ObservedStructure& record){
    return std::tie(record.blueprint,record.actorFullName,record.targetingTeam,
        record.playerId,record.tribeId,record.steamId,record.hasCoordinates,
        record.x,record.y,record.z);
}
std::string InventoryDigest(){
    return journal?journal->DigestForRevision(inventory.Revision()):std::string();
}
Json ReconciliationStatus(){
    std::size_t missing=0,changed=0,extra=0,unresolved=0;
    const auto owners=ownerDirectory?ownerDirectory->Snapshot():nullptr;
    for(const auto& [id,value]:inventory.Records()){
        const auto found=lastStructureScan.find(id);
        if(found==lastStructureScan.end())++missing;
        else if(CensusIdentity(found->second)!=CensusIdentity(value))++changed;
        const auto expectedTeam=std::to_string(static_cast<std::uint32_t>(value.targetingTeam));
        const bool tribeProof=value.ownerSource=="native_tribe"||
            (value.ownerSource=="offline_checkpoint_tribe"&&owners&&owners->valid&&
             owners->tribes.count(static_cast<std::uint32_t>(value.targetingTeam)));
        const bool tribe=tribeProof&&!value.tribeId.empty()&&value.tribeId==expectedTeam&&value.targetingTeam!=0&&value.targetingTeam!=-1;
        const bool soloProof=value.ownerSource=="native_solo"||
            (value.ownerSource=="offline_checkpoint_solo"&&owners&&owners->valid&&
             owners->solos.count(static_cast<std::uint32_t>(value.playerId))&&
             owners->solos.at(static_cast<std::uint32_t>(value.playerId))==value.steamId);
        const bool solo=value.tribeId.empty()&&value.playerId!=0&&value.playerId!=-1&&
            value.targetingTeam!=0&&value.targetingTeam!=-1&&value.steamId.size()==17&&
            value.steamId.find_first_not_of("0123456789")==std::string::npos&&
            soloProof;
        if(!tribe&&!solo)++unresolved;
    }
    for(const auto& [id,value]:lastStructureScan)if(!inventory.Records().count(id))++extra;
    const bool collectionsStable=!lastCompletedScan.is_null()&&lastCompletedScan.value("collection_mutations",1u)==0;
    const bool stable=!lastCompletedScan.is_null()&&
        lastCompletedScan.value("duplicate_ids",1u)==0&&
        lastCompletedScan.value("unique_structures",std::size_t(0))==lastStructureScan.size()&&
        !classCatalogOverflow&&!exclusionOverflow&&!actorWatchOverflow&&inventory.Conflicts()==0;
    const bool matching=stable&&!missing&&!changed&&!extra;
    return {{"scan_matches_ledger",matching},{"ledger_absent_from_scan",missing},
        {"scan_collections_stable",collectionsStable},
        {"changed_since_scan",changed},{"scan_absent_from_ledger",extra},{"unresolved_owners",unresolved},
        {"live_checkpoint_consistent",matching&&!unresolved&&runtimeHealthy&&acceptingEvents&&Ready()&&journal&&journal->Healthy()},
        {"independent_save_audit_required",true},{"cap_activation_available",!certificate.is_null()&&certificate.value("inventory_digest",std::string())==InventoryDigest()}};
}
bool ReadOwnerShape(OwnerNativeShape& shape){
    auto* world=ArkApi::GetApiUtils().GetWorld();if(!world)return false;
    shape={};shape.world=world;
    auto& players=world->PlayerControllerListField();
    if(players.Num()<0||players.Num()>65536||players.Max()<players.Num()||
       (players.Num()&&!players.GetData()))return false;
    shape.players=players.GetData();shape.playerCount=players.Num();
    if(auto* mode=static_cast<AShooterGameMode*>(world->AuthorityGameModeField())){
        shape.mode=mode;
        auto& tribes=*GetNativePointerField<TArray<FTribeData>*>(mode,"AShooterGameMode.TribesData");
        shape.tribes=tribes.GetData();shape.count=tribes.Num();shape.capacity=tribes.Max();shape.stride=GetStructSize<FTribeData>();
        if(!ValidBorrowedNativeArray<FTribeData>(shape.tribes,shape.count,shape.capacity,shape.stride))return false;
    }
    return true;
}
std::string OwnerStamp(const std::shared_ptr<const OwnerDirectory>& offline){
    return offline?offline->fingerprint+"/"+offline->state+"/"+offline->automaticRefresh:"disabled";
}
void AddNativeTribe(OwnerCandidate& result,FTribeData* tribe){
    if(!tribe)return;const int id=tribe->TribeIDField();if(id==0||id==-1)return;
    const auto key=std::to_string(static_cast<std::uint32_t>(id));
    result.teams[id]=key;result.teamProofs[id]="native_tribe";
    result.tribes[key]={{"tribe_id",key},{"tribe_name",Text(tribe->TribeNameField())}};
}
void AddConnectedOwner(OwnerCandidate& result,AShooterPlayerController* player){
    if(!player)return;
    auto* state=static_cast<AShooterPlayerState*>(player->PlayerStateField());
    if(!state)return; // PlayerState can be absent during connection/disconnection.
    const auto steam=ArkApi::GetApiUtils().GetSteamIdFromController(player);
    const auto playerId=ArkApi::GetApiUtils().GetPlayerID(player);
    if(auto* tribe=state->MyTribeDataField()){
        const int id=tribe->TribeIDField();
        if(id!=0&&id!=-1&&player->TargetingTeamField()==id){
            AddNativeTribe(result,tribe);
            if(steam)result.memberships.push_back({{"steam_id",std::to_string(steam)},{"player_data_id",playerId},
                {"tribe_id",std::to_string(static_cast<std::uint32_t>(id))},{"tribe_name",Text(tribe->TribeNameField())},{"source","native_connected"}});
            return;
        }
    }
    if(state->GetTribeId()<=0&&steam&&playerId&&playerId<0xffffffffULL&&player->TargetingTeamField()!=0&&player->TargetingTeamField()!=-1){
        result.players[static_cast<int>(playerId)]=std::to_string(steam);
        result.playerProofs[static_cast<int>(playerId)]="native_solo";
        result.playerTeams[static_cast<int>(playerId)]=player->TargetingTeamField();
    }
}
bool BeginOwnerRefresh(){
    OwnerNativeShape shape;
    if(!ReadOwnerShape(shape)){
        ownerRefresh.active=false;ownerRefresh.reason="native_array_unavailable";
        nextOwnerRefresh=std::chrono::steady_clock::now()+std::chrono::seconds(1);dirty=true;return false;
    }
    if(ownerRefresh.active)++ownerRefresh.restarted;
    ownerRefresh.candidate=OwnerCandidate();ownerRefresh.shape=shape;
    ownerRefresh.offline=ownerDirectory?ownerDirectory->Snapshot():nullptr;
    ownerRefresh.stamp=OwnerStamp(ownerRefresh.offline);
    ownerRefresh.phase=2;ownerRefresh.index=0;ownerRefresh.entries=0;
    if(ownerRefresh.offline&&ownerRefresh.offline->valid){
        ownerRefresh.tribe=ownerRefresh.offline->tribes.begin();ownerRefresh.solo=ownerRefresh.offline->solos.begin();ownerRefresh.phase=0;
    }
    ownerRefresh.active=true;ownerRefresh.reason="refresh_in_progress";return true;
}
bool OwnerInputsUnchanged(){
    OwnerNativeShape current;
    return ReadOwnerShape(current)&&current==ownerRefresh.shape&&
        OwnerStamp(ownerDirectory?ownerDirectory->Snapshot():nullptr)==ownerRefresh.stamp;
}
void AdvanceOwnerRefresh(std::chrono::steady_clock::time_point deadline,std::size_t limit){
    if(limit==64)ownerRefresh.lastSliceEntries=0;
    if(!ownerRefresh.active)return;
    if(!OwnerInputsUnchanged()){
        ownerRefresh.active=false;ownerRefresh.reason="inputs_changed";++ownerRefresh.restarted;
        nextOwnerRefresh={};dirty=true;return;
    }
    CooperativeBudget budget(deadline,limit);
    auto& result=ownerRefresh.candidate;
    while(ownerRefresh.active&&budget.Take()){
        ++ownerRefresh.entries;
        if(ownerRefresh.phase==0){
            if(ownerRefresh.tribe==ownerRefresh.offline->tribes.end()){ownerRefresh.phase=1;continue;}
            const auto& [id,key]=*ownerRefresh.tribe++;
            result.teams[static_cast<int>(id)]=key;result.teamProofs[static_cast<int>(id)]="offline_checkpoint_tribe";
            result.tribes[key]={{"tribe_id",key},{"tribe_name",ownerRefresh.offline->tribeNames.count(id)?ownerRefresh.offline->tribeNames.at(id):std::string()}};
        }else if(ownerRefresh.phase==1){
            if(ownerRefresh.solo==ownerRefresh.offline->solos.end()){ownerRefresh.phase=2;continue;}
            const auto& [id,key]=*ownerRefresh.solo++;
            result.players[static_cast<int>(id)]=key;result.playerProofs[static_cast<int>(id)]="offline_checkpoint_solo";
            result.playerTeams[static_cast<int>(id)]=static_cast<int>(id);
        }else if(ownerRefresh.phase==2){
            if(ownerRefresh.index>=ownerRefresh.shape.count){ownerRefresh.phase=3;ownerRefresh.index=0;continue;}
            // No native record pointer survives this entry. The shape is checked
            // again on every slice, including before publishing a complete result.
            AddNativeTribe(result,BorrowedNativeArrayAt<FTribeData>(ownerRefresh.shape.tribes,ownerRefresh.shape.count,
                ownerRefresh.shape.capacity,ownerRefresh.shape.stride,ownerRefresh.index++));
        }else if(ownerRefresh.phase==3){
            if(ownerRefresh.index>=ownerRefresh.shape.playerCount){ownerRefresh.phase=4;continue;}
            auto* world=ArkApi::GetApiUtils().GetWorld();
            auto weak=world->PlayerControllerListField()[ownerRefresh.index++];
            AddConnectedOwner(result,static_cast<AShooterPlayerController*>(weak.Get()));
        }else{
            if(!OwnerInputsUnchanged()){
                ownerRefresh.active=false;ownerRefresh.reason="inputs_changed";++ownerRefresh.restarted;nextOwnerRefresh={};dirty=true;break;
            }
            // Only complete candidates become visible. A cancelled refresh
            // preserves the last published observational directory.
            tribeDirectory.swap(result.tribes);playerMemberships.swap(result.memberships);
            teamTribes.swap(result.teams);playerSteam.swap(result.players);
            teamProofs.swap(result.teamProofs);playerProofs.swap(result.playerProofs);playerTeams.swap(result.playerTeams);
            ownerSnapshotStamp=ownerRefresh.stamp;ownerRefresh.active=false;ownerRefresh.reason="complete";
            ++ownerRefresh.completed;nextOwnerRefresh=std::chrono::steady_clock::now()+std::chrono::seconds(5);dirty=true;
        }
    }
    if(limit==64)ownerRefresh.lastSliceEntries=budget.Used();
}
bool RefreshOwners(){
    // Enforcement and explicit player queries still require a fresh complete
    // directory in this invocation. Never authorize a placement with a partial
    // or merely cached observational refresh.
    TimedWork timer{ownerImmediateTiming};
    if(!BeginOwnerRefresh())return false;
    AdvanceOwnerRefresh((std::chrono::steady_clock::time_point::max)(),(std::numeric_limits<std::size_t>::max)());
    return ownerRefresh.reason=="complete";
}
std::optional<ObservedStructure> Capture(APrimalStructure* structure,bool removing=false){
    if(!structure||!structure->ClassField()||structure->bIsPreviewStructure().Get()||
       (!removing&&structure->IsPendingKillPending())||
       (supplyClass&&structure->IsA(supplyClass))||DeathCache(structure))return std::nullopt;
    ObservedStructure value;value.id=std::to_string(structure->StructureIDField());
    value.targetingTeam=structure->TargetingTeamField();value.playerId=structure->OwningPlayerIDField();
    if(value.id=="0"||(!value.targetingTeam&&!value.playerId))return std::nullopt;
    if(const auto* type=Classify(structure))value.blueprint=type->blueprint;
    const auto displayName=Text(structure->DescriptiveNameField());
    if(!displayName.empty()&&displayName.size()<=480&&displayName.find_first_of("\r\n<>")==std::string::npos)
        observedStructureNames[value.blueprint]=displayName;
    else {FString name;structure->ClassField()->GetFullName(&name,nullptr);value.blueprint=NormalizeBlueprintKey(Text(name));}
    FString actorName;structure->GetFullName(&actorName,nullptr);
    value.actorFullName=Text(actorName);value.actorName=ShortName(value.actorFullName);
    value.ownerSource="unresolved";
    if(auto tribe=teamTribes.find(value.targetingTeam);tribe!=teamTribes.end()){
        value.tribeId=tribe->second;value.ownerSource=teamProofs[value.targetingTeam];
    }else if(auto player=playerSteam.find(value.playerId);player!=playerSteam.end()&&value.targetingTeam==playerTeams[value.playerId]){
        value.steamId=player->second;value.ownerSource=playerProofs[value.playerId];
    }
    if(auto* root=structure->RootComponentField()){
        float xyz[4]{};_mm_storeu_ps(xyz,root->ComponentToWorldField().Translation);
        value.x=xyz[0];value.y=xyz[1];value.z=xyz[2];
        auto* world=ArkApi::GetApiUtils().GetWorld();
        if(world&&world->GetWorldSettings(false,true)){
            auto* settings=static_cast<APrimalWorldSettings*>(world->GetWorldSettings(false,true));
            gpsCalibration={settings->LatitudeScaleField(),settings->LongitudeScaleField(),settings->LatitudeOriginField(),settings->LongitudeOriginField()};
            if(const auto coords=PreciseMapPosition(xyz[0],xyz[1],gpsCalibration)){
                value.latitude=coords->latitude;value.longitude=coords->longitude;value.hasCoordinates=true;}
        }
    }
    return value;
}
Json Status(bool includeRecords,bool includeCatalog=false){
    TimedWork timer{statusTiming};
    const bool certified=!certificate.is_null()&&(certificate.value("inventory_digest",std::string())==InventoryDigest()||GeneralEnforcementActive());
    Json state={{"format","arkland-structure-limits-observed-v2"},{"plugin_version",ARKLAND_PLUGIN_VERSION},
        {"run_id",journal?journal->RunId():std::string()},{"inventory_revision",inventory.Revision()},
        {"inventory_digest",InventoryDigest()},{"ownership_scope","player_ownership_and_verified_unowned_v1"},
        {"instance",configuration.Identity().displayId},{"canonical_instance_path",configuration.Identity().canonicalInstancePath},
        {"complete_inventory",certified||QuotaPilotActive()},{"enforcement",GeneralEnforcementActive()},
        {"inventory_certificate_state",certified?"certified_current":certificate.is_null()?"uncertified":"revision_changed"},
        {"reason",GeneralEnforcementActive()?"general_enforcement_active_with_live_registry":"general_enforcement_inactive; inspect placement.general_enforcement"},
        {"observed_structures",inventory.Records().size()},{"removed_this_boot",inventory.RemovedCount()},
        {"identity_conflicts",inventory.Conflicts()},{"scan_duplicate_ids",duplicates},{"scan_in_progress",scanning},
        {"completed_scans",scans},{"actors_visited",scanned},{"excluded_actors",excluded},
        {"runtime_healthy",runtimeHealthy&&acceptingEvents&&Ready()},{"journal_healthy",journal&&journal->Healthy()},{"journal_pending",journal?journal->Pending():0},
        {"journal_last_error",journal?journal->LastError():"not_started"},{"journal_io_failures",journal?journal->IoFailures():0},
        {"last_completed_scan",lastCompletedScan},{"class_catalog_overflow",classCatalogOverflow},{"known_tribes",teamTribes.size()},
        {"excluded_identity_actors",lastExcluded.size()},{"excluded_identity_overflow",exclusionOverflow},
        {"actor_watch_count",watchedActors.size()},{"actor_watch_overflow",actorWatchOverflow},
        {"updated_at_unix",std::chrono::duration_cast<std::chrono::seconds>(std::chrono::system_clock::now().time_since_epoch()).count()}};
    state["class_catalog_count"]=classEvidence.size();
    state["resident_type_catalog_complete"]=residentTypeCatalogComplete;
    state["configuration_reload"]=reloadState;
    state["tribes"]=tribeDirectory;state["player_memberships"]=playerMemberships;
    state["configuration"]={{"LPG",configuration.limits.globalPrimary},{"ExtraPercentage",configuration.limits.extraPercentage},{"SpecificBlueprints",Json::array()}};
    for(const auto& [blueprint,primary]:configuration.limits.specificPrimary){
        state["configuration"]["SpecificBlueprints"].push_back({{"Blueprint",blueprint},{"LEG",primary},{"Name",configuration.limits.specificNames.count(blueprint)?configuration.limits.specificNames.at(blueprint):std::string()}});
        if (configuration.limits.specificExtraOverrides.count(blueprint))
            state["configuration"]["SpecificBlueprints"].back()["LEE"] = configuration.limits.specificExtraOverrides.at(blueprint);
    }
    state["capabilities"]={{"configuration_reload",true},{"isolated_extra_pilot",true},{"persistent_license_sync",true},{"general_enforcement",false}};
    state["capabilities"]["general_enforcement_implemented"]=true;
    // Commercial readiness requires a completed real-denial retention audit;
    // merely enabling the implementation never unlocks the purchase endpoint.
    state["capabilities"]["general_enforcement"]=GeneralRetentionVerified();
    state["placement"]=PlacementRuntimeStatus();
    state["capabilities"]["specific_extra_override"]=true;
    state["capabilities"]["verified_teleport_spot"]=true;
    state["scoped_enforcement"]=state["placement"]["scoped_enforcement"];
    state["reconciliation"]=ReconciliationStatus();
    // Status must not trigger a full native registry walk. These are historical
    // diagnostics from an actual validation, never authority for enforcement.
    state["quota_registry"]=lastQuotaRegistryStatistics;
    const auto validationAge=state["updated_at_unix"].get<std::int64_t>()-lastQuotaRegistryStatistics.value("checked_at_unix",std::int64_t(0));
    if(lastQuotaRegistryStatistics.value("valid",false)&&
       (validationAge<0||validationAge>5||lastQuotaRegistryStatistics.value("checked_inventory_revision",std::uint64_t(0))!=inventory.Revision())){
        state["quota_registry"]["valid"]=false;state["quota_registry"]["reason"]="validation_not_current";
    }
    state["owner_refresh"]={{"in_progress",ownerRefresh.active},{"state",ownerRefresh.reason},
        {"completed",ownerRefresh.completed},{"restarts",ownerRefresh.restarted},{"entries",ownerRefresh.entries},
        {"last_slice_entries",ownerRefresh.lastSliceEntries},{"entry_limit",64},{"target_us",500},
        {"publication","complete_candidates_only"}};
    state["work_timings"]={{"owners_cooperative",ownerSliceTiming.Status()},
        {"owners_synchronous",ownerImmediateTiming.Status()},{"actor_slice",actorSliceTiming.Status()},
        {"status_build",statusTiming.Status()},{"shared_scan_target_us",2000},{"cooperative_not_preemptive",true}};
    if(ownerDirectory){const auto owners=ownerDirectory->Snapshot();
        state["offline_owners"]={{"state",owners->state},{"verified",owners->valid},{"tribes",owners->tribes.size()},
            {"solos",owners->solos.size()},{"sources",owners->sources.size()},{"index_sha256",owners->fingerprint},{"automatic_refresh",owners->automaticRefresh}};}
    state["gps_calibration"]={{"latitude_scale",gpsCalibration.latitudeScale},{"longitude_scale",gpsCalibration.longitudeScale},
        {"latitude_origin",gpsCalibration.latitudeOrigin},{"longitude_origin",gpsCalibration.longitudeOrigin},{"rounded",false}};
    if(includeCatalog){
        // The journal worker assembles class_catalog from immutable deltas.
        state["class_catalog"]=Json::array();
        state["excluded_structure_actors"]=Json::array();for(const auto& [name,value]:lastExcluded)state["excluded_structure_actors"].push_back(value);}
    if(includeRecords){state["structures"]=Json::array();for(const auto& [id,value]:inventory.Records())state["structures"].push_back(Record(value));}
    return state;
}
void ScanActor(AActor* actor,unsigned source){
    ++scanned;++sourceEntries[source];Classify(actor);
    if(!actor||!actor->IsA(APrimalStructure::GetPrivateStaticClass()))return;
    WatchActor(static_cast<APrimalStructure*>(actor));
    auto record=Capture(static_cast<APrimalStructure*>(actor));
    if(!record){++excluded;
        auto* structure=static_cast<APrimalStructure*>(actor);
        const auto* type=Classify(actor);
        if(type&&!type->supplyCrate&&!structure->bIsPreviewStructure().Get()&&!structure->IsPendingKillPending()&&
            (DeathCache(structure)||!structure->StructureIDField()||(!structure->TargetingTeamField()&&!structure->OwningPlayerIDField()))){
            FString full;structure->GetFullName(&full,nullptr);const auto name=Text(full);
            if(scanExcluded.size()<4096||scanExcluded.count(name)){
                Json evidence={{"actor_name",ShortName(name)},{"actor_full_name",name},{"class_name",type->shortName},
                    {"blueprint",type->blueprint},{"structure_id",std::to_string(structure->StructureIDField())},
                    {"targeting_team",structure->TargetingTeamField()},{"player_data_id",static_cast<std::uint32_t>(structure->OwningPlayerIDField())},
                    {"net_startup",structure->bNetStartup().Get()},{"loaded_from_save",structure->bLoadedFromSaveGame().Get()},
                    {"environment_structure",structure->bIsEnvironmentStructure().Get()},
                    {"is_placing_player_structure",structure->bIsPlacingPlayerStructure().Get()},
                    {"owner_name",Text(structure->OwnerNameField())},
                    {"owning_player_name",Text(structure->OwningPlayerNameField())},
                    {"has_player_owner_reference",PlayerReference(structure->OwnerField())||PlayerReference(structure->InstigatorField())},
                    {"owner_reference_evidence",ReferenceEvidence(structure->OwnerField())},
                    {"instigator_reference_evidence",ReferenceEvidence(structure->InstigatorField())},
                    {"player_placement_observed",playerPlacedWithoutOwner.count(name)!=0},
                    {"owner_actor_blueprint",[&]{const auto* type=Classify(structure->OwnerField());return type?type->blueprint:std::string();}()},
                    {"instigator_blueprint",[&]{const auto* type=Classify(structure->InstigatorField());return type?type->blueprint:std::string();}()},
                    {"original_creation_time",static_cast<double>(structure->OriginalCreationTimeField())},
                    {"consumed_item_blueprint",[&]{FString name;if(auto* type=structure->ConsumesPrimalItemField().uClass)type->GetFullName(&name,nullptr);return NormalizeBlueprintKey(Text(name));}()},
                    {"reason",DeathCache(structure)?"generated_death_cache":!structure->StructureIDField()?"missing_structure_id":"missing_player_ownership"}};
                if(structure->IsA(APrimalStructureItemContainer::GetPrivateStaticClass())){
                    auto* container=static_cast<APrimalStructureItemContainer*>(structure);
                    evidence["death_cache_character_id_marker"]=container->bUseDeathCacheCharacterID().Get();
                    evidence["death_cache_creation_time"]=static_cast<double>(container->DeathCacheCreationTimeField());}
                evidence.update(PlacementItemEvidence(structure));
                if(auto* root=structure->RootComponentField()){float xyz[4]{};_mm_storeu_ps(xyz,root->ComponentToWorldField().Translation);
                    evidence["xyz"]={xyz[0],xyz[1],xyz[2]};}
                scanExcluded[name]=std::move(evidence);
            }else exclusionOverflow=true;
        }
        return;}
    const unsigned mask=1u<<source;record->observedSources=mask;
    const auto prior=scanIds.find(record->id);
    if(prior!=scanIds.end()){
        if(prior->second.actor!=actor){++duplicates;return;}
        if(!(prior->second.sources&mask)){++sourceStructures[source];prior->second.sources|=mask;}
    }else{scanIds.emplace(record->id,ScanReference{actor,mask});++sourceStructures[source];}
    const auto change=inventory.Observe(*record);
    // Capture the actual reconciled record after attribution, including native
    // evidence retained by the ledger. Repeated sources must not mask conflicts.
    if(change!=ObservedInventory::Change::Conflict&&change!=ObservedInventory::Change::Invalid&&
       change!=ObservedInventory::Change::Tombstoned)
        currentStructureScan[record->id]=inventory.Records().at(record->id);
    if(change==ObservedInventory::Change::Added||change==ObservedInventory::Change::Updated){
        journal->Record(record->id,Record(inventory.Records().at(record->id)),inventory.Revision());dirty=true;}
}
void PollConfigurationReload(){
    if(reloadState.value("state",std::string())!="pending")return;
    try{
        if(!reloadCandidate){
            if(!reloadFuture.valid()||reloadFuture.wait_for(std::chrono::seconds(0))!=std::future_status::ready)return;
            reloadCandidate=reloadFuture.get();
            const auto& c=*reloadCandidate;
            if(std::tie(c.enabled,c.observationProbeEnabled,c.lifecycleObservationEnabled,c.lifecycleBeginPlayObservationEnabled,c.residentInventoryProbeEnabled,c.liveInventoryEnabled,c.placementPilotEnabled,c.enforcementRequiresValidatedInventory,c.mapName,c.instancePath,c.localSnapshotFile,c.localOutboxDirectory,c.offlineOwnersFile)!=
               std::tie(configuration.enabled,configuration.observationProbeEnabled,configuration.lifecycleObservationEnabled,configuration.lifecycleBeginPlayObservationEnabled,configuration.residentInventoryProbeEnabled,configuration.liveInventoryEnabled,configuration.placementPilotEnabled,configuration.enforcementRequiresValidatedInventory,configuration.mapName,configuration.instancePath,configuration.localSnapshotFile,configuration.localOutboxDirectory,configuration.offlineOwnersFile))
                throw std::runtime_error("Only LPG, ExtraPercentage and SpecificBlueprints can be reloaded; identity, storage and hook changes require a plugin update");
        }
        if(!journal||!journal->Healthy())throw std::runtime_error("Journal is not healthy; previous configuration preserved");
        if(!ReloadPlacementConfiguration(reloadCandidate->limits)){
            if(std::chrono::steady_clock::now()>reloadDeadline)throw std::runtime_error("Placement still in progress; previous configuration preserved, retry later");
            return;
        }
        std::swap(configuration.limits,reloadCandidate->limits);
        reloadState["state"]="applied";reloadState["error"]="";
        journal->Event({{"type","configuration_reloaded"},{"request_id",reloadSequence},{"LPG",configuration.limits.globalPrimary},{"ExtraPercentage",configuration.limits.extraPercentage}});
        reloadCandidate.reset();dirty=true;nextPublish={};
    }catch(const std::exception& error){reloadCandidate.reset();reloadState["state"]="failed";reloadState["error"]=error.what();dirty=true;nextPublish={};}
}
void RconReload(RCONClientConnection* connection,RCONPacket* packet,UWorld*){
    Json response;
    try{
        if(!runtimeHealthy||!acceptingEvents||!Ready())throw std::runtime_error("Runtime is not ready");
        if(reloadState.value("state",std::string())=="pending")throw std::runtime_error("A reload request is already pending");
        const auto path=std::filesystem::u8path(ArkApi::Tools::GetCurrentDir()+"/ArkApi/Plugins/StructureLimits/config.json");
        reloadFuture=std::async(std::launch::async,[path]{
            if(std::filesystem::file_size(path)>2*1024*1024)throw std::runtime_error("Configuration exceeds 2 MiB");
            return LoadPluginConfiguration(path);
        });
        reloadCandidate.reset();++reloadSequence;reloadDeadline=std::chrono::steady_clock::now()+std::chrono::seconds(5);
        reloadState={{"state","pending"},{"request_id",reloadSequence},{"error",""}};
        response={{"accepted",true},{"request_id",reloadSequence},{"run_id",journal->RunId()}};
        dirty=true;
    }catch(const std::exception& error){response={{"accepted",false},{"error",error.what()}};}
    FString text(ArkApi::Tools::Utf8Decode(response.dump()).c_str());connection->SendMessageW(packet->Id,0,&text);
}
void TickBody(){
    if(!journal||!acceptingEvents||!Ready())return;
    auto* world=ArkApi::GetApiUtils().GetWorld();if(!world)return;
    PollConfigurationReload();
    const auto now=std::chrono::steady_clock::now();
    const auto deadline=now+std::chrono::milliseconds(2);
    if(ownerRefresh.active||now>=nextOwnerRefresh){
        TimedWork timer{ownerSliceTiming};
        if(!ownerRefresh.active)BeginOwnerRefresh();
        if(ownerRefresh.active)AdvanceOwnerRefresh(now+std::chrono::microseconds(500),64);
    }
    if(!ownerRefresh.completed){
        if(dirty&&now>=nextPublish){journal->State(Status(false,true));dirty=false;nextPublish=now+std::chrono::seconds(5);}
        return;
    }
    if(!scanning&&now>=nextScan){
        scanning=true;stage=0;levelIndex=0;actorIndex=0;scanned=0;excluded=0;duplicates=0;scanIds.clear();
        sourceEntries={};sourceStructures={};collectionSizes.clear();collectionMutations=0;priorStasisSize=-1;scanExcluded.clear();
        currentStructureScan.clear();
        initialLevelCount=GetNativePointerField<TArray<ULevel*>*>(world,"UWorld.Levels")->Num();
    }
    {
    TimedWork timer{actorSliceTiming};
    for(CooperativeBudget budget(deadline,512);scanning&&budget.Take();){
        if(stage==0){
            auto* level=world->PersistentLevelField();
            if(!level){stage=1;actorIndex=0;continue;}
            const auto& actors=*GetNativePointerField<TArray<AActor*>*>(level,"ULevelBase.Actors");
            auto [sizeIt,first]=collectionSizes.emplace(level,actors.Num());if(!first&&sizeIt->second!=actors.Num()){++collectionMutations;sizeIt->second=actors.Num();}
            if(actorIndex>=actors.Num()){stage=1;actorIndex=0;continue;}
            ScanActor(actors[actorIndex++],0);
        }else if(stage==1){
            const auto& levels=*GetNativePointerField<TArray<ULevel*>*>(world,"UWorld.Levels");
            if(levels.Num()!=initialLevelCount){++collectionMutations;initialLevelCount=levels.Num();}
            if(levelIndex>=levels.Num()){stage=2;actorIndex=0;continue;}
            auto* level=levels[levelIndex];
            if(!level||level==world->PersistentLevelField()){++levelIndex;actorIndex=0;continue;}
            const auto& actors=*GetNativePointerField<TArray<AActor*>*>(level,"ULevelBase.Actors");
            auto [sizeIt,first]=collectionSizes.emplace(level,actors.Num());if(!first&&sizeIt->second!=actors.Num()){++collectionMutations;sizeIt->second=actors.Num();}
            if(actorIndex>=actors.Num()){++levelIndex;actorIndex=0;continue;}
            ScanActor(actors[actorIndex++],1);
        }else{
            if(stage==2){
                auto& stasis=world->LocalStasisActorsField();
                if(priorStasisSize>=0&&priorStasisSize!=stasis.Num())++collectionMutations;priorStasisSize=stasis.Num();
                if(actorIndex<stasis.Num()){ScanActor(stasis[actorIndex++].Get(),2);continue;}
                stage=3;actorIndex=0;
            }
            // Include SDK type facts from already-resident objects/CDOs. A save
            // can retain a creature whose last live instance has despawned;
            // no actor is added to ownership/counts by this metadata pass.
            auto& objects=Globals::GUObjectArray()().ObjObjects;
            if(!residentTypeCatalogComplete&&actorIndex<objects.NumElements){
                auto* slot=objects.GetObjectPtr(actorIndex++);
                if(slot&&slot->Object&&slot->Object->IsA(AActor::GetPrivateStaticClass())){
                    auto* actor=static_cast<AActor*>(slot->Object);
                    if(!actor->IsPendingKillPending())Classify(actor);
                }
                continue;
            }
            {
                residentTypeCatalogComplete=true;
                scanning=false;++scans;nextScan=now+std::chrono::seconds(30);dirty=true;
                lastExcluded=std::move(scanExcluded);
                const bool identical=currentStructureScan.size()==lastStructureScan.size()&&
                    std::equal(currentStructureScan.begin(),currentStructureScan.end(),lastStructureScan.begin(),
                        [](const auto& a,const auto& b){return a.first==b.first&&CensusIdentity(a.second)==CensusIdentity(b.second);});
                stableStructureScans=!duplicates&&!collectionMutations&&identical?stableStructureScans+1:0;
                lastStructureScan=std::move(currentStructureScan);
                lastCompletedScan={{"sequence",scans},{"unique_structures",scanIds.size()},
                    {"entries",sourceEntries},{"unique_structures_by_source",sourceStructures},
                    {"collection_mutations",collectionMutations},{"duplicate_ids",duplicates},
                    {"consecutive_identical_structure_scans",stableStructureScans},
                    {"inventory_revision",inventory.Revision()},
                    {"completed_at_unix",std::chrono::duration_cast<std::chrono::seconds>(std::chrono::system_clock::now().time_since_epoch()).count()}};
                Log::GetLog()->info("StructureLimits inventory: observed={} scans={} visited={} excluded={} duplicate_ids={} complete=false enforcement=false",inventory.Records().size(),scans,scanned,excluded,duplicates);
                break;
            }
        }
    }
    }
    if(dirty&&now>=nextPublish){journal->State(Status(false,true));dirty=false;nextPublish=now+std::chrono::seconds(5);}
}
void Tick(float){
    if(!runtimeHealthy)return;
    try {TickBody();}
    catch(const std::exception& error){runtimeHealthy=false;
        SuspendPlacementRuntime("live_inventory_runtime_error");
        Log::GetLog()->error("StructureLimits live inventory suspended: {}",error.what());}
}
void ShowLimits(AShooterPlayerController* player,FString*,bool){
    if(!Ready()||!player)return;
    RefreshOwners();
    std::string tribe;const auto found=teamTribes.find(player->TargetingTeamField());if(found!=teamTribes.end())tribe=found->second;
    const auto steam=ArkApi::GetApiUtils().GetSteamIdFromController(player);
    if(!steam)return;
    auto summary=inventory.Summary(Owner::ForPlayer(tribe,std::to_string(steam)),configuration.limits);
    for(auto& specific:summary.specific)if(specific.displayName.empty()){
        if(const auto found=observedStructureNames.find(specific.blueprint);found!=observedStructureNames.end())specific.displayName=found->second;
    }
    const auto pilot=QuotaPilotMessage(std::to_string(steam));
    const auto scopeMessage=ScopedEnforcementMessage();
    const auto text=pilot.empty()?(scopeMessage.empty()?std::string("Contagem observada (bloqueio geral desativado).\n"):scopeMessage)+FormatPrimaryLimitsMessage(summary)+PlacementPilotMessage(std::to_string(steam)):pilot;
    ArkApi::GetApiUtils().SendChatMessage(player,L"ARKLAND",L"{}",ArkApi::Tools::Utf8Decode(text).c_str());
}
// Query only: no movement, spawning, collision toggles or inventory changes.
void RconTeleportSpot(RCONClientConnection* connection,RCONPacket* packet,UWorld* world){
    Json result={{"verified",false}};
    try{
        static std::chrono::steady_clock::time_point lastRequest{};
        const auto now=std::chrono::steady_clock::now();
        if(now-lastRequest<std::chrono::seconds(2))throw std::runtime_error("Aguarde dois segundos antes de consultar novamente.");
        lastRequest=now;
        std::istringstream input(packet->Body.ToString());std::string command,steam,id,extra;
        input>>command>>steam>>id;
        if(input>>extra||!std::regex_match(steam,std::regex("[0-9]{17}"))||!std::regex_match(id,std::regex("[1-9][0-9]{0,19}")))
            throw std::runtime_error("Identificador de jogador ou estrutura invalido.");
        if(!world||world!=ArkApi::GetApiUtils().GetWorld()||!Ready()||!acceptingEvents||!runtimeHealthy||!journal||!journal->Healthy())
            throw std::runtime_error("Inventario do jogo indisponivel para verificar o destino.");
        auto* controller=ArkApi::GetApiUtils().FindPlayerFromSteamId(std::stoull(steam));
        auto* character=controller?controller->GetPlayerCharacter():nullptr;
        if(!character||character->IsPendingKillPending()||character->bIsDead().Get()||character->bIsSleeping().Get()||character->GetRidingDino())
            throw std::runtime_error("Conecte neste mapa, vivo e a pe, para verificar o espaco do seu personagem.");
        auto* root=character->RootComponentField();
        if(!root||!root->IsCollisionEnabled())throw std::runtime_error("A colisao do personagem precisa estar ativa.");
        const auto record=inventory.Records().find(id);
        if(record==inventory.Records().end())throw std::runtime_error("Estrutura nao encontrada no inventario atual.");
        const auto watched=watchedActors.find(record->second.actorFullName);
        auto* structure=watched==watchedActors.end()?nullptr:watched->second.Get();
        if(!structure||structure->IsPendingKillPending()||std::to_string(structure->StructureIDField())!=id||!structure->RootComponentField())
            throw std::runtime_error("A estrutura nao existe mais ou mudou; atualize a consulta.");
        float radius=0,halfHeight=0;character->GetSimpleCollisionCylinder(&radius,&halfHeight);
        if(!std::isfinite(radius)||!std::isfinite(halfHeight)||radius<10||radius>100||halfHeight<60||halfHeight>180)
            throw std::runtime_error("Dimensoes do personagem indisponiveis; fique de pe e tente novamente.");
        float xyz[4]{};_mm_storeu_ps(xyz,structure->RootComponentField()->ComponentToWorldField().Translation);
        const FVector origin{xyz[0],xyz[1],xyz[2]};
        if(!std::isfinite(origin.X)||!std::isfinite(origin.Y)||!std::isfinite(origin.Z))throw std::runtime_error("Posicao da estrutura invalida.");
        // FHitResult is a reflected SDK proxy, NOT a sizeof(FHitResult) native buffer.
        const auto hitSize=GetStructSize<FHitResult>();
        if(hitSize<64||hitSize>4096)throw std::runtime_error("Consulta de colisao indisponivel nesta versao do jogo.");
        std::vector<std::max_align_t> hitStorage((hitSize+sizeof(std::max_align_t)-1)/sizeof(std::max_align_t));
        auto* hit=reinterpret_cast<FHitResult*>(hitStorage.data());
        TArray<AActor*> ignored;ignored.Add(character);
        TArray<TEnumAsByte<EObjectTypeQuery>> floorTypes;
        floorTypes.Add(EObjectTypeQuery::ObjectTypeQuery1); // WorldStatic
        floorTypes.Add(EObjectTypeQuery::ObjectTypeQuery2); // WorldDynamic (placed structures)
        const auto supported=[&](float x,float y,float top,float bottom,float& floor){
            std::memset(hitStorage.data(),0,hitStorage.size()*sizeof(std::max_align_t));
            if(!UKismetSystemLibrary::LineTraceSingleForObjects(world,FVector{x,y,top},FVector{x,y,bottom},&floorTypes,false,&ignored,EDrawDebugTrace::None,hit,false)
                ||!hit->bBlockingHit().Get()||hit->bStartPenetrating().Get()||hit->ImpactNormalField().Z<0.7f)return false;
            auto* support=hit->ActorField().Get();
            if(support&&support->IsA(APrimalCharacter::GetPrivateStaticClass()))return false;
            floor=hit->ImpactPointField().Z;return std::isfinite(floor);
        };
        bool found=false;FVector candidate{};
        for(float distance:{200.f,350.f,500.f}){
            for(unsigned direction=0;direction<8;++direction){
                if(std::chrono::steady_clock::now()-now>std::chrono::milliseconds(12))break;
                const auto angle=direction*0.7853981633974483;
                float x=std::round((origin.X+distance*std::cos(angle))*1000)/1000;
                float y=std::round((origin.Y+distance*std::sin(angle))*1000)/1000;
                float floor=0;if(!supported(x,y,origin.Z+250,origin.Z-350,floor))continue;
                bool footing=true;
                for(const auto offset:std::array<std::pair<float,float>,4>{{{radius,0},{-radius,0},{0,radius},{0,-radius}}}){
                    float adjacent=0;if(!supported(x+offset.first,y+offset.second,floor+30,floor-30,adjacent)||std::abs(adjacent-floor)>15){footing=false;break;}
                }
                if(!footing)continue;
                candidate=FVector{x,y,static_cast<float>(std::round((floor+halfHeight+4)*1000)/1000)};
                FVector adjustment{};
                if(world->EncroachingBlockingGeometry(character,candidate,FRotator{},&adjustment,nullptr))continue;
                found=true;break;
            }
            if(found)break;
        }
        if(!found)throw std::runtime_error("Nenhum ponto proximo com piso e espaco livre foi confirmado. Nenhum comando foi copiado.");
        const auto stamp=std::chrono::duration_cast<std::chrono::seconds>(std::chrono::system_clock::now().time_since_epoch()).count();
        result={{"verified",true},{"run_id",journal->RunId()},{"canonical_instance_path",configuration.Identity().canonicalInstancePath},
            {"structure_id",id},{"steam_id",steam},{"checked_at_unix",stamp},{"valid_for_seconds",10},
            {"position",{{"x",candidate.X},{"y",candidate.Y},{"z",candidate.Z}}},{"checks","character_collision_and_supported_floor_v1"}};
    }catch(const std::exception& error){result={{"verified",false},{"error",error.what()}};}
    const auto text=ArkApi::Tools::Utf8Decode(result.dump());FString response(text.c_str());connection->SendMessageW(packet->Id,0,&response);
}
void RconStatus(RCONClientConnection* connection,RCONPacket* packet,UWorld*){
    std::string result;
    try{
        std::string reason;ValidateQuotaRegistry(inventory.Records(),nullptr,reason);
        dirty=true;result=Status(false).dump();
    }
    catch(const std::exception& error){SuspendPlacementRuntime("status_validation_error");result=Json({{"error",error.what()}}).dump();}
    const auto text=ArkApi::Tools::Utf8Decode(result);FString response(text.c_str());
    connection->SendMessageW(packet->Id,0,&response);
}
void CertifyInventory(RCONClientConnection* connection,RCONPacket* packet,UWorld*){
    std::string response;
    try{
        // An independent census certificate grants inventory authority only.
        // Recording it must not require enabling any placement experiment.
        if(!configuration.liveInventoryEnabled||!journal||!journal->Healthy()||!runtimeHealthy||!Ready())
            throw std::runtime_error("Live inventory or journal is unavailable");
        const auto body=packet->Body.ToString();const auto split=body.find(' ');
        if(split==std::string::npos||body.size()>8192)throw std::runtime_error("Expected one compact audit certificate, maximum 8192 bytes");
        std::vector<std::set<std::string>> keys;bool duplicate=false;
        auto proof=Json::parse(body.substr(split+1),[&](int,Json::parse_event_t event,Json& value){
            if(event==Json::parse_event_t::object_start)keys.emplace_back();
            else if(event==Json::parse_event_t::key&&!keys.back().insert(value.get<std::string>()).second)duplicate=true;
            else if(event==Json::parse_event_t::object_end)keys.pop_back();return true;});
        // The native RCON transport rejects the verbose certificate envelope.
        // A positional envelope carries exactly the same verified fields.
        if(proof.is_array()){
            constexpr std::array<const char*,15> fields{"format","instance","canonical_instance_path","run_id","inventory_revision","inventory_digest","ownership_scope","owned_count","verified_unowned_count","checkpoint_matches","run_scoped_checkpoint","issues_clear","parser_commit","save_sha256","report_sha256"};
            if(proof.size()!=fields.size())throw std::runtime_error("Compact audit certificate field count mismatch");
            auto expanded=Json::object();
            for(std::size_t index=0;index<fields.size();++index)expanded[fields[index]]=proof[index];
            proof=std::move(expanded);
        }
        if(duplicate||proof.at("format")!="arkland-inventory-certificate-v1"||
           proof.at("ownership_scope")!="player_ownership_and_verified_unowned_v1"||
           proof.at("instance")!=configuration.Identity().displayId||
           proof.at("canonical_instance_path")!=configuration.Identity().canonicalInstancePath||
           proof.at("run_id")!=journal->RunId()||!proof.at("inventory_revision").is_number_unsigned()||proof.at("inventory_revision").get<std::uint64_t>()>inventory.Revision()||
           proof.at("inventory_digest")!=InventoryDigest()||proof.at("owned_count")!=inventory.Records().size()||
           proof.at("checkpoint_matches")!=true||proof.at("run_scoped_checkpoint")!=true||proof.at("issues_clear")!=true||
           proof.at("parser_commit")!="1d9a3e2b1a8052fdfc187174edfc920ca53216f3")throw std::runtime_error("Audit certificate scope or digest mismatch");
        for(const auto* key:{"save_sha256","report_sha256"})if(!std::regex_match(proof.at(key).get<std::string>(),std::regex("[0-9a-f]{64}")))throw std::runtime_error("Audit source digest is invalid");
        if(!ReconciliationStatus().at("live_checkpoint_consistent").get<bool>())throw std::runtime_error("Live census is not reconciled");
        std::string reason;if(!ValidateQuotaRegistry(inventory.Records(),nullptr,reason))throw std::runtime_error(reason);
        auto event=proof;event["type"]="inventory_certified";
        if(!journal->Event(std::move(event)))throw std::runtime_error("Journal unavailable");
        certificate=std::move(proof);dirty=true;
        response="Inventory certified for this run/revision. General enforcement remains off; quota pilot may now be prepared.";
    }catch(const std::exception& error){response=std::string("Inventory certification refused: ")+error.what();}
    FString text(ArkApi::Tools::Utf8Decode(response).c_str());connection->SendMessageW(packet->Id,0,&text);
}
}
void StartLiveInventory(const PluginConfiguration& config,DurableOutbox& outbox,LimitEngine& engine){
    configuration=config;inventory=ObservedInventory();
    ownerSnapshotStamp.clear();
    const auto pluginRoot=std::filesystem::path(ArkApi::Tools::GetCurrentDir())/"ArkApi"/"Plugins"/"StructureLimits";
    const auto ownerIndex=config.offlineOwnersFile.empty()?pluginRoot/"offline-owners.json":config.offlineOwnersFile;
    std::error_code ownerPathError;
    const bool standardOwnerPath=std::filesystem::equivalent(ownerIndex.parent_path(),pluginRoot,ownerPathError)&&!ownerPathError;
    const auto helper=standardOwnerPath&&ownerIndex.filename()=="offline-owners.json"?pluginRoot/"ARKLAND-OwnerIndexer.exe":std::filesystem::path();
    ownerDirectory=std::make_unique<OwnerDirectoryStore>(ownerIndex,config.Identity(),helper);
    supplyClass=APrimalStructureItemContainer_SupplyCrate::GetPrivateStaticClass(nullptr);
    journal=std::make_unique<InventoryJournal>(outbox,config.localSnapshotFile.parent_path()/"observed-inventory.json");
    StartPlacementRuntime(config,engine,*journal);
    installed=true;runtimeHealthy=true;acceptingEvents=true;
    ArkApi::GetCommands().AddOnTickCallback("StructureLimitsLiveInventory",&Tick);
    ArkApi::GetCommands().AddChatCommand(L"/limites",&ShowLimits);
    ArkApi::GetCommands().AddRconCommand(L"StructureLimits.Status",&RconStatus);
    ArkApi::GetCommands().AddRconCommand(L"StructureLimits.Certify",&CertifyInventory);
    ArkApi::GetCommands().AddRconCommand(L"StructureLimits.Reload",&RconReload);
    ArkApi::GetCommands().AddRconCommand(L"StructureLimits.TeleportSpot",&RconTeleportSpot);
    reloadState={{"state","idle"},{"request_id",0}};reloadSequence=0;
    scanning=false;scans=0;nextScan={};nextPublish={};dirty=true;lastCompletedScan=nullptr;
    ownerRefresh=OwnerRefreshWork();nextOwnerRefresh={};ownerSnapshotStamp.clear();
    ownerSliceTiming={};ownerImmediateTiming={};actorSliceTiming={};statusTiming={};
    lastQuotaRegistryStatistics={{"valid",false},{"reason","not_checked"},{"diagnostic_only",true}};
    currentStructureScan.clear();lastStructureScan.clear();stableStructureScans=0;
    certificate=nullptr;
    playerPlacedWithoutOwner.clear();
    watchedActors.clear();actorWatchOverflow=false;
    classEvidence.clear();observedStructureNames.clear();classCatalogOverflow=false;residentTypeCatalogComplete=false;scanExcluded.clear();lastExcluded.clear();exclusionOverflow=false;
    Log::GetLog()->info("StructureLimits {}: independent inventory certification, optional continuous general enforcement and separate temporary pilots",ARKLAND_PLUGIN_VERSION);
}
void StopLiveInventory(){
    acceptingEvents=false;certificate=nullptr;
    StopPlacementRuntime();
    ownerDirectory.reset();
    if(installed){ArkApi::GetCommands().RemoveOnTickCallback("StructureLimitsLiveInventory");
        ArkApi::GetCommands().RemoveChatCommand(L"/limites");ArkApi::GetCommands().RemoveRconCommand(L"StructureLimits.Status");
        ArkApi::GetCommands().RemoveRconCommand(L"StructureLimits.Certify");ArkApi::GetCommands().RemoveRconCommand(L"StructureLimits.Reload");
        ArkApi::GetCommands().RemoveRconCommand(L"StructureLimits.TeleportSpot");installed=false;}
    if(reloadFuture.valid())reloadFuture.wait();reloadCandidate.reset();
    if(journal)journal->State(Status(false,true));
    journal.reset();inventory=ObservedInventory();scanIds.clear();teamTribes.clear();playerSteam.clear();classEvidence.clear();collectionSizes.clear();scanExcluded.clear();lastExcluded.clear();watchedActors.clear();
}
void SuspendLiveInventory(){
    acceptingEvents=false;certificate=nullptr;SuspendPlacementRuntime("world_cleanup");
    if(journal)journal->State(Status(false,true));
}
std::optional<ObservedStructure> CaptureQuotaStructure(APrimalStructure* structure){if(!RefreshOwners())return std::nullopt;return Capture(structure);}
std::string ObservedPlacementItemBlueprint(const std::string& actorBlueprint){
    for(auto& [name,weak]:watchedActors)if(auto* actor=weak.Get()){
        if(actor->IsPendingKillPending())continue;
        const auto* type=Classify(actor);if(!type||type->blueprint!=actorBlueprint)continue;
        if(auto* item=actor->ConsumesPrimalItemField().uClass){FString full;item->GetFullName(&full,nullptr);return NormalizeBlueprintKey(Text(full));}
    }
    return {};
}
void ObserveLiveSpawn(APrimalStructure* structure){
    if(!journal||!acceptingEvents||!Ready())return;
    WatchActor(structure);
}
bool ValidateQuotaRegistry(const std::map<std::string,ObservedStructure>& expected,APrimalStructure* pendingPreview,std::string& reason,Json* statistics){
    const auto started=std::chrono::steady_clock::now();
    reason.clear();std::size_t owned=0,neutral=0,visited=0;std::set<std::string> seen;
    auto record=[&](bool valid,const std::string& why){
        lastQuotaRegistryStatistics={{"valid",valid},{"reason",why},{"source","weak_actor_lifecycle"},{"visited",visited},{"owned",owned},{"unowned",neutral},
            {"elapsed_us",std::chrono::duration_cast<std::chrono::microseconds>(std::chrono::steady_clock::now()-started).count()},
            {"diagnostic_only",true},{"checked_inventory_revision",inventory.Revision()},
            {"checked_at_unix",std::chrono::duration_cast<std::chrono::seconds>(std::chrono::system_clock::now().time_since_epoch()).count()}};
        if(statistics)*statistics=lastQuotaRegistryStatistics;
    };
    auto fail=[&](const std::string& why){reason=why;record(false,why);return false;};
    if(!runtimeHealthy||!acceptingEvents||!Ready()||!journal||!journal->Healthy())return fail("quota_registry_runtime_unavailable");
    if(actorWatchOverflow)return fail("quota_registry_watch_capacity");
    if(!RefreshOwners())return fail("quota_registry_owner_refresh_unavailable");
    const auto deadline=started+std::chrono::milliseconds(5);
    for(auto iterator=watchedActors.begin();iterator!=watchedActors.end();){
        ++visited;if(std::chrono::steady_clock::now()>deadline)return fail("quota_registry_time_budget");
        auto* structure=iterator->second.Get();
        if(!structure){iterator=watchedActors.erase(iterator);continue;}
        const auto& watchedName=iterator->first;
        ++iterator;
        const auto id=std::to_string(structure->StructureIDField());
        if(structure==pendingPreview&&!expected.count(id))continue;
        if(structure->bIsPreviewStructure().Get()||structure->IsPendingKillPending()||(supplyClass&&structure->IsA(supplyClass))||DeathCache(structure))continue;
        if(!structure->TargetingTeamField()&&!structure->OwningPlayerIDField()){
            if(!structure->OwnerNameField().IsEmpty()||!structure->OwningPlayerNameField().IsEmpty()||structure->bIsPlacingPlayerStructure().Get()||
               PlayerReference(structure->OwnerField())||PlayerReference(structure->InstigatorField())||
               (!playerPlacedWithoutOwner.empty()&&playerPlacedWithoutOwner.count(ActorName(structure))))return fail("quota_registry_unresolved_unowned_actor");
            ++neutral;continue;
        }
        const auto found=expected.find(id);
        if(found==expected.end())return fail("quota_registry_untracked_owned_actor");
        if(!seen.insert(id).second)return fail("quota_registry_identity_conflict");
        const auto& old=found->second;const auto* type=Classify(structure);
        if(!type||type->blueprint!=old.blueprint||watchedName!=old.actorFullName||
           structure->TargetingTeamField()!=old.targetingTeam||structure->OwningPlayerIDField()!=old.playerId)return fail("quota_registry_owner_or_identity_changed");
        if(!old.tribeId.empty()){
            const auto owner=teamTribes.find(old.targetingTeam);
            if(owner==teamTribes.end()||owner->second!=old.tribeId)return fail("quota_registry_tribe_unresolved");
        }else{
            const auto owner=playerSteam.find(old.playerId),team=playerSteam.end();
            if(owner==team||owner->second!=old.steamId||!playerTeams.count(old.playerId)||playerTeams.at(old.playerId)!=old.targetingTeam)return fail("quota_registry_solo_unresolved");
        }
        ++owned;
    }
    if(owned!=expected.size())return fail("quota_registry_missing_owned_actor");
    record(true,"");
    return true;
}
bool BuildCertifiedQuotaSnapshot(WorldSnapshot& snapshot,std::map<std::string,ObservedStructure>& records,std::string& reason){
    if(certificate.is_null()||certificate.value("inventory_digest",std::string())!=InventoryDigest()){
        reason="A current independent audit certificate is required";return false;}
    if(!ReconciliationStatus().at("live_checkpoint_consistent").get<bool>()||!ValidateQuotaRegistry(inventory.Records(),nullptr,reason)){
        if(reason.empty())reason="Live inventory is no longer reconciled";return false;}
    snapshot={};snapshot.map=configuration.Identity();snapshot.complete=true;snapshot.validated=true;
    // The caller separately proves the hook for the exact pilot blueprint.
    snapshot.placementHookValidated=false;records=inventory.Records();
    for(const auto& [id,r]:records){
        Owner owner=r.tribeId.empty()?Owner::ForPlayer({},r.steamId):Owner{"tribe:"+r.tribeId,r.tribeId,r.steamId};
        if(owner.key.empty()){reason="Certified structure owner unavailable";return false;}
        snapshot.structures.push_back({id,std::move(owner),r.blueprint});
    }
    return true;
}
void ObserveCompletedPlacement(APrimalStructure* structure,APlayerController* player){
    if(!journal||!acceptingEvents||!Ready())return;
    WatchActor(structure);
    if(structure&&player&&player->IsA(AShooterPlayerController::GetPrivateStaticClass())&&
       !structure->TargetingTeamField()&&!structure->OwningPlayerIDField()){
        playerPlacedWithoutOwner.insert(ActorName(structure));
        SuspendPlacementRuntime("player_structure_without_owner");
        journal->Event({{"type","player_structure_without_owner"},{"instance",configuration.Identity().displayId}});
        dirty=true;return;
    }
    RefreshOwners();auto value=Capture(structure);if(!value)return;value->placementConfirmed=true;value->observedSources=8;
    const auto prior=inventory.Records().find(value->id);
    const bool alreadyConfirmed=prior!=inventory.Records().end()&&prior->second.placementConfirmed;
    const auto change=inventory.Observe(*value);
    if(change!=ObservedInventory::Change::Added&&change!=ObservedInventory::Change::Updated)return;
    journal->Record(value->id,Record(inventory.Records().at(value->id)),inventory.Revision());
    dirty=true;if(alreadyConfirmed)return;
    auto event=Record(*value);event["type"]="placement_confirmed";event["instance"]=configuration.Identity().displayId;
    if(player&&player->IsA(AShooterPlayerController::GetPrivateStaticClass()))
        event["actor_steam_id"]=std::to_string(ArkApi::GetApiUtils().GetSteamIdFromController(static_cast<AShooterPlayerController*>(player)));
    journal->Event(std::move(event));dirty=true;
    Log::GetLog()->info("StructureLimits inventory: placed id={} observed={} lat={} lon={}",value->id,inventory.Records().size(),value->latitude,value->longitude);
}
void ObserveLiveDestruction(APrimalStructure* structure){
    if(!journal||!acceptingEvents||!Ready())return;
    if(structure)watchedActors.erase(ActorName(structure));
    if(structure&&!playerPlacedWithoutOwner.empty())playerPlacedWithoutOwner.erase(ActorName(structure));
    auto value=Capture(structure,true);if(!value)return;
    const auto existing=inventory.Records().find(value->id);
    if(existing!=inventory.Records().end()&&existing->second.blueprint!=value->blueprint)return;
    const auto prior=inventory.Remove(value->id);
    // An untracked destruction cannot subtract another structure's count.
    auto event=Record(prior?*prior:*value);event["type"]=prior?"removed":"untracked_destruction";
    event["removal_cause"]="unspecified";event["instance"]=configuration.Identity().displayId;
    if(prior){ReleasePlacementCount(value->id);journal->Record(value->id,nullptr,inventory.Revision());journal->Event(std::move(event));dirty=true;
        Log::GetLog()->info("StructureLimits inventory: removed id={} observed={} lat={} lon={} cause=unspecified",value->id,inventory.Records().size(),value->latitude,value->longitude);}
}
}
