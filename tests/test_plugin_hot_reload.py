"""Testes da atualização de plugin sem reiniciar (plugins.unload/load via RCON)."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from src.plugin_hot_reload import (
    HOT_RELOAD_BLOCKED,
    HotReloadError,
    hot_reload_plugin,
    hot_reload_block_reason,
)

_WIN64 = Path("ShooterGame") / "Binaries" / "Win64"
_PLUGINS = _WIN64 / "ArkApi" / "Plugins"


class FakeRcon:
    """Simula o ArkApi: registra comandos e escreve no log como o servidor faria."""

    def __init__(self, log: Path, *, unload_ok: bool = True, load_ok: bool | list[bool] = True,
                 reachable: bool = True, load_log: str = "") -> None:
        self.log = log
        self.commands: list[str] = []
        self.unload_ok = unload_ok
        self.load_results = list(load_ok) if isinstance(load_ok, list) else None
        self.load_ok = load_ok
        self.reachable = reachable
        self.load_log = load_log

    def __call__(self, command: str) -> str:
        if not self.reachable:
            raise ConnectionError("RCON indisponível")
        self.commands.append(command)
        if command.startswith("plugins.unload"):
            return "Successfully unloaded plugin" if self.unload_ok else "Plugin is not loaded"
        if command.startswith("plugins.load"):
            ok = self.load_results.pop(0) if self.load_results is not None else self.load_ok
            if ok and self.load_log:
                with self.log.open("a", encoding="utf-8") as stream:
                    stream.write(self.load_log)
            return "Successfully loaded plugin" if ok else "Failed to load plugin"
        return "No Players Connected"


@pytest.fixture
def server(tmp_path: Path) -> dict:
    install = tmp_path / "server"
    plugin = install / _PLUGINS / "Moderation"
    plugin.mkdir(parents=True)
    (plugin / "Moderation.dll").write_bytes(b"old-dll")
    (plugin / "PluginInfo.json").write_text(json.dumps({"VersionLabel": "0.1.1"}), encoding="utf-8")
    (plugin / "config.json").write_text('{"keep": true}', encoding="utf-8")
    logs = install / _WIN64 / "logs"
    logs.mkdir(parents=True)
    log = logs / "ArkApi_1_2026-12-17_10-00.log"
    log.write_text("12/17/26 10:00 [API][info] Loaded all plugins\n", encoding="utf-8")
    source = tmp_path / "bundle"
    source.mkdir()
    (source / "Moderation.dll").write_bytes(b"new-dll")
    info = source / "PluginInfo.json"
    info.write_text(json.dumps({"VersionLabel": "0.1.2"}), encoding="utf-8")
    return {
        "install": install, "plugin": plugin, "log": log,
        "payload": {"Moderation.dll": source / "Moderation.dll"}, "info": info,
        "backups": tmp_path / "backups",
    }


def _run(server: dict, rcon: FakeRcon, **kwargs):
    return hot_reload_plugin(
        str(server["install"]), "Moderation", rcon,
        payload=server["payload"], plugin_info=server["info"],
        backup_root=server["backups"], settle_seconds=0, sleep=lambda _s: None, **kwargs,
    )


def test_swaps_dll_between_unload_and_load_and_keeps_config(server: dict) -> None:
    rcon = FakeRcon(server["log"])
    result = _run(server, rcon)

    assert result.ok and not result.rolled_back
    assert rcon.commands == ["ListPlayers", "plugins.unload Moderation", "plugins.load Moderation"]
    assert (server["plugin"] / "Moderation.dll").read_bytes() == b"new-dll"
    assert json.loads((server["plugin"] / "PluginInfo.json").read_text())["VersionLabel"] == "0.1.2"
    assert (server["plugin"] / "config.json").read_text() == '{"keep": true}'


def test_backup_is_new_timestamped_copy_with_sha256_manifest(server: dict) -> None:
    result = _run(server, FakeRcon(server["log"]))

    backup = Path(result.backup_dir)
    assert backup.parent == server["backups"] and backup.is_dir()
    assert (backup / "Moderation.dll").read_bytes() == b"old-dll"
    manifest = json.loads((backup / "MANIFEST.json").read_text(encoding="utf-8"))
    entry = next(item for item in manifest["files"] if item["name"] == "Moderation.dll")
    assert entry["sha256"] == hashlib.sha256(b"old-dll").hexdigest()
    assert entry["size"] == len(b"old-dll")


def test_load_failure_restores_previous_dll_and_reloads_it(server: dict) -> None:
    rcon = FakeRcon(server["log"], load_ok=[False, True])
    result = _run(server, rcon)

    assert not result.ok and result.rolled_back
    assert (server["plugin"] / "Moderation.dll").read_bytes() == b"old-dll"
    assert json.loads((server["plugin"] / "PluginInfo.json").read_text())["VersionLabel"] == "0.1.1"
    assert rcon.commands.count("plugins.load Moderation") == 2


def test_unload_not_confirmed_changes_nothing(server: dict) -> None:
    rcon = FakeRcon(server["log"], unload_ok=False)
    with pytest.raises(HotReloadError, match="descarga"):
        _run(server, rcon)
    assert (server["plugin"] / "Moderation.dll").read_bytes() == b"old-dll"
    assert "plugins.load Moderation" not in rcon.commands


def test_unreachable_server_is_refused_before_any_change(server: dict) -> None:
    rcon = FakeRcon(server["log"], reachable=False)
    with pytest.raises(HotReloadError, match="RCON"):
        _run(server, rcon)
    assert (server["plugin"] / "Moderation.dll").read_bytes() == b"old-dll"
    assert not server["backups"].exists()


def test_plugin_errors_logged_after_load_are_reported(server: dict) -> None:
    rcon = FakeRcon(server["log"], load_log="12/17/26 10:01 [Moderation][error] ItemAttributes: x: falhou\n"
                                             "12/17/26 10:01 [Other][error] não é deste plugin\n")
    result = _run(server, rcon)

    assert result.ok
    assert result.log_errors == ["12/17/26 10:01 [Moderation][error] ItemAttributes: x: falhou"]


def test_not_installed_plugin_is_refused(server: dict) -> None:
    (server["plugin"] / "Moderation.dll").unlink()
    with pytest.raises(HotReloadError, match="não está instalado"):
        _run(server, FakeRcon(server["log"]))


def test_blocked_and_dependency_plugins_are_refused(server: dict) -> None:
    for name in HOT_RELOAD_BLOCKED:
        assert hot_reload_block_reason(str(server["install"]), name)
    other = server["install"] / _PLUGINS / "ArkPlayer"
    other.mkdir()
    (other / "PluginInfo.json").write_text(json.dumps({"Dependencies": ["Moderation"]}), encoding="utf-8")
    assert "ArkPlayer" in (hot_reload_block_reason(str(server["install"]), "Moderation") or "")
    with pytest.raises(HotReloadError, match="ArkPlayer"):
        _run(server, FakeRcon(server["log"]))


def test_customshop_and_timer_plugins_are_blocked(server: dict) -> None:
    for name in ("CustomShop", "ArkPlayer", "CustomDinoDeliver"):
        assert name in HOT_RELOAD_BLOCKED
        assert hot_reload_block_reason(str(server["install"]), name)


def test_critical_log_after_load_triggers_rollback(server: dict) -> None:
    rcon = FakeRcon(server["log"], load_log="12/17/26 10:01 [Moderation][critical] Moderation init failed\n")
    result = _run(server, rcon)

    assert not result.ok and result.rolled_back
    assert (server["plugin"] / "Moderation.dll").read_bytes() == b"old-dll"
    assert rcon.commands.count("plugins.unload Moderation") == 2
    assert result.log_errors


def test_copy_hash_mismatch_triggers_rollback(server: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    import src.plugin_hot_reload as mod

    real = mod.shutil.copy2

    def corrupt(src, dst, *a, **k):  # copia corrompida do DLL novo
        out = real(src, dst, *a, **k)
        if str(src).endswith("bundle\\Moderation.dll") or "bundle" in str(src):
            Path(dst).write_bytes(b"corrupt")
        return out

    monkeypatch.setattr(mod.shutil, "copy2", corrupt)
    rcon = FakeRcon(server["log"], load_ok=[True])
    result = _run(server, rcon)
    assert not result.ok and result.rolled_back
    assert (server["plugin"] / "Moderation.dll").read_bytes() == b"old-dll"


def test_every_plugin_using_arkapi_timer_is_blocked_from_hot_reload() -> None:
    """Critério do bloqueio (PLG-01/02): o ``API::Timer`` do ArkApi não tem cancelamento.

    Um plugin que agenda callbacks (``DelayExecute``/``RecurringExecute``) deixa ponteiros para o
    próprio código no timer global; descarregar a DLL com o servidor ligado os invalida. Portanto
    todo plugin cujo código-fonte usa ``API::Timer`` precisa constar em ``HOT_RELOAD_BLOCKED``.
    Se um plugin deixar de usar o Timer (ou ganhar cancelamento comprovado), este teste mostra o
    único caso em que o bloqueio pode ser removido.
    """
    plugin_root = Path(__file__).resolve().parent.parent / "plugin"
    users: set[str] = set()
    for source in plugin_root.glob("*/src/**/*"):
        if source.suffix not in {".cpp", ".h"} or not source.is_file():
            continue
        if "Timer::Get()" in source.read_text(encoding="utf-8", errors="replace"):
            users.add(source.relative_to(plugin_root).parts[0])
    assert users, "nenhum plugin com API::Timer encontrado: o teste perdeu o sentido"
    assert users <= set(HOT_RELOAD_BLOCKED), sorted(users - set(HOT_RELOAD_BLOCKED))
