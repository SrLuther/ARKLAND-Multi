#include "PlacementRuntime.h"
#include "LiveInventoryRuntime.h"
#include "PersistentLicenses.h"
#include "PlacementDenialMonitor.h"
#include <chrono>
#include <map>
#include <optional>
#include <set>
#include <sstream>
#include <limits>

namespace StructureLimits {
namespace {
using Clock=std::chrono::steady_clock;
using Json=nlohmann::json;
LimitEngine* engine=nullptr;
LimitEngine* baseEngine=nullptr;
std::unique_ptr<LimitEngine> quotaEngine;
Configuration configuredLimits;
Configuration quotaLimits;
std::int64_t quotaLicenseExpiry=0;
std::map<std::string,ObservedStructure> quotaRecords;
bool quotaActive=false;
bool enforcementPrepared=false,automaticRetention=false;
std::string enforcementBlueprint,enforcementProofSteam,enforcementWaitReason;
Clock::time_point nextEnforcementArmCheck{};
std::string quotaSteam,quotaBlueprint,quotaMode,quotaOwner;
InventoryJournal* journal=nullptr;
bool installed=false,pilotEnabled=false;
bool generalEnabled=false,generalRequested=false;
std::string generalWaitReason;
Clock::time_point nextGeneralArmCheck{},nextGeneralRegistryCheck{};
PlacementDenialMonitor denialMonitor;
bool ConfiguredMode(){return quotaMode=="enforced"||quotaMode=="general";}
std::int64_t SteadyMs(){return std::chrono::duration_cast<std::chrono::milliseconds>(Clock::now().time_since_epoch()).count();}
std::string suspendedReason="inventory_not_validated";
std::uint64_t validationDeferred=0;
std::string validationRetryReason;
std::string instance;
struct Pending { std::string reservation,steam,blueprint,owner; FVector location; Clock::time_point started; bool globalExtra=false,specificExtra=false; };
using Key=std::pair<std::uintptr_t,std::string>;
std::map<Key,Pending> pending;
std::set<std::string> provenBlueprints;
std::map<std::string,std::int64_t> runtimeTestLicenses;
std::unique_ptr<PersistentLicenses> persistentLicenses;
std::map<std::pair<std::string,std::string>,Clock::time_point> lastAttemptNotice;
bool retentionNoticeSent=false;
std::int64_t UnixNow(){return std::chrono::duration_cast<std::chrono::seconds>(std::chrono::system_clock::now().time_since_epoch()).count();}
bool AttemptNotice(const std::string& steam,const std::string& blueprint){
    const auto key=std::make_pair(steam,blueprint);const auto now=Clock::now();
    const auto previous=lastAttemptNotice.find(key);
    if(previous!=lastAttemptNotice.end()&&now-previous->second<std::chrono::seconds(2))return false;
    if(previous==lastAttemptNotice.end()&&lastAttemptNotice.size()>=4096){
        for(auto it=lastAttemptNotice.begin();it!=lastAttemptNotice.end();)if(now-it->second>=std::chrono::seconds(2))it=lastAttemptNotice.erase(it);else ++it;
        if(lastAttemptNotice.size()>=4096)return false;
    }
    lastAttemptNotice[key]=now;return true;
}
std::uint64_t denied=0,committed=0,cancelled=0,bypassed=0;
struct Trial {
    std::string steam,blueprint,itemBlueprint,state="idle";
    Clock::time_point expires{},checkAfter{};
    std::int64_t before=-1,after=-1;
    unsigned placementCallbacks=0;
    std::map<std::string,std::int64_t> armedItems;
};
Trial trial;

bool StartGeneralEnforcement(std::string& reason){
    if(!generalEnabled||!generalRequested){reason="disabled";return false;}
    if(denialMonitor.Failed()){reason="retention_failure_requires_investigation";return false;}
    if(!pending.empty()||denialMonitor.PendingCount()){reason="placements_pending";return false;}
    if(!persistentLicenses||!persistentLicenses->Snapshot()->healthy){reason="persistent_license_not_confirmed";return false;}
    WorldSnapshot snapshot;std::map<std::string,ObservedStructure> records;
    if(!BuildCertifiedQuotaSnapshot(snapshot,records,reason))return false;
    auto next=std::make_unique<LimitEngine>(configuredLimits,snapshot.map);
    // The final IsAllowedToBuild boundary is the contract exercised by the
    // existing veto tests. General mode additionally audits each real denial,
    // before/after the original check and after return, without test quotas.
    snapshot.placementHookValidated=true;
    if(!next->ActivateFromSnapshot(snapshot,&reason))return false;
    quotaEngine=std::move(next);engine=quotaEngine.get();quotaRecords=std::move(records);
    quotaLimits=configuredLimits;quotaBlueprint.clear();quotaSteam.clear();quotaOwner.clear();
    quotaMode="general";quotaActive=true;quotaLicenseExpiry=0;suspendedReason.clear();generalWaitReason.clear();
    return true;
}

bool StartScopedEnforcement(std::string& reason){
    if(!provenBlueprints.count(enforcementBlueprint)){reason="Retention proof pending";return false;}
    WorldSnapshot snapshot;std::map<std::string,ObservedStructure> records;
    if(!BuildCertifiedQuotaSnapshot(snapshot,records,reason))return false;
    auto next=std::make_unique<LimitEngine>(configuredLimits,snapshot.map);
    snapshot.placementHookValidated=true;
    if(!next->ActivateFromSnapshot(snapshot,&reason))return false;
    for(const auto& [steam,expiry]:runtimeTestLicenses)next->PutLicense(steam,expiry);
    quotaEngine=std::move(next);engine=quotaEngine.get();quotaRecords=std::move(records);
    quotaLimits=configuredLimits;quotaBlueprint=enforcementBlueprint;quotaSteam.clear();quotaOwner.clear();
    quotaMode="enforced";quotaActive=true;quotaLicenseExpiry=0;enforcementPrepared=false;suspendedReason.clear();
    return true;
}

std::string Blueprint(UClass* type){
    if(!type)return {};
    FString name;type->GetFullName(&name,nullptr);
    return NormalizeBlueprintKey(name.ToString());
}
std::string Steam(APlayerController* player){
    if(!player||!player->IsA(AShooterPlayerController::GetPrivateStaticClass()))return {};
    const auto id=ArkApi::GetApiUtils().GetSteamIdFromController(static_cast<AShooterPlayerController*>(player));
    return id?std::to_string(id):std::string();
}
AShooterPlayerController* Player(const std::string& steam){
    auto* world=ArkApi::GetApiUtils().GetWorld();if(!world)return nullptr;
    for(auto weak:world->PlayerControllerListField()){
        auto* base=weak.Get();if(base&&base->IsA(AShooterPlayerController::GetPrivateStaticClass())&&Steam(static_cast<APlayerController*>(base))==steam)
            return static_cast<AShooterPlayerController*>(base);
    }
    return nullptr;
}
std::int64_t ItemCount(AShooterPlayerController* player,const std::string& blueprint){
    if(!player||blueprint.empty())return -1;
    auto* inventory=player->GetPlayerInventory();if(!inventory)return -1;
    const auto items=inventory->InventoryItemsField();
    if(items.Num()>16384)return -1;
    std::int64_t count=0;
    for(auto* item:items)if(item&&Blueprint(item->ClassField())==blueprint){
        const auto quantity=item->ItemQuantityField();if(quantity<0)return -1;
        count+=quantity;
    }
    return count;
}
std::optional<std::map<std::string,std::int64_t>> InventoryAtArm(AShooterPlayerController* player){
    if(!player||!player->GetPlayerInventory())return std::nullopt;
    const auto items=player->GetPlayerInventory()->InventoryItemsField();if(items.Num()>16384)return std::nullopt;
    std::map<std::string,std::int64_t> result;
    for(auto* item:items)if(item){const auto quantity=item->ItemQuantityField();if(quantity<0)return std::nullopt;
        const auto name=Blueprint(item->ClassField());if(!name.empty())result[name]+=quantity;}
    return result;
}
bool Event(const std::string& type,Json extra=Json::object()){
    extra["type"]=type;extra["instance"]=instance;extra["pilot_state"]=trial.state;
    if(!extra.contains("blueprint"))extra["blueprint"]=trial.blueprint;
    if(type.rfind("placement_pilot_",0)==0)extra["actor_steam_id"]=trial.steam;
    if(!journal||!journal->Event(std::move(extra))){SuspendPlacementRuntime("placement_journal_unhealthy");return false;}
    return true;
}
void Reply(RCONClientConnection* connection,RCONPacket* packet,const std::string& text){
    const auto wide=ArkApi::Tools::Utf8Decode(text);FString response(wide.c_str());connection->SendMessageW(packet->Id,0,&response);
}
void EnforceCommand(RCONClientConnection* connection,RCONPacket* packet,UWorld*){
    try{
        std::istringstream input(packet->Body.ToString());std::string command,action,steam,bp,extra;
        input>>command>>action>>steam>>bp>>extra;
        if(action=="stop"&&steam.empty()){
            generalRequested=false;
            enforcementPrepared=false;automaticRetention=false;SuspendPlacementRuntime("enforcement_stopped");
            Reply(connection,packet,PlacementRuntimeStatus().dump());return;
        }
        if(action=="start"&&steam.empty()){
            if(!generalEnabled)throw std::runtime_error("GeneralEnforcementEnabled is disabled in configuration");
            if(quotaActive||enforcementPrepared)throw std::runtime_error("An enforcement scope is already active or prepared");
            generalRequested=true;StartGeneralEnforcement(generalWaitReason);
            Reply(connection,packet,PlacementRuntimeStatus().dump());return;
        }
        if(!pilotEnabled)throw std::runtime_error("Temporary placement pilots are disabled; general mode uses start/stop");
        if(action!="prepare"||steam.size()!=17||steam.find_first_not_of("0123456789")!=std::string::npos||bp.empty()||!extra.empty()){
            Reply(connection,packet,"Usage: StructureLimits.Enforcement prepare <proof SteamID64> <configured actor blueprint>; stop");return;
        }
        bp=NormalizeBlueprintKey(bp);
        if(quotaActive||enforcementPrepared||!pending.empty()||trial.state=="observing_item")throw std::runtime_error("Another enforcement or pilot is pending");
        if(!configuredLimits.specificPrimary.count(bp))throw std::runtime_error("Blueprint has no configured LEG");
        WorldSnapshot snapshot;std::map<std::string,ObservedStructure> records;std::string reason;
        if(!BuildCertifiedQuotaSnapshot(snapshot,records,reason))throw std::runtime_error(reason);
        bool observed=false;for(const auto& [id,r]:records)observed|=r.blueprint==bp;
        if(!observed)throw std::runtime_error("Configured blueprint has no verified placed actor; resolve the actor first");
        if(!Event("scoped_enforcement_prepared",{{"blueprint",bp},{"proof_steam_id",steam},{"scope","all_players_selected_blueprint"}}))throw std::runtime_error("Journal unavailable");
        enforcementBlueprint=bp;enforcementProofSteam=steam;enforcementPrepared=true;automaticRetention=false;
        retentionNoticeSent=false;
        enforcementWaitReason="Waiting for proof player and one over-limit placement; existing structures are preserved";
        if(provenBlueprints.count(bp)&&!StartScopedEnforcement(reason))enforcementWaitReason=reason;
        Reply(connection,packet,PlacementRuntimeStatus().dump());
    }catch(const std::exception& error){Reply(connection,packet,std::string("Enforcement preparation refused: ")+error.what());}
}
void LicenseCommand(RCONClientConnection* connection,RCONPacket* packet,UWorld*){
    try{
        std::istringstream input(packet->Body.ToString());std::string command,action,steam,duration,extra;
        input>>command>>action>>steam>>duration>>extra;
        if((action!="grant"&&action!="expire")||steam.size()!=17||steam.find_first_not_of("0123456789")!=std::string::npos||!extra.empty()||(action=="expire"&&!duration.empty()))
            throw std::runtime_error("Usage: StructureLimits.License grant <SteamID64> [minutes 1..60]; expire <SteamID64>");
        if(!ScopedEnforcementActive()&&!enforcementPrepared)throw std::runtime_error("A configured enforcement scope must be active or prepared");
        if(!pending.empty()||trial.state=="observing_item")throw std::runtime_error("Wait for pending placements and retention verification");
        if(!Player(steam)&&!(enforcementPrepared&&steam==enforcementProofSteam))throw std::runtime_error("Target must be connected or the prepared proof player");
        int minutes=30;
        if(!duration.empty()){
            if(duration.size()>2||duration.find_first_not_of("0123456789")!=std::string::npos)throw std::runtime_error("Minutes must be 1..60");
            minutes=std::stoi(duration);if(minutes<1||minutes>60)throw std::runtime_error("Minutes must be 1..60");
        }
        const auto expiry=action=="grant"?UnixNow()+minutes*60:UnixNow()-1;
        if(runtimeTestLicenses.size()>=128&&!runtimeTestLicenses.count(steam))throw std::runtime_error("Temporary license capacity reached");
        if(!Event("scoped_test_license_requested",{{"actor_steam_id",steam},{"action",action},{"expires_at",expiry},{"temporary",true}}))throw std::runtime_error("Journal unavailable");
        runtimeTestLicenses[steam]=expiry;
        if(ScopedEnforcementActive())quotaEngine->PutLicense(steam,expiry);
        Reply(connection,packet,Json{{"temporary",true},{"steam_id",steam},{"expires_at",expiry},{"queued",enforcementPrepared},{"active",ScopedEnforcementActive()&&quotaEngine->HasActiveLicense(steam,UnixNow())},{"global_primary",configuredLimits.globalPrimary},{"extra_percentage",configuredLimits.extraPercentage}}.dump());
    }catch(const std::exception& error){Reply(connection,packet,std::string("Temporary license refused: ")+error.what());}
}
void PilotCommand(RCONClientConnection* connection,RCONPacket* packet,UWorld*){
    try {
        std::istringstream input(packet->Body.ToString());std::string command,steam,blueprint,extra;
        input>>command>>steam>>blueprint>>extra;
        if(!pilotEnabled){Reply(connection,packet,"Pilot disabled by configuration");return;}
        if(quotaActive||enforcementPrepared){Reply(connection,packet,"Stop the active quota/enforcement request before arming another veto");return;}
        if(steam=="cancel"){
            // An already vetoed attempt still completes its retention measurement.
            if(trial.state=="armed"){trial.state="cancelled";Event("placement_pilot_cancelled");}
            Reply(connection,packet,PlacementRuntimeStatus().dump());return;
        }
        if(trial.state=="armed"||trial.state=="observing_item"){
            Reply(connection,packet,"A pilot attempt is already pending; inspect StructureLimits.Status");return;
        }
        if(steam.size()!=17||steam.find_first_not_of("0123456789")!=std::string::npos||blueprint.empty()||!extra.empty()||!Player(steam)){
            Reply(connection,packet,"Usage: StructureLimits.Pilot <connected SteamID64> <blueprint|next>; one final placement, expires in 120 seconds");return;
        }
        const auto target=blueprint=="next"?std::string():NormalizeBlueprintKey(blueprint);
        if(blueprint!="next"&&target.empty()){Reply(connection,packet,"Invalid blueprint");return;}
        const auto baseline=InventoryAtArm(Player(steam));
        if(!baseline){Reply(connection,packet,"Player inventory unavailable; pilot not armed");return;}
        trial=Trial{};trial.steam=steam;trial.blueprint=target;trial.state="armed";trial.expires=Clock::now()+std::chrono::seconds(120);trial.armedItems=*baseline;
        if(!Event("placement_pilot_armed")){Reply(connection,packet,"Pilot not armed: journal unavailable");return;}
        Reply(connection,packet,"Pilot armed for one final allowed attempt by the selected player only. Check StructureLimits.Status after the attempt; no general limit enforcement enabled.");
    }catch(const std::exception& e){Reply(connection,packet,std::string("Pilot command failed: ")+e.what());}
}
void QuotaCommand(RCONClientConnection* connection,RCONPacket* packet,UWorld*){
    try{
        std::istringstream input(packet->Body.ToString());std::string command,action,steam,blueprint,mode,extra;
        input>>command>>action>>steam>>blueprint>>mode>>extra;
        if(!pilotEnabled){Reply(connection,packet,"Placement pilot disabled");return;}
        if(action=="stop"&&steam.empty()){
            SuspendPlacementRuntime("quota_pilot_stopped");Reply(connection,packet,"Quota pilot stopped; general enforcement remains off");return;}
        if(action=="license"&&blueprint.empty()&&mode.empty()&&extra.empty()&&(steam=="grant"||steam=="expire"||steam=="renew")){
            if(!quotaActive||!quotaEngine||(quotaMode!="global-extra"&&quotaMode!="specific-extra")){
                Reply(connection,packet,"Temporary license requires an active extra-capacity quota pilot");return;}
            if(!pending.empty()){Reply(connection,packet,"Wait for pending placements before changing the temporary license");return;}
            std::string reason;
            if(!ValidateQuotaRegistry(quotaRecords,nullptr,reason)){
                SuspendPlacementRuntime(reason);Reply(connection,packet,"Temporary license refused: "+reason);return;}
            const auto now=std::chrono::duration_cast<std::chrono::seconds>(std::chrono::system_clock::now().time_since_epoch()).count();
            if(!Event("quota_pilot_license_requested",{{"actor_steam_id",quotaSteam},{"action",steam},{"temporary",true}})){
                Reply(connection,packet,"Temporary license refused: journal unavailable");return;}
            if(steam=="renew")quotaLicenseExpiry=quotaEngine->RenewLicense(quotaSteam,now);
            else{quotaLicenseExpiry=steam=="grant"?now+600:now-1;quotaEngine->PutLicense(quotaSteam,quotaLicenseExpiry);}
            Reply(connection,packet,PlacementRuntimeStatus().dump());return;
        }
        if(action!="start"||steam.size()!=17||steam.find_first_not_of("0123456789")!=std::string::npos||!Player(steam)||
           blueprint.empty()||!extra.empty()||(mode!="global"&&mode!="specific"&&mode!="global-extra"&&mode!="specific-extra"&&mode!="configured")){
            Reply(connection,packet,"Usage: StructureLimits.Quota start <SteamID64> <actor blueprint> <global|specific|global-extra|specific-extra|configured>; license <grant|expire|renew>; stop");return;}
        if(quotaActive||enforcementPrepared||trial.state=="armed"||trial.state=="observing_item"){
            Reply(connection,packet,"Another pilot is pending; finish it or stop it first");return;}
        blueprint=NormalizeBlueprintKey(blueprint);
        if(!provenBlueprints.count(blueprint)){
            Reply(connection,packet,"This runtime still needs a successful one-shot retention proof for the chosen actor blueprint");return;}
        WorldSnapshot snapshot;std::map<std::string,ObservedStructure> records;std::string reason;
        if(!BuildCertifiedQuotaSnapshot(snapshot,records,reason)){Reply(connection,packet,"Quota pilot refused: "+reason);return;}
        auto* player=Player(steam);auto* state=static_cast<AShooterPlayerState*>(player->PlayerStateField());
        if(!state){Reply(connection,packet,"Player ownership unavailable");return;}
        std::string tribe;
        if(auto* data=state->MyTribeDataField()){
            const int id=data->TribeIDField();if(id==0||id==-1||id!=player->TargetingTeamField()){Reply(connection,packet,"Player tribe conflict");return;}
            tribe=std::to_string(static_cast<std::uint32_t>(id));
        }else if(state->GetTribeId()>0){Reply(connection,packet,"Player tribe unavailable");return;}
        const auto owner=Owner::ForPlayer(tribe,steam);std::uint64_t globalUsed=0,specificUsed=0;
        for(const auto& r:snapshot.structures)if(r.owner.key==owner.key){++globalUsed;if(r.blueprint==blueprint)++specificUsed;}
        auto limits=configuredLimits;
        if(mode!="configured"){
            if(globalUsed>(std::numeric_limits<std::uint64_t>::max)()-2||specificUsed==(std::numeric_limits<std::uint64_t>::max)())throw std::runtime_error("Pilot limit overflow");
            const bool extraMode=mode=="global-extra"||mode=="specific-extra";
            const bool specificMode=mode=="specific"||mode=="specific-extra";
            limits.extraPercentage=extraMode?1:0;limits.specificPrimary.clear();limits.specificExtraOverrides.clear();
            limits.globalPrimary=globalUsed+(specificMode?2:1);
            if(specificMode){
                const auto primary=specificUsed+1;
                limits.specificPrimary[blueprint]=primary;
                const auto extraCapacity=limits.SpecificExtra(primary);
                if(globalUsed>(std::numeric_limits<std::uint64_t>::max)()-extraCapacity-2)throw std::runtime_error("Pilot global headroom overflow");
                limits.globalPrimary=globalUsed+extraCapacity+2;
            }
        }
        auto next=std::make_unique<LimitEngine>(limits,snapshot.map);
        snapshot.placementHookValidated=true;
        if(!next->ActivateFromSnapshot(snapshot,&reason)){Reply(connection,packet,"Quota activation refused: "+reason);return;}
        if(!Event("quota_pilot_started",{{"actor_steam_id",steam},{"blueprint",blueprint},{"mode",mode},
            {"global_used",globalUsed},{"global_primary",limits.globalPrimary},{"specific_used",specificUsed}})){
            Reply(connection,packet,"Quota pilot refused: journal unavailable");return;}
        quotaEngine=std::move(next);engine=quotaEngine.get();quotaRecords=std::move(records);
        quotaSteam=steam;quotaBlueprint=blueprint;quotaOwner=owner.key;quotaMode=mode;
        quotaLimits=limits;quotaLicenseExpiry=0;
        quotaActive=true;suspendedReason.clear();
        ArkApi::GetApiUtils().SendChatMessage(player,L"ARKLAND",L"Piloto de cota ativo somente para voce e a estrutura selecionada. Consulte /limites. Os modos de extra iniciam sem licenca; aguarde as instrucoes do administrador.");
        Reply(connection,packet,PlacementRuntimeStatus().dump());
    }catch(const std::exception& error){Reply(connection,packet,std::string("Quota pilot failed: ")+error.what());}
}
void Tick(float){
    try {
        if(!engine)return;
        if(!journal||!journal->Healthy()||ArkApi::GetApiUtils().GetStatus()!=ArkApi::ServerStatus::Ready){
            SuspendPlacementRuntime("runtime_or_journal_unavailable");return;
        }
        const auto now=Clock::now();
        for(const auto& result:denialMonitor.Check(SteadyMs(),[](const std::string& steam,const std::string& item){return ItemCount(Player(steam),item);})){
            if(!result.preserved)SuspendPlacementRuntime("general_veto_retention_unconfirmed");
            Event("general_veto_retention",{{"actor_steam_id",result.steam},{"blueprint",result.blueprint},{"item_before",result.before},{"item_after",result.after},{"placement_callbacks",result.callbacks},{"preserved",result.preserved}});
        }
        if(generalEnabled&&generalRequested&&!quotaActive&&now>=nextGeneralArmCheck){
            nextGeneralArmCheck=now+std::chrono::seconds(5);
            if(StartGeneralEnforcement(generalWaitReason))Event("general_enforcement_started",{{"scope","all_players_all_blueprints"},{"LPG",configuredLimits.globalPrimary},{"extra_percentage",configuredLimits.extraPercentage}});
        }
        if(GeneralEnforcementActive()&&now>=nextGeneralRegistryCheck){
            nextGeneralRegistryCheck=now+std::chrono::seconds(5);
            if(!persistentLicenses||!persistentLicenses->Snapshot()->healthy){SuspendPlacementRuntime("persistent_license_not_confirmed");return;}
            std::string reason;
            if(!ValidateQuotaRegistry(quotaRecords,nullptr,reason)&&reason!="quota_registry_time_budget"){
                SuspendPlacementRuntime(reason);return;
            }
        }
        if(quotaActive&&!ConfiguredMode()&&!Player(quotaSteam)){SuspendPlacementRuntime("quota_pilot_player_disconnected");return;}
        if(enforcementPrepared&&!automaticRetention&&trial.state!="armed"&&trial.state!="observing_item"&&now>=nextEnforcementArmCheck){
            nextEnforcementArmCheck=now+std::chrono::milliseconds(500);
            if(provenBlueprints.count(enforcementBlueprint)){
                std::string reason;
                if(StartScopedEnforcement(reason)){
                    enforcementWaitReason.clear();Event("scoped_enforcement_started",{{"scope","all_players_selected_blueprint"},{"blueprint",enforcementBlueprint}});
                    if(auto* player=Player(enforcementProofSteam))ArkApi::GetApiUtils().SendChatMessage(player,L"ARKLAND",L"Bloqueio do LEG configurado ativo para todos os jogadores nesta estrutura.");
                }else enforcementWaitReason=reason;
                return;
            }
            if(auto* player=Player(enforcementProofSteam)){
                WorldSnapshot snapshot;std::map<std::string,ObservedStructure> records;std::string reason;
                if(BuildCertifiedQuotaSnapshot(snapshot,records,reason)){
                    auto* state=static_cast<AShooterPlayerState*>(player->PlayerStateField());std::string tribe;
                    bool ownerValid=state!=nullptr;
                    if(state){if(auto* data=state->MyTribeDataField()){
                        const auto id=data->TribeIDField();ownerValid=id!=0&&id!=-1&&id==player->TargetingTeamField();
                        if(ownerValid)tribe=std::to_string(static_cast<std::uint32_t>(id));
                    }else ownerValid=state->GetTribeId()<=0;}
                    const auto owner=Owner::ForPlayer(tribe,enforcementProofSteam);std::uint64_t count=0;
                    for(const auto& value:snapshot.structures)if(value.owner.key==owner.key&&value.blueprint==enforcementBlueprint)++count;
                    if(ownerValid&&count>=configuredLimits.specificPrimary.at(enforcementBlueprint)){
                        if(auto baseline=InventoryAtArm(player)){
                            const auto item=ObservedPlacementItemBlueprint(enforcementBlueprint);
                            if(item.empty()||!baseline->count(item)||baseline->at(item)<=0){
                                enforcementWaitReason="Waiting for the selected structure item in the proof player's inventory";
                                return;
                            }
                            trial=Trial{};trial.steam=enforcementProofSteam;trial.blueprint=enforcementBlueprint;
                            trial.itemBlueprint=item;
                            trial.state="armed";trial.expires=now+std::chrono::seconds(120);trial.armedItems=*baseline;
                            automaticRetention=true;enforcementWaitReason="One over-limit placement will verify item retention, then enable the configured LEG for all players";
                            Event("placement_pilot_armed",{{"purpose","scoped_enforcement_retention"}});
                            if(!retentionNoticeSent){
                                retentionNoticeSent=true;
                                ArkApi::GetApiUtils().SendChatMessage(player,L"ARKLAND",L"Cota atingida. A proxima tentativa verificara a retencao do item por 2 segundos e ativara a fiscalizacao desta estrutura.");
                            }
                        }
                    }else enforcementWaitReason="Waiting for the proof player to reach the configured LEG";
                }else enforcementWaitReason=reason;
            }
        }
        if(automaticRetention&&trial.state=="armed")if(auto baseline=InventoryAtArm(Player(trial.steam)))trial.armedItems=*baseline;
        for(const auto& [key,value]:pending)if(now-value.started>std::chrono::seconds(5)){
            // Never free a potentially live reservation while continuing to enforce.
            SuspendPlacementRuntime("placement_reservation_timeout");break;
        }
        if(trial.state=="armed"&&now>=trial.expires){trial.state="expired";automaticRetention=false;Event("placement_pilot_expired");}
        if(trial.state=="observing_item"&&now>=trial.checkAfter){
            trial.after=ItemCount(Player(trial.steam),trial.itemBlueprint);
            trial.state=trial.placementCallbacks?"placement_after_veto":trial.after<0?"item_measurement_unavailable":
                trial.after==trial.before?"item_preserved":"item_quantity_changed";
            if(trial.state=="item_preserved")provenBlueprints.insert(trial.blueprint);
            else {provenBlueprints.erase(trial.blueprint);SuspendPlacementRuntime("veto_retention_not_proven");}
            Event("placement_pilot_result",{{"item_before",trial.before},{"item_after",trial.after},{"placement_callbacks",trial.placementCallbacks}});
            Log::GetLog()->info("StructureLimits veto pilot: state={} blueprint={} item_before={} item_after={} placement_callbacks={}",trial.state,trial.blueprint,trial.before,trial.after,trial.placementCallbacks);
            if(automaticRetention){
                automaticRetention=false;
                if(trial.state=="item_preserved"){
                    std::string reason;
                    if(StartScopedEnforcement(reason)){
                        enforcementWaitReason.clear();Event("scoped_enforcement_started",{{"scope","all_players_selected_blueprint"},{"blueprint",enforcementBlueprint}});
                        if(auto* player=Player(enforcementProofSteam))ArkApi::GetApiUtils().SendChatMessage(player,L"ARKLAND",L"Item preservado. Bloqueio do LEG configurado agora ativo para todos os jogadores nesta estrutura.");
                    }else{enforcementPrepared=true;enforcementWaitReason=reason;}
                }else{enforcementPrepared=false;enforcementWaitReason="Item retention failed; enforcement not enabled";}
            }
        }
    }catch(const std::exception& error){SuspendPlacementRuntime(std::string("placement_runtime_error: ")+error.what());}
}
}

void StartPlacementRuntime(const PluginConfiguration& config,LimitEngine& value,InventoryJournal& sink){
    persistentLicenses.reset();
    if(config.persistentLicensesEnabled)persistentLicenses=std::make_unique<PersistentLicenses>(config.persistentLicensesFile,config.Identity().canonicalInstancePath);
    engine=&value;baseEngine=&value;configuredLimits=config.limits;quotaEngine.reset();quotaActive=false;quotaRecords.clear();
    quotaSteam.clear();quotaBlueprint.clear();quotaOwner.clear();quotaMode.clear();
    quotaLimits=Configuration{};quotaLicenseExpiry=0;
    journal=&sink;pilotEnabled=config.placementPilotEnabled;instance=config.Identity().displayId;
    generalEnabled=config.generalEnforcementEnabled;generalRequested=generalEnabled;generalWaitReason=generalEnabled?"waiting_for_independent_inventory_certificate":"disabled";
    nextGeneralArmCheck={};nextGeneralRegistryCheck={};denialMonitor=PlacementDenialMonitor{};
    pending.clear();provenBlueprints.clear();trial=Trial{};denied=committed=cancelled=bypassed=0;
    runtimeTestLicenses.clear();lastAttemptNotice.clear();retentionNoticeSent=false;
    enforcementPrepared=false;automaticRetention=false;enforcementBlueprint.clear();enforcementProofSteam.clear();enforcementWaitReason.clear();
    suspendedReason="inventory_not_validated";
    installed=true;
    ArkApi::GetCommands().AddOnTickCallback("StructureLimitsPlacement",&Tick);
    ArkApi::GetCommands().AddRconCommand(L"StructureLimits.Pilot",&PilotCommand);
    ArkApi::GetCommands().AddRconCommand(L"StructureLimits.Quota",&QuotaCommand);
    ArkApi::GetCommands().AddRconCommand(L"StructureLimits.Enforcement",&EnforceCommand);
    ArkApi::GetCommands().AddRconCommand(L"StructureLimits.License",&LicenseCommand);
}
void SuspendPlacementRuntime(const std::string& reason){
    // Failure is latched. A temporary native ownership failure must not cause
    // an automatic restart on the next tick with an old census certificate.
    if(GeneralEnforcementActive()){generalRequested=false;generalWaitReason=reason;}
    suspendedReason=reason;
    if(engine){engine->SuspendEnforcement();for(const auto& [key,value]:pending)engine->CancelPlacement(value.reservation);}
    pending.clear();if(trial.state=="armed"||trial.state=="observing_item")trial.state="suspended";
    if(quotaActive){
        quotaActive=false;engine=baseEngine;quotaEngine.reset();quotaRecords.clear();
        quotaLicenseExpiry=0;
        if(auto* player=Player(quotaSteam))ArkApi::GetApiUtils().SendChatMessage(player,L"ARKLAND",L"Piloto de cota suspenso para reconciliar o inventario. Nenhuma estrutura foi removida.");
    }
    if(reason=="world_cleanup"||reason=="stopped")provenBlueprints.clear();
}
void StopPlacementRuntime(){
    SuspendPlacementRuntime("stopped");
    if(installed)ArkApi::GetCommands().RemoveRconCommand(L"StructureLimits.License");
    if(installed){ArkApi::GetCommands().RemoveOnTickCallback("StructureLimitsPlacement");ArkApi::GetCommands().RemoveRconCommand(L"StructureLimits.Pilot");ArkApi::GetCommands().RemoveRconCommand(L"StructureLimits.Quota");ArkApi::GetCommands().RemoveRconCommand(L"StructureLimits.Enforcement");installed=false;}
    engine=nullptr;baseEngine=nullptr;journal=nullptr;pilotEnabled=false;
    generalEnabled=false;generalRequested=false;denialMonitor=PlacementDenialMonitor{};
    persistentLicenses.reset();
}
bool ReloadPlacementConfiguration(Configuration limits){
    if(!baseEngine||!pending.empty()||trial.state=="observing_item")return false;
    // Prepare the copy before touching any active configuration.
    auto prepared=limits;
    if(quotaActive&&ConfiguredMode()){
        auto active=limits;
        if(!quotaEngine->ReloadConfiguration(std::move(active)))return false;
        if(!baseEngine->ReloadConfiguration(std::move(prepared))){SuspendPlacementRuntime("configuration_reload_failed");return false;}
        quotaLimits=limits;std::swap(configuredLimits,limits);return true;
    }
    if(!baseEngine->ReloadConfiguration(std::move(prepared)))return false;
    if(quotaActive||trial.state=="armed")SuspendPlacementRuntime("configuration_reloaded");
    std::swap(configuredLimits,limits);
    return true;
}
PlacementProbe ProbeBeforePlacement(APrimalStructure* structure,APlayerController* player,bool finalPlacement){
    if(!GeneralEnforcementActive()||!finalPlacement||!structure||!player||!player->IsA(AShooterPlayerController::GetPrivateStaticClass()))return {};
    const auto item=Blueprint(structure->ConsumesPrimalItemField().uClass);
    return {item,ItemCount(static_cast<AShooterPlayerController*>(player),item)};
}
int CheckPlacementGate(APrimalStructure* structure,APlayerController* player,const FVector& location,bool finalPlacement,int originalResult,const PlacementProbe& probe){
    if(!engine||!journal||!journal->Healthy()||!structure||!finalPlacement||originalResult!=1)return originalResult;
    const auto steam=Steam(player),blueprint=Blueprint(structure->ClassField());if(steam.empty()||blueprint.empty())return originalResult;
    const auto now=Clock::now();
    auto generalVeto=[&](){
        const auto item=Blueprint(structure->ConsumesPrimalItemField().uClass);
        if(probe.item!=item||!denialMonitor.Arm(steam,blueprint,item,probe.beforeOriginal,ItemCount(static_cast<AShooterPlayerController*>(player),item),SteadyMs())){
            SuspendPlacementRuntime("general_veto_item_boundary_unverifiable");++bypassed;return originalResult;
        }
        ++denied;return 0;
    };
    if(GeneralEnforcementActive()&&denialMonitor.Pending(steam,probe.item))return generalVeto();
    if(automaticRetention&&trial.state=="observing_item"&&trial.steam==steam&&trial.blueprint==blueprint){++denied;return 0;}
    if(pilotEnabled&&trial.state=="armed"&&now<trial.expires&&trial.steam==steam&&(trial.blueprint.empty()||trial.blueprint==blueprint)){
        trial.blueprint=blueprint;trial.itemBlueprint=Blueprint(structure->ConsumesPrimalItemField().uClass);
        const auto initial=trial.armedItems.find(trial.itemBlueprint);
        trial.before=initial==trial.armedItems.end()?-1:initial->second;
        const auto atHook=ItemCount(static_cast<AShooterPlayerController*>(player),trial.itemBlueprint);
        if(trial.before<=0||atHook!=trial.before){trial.state="inventory_changed_before_hook";
            Event("placement_pilot_unverifiable",{{"item_at_arm",trial.before},{"item_at_hook",atHook}});return originalResult;}
        trial.state="observing_item";trial.checkAfter=now+std::chrono::seconds(2);
        if(!Event("placement_pilot_veto",{{"item_before",trial.before},{"original_result",originalResult}})){
            trial.state="journal_unavailable";return originalResult;}
        ++denied;
        ArkApi::GetApiUtils().SendChatMessage(static_cast<AShooterPlayerController*>(player),L"ARKLAND",L"Piloto de bloqueio: posicionamento recusado. Aguarde 2 segundos; o item deve permanecer no inventario.");
        return 0;
    }
    if(!engine->IsEnforcing()){++bypassed;return originalResult;}
    if(quotaActive&&quotaMode!="general"&&(blueprint!=quotaBlueprint||(!ConfiguredMode()&&steam!=quotaSteam)))return originalResult;
    std::shared_ptr<const LicenseSnapshot> confirmedLicense;
    if(persistentLicenses&&(!quotaActive||ConfiguredMode())){
        confirmedLicense=persistentLicenses->Snapshot();
        if(!confirmedLicense->healthy){SuspendPlacementRuntime("persistent_license_"+confirmedLicense->error);++bypassed;return originalResult;}
    }
    if(quotaActive){std::string reason;if(!ValidateQuotaRegistry(quotaRecords,structure,reason)){
        if(reason=="quota_registry_time_budget"){
            // An incomplete bounded check cannot authorize a placement. Keep the
            // existing scope/counts and retry the complete check on the next attempt.
            // Do not suspend: suspension would allow every following placement.
            validationRetryReason=reason;++validationDeferred;
            if(!Event("placement_validation_deferred",{{"reason",reason},{"blueprint",blueprint},{"actor_steam_id",steam}}))return originalResult;
            const bool general=GeneralEnforcementActive();const int result=general?generalVeto():0;
            if(!result&&AttemptNotice(steam,blueprint))ArkApi::GetApiUtils().SendChatMessage(static_cast<AShooterPlayerController*>(player),L"ARKLAND",L"Conferencia de cotas ocupada. Posicionamento recusado; tente novamente.");
            if(!general)++denied;return result;
        }
        SuspendPlacementRuntime(reason);return originalResult;}
        validationRetryReason.clear();}
    // Evidence is scoped to the blueprint actually exercised, never a global JSON bypass.
    if(!GeneralEnforcementActive()&&!provenBlueprints.count(blueprint)){
        SuspendPlacementRuntime("placement_blueprint_not_proven");++bypassed;return originalResult;}
    const Key key{reinterpret_cast<std::uintptr_t>(structure),steam};
    if(auto prior=pending.find(key);prior!=pending.end()){
        if(prior->second.blueprint==blueprint&&prior->second.location.X==location.X&&prior->second.location.Y==location.Y&&prior->second.location.Z==location.Z)return originalResult;
        engine->CancelPlacement(prior->second.reservation);pending.erase(prior);++cancelled;
    }
    if(pending.size()>=2048){SuspendPlacementRuntime("placement_reservation_capacity");return originalResult;}
    auto* shooter=static_cast<AShooterPlayerController*>(player);
    auto* state=static_cast<AShooterPlayerState*>(shooter->PlayerStateField());
    if(!state){SuspendPlacementRuntime("player_ownership_unavailable");return originalResult;}
    std::string tribe;
    if(auto* data=state->MyTribeDataField()){
        const auto id=data->TribeIDField();if(id==0||id==-1||id!=shooter->TargetingTeamField()){SuspendPlacementRuntime("player_ownership_conflict");return originalResult;}
        tribe=std::to_string(static_cast<std::uint32_t>(id));
    }else if(state->GetTribeId()>0){SuspendPlacementRuntime("player_tribe_unavailable");return originalResult;}
    const auto owner=Owner::ForPlayer(tribe,steam);
    if(quotaActive&&!ConfiguredMode()&&owner.key!=quotaOwner){SuspendPlacementRuntime("quota_pilot_owner_changed");return originalResult;}
    const auto unixNow=std::chrono::duration_cast<std::chrono::seconds>(std::chrono::system_clock::now().time_since_epoch()).count();
    // Isolated pilot licenses keep their own engine. Configured enforcement
    // consumes the persistent projection; failure bypasses affected decisions
    // rather than treating an unknown paid entitlement as inactive.
    if(confirmedLicense){
        const auto temporary=runtimeTestLicenses.find(steam);
        engine->PutLicense(steam,quotaMode=="general"?confirmedLicense->Expiry(steam):(std::max)(confirmedLicense->Expiry(steam),temporary==runtimeTestLicenses.end()?std::int64_t(0):temporary->second));
    }
    const auto decision=engine->ReservePlacement(tribe,steam,blueprint,unixNow);
    if(decision.state==PlacementState::Denied){
        if(!Event("placement_limit_denied",{{"reason",decision.reason},{"blueprint",blueprint},{"actor_steam_id",steam}}))return originalResult;
        const bool general=GeneralEnforcementActive();const int result=general?generalVeto():0;
        if(!result&&AttemptNotice(steam,blueprint))ArkApi::GetApiUtils().SendChatMessage(shooter,L"ARKLAND",L"Cota de estruturas atingida. Posicionamento recusado. Consulte /limites.");
        if(!general)++denied;return result;}
    if(decision.state==PlacementState::Reserved)pending.emplace(key,Pending{decision.reservationId,steam,blueprint,owner.key,location,now,decision.usesGlobalExtra,decision.usesSpecificExtra});
    return originalResult;
}
void CompletePlacementGate(APrimalStructure* structure,APlayerController* player,bool placed){
    if(!engine||!structure)return;
    const auto steam=Steam(player),blueprint=placed?Blueprint(structure->ClassField()):std::string();
    if(placed)denialMonitor.Placed(steam,blueprint);
    if(placed&&trial.state=="observing_item"&&steam==trial.steam&&blueprint==trial.blueprint)++trial.placementCallbacks;
    const Key key{reinterpret_cast<std::uintptr_t>(structure),steam};const auto entry=pending.find(key);
    if(entry==pending.end()){
        if(placed&&engine->IsEnforcing()){
            if(quotaActive&&quotaMode=="enforced"&&blueprint!=quotaBlueprint){
                const auto record=CaptureQuotaStructure(structure);
                if(record){
                    const auto owner=record->tribeId.empty()?Owner::ForPlayer({},record->steamId):Owner{"tribe:"+record->tribeId,record->tribeId,record->steamId};
                    if(!owner.key.empty()&&engine->TrackObservedPlacement({record->id,owner,record->blueprint})){
                        quotaRecords[record->id]=*record;return;
                    }
                }
                SuspendPlacementRuntime("unrestricted_placement_owner_unavailable");
            }else SuspendPlacementRuntime("placement_without_reservation");
        }
        return;
    }
    const auto request=entry->second;const auto reservation=request.reservation;pending.erase(entry);
    if(!placed){engine->CancelPlacement(reservation);++cancelled;return;}
    const auto id=structure->StructureIDField();
    const auto record=quotaActive?CaptureQuotaStructure(structure):std::optional<ObservedStructure>();
    if(quotaActive&&(!record||Owner::ForPlayer(record->tribeId,request.steam).key!=request.owner||
       (record->tribeId.empty()&&record->steamId!=request.steam))){
        engine->CancelPlacement(reservation);SuspendPlacementRuntime("placement_committed_owner_unavailable");return;}
    if(!id||!engine->CommitPlacement(reservation,std::to_string(id))){engine->CancelPlacement(reservation);SuspendPlacementRuntime("placement_commit_identity_conflict");return;}
    ++committed;
    if(quotaActive)quotaRecords[std::to_string(id)]=*record;
    const auto summary=engine->GetSummary(record?record->tribeId:std::string(),steam);
    for(const auto& limit:summary.specific)if(limit.blueprint==blueprint){
        const auto capacity=limit.primary+(engine->HasActiveLicense(steam,UnixNow())?quotaLimits.SpecificExtraForBlueprint(limit.blueprint):0);
        if(limit.used==capacity&&AttemptNotice(steam,blueprint))if(auto* target=Player(steam))
            ArkApi::GetApiUtils().SendChatMessage(target,L"ARKLAND",L"Cota desta estrutura atingida. Novos posicionamentos serao recusados. Consulte /limites.");
    }
    if(quotaActive)Event(quotaMode=="general"?"placement_quota_committed":"quota_pilot_placement_committed",{{"actor_steam_id",steam},{"blueprint",blueprint},{"structure_id",std::to_string(id)},
        {"uses_global_extra",request.globalExtra},{"uses_specific_extra",request.specificExtra},{"temporary_license_until",quotaLicenseExpiry}});
}
void RemovePlacementGate(APrimalStructure* structure){
    if(!engine||!structure)return;
    for(auto it=pending.begin();it!=pending.end();)if(it->first.first==reinterpret_cast<std::uintptr_t>(structure)){
        engine->CancelPlacement(it->second.reservation);it=pending.erase(it);++cancelled;
    }else ++it;
}
void ReleasePlacementCount(const std::string& structureId){if(engine)engine->ReleaseStructure(structureId);if(quotaActive)quotaRecords.erase(structureId);}
Json PlacementRuntimeStatus(){
    const auto now=std::chrono::duration_cast<std::chrono::seconds>(std::chrono::system_clock::now().time_since_epoch()).count();
    const auto licenseState=persistentLicenses?persistentLicenses->Snapshot():std::make_shared<LicenseSnapshot>();
    return {{"cap_enforcement",engine&&engine->IsEnforcing()},{"suspended_reason",suspendedReason},{"pending_reservations",pending.size()},
        {"persistent_licenses",{{"enabled",bool(persistentLicenses)},{"healthy",licenseState->healthy},{"revision",licenseState->revision},{"digest",licenseState->digest},{"error",persistentLicenses?licenseState->error:"disabled"},{"offline_policy",persistentLicenses?"confirmed_until_expiry":"disabled"}}},
        {"validation_deferred",validationDeferred},{"validation_retry_reason",validationRetryReason},
        {"denied",denied},{"committed",committed},{"cancelled",cancelled},{"bypassed",bypassed},{"pilot_enabled",pilotEnabled},
        {"pilot_state",trial.state},{"pilot_blueprint",trial.blueprint},{"item_before",trial.before},{"item_after",trial.after},
        {"placement_callbacks_after_veto",trial.placementCallbacks},{"proven_blueprints",provenBlueprints},
        {"runtime_test_licenses",runtimeTestLicenses},{"denial_notice_cooldown_seconds",2},
        {"scoped_enforcement",{{"active",ScopedEnforcementActive()},{"prepared",enforcementPrepared},{"blueprint",enforcementBlueprint},{"proof_steam_id",enforcementProofSteam},{"waiting_reason",enforcementWaitReason},{"scope","all_players_selected_blueprint"},{"retention_verification_pending",automaticRetention}}},
        {"general_enforcement",{{"enabled",generalEnabled},{"requested",generalRequested},{"active",GeneralEnforcementActive()},{"scope","all_players_all_blueprints"},
            {"waiting_reason",generalWaitReason},{"retention_pending",denialMonitor.PendingCount()},{"retention_verified",denialMonitor.Verified()},{"retention_failed",denialMonitor.Failed()},
            {"commercial_ready",GeneralRetentionVerified()},{"activation","independent_inventory_certificate_and_healthy_persistent_licenses"}}},
        {"quota_pilot",{{"active",quotaActive&&!ConfiguredMode()},{"mode",quotaMode},{"actor_steam_id",quotaSteam},{"blueprint",quotaBlueprint},{"scope",quotaMode=="general"?"all_players_all_blueprints":quotaMode=="enforced"?"all_players_selected_blueprint":"single_player_single_blueprint"},
            {"extra_percentage",quotaLimits.extraPercentage},{"global_primary",quotaLimits.globalPrimary},{"global_extra",quotaLimits.GlobalExtra()},
            {"temporary_license_active",quotaActive&&quotaEngine&&quotaEngine->HasActiveLicense(quotaSteam,now)},
            {"temporary_license_until",quotaLicenseExpiry},{"license_scope","isolated_pilot_only"}}},
        {"pilot_seconds_remaining",trial.state=="armed"?(std::max)(0LL,std::chrono::duration_cast<std::chrono::seconds>(trial.expires-Clock::now()).count()):0LL}};
}
std::string PlacementPilotMessage(const std::string& steam){
    return trial.steam==steam&&trial.state=="armed"?"\nPiloto de veto armado para sua proxima tentativa; verifique a retencao do item.":std::string();
}
bool QuotaPilotActive(){return quotaActive&&engine&&engine->IsEnforcing();}
bool ScopedEnforcementActive(){return quotaActive&&quotaMode=="enforced"&&engine&&engine->IsEnforcing();}
bool GeneralEnforcementActive(){return quotaActive&&quotaMode=="general"&&engine&&engine->IsEnforcing();}
bool GeneralRetentionVerified(){return GeneralEnforcementActive()&&denialMonitor.Verified()>0&&!denialMonitor.Failed()&&!denialMonitor.PendingCount();}
std::string ScopedEnforcementMessage(){
    if(GeneralEnforcementActive())return "Fiscalizacao continua ativa: LPG/LPE e LEG/LEE, todos os jogadores e estruturas.\n";
    const auto name=configuredLimits.specificNames.count(enforcementBlueprint)?configuredLimits.specificNames.at(enforcementBlueprint):"estrutura selecionada";
    if(ScopedEnforcementActive())return "Fiscalizacao ativa do LEG: "+name+" (todos os jogadores).\n";
    if(enforcementPrepared)return "Fiscalizacao preparada para "+name+"; aguardando comprovacao da retencao na primeira tentativa acima da cota.\n";
    return {};
}
std::string QuotaPilotMessage(const std::string& steam){
    if(GeneralEnforcementActive()){
        std::string tribe;
        if(auto* player=Player(steam))if(auto* state=static_cast<AShooterPlayerState*>(player->PlayerStateField()))
            if(auto* data=state->MyTribeDataField())tribe=std::to_string(static_cast<std::uint32_t>(data->TribeIDField()));
        const auto licenses=persistentLicenses?persistentLicenses->Snapshot():nullptr;
        const bool licensed=licenses&&licenses->healthy&&licenses->Expiry(steam)>UnixNow();
        const auto summary=engine->GetSummary(tribe,steam);
        return ScopedEnforcementMessage()+FormatPrimaryLimitsMessage(summary)+
            (licensed?"\nLicenca persistente ativa.":std::string())+
            FormatLicensedCapacityMessage(summary,configuredLimits,licensed);
    }
    if(ScopedEnforcementActive()){
        std::string tribe;if(auto* player=Player(steam))if(auto* state=static_cast<AShooterPlayerState*>(player->PlayerStateField()))
            if(auto* data=state->MyTribeDataField())tribe=std::to_string(static_cast<std::uint32_t>(data->TribeIDField()));
        std::string license;
        if(runtimeTestLicenses.count(steam)){
            const auto seconds=runtimeTestLicenses.at(steam)-UnixNow();
            if(engine->HasActiveLicense(steam,UnixNow())&&quotaLimits.specificPrimary.count(quotaBlueprint)){
                const auto primary=quotaLimits.specificPrimary.at(quotaBlueprint),extra=quotaLimits.SpecificExtraForBlueprint(quotaBlueprint);
                license="\nLicenca temporaria de teste: "+std::to_string((std::max)(std::int64_t(0),seconds)/60)+" minutos restantes. LEG "+std::to_string(primary)+" + LEE "+std::to_string(extra)+" = "+std::to_string(primary+extra)+" nesta estrutura.";
            }else license="\nLicenca temporaria de teste: inativa; vale somente o limite primario.";
        }
        const auto summary=engine->GetSummary(tribe,steam);
        const bool licensed=engine->HasActiveLicense(steam,UnixNow());
        return ScopedEnforcementMessage()+FormatPrimaryLimitsMessage(summary)+license+
            FormatLicensedCapacityMessage(summary,configuredLimits,licensed)+
            "\nEstruturas existentes preservadas; outras classes seguem em observacao.";
    }
    if(!QuotaPilotActive()||steam!=quotaSteam)return {};
    const auto tribe=quotaOwner.rfind("tribe:",0)==0?quotaOwner.substr(6):std::string();
    auto summary=engine->GetSummary(tribe,steam);
    for(auto& specific:summary.specific)specific.blueprint="estrutura selecionada";
    const std::string mode=quotaMode=="specific"||quotaMode=="specific-extra"?"especifica":quotaMode=="configured"?"configurada":"global";
    const bool extras=quotaMode=="global-extra"||quotaMode=="specific-extra";
    const auto now=std::chrono::duration_cast<std::chrono::seconds>(std::chrono::system_clock::now().time_since_epoch()).count();
    const bool licensed=extras&&quotaEngine->HasActiveLicense(steam,now);
    const std::string license=extras?(licensed?"\nLicenca temporaria do teste: ativa.":"\nLicenca temporaria do teste: inativa."):std::string();
    return "Piloto de cota ("+mode+"): apenas voce e a estrutura selecionada.\n"+
        FormatPrimaryLimitsMessage(summary)+license+
        (extras?FormatLicensedCapacityMessage(summary,quotaLimits,licensed):std::string())+
        "\nValores de teste; bloqueio geral desativado.";
}
}
