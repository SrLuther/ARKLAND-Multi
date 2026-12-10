#pragma once
#include <API/ARK/Ark.h>
#include <json.hpp>
#include <string>
namespace Moderation {
using Json = nlohmann::json;
extern Json config;
Json Collect(AShooterPlayerController* player);
void StartTransport();
void StopTransport();
bool Submit(const std::string& steam, const Json& snapshot);
bool SubmitItem(const std::string& steam, const Json& snapshot);
void DeliverResults();
namespace ItemManager { void Init(); void Shutdown(); }
namespace ItemAttributes { void Init(); void Shutdown(); }
}
