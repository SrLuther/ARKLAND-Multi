"""Map-local ItemManager rules and explicit Moderation reloads."""
import json
import logging
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from rcon_bridge import rcon_command

FIELDS = ("stack", "stack_weight", "cooldown_seconds")
_LOCK = threading.Lock()
_CLASS = re.compile(r"/Game/[A-Za-z0-9_/]+\.[A-Za-z0-9_]+_C", re.ASCII)
_LOG = logging.getLogger(__name__)
_SERVER_CATALOG = None


def configure_server_catalog(loader):
    global _SERVER_CATALOG
    _SERVER_CATALOG = loader


def _configured_maps():
    if not callable(_SERVER_CATALOG):
        return {}
    result = {}
    try:
        servers = _SERVER_CATALOG() or []
    except Exception:
        _LOG.exception("ItemManager: não foi possível carregar o catálogo de servidores")
        return result
    for server in servers:
        if not isinstance(server, dict):
            continue
        server_id = str(server.get("server_id") or "").strip()
        if not server_id:
            continue
        name = str(server.get("label") or server.get("server_name") or server.get("map_name") or server_id).strip()
        root = (
            server.get("root")
            or server.get("game_root")
            or server.get("shooter_game_root")
            or server.get("install_dir")
        )
        plugin_path = server.get("plugin_config_path") or server.get("moderation_config_path")
        if not root and isinstance(plugin_path, str):
            normalized = plugin_path.replace("\\", "/")
            marker_index = normalized.casefold().find("/shootergame/")
            if marker_index >= 0:
                root = normalized[:marker_index]
        port = server.get("rcon_port") or server.get("RCONPort")
        try:
            port = int(port) if port is not None else None
        except (TypeError, ValueError):
            port = None
        result[server_id] = {"name": name, "root": root, "port": port}
    return result


def _map_root(server):
    root = str(server.get("root") or "").strip().replace("\\", "/").rstrip("/")
    return root.casefold() if root else ""


def _same_map(left, right):
    left_root, right_root = _map_root(left), _map_root(right)
    if left_root and right_root:
        if left_root != right_root:
            return False
        left_port, right_port = left.get("port"), right.get("port")
        return left_port is None or right_port is None or left_port == right_port
    left_name = " ".join(str(left.get("name") or "").split()).casefold()
    right_name = " ".join(str(right.get("name") or "").split()).casefold()
    return bool(left_name and left_name == right_name)


def _merge_map(primary, fallback):
    merged = dict(primary)
    merged.update({key: value for key, value in fallback.items() if value not in (None, "")})
    return merged


def maps():
    raw = os.environ.get("MODERATION_ITEM_MAPS")
    configured = json.loads(raw) if raw else {}
    if not isinstance(configured, dict):
        raise ValueError("Catálogo de mapas do ItemManager inválido")
    catalog = _configured_maps()
    result = {server_id: dict(value) for server_id, value in catalog.items()}
    for server_id, value in configured.items():
        if not isinstance(value, dict):
            continue
        match = next(
            (key for key, server in result.items()
             if key == server_id or _same_map(server, value)),
            None,
        )
        if match is None:
            result[server_id] = dict(value)
        else:
            merged = _merge_map(result[match], value)
            result[match] = merged
            result[server_id] = merged
    return result


def public_maps():
    groups = []
    for server_id, value in maps().items():
        group = next((item for item in groups if _same_map(item["server"], value)), None)
        if group is None:
            groups.append({
                "id": server_id,
                "name": value["name"],
                "aliases": [server_id],
                "server": value,
            })
        elif server_id not in group["aliases"]:
            group["aliases"].append(server_id)
    return [
        {"id": group["id"], "name": group["name"], "aliases": group["aliases"]}
        for group in groups
    ]


def _map(server_id):
    if not isinstance(server_id, str) or server_id not in maps():
        raise ValueError("Mapa não habilitado no ItemManager")
    return maps()[server_id]


def _game(server):
    return Path(server["root"]) / "ShooterGame"


def _plugin(server):
    return _game(server) / "Binaries/Win64/ArkApi/Plugins/Moderation"


def _path(server):
    folder = _plugin(server)
    config = json.loads((folder / "config.json").read_text(encoding="utf-8-sig"))
    if config.get("EnableItemAttributes") is not True:
        raise ValueError("Ajustes individuais de item desativados neste mapa (EnableItemAttributes=false)")
    if not (folder / "Moderation.dll").is_file():
        raise ValueError("Moderation.dll não instalada neste mapa")
    return folder / "item_attributes.json"


def _rules(path):
    if not path.exists():
        return {}
    rows = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(rows, list):
        raise ValueError("Arquivo de regras inválido")
    result = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("class_path"), str):
            raise ValueError("Regra de item inválida")
        key = row["class_path"].casefold()
        if key in result:
            raise ValueError("Arquivo contém classes duplicadas")
        result[key] = row
    return result


def _save(path, rules):
    if len(rules) > 500:
        raise ValueError("Limite de 500 regras por mapa")
    tmp = path.with_suffix(".web.tmp")
    tmp.write_text(json.dumps(list(rules.values()), indent=2, allow_nan=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def rules_for(server_id):
    with _LOCK:
        return list(_rules(_path(_map(server_id))).values())


def _map_for_report(snapshot):
    configured = maps()
    server_id = snapshot.get("server_id")
    if isinstance(server_id, str) and server_id in configured:
        return configured[server_id]

    name = " ".join(str(snapshot.get("server_name") or "").split()).casefold()
    matches = [
        server for server in configured.values()
        if name and " ".join(str(server.get("name") or "").split()).casefold() == name
    ]
    if matches and all(_same_map(matches[0], candidate) for candidate in matches[1:]):
        return matches[0]
    raise ValueError("Mapa do relatório não está habilitado no ItemManager")


def save_report(snapshot, adjustment):
    """Replace the map rule with the draft; blank (None) fields are dropped, i.e. "not altered"."""
    server = _map_for_report(snapshot)
    item_class = snapshot["class_path"]
    if len(item_class) > 1000 or not _CLASS.fullmatch(item_class):
        raise ValueError("Classe de item inválida")
    changes = {key: adjustment[key] for key in FIELDS if adjustment.get(key) is not None}
    if not changes:
        raise ValueError("Preencha pelo menos um ajuste")
    with _LOCK:
        path = _path(server)
        rules = _rules(path)
        rules[item_class.casefold()] = {"class_path": item_class, **changes}
        _save(path, rules)


def save_report_all_maps(snapshot, adjustment):
    """Apply one adjustment to every configured map (they share the same mods). Returns per-map results."""
    item_class = snapshot["class_path"]
    if len(item_class) > 1000 or not _CLASS.fullmatch(item_class):
        raise ValueError("Classe de item inválida")
    changes = {key: adjustment[key] for key in FIELDS if adjustment.get(key) is not None}
    if not changes:
        raise ValueError("Preencha pelo menos um ajuste")
    destinations = [(entry["id"], _map(entry["id"])) for entry in public_maps()]
    if not destinations:
        raise ValueError("Nenhum mapa habilitado no ItemManager")

    def write(server):
        path = _path(server)
        rules = _rules(path)
        rules[item_class.casefold()] = {"class_path": item_class, **changes}
        _save(path, rules)

    with _LOCK:
        return _per_map(destinations, write)


def _selection(values, label, maximum):
    if (not isinstance(values, list) or not 1 <= len(values) <= maximum or
            any(not isinstance(value, str) or not value for value in values) or
            len(set(values)) != len(values)):
        raise ValueError(f"Seleção inválida: {label}")
    return values


def _per_map(destinations, action):
    results = []
    for server_id, server in destinations:
        try:
            outcome = action(server)
            results.append({"id": server_id, "ok": True, **(outcome if isinstance(outcome, dict) else {})})
        except ValueError as exc:
            results.append({"id": server_id, "ok": False, "error": str(exc)})
        except (OSError, RuntimeError):
            _LOG.exception("ItemManager: operação falhou no mapa %s", server_id)
            results.append({"id": server_id, "ok": False, "error": "Falha de acesso ou comunicação com o mapa"})
    return results


def delete_rules(classes, targets):
    """Remove the selected item rules from every target map (idempotent). Reload the maps to apply."""
    selected = _selection(classes, "itens", 500)
    destinations = [(key, _map(key)) for key in _selection(targets, "mapas", 50)]
    keys = {item.casefold() for item in selected}

    def remove(server):
        path = _path(server)
        rules = _rules(path)
        removed = sum(1 for key in keys if rules.pop(key, None) is not None)
        if removed:
            _save(path, rules)
        return {"removed": removed}

    with _LOCK:
        return _per_map(destinations, remove)


def synchronize(source, classes, targets):
    origin = _map(source)
    selected = _selection(classes, "itens", 500)
    destinations = [(key, _map(key)) for key in _selection(targets, "mapas", 50)]
    if source in targets:
        raise ValueError("O mapa de origem não pode ser um destino")
    with _LOCK:
        rules = _rules(_path(origin))
        if any(key.casefold() not in rules for key in selected):
            raise ValueError("Um item selecionado não está mais no mapa de origem")
        copied = {key.casefold(): rules[key.casefold()] for key in selected}

        def copy(server):
            path = _path(server)
            _save(path, {**_rules(path), **copied})

        return _per_map(destinations, copy)


def reload_maps(targets):
    destinations = [(key, _map(key)) for key in _selection(targets, "mapas", 50)]
    with _LOCK:
        with ThreadPoolExecutor(max_workers=5) as pool:
            return [result for batch in pool.map(lambda entry: _per_map([entry], _reload), destinations)
                    for result in batch]


def _active_log(game: Path) -> Path:
    """Locate the file used by the ArkApi logger for this server."""
    win64 = game / "Binaries/Win64"
    api_config = win64 / "config.json"
    if api_config.is_file():
        settings = json.loads(api_config.read_text(encoding="utf-8-sig")).get("settings", {})
        static_path = settings.get("StaticLogPath", "") if isinstance(settings, dict) else ""
        if isinstance(static_path, str) and static_path.strip():
            log = Path(static_path.strip())
            return log if log.is_absolute() else win64 / log
    logs = list((win64 / "logs").glob("ArkApi_*.log"))
    if not logs:
        raise ValueError("Log do Moderation indisponível")
    return max(logs, key=lambda entry: entry.stat().st_mtime_ns)


def _reload(server):
    path = _path(server)
    rules = _rules(path)
    if not path.exists():
        _save(path, rules)
    game = _game(server)
    settings = (game / "Saved/Config/WindowsServer/GameUserSettings.ini").read_text(encoding="utf-8-sig")
    password = re.search(r"(?mi)^ServerAdminPassword=([^\r\n]+)", settings)
    port = re.search(r"(?mi)^RCONPort=(\d+)", settings)
    if not password or not port or int(port[1]) != server["port"]:
        raise ValueError("RCON não configurado para este mapa")

    def command(value):
        return rcon_command("127.0.0.1", server["port"], password[1].strip(), value)

    log = _active_log(game)
    if not log.is_file():
        raise ValueError("Log do Moderation indisponível")
    offset = log.stat().st_size
    if "Successfully unloaded" not in command("plugins.unload Moderation"):
        raise ValueError("O servidor não confirmou a descarga do Moderation")
    try:
        if "Successfully loaded" not in command("plugins.load Moderation"):
            raise ValueError("O servidor não confirmou a carga do Moderation")
    except (OSError, RuntimeError, ValueError):
        command("plugins.load Moderation")
        raise
    pending = {f"ItemAttributes: class defaults updated for {row['class_path']} ("
               for row in rules.values()}
    # ItemAttributes applies one queued rule per game timer callback.
    deadline = time.monotonic() + 15 + 2 * len(pending)
    with log.open("rb") as stream:
        stream.seek(offset)
        received = b""
        while time.monotonic() < deadline:
            # Acumula: uma linha de confirmação gravada em duas partes não pode se perder.
            received += stream.read()
            latest = received.decode("utf-8", errors="replace")
            if "ItemAttributes disabled:" in latest or re.search(r"ItemAttributes: /Game/[^\s]+:", latest):
                raise ValueError("Plugin recarregado, mas rejeitou uma regra; confira o log do mapa")
            pending = {marker for marker in pending if marker not in latest}
            if not pending:
                return
            time.sleep(0.25)
    raise ValueError(f"Plugin recarregado; {len(pending)} regra(s) ainda sem confirmação no log")
