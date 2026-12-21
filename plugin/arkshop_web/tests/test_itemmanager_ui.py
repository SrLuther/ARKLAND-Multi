"""ItemManager: contrato da UI (rota/JS/versão do script) e remoção de regras (WEB-12/13)."""
import re
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "static"


def _text(name: str) -> str:
    return (STATIC / name).read_text(encoding="utf-8")


def test_index_loads_moderation_js_with_a_bumped_cache_version():
    match = re.search(r'/moderation\.js\?v=(\d+)', _text("index.html"))
    assert match and int(match.group(1)) >= 8  # 7 era a versão sem remoção de regras


def test_moderation_js_exposes_rule_removal_without_mandatory_cooldown():
    script = _text("moderation.js")
    assert "operate('delete'" in script
    assert "Remover selecionados deste mapa" in script
    assert "Remover selecionados de todos os mapas" in script
    # A remoção usa a rota de ações existente; nenhuma rota nova no cliente.
    assert "${mapsApi}/${action}" in script


def test_unknown_item_map_action_is_still_rejected(tmp_path, monkeypatch):
    from flask import Flask
    from moderation_routes import register_moderation_routes

    admin = "76561198000000001"
    app = Flask(__name__)
    register_moderation_routes(
        app, db_ready=lambda: True, session_factory=lambda: None,
        admin_required=lambda fn: fn, api_key_required=lambda: (lambda fn: fn),
        steam_id_from_session=lambda: admin, is_admin_steamid=lambda sid: sid == admin,
        load_servers=lambda: [],
    )
    client = app.test_client()
    headers = {"Origin": "https://arkland.com.br"}
    assert client.post("/api/admin/moderation/item-maps/format-disk", json={}, headers=headers).status_code == 404
    assert client.post("/api/admin/moderation/item-maps/delete", json={"items": ["/Game/A.A_C"], "targets": ["x"]}).status_code == 403
