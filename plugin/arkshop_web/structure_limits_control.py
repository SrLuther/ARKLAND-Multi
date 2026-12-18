"""Administrative limits configuration; game activation remains separately verified.

Only registered server paths are used. Configuration storage contains no RCON
credentials, counters, paid entitlements or authority to activate enforcement.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from flask import jsonify, request
from arkparser import Profile, Tribe

_LOCK = threading.RLock()
_DEFAULT_LICENSE = {"price": 0, "duration_days": 30, "enabled": False}


def _saved_membership(root, native_config, steam_id):
    """Read stable ASE profile/tribe bytes on the web worker, never a game callback."""
    section = native_config.get("StructureLimits", {})
    index_path = section.get("OfflineOwnersFile") or str(root / "offline-owners.json")
    if not Path(index_path).is_file():
        return None
    index = _read(index_path, maximum=2 * 1024 * 1024)
    instance = root.parents[5].resolve()
    if str(Path(index.get("canonical_instance_path", "")).resolve()).casefold() != str(instance).casefold():
        raise ValueError("O índice de perfis pertence a outro servidor.")
    folder = str(index.get("saved_directory", ""))
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", folder):
        raise ValueError("Diretório de perfis inválido.")
    saved = instance / "ShooterGame" / "Saved" / folder
    def stable(path):
        before = path.stat()
        if not 0 < before.st_size <= 8 * 1024 * 1024:
            raise ValueError("Perfil ou tribo excede o tamanho permitido.")
        data = path.read_bytes()
        after = path.stat()
        if before.st_size != after.st_size or before.st_mtime_ns != after.st_mtime_ns or data != path.read_bytes():
            raise ValueError("O perfil ou a tribo mudou durante a leitura; consulte novamente.")
        return data, after
    profile_path = saved / (steam_id + ".arkprofile")
    if not profile_path.is_file():
        return None
    profile_data, stamp = stable(profile_path)
    profile = Profile.load(profile_data)
    if profile.is_asa or getattr(profile, "parse_errors", []) or str(profile.unique_id) != steam_id:
        raise ValueError("Não foi possível confirmar a identidade do perfil ASE.")
    tribe_id = int(profile.raw_tribe_id) & 0xFFFFFFFF
    if tribe_id == 0:
        return {"tribe_id": "", "tribe_name": "", "source": "ase_profile", "seen_at": datetime.fromtimestamp(stamp.st_mtime, timezone.utc).isoformat()}
    tribe_path = saved / (str(tribe_id) + ".arktribe")
    if not tribe_path.is_file():
        return None
    tribe_data, tribe_stamp = stable(tribe_path)
    tribe = Tribe.load(tribe_data)
    if tribe.is_asa or getattr(tribe, "parse_errors", []) or int(tribe.tribe_id) & 0xFFFFFFFF != tribe_id or int(profile.player_id) & 0xFFFFFFFF not in {int(member) & 0xFFFFFFFF for member in tribe.member_ids}:
        raise ValueError("Perfil e lista de membros da tribo não conferem; sincronize novamente.")
    # Check both inputs again after parsing; no guessed SteamID-to-tribe links.
    if stable(profile_path)[0] != profile_data or stable(tribe_path)[0] != tribe_data:
        raise ValueError("A filiação de tribo mudou durante a consulta; tente novamente.")
    return {"tribe_id": str(tribe_id), "tribe_name": str(tribe.name), "source": "ase_profile_and_tribe", "seen_at": datetime.fromtimestamp(min(stamp.st_mtime, tribe_stamp.st_mtime), timezone.utc).isoformat()}


def _revision(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                    separators=(",", ":")).encode("utf-8")).hexdigest()


def _read(path, maximum=8 * 1024 * 1024):
    with Path(path).open("rb") as handle:
        raw = handle.read(maximum + 1)
    if len(raw) > maximum:
        raise ValueError("Arquivo de configuração maior que o permitido.")
    return json.loads(raw.decode("utf-8-sig"))


def _atomic(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, pending = tempfile.mkstemp(prefix=path.name + ".", suffix=".pending", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(pending, path)
    finally:
        if os.path.exists(pending):
            os.unlink(pending)


def _integer(value, name, minimum=0, maximum=1_000_000_000):
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
        raise ValueError(f"{name}: informe um inteiro entre {minimum} e {maximum}.")
    return value


def _blueprint(value, *, actor_only=True):
    value = str(value or "").strip().replace("\\", "/")
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        value = value[1:-1].strip()
    for prefix in ("Blueprint'", "BlueprintGeneratedClass'", "Class'"):
        if value.startswith(prefix) and value.endswith("'"):
            value = value[len(prefix):-1]
            break
    if not re.fullmatch(r"/Game/[A-Za-z0-9_./-]+\.[A-Za-z0-9_]+", value, flags=re.I) or ".." in value:
        raise ValueError("Informe o Blueprint Path completo do ator de estrutura, não um GFI ou o item de inventário.")
    if len(value) > 512:
        raise ValueError("Blueprint Path excede 512 caracteres.")
    if actor_only and value.rsplit(".", 1)[-1].lower().startswith("primalitem"):
        raise ValueError("Este blueprint é do item de inventário. Em Estruturas observadas, localize a estrutura construída e clique em Definir LEG para usar o ator confirmado.")
    return value[:-2].lower() if value.lower().endswith("_c") else value.lower()


def validate_configuration(body):
    if not isinstance(body, dict):
        raise ValueError("Configuração inválida.")
    primary = _integer(body.get("LPG"), "LPG", 1)
    percentage = _integer(body.get("ExtraPercentage"), "Percentual extra", 0, 100)
    rows = body.get("SpecificBlueprints", [])
    if not isinstance(rows, list) or len(rows) > 500:
        raise ValueError("Informe até 500 limites específicos.")
    specific, seen = [], set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Limite específico inválido.")
        bp = _blueprint(row.get("Blueprint"))
        if bp in seen:
            raise ValueError("Há dois limites para o mesmo blueprint.")
        seen.add(bp)
        name = str(row.get("Name") or "").strip()
        if len(name) > 120:
            raise ValueError("O nome da estrutura deve ter até 120 caracteres.")
        if any(c in name for c in "\r\n<>"):
            raise ValueError("O nome da estrutura deve ser texto simples em uma única linha.")
        entry = {"Blueprint": bp, "LEG": _integer(row.get("LEG"), "LEG", 1), "Name": name}
        if row.get("LEE") is not None:
            entry["LEE"] = _integer(row["LEE"], "LEE", 0)
        specific.append(entry)
    return {"LPG": primary, "ExtraPercentage": percentage, "SpecificBlueprints": specific}


def register_structure_limits_control(app, *, state_path, load_servers, login_required,
                                      admin_required, actor_getter, limiter=None, rcon_reload=None, membership_lookup=None,
                                      license_store=None, start_license_publisher=False, rcon_teleport_spot=None):
    if "structure_limits_control_get" in app.view_functions:
        return

    def state():
        path = Path(state_path())
        if not path.exists():
            return {"format": 1, "license_policy": dict(_DEFAULT_LICENSE), "servers": {}, "audit": []}
        value = _read(path)
        if not isinstance(value, dict) or value.get("format") != 1 or not isinstance(value.get("servers"), dict):
            raise ValueError("Configuração de limites inválida; o arquivo foi preservado.")
        return value

    def registry():
        result = {}
        for server in load_servers():
            sid = str(server.get("server_id") or "").strip()
            if re.fullmatch(r"[A-Za-z0-9_.-]{1,96}", sid):
                result[sid] = server
        return result

    def plugin_root(server):
        raw = server.get("plugin_config_path") or server.get("customshop_config_path")
        if not raw:
            return None
        custom = Path(str(raw)).resolve()
        if custom.name.lower() != "config.json" or custom.parent.name.lower() != "customshop" or not custom.is_file():
            return None
        root = custom.parent.parent / "StructureLimits"
        return root if (root / "config.json").is_file() else None

    def native(server):
        root = plugin_root(server)
        if not root:
            return None, None, None
        config = _read(root / "config.json")
        section = config.get("StructureLimits", {})
        if not isinstance(section, dict):
            raise ValueError("Configuração nativa de limites inválida.")
        observed = None
        observed_file = root / "observed-inventory.json"
        if observed_file.is_file():
            observed = _read(observed_file)
        return root, config, observed

    def view(server, saved):
        root, config, observed = native(server)
        section = (config or {}).get("StructureLimits", {})
        stored = {k: section.get(k, v) for k, v in {"LPG": 0, "ExtraPercentage": 25, "SpecificBlueprints": []}.items()}
        desired = saved.get("config") if saved else None
        stamp = (observed or {}).get("updated_at_unix")
        fresh = isinstance(stamp, (int, float)) and 0 <= time.time() - stamp <= 90
        healthy = fresh and (observed or {}).get("runtime_healthy") is True and (observed or {}).get("journal_healthy") is True
        effective = (observed or {}).get("configuration") if healthy else None
        target = desired or stored
        return {
            "server_id": str(server["server_id"]), "label": str(server.get("label") or server["server_id"]),
            "plugin_installed": root is not None, "file_config": stored,
            "file_revision": _revision(config or {}),
            "config": desired or stored, "revision": _revision(saved or {}),
            "saved_at": (saved or {}).get("saved_at"), "saved_in_plugin_file": bool((saved or {}).get("saved_in_plugin_file")),
            "reload_available": bool(root and rcon_reload and (observed or {}).get("capabilities", {}).get("configuration_reload")), "run_id": (observed or {}).get("run_id"),
            "teleport_available": bool(healthy and rcon_teleport_spot and (observed or {}).get("capabilities", {}).get("verified_teleport_spot")),
            "effective_config": effective, "applied_confirmed": bool(effective and all(effective.get(k) == target.get(k) for k in ("LPG", "ExtraPercentage")) and _blueprints_equal(effective, target)),
            "runtime": {**{k: (observed or {}).get(k) for k in ("updated_at_unix", "plugin_version", "observed_structures")},
                        "fresh": bool(healthy), "enforcement": (observed or {}).get("enforcement") if healthy else None,
                        "complete_inventory": (observed or {}).get("complete_inventory") if healthy else None,
                        "inventory_certificate_state": (observed or {}).get("inventory_certificate_state") if healthy else None},
        }

    def license_readiness():
        blockers = []
        storage_ready = license_store is not None and license_store.available()
        if not storage_ready:
            blockers.append({"code": "license_storage_unavailable", "message": "Persistência da licença ainda não instalada ou banco indisponível."})
        servers = registry()
        if not servers:
            blockers.append({"code": "no_servers", "message": "Nenhum mapa registrado para receber a licença."})
        for sid, server in servers.items():
            def block(code, message):
                blockers.append({"code": code, "server_id": sid, "server_label": str(server.get("label") or sid), "message": message})
            try:
                root, config, observed = native(server)
                observed = observed or {}
                section = (config or {}).get("StructureLimits", {})
                stamp = observed.get("updated_at_unix", 0)
                healthy = type(stamp) in (int, float) and 0 <= time.time()-stamp <= 90 and observed.get("runtime_healthy") is True and observed.get("journal_healthy") is True
                healthy = bool(root and healthy and str(Path(observed.get("canonical_instance_path", "")).resolve()).casefold() == str(root.parents[5].resolve()).casefold())
                if not root or not healthy:
                    raise ValueError("Dados atuais do plugin indisponíveis.")
                if not observed.get("capabilities", {}).get("persistent_license_sync") or section.get("PersistentLicensesEnabled") is not True:
                    block("persistent_sync_disabled", "Sincronização persistente de licenças ainda não habilitada na DLL.")
                if section.get("LicenseOfflinePolicy") != "confirmed_until_expiry":
                    block("offline_policy_pending", "Política de licença offline ainda não configurada.")
                if Path(str(section.get("PersistentLicensesFile") or "")).resolve() != (root / "licenses.json").resolve():
                    block("license_target_invalid", "O destino de sincronização da licença ainda não corresponde à pasta deste plugin.")
                if storage_ready:
                    wanted = license_store.snapshot(str(root.parents[5]))
                    actual = observed.get("placement", {}).get("persistent_licenses", {})
                    if not actual.get("healthy") or actual.get("revision") != wanted["revision"] or actual.get("digest") != wanted["digest"]:
                        block("license_ack_pending", "Aguardando confirmação das licenças pelo jogo.")
                if observed.get("complete_inventory") is not True or observed.get("inventory_certificate_state") != "certified_current":
                    block("inventory_uncertified", "Inventário desta execução ainda não certificado.")
                if observed.get("enforcement") is not True or not observed.get("capabilities", {}).get("general_enforcement"):
                    block("enforcement_pending", "Fiscalização geral e cobertura dos extras ainda não homologadas neste mapa.")
            except Exception as exc:
                block("map_not_ready", str(exc) if isinstance(exc, ValueError) else "Não foi possível confirmar a integração deste mapa.")
        return blockers

    def publish_licenses():
        if license_store is None or not license_store.available():
            return
        for sid, server in registry().items():
            try:
                root, config, _ = native(server)
                section = (config or {}).get("StructureLimits", {})
                if root is None or section.get("PersistentLicensesEnabled") is not True:
                    continue
                target = Path(str(section.get("PersistentLicensesFile") or ""))
                # The publisher writes only the dedicated file inside this plugin.
                if target.resolve() != (root / "licenses.json").resolve() or section.get("LicenseOfflinePolicy") != "confirmed_until_expiry":
                    raise ValueError("Destino/política de licenças inválido.")
                desired = license_store.snapshot(str(root.parents[5]))
                if not target.exists() or _read(target) != desired:
                    _atomic(target, desired)
            except Exception as exc:
                app.logger.warning("structure_license_publish %s: %s", sid, type(exc).__name__)

    def policy_view(value):
        policy = {**_DEFAULT_LICENSE, **value.get("license_policy", {})}
        issues = license_readiness()
        registered = registry()
        pending_ids = {b["server_id"] for b in issues if b.get("server_id")}
        ready_ids = [sid for sid in registered if sid not in pending_ids]
        # One global entitlement. Deployment lag on another instance must not
        # become a second license or prevent the explicitly authorized launch.
        pending_maps = [b for b in issues if b.get("server_id")]
        blockers = [b for b in issues if not b.get("server_id")]
        if not policy["enabled"] or policy["price"] <= 0:
            blockers.insert(0, {"code": "sale_disabled", "message": "Contratação desabilitada pela administração."})
        return {**policy, "revision": _revision(value.get("license_policy", _DEFAULT_LICENSE)), "actor_steam_id": str(actor_getter() or ""),
                "sale_available": not blockers, "blockers": blockers,
                "scope": "global_all_five_maps", "ready_maps": ready_ids, "deployment_pending": pending_maps,
                "unavailable_reason": " ".join(dict.fromkeys(b["message"] for b in blockers)) if blockers else "Uma única licença de 30 dias, válida nos cinco mapas. O prazo começa na contratação; renovação acumulada. A atualização dos mapas pendentes continua em andamento."}

    def save(value, actor, action):
        value.setdefault("audit", []).append({"at": datetime.now(timezone.utc).isoformat(), "actor": str(actor), "action": action})
        value["audit"] = value["audit"][-200:]
        _atomic(state_path(), value)

    def error(exc):
        app.logger.warning("structure_limits_control: %s", type(exc).__name__)
        return jsonify({"ok": False, "error": str(exc) if isinstance(exc, ValueError) else "Não foi possível carregar ou salvar os limites."}), 400 if isinstance(exc, ValueError) else 503

    @app.get("/api/player/structure-limits")
    @login_required
    def player_structure_limits():
        from structure_limits_player import player_map
        sid = str(actor_getter() or "").strip()
        if not re.fullmatch(r"[0-9]{17}", sid):
            return jsonify({"ok": False, "error": "SteamID da sessão ausente."}), 401
        try:
            value = state()
        except Exception as exc:
            return error(exc)
        maps = []
        activation_maps = []
        for key, server in registry().items():
            try:
                root, config, observed = native(server)
                fallback = value["servers"].get(key, {}).get("config") or (config or {}).get("StructureLimits", {})
                maps.append(player_map(server, fallback, observed, sid,
                                       str(root.parents[5]) if root else None))
                confirmed = (observed or {}).get("placement", {}).get("persistent_licenses", {})
                wanted = license_store.snapshot(str(root.parents[5])) if root and license_store is not None and license_store.available() else None
                stamp = (observed or {}).get("updated_at_unix", 0)
                current = type(stamp) in (int, float) and 0 <= time.time()-stamp <= 90
                linked = bool(root and str(Path((observed or {}).get("canonical_instance_path", "")).resolve()).casefold() == str(root.parents[5].resolve()).casefold())
                applied = bool(wanted and current and linked and confirmed.get("healthy") is True and confirmed.get("revision") == wanted["revision"] and confirmed.get("digest") == wanted["digest"])
                activation_maps.append({"server_id": key, "state": "confirmed" if applied else "pending"})
            except Exception as exc:
                app.logger.warning("structure_limits_player %s: %s", key, type(exc).__name__)
                maps.append(player_map(server, {}, None, sid, None))
                activation_maps.append({"server_id": key, "state": "pending"})
        license = None
        if license_store is not None and license_store.available():
            try:
                license = license_store.get(sid)
                license["activation_maps"] = activation_maps
                license["activation_confirmed"] = bool(activation_maps) and all(m["state"] == "confirmed" for m in activation_maps)
            except Exception:
                app.logger.warning("structure_license_read unavailable")
        response = jsonify({"ok": True, "integration": "native_observation", "maps": maps,
                            "license": license, "events": [], "history_available": False,
                            "limitations": {"license_sync": "persistent" if license is not None else "pending", "history": "pending"}})
        response.headers["Cache-Control"] = "private, no-store"
        return response

    @app.get("/api/player/structure-limits/policy")
    @login_required
    def structure_limits_policy_get():
        try:
            response = jsonify({"ok": True, "license_policy": policy_view(state())})
            response.headers["Cache-Control"] = "private, no-store"
            return response
        except Exception as exc:
            return error(exc)

    @app.post("/api/player/structure-limits/license")
    @login_required
    def structure_limits_license_purchase():
        try:
            body = request.get_json(silent=True)
            if not isinstance(body, dict):
                raise ValueError("Contratação inválida.")
            sid = str(actor_getter() or "")
            result = license_store.receipt(sid, body.get("request_id")) if license_store is not None else None
            # A committed receipt must replay even after availability/price changes
            # or while the new projection is waiting for native confirmation.
            if result is not None:
                return jsonify({"ok": True, **result, "activation": "pending_confirmation",
                                "message": "Contratação já registrada; nenhum novo débito foi feito."})
            with _LOCK:
                policy = policy_view(state())
                if body.get("expected_revision") != policy["revision"]:
                    return jsonify({"ok": False, "error": "O preço ou a disponibilidade mudou. Atualize antes de contratar."}), 409
                if not policy["sale_available"]:
                    return jsonify({"ok": False, "error": policy["unavailable_reason"], "blockers": policy["blockers"]}), 409
                result = license_store.purchase(sid, body.get("request_id"), policy["price"])
            # This is a retryable projection. A failure after commit must never
            # turn a successful purchase into a second debit on retry.
            try:
                publish_licenses()
            except Exception:
                app.logger.warning("structure_license_purchase export pending")
            return jsonify({"ok": True, **result, "activation": "pending_confirmation",
                            "message": "Licença registrada. A ativação está sendo sincronizada com os mapas."})
        except Exception as exc:
            return error(exc)

    @app.post("/api/admin/structure-limits/license/revoke")
    @admin_required
    def structure_limits_license_revoke():
        try:
            body = request.get_json(silent=True)
            if not isinstance(body, dict) or license_store is None:
                raise ValueError("Revogação indisponível.")
            result = license_store.revoke(body.get("steam_id"), body.get("request_id"), actor_steam_id=str(actor_getter() or ""))
            try:
                publish_licenses()
            except Exception:
                app.logger.warning("structure_license_revoke export pending")
            return jsonify({"ok": True, **result, "activation": "pending_confirmation"})
        except Exception as exc:
            return error(exc)

    @app.get("/api/admin/structure-limits/config")
    @admin_required
    def structure_limits_control_get():
        try:
            value = state()
            servers = [view(s, value["servers"].get(sid)) for sid, s in registry().items()]
            response = jsonify({"ok": True, "license_policy": policy_view(value), "servers": servers})
            response.headers["Cache-Control"] = "private, no-store"
            return response
        except Exception as exc:
            return error(exc)

    @app.put("/api/admin/structure-limits/license-policy")
    @admin_required
    def structure_limits_policy_put():
        try:
            body = request.get_json(silent=True)
            if not isinstance(body, dict) or not isinstance(body.get("enabled"), bool):
                raise ValueError("Informe a disponibilidade desejada e o preço da licença.")
            price = _integer(body.get("price"), "Preço em Âmbares", 0, 2_000_000_000)
            if body["enabled"] and not price:
                raise ValueError("Defina um preço positivo antes de habilitar a contratação desejada.")
            with _LOCK:
                value = state()
                if body.get("expected_revision") != policy_view(value)["revision"]:
                    return jsonify({"ok": False, "error": "A configuração foi alterada. Atualize a página antes de salvar."}), 409
                value["license_policy"] = {"price": price, "duration_days": 30, "enabled": body["enabled"]}
                save(value, actor_getter(), "license_policy_saved")
            return jsonify({"ok": True, "license_policy": policy_view(value), "message": "Preço e política salvos. A contratação permanece indisponível até a homologação dos extras."})
        except Exception as exc:
            return error(exc)

    @app.put("/api/admin/structure-limits/config/<server_id>")
    @admin_required
    def structure_limits_config_put(server_id):
        try:
            server = registry().get(server_id)
            if server is None:
                return jsonify({"ok": False, "error": "Servidor não registrado."}), 404
            body = request.get_json(silent=True)
            if not isinstance(body, dict) or not isinstance(body.get("save_plugin_file", False), bool):
                raise ValueError("Pedido de configuração inválido.")
            config = validate_configuration(body.get("config"))
            with _LOCK:
                value = state()
                previous = value["servers"].get(server_id)
                if body.get("expected_revision") != _revision(previous or {}):
                    return jsonify({"ok": False, "error": "Outra alteração foi salva. Atualize antes de continuar."}), 409
                root, native_config, _ = native(server)
                if body.get("save_plugin_file") and not root:
                    raise ValueError("O plugin não está instalado neste servidor; salve somente a configuração preparada.")
                if body.get("save_plugin_file") and body.get("expected_file_revision") != _revision(native_config):
                    return jsonify({"ok": False, "error": "O arquivo do plugin foi alterado. Atualize antes de salvar."}), 409
                backup = None
                if body.get("save_plugin_file"):
                    # Preserve all diagnostic switches and paths; never activate/reload the plugin here.
                    backup = root / ("config.before-web-" + datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f") + ".json")
                    _atomic(backup, native_config)
                    changed = json.loads(json.dumps(native_config))
                    changed["StructureLimits"].update({**config, "SpecificBlueprints": [{k: b[k] for k in ("Blueprint", "LEG", "Name", "LEE") if k in b} for b in config["SpecificBlueprints"]]})
                    if _revision(_read(root / "config.json")) != _revision(native_config):
                        return jsonify({"ok": False, "error": "O arquivo do plugin mudou durante a gravação. Atualize e tente novamente."}), 409
                    _atomic(root / "config.json", changed)
                value["servers"][server_id] = {"config": config, "saved_at": datetime.now(timezone.utc).isoformat(), "saved_by": str(actor_getter()), "saved_in_plugin_file": bool(body.get("save_plugin_file"))}
                try:
                    save(value, actor_getter(), "server_config_saved:" + server_id)
                except Exception:
                    if backup:
                        if _revision(_read(root / "config.json")) == _revision(changed):
                            _atomic(root / "config.json", native_config)
                    raise
            return jsonify({"ok": True, "server": view(server, value["servers"][server_id]), "message": "Configuração salva. A aplicação no jogo exige recarga e nova validação; nenhum bloqueio foi ativado por esta ação."})
        except Exception as exc:
            return error(exc)

    @app.post("/api/admin/structure-limits/reload/<server_id>")
    @admin_required
    def structure_limits_reload_post(server_id):
        try:
            server = registry().get(server_id)
            if server is None or not rcon_reload:
                raise ValueError("Recarga indisponível neste servidor.")
            body = request.get_json(silent=True) or {}
            with _LOCK:
                root, config, observed = native(server)
                if not root or not observed:
                    raise ValueError("Plugin ou inventário indisponível.")
                if body.get("expected_file_revision") != _revision(config) or body.get("expected_run_id") != observed.get("run_id"):
                    return jsonify({"ok": False, "error": "O arquivo ou a execução mudou. Atualize os dados antes de recarregar."}), 409
                pending = state()["servers"].get(server_id, {})
                if pending.get("config"):
                    # Names are web metadata, not part of the native configuration.
                    desired = pending["config"]
                    native_section = config.get("StructureLimits", {})
                    if any(desired.get(k) != native_section.get(k) for k in ("LPG", "ExtraPercentage")) or not _blueprints_equal(desired, native_section):
                        raise ValueError("Salve também no arquivo do plugin antes de aplicar a configuração preparada.")
                save(state(), actor_getter(), "plugin_reload_requested:" + server_id)
                result = rcon_reload(server, observed)
                if result.get("state") != "applied":
                    raise ValueError(result.get("error") or "A configuração não foi aplicada.")
                save(state(), actor_getter(), "plugin_reload_confirmed:" + server_id)
            return jsonify({"ok": True, "message": "Configuração recarregada via StructureLimits.Reload, sem descarregar o plugin ou desconectar jogadores. Inventário e certificado preservados; eventual piloto temporário foi encerrado.", "runtime": result})
        except Exception as exc:
            return error(exc)

    @app.post("/api/admin/structure-limits/teleport-spot/<server_id>/<structure_id>")
    @admin_required
    def structure_limits_teleport_spot(server_id, structure_id):
        try:
            if not re.fullmatch(r"[1-9][0-9]{0,19}", structure_id):
                raise ValueError("Identificador de estrutura inválido.")
            steam_id = str(actor_getter() or "")
            if not re.fullmatch(r"[0-9]{17}", steam_id):
                raise ValueError("Entre com a sua conta Steam para verificar o destino.")
            server = registry().get(server_id)
            if server is None:
                return jsonify({"ok": False, "error": "Servidor não registrado."}), 404
            root, config, observed = native(server)
            stamp = (observed or {}).get("updated_at_unix", 0)
            if not (rcon_teleport_spot and isinstance(stamp, (int, float)) and 0 <= time.time() - stamp <= 90
                    and observed.get("runtime_healthy") is True and observed.get("journal_healthy") is True
                    and observed.get("capabilities", {}).get("verified_teleport_spot") is True):
                raise ValueError("Este mapa ainda não dispõe da verificação de destino livre. A posição bruta não será copiada.")
            row = next((r for r in observed.get("structures", []) if str(r.get("structure_id")) == structure_id), None)
            if row is None:
                raise ValueError("Estrutura não encontrada; atualize a consulta.")
            result = rcon_teleport_spot(server, observed, steam_id, structure_id)
            if result.get("verified") is not True:
                raise ValueError(result.get("error") or "Não foi possível confirmar um destino livre.")
            checked = result.get("checked_at_unix")
            if (result.get("run_id") != observed.get("run_id") or result.get("canonical_instance_path") != observed.get("canonical_instance_path")
                    or result.get("steam_id") != steam_id or result.get("structure_id") != structure_id
                    or result.get("checks") != "character_collision_and_supported_floor_v1"
                    or not isinstance(checked, (int, float)) or not 0 <= time.time() - checked <= 10):
                raise ValueError("A confirmação do destino expirou ou pertence a outra consulta.")
            point = result.get("position")
            origin = row.get("position")
            if not isinstance(point, dict) or not isinstance(origin, dict):
                raise ValueError("Coordenadas verificadas indisponíveis.")
            for key in ("x", "y", "z"):
                for value in (point.get(key), origin.get(key)):
                    if isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value):
                        raise ValueError("Coordenadas verificadas inválidas.")
            if math.hypot(point["x"] - origin["x"], point["y"] - origin["y"]) > 550 or abs(point["z"] - origin["z"]) > 500:
                raise ValueError("O destino não está próximo da estrutura consultada.")
            response = jsonify({"ok": True, "verified": True, "position": point, "checked_at_unix": checked,
                            "valid_for_seconds": 10, "run_id": result["run_id"], "structure_id": structure_id,
                            "message": "Piso e espaço do personagem verificados agora. Use imediatamente, a pé, neste mapa; o local pode mudar."})
            response.headers["Cache-Control"] = "private, no-store"
            return response
        except Exception as exc:
            return error(exc)

    @app.get("/api/admin/structure-limits/structures")
    @admin_required
    def structure_limits_structures_get():
        try:
            server = registry().get(str(request.args.get("server_id") or ""))
            if server is None:
                return jsonify({"ok": False, "error": "Selecione um servidor registrado."}), 404
            root, native_config, observed = native(server)
            if observed is None:
                return jsonify({"ok": True, "available": False, "items": [], "total": 0})
            query = str(request.args.get("q") or "").strip().casefold()[:200]
            sid = str(request.args.get("steam_id") or "").strip()
            if sid and not re.fullmatch(r"[0-9]{17}", sid):
                raise ValueError("Informe um SteamID64 com 17 dígitos.")
            offset = max(0, min(1_000_000, int(request.args.get("offset", 0))))
            membership = None
            if sid:
                stamp = observed.get("updated_at_unix", 0)
                if isinstance(stamp, (int, float)) and 0 <= time.time() - stamp <= 90:
                    membership = next((m for m in observed.get("player_memberships", []) if m.get("steam_id") == sid), None)
                if membership is None:
                    membership = _saved_membership(root, native_config, sid)
                if membership is None and membership_lookup:
                    membership = membership_lookup(server, sid)
            tribe = str((membership or {}).get("tribe_id") or "")
            names = observed.get("tribes", {})
            rows = []
            for original in observed.get("structures", []):
                if not isinstance(original, dict):
                    continue
                row = {**original, "tribe_name": names.get(str(original.get("tribe_id")), {}).get("tribe_name", "")}
                if tribe and str(row.get("tribe_id")) == tribe and membership.get("tribe_name"):
                    row["tribe_name"] = membership["tribe_name"]
                matches_owner = not sid or (str(row.get("tribe_id")) == tribe if tribe else str(row.get("steam_id") or "") == sid)
                searchable = " ".join(str(row.get(k) or "") for k in ("blueprint", "actor_name", "tribe_id", "tribe_name")).casefold()
                if matches_owner and (not query or query in searchable):
                    rows.append(row)
            fields = ("structure_id", "blueprint", "actor_name", "steam_id", "tribe_id", "tribe_name", "player_data_id", "owner_source", "position", "xyz", "latitude", "longitude", "coordinates_available")
            return jsonify({"ok": True, "available": True, "total": len(rows), "offset": offset,
                            "items": [{k: r.get(k) for k in fields} for r in rows[offset:offset + 100]],
                            "updated_at_unix": observed.get("updated_at_unix"), "complete_inventory": bool(observed.get("complete_inventory")),
                            "server_total": len(observed.get("structures", [])),
                            "tribal_without_individual": sum(bool(r.get("tribe_id")) and not r.get("steam_id") for r in observed.get("structures", [])),
                            "membership": membership,
                            "scope_note": ("Exibindo as estruturas da tribo vinculada ao SteamID, sem atribuir autoria individual." if tribe else "Nenhum vínculo de tribo foi localizado para este SteamID; exibindo somente vínculos individuais registrados." if sid and membership is None else "Estruturas observadas no servidor selecionado.")})
        except Exception as exc:
            return error(exc)

    if limiter is not None:
        for endpoint in ("player_structure_limits", "structure_limits_policy_get", "structure_limits_control_get", "structure_limits_structures_get"):
            app.view_functions[endpoint] = limiter.limit("30 per minute")(app.view_functions[endpoint])
        app.view_functions["structure_limits_teleport_spot"] = limiter.limit("10 per minute")(app.view_functions["structure_limits_teleport_spot"])
        for endpoint in ("structure_limits_policy_put", "structure_limits_config_put", "structure_limits_reload_post", "structure_limits_license_purchase", "structure_limits_license_revoke"):
            app.view_functions[endpoint] = limiter.limit("20 per hour")(app.view_functions[endpoint])

    app.extensions["structure_limits_license_publisher"] = publish_licenses
    if start_license_publisher and license_store is not None:
        def publisher_loop():
            while True:
                try:
                    publish_licenses()
                except Exception:
                    app.logger.warning("structure_license_publisher unavailable")
                time.sleep(5)
        threading.Thread(target=publisher_loop, name="structure-license-publisher", daemon=True).start()


def _blueprints_equal(left, right):
    def pairs(config):
        return sorted((_blueprint(row.get("Blueprint"), actor_only=False), int(row.get("LEG", 0)), str(row.get("Name") or ""), row.get("LEE")) for row in config.get("SpecificBlueprints", []))
    return pairs(left) == pairs(right)
