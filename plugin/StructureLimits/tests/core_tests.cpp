#include "StructureLimitsCore.h"
#include "DurableOutbox.h"
#include "StructureLimitsConfig.h"
#include "LocalSnapshotStore.h"
#include "OutboxSynchronizer.h"
#include "ObservedInventory.h"
#include "InventoryJournal.h"
#include "OwnerDirectory.h"
#include "BorrowedNativeArray.h"
#include "CooperativeBudget.h"
#include "PersistentLicenses.h"
#include "PlacementDenialMonitor.h"
#include <cstring>
#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <Windows.h>
#endif

#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdlib>
#include <cassert>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <limits>
#include <memory>
#include <thread>
#include <vector>

using namespace StructureLimits;

namespace {

MapIdentity Map() {
    return MakeMapIdentity("Ragnarok", "E:/Mapas/04/");
}

void TestContinuousDenialAuditsAreBoundedAndVerifyRealBoundaries(){
    PlacementDenialMonitor monitor;
    assert(!monitor.Arm("a","bp","item",-1,10,0));
    assert(!monitor.Arm("a","bp","item",10,9,0));
    assert(monitor.Arm("a","bp","item",10,10,100));
    assert(monitor.Arm("a","bp","item",10,10,1900));
    assert(monitor.Arm("a","bp-alternate","item",10,10,1950));
    assert(monitor.PendingCount()==1);
    assert(monitor.Check(2099,[](auto&,auto&){assert(false);return 0;}).empty());
    const auto ok=monitor.Check(2100,[](auto&,auto&){return 10;});
    assert(ok.size()==1&&ok[0].preserved&&monitor.Verified()==1);
    assert(!monitor.Pending("a","item"));
    assert(monitor.Arm("a","bp","item",10,10,3000));
    monitor.Placed("other","bp");
    const auto changed=monitor.Check(5000,[](auto&,auto&){return 9;});
    assert(changed.size()==1&&!changed[0].preserved&&monitor.Failed()==1);
    assert(monitor.Arm("a","bp","item",10,10,6000));
    assert(monitor.Arm("a","bp-alternate","item",10,10,6200));
    monitor.Placed("a","bp-alternate");
    assert(!monitor.Arm("a","bp","item",10,10,6500));
    assert(!monitor.Check(8000,[](auto&,auto&){return 10;})[0].preserved);
    assert(monitor.Arm("a","bp","item",10,10,9000));
    assert(!monitor.Check(11000,[](auto&,auto&){return -1;})[0].preserved);
    PlacementDenialMonitor bounded;
    for(int i=0;i<1024;++i)assert(bounded.Arm(std::to_string(i),"bp","item",1,1,0));
    assert(!bounded.Arm("overflow","bp","item",1,1,0));
}

std::unique_ptr<LimitEngine> ReadyEngine(Configuration config,
                        std::vector<ExistingStructure> structures = {}) {
    auto engine = std::make_unique<LimitEngine>(std::move(config), Map());
    WorldSnapshot snapshot{Map(), true, true, true, std::move(structures)};
    std::string error;
    assert(engine->ActivateFromSnapshot(snapshot, &error));
    assert(error.empty());
    return engine;
}

void TestContinuousMultiClassQuotasAtSeventyFivePercent(){
    Configuration config{4,75,{{"bp/a",2},{"bp/b",2}}};
    auto engine=ReadyEngine(config,{{"a1",Owner::ForPlayer("t","p"),"bp/a"},
        {"a2",Owner::ForPlayer("t","p"),"bp/a"},{"b1",Owner::ForPlayer("t","p"),"bp/b"},
        {"b2",Owner::ForPlayer("t","p"),"bp/b"}});
    assert(config.GlobalExtra()==3&&config.SpecificExtra(2)==2);
    assert(engine->ReservePlacement("t","p","bp/a",100).state==PlacementState::Denied);
    engine->PutLicense("p",200);
    auto third=engine->ReservePlacement("t","p","bp/a",100);
    assert(third.state==PlacementState::Reserved&&third.usesGlobalExtra&&third.usesSpecificExtra);
    assert(engine->CommitPlacement(third.reservationId,"a3"));
    assert(engine->ReservePlacement("t","unlicensed","bp/b",100).state==PlacementState::Denied);
    engine->PutLicense("q",200);
    auto fourth=engine->ReservePlacement("t","q","bp/a",100);
    assert(fourth.state==PlacementState::Reserved&&engine->CommitPlacement(fourth.reservationId,"a4"));
    assert(engine->ReservePlacement("t","p","bp/a",100).state==PlacementState::Denied);
    auto last=engine->ReservePlacement("t","q","bp/new-class",100);
    assert(last.state==PlacementState::Reserved&&engine->CommitPlacement(last.reservationId,"n1"));
    assert(engine->ReservePlacement("t","p","bp/b",100).state==PlacementState::Denied);
    assert(engine->GetSummary("t","p").globalUsed==7);
    engine->PutLicense("p",0);
    assert(engine->ReleaseStructure("n1"));
    assert(engine->ReservePlacement("t","p","bp/b",100).state==PlacementState::Denied);
    assert(engine->ReservePlacement("t","q","bp/b",200).state==PlacementState::Denied);
    engine->PutLicense("q",300);
    auto resumed=engine->ReservePlacement("t","q","bp/b",201);
    assert(resumed.state==PlacementState::Reserved);
    assert(engine->CancelPlacement(resumed.reservationId));
    assert(engine->GetSummary("t","p").globalUsed==6);
}

void TestGeneralConfigurationCannotEnableTemporaryPilotsOrSkipPrerequisites(){
    const auto base=nlohmann::json::parse(R"({"StructureLimits":{"Enabled":true,"MapName":"TheIsland","InstancePath":"E:/Mapas/05","LPG":2500,"ExtraPercentage":75,"GeneralEnforcementEnabled":true,"LiveInventoryEnabled":true,"PersistentLicensesEnabled":true,"PersistentLicensesFile":"E:/licenses.json","LicenseOfflinePolicy":"confirmed_until_expiry","LocalSnapshotFile":"E:/snapshot.json","LocalOutboxDirectory":"E:/outbox"}})");
    const auto valid=ParsePluginConfiguration(base.dump());
    assert(valid.generalEnforcementEnabled&&!valid.placementPilotEnabled);
    for(const auto* key:{"Enabled","LiveInventoryEnabled","PersistentLicensesEnabled"}){
        auto value=base;value["StructureLimits"][key]=false;bool rejected=false;
        try{ParsePluginConfiguration(value.dump());}catch(const std::invalid_argument&){rejected=true;}
        assert(rejected);
    }
    auto value=base;value["StructureLimits"]["PlacementPilotEnabled"]=true;bool rejected=false;
    try{ParsePluginConfiguration(value.dump());}catch(const std::invalid_argument&){rejected=true;}
    assert(rejected);
}

void TestLicensedCapacityMessage(){
    Configuration config;
    config.globalPrimary=8;
    config.extraPercentage=25;
    config.specificPrimary.emplace("bp/auto",5);
    config.specificNames.emplace("bp/auto","Auto Crafter");
    LimitsSummary summary{9,8,0,{{"bp/auto",6,5,0,"Auto Crafter"}}};
    const auto licensed=FormatLicensedCapacityMessage(summary,config,true);
    assert(licensed.find("LPE: 9/10 (LPG 8 + 2)")!=std::string::npos);
    assert(licensed.find("LEE Auto Crafter: 6/7 (LEG 5 + 2)")!=std::string::npos);
    const auto unlicensed=FormatLicensedCapacityMessage(summary,config,false);
    assert(unlicensed.find("capacidades extras LPE/LEE indisponiveis")!=std::string::npos);
    assert(unlicensed.find("LPE: 9/")==std::string::npos);
}

void TestExtraRoundingAndValidation() {
    Configuration config{11, 25, {{"bp/generator", 1}}};
    assert(config.GlobalExtra() == 3);
    assert(config.SpecificExtra(1) == 1);
    config.globalPrimary = 0;
    bool threw = false;
    try { config.Validate(); } catch (...) { threw = true; }
    assert(threw);
    config.Validate(false);
}

void TestConfigurationParsingAndFailSafeValidation() {
    const auto disabled = ParsePluginConfiguration(R"({"StructureLimits":{"Enabled":false,"LPG":0,"ExtraPercentage":25}})");
    assert(!disabled.enabled);

    const auto enabled = ParsePluginConfiguration(R"({"StructureLimits":{"Enabled":true,"MapName":"Ragnarok","InstancePath":"E:/Mapas/04","LPG":100,"ExtraPercentage":25,"SpecificBlueprints":[{"Blueprint":"bp/gen","LEG":10}],"EnforcementRequiresValidatedInventory":true,"LocalSnapshotFile":"E:/Backups/StructureLimits/04/snapshot.json","LocalOutboxDirectory":"E:/Backups/StructureLimits/04/outbox"}})");
    assert(enabled.enabled);
    assert(enabled.limits.GlobalExtra() == 25);
    assert(enabled.limits.SpecificExtra(10) == 3);
    assert(enabled.Identity().displayId == "08RAG04");

    const auto observer = ParsePluginConfiguration(R"({"StructureLimits":{"Enabled":true,"LiveInventoryEnabled":true,"MapName":"TheIsland","InstancePath":"E:/Mapas/05","LPG":0,"GeneralEnforcementEnabled":false,"PlacementPilotEnabled":false,"LocalSnapshotFile":"E:/StructureLimits/05/snapshot.json","LocalOutboxDirectory":"E:/StructureLimits/05/outbox"}})");
    assert(observer.enabled && observer.liveInventoryEnabled);
    assert(observer.limits.globalPrimary == 0);
    LimitEngine observerEngine(observer.limits, observer.Identity(), true);
    WorldSnapshot unconfigured{observer.Identity(), true, true, true, {}};
    std::string activationError;
    assert(!observerEngine.ActivateFromSnapshot(unconfigured, &activationError));
    assert(!observerEngine.IsEnforcing());
    LimitsSummary observedOnly{17, 0, 0, {}};
    assert(FormatPrimaryLimitsMessage(observedOnly).find(
        "LPG nao configurado | estruturas observadas: 17") != std::string::npos);

    auto enforcementWithoutLimit = nlohmann::json::parse(
        R"({"StructureLimits":{"Enabled":true,"LiveInventoryEnabled":true,"GeneralEnforcementEnabled":true,"PersistentLicensesEnabled":true,"PersistentLicensesFile":"E:/licenses.json","LicenseOfflinePolicy":"confirmed_until_expiry","MapName":"TheIsland","InstancePath":"E:/Mapas/05","LPG":0,"LocalSnapshotFile":"E:/StructureLimits/05/snapshot.json","LocalOutboxDirectory":"E:/StructureLimits/05/outbox"}})");
    bool rejectedUnconfiguredEnforcement = false;
    try { (void)ParsePluginConfiguration(enforcementWithoutLimit.dump()); }
    catch (const std::invalid_argument&) { rejectedUnconfiguredEnforcement = true; }
    assert(rejectedUnconfiguredEnforcement);

    bool rejected = false;
    try {
        (void)ParsePluginConfiguration(R"({"StructureLimits":{"Enabled":true,"MapName":"Ragnarok","InstancePath":"E:/Mapas/04","LPG":100,"LocalOutboxDirectory":"E:/outbox"}})");
    } catch (const std::invalid_argument&) { rejected = true; }
    assert(rejected);

    rejected = false;
    try {
        (void)ParsePluginConfiguration(R"({"StructureLimits":{"Enabled":true,"MapName":"Ragnarok","InstancePath":"E:/Mapas/04","LPG":100,"SpecificBlueprints":[{"Blueprint":"bp/gen","LEG":10},{"Blueprint":"bp/gen","LEG":20}],"LocalSnapshotFile":"E:/snapshot.json","LocalOutboxDirectory":"E:/outbox"}})");
    } catch (const std::invalid_argument&) { rejected = true; }
    assert(rejected);

    rejected = false;
    try {
        (void)ParsePluginConfiguration(R"({"StructureLimits":{"Enabled":true,"MapName":"Ragnarok","InstancePath":"E:/Mapas/04","LPG":100,"EnforcementRequiresValidatedInventory":false,"LocalSnapshotFile":"E:/snapshot.json","LocalOutboxDirectory":"E:/outbox"}})");
    } catch (const std::invalid_argument&) { rejected = true; }
    assert(rejected);

    rejected = false;
    try {
        (void)ParsePluginConfiguration(R"({"StructureLimits":{"Enabled":true,"MapName":"Ragnarok","InstancePath":"Mapas/04","LPG":100,"LocalSnapshotFile":"E:/snapshot.json","LocalOutboxDirectory":"E:/outbox"}})");
    } catch (const std::invalid_argument&) { rejected = true; }
    assert(rejected);
}

void TestReloadPolicyAllowsOnlyLimitChanges() {
    PluginConfiguration current;
    current.enabled = true;
    current.liveInventoryEnabled = true;
    current.mapName = "TheIsland";
    current.instancePath = "E:/Mapas/05";
    current.localSnapshotFile = "E:/StructureLimits/05/snapshot.json";
    current.localOutboxDirectory = "E:/StructureLimits/05/outbox";
    current.offlineOwnersFile = "E:/StructureLimits/05/offline-owners.json";
    current.limits.globalPrimary = 2500;
    current.limits.extraPercentage = 75;
    current.limits.specificPrimary.emplace("/game/structures/wall", 40);

    auto candidate = current;
    candidate.limits.globalPrimary = 3000;
    candidate.limits.extraPercentage = 50;
    candidate.limits.specificPrimary["/game/structures/wall"] = 45;
    assert(ReloadConfigurationPolicyError(current, candidate).empty());

    candidate = current;
    candidate.generalEnforcementEnabled = true;
    auto error = ReloadConfigurationPolicyError(current, candidate);
    assert(error.find("GeneralEnforcementEnabled") != std::string::npos);
    assert(error.find("Previous configuration retained") != std::string::npos);

    candidate = current;
    candidate.persistentLicensesEnabled = true;
    candidate.persistentLicensesFile = "E:/StructureLimits/05/licenses.json";
    candidate.licenseOfflinePolicy = "confirmed_until_expiry";
    error = ReloadConfigurationPolicyError(current, candidate);
    assert(error.find("PersistentLicensesEnabled") != std::string::npos);
    assert(error.find("PersistentLicensesFile") != std::string::npos);
    assert(error.find("LicenseOfflinePolicy") != std::string::npos);

    candidate = current;
    candidate.liveInventoryEnabled = false;
    error = ReloadConfigurationPolicyError(current, candidate);
    assert(error.find("LiveInventoryEnabled") != std::string::npos);

    candidate = current;
    candidate.localOutboxDirectory = "E:/other/outbox";
    error = ReloadConfigurationPolicyError(current, candidate);
    assert(error.find("LocalOutboxDirectory") != std::string::npos);
}

void TestMapIdentity() {
    const auto ragnarok = MakeMapIdentity("Ragnarok", "E:/Mapas/04/");
    const auto island = MakeMapIdentity("The Island", "E:/Mapas/05");
    assert(ragnarok.displayId == "08RAG04");
    assert(island.displayId == "09THE05");
    assert(ragnarok.canonicalInstancePath == "e:\\mapas\\04");
    const auto otherInstance = MakeMapIdentity("Ragnarok", "e:/MAPAS/05");
    assert(otherInstance.displayId == "08RAG05");
    assert(otherInstance.canonicalInstancePath != ragnarok.canonicalInstancePath);
    const auto normalized = MakeMapIdentity("Ragnarok", "E:/Mapas/04/../04/.");
    assert(normalized.canonicalInstancePath == ragnarok.canonicalInstancePath);
}

void TestIncompleteSnapshotFailsOpen() {
    auto engine = std::make_unique<LimitEngine>(Configuration{1, 0, {}}, Map());
    WorldSnapshot incomplete{Map(), false, false, false, {}};
    std::string error;
    assert(!engine->ActivateFromSnapshot(incomplete, &error));
    assert(!error.empty());
    assert(!engine->IsEnforcing());
    const auto decision = engine->ReservePlacement("tribe-a", "steam-a", "bp/wall", 100);
    assert(decision.state == PlacementState::BypassEnforcement);
}

void TestMismatchedInstanceCannotActivate() {
    auto engine = std::make_unique<LimitEngine>(Configuration{1, 0, {}}, Map());
    const auto otherMap = MakeMapIdentity("Ragnarok", "E:/Mapas/05");
    WorldSnapshot snapshot{otherMap, true, true, true, {}};
    std::string error;
    assert(!engine->ActivateFromSnapshot(snapshot, &error));
    assert(!engine->IsEnforcing());
    assert(error.find("different map instance") != std::string::npos);
}

void TestUnprovenPlacementHookCannotActivateEnforcement() {
    auto engine = std::make_unique<LimitEngine>(Configuration{1, 0, {}}, Map());
    WorldSnapshot snapshot{Map(), true, true, false, {}};
    std::string error;
    assert(!engine->ActivateFromSnapshot(snapshot, &error));
    assert(error.find("hook safety") != std::string::npos);
    assert(engine->ReservePlacement("tribe-a", "steam-a", "bp/wall", 100).state ==
           PlacementState::BypassEnforcement);
}

void TestGlobalCapAndReservationRelease() {
    auto engine = ReadyEngine(Configuration{1, 0, {}});
    const auto first = engine->ReservePlacement("tribe-a", "steam-a", "bp/wall", 100);
    assert(first.state == PlacementState::Reserved);
    const auto second = engine->ReservePlacement("tribe-a", "steam-b", "bp/door", 100);
    assert(second.state == PlacementState::Denied);
    assert(engine->CancelPlacement(first.reservationId));
    const auto retry = engine->ReservePlacement("tribe-a", "steam-b", "bp/door", 100);
    assert(retry.state == PlacementState::Reserved);
    assert(engine->CommitPlacement(retry.reservationId, "structure-1"));
    assert(!engine->CommitPlacement(retry.reservationId, "structure-2"));
    assert(engine->ReleaseStructure("structure-1"));
    assert(!engine->ReleaseStructure("structure-1"));
}

void TestExtraCapacityIsSharedAcrossLicensedPlayers() {
    auto engine = ReadyEngine(Configuration{1, 100, {}}, {
        {"primary", Owner::ForPlayer("tribe-a", "steam-a"), "bp/wall"}
    });
    engine->PutLicense("steam-a", 1000);
    engine->PutLicense("steam-b", 1000);
    auto first = engine->ReservePlacement("tribe-a", "steam-a", "bp/wall", 100);
    assert(first.state == PlacementState::Reserved && first.usesGlobalExtra);
    assert(engine->CommitPlacement(first.reservationId, "extra-1"));
    auto second = engine->ReservePlacement("tribe-a", "steam-b", "bp/wall", 100);
    assert(second.state == PlacementState::Denied);
}

void TestSpecificAndCrossDimensionLicense() {
    auto engine = ReadyEngine(Configuration{3, 50, {{"bp/gen", 1}}}, {
        {"s1", Owner::ForPlayer("tribe-a", "steam-a"), "bp/gen"},
        {"s2", Owner::ForPlayer("tribe-a", "steam-a"), "bp/wall"}
    });
    auto denied = engine->ReservePlacement("tribe-a", "steam-a", "bp/gen", 100);
    assert(denied.state == PlacementState::Denied);
    assert(denied.usesSpecificExtra);
    engine->PutLicense("steam-a", 101);
    auto allowed = engine->ReservePlacement("tribe-a", "steam-a", "bp/gen", 100);
    assert(allowed.state == PlacementState::Reserved);
    assert(allowed.usesSpecificExtra && !allowed.usesGlobalExtra);
    assert(engine->CancelPlacement(allowed.reservationId));

    auto globalEngine = ReadyEngine(Configuration{2, 50, {{"bp/gen", 1}}}, {
        {"g1", Owner::ForPlayer("tribe-a", "steam-a"), "bp/gen"},
        {"g2", Owner::ForPlayer("tribe-a", "steam-a"), "bp/wall"}
    });
    globalEngine->PutLicense("steam-a", 101);
    auto globalExtra = globalEngine->ReservePlacement("tribe-a", "steam-a", "bp/wall", 100);
    assert(globalExtra.state == PlacementState::Reserved);
    assert(globalExtra.usesGlobalExtra && !globalExtra.usesSpecificExtra);
}

void TestLicenseRenewalIsCumulative() {
    auto engine = ReadyEngine(Configuration{1, 0, {}});
    constexpr std::int64_t day = 24 * 60 * 60;
    engine->PutLicense("steam-a", 2 * day);
    assert(engine->RenewLicense("steam-a", 0) == 32 * day);
    assert(engine->HasActiveLicense("steam-a", 31 * day));
    assert(!engine->HasActiveLicense("steam-a", 32 * day));
}

void TestSoloPlayerGetsIndependentOwner() {
    auto engine = ReadyEngine(Configuration{1, 0, {}});
    auto one = engine->ReservePlacement("", "steam-one", "bp/wall", 100);
    assert(one.state == PlacementState::Reserved);
    assert(engine->CommitPlacement(one.reservationId, "solo-structure"));
    const auto own = engine->GetSummary("", "steam-one");
    const auto other = engine->GetSummary("", "steam-two");
    assert(own.globalUsed == 1);
    assert(other.globalUsed == 0);
}

void TestOwnershipReassignmentMovesCountsExactlyOnce() {
    auto engine = ReadyEngine(Configuration{5, 25, {{"bp/gen", 2}}}, {
        {"placed", Owner::ForPlayer("tribe-a", "steam-a"), "bp/gen"}
    });
    assert(engine->ReassignStructure("placed", Owner::ForPlayer("tribe-b", "steam-b")));
    assert(engine->GetSummary("tribe-a", "steam-a").globalUsed == 0);
    assert(engine->GetSummary("tribe-b", "steam-b").globalUsed == 1);
    assert(engine->GetSummary("tribe-b", "steam-b").specific.front().used == 1);
    assert(engine->ReassignStructure("placed", Owner::ForPlayer("tribe-b", "steam-c")));
    assert(engine->GetSummary("tribe-b", "steam-c").globalUsed == 1);
}

void TestLoweredLimitsPreserveExistingStructures() {
    auto engine = ReadyEngine(Configuration{1, 0, {}}, {
        {"old-1", Owner::ForPlayer("tribe-a", "steam-a"), "bp/wall"},
        {"old-2", Owner::ForPlayer("tribe-a", "steam-a"), "bp/wall"}
    });
    assert(engine->GetSummary("tribe-a", "steam-a").globalUsed == 2);
    const auto denied = engine->ReservePlacement("tribe-a", "steam-a", "bp/wall", 100);
    assert(denied.state == PlacementState::Denied);
    assert(engine->GetSummary("tribe-a", "steam-a").globalUsed == 2);
}

void TestSuspendingEnforcementPreservesInflightReservation() {
    auto engine = ReadyEngine(Configuration{1, 0, {}});
    const auto reservation = engine->ReservePlacement("tribe-a", "steam-a", "bp/wall", 100);
    assert(reservation.state == PlacementState::Reserved);
    engine->SuspendEnforcement();
    assert(engine->CommitPlacement(reservation.reservationId, "inflight"));
    assert(engine->GetSummary("tribe-a", "steam-a").globalUsed == 1);
    assert(engine->ReservePlacement("tribe-a", "steam-b", "bp/wall", 100).state ==
           PlacementState::BypassEnforcement);
}

void TestChatSummaryShowsPrimaryOnly() {
    LimitsSummary summary{7, 10, 3, {{"bp/generator", 2, 4, 2, "Generator"}}};
    const auto message = FormatPrimaryLimitsMessage(summary);
    assert(message.find("LPG: 7/10") != std::string::npos);
    assert(message.find("LEG Generator: 2/4") != std::string::npos);
    assert(message.find("LPE:") == std::string::npos);
    assert(message.find("LEE:") == std::string::npos);
}

void TestTribeMergeUsesOnlyGlobalCombinedLimit() {
    auto engine = ReadyEngine(Configuration{5, 25, {{"bp/gen", 1}}}, {
        {"a1", Owner::ForPlayer("a", "steam-a"), "bp/gen"},
        {"a2", Owner::ForPlayer("a", "steam-a"), "bp/gen"},
        {"a3", Owner::ForPlayer("a", "steam-a"), "bp/gen"},
        {"b1", Owner::ForPlayer("b", "steam-b"), "bp/gen"},
        {"b2", Owner::ForPlayer("b", "steam-b"), "bp/gen"},
        {"b3", Owner::ForPlayer("b", "steam-b"), "bp/gen"}
    });
    assert(engine->CanMergeTribes("a", "b")); // 6 <= ceil(5 + 25%)
    auto larger = ReadyEngine(Configuration{5, 25, {}}, {
        {"a1", Owner::ForPlayer("a", "steam-a"), "bp/wall"},
        {"a2", Owner::ForPlayer("a", "steam-a"), "bp/wall"},
        {"a3", Owner::ForPlayer("a", "steam-a"), "bp/wall"},
        {"a4", Owner::ForPlayer("a", "steam-a"), "bp/wall"},
        {"a5", Owner::ForPlayer("a", "steam-a"), "bp/wall"},
        {"b1", Owner::ForPlayer("b", "steam-b"), "bp/wall"},
        {"b2", Owner::ForPlayer("b", "steam-b"), "bp/wall"},
        {"b3", Owner::ForPlayer("b", "steam-b"), "bp/wall"}
    });
    assert(!larger->CanMergeTribes("a", "b"));
}

void TestConcurrentReservationsCannotOverbookPrimaryCap() {
    auto engine = ReadyEngine(Configuration{1, 0, {}});
    std::atomic<int> reserved{0};
    std::vector<std::thread> workers;
    for (int i = 0; i < 24; ++i) {
        workers.emplace_back([&, i] {
            auto decision = engine->ReservePlacement("tribe-a",
                "steam-" + std::to_string(i), "bp/wall", 100);
            if (decision.state == PlacementState::Reserved) ++reserved;
        });
    }
    for (auto& worker : workers) worker.join();
    assert(reserved.load() == 1);
}

void TestOutboxIdempotencyAndAcknowledgement() {
    const auto nonce = std::chrono::steady_clock::now().time_since_epoch().count();
    const auto path = std::filesystem::temp_directory_path() /
        ("arkland-structure-limits-test-outbox-" + std::to_string(nonce));
    std::error_code ec;
    DurableOutbox outbox(path);
    outbox.Initialize();
    std::string error;
    assert(outbox.Enqueue("event_1", "{\"type\":\"placed\"}", &error));
    assert(outbox.Enqueue("event_1", "{\"type\":\"placed\"}", &error));
    assert(!outbox.Enqueue("event_1", "{\"type\":\"destroyed\"}", &error));
    assert(!outbox.Enqueue("../escape", "{}", &error));
    DurableOutbox afterRestart(path);
    const auto restoredPending = afterRestart.Pending(&error);
    assert(restoredPending.size() == 1 && restoredPending.front().eventId == "event_1");
    auto pending = outbox.Pending(&error);
    assert(pending.size() == 1 && pending.front().eventId == "event_1");
    assert(outbox.Acknowledge("event_1", &error));
    assert(outbox.Pending(&error).empty());
    { std::ofstream orphan(path / "orphan.tmp", std::ios::binary); orphan << "partial"; }
    assert(outbox.Pending(&error).empty());
    assert(error.find("interrupted temporary") != std::string::npos);
    std::filesystem::remove_all(path, ec);
}

void TestOutboxRejectsOversizedEvents() {
    const auto nonce = std::chrono::steady_clock::now().time_since_epoch().count();
    const auto path = std::filesystem::temp_directory_path() /
        ("arkland-structure-limits-test-outbox-bounds-" + std::to_string(nonce));
    std::error_code ec;
    DurableOutbox outbox(path);
    outbox.Initialize();
    const std::string oversized(4 * 1024 * 1024 + 1, 'x');
    std::string error;
    assert(!outbox.Enqueue("too_large", oversized, &error));
    assert(error.find("4 MiB") != std::string::npos);
    {
        std::ofstream file(path / "corrupt.evt", std::ios::binary);
        file.write(oversized.data(), static_cast<std::streamsize>(oversized.size()));
        assert(file.good());
    }
    const auto pending = outbox.Pending(&error);
    assert(pending.empty());
    assert(error.find("4 MiB") != std::string::npos);
    std::filesystem::remove_all(path, ec);
}

void TestLocalSnapshotCandidateNeverEnablesEnforcement() {
    const auto nonce = std::chrono::steady_clock::now().time_since_epoch().count();
    const auto path = std::filesystem::temp_directory_path() /
        ("arkland-structure-limits-test-snapshot-" + std::to_string(nonce)) /
        "world.snapshot.json";
    std::error_code ec;
    const auto map = Map();
    LocalSnapshotStore store(path, map);
    WorldSnapshot snapshot{map, true, true, true, {
        {"structure-1", Owner::ForPlayer("tribe-a", "steam-a"), "bp/wall"},
        {"structure-2", Owner::ForPlayer("tribe-a", "steam-b"), "bp/gen"}
    }};
    std::string error;
    assert(store.Save(snapshot, &error));
    auto loaded = store.LoadCandidate();
    assert(loaded.found && loaded.usable && loaded.candidate.structures.size() == 2);
    assert(!loaded.candidate.complete && !loaded.candidate.validated &&
           !loaded.candidate.placementHookValidated);
    LimitEngine engine(Configuration{100, 25, {}}, map);
    assert(!engine.ActivateFromSnapshot(loaded.candidate, &error));
    assert(!engine.IsEnforcing());

    WorldSnapshot incomplete{map, false, false, false, snapshot.structures};
    assert(!store.Save(incomplete, &error));
    const auto wrongMapPath = MakeMapIdentity("Ragnarok", "E:/Mapas/05");
    LocalSnapshotStore wrongMapStore(path, wrongMapPath);
    assert(!wrongMapStore.LoadCandidate().usable);

    { std::ofstream output(path, std::ios::binary | std::ios::trunc); output << "broken"; }
    assert(!store.LoadCandidate().usable);
    std::filesystem::remove_all(path.parent_path(), ec);

    const auto orphanPath = std::filesystem::temp_directory_path() /
        ("arkland-structure-limits-test-orphan-" + std::to_string(nonce)) /
        "missing.snapshot.json";
    std::filesystem::create_directories(orphanPath.parent_path());
    { std::ofstream output(orphanPath.string() + ".1.tmp", std::ios::binary); output << "partial"; }
    const auto orphan = LocalSnapshotStore(orphanPath, map).LoadCandidate();
    assert(!orphan.found && orphan.interruptedWriteFound && !orphan.usable);
    std::filesystem::remove_all(orphanPath.parent_path(), ec);
}

void TestOutboxSynchronizerRetriesWithoutDroppingEvent() {
    const auto nonce = std::chrono::steady_clock::now().time_since_epoch().count();
    const auto path = std::filesystem::temp_directory_path() /
        ("arkland-structure-limits-test-sync-" + std::to_string(nonce));
    std::error_code ec;
    DurableOutbox outbox(path);
    outbox.Initialize();
    std::string error;
    assert(outbox.Enqueue("retry_event", "{\"type\":\"placed\"}", &error));
    std::atomic<int> attempts{0};
    OutboxSynchronizer sync(outbox,
        [&attempts](const OutboxEvent& event, std::string& sendError) {
            assert(event.eventId == "retry_event");
            if (++attempts == 1) {
                sendError = "temporary sink failure";
                return false;
            }
            return true;
        }, std::chrono::milliseconds(10));
    assert(sync.Start(&error));
    const auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(2);
    while (sync.DeliveredCount() == 0 && std::chrono::steady_clock::now() < deadline)
        std::this_thread::sleep_for(std::chrono::milliseconds(5));
    sync.Stop();
    assert(attempts >= 2 && sync.DeliveredCount() == 1);
    assert(outbox.Pending(&error).empty());
    std::filesystem::remove_all(path, ec);
}

} // namespace

void TestObservedLedgerIdempotencyAndPartialCoverage() {
    StructureLimits::ObservedInventory inventory;
    using Change=StructureLimits::ObservedInventory::Change;
    StructureLimits::ObservedStructure first;
    first.id="123";first.blueprint="/Game/Test/Foundation.Foundation_C";
    first.targetingTeam=50001;first.playerId=10;first.tribeId="50001";first.steamId="steam-a";
    first.hasCoordinates=true;first.latitude=52.5;first.longitude=42.1;
    assert(inventory.Observe(first)==Change::Added);
    assert(inventory.Observe(first)==Change::None);
    first.placementConfirmed=true;
    assert(inventory.Observe(first)==Change::Updated);
    assert(inventory.Records().size()==1);
    const Configuration config{100,25,{}};
    assert(inventory.Summary(Owner::ForPlayer("50001","steam-b"),config).globalUsed==1);
    assert(inventory.Summary(Owner::ForPlayer("other","steam-a"),config).globalUsed==0);
    auto partial=first;partial.id="234";partial.tribeId="other";
    assert(inventory.Observe(partial)==Change::Added);
    // A later partial scan does not erase the original structure.
    assert(inventory.Observe(partial)==Change::None);
    assert(inventory.Records().size()==2);
    auto removed=inventory.Remove("123");assert(removed&&removed->latitude==52.5);
    assert(!inventory.Remove("123"));
    assert(inventory.Records().size()==1&&inventory.RemovedCount()==1);
    assert(inventory.Observe(first)==Change::Tombstoned);
    assert(inventory.Summary(Owner::ForPlayer("50001","steam-a"),config).globalUsed==0);
}

void TestObservedLedgerOwnershipAndConflict() {
    StructureLimits::ObservedInventory inventory;
    using Change=StructureLimits::ObservedInventory::Change;
    StructureLimits::ObservedStructure value;
    value.id="1";value.blueprint="bp/wall";value.targetingTeam=400;value.playerId=10;
    value.steamId="solo-a";
    assert(inventory.Observe(value)==Change::Added);
    Configuration config{100,25,{}};
    assert(inventory.Summary(Owner::ForPlayer("","solo-a"),config).globalUsed==1);
    assert(inventory.Summary(Owner::ForPlayer("","solo-b"),config).globalUsed==0);
    auto changed=value;changed.targetingTeam=50002;changed.steamId.clear();
    assert(inventory.Observe(changed)==Change::Updated);
    assert(inventory.Summary(Owner::ForPlayer("","solo-a"),config).globalUsed==0);
    changed.tribeId="50002";
    assert(inventory.Observe(changed)==Change::Updated);
    assert(inventory.Summary(Owner::ForPlayer("50002","solo-b"),config).globalUsed==1);
    changed.blueprint="bp/door";
    assert(inventory.Observe(changed)==Change::Conflict&&inventory.Conflicts()==1);
    assert(inventory.Records().at("1").blueprint==NormalizeBlueprintKey("bp/wall"));
    changed.id="0";assert(inventory.Observe(changed)==Change::Invalid);
}

void TestAsynchronousInventoryJournal() {
    const auto path=std::filesystem::temp_directory_path()/("arkland-inventory-journal-test-"+
        std::to_string(std::chrono::steady_clock::now().time_since_epoch().count()));
    DurableOutbox outbox(path);outbox.Initialize();
    {
        InventoryJournal journal(outbox,path/"observed-inventory.json");
        assert(journal.Event({{"type","placement_confirmed"},{"structure_id","123"}}));
        assert(journal.Event({{"type","removed"},{"structure_id","123"}}));
        journal.Record("123",{{"structure_id","123"},{"latitude",52.5}},1);
        journal.Record("123",nullptr,2);
        journal.Record("456",{{"structure_id","456"},{"latitude",42.3}},3);
        // Repeated class deltas replace only their exact identity. Classes with
        // the same short name from different mods must both survive publication.
        nlohmann::json classValue={{"class_name","Floor_C"},{"blueprint","/a/floor.floor"},{"is_structure",false}};
        journal.ClassRecord("/a/floor.floor:Floor_C",classValue);
        classValue["is_structure"]=true;
        journal.ClassRecord("/a/floor.floor:Floor_C",classValue);
        classValue["is_structure"]=false; // Cannot mutate the worker's owned copy.
        journal.ClassRecord("/b/floor.floor:Floor_C",{{"class_name","Floor_C"},{"blueprint","/b/floor.floor"},{"is_structure",true}});
        journal.State({{"complete_inventory",false},{"observed_structures",0}});
        const auto deadline=std::chrono::steady_clock::now()+std::chrono::seconds(3);
        while((journal.Pending()||!std::filesystem::exists(path/"observed-inventory.json"))&&std::chrono::steady_clock::now()<deadline)
            std::this_thread::sleep_for(std::chrono::milliseconds(10));
        assert(journal.Healthy()&&journal.Pending()==0);
    }
    const auto pending=outbox.Pending();assert(pending.size()==2&&pending[0].eventId!=pending[1].eventId);
    assert(std::filesystem::exists(path/"observed-inventory.json"));
    {std::ifstream file(path/"observed-inventory.json");nlohmann::json state;file>>state;
        assert(state.at("structures").size()==1&&state.at("structures")[0].at("structure_id")=="456");
        assert(state.at("class_catalog_count")==2&&state.at("class_catalog").size()==2);
        for(const auto& entry:state.at("class_catalog"))assert(entry.at("is_structure")==true);
        assert(state.at("class_catalog")[0].at("blueprint")!=state.at("class_catalog")[1].at("blueprint"));}
    std::error_code ec;std::filesystem::remove_all(path,ec);
}

void TestJournalRecoversAfterProjectionReaderReleasesFile(){
#ifdef _WIN32
    const auto root=std::filesystem::temp_directory_path()/("arkland-journal-reader-"+std::to_string(std::chrono::steady_clock::now().time_since_epoch().count()));
    DurableOutbox outbox(root);outbox.Initialize();const auto path=root/"state.json";
    {
        InventoryJournal journal(outbox,path);
        journal.State({{"marker",1}});
        const auto initial=std::chrono::steady_clock::now()+std::chrono::seconds(3);
        while(!std::filesystem::exists(path)&&std::chrono::steady_clock::now()<initial)std::this_thread::sleep_for(std::chrono::milliseconds(10));
        assert(std::filesystem::exists(path));
        const auto reader=CreateFileW(path.c_str(),GENERIC_READ,FILE_SHARE_READ|FILE_SHARE_WRITE,nullptr,OPEN_EXISTING,FILE_ATTRIBUTE_NORMAL,nullptr);
        assert(reader!=INVALID_HANDLE_VALUE);
        journal.State({{"marker",2}});
        const auto failure=std::chrono::steady_clock::now()+std::chrono::seconds(3);
        while(!journal.IoFailures()&&std::chrono::steady_clock::now()<failure)std::this_thread::sleep_for(std::chrono::milliseconds(10));
        assert(journal.IoFailures()>0&&!journal.Healthy()&&!journal.LastError().empty());
        CloseHandle(reader);
        const auto recovered=std::chrono::steady_clock::now()+std::chrono::seconds(5);
        while(!journal.Healthy()&&std::chrono::steady_clock::now()<recovered)std::this_thread::sleep_for(std::chrono::milliseconds(10));
        assert(journal.Healthy());
        std::ifstream file(path);nlohmann::json state;file>>state;assert(state.at("marker")==2);
    }
    std::error_code ec;std::filesystem::remove_all(root,ec);
#endif
}

void TestObservedActorIdentityAndSources() {
    StructureLimits::ObservedInventory inventory;
    using Change=StructureLimits::ObservedInventory::Change;
    StructureLimits::ObservedStructure value;
    value.id="9";value.blueprint="bp/floor";value.targetingTeam=50001;
    value.actorName="Floor_C_1";value.actorFullName="Floor_C TheIsland.PersistentLevel.Floor_C_1";value.observedSources=1;
    assert(inventory.Observe(value)==Change::Added);
    value.observedSources=4;
    assert(inventory.Observe(value)==Change::Updated);
    assert(inventory.Records().at("9").observedSources==5);
    value.actorName.clear();value.actorFullName.clear();value.observedSources=0;
    assert(inventory.Observe(value)==Change::None);
    assert(inventory.Records().at("9").actorName=="Floor_C_1");
    value.actorName="Floor_C_2";value.actorFullName="Floor_C TheIsland.PersistentLevel.Floor_C_2";
    assert(inventory.Observe(value)==Change::Conflict);
    assert(inventory.Records().at("9").actorName=="Floor_C_1"&&inventory.Conflicts()==1);
}

void TestPreciseGpsAndNativeDeathCacheMarkers(){
    const auto position=StructureLimits::PreciseMapPosition(72960,-111520,{});
    assert(position&&std::abs(position->latitude-36.06)<0.0000001&&std::abs(position->longitude-59.12)<0.0000001);
    const auto defaults=StructureLimits::PreciseMapPosition(0,0,{0,0,0,0});
    assert(defaults&&defaults->latitude==50&&defaults->longitude==50);
    assert(!StructureLimits::PreciseMapPosition(std::numeric_limits<double>::quiet_NaN(),0,{}));
    assert(StructureLimits::IsGeneratedDeathCache(true,100));
    assert(!StructureLimits::IsGeneratedDeathCache(false,100));
    assert(!StructureLimits::IsGeneratedDeathCache(true,0));
    assert(!StructureLimits::IsGeneratedDeathCache(true,std::numeric_limits<double>::infinity()));
}

nlohmann::json OwnerPayload(){
    const auto map=Map();return {{"format","arkland-owner-directory-v1"},{"instance",map.displayId},
        {"canonical_instance_path",map.canonicalInstancePath},{"saved_directory","savegame"},
        {"parser_commit","1d9a3e2b1a8052fdfc187174edfc920ca53216f3"},{"enforcement_authority",false},
        {"sources",nlohmann::json::array({{{"name","123.arktribe"},{"sha256",std::string(64,'a')},{"bytes",100}}})},
        {"tribes",nlohmann::json::array({{{"tribe_id",123},{"source","123.arktribe"}}})},{"solos",nlohmann::json::array()}};
}
void TestOwnerDirectoryParsingAndScope(){
    auto payload=OwnerPayload();auto parsed=ParseOwnerDirectory(payload.dump(),Map());
    assert(!parsed.valid&&parsed.tribes.at(123)=="123");
    payload["tribes"][0]["name"]="Tribo offline";
    auto named=ParseOwnerDirectory(payload.dump(),Map());
    assert(named.tribeNames.at(123)=="Tribo offline");
    VerifyOwnerSources(named,[](const OwnerSource&){return false;});
    assert(!named.valid&&named.tribeNames.empty());
    for(int scenario=0;scenario<8;++scenario){auto bad=payload;
        if(scenario==0)bad["instance"]="OTHER";
        if(scenario==1)bad["canonical_instance_path"]="e:\\mapas\\05";
        if(scenario==2)bad["saved_directory"]="../other";
        if(scenario==3)bad["sources"][0]["name"]="../123.arktribe";
        if(scenario==4)bad["tribes"][0]["tribe_id"]=124;
        if(scenario==5)bad["enforcement_authority"]=true;
        if(scenario==6)bad["parser_commit"]="unreviewed";
        if(scenario==7)bad["sources"].push_back(bad["sources"][0]);
        bool rejected=false;try{ParseOwnerDirectory(bad.dump(),Map());}catch(...){rejected=true;}assert(rejected);
    }
}
void TestOwnerSourceVerificationAndSolos(){
    auto payload=OwnerPayload();const std::string steam="76561198000000001";
    payload["sources"].push_back({{"name",steam+".arkprofile"},{"sha256",std::string(64,'b')},{"bytes",200}});
    payload["solos"].push_back({{"player_data_id",456},{"steam_id",steam},{"raw_tribe_id",0},{"source",steam+".arkprofile"}});
    auto parsed=ParseOwnerDirectory(payload.dump(),Map());
    assert(VerifyOwnerSources(parsed,[](const OwnerSource&){return true;})&&parsed.valid&&parsed.solos.at(456)==steam);
    assert(!VerifyOwnerSources(parsed,[](const OwnerSource& s){return s.bytes!=200;}));
    assert(!parsed.valid&&parsed.tribes.empty()&&parsed.solos.empty()&&parsed.state=="source_changed");
}
void TestCheckpointOwnerEvidenceCannotSurviveInvalidation(){
    ObservedInventory inventory;ObservedStructure value;value.id="1";value.blueprint="Test_C";
    value.targetingTeam=123;value.playerId=456;value.tribeId="123";value.ownerSource="offline_checkpoint_tribe";
    assert(inventory.Observe(value)==ObservedInventory::Change::Added);
    value.tribeId.clear();value.ownerSource="unresolved";
    assert(inventory.Observe(value)==ObservedInventory::Change::Updated);
    assert(inventory.Records().at("1").tribeId.empty());
    value.tribeId="123";value.ownerSource="native_tribe";inventory.Observe(value);
    value.tribeId.clear();value.ownerSource="unresolved";inventory.Observe(value);
    assert(inventory.Records().at("1").tribeId=="123"&&inventory.Records().at("1").ownerSource=="retained_native");
}
void TestDisabledOwnerStoreIsReadOnly(){
    OwnerDirectoryStore store({},Map());assert(!store.Snapshot()->valid&&store.Snapshot()->state=="disabled");
}
void TestOwnerStoreVerifiesActualFilesOffThread(){
#ifdef _WIN32
    auto root=std::filesystem::temp_directory_path()/("ARKLAND-OwnerTest-"+std::to_string(std::chrono::steady_clock::now().time_since_epoch().count()));
    auto mapRoot=root/"Mapas"/"05";auto sources=mapRoot/"ShooterGame"/"Saved"/"savegame";std::filesystem::create_directories(sources);
    auto map=MakeMapIdentity("TheIsland",mapRoot.string());auto payload=OwnerPayload();payload["instance"]=map.displayId;
    payload["canonical_instance_path"]=map.canonicalInstancePath;payload["sources"][0]["bytes"]=3;
    payload["sources"][0]["sha256"]="ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad";
    {std::ofstream source(sources/"123.arktribe",std::ios::binary);source<<"abc";}
    auto index=root/"owners.json";{std::ofstream file(index);file<<payload.dump();}
    {
        OwnerDirectoryStore store(index,map);
        for(int i=0;i<500&&!store.Snapshot()->valid;++i)std::this_thread::sleep_for(std::chrono::milliseconds(10));
        assert(store.Snapshot()->valid&&store.Snapshot()->tribes.at(123)=="123");
    }
    {std::ofstream source(sources/"123.arktribe",std::ios::binary);source<<"abd";}
    {
        OwnerDirectoryStore store(index,map);
        for(int i=0;i<500&&store.Snapshot()->state!="source_changed";++i)std::this_thread::sleep_for(std::chrono::milliseconds(10));
        assert(!store.Snapshot()->valid&&store.Snapshot()->tribes.empty());
    }
#endif
}

void TestLiveReloadPreservesCountsAndLicenses(){
    const std::string bp="/game/test/autocrafter.autocrafter";
    const auto owner=Owner::ForPlayer("123","76561198171864983");
    Configuration config;config.globalPrimary=1000;config.extraPercentage=25;config.specificPrimary[bp]=5;config.specificNames[bp]="AutoCrafter";
    std::vector<ExistingStructure> structures;
    for(int i=0;i<13;++i)structures.push_back({std::to_string(i+1),owner,bp});
    auto engine=ReadyEngine(config,structures);
    assert(engine->ReservePlacement("123","76561198171864983",bp,100).state==PlacementState::Denied);
    engine->PutLicense("76561198171864983",1000);
    assert(engine->HasActiveLicense("76561198171864983",100));
    assert(engine->ReservePlacement("123","76561198171864983",bp,100).state==PlacementState::Denied);
    assert(engine->TrackObservedPlacement({"100",owner,"/game/test/stone.stone"}));
    assert(engine->TrackObservedPlacement({"100",owner,"/game/test/stone.stone"}));
    assert(engine->GetSummary("123","76561198171864983").globalUsed==14);
    config.specificPrimary[bp]=14;
    assert(engine->ReloadConfiguration(config));
    assert(engine->IsEnforcing());
    assert(engine->HasActiveLicense("76561198171864983",100));
    const auto summary=engine->GetSummary("123","76561198171864983");
    assert(summary.globalUsed==14&&summary.specific.at(0).used==13&&summary.specific.at(0).displayName=="AutoCrafter");
    const auto reservation=engine->ReservePlacement("123","76561198171864983",bp,100);
    assert(reservation.state==PlacementState::Reserved);
    assert(!engine->ReloadConfiguration(config));
    assert(engine->CancelPlacement(reservation.reservationId));
    assert(engine->ReloadConfiguration(config));
    assert(engine->ReleaseStructure("1"));
    assert(engine->GetSummary("123","76561198171864983").specific.at(0).used==12);
}

void TestConfiguredFivePlusTwoAndExpiry(){
    const std::string bp="/game/test/autocrafter.autocrafter",steam="76561198171864983";
    Configuration config{1000,25,{{bp,5}}};
    std::vector<ExistingStructure> placed;
    for(int i=1;i<=5;++i)placed.push_back({std::to_string(i),Owner::ForPlayer("BOT",steam),bp});
    auto engine=ReadyEngine(config,placed);
    assert(config.specificPrimary.at(bp)==5&&config.SpecificExtra(5)==2);
    assert(engine->ReservePlacement("BOT",steam,bp,100).state==PlacementState::Denied);
    engine->PutLicense(steam,200);
    for(int i=6;i<=7;++i){
        const auto request=engine->ReservePlacement("BOT",steam,bp,100);
        assert(request.state==PlacementState::Reserved&&request.usesSpecificExtra&&!request.usesGlobalExtra);
        assert(engine->CommitPlacement(request.reservationId,std::to_string(i)));
    }
    assert(engine->ReservePlacement("BOT",steam,bp,100).state==PlacementState::Denied);
    assert(engine->GetSummary("BOT",steam).specific.front().used==7);
    assert(!engine->HasActiveLicense(steam,200));
    assert(engine->ReservePlacement("BOT",steam,bp,200).state==PlacementState::Denied);
    assert(engine->GetSummary("BOT",steam).specific.front().used==7);
    assert(engine->ReleaseStructure("7")&&engine->ReleaseStructure("6"));
    assert(engine->ReservePlacement("BOT",steam,bp,200).state==PlacementState::Denied);
    engine->PutLicense(steam,300);
    assert(engine->ReservePlacement("BOT",steam,bp,201).state==PlacementState::Reserved);
}

void TestSpecificExtraOverrideAndReload() {
    const std::string bp="bp/autocrafter", other="bp/other", steam="76561198171864983";
    Configuration config{1000,25,{{bp,5},{other,5}}};
    assert(config.SpecificExtraForBlueprint(bp)==2);
    config.specificExtraOverrides[bp]=5;
    assert(config.SpecificExtraForBlueprint(bp)==5);
    assert(config.SpecificExtraForBlueprint(other)==2&&config.GlobalExtra()==250);
    std::vector<ExistingStructure> placed;
    for(int i=1;i<=5;++i)placed.push_back({std::to_string(i),Owner::ForPlayer("BOT",steam),bp});
    auto engine=ReadyEngine(config,placed);
    assert(engine->ReservePlacement("BOT",steam,bp,100).state==PlacementState::Denied);
    engine->PutLicense(steam,200);
    for(int i=6;i<=10;++i){
        const auto request=engine->ReservePlacement("BOT",steam,bp,100);
        assert(request.state==PlacementState::Reserved&&request.usesSpecificExtra);
        assert(engine->CommitPlacement(request.reservationId,std::to_string(i)));
    }
    assert(engine->ReservePlacement("BOT",steam,bp,100).state==PlacementState::Denied);
    config.specificExtraOverrides[bp]=0;
    assert(engine->ReloadConfiguration(config));
    assert(engine->HasActiveLicense(steam,100)&&engine->GetSummary("BOT",steam).specific.front().used==10);
    assert(engine->ReservePlacement("BOT",steam,bp,100).state==PlacementState::Denied);
    config.specificExtraOverrides.clear();
    assert(engine->ReloadConfiguration(config)&&config.SpecificExtraForBlueprint(bp)==2);
    auto parsed=ParsePluginConfiguration(R"({"StructureLimits":{"Enabled":false,"SpecificBlueprints":[{"Blueprint":"bp/auto","LEG":5,"LEE":5},{"Blueprint":"bp/zero","LEG":5,"LEE":0},{"Blueprint":"bp/default","LEG":5,"LEE":null}]}})");
    assert(parsed.limits.SpecificExtraForBlueprint("bp/auto")==5);
    assert(parsed.limits.SpecificExtraForBlueprint("bp/zero")==0);
    assert(parsed.limits.SpecificExtraForBlueprint("bp/default")==2);
    bool rejected=false;
    try{(void)ParsePluginConfiguration(R"({"StructureLimits":{"Enabled":false,"SpecificBlueprints":[{"Blueprint":"bp/auto","LEG":5,"LEE":-1}]}})");}catch(const std::invalid_argument&){rejected=true;}
    assert(rejected);
    config.specificExtraOverrides[bp]=(std::numeric_limits<std::uint64_t>::max)();
    rejected=false;try{config.Validate();}catch(const std::overflow_error&){rejected=true;}
    assert(rejected);
}

void TestAutomaticOwnerHelperWithRealCopies() {
#ifdef _MSC_VER
    char* rootBuffer=nullptr;size_t rootLength=0;
    char* helperBuffer=nullptr;size_t helperLength=0;
    (void)_dupenv_s(&rootBuffer,&rootLength,"ARKLAND_OWNER_INTEGRATION_ROOT");
    (void)_dupenv_s(&helperBuffer,&helperLength,"ARKLAND_OWNER_INDEXER_TEST_EXE");
    const std::unique_ptr<char,decltype(&std::free)> rootOwner(rootBuffer,&std::free);
    const std::unique_ptr<char,decltype(&std::free)> helperOwner(helperBuffer,&std::free);
    const char* rawRoot=rootOwner.get();
    const char* rawHelper=helperOwner.get();
#else
    const char* rawRoot=std::getenv("ARKLAND_OWNER_INTEGRATION_ROOT");
    const char* rawHelper=std::getenv("ARKLAND_OWNER_INDEXER_TEST_EXE");
#endif
    if(!rawRoot||!rawHelper)return;
    const std::filesystem::path root(rawRoot),helper(rawHelper);
    const auto index=root/"ShooterGame"/"Binaries"/"Win64"/"ArkApi"/"Plugins"/"StructureLimits"/"offline-owners.json";
    assert(!std::filesystem::exists(index));
    OwnerDirectoryStore store(index,MakeMapIdentity("TheIsland",root.string()),helper);
    for(int i=0;i<300&&!store.Snapshot()->valid;++i)std::this_thread::sleep_for(std::chrono::milliseconds(100));
    const auto snapshot=store.Snapshot();
    assert(snapshot->valid&&!snapshot->tribes.empty());
    assert(snapshot->tribeNames.size()==snapshot->tribes.size());
    assert(snapshot->automaticRefresh=="refreshed"||snapshot->automaticRefresh=="verified");
    std::cout<<"Automatic ownership helper verified real copied tribe files\n";
}

void TestBorrowedOpaqueNativeArrayUsesGameStride() {
    struct OpaqueSdkTribe {};
    static_assert(sizeof(OpaqueSdkTribe)==1);
    std::vector<std::byte> bytes(3*32);
    const std::uint32_t ids[]={1042665636u,1134351904u,2147483000u};
    for(unsigned i=0;i<3;++i)std::memcpy(bytes.data()+i*32,ids+i,sizeof(ids[i]));
    const auto original=bytes;
    std::vector<std::uint32_t> seen;
    auto visit=[&](OpaqueSdkTribe* entry){std::uint32_t id;std::memcpy(&id,entry,sizeof(id));seen.push_back(id);};
    assert(VisitBorrowedNativeArray<OpaqueSdkTribe>(bytes.data(),3,3,32,visit));
    assert((seen==std::vector<std::uint32_t>(std::begin(ids),std::end(ids))));
    assert(bytes==original);
    seen.clear();
    assert(!VisitBorrowedNativeArray<OpaqueSdkTribe>(bytes.data(),3,3,sizeof(OpaqueSdkTribe),visit));
    assert(!VisitBorrowedNativeArray<OpaqueSdkTribe>(bytes.data(),3,2,32,visit));
    assert(!VisitBorrowedNativeArray<OpaqueSdkTribe>(nullptr,3,3,32,visit));
    assert(!VisitBorrowedNativeArray<OpaqueSdkTribe>(bytes.data(),-1,3,32,visit));
    assert(!VisitBorrowedNativeArray<OpaqueSdkTribe>(bytes.data(),3,3,0,visit));
    assert(VisitBorrowedNativeArray<OpaqueSdkTribe>(nullptr,0,0,32,visit));
    assert(seen.empty()&&bytes==original);
}

void TestCooperativeWorkBudgetAndNativeResume(){
    using Clock=CooperativeBudget::Clock;
    const auto start=Clock::time_point{};
    CooperativeBudget elapsed(start+std::chrono::microseconds(500),64);
    assert(elapsed.Take(start+std::chrono::microseconds(499)));
    assert(!elapsed.Take(start+std::chrono::microseconds(500)));
    CooperativeBudget empty(start+std::chrono::seconds(1),0);
    assert(!empty.Take(start));
    // Resume an opaque native array over five slices, without skipping or
    // duplicating entries. Each access revalidates the current array shape.
    struct Opaque{};
    std::vector<std::byte> records(257*32);
    for(int i=0;i<257;++i)std::memcpy(records.data()+i*32,&i,sizeof(i));
    int cursor=0,slices=0;
    while(cursor<257){
        CooperativeBudget budget(start+std::chrono::seconds(1),64);
        while(cursor<257&&budget.Take(start)){
            auto* item=BorrowedNativeArrayAt<Opaque>(records.data(),257,257,32,cursor);
            assert(item);int actual=-1;std::memcpy(&actual,item,sizeof(actual));assert(actual==cursor);++cursor;
        }
        assert(budget.Used()<=64);++slices;
    }
    assert(slices==5&&cursor==257);
    assert(!BorrowedNativeArrayAt<Opaque>(records.data(),257,257,32,257));
    assert(!BorrowedNativeArrayAt<Opaque>(records.data(),257,257,32,-1));
    assert(!BorrowedNativeArrayAt<Opaque>(records.data(),257,256,32,64));
    assert(!BorrowedNativeArrayAt<Opaque>(nullptr,257,257,32,64));
    assert(!BorrowedNativeArrayAt<Opaque>(records.data(),257,257,1,64));
}

void TestPersistentLicenseSnapshotAndRecovery(){
    const std::string initial=R"({"canonical_instance_path":"D:/Maps/05","format":"arkland-structure-licenses-v1","licenses":{"76561198000000001":2000000000},"revision":1,"digest":"e63eb7898bc2b855cf8dc1fa1f2931b327a8dc4932552e6c9e0282fc4826e5d8"})";
    const std::string revoked=R"({"canonical_instance_path":"D:/Maps/05","format":"arkland-structure-licenses-v1","licenses":{"76561198000000001":0},"revision":2,"digest":"aa5e84bbc3b0f0cb11ccaa75f3cad37539283a6aaa22cbb01a107e3d749845ad"})";
    const std::string steam="76561198000000001";
    const auto snapshot=ParseLicenseSnapshot(initial,"d:\\maps\\05\\");
    assert(snapshot.healthy&&snapshot.Expiry(steam)==2000000000&&snapshot.Expiry("76561198000000002")==0);
    for(const auto& invalid:{std::string("{}"),initial.substr(0,40),initial+"garbage"}){
        bool threw=false;try{ParseLicenseSnapshot(invalid,"D:/Maps/05");}catch(...){threw=true;}assert(threw);
    }
    bool threw=false;try{ParseLicenseSnapshot(initial,"D:/Maps/04");}catch(...){threw=true;}assert(threw);
    auto tampered=initial;tampered.replace(tampered.find("2000000000"),10,"2000000001");
    threw=false;try{ParseLicenseSnapshot(tampered,"D:/Maps/05");}catch(...){threw=true;}assert(threw);
    threw=false;try{ParsePluginConfiguration(R"({"StructureLimits":{"PersistentLicensesEnabled":true,"PersistentLicensesFile":"D:/Maps/05/licenses.json"}})");}catch(...){threw=true;}assert(threw);
    const auto folder=std::filesystem::temp_directory_path()/("arkland-license-test-"+std::to_string(std::chrono::steady_clock::now().time_since_epoch().count()));
    std::filesystem::create_directories(folder);const auto path=folder/"licenses.json";
    auto write=[&](const std::string& bytes){std::ofstream out(path,std::ios::binary|std::ios::trunc);out<<bytes;out.close();assert(out.good());};
    write(initial);
    {
        PersistentLicenses source(path,"D:/Maps/05");
        auto wait=[&](auto predicate){for(int i=0;i<80;++i){if(predicate(source.Snapshot()))return;std::this_thread::sleep_for(std::chrono::milliseconds(50));}assert(false);};
        wait([](auto state){return state->healthy&&state->revision==1;});
        auto engine=ReadyEngine(Configuration{1,100,{{"bp/x",1}}},{{"existing",Owner::ForPlayer({},steam),"bp/x"}});
        engine->PutLicense(steam,source.Snapshot()->Expiry(steam));
        const auto allowed=engine->ReservePlacement({},steam,"bp/x",1900000000);
        assert(allowed.state==PlacementState::Reserved&&engine->CommitPlacement(allowed.reservationId,"extra"));
        write(revoked);wait([](auto state){return state->healthy&&state->revision==2;});
        engine->PutLicense(steam,source.Snapshot()->Expiry(steam));
        assert(engine->ReservePlacement({},steam,"bp/x",1900000000).state==PlacementState::Denied);
        assert(engine->GetSummary({},steam).globalUsed==2); // Revocation preserves the world.
        write(initial);wait([](auto state){return !state->healthy&&state->error=="license_snapshot_rollback";});
        write(revoked);wait([](auto state){return state->healthy&&state->revision==2;});
    }
    {PersistentLicenses restarted(path,"D:/Maps/05");for(int i=0;i<80&&!restarted.Snapshot()->healthy;++i)std::this_thread::sleep_for(std::chrono::milliseconds(50));assert(restarted.Snapshot()->healthy&&restarted.Snapshot()->Expiry(steam)==0);}
    std::filesystem::remove_all(folder);
}

int main() {
    TestContinuousDenialAuditsAreBoundedAndVerifyRealBoundaries();
    TestContinuousMultiClassQuotasAtSeventyFivePercent();
    TestGeneralConfigurationCannotEnableTemporaryPilotsOrSkipPrerequisites();
    std::cerr << "Testing persistent license snapshots\n";
    try {TestPersistentLicenseSnapshotAndRecovery();}
    catch(const std::exception& error){std::cerr<<"Persistent license test exception: "<<error.what()<<"\n";return 1;}
    TestCooperativeWorkBudgetAndNativeResume();
    TestBorrowedOpaqueNativeArrayUsesGameStride();
    TestAutomaticOwnerHelperWithRealCopies();
    TestSpecificExtraOverrideAndReload();
    TestConfiguredFivePlusTwoAndExpiry();
    TestLiveReloadPreservesCountsAndLicenses();
    TestOwnerDirectoryParsingAndScope();
    TestOwnerSourceVerificationAndSolos();
    TestCheckpointOwnerEvidenceCannotSurviveInvalidation();
    TestDisabledOwnerStoreIsReadOnly();
    TestOwnerStoreVerifiesActualFilesOffThread();
    TestPreciseGpsAndNativeDeathCacheMarkers();
    TestObservedActorIdentityAndSources();
    TestAsynchronousInventoryJournal();
    TestJournalRecoversAfterProjectionReaderReleasesFile();
    TestObservedLedgerIdempotencyAndPartialCoverage();
    TestObservedLedgerOwnershipAndConflict();
    TestExtraRoundingAndValidation();
    TestConfigurationParsingAndFailSafeValidation();
    TestReloadPolicyAllowsOnlyLimitChanges();
    TestMapIdentity();
    TestIncompleteSnapshotFailsOpen();
    TestMismatchedInstanceCannotActivate();
    TestUnprovenPlacementHookCannotActivateEnforcement();
    TestGlobalCapAndReservationRelease();
    TestExtraCapacityIsSharedAcrossLicensedPlayers();
    TestSpecificAndCrossDimensionLicense();
    TestLicenseRenewalIsCumulative();
    TestSoloPlayerGetsIndependentOwner();
    TestOwnershipReassignmentMovesCountsExactlyOnce();
    TestLoweredLimitsPreserveExistingStructures();
    TestSuspendingEnforcementPreservesInflightReservation();
    TestChatSummaryShowsPrimaryOnly();
    TestLicensedCapacityMessage();
    TestTribeMergeUsesOnlyGlobalCombinedLimit();
    TestConcurrentReservationsCannotOverbookPrimaryCap();
    TestOutboxIdempotencyAndAcknowledgement();
    TestOutboxRejectsOversizedEvents();
    TestLocalSnapshotCandidateNeverEnablesEnforcement();
    TestOutboxSynchronizerRetriesWithoutDroppingEvent();
    std::cout << "StructureLimits core tests passed\n";
    return 0;
}
