"""Sincroniza player_entitlements (arkland_shop) ↔ ark_permission.players (MySQL)."""
from __future__ import annotations

import logging
import re
import threading
import time
import unicodedata
import urllib.parse
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

log = logging.getLogger(__name__)

PERM_DB_NAME = "ark_permission"
SHOP_DB_NAME = "arkland_shop"
PAID_LICENSE_GROUPS = frozenset({
    "Delta",
    "Gamma",
    "Beta",
    "Alfa",
    "Omega",
    "Transcendente",
    "Etereo",
    "Universal",
    "Onipotente",
    "Surreal",
    "Imaterial",
    "Exotico",
})
# Espelho da loja: tiers pagos distintos ilimitados no TimedPermissionGroups.
TIMED_LICENSE_GROUPS = PAID_LICENSE_GROUPS | frozenset({"keyvault"})
STAFF_PERM_GROUPS = frozenset({"Moderacao", "Mod", "MOD", "STAFF", "Admins", "Admin"})
_MANAGED_SYNC_GROUPS = TIMED_LICENSE_GROUPS | STAFF_PERM_GROUPS
_STEAM_ID_RE = re.compile(r"^7656119\d{10}$")
_STAFF_ALIASES: dict[str, frozenset[str]] = {
    "Moderacao": frozenset({"Moderacao", "Mod", "MOD"}),
    "Mod": frozenset({"Moderacao", "Mod", "MOD"}),
    "MOD": frozenset({"Moderacao", "Mod", "MOD"}),
    "Admin": frozenset({"Admin", "Admins"}),
    "Admins": frozenset({"Admin", "Admins"}),
}
_RECONCILE_LOCK = threading.Lock()
_EXPIRY_TOLERANCE_SEC = 300
# SKU de catálogo `licenca_*` → PermissionGroup canónico (espelho de
# app._normalize_entitlement_group e ShopEntitlements::NormalizeEntitlementGroup).
_LICENSE_SKU_TO_GROUP: dict[str, str] = {
    "delta": "Delta",
    "gamma": "Gamma",
    "gama": "Gamma",
    "beta": "Beta",
    "alfa": "Alfa",
    "omega": "Omega",
    "transcendente": "Transcendente",
    "etereo": "Etereo",
    "universal": "Universal",
    "onipotente": "Onipotente",
    "surreal": "Surreal",
    "imaterial": "Imaterial",
    "exotico": "Exotico",
    "nuvem": "keyvault",
}


def _fold_group_key(group: str) -> str:
    """lower + sem acentos + espaços/hífens → underscore («Licença Delta» → licenca_delta)."""
    folded = unicodedata.normalize("NFKD", str(group or ""))
    folded = folded.encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[\s\-]+", "_", folded.strip().lower())


def normalize_entitlement_group(group: str) -> str:
    """SKU legado `licenca_delta` / aliases → PermissionGroup canónico (`Delta`).

    group_name cru em player_entitlements NUNCA pode chegar a
    ark_permission.TimedPermissionGroups — o plugin só reconhece o
    PermissionGroup do TimedPointsReward.Groups (senão o bónus fica +0).
    """
    g = str(group or "").strip()
    if not g:
        return ""
    if g in _MANAGED_SYNC_GROUPS or g == "Default":
        return g
    suffix = _fold_group_key(g)
    if suffix.startswith("licenca_"):
        suffix = suffix[len("licenca_"):]
        if suffix.endswith("_renovacao"):
            suffix = suffix[: -len("_renovacao")]
    mapped = _LICENSE_SKU_TO_GROUP.get(suffix)
    return mapped or g


def _is_valid_steam_id(steam_id: str) -> bool:
    return bool(_STEAM_ID_RE.match(str(steam_id or "").strip()))


def _parse_shop_db_url(shop_url: str, perm_db: str = PERM_DB_NAME) -> str:
    raw = (shop_url or "").strip()
    if not raw:
        return ""
    normalized = raw.replace("mysql+pymysql://", "mysql://")
    parsed = urllib.parse.urlparse(normalized)
    if not parsed.hostname or not parsed.username:
        return ""
    user = urllib.parse.quote_plus(urllib.parse.unquote(parsed.username))
    password = urllib.parse.quote_plus(urllib.parse.unquote(parsed.password or ""))
    host = parsed.hostname
    port = parsed.port or 3306
    return f"mysql+pymysql://{user}:{password}@{host}:{port}/{perm_db}?charset=utf8mb4"


def _normalize_shop_db_url(shop_url: str) -> str:
    raw = (shop_url or "").strip()
    if not raw:
        return ""
    if "?" not in raw:
        return raw + "?charset=utf8mb4"
    return raw


# Singleton por URL — evita criar pool novo a cada sync (pressão no MySQL).
_PERM_ENGINE_CACHE: dict[str, Engine] = {}
_SHOP_ENGINE_CACHE: dict[str, Engine] = {}
_ENGINE_CACHE_LOCK = threading.Lock()


def _perm_engine(shop_db_url: str) -> Engine | None:
    url = _parse_shop_db_url(shop_db_url)
    if not url:
        return None
    with _ENGINE_CACHE_LOCK:
        cached = _PERM_ENGINE_CACHE.get(url)
        if cached is not None:
            return cached
        eng = create_engine(
            url,
            future=True,
            pool_pre_ping=True,
            pool_size=1,
            max_overflow=0,
            pool_recycle=1800,
            connect_args={"connect_timeout": 5, "read_timeout": 12, "write_timeout": 12},
        )
        _PERM_ENGINE_CACHE[url] = eng
        return eng


def _shop_engine(shop_db_url: str) -> Engine | None:
    url = _normalize_shop_db_url(shop_db_url)
    if not url or "sqlite" in url.lower():
        return None
    normalized = url.replace("mysql+pymysql://", "mysql://")
    parsed = urllib.parse.urlparse(normalized)
    if not parsed.hostname or not parsed.username:
        return None
    with _ENGINE_CACHE_LOCK:
        cached = _SHOP_ENGINE_CACHE.get(url)
        if cached is not None:
            return cached
        eng = create_engine(
            url,
            future=True,
            pool_pre_ping=True,
            pool_size=1,
            max_overflow=0,
            pool_recycle=1800,
            connect_args={"connect_timeout": 5, "read_timeout": 12, "write_timeout": 12},
        )
        _SHOP_ENGINE_CACHE[url] = eng
        return eng


def _split_csv_groups(raw: str) -> list[str]:
    out: list[str] = []
    for part in str(raw or "").split(","):
        g = part.strip()
        if g and g not in out:
            out.append(g)
    return out


def _format_permission_groups(groups: list[str]) -> str:
    cleaned = [g for g in groups if g]
    if "Default" not in cleaned:
        cleaned.insert(0, "Default")
    return ",".join(cleaned) + "," if cleaned else "Default,"


def _parse_timed_groups(raw: str) -> dict[str, int]:
    out: dict[str, int] = {}
    for part in str(raw or "").split(","):
        part = part.strip()
        if not part:
            continue
        pieces = part.split(";")
        if len(pieces) < 3:
            continue
        try:
            expiry = int(pieces[1])
        except (TypeError, ValueError):
            continue
        group = pieces[2].strip()
        if group:
            out[group] = expiry
    return out


def _format_timed_groups(groups: dict[str, int]) -> str:
    if not groups:
        return ""
    parts = [f"0;{int(exp)};{grp}" for grp, exp in sorted(groups.items(), key=lambda x: x[0].lower())]
    return ",".join(parts) + ","


def _is_permanent_group(group: str, days: int) -> bool:
    g = str(group or "").strip()
    if g in STAFF_PERM_GROUPS:
        return True
    return int(days or 0) <= 0 and g not in TIMED_LICENSE_GROUPS


def _expiry_unix_from_days(days: int) -> int:
    d = max(1, int(days or 1))
    return int(time.time()) + d * 86400


def _expiry_unix_from_dt(value: Any) -> int:
    if value is None:
        return int(time.time()) + 3650 * 86400
    if isinstance(value, datetime):
        dt = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return int(dt.timestamp())
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return int(parsed.timestamp())
    except Exception:
        return int(time.time()) + 30 * 86400


def _staff_equivalent(a: str, b: str) -> bool:
    if a == b:
        return True
    variants = _STAFF_ALIASES.get(a)
    if variants and b in variants:
        return True
    variants = _STAFF_ALIASES.get(b)
    return bool(variants and a in variants)


def _staff_present(group: str, actual_groups: list[str]) -> bool:
    return any(_staff_equivalent(group, g) for g in actual_groups)


def _preserved_manual_groups(existing_perm: list[str]) -> list[str]:
    # SKU legado (`licenca_delta`) não é grupo manual — normaliza e descarta.
    return [
        g for g in existing_perm
        if g != "Default"
        and g not in _MANAGED_SYNC_GROUPS
        and normalize_entitlement_group(g) not in _MANAGED_SYNC_GROUPS
    ]


def _dedupe_groups(groups: list[str]) -> list[str]:
    out: list[str] = []
    for g in groups:
        if g and g not in out:
            out.append(g)
    return out


def _entitlement_row_to_dict(row: Any) -> dict[str, Any]:
    grp = normalize_entitlement_group(
        str(row[1] if len(row) > 1 else row.get("group_name", ""))
    )
    exp_raw = row[2] if len(row) > 2 else row.get("expires")
    permanent = exp_raw is None
    if exp_raw is not None and hasattr(exp_raw, "isoformat"):
        exp_iso = exp_raw.isoformat()
    elif exp_raw is not None:
        exp_iso = str(exp_raw)
    else:
        exp_iso = None
    return {
        "group": grp,
        "group_name": grp,
        "expires_at": exp_iso,
        "expires": exp_raw,
        "permanent": permanent,
    }


def _build_target_from_entitlements(entitlements: list[dict[str, Any]]) -> tuple[list[str], dict[str, int]]:
    perm_groups = ["Default"]
    timed_groups: dict[str, int] = {}

    for ent in entitlements or []:
        group = normalize_entitlement_group(
            str(ent.get("group") or ent.get("group_name") or "")
        )
        if not group or group == "Default":
            continue
        permanent = bool(ent.get("permanent")) or ent.get("expires_at") is None and ent.get("expires") is None
        if group in STAFF_PERM_GROUPS or (permanent and group not in TIMED_LICENSE_GROUPS):
            if group not in perm_groups:
                perm_groups.append(group)
            timed_groups.pop(group, None)
            continue
        expiry_raw = ent.get("expires_at") or ent.get("expires")
        timed_groups[group] = _expiry_unix_from_dt(expiry_raw)

    return perm_groups, timed_groups


def _is_player_perm_irregular(
    entitlements: list[dict[str, Any]],
    perm_groups_raw: str,
    timed_groups_raw: str,
) -> bool:
    expected_perm, expected_timed = _build_target_from_entitlements(entitlements)
    actual_perm = _split_csv_groups(perm_groups_raw)
    actual_timed = _parse_timed_groups(timed_groups_raw)

    for g in expected_perm:
        if g == "Default":
            continue
        if g in STAFF_PERM_GROUPS:
            if not _staff_present(g, actual_perm):
                return True
        elif g not in actual_perm:
            return True

    for g, exp_unix in expected_timed.items():
        if g not in actual_timed:
            return True
        if abs(int(actual_timed[g]) - int(exp_unix)) > _EXPIRY_TOLERANCE_SEC:
            return True

    for g in actual_timed:
        if g in TIMED_LICENSE_GROUPS and g not in expected_timed:
            return True
        # SKU cru (`licenca_delta`) gravado pré-fix: plugin dá +0 — reescrever.
        if g not in TIMED_LICENSE_GROUPS and normalize_entitlement_group(g) in TIMED_LICENSE_GROUPS:
            return True

    for g in actual_perm:
        if g in ("Default",) or g in _MANAGED_SYNC_GROUPS:
            continue
        if normalize_entitlement_group(g) in TIMED_LICENSE_GROUPS:
            return True

    for g in actual_perm:
        if g in STAFF_PERM_GROUPS:
            if not any(
                _staff_equivalent(g, eg)
                for eg in expected_perm
                if eg != "Default"
            ):
                return True

    if entitlements:
        has_managed = any(
            str(e.get("group") or e.get("group_name") or "").strip() in _MANAGED_SYNC_GROUPS
            for e in entitlements
        )
        if has_managed and not actual_timed and all(g in ("Default",) for g in actual_perm):
            if expected_timed or any(g != "Default" for g in expected_perm):
                return True

    return False


def _ensure_player_row(conn: Any, steam_id: str) -> None:
    row = conn.execute(
        text("SELECT Id FROM players WHERE SteamId = :sid LIMIT 1"),
        {"sid": int(steam_id)},
    ).fetchone()
    if row:
        return
    conn.execute(
        text(
            "INSERT INTO players (SteamId, PermissionGroups, TimedPermissionGroups) "
            "VALUES (:sid, 'Default,', '')"
        ),
        {"sid": int(steam_id)},
    )


def _load_player_perm_fields(conn: Any, steam_id: str) -> tuple[str, str]:
    row = conn.execute(
        text(
            "SELECT PermissionGroups, TimedPermissionGroups FROM players "
            "WHERE SteamId = :sid LIMIT 1"
        ),
        {"sid": int(steam_id)},
    ).fetchone()
    if not row:
        return "Default,", ""
    return str(row[0] or "Default,"), str(row[1] or "")


def grant_group_in_permission_db(
    shop_db_url: str,
    steam_id: str,
    group: str,
    *,
    days: int = 30,
) -> dict[str, Any]:
    steam_id = str(steam_id or "").strip()
    group = normalize_entitlement_group(str(group or ""))
    if not _is_valid_steam_id(steam_id):
        return {"ok": False, "error": "SteamID64 inválido"}
    if not group:
        return {"ok": False, "error": "Grupo vazio"}

    engine = _perm_engine(shop_db_url)
    if engine is None:
        return {"ok": False, "error": "URL do banco da loja indisponível"}

    try:
        with engine.begin() as conn:
            _ensure_player_row(conn, steam_id)
            perm_groups_raw, timed_raw = _load_player_perm_fields(conn, steam_id)
            perm_groups = _split_csv_groups(perm_groups_raw)
            timed_groups = _parse_timed_groups(timed_raw)

            # Migra entradas SKU legadas (`licenca_delta`) para o canónico —
            # o plugin ignora-as e o bónus TimedPoints ficaria +0.
            for g in list(timed_groups):
                canon = normalize_entitlement_group(g)
                if canon != g and canon in _MANAGED_SYNC_GROUPS:
                    exp = timed_groups.pop(g)
                    timed_groups[canon] = max(int(timed_groups.get(canon, 0) or 0), int(exp))
            for g in list(perm_groups):
                canon = normalize_entitlement_group(g)
                if canon != g and canon in _MANAGED_SYNC_GROUPS:
                    perm_groups.remove(g)
                    if canon in STAFF_PERM_GROUPS and canon not in perm_groups:
                        perm_groups.append(canon)

            if _is_permanent_group(group, days):
                if group not in perm_groups:
                    perm_groups.append(group)
                timed_groups.pop(group, None)
            else:
                # Renovação: soma dias a partir do maior entre agora e expiry actual
                # (paridade com player_entitlements DATE_ADD(GREATEST(expires, NOW()), …)).
                now_unix = int(time.time())
                existing = int(timed_groups.get(group, 0) or 0)
                base = max(existing, now_unix)
                timed_groups[group] = base + max(1, int(days or 1)) * 86400
                if group in perm_groups and group != "Default":
                    perm_groups.remove(group)

            conn.execute(
                text(
                    "UPDATE players SET PermissionGroups = :pg, TimedPermissionGroups = :tpg "
                    "WHERE SteamId = :sid"
                ),
                {
                    "sid": int(steam_id),
                    "pg": _format_permission_groups(perm_groups),
                    "tpg": _format_timed_groups(timed_groups),
                },
            )
        return {"ok": True, "steam_id": steam_id, "group": group, "days": int(days)}
    except Exception as exc:
        log.warning("grant_group_in_permission_db %s %s: %s", steam_id, group, exc)
        return {"ok": False, "error": str(exc)}


def revoke_group_in_permission_db(
    shop_db_url: str,
    steam_id: str,
    group: str,
) -> dict[str, Any]:
    steam_id = str(steam_id or "").strip()
    group = normalize_entitlement_group(str(group or ""))
    if not _is_valid_steam_id(steam_id):
        return {"ok": False, "error": "SteamID64 inválido"}
    if not group:
        return {"ok": False, "error": "Grupo vazio"}

    engine = _perm_engine(shop_db_url)
    if engine is None:
        return {"ok": False, "error": "URL do banco da loja indisponível"}

    try:
        with engine.begin() as conn:
            row = conn.execute(
                text(
                    "SELECT PermissionGroups, TimedPermissionGroups FROM players "
                    "WHERE SteamId = :sid LIMIT 1"
                ),
                {"sid": int(steam_id)},
            ).fetchone()
            if not row:
                return {"ok": True, "steam_id": steam_id, "group": group, "note": "jogador ausente"}
            perm_groups = _split_csv_groups(str(row[0] or ""))
            timed_groups = _parse_timed_groups(str(row[1] or ""))
            if group in perm_groups and group != "Default":
                perm_groups.remove(group)
            timed_groups.pop(group, None)
            # Alias SKU legado do mesmo grupo (ex.: licenca_delta ao revogar Delta).
            for g in list(perm_groups):
                if g != "Default" and normalize_entitlement_group(g) == group:
                    perm_groups.remove(g)
            for g in list(timed_groups):
                if normalize_entitlement_group(g) == group:
                    timed_groups.pop(g, None)
            for g in list(perm_groups):
                if g in STAFF_PERM_GROUPS and _staff_equivalent(g, group):
                    perm_groups.remove(g)
            for g in list(timed_groups):
                if _staff_equivalent(g, group):
                    timed_groups.pop(g, None)
            conn.execute(
                text(
                    "UPDATE players SET PermissionGroups = :pg, TimedPermissionGroups = :tpg "
                    "WHERE SteamId = :sid"
                ),
                {
                    "sid": int(steam_id),
                    "pg": _format_permission_groups(perm_groups),
                    "tpg": _format_timed_groups(timed_groups),
                },
            )
        return {"ok": True, "steam_id": steam_id, "group": group}
    except Exception as exc:
        log.warning("revoke_group_in_permission_db %s %s: %s", steam_id, group, exc)
        return {"ok": False, "error": str(exc)}


def sync_entitlements_to_permission_db(
    shop_db_url: str,
    steam_id: str,
    entitlements: list[dict[str, Any]],
) -> dict[str, Any]:
    """Espelha entitlements em ark_permission, preservando grupos manuais não gerenciados pela web."""
    steam_id = str(steam_id or "").strip()
    if not _is_valid_steam_id(steam_id):
        return {"ok": False, "error": "SteamID64 inválido"}

    engine = _perm_engine(shop_db_url)
    if engine is None:
        return {"ok": False, "error": "URL do banco da loja indisponível"}

    target_perm, target_timed = _build_target_from_entitlements(entitlements)

    try:
        with engine.begin() as conn:
            _ensure_player_row(conn, steam_id)
            existing_pg, _existing_tpg = _load_player_perm_fields(conn, steam_id)
            preserved = _preserved_manual_groups(_split_csv_groups(existing_pg))
            final_perm = _dedupe_groups(
                ["Default"] + preserved + [g for g in target_perm if g != "Default"]
            )
            conn.execute(
                text(
                    "UPDATE players SET PermissionGroups = :pg, TimedPermissionGroups = :tpg "
                    "WHERE SteamId = :sid"
                ),
                {
                    "sid": int(steam_id),
                    "pg": _format_permission_groups(final_perm),
                    "tpg": _format_timed_groups(target_timed),
                },
            )
        return {
            "ok": True,
            "steam_id": steam_id,
            "permission_groups": final_perm,
            "timed_groups": list(target_timed.keys()),
            "preserved_manual": preserved,
        }
    except Exception as exc:
        log.warning("sync_entitlements_to_permission_db %s: %s", steam_id, exc)
        return {"ok": False, "error": str(exc)}


def _fetch_active_entitlements_by_steam(shop_engine: Engine) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    with shop_engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT steam_id, group_name, expires FROM player_entitlements "
                "WHERE expires IS NULL OR expires > NOW()"
            ),
        ).fetchall()
    for row in rows:
        sid = str(row[0]).strip()
        if not _is_valid_steam_id(sid):
            continue
        out.setdefault(sid, []).append(_entitlement_row_to_dict(row))
    return out


def _fetch_permission_players(perm_engine: Engine) -> dict[str, tuple[str, str]]:
    out: dict[str, tuple[str, str]] = {}
    with perm_engine.connect() as conn:
        rows = conn.execute(
            text("SELECT SteamId, PermissionGroups, TimedPermissionGroups FROM players"),
        ).fetchall()
    for row in rows:
        sid = str(row[0]).strip()
        if not _is_valid_steam_id(sid):
            continue
        out[sid] = (str(row[1] or "Default,"), str(row[2] or ""))
    return out


def read_active_player_license_listing(shop_db_url: str, steam_ids: list[str]) -> dict[str, list[dict[str, Any]]]:
    """Read authoritative permanent/timed Permissions memberships without writing."""
    ids = list(dict.fromkeys(sid for sid in steam_ids if _is_valid_steam_id(sid)))
    if not ids:
        return {}
    engine = _perm_engine(shop_db_url)
    if engine is None:
        raise RuntimeError("Permissions database unavailable")
    parameters = {f"sid{i}": sid for i, sid in enumerate(ids)}
    slots = ",".join(":" + key for key in parameters)
    with engine.connect() as conn:
        rows = conn.execute(text(f"SELECT SteamId,PermissionGroups,TimedPermissionGroups FROM players WHERE SteamId IN ({slots})"), parameters).fetchall()
    now = int(time.time())
    found = {str(row[0]): row for row in rows}
    result = {}
    for steam in ids:
        row = found.get(steam)
        entries = {"default": {"group": "Default", "expires_epoch": None}}
        if row:
            for group in _split_csv_groups(row[1]):
                entries[group.casefold()] = {"group": group, "expires_epoch": None}
            for raw in str(row[2] or "").split(","):
                parts = raw.split(";")
                if len(parts) != 3 or not parts[2].strip():
                    continue
                try:
                    start, expiry = int(parts[0]), int(parts[1])
                except ValueError:
                    continue
                if not start <= now < expiry:
                    continue
                group = parts[2].strip()
                previous = entries.get(group.casefold())
                if previous is None or (previous["expires_epoch"] is not None and expiry > previous["expires_epoch"]):
                    entries[group.casefold()] = {"group": group, "expires_epoch": expiry}
        result[steam] = sorted(entries.values(), key=lambda entry: (0 if entry["group"].casefold() == "staff" else 1 if entry["group"].casefold() == "default" else 2, entry["expires_epoch"] is not None, entry["group"].casefold()))
    return result


def read_active_player_groups(shop_db_url: str, steam_id: str) -> list[str]:
    """Leitura compartilhada; não concede nem sincroniza cargos."""
    if not _is_valid_steam_id(steam_id):
        return ["Default"]
    engine = _perm_engine(shop_db_url)
    if engine is None:
        return ["Default"]
    with engine.connect() as conn:
        row = conn.execute(text("SELECT PermissionGroups,TimedPermissionGroups FROM players WHERE SteamId=:steam"), {"steam": steam_id}).first()
    if not row:
        return ["Default"]
    groups, now = _split_csv_groups(row[0]), int(time.time())
    for value in str(row[1] or "").split(","):
        parts = value.split(";")
        if len(parts) < 3:
            continue
        try:
            start, expiry = int(parts[0]), int(parts[1])
        except ValueError:
            continue
        if start <= now < expiry and parts[2].strip():
            groups.append(parts[2].strip())
    return _dedupe_groups(["Default", *groups])


def _player_has_managed_permission_only(perm_pg: str, perm_tpg: str) -> bool:
    actual_perm = _split_csv_groups(perm_pg)
    actual_timed = _parse_timed_groups(perm_tpg)
    if any(g in TIMED_LICENSE_GROUPS for g in actual_timed):
        return True
    return any(g in STAFF_PERM_GROUPS for g in actual_perm)


def reconcile_entitlements_with_permission_db(
    shop_db_url: str,
    *,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Compara player_entitlements com ark_permission.players e corrige divergências."""
    shop_url = _normalize_shop_db_url(shop_db_url)
    if not shop_url or "sqlite" in shop_url.lower():
        return {"ok": False, "error": "Banco MySQL da loja não configurado"}

    shop_eng = _shop_engine(shop_url)
    perm_eng = _perm_engine(shop_url)
    if shop_eng is None or perm_eng is None:
        return {"ok": False, "error": "URL do banco indisponível"}

    with _RECONCILE_LOCK:
        try:
            ent_by_steam = _fetch_active_entitlements_by_steam(shop_eng)
            perm_by_steam = _fetch_permission_players(perm_eng)

            all_ids: set[str] = set(ent_by_steam) | set(perm_by_steam)
            irregular: list[str] = []
            synced: list[str] = []
            errors: list[dict[str, str]] = []

            for steam_id in sorted(all_ids):
                ents = ent_by_steam.get(steam_id, [])
                perm_row = perm_by_steam.get(steam_id)

                is_irregular = False
                if perm_row is None:
                    is_irregular = bool(ents)
                else:
                    is_irregular = _is_player_perm_irregular(ents, perm_row[0], perm_row[1])
                    if not ents and _player_has_managed_permission_only(perm_row[0], perm_row[1]):
                        is_irregular = True

                if not is_irregular:
                    continue

                irregular.append(steam_id)
                if dry_run:
                    continue

                res = sync_entitlements_to_permission_db(shop_url, steam_id, ents)
                if res.get("ok"):
                    synced.append(steam_id)
                else:
                    errors.append({"steam_id": steam_id, "error": str(res.get("error") or "falha")})

            return {
                "ok": True,
                "dry_run": dry_run,
                "checked": len(all_ids),
                "irregular": len(irregular),
                "synced": len(synced),
                "errors": errors,
                "steam_ids": irregular[:100],
            }
        except Exception as exc:
            log.warning("reconcile_entitlements_with_permission_db: %s", exc)
            return {"ok": False, "error": str(exc)}
