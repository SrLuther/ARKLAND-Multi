"""BetLand automático segue desligado após carregar um settings.json legado/migrado."""
import json

import pytest

import app as _app_module

KEYS = ("lumo_auto_betland_enabled", "lumo_auto_polls_enabled", "lumo_game_auto_betland_enabled",
        "lumo_game_auto_polls_enabled")


@pytest.mark.parametrize("legacy", [{}, {"lumo_assistant_enabled": True, "lumo_game_chat_enabled": True}])
def test_legacy_settings_keep_automatic_betland_disabled(tmp_path, monkeypatch, legacy):
    state = tmp_path / "settings.json"
    state.write_text(json.dumps(legacy), encoding="utf-8")
    monkeypatch.setattr(_app_module, "_STATE_FILE", state)
    loaded = _app_module._load_settings()
    for key in KEYS:
        assert loaded.get(key, False) is False, key
