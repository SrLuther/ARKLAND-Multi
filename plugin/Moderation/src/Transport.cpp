#include "Moderation.h"
#include "TransportPolicy.h"
#define WIN32_LEAN_AND_MEAN
#include <Windows.h>
#include <winhttp.h>
#include <algorithm>
#include <thread>
#include <mutex>
#include <condition_variable>
#include <deque>
#include <set>
#include <stdexcept>
#include <chrono>
#include <optional>
#include <unordered_map>

namespace Moderation {
namespace {
struct Handle {
    HINTERNET value;
    explicit Handle(HINTERNET v) : value(v) { if (!v) throw std::runtime_error("HTTP indisponivel"); }
    ~Handle() { WinHttpCloseHandle(value); }
};
enum class Request { Collection, Item, Poll, Ack };
struct Job { std::string steam, body; Request kind = Request::Collection; };
struct Result { std::string steam, message; };
using Clock = std::chrono::steady_clock;
struct Online { AShooterPlayerController* player; Clock::time_point since; };
std::unordered_map<std::string, Online> online, polled;
Clock::time_point nextPoll{};
bool pollPending = false;
std::optional<Json> pollResult;
Json receipts = Json::array();
std::mutex mutex;
std::condition_variable cv;
std::deque<Job> jobs;
std::deque<Result> results;
std::set<std::string> pending;
std::thread worker;
bool stopping = false;
std::wstring Wide(const std::string& text) {
    int n = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, text.data(), static_cast<int>(text.size()), nullptr, 0);
    if (!n) throw std::runtime_error("Configuracao UTF-8 invalida");
    std::wstring result(n, 0);
    MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, text.data(), static_cast<int>(text.size()), result.data(), n);
    return result;
}
std::string Post(const Job& job) {
    const auto& body = job.body;
    const char* endpoint = "/collections";
    switch (job.kind) {
        case Request::Collection: break;
        case Request::Item: endpoint = "/item-reports"; break;
        case Request::Poll: endpoint = "/deliveries"; break;
        case Request::Ack: endpoint = "/deliveries/ack"; break;
    }
    const auto url = Wide(config.at("WebUrl").get<std::string>() + "/api/plugin/moderation" + endpoint);
    URL_COMPONENTS parts{}; parts.dwStructSize = sizeof(parts);
    parts.dwHostNameLength = parts.dwUrlPathLength = static_cast<DWORD>(-1);
    if (!WinHttpCrackUrl(url.c_str(), 0, 0, &parts)) throw std::runtime_error("WebUrl invalida");
    const std::wstring host(parts.lpszHostName, parts.dwHostNameLength);
    if (parts.nScheme != INTERNET_SCHEME_HTTPS &&
        !(parts.nScheme == INTERNET_SCHEME_HTTP &&
          IsAllowedInsecureHttpHost(host, config.value("AllowInsecureLocalTest", false))))
        throw std::runtime_error("HTTPS obrigatorio; HTTP permitido apenas em loopback de teste");
    Handle session(WinHttpOpen(L"ARKLAND-Moderation/0.1.0", WINHTTP_ACCESS_TYPE_DEFAULT_PROXY, nullptr, nullptr, 0));
    WinHttpSetTimeouts(session.value, 3000, 3000, 5000, 5000);
    const std::wstring path(parts.lpszUrlPath, parts.dwUrlPathLength);
    Handle connection(WinHttpConnect(session.value, host.c_str(), parts.nPort, 0));
    Handle req(WinHttpOpenRequest(connection.value, L"POST", path.c_str(), nullptr, WINHTTP_NO_REFERER,
        WINHTTP_DEFAULT_ACCEPT_TYPES, parts.nScheme == INTERNET_SCHEME_HTTPS ? WINHTTP_FLAG_SECURE : 0));
    const auto headers = Wide("Content-Type: application/json\r\nX-API-Key: " + config.at("ApiKey").get<std::string>() + "\r\n");
    if (!WinHttpSendRequest(req.value, headers.c_str(), -1L, (void*)body.data(), static_cast<DWORD>(body.size()),
        static_cast<DWORD>(body.size()), 0) || !WinHttpReceiveResponse(req.value, nullptr))
        throw std::runtime_error("Falha de comunicacao. Confira o painel antes de repetir a coleta.");
    DWORD status = 0, size = sizeof(status);
    WinHttpQueryHeaders(req.value, WINHTTP_QUERY_STATUS_CODE | WINHTTP_QUERY_FLAG_NUMBER, nullptr, &status, &size, nullptr);
    std::string response;
    char buffer[4096]; DWORD read = 0;
    while (WinHttpReadData(req.value, buffer, sizeof(buffer), &read) && read) {
        if (response.size() + read > 65536) throw std::runtime_error("Resposta HTTP excedeu o limite");
        response.append(buffer, read);
    }
    const bool delivery = job.kind == Request::Poll || job.kind == Request::Ack;
    if (status != (delivery ? 200 : 201))
        throw std::runtime_error("Backend recusou a operacao (HTTP " + std::to_string(status) + ").");
    const auto result = Json::parse(response);
    if (!result.value("ok", false)) throw std::runtime_error("Backend nao confirmou a coleta");
    if (delivery) return response;
    if (job.kind == Request::Item) return "Seu relatorio foi registrado para verificacao da administracao. Obrigado por contribuir!";
    return "Rascunho criado: " + result.at("id").get<std::string>() + ". Complete a notificacao no painel do site.";
}
}
void StartTransport() {
    stopping = false;
    worker = std::thread([] {
        for (;;) {
            Job job;
            { std::unique_lock<std::mutex> lock(mutex);
              cv.wait(lock, [] { return stopping || !jobs.empty(); });
              if (stopping && jobs.empty()) return;
              job = std::move(jobs.front()); jobs.pop_front(); }
            if (job.kind == Request::Poll || job.kind == Request::Ack) {
                try {
                    const auto response = Post(job);
                    if (job.kind == Request::Poll) {
                        auto notices = Json::parse(response).at("items");
                        std::lock_guard<std::mutex> lock(mutex);
                        pollResult = std::move(notices);
                    }
                } catch (const std::exception& e) {
                    Log::GetLog()->warn("Moderation aviso: {}", e.what());
                    std::lock_guard<std::mutex> lock(mutex);
                    if (job.kind == Request::Poll) pollResult = Json::array();
                    else {
                        try {
                            const auto retry = Json::parse(job.body).at("receipts");
                            if (retry.is_array()) {
                                for (const auto& receipt : retry)
                                    if (std::find(receipts.begin(), receipts.end(), receipt) == receipts.end())
                                        receipts.push_back(receipt);
                            }
                        } catch (...) {
                            Log::GetLog()->error("Moderation could not restore delivery acknowledgements after a network failure");
                        }
                    }
                }
                continue;
            }
            std::string message;
            try { message = Post(job); }
            catch (const std::exception& e) { message = e.what(); }
            { std::lock_guard<std::mutex> lock(mutex); results.push_back({job.steam, message}); }
        }
    });
}
bool Submit(const std::string& steam, const Json& snapshot) {
    std::lock_guard<std::mutex> lock(mutex);
    if (stopping || pending.count(steam) || jobs.size() >= 32) return false;
    pending.insert(steam); jobs.push_back({steam, snapshot.dump()}); cv.notify_one(); return true;
}
bool SubmitItem(const std::string& steam, const Json& snapshot) {
    std::lock_guard<std::mutex> lock(mutex);
    if (stopping || pending.count(steam) || jobs.size() >= 32) return false;
    pending.insert(steam); jobs.push_back({steam, snapshot.dump(), Request::Item}); cv.notify_one(); return true;
}
void HandleNotices() {
    if (!config.value("EnableTribeNotices", false)) return;
    auto& api = ArkApi::GetApiUtils();
    auto* world = api.GetWorld();
    if (!world || api.GetStatus() != ArkApi::ServerStatus::Ready) {
        online.clear();
        return;
    }
    const auto now = Clock::now();
    std::unordered_map<std::string, Online> current;
    for (auto weak : world->PlayerControllerListField()) {
        auto* base = weak.Get();
        if (!base || !base->IsA(AShooterPlayerController::GetPrivateStaticClass())) continue;
        auto* player = static_cast<AShooterPlayerController*>(base);
        const auto steam = api.GetSteamIdFromController(player);
        if (!steam || !player->GetPlayerCharacter()) continue;
        auto sid = std::to_string(steam);
        const auto old = online.find(sid);
        const auto since = old != online.end() && old->second.player == player ? old->second.since : now;
        current.emplace(std::move(sid), Online{player, since});
    }
    online.swap(current);
    std::optional<Json> response;
    {
        std::lock_guard<std::mutex> lock(mutex);
        response.swap(pollResult);
    }
    if (response) {
        Json delivered = Json::array();
        std::unordered_map<std::string, std::string> messages;
        for (const auto& notice : *response) {
            const auto sid = notice.at("steam_id").get<std::string>();
            const auto previous = polled.find(sid), currentPlayer = online.find(sid);
            if (previous == polled.end() || currentPlayer == online.end() ||
                currentPlayer->second.since != previous->second.since) continue;
            auto& message = messages[sid];
            if (message.empty()) message = "Notificacoes da sua tribo:";
            message += "\n- " + notice.at("theme").get<std::string>() + " (" +
                notice.at("map").get<std::string>() + ")";
            if (notice.at("expired").get<bool>()) message += " - prazo vencido";
            else if (notice.at("deadline").is_string())
                message += " - prazo " + notice.at("deadline").get<std::string>() + " (Brasilia)";
            delivered.push_back(notice.at("lease"));
        }
        for (const auto& [sid, message] : messages) {
            const auto text = ArkApi::Tools::Utf8Decode(
                message + "\nVeja os detalhes em arkland.com.br, Notificacoes Publicas de Tribos.");
            api.SendChatMessage(online.at(sid).player, L"Moderation", L"{}", text.c_str());
        }
        std::lock_guard<std::mutex> lock(mutex);
        for (const auto& receipt : delivered) receipts.push_back(receipt);
        pollPending = false;
    }
    if (now < nextPoll) return;
    nextPoll = now + std::chrono::seconds(15);
    std::lock_guard<std::mutex> lock(mutex);
    if (stopping || pollPending) return;
    if (!receipts.empty()) {
        jobs.push_back({{}, Json({{"receipts", receipts}}).dump(), Request::Ack});
        receipts.clear();
    }
    if (!online.empty()) {
        Json players = Json::object();
        polled = online;
        for (const auto& [sid, session] : polled)
            players[sid] = std::chrono::duration_cast<std::chrono::seconds>(now - session.since).count();
        jobs.push_back({{}, Json({{"players", players}}).dump(), Request::Poll});
        pollPending = true;
    }
    cv.notify_one();
}
void DeliverResults() {
    std::deque<Result> ready;
    { std::lock_guard<std::mutex> lock(mutex); ready.swap(results); }
    for (const auto& r : ready) {
        { std::lock_guard<std::mutex> lock(mutex); pending.erase(r.steam); }
        auto* player = ArkApi::GetApiUtils().FindPlayerFromSteamId(std::stoull(r.steam));
        if (player) ArkApi::GetApiUtils().SendChatMessage(player, L"Moderation", "{}", r.message);
        Log::GetLog()->info("Moderation collection result for admin {}: {}", r.steam, r.message);
    }
    try { HandleNotices(); }
    catch (const std::exception& e) {
        pollPending = false;
        Log::GetLog()->warn("Moderation aviso: {}", e.what());
    }
}
void StopTransport() {
    { std::lock_guard<std::mutex> lock(mutex); stopping = true; jobs.clear(); }
    cv.notify_all(); if (worker.joinable()) worker.join();
    pending.clear(); results.clear(); online.clear(); polled.clear();
    pollPending = false; pollResult.reset(); receipts.clear(); nextPoll = {};
}
}
