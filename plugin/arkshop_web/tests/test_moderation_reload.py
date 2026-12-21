"""Regression coverage for Moderation reload confirmation in isolated map files."""

import json
from pathlib import Path

import moderation_cooldown
from pytest import MonkeyPatch


def test_reload_reads_static_log_and_waits_for_every_rule(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    """Confirm late per-item callbacks from the ArkApi configured log."""
    game = tmp_path / "ShooterGame"
    win64 = game / "Binaries" / "Win64"
    plugin = win64 / "ArkApi" / "Plugins" / "Moderation"
    plugin.mkdir(parents=True)
    (plugin / "config.json").write_text('{"EnableItemAttributes": true}', encoding="utf-8")
    (plugin / "Moderation.dll").touch()
    classes = [f"/Game/Items/Item{number}.Item{number}_C" for number in (1, 2)]
    (plugin / "item_attributes.json").write_text(
        json.dumps([{"class_path": item, "stack": 20} for item in classes]), encoding="utf-8"
    )
    settings = game / "Saved" / "Config" / "WindowsServer" / "GameUserSettings.ini"
    settings.parent.mkdir(parents=True)
    settings.write_text("ServerAdminPassword=test-only\nRCONPort=32330\n", encoding="utf-8")
    static_log = tmp_path / "server-api.log"
    static_log.write_text("old log line\n", encoding="utf-8")
    (win64 / "config.json").write_text(
        json.dumps({"settings": {"StaticLogPath": str(static_log)}}), encoding="utf-8"
    )
    log_dir = win64 / "logs"
    log_dir.mkdir()
    (log_dir / "ArkApi_123.log").write_text("unrelated log\n", encoding="utf-8")

    elapsed = 0.0
    emitted: set[int] = set()

    def monotonic() -> float:
        return elapsed

    def sleep(seconds: float) -> None:
        nonlocal elapsed
        elapsed += seconds
        for index, due in enumerate((1.0, 16.0)):
            if elapsed >= due and index not in emitted:
                with static_log.open("a", encoding="utf-8") as stream:
                    stream.write(
                        f"ItemAttributes: class defaults updated for {classes[index]} (effective stack 20)\n"
                    )
                emitted.add(index)

    def rcon(_host: str, _port: int, _password: str, command: str) -> str:
        return "Successfully unloaded" if "unload" in command else "Successfully loaded"

    monkeypatch.setattr(moderation_cooldown.time, "monotonic", monotonic)
    monkeypatch.setattr(moderation_cooldown.time, "sleep", sleep)
    monkeypatch.setattr(moderation_cooldown, "rcon_command", rcon)

    moderation_cooldown._reload({"root": str(tmp_path), "port": 32330})
    assert emitted == {0, 1}


def test_active_log_uses_latest_arkapi_log_without_static_path(tmp_path: Path) -> None:
    """Preserve the default ArkApi log lookup when no override is configured."""
    logs = tmp_path / "Binaries" / "Win64" / "logs"
    logs.mkdir(parents=True)
    older = logs / "ArkApi_1.log"
    newer = logs / "ArkApi_2.log"
    older.write_text("first", encoding="utf-8")
    newer.write_text("second", encoding="utf-8")
    assert moderation_cooldown._active_log(tmp_path) == newer


def test_reload_confirmation_survives_a_log_line_written_in_two_parts(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    """A confirmation split across two reads must still be matched (no false 'sem confirmação')."""
    game = tmp_path / "ShooterGame"
    win64 = game / "Binaries" / "Win64"
    plugin = win64 / "ArkApi" / "Plugins" / "Moderation"
    plugin.mkdir(parents=True)
    (plugin / "config.json").write_text('{"EnableItemAttributes": true}', encoding="utf-8")
    (plugin / "Moderation.dll").touch()
    item = "/Game/Items/Item1.Item1_C"
    (plugin / "item_attributes.json").write_text(json.dumps([{"class_path": item, "stack": 20}]), encoding="utf-8")
    settings = game / "Saved" / "Config" / "WindowsServer" / "GameUserSettings.ini"
    settings.parent.mkdir(parents=True)
    settings.write_text("ServerAdminPassword=test-only\nRCONPort=32330\n", encoding="utf-8")
    log = tmp_path / "server-api.log"
    log.write_text("old\n", encoding="utf-8")
    (win64 / "config.json").write_text(json.dumps({"settings": {"StaticLogPath": str(log)}}), encoding="utf-8")
    line = f"ItemAttributes: class defaults updated for {item} (effective stack 20)\n"
    parts = [line[:25], line[25:]]
    elapsed = 0.0

    def sleep(seconds: float) -> None:
        nonlocal elapsed
        elapsed += seconds
        if parts:
            with log.open("a", encoding="utf-8") as stream:
                stream.write(parts.pop(0))

    monkeypatch.setattr(moderation_cooldown.time, "monotonic", lambda: elapsed)
    monkeypatch.setattr(moderation_cooldown.time, "sleep", sleep)
    monkeypatch.setattr(moderation_cooldown, "rcon_command",
                        lambda _h, _p, _pw, command: "Successfully unloaded" if "unload" in command else "Successfully loaded")

    moderation_cooldown._reload({"root": str(tmp_path), "port": 32330})  # must not raise
    assert not parts
