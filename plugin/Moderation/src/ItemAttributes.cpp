#include "Moderation.h"

#include <cmath>
#include <fstream>
#include <optional>
#include <stdexcept>
#include <unordered_map>
#include <unordered_set>
#include <vector>

DECLARE_HOOK(Moderation_ItemCanUse, bool, UPrimalItem*, bool);
DECLARE_HOOK(Moderation_ItemGetWeight, float, UPrimalItem*, bool, bool);

namespace Moderation::ItemAttributes {
namespace {
struct Override {
    std::string class_path;
    std::optional<int> stack;
    std::optional<float> stack_weight;
    std::optional<float> cooldown;
};

std::vector<Override> pending;
std::unordered_map<UClass*, float> cooldowns;
struct InventoryOverride {
    std::optional<int> stack;
    std::optional<float> unit_weight;
};
std::unordered_map<UClass*, InventoryOverride> inventory_overrides;
int next_controller = 0;
bool cooldown_hook_installed = false;
bool weight_hook_installed = false;
constexpr auto timer_name = L"Moderation.ItemAttributes";
constexpr auto cooldown_hook_name = "UPrimalItem.CanUse";
constexpr auto weight_hook_name = "UPrimalItem.GetItemWeight";

// Item instances copy BaseItemWeight/MaxItemQuantity from the class when they are
// created or loaded from the save, which happens before the rules are applied.
// Every server-side weight calculation (players, dinos, boxes) passes through
// GetItemWeight, so the instance is corrected there before the original runs.
void ApplyInstanceOverride(UPrimalItem* item);

bool Hook_ItemCanUse(UPrimalItem* item, bool ignore_cooldown) {
    if (item) {
        const auto rule = cooldowns.find(item->ClassField());
        if (rule != cooldowns.end() && !item->bIsBlueprint().Get()) {
            // Existing instances can retain the value copied before the rule.
            // Leave all other game and mod use checks to the original method.
            item->MinimumUseIntervalField() = rule->second;
        }
    }
    return Moderation_ItemCanUse_original(item, ignore_cooldown);
}

float Hook_ItemGetWeight(UPrimalItem* item, bool just_one_quantity, bool force_not_blueprint_weight) {
    ApplyInstanceOverride(item);
    return Moderation_ItemGetWeight_original(item, just_one_quantity, force_not_blueprint_weight);
}

void ApplyInstanceOverride(UPrimalItem* item) {
    if (!item || inventory_overrides.empty()) return;
    const auto rule = inventory_overrides.find(item->ClassField());
    if (rule == inventory_overrides.end() || item->bIsBlueprint().Get() || item->bIsEngram().Get()) return;
    if (rule->second.stack) item->MaxItemQuantityField() = *rule->second.stack;
    if (rule->second.unit_weight) item->BaseItemWeightField() = *rule->second.unit_weight;
}

std::optional<float> ReadDecimal(const Json& row, const char* key) {
    if (!row.contains(key) || row.at(key).is_null()) return std::nullopt;
    const auto& value = row.at(key);
    if (!value.is_number()) throw std::runtime_error(std::string("Invalid number: ") + key);
    const double number = value.get<double>();
    if (!std::isfinite(number) || number < 0 || number > 1e9)
        throw std::runtime_error(std::string("Number outside bounds: ") + key);
    return static_cast<float>(number);
}

void Apply(const Override& rule, UWorld* world) {
    FString path(rule.class_path.c_str());
    auto* item_class = UVictoryCore::BPLoadClass(&path);
    if (!item_class) {
        // The vanilla catalog passes the asset reference without the generated
        // class suffix; some modded entries need the suffix, so try both forms.
        FString asset_path(rule.class_path.substr(0, rule.class_path.size() - 2).c_str());
        item_class = UVictoryCore::BPLoadClass(&asset_path);
    }
    if (!item_class) throw std::runtime_error("Blueprint class could not be loaded");
    const auto* base_item = UPrimalItem::StaticClass();
    bool is_item = false;
    auto* type = static_cast<UStruct*>(item_class);
    for (int depth = 0; type && depth < 128; ++depth) {
        if (type == base_item) { is_item = true; break; }
        type = type->SuperStructField();
    }
    if (!is_item) throw std::runtime_error("Blueprint class is not derived from UPrimalItem");
    auto* object = item_class->GetDefaultObject(true);
    if (!object || object->ClassField() != item_class)
        throw std::runtime_error("Blueprint default object is missing or has a different class");
    auto* item = static_cast<UPrimalItem*>(object);
    const int previous_stack = item->MaxItemQuantityField();
    if (rule.stack) item->MaxItemQuantityField() = *rule.stack;
    const int effective_stack = item->GetMaxItemQuantity(world);
    if ((rule.stack && effective_stack != *rule.stack) ||
        (rule.stack_weight && effective_stack < 1)) {
        if (rule.stack) item->MaxItemQuantityField() = previous_stack;
        throw std::runtime_error("Effective stack differs from requested stack; check Game.ini and multipliers");
    }
    std::optional<float> unit_weight;
    if (rule.stack_weight) {
        unit_weight = *rule.stack_weight / effective_stack;
        item->BaseItemWeightField() = *unit_weight;
    }
    if (rule.stack || unit_weight)
        inventory_overrides.insert_or_assign(item_class, InventoryOverride{rule.stack, unit_weight});
    if (rule.cooldown) {
        item->MinimumUseIntervalField() = *rule.cooldown;
        cooldowns.insert_or_assign(item_class, *rule.cooldown);
    }
    Log::GetLog()->info("ItemAttributes: class defaults updated for {} (effective stack {})",
                        rule.class_path, effective_stack);
}

void RefreshPlayerInventory(UWorld* world) {
    if (inventory_overrides.empty()) return;
    const auto& controllers = world->PlayerControllerListField();
    if (!controllers.IsValidIndex(next_controller)) next_controller = 0;
    if (!controllers.IsValidIndex(next_controller)) return;
    auto weak = controllers[next_controller++];
    auto* base = weak.Get();
    if (!base || !base->IsA(AShooterPlayerController::GetPrivateStaticClass())) return;
    auto* player = static_cast<AShooterPlayerController*>(base);
    auto* inventory = player->GetPlayerInventoryComponent();
    if (!inventory) return;
    bool changed = false;
    for (auto* item : inventory->InventoryItemsField()) {
        if (!item || !item->IsValidLowLevelFast(false)) continue;
        if (inventory_overrides.count(item->ClassField())) { ApplyInstanceOverride(item); changed = true; }
    }
    if (!changed) return;
    // The carried-weight stat is computed and replicated by the server; refresh it
    // so the player's total weight reflects the corrected unit weights.
    auto* character = static_cast<APrimalCharacter*>(player->GetPlayerCharacter());
    if (!character || character->IsPendingKillPending()) return;
    if (auto* status = character->GetCharacterStatusComponent()) {
        status->UpdateInventoryWeight(character);
        status->UpdateWeightStat(true);
    }
}

void Tick() {
    auto& api = ArkApi::GetApiUtils();
    auto* world = api.GetWorld();
    if (api.GetStatus() != ArkApi::ServerStatus::Ready || !world) return;
    if (pending.empty()) {
        RefreshPlayerInventory(world);
        return;
    }
    auto rule = std::move(pending.back());
    pending.pop_back();
    try {
        Apply(rule, world);
    } catch (const std::exception& error) {
        Log::GetLog()->error("ItemAttributes: {}: {}", rule.class_path, error.what());
    }
}
}

void Init() {
    if (!config.value("EnableItemAttributes", false)) return;
    std::ifstream file(ArkApi::Tools::GetCurrentDir() + "/ArkApi/Plugins/Moderation/item_attributes.json");
    if (!file) throw std::runtime_error("item_attributes.json missing");
    const Json rules = Json::parse(file);
    if (!rules.is_array() || rules.size() > 500) throw std::runtime_error("Invalid item attributes list");
    std::vector<Override> parsed;
    std::unordered_set<std::string> classes;
    for (const auto& entry : rules) {
        Override rule;
        rule.class_path = entry.at("class_path").get<std::string>();
        if (!rule.class_path.starts_with("/Game/") || !rule.class_path.ends_with("_C") ||
            rule.class_path.size() > 1000 || rule.class_path.find_first_of("\r\n\t \"'") != std::string::npos ||
            !classes.insert(rule.class_path).second)
            throw std::runtime_error("Invalid or duplicate item class path");
        if (entry.contains("stack") && !entry.at("stack").is_null()) {
            const auto& value = entry.at("stack");
            if (!value.is_number_integer() || value < 1 || value > 2147483647)
                throw std::runtime_error("Invalid stack");
            rule.stack = value.get<int>();
        }
        rule.stack_weight = ReadDecimal(entry, "stack_weight");
        rule.cooldown = ReadDecimal(entry, "cooldown_seconds");
        if (!rule.stack && !rule.stack_weight && !rule.cooldown)
            throw std::runtime_error("Item rule does not specify any attribute");
        parsed.push_back(std::move(rule));
    }
    if (std::any_of(parsed.begin(), parsed.end(), [](const auto& rule) { return rule.cooldown.has_value(); })) {
        cooldown_hook_installed = ArkApi::GetHooks().SetHook(
            cooldown_hook_name, &Hook_ItemCanUse, &Moderation_ItemCanUse_original);
        if (!cooldown_hook_installed)
            throw std::runtime_error("Could not install item instance cooldown hook");
    }
    if (std::any_of(parsed.begin(), parsed.end(), [](const auto& rule) { return rule.stack || rule.stack_weight; })) {
        weight_hook_installed = ArkApi::GetHooks().SetHook(
            weight_hook_name, &Hook_ItemGetWeight, &Moderation_ItemGetWeight_original);
        if (!weight_hook_installed)
            throw std::runtime_error("Could not install item instance weight hook");
    }
    pending = std::move(parsed);
    ArkApi::GetCommands().AddOnTimerCallback(timer_name, &Tick);
}

void Shutdown() {
    ArkApi::GetCommands().RemoveOnTimerCallback(timer_name);
    pending.clear();
    if (cooldown_hook_installed) {
        ArkApi::GetHooks().DisableHook(cooldown_hook_name, &Hook_ItemCanUse);
        cooldown_hook_installed = false;
    }
    if (weight_hook_installed) {
        ArkApi::GetHooks().DisableHook(weight_hook_name, &Hook_ItemGetWeight);
        weight_hook_installed = false;
    }
    cooldowns.clear();
    inventory_overrides.clear();
    next_controller = 0;
}
}
