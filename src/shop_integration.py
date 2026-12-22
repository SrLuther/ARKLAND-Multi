# flake8: noqa
# ruff: noqa
"""Integração loja central ↔ apps cliente ↔ plugins CustomShop (multi-servidor / LAN)."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import socket
import subprocess
import sys
import urllib.error
import urllib.request
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, TYPE_CHECKING
from urllib.parse import urlparse

if TYPE_CHECKING:
    from .asm_engine.asm_config_manager import AsmConfigManager
    from .config_manager import ConfigManager, ShopGlobalConfig
    from .server_config import ServerConfig

from .plugin_versions import bundled_plugin_info_path
from .diagnostics.events import CAT_PLUGINS, CAT_WEBSTORE, diag_call

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
# Dev: preferir catalogo.json; manter compatibilidade com catalog.json legado e config monolítico antigo.
_DEFAULT_CATALOG = _PROJECT_ROOT / "plugin" / "CustomShop" / "catalog.json"
_DEFAULT_CATALOG_CANON = _PROJECT_ROOT / "plugin" / "CustomShop" / "catalogo.json"
_DEFAULT_CATALOG_LEGACY = _PROJECT_ROOT / "plugin" / "CustomShop" / "configs" / "config.json"
_PLUGIN_INFO = _PROJECT_ROOT / "plugin" / "CustomShop" / "configs" / "PluginInfo.json"
_PERM_CONFIG_TEMPLATE = _PROJECT_ROOT / "plugin" / "Permissions" / "configs" / "config.json"
_PERM_DB_NAME = "ark_permission"
_PERM_PASSWORD_PLACEHOLDER = "SUA_SENHA_AQUI"
_DEV_BIN_DIR = _PROJECT_ROOT / "plugin" / "CustomShop" / "bin"
_DEV_DINO_BIN_DIR = _PROJECT_ROOT / "plugin" / "CustomDinoDeliver" / "bin"
_PLUGIN_INFO_DINO = _PROJECT_ROOT / "plugin" / "CustomDinoDeliver" / "configs" / "PluginInfo.json"
_DEFAULT_DINO_CONFIG = _PROJECT_ROOT / "plugin" / "CustomDinoDeliver" / "configs" / "config.json"
_DEV_ARKPLAYER_BIN_DIR = _PROJECT_ROOT / "plugin" / "ArkPlayer" / "bin"
_PLUGIN_INFO_ARKPLAYER = _PROJECT_ROOT / "plugin" / "ArkPlayer" / "configs" / "PluginInfo.json"
_DEFAULT_ARKPLAYER_CONFIG = _PROJECT_ROOT / "plugin" / "ArkPlayer" / "configs" / "config.json"
_DEV_ARKEVENTHUNT_BIN_DIR = _PROJECT_ROOT / "plugin" / "ArkEventHunt" / "bin"
_PLUGIN_INFO_ARKEVENTHUNT = _PROJECT_ROOT / "plugin" / "ArkEventHunt" / "configs" / "PluginInfo.json"
_DEFAULT_ARKEVENTHUNT_CONFIG = _PROJECT_ROOT / "plugin" / "ArkEventHunt" / "configs" / "config.json"
_DEV_ENGRAMLEVEL_BIN_DIR = _PROJECT_ROOT / "plugin" / "EngramLevel" / "bin"
_DEFAULT_ENGRAMLEVEL_CONFIG = _PROJECT_ROOT / "plugin" / "EngramLevel" / "configs" / "config.json"
_DEV_FARM_BIN_DIR = _PROJECT_ROOT / "plugin" / "FazendaRecursos" / "bin"
_DEFAULT_FARM_CONFIG = _PROJECT_ROOT / "plugin" / "FazendaRecursos" / "configs" / "config.json"
_DEV_MODERATION_BIN_DIR = _PROJECT_ROOT / "plugin" / "Moderation" / "bin"
_DEFAULT_MODERATION_CONFIG = _PROJECT_ROOT / "plugin" / "Moderation" / "configs" / "config.json"
_DEV_CHATARKLAND_BIN_DIR = _PROJECT_ROOT / "plugin" / "ChatArkland" / "bin"
_DEFAULT_CHATARKLAND_CONFIG = _PROJECT_ROOT / "plugin" / "ChatArkland" / "configs" / "config.json"
DEFAULT_SHOP_PUBLIC_URL = "https://arkland.com.br"
DEFAULT_SHOP_PORT = 27199
DEFAULT_REMOTE_SHOP_HOST = "192.168.15.51"
DEFAULT_REMOTE_SHOP_PUBLIC_IP = "179.185.19.88"
_ARKSHOP_WEB_DIR = _PROJECT_ROOT / "plugin" / "arkshop_web"
_SETTINGS_FILE = _ARKSHOP_WEB_DIR / "settings.json"
_SERVERS_FILE = _ARKSHOP_WEB_DIR / "servers.json"
_CUSTOMSHOP_DLLS = ("CustomShop.dll", "libmariadb.dll", "z.dll")
_CUSTOMDINO_DLLS = ("CustomDinoDeliver.dll",)
_ARKPLAYER_DLLS = ("ArkPlayer.dll",)
_ARKEVENTHUNT_DLLS = ("ArkEventHunt.dll",)
_ENGRAMLEVEL_DLLS = ("EngramLevel.dll",)
_FARM_DLLS = ("FazendaRecursos.dll", "libmysql.dll", "z.dll")
_MODERATION_DLLS = ("Moderation.dll",)
_CHATARKLAND_DLLS = ("ChatArkland.dll",)
_STRUCTURELIMITS_FILES = ("StructureLimits.dll", "ARKLAND-OwnerIndexer.exe")

logger = logging.getLogger(__name__)

_INSTALLED_CATALOG_REL = Path("plugin") / "CustomShop" / "catalogo.json"
_INSTALLED_CATALOG_LEGACY_REL = Path("plugin") / "CustomShop" / "configs" / "config.json"
_MASTER_CATALOG_REL = Path("CustomShop") / "catalogo.json"
_MASTER_CATALOG_LEGACY_REL = Path("CustomShop") / "catalog.json"
_MASTER_CATALOG_CONFIG_LEGACY_REL = Path("CustomShop") / "configs" / "config.json"

# Meta-chave no config.json local do mapa (path absoluto do catálogo partilhado).
SHARED_CATALOG_PATH_KEY = "SharedCatalogPath"


def is_ephemeral_pyinstaller_path(path: str | Path) -> bool:
    """True se o caminho aponta para extração temporária do PyInstaller (_MEIPASS)."""
    if not path:
        return False
    norm = str(path).replace("/", "\\")
    upper = norm.upper()
    return "_MEI" in upper or "\\TEMP\\_MEI" in upper


def catalog_entry_counts(data: Dict[str, Any]) -> Tuple[int, int]:
    """Retorna (n_items, n_kits) do config CustomShop."""
    items = data.get("Items") or data.get("ShopItems") or {}
    kits = data.get("Kits") or {}
    ni = len(items) if isinstance(items, dict) else 0
    nk = len(kits) if isinstance(kits, dict) else 0
    return ni, nk


def catalog_entry_total(data: Dict[str, Any]) -> int:
    ni, nk = catalog_entry_counts(data)
    return ni + nk


def strip_breeding_pack10_kits(catalog: Dict[str, Any]) -> int:
    """Remove kits de breeding ``*_pack10`` (retirados do catálogo).

    Mantém kit_alfa/beta/gamma, starter, recursos, VIP e ItensAlfa.
    Retorna quantos kits foram removidos.
    """
    kits = catalog.get("Kits")
    if not isinstance(kits, dict):
        return 0
    to_del = [
        k
        for k in list(kits.keys())
        if isinstance(k, str) and k.lower().endswith("_pack10")
    ]
    for k in to_del:
        kits.pop(k, None)
    return len(to_del)


def catalog_richness_score(data: Dict[str, Any]) -> int:
    """Score para escolher a cópia «mais rica» — ignora *_pack10 (legado)."""
    ni, nk = catalog_entry_counts(data)
    kits = data.get("Kits") or {}
    pack10 = 0
    if isinstance(kits, dict):
        pack10 = sum(
            1 for k in kits if isinstance(k, str) and k.lower().endswith("_pack10")
        )
    return ni + max(0, nk - pack10)


# Chaves de Settings definidas pelo TEK na sincronização (por mapa / cluster).
# ServerId: ID do mapa para TribeSync (Minha Tribo) — independente de CrossChat.Enabled.
TEK_MANAGED_SETTINGS_KEYS = frozenset(
    {"WebsiteUrl", "WebApiUrl", "WebApiKey", "ServerId"}
)

# Seções compartilhadas que vivem em CustomShop/catalog.json (não no config local do mapa).
SHARED_SYNC_TOP_LEVEL_KEYS = (
    "Items",
    "ShopItems",
    "Kits",
    "TimedPointsReward",
    "CrossChat",
    "Messages",
    "Downloads",
    "PointPackages",
    "FeaturedMaps",
    # Vitrine de Recursos: bloco no catalog.json (fonte). Não vai para o config.json do mapa.
    "ResourceVitrine",
)

# Chaves top-level que permanecem no config.json local por mapa.
LOCAL_PLUGIN_TOP_LEVEL_KEYS = frozenset(
    {"Settings", "Database", "Debug", "CrossChat", SHARED_CATALOG_PATH_KEY}
)


def _stable_json_blob(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str)


def _unwrap_customshop_source_dict(data: Any) -> Dict[str, Any]:
    """Tenta localizar o dicionário do catálogo compartilhado em payloads completos."""
    if not isinstance(data, dict):
        return {}

    direct_keys = {key for key in SHARED_SYNC_TOP_LEVEL_KEYS if key in data}
    if direct_keys:
        return data

    candidates: List[Dict[str, Any]] = []
    for wrapper in (
        "Catalog",
        "catalog",
        "CustomShop",
        "customshop",
        "Shop",
        "shop",
        "Data",
        "data",
    ):
        candidate = data.get(wrapper)
        if isinstance(candidate, dict):
            candidates.append(candidate)

    for candidate in candidates:
        if any(key in candidate for key in SHARED_SYNC_TOP_LEVEL_KEYS):
            return candidate

    stack: List[Any] = [data]
    seen: set[int] = set()
    while stack:
        current = stack.pop()
        if not isinstance(current, dict):
            continue
        obj_id = id(current)
        if obj_id in seen:
            continue
        seen.add(obj_id)
        if any(key in current for key in SHARED_SYNC_TOP_LEVEL_KEYS):
            return current
        for value in current.values():
            if isinstance(value, dict):
                stack.append(value)
            elif isinstance(value, list):
                stack.extend(item for item in value if isinstance(item, dict))
    return {}


def extract_shared_catalog_sections(data: Dict[str, Any]) -> Dict[str, Any]:
    """Extrai só as seções do catálogo partilhado (sem ServerId / URLs TEK)."""
    source = _unwrap_customshop_source_dict(data)
    if not source:
        return {}

    out: Dict[str, Any] = {}
    for key in SHARED_SYNC_TOP_LEVEL_KEYS:
        if key not in source:
            continue
        if key == "CrossChat":
            cc = deepcopy(source["CrossChat"])
            if isinstance(cc, dict):
                cc.pop("ServerId", None)
            out[key] = cc
        else:
            out[key] = deepcopy(source[key])
    settings = source.get("Settings") or {}
    if isinstance(settings, dict) and settings:
        out["Settings"] = {
            k: deepcopy(v)
            for k, v in settings.items()
            if k not in TEK_MANAGED_SETTINGS_KEYS
        }
    return out


def build_local_plugin_config(
    existing: Dict[str, Any],
    catalog: Dict[str, Any],
    *,
    shared_catalog_path: str,
    website_url: str = "",
    api_url: str = "",
    api_key: str = "",
    db_settings: Optional[Dict[str, Any]] = None,
    shop: Optional["ShopGlobalConfig"] = None,
    srv: Any = None,
) -> Dict[str, Any]:
    """Monta config.json local do mapa: opções por-mapa + SharedCatalogPath (sem Items/Kits)."""
    local: Dict[str, Any] = {}

    if existing.get("Debug") is not None:
        local["Debug"] = deepcopy(existing["Debug"])

    # Settings locais: só chaves TEK/mapa. Gameplay vem do catalog.json no merge do plugin.
    ex_settings = existing.get("Settings") or {}
    settings: Dict[str, Any] = {}
    for k in TEK_MANAGED_SETTINGS_KEYS:
        if k in ex_settings:
            settings[k] = deepcopy(ex_settings[k])
    if website_url:
        settings["WebsiteUrl"] = website_url
    if api_url:
        settings["WebApiUrl"] = api_url
    if api_key:
        settings["WebApiKey"] = api_key
    local["Settings"] = settings

    if db_settings:
        local["Database"] = deepcopy(db_settings)
    elif existing.get("Database"):
        local["Database"] = deepcopy(existing["Database"])

    merged_db = local.get("Database") or {}
    existing_db = existing.get("Database") or {}
    merged_pw = str(merged_db.get("Password") or "")
    existing_pw = str(existing_db.get("Password") or "")
    if _is_placeholder_db_password(merged_pw) and existing_pw and not _is_placeholder_db_password(existing_pw):
        merged_db = deepcopy(merged_db)
        merged_db["Password"] = existing_pw
        local["Database"] = merged_db

    if shop is not None and srv is not None:
        local["CrossChat"] = build_cross_chat_settings(
            shop,
            srv,
            catalog_cc=catalog.get("CrossChat") or {},
            existing_cc=existing.get("CrossChat") or {},
        )
        map_sid = _cross_chat_server_label(srv)
        local.setdefault("Settings", {})["ServerId"] = map_sid
    else:
        cat_cc = deepcopy(catalog.get("CrossChat") or {})
        if isinstance(cat_cc, dict):
            cat_cc.pop("ServerId", None)
        ex_cc = existing.get("CrossChat") or {}
        if isinstance(ex_cc, dict) and ex_cc:
            local["CrossChat"] = {**cat_cc, **deepcopy(ex_cc)}
        elif cat_cc:
            # Sem ServerId local: só meta do CrossChat não é necessária no stub
            # (vem do shared). Mantém se existing tinha algo.
            pass
        if isinstance(ex_cc, dict) and ex_cc.get("ServerId"):
            local["CrossChat"] = {"ServerId": ex_cc["ServerId"]}

    if shared_catalog_path:
        local[SHARED_CATALOG_PATH_KEY] = str(shared_catalog_path)

    return local


def _looks_like_shared_catalog_path(path_str: str) -> bool:
    """True se o path parece ser o catálogo partilhado (não o config local do mapa)."""
    if not path_str:
        return False
    try:
        p = Path(path_str)
        name = p.name.lower()
        if name in {"catalog.json", "catalogo.json"}:
            return True
        canon = canonical_master_catalog_path()
        try:
            return p.resolve() == canon.resolve()
        except OSError:
            return str(p).lower() == str(canon).lower()
    except Exception:
        lowered = path_str.replace("\\", "/").lower()
        return lowered.endswith("/catalog.json") or lowered.endswith("/catalogo.json")


def shared_config_fingerprint(data: Dict[str, Any]) -> str:
    """Hash das seções compartilhadas (Settings sem URLs TEK + TimedPointsReward, etc.)."""
    parts: Dict[str, Any] = {}
    for key in SHARED_SYNC_TOP_LEVEL_KEYS:
        if key in data:
            parts[key] = data[key]
    settings = data.get("Settings") or {}
    if settings:
        parts["Settings"] = {
            k: v for k, v in settings.items() if k not in TEK_MANAGED_SETTINGS_KEYS
        }
    return hashlib.sha256(_stable_json_blob(parts).encode("utf-8")).hexdigest()


def merge_settings_from_catalog(
    merged: Dict[str, Any],
    catalog: Dict[str, Any],
    existing: Dict[str, Any],
    *,
    website_url: str = "",
    api_url: str = "",
    api_key: str = "",
) -> None:
    """Settings do catálogo mestre vencem; preserva chaves extras locais do mapa."""
    cat_settings = catalog.get("Settings") or {}
    ex_settings = existing.get("Settings") or {}
    out = merged.setdefault("Settings", {})
    for k, v in cat_settings.items():
        if k not in TEK_MANAGED_SETTINGS_KEYS:
            out[k] = deepcopy(v)
    for k, v in ex_settings.items():
        if k not in TEK_MANAGED_SETTINGS_KEYS and k not in cat_settings:
            out.setdefault(k, deepcopy(v))
    if website_url:
        out["WebsiteUrl"] = website_url
    if api_url:
        out["WebApiUrl"] = api_url
    if api_key:
        out["WebApiKey"] = api_key


_GENERIC_CROSSCHAT_NAMES = frozenset(
    {"ark server", "ark server tek", "my ark server", "server", "mapa1", "mapa2"}
)


def _sanitize_cross_chat_label(raw: str) -> str:
    ascii_parts = re.findall(r"[\x20-\x7e]+", raw or "")
    label = " ".join("".join(ascii_parts).split())
    return label[:64]


def _mapas_folder_from_path(raw: str) -> str:
    from .mapas_cross_chat_ids import mapas_folder_from_path

    return mapas_folder_from_path(raw)


def _cross_chat_server_label(srv: Any) -> str:
    """CrossChat.ServerId — lê mapas_cross_chat_ids.json (fora do sync do catálogo)."""
    from .mapas_cross_chat_ids import resolve_cross_chat_server_id_from_server

    label = resolve_cross_chat_server_id_from_server(srv)
    if label:
        return label

    explicit = (getattr(srv, "cross_chat_label", "") or "").strip()
    if explicit:
        return _sanitize_cross_chat_label(explicit)

    srv_id = (getattr(srv, "id", "") or "").strip()
    short_id = re.sub(r"[^a-z0-9]", "", srv_id.lower())[:6]
    base = slugify_server_id(getattr(srv, "name", ""), srv_id)
    if short_id and base:
        return _sanitize_cross_chat_label(f"{base}_{short_id}")
    return _sanitize_cross_chat_label(base) or short_id or "server"


def find_cross_chat_collisions(
    cm: "ConfigManager",
    asm_cm: Optional["AsmConfigManager"] = None,
) -> List[str]:
    """Detecta ServerIds duplicados ou config.json compartilhado entre mapas."""
    by_label: Dict[str, List[str]] = {}
    by_path: Dict[str, List[str]] = {}
    for kind, srv in iter_shop_servers(cm, asm_cm):
        name = getattr(srv, "name", "") or f"{kind}:{getattr(srv, 'id', '')[:8]}"
        label = _cross_chat_server_label(srv)
        by_label.setdefault(label, []).append(name)
        path_str = (getattr(srv, "customshop_config_path", "") or "").strip()
        if not path_str:
            path_str = default_customshop_path(getattr(srv, "install_dir", ""))
        if not path_str:
            continue
        try:
            key = str(Path(path_str).resolve()).lower()
        except OSError:
            key = path_str.lower()
        by_path.setdefault(key, []).append(name)

    errors: List[str] = []
    for label, names in sorted(by_label.items()):
        if len(names) < 2:
            continue
        errors.append(
            f"CrossChat ServerId duplicado «{label}» em: {', '.join(names)} — "
            "mensagens não chegam entre esses mapas. Defina «Nome no chat cluster» "
            "único por servidor (aba Loja) e sincronize."
        )
    for path, names in sorted(by_path.items()):
        if len(names) < 2:
            continue
        if _looks_like_shared_catalog_path(path):
            errors.append(
                f"customshop_config_path aponta para o catálogo partilhado em: "
                f"{', '.join(names)} ({path}) — use o config.json local de cada mapa."
            )
            continue
        errors.append(
            f"config.json CustomShop compartilhado entre: {', '.join(names)} ({path}) — "
            "cada mapa precisa do seu config local em ArkApi/Plugins/CustomShop/."
        )
    return errors


def apply_shared_sections_to_plugin(
    merged: Dict[str, Any],
    catalog: Dict[str, Any],
    existing: Dict[str, Any],
) -> None:
    """Copia seções compartilhadas do mestre; CrossChat.ServerId é definido por mapa no sync."""
    for key in SHARED_SYNC_TOP_LEVEL_KEYS:
        if key in {"Items", "Kits"}:
            continue
        if key not in catalog:
            continue
        if key == "CrossChat":
            cat_cc = deepcopy(catalog["CrossChat"])
            cat_cc.pop("ServerId", None)
            merged["CrossChat"] = deepcopy(cat_cc)
        else:
            merged[key] = deepcopy(catalog[key])
    merge_settings_from_catalog(merged, catalog, existing)


def merge_catalog_into_plugin_config(
    catalog: Dict[str, Any],
    existing: Dict[str, Any],
) -> Dict[str, Any]:
    """Mescla catálogo mestre no config de um mapa (admin web / sync)."""
    merged = deepcopy(existing) if existing else {}
    if not merged:
        merged = deepcopy(catalog)

    # Preserve local shop data when the master asset is partial/legacy; only replace
    # the shared catalog sections that are explicitly present in the master.
    if isinstance(catalog, dict):
        for key in ("Items", "Kits"):
            if key in catalog:
                merged[key] = deepcopy(catalog[key])
            elif key in existing:
                merged[key] = deepcopy(existing[key])

    apply_shared_sections_to_plugin(merged, catalog, existing)
    if "Items" in existing and "Items" not in catalog:
        merged["Items"] = deepcopy(existing["Items"])
    if "Kits" in existing and "Kits" not in catalog:
        merged["Kits"] = deepcopy(existing["Kits"])

    shared_path = str((existing or {}).get(SHARED_CATALOG_PATH_KEY) or canonical_master_catalog_path())
    merged[SHARED_CATALOG_PATH_KEY] = shared_path
    if not merged.get("Database") and existing.get("Database"):
        merged["Database"] = deepcopy(existing["Database"])
    merged_db = merged.get("Database") or {}
    existing_db = existing.get("Database") or {}
    merged_pw = str(merged_db.get("Password") or "")
    existing_pw = str(existing_db.get("Password") or "")
    if _is_placeholder_db_password(merged_pw) and existing_pw and not _is_placeholder_db_password(existing_pw):
        merged_db["Password"] = existing_pw
        merged["Database"] = merged_db
    return merged


def canonical_master_catalog_path() -> Path:
    r"""Caminho canônico do catálogo partilhado (fonte de verdade Items/Kits).

    Ambiente ARKLAND: ``ARKLAND SERVER/CustomShop/catalogo.json``
    Instalado sem ambiente: ``%APPDATA%/ARKLAND-ServerManager/CustomShop/catalogo.json``
    Desenvolvimento: ``plugin/CustomShop/catalogo.json`` (fallback: ``catalog.json`` legado)

    Só respeita o ambiente ARKLAND quando a raiz configurada existe no sistema. Quando o
    ambiente Windows está definido mas a pasta não existe (desenvolvimento / máquina local),
    o app cai para o repositório local em vez de bloquear em ``C:\ARKLAND SERVER``.
    """
    from .arkland_environment import try_load_environment_paths

    env = try_load_environment_paths()
    if env is not None and env.root.exists():
        return env.customshop_master
    if getattr(sys, "frozen", False):
        return (
            Path(os.environ.get("APPDATA", Path.home()))
            / "ARKLAND-ServerManager"
            / _MASTER_CATALOG_REL
        )
    if _DEFAULT_CATALOG_CANON.is_file():
        return _DEFAULT_CATALOG_CANON
    if _DEFAULT_CATALOG.is_file():
        return _DEFAULT_CATALOG_CANON
    if _DEFAULT_CATALOG_LEGACY.is_file():
        return _DEFAULT_CATALOG_CANON
    if env is not None:
        return env.customshop_master
    return _DEFAULT_CATALOG_CANON


def legacy_master_catalog_path() -> Path:
    """Path do mestre monolítico legado (catalog.json antigo / configs/config.json)."""
    from .arkland_environment import try_load_environment_paths

    env = try_load_environment_paths()
    if env is not None and env.root.exists():
        legacy = env.customshop_master_legacy
        if legacy.is_file():
            return legacy
        legacy_shared = env.customshop_dir / "catalog.json"
        if legacy_shared.is_file():
            return legacy_shared
        return legacy
    if getattr(sys, "frozen", False):
        appdata = Path(os.environ.get("APPDATA", Path.home())) / "ARKLAND-ServerManager"
        legacy_shared = appdata / _MASTER_CATALOG_LEGACY_REL
        if legacy_shared.is_file():
            return legacy_shared
        return appdata / _MASTER_CATALOG_CONFIG_LEGACY_REL
    if _DEFAULT_CATALOG.is_file():
        return _DEFAULT_CATALOG
    return _DEFAULT_CATALOG_LEGACY


def _legacy_master_catalog_paths() -> List[Path]:
    """Locais legados que já guardaram o mestre (migração para o canônico)."""
    candidates = installed_catalog_candidates()
    try:
        shared_legacy = canonical_master_catalog_path().parent / "catalog.json"
        if shared_legacy.is_file():
            candidates.append(shared_legacy)
    except Exception:
        pass
    candidates.append(_webstore_catalog_path_or_none())
    return _dedupe_paths([p for p in candidates if p is not None])


def _webstore_catalog_path_or_none() -> Optional[Path]:
    try:
        return webstore_data_dir() / "config.json"
    except Exception:
        return None


def installed_catalog_candidates() -> List[Path]:
    """Caminhos persistentes possíveis para o catálogo partilhado.

    O canônico (catalog.json) vem primeiro; legados servem só para migração/recuperação.
    WEBSTORE/config.json é cópia runtime — nunca mestre de sync.
    """
    canonical = canonical_master_catalog_path()
    candidates: List[Path] = [canonical]
    try:
        candidates.append(legacy_master_catalog_path())
    except Exception:
        pass
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / _INSTALLED_CATALOG_REL)
        candidates.append(Path(sys.executable).resolve().parent / _INSTALLED_CATALOG_LEGACY_REL)
    pf = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
    candidates.append(pf / "ARKLAND-ServerManager" / _INSTALLED_CATALOG_REL)
    candidates.append(pf / "ARKLAND-ServerManager" / _INSTALLED_CATALOG_LEGACY_REL)
    candidates.append(
        Path(os.environ.get("APPDATA", Path.home()))
        / "ARKLAND-ServerManager"
        / _MASTER_CATALOG_REL
    )
    candidates.append(
        Path(os.environ.get("APPDATA", Path.home()))
        / "ARKLAND-ServerManager"
        / _MASTER_CATALOG_LEGACY_REL
    )
    candidates.append(_DEFAULT_CATALOG)
    candidates.append(_DEFAULT_CATALOG_LEGACY)
    ws = _webstore_catalog_path_or_none()
    if ws is not None:
        candidates.append(ws)
    return _dedupe_paths(candidates)


def _dedupe_paths(paths: List[Path]) -> List[Path]:
    seen: set[str] = set()
    out: List[Path] = []
    for p in paths:
        key = str(p).lower()
        if key not in seen:
            seen.add(key)
            out.append(p)
    return out


def _webstore_catalog_file() -> Optional[Path]:
    from .arkland_environment import try_load_environment_paths

    if not try_load_environment_paths():
        return None
    return webstore_data_dir() / "config.json"


def migrate_catalog_to_canonical(force: bool = False) -> Path:
    """Garante que ``CustomShop/catalogo.json`` existe e migra o legado ``catalog.json`` quando houver."""
    canonical = canonical_master_catalog_path()
    if canonical.is_file() and not force:
        return canonical

    sources = _legacy_master_catalog_paths()
    legacy_same_dir = canonical.parent / "catalog.json"
    if legacy_same_dir.is_file():
        sources = _dedupe_paths([legacy_same_dir] + sources)
    try:
        legacy = legacy_master_catalog_path()
        if legacy.is_file():
            sources = _dedupe_paths([legacy] + sources)
    except Exception:
        pass

    preferred = None
    for candidate in [legacy_same_dir]:
        try:
            if candidate.is_file():
                preferred = candidate
                break
        except Exception:
            continue
    if preferred is None:
        try:
            legacy = legacy_master_catalog_path()
            if legacy.is_file() and legacy != legacy_same_dir:
                preferred = legacy
        except Exception:
            pass
    if preferred is not None:
        best = preferred
    else:
        best = _pick_richest_catalog_path(sources)
    if best is None:
        try:
            canonical.parent.mkdir(parents=True, exist_ok=True)
            save_plugin_config(canonical, {"Items": {}, "Kits": {}})
            logger.info("Catálogo partilhado criado em %s (sem fonte legado detectada)", canonical)
        except OSError as exc:
            logger.warning("Falha ao criar catálogo vazio em %s: %s", canonical, exc)
        return canonical

    if best.resolve() == canonical.resolve():
        return canonical

    try:
        raw = load_plugin_config(best)
    except Exception as exc:
        logger.warning("Falha ao ler fonte de migração %s: %s", best, exc)
        return canonical

    shared = extract_shared_catalog_sections(raw)
    if catalog_entry_total(shared) <= 0 and catalog_entry_total(raw) > 0:
        shared = raw

    canonical_total = catalog_entry_total(load_plugin_config(canonical)) if canonical.is_file() else -1
    best_total = catalog_entry_total(shared)
    if not canonical.is_file() or best_total > canonical_total or force:
        try:
            canonical.parent.mkdir(parents=True, exist_ok=True)
            save_plugin_config(canonical, shared)
            logger.info(
                "Catálogo partilhado migrado para %s (%d entradas) ← %s",
                canonical,
                best_total,
                best,
            )
        except OSError as exc:
            logger.warning("Falha ao migrar catálogo para %s: %s", canonical, exc)
            return best
    return canonical


def is_webstore_catalog_path(path: str | Path) -> bool:
    """True se o caminho é a cópia WEBSTORE/config.json (não o mestre de sync)."""
    ws = _webstore_catalog_file()
    if ws is None:
        return False
    try:
        return Path(path).resolve() == ws.resolve()
    except OSError:
        return False


def repair_cross_chat_server_ids_on_disk(
    maps_root: str | Path | None = None,
    *,
    preview: bool = False,
) -> List[str]:
    """Corrige CrossChat.ServerId duplicado nos config.json de cada mapa (pasta MAPAS)."""
    root: Path | None
    if maps_root:
        root = Path(maps_root)
    else:
        from .arkland_environment import try_load_environment_paths

        env = try_load_environment_paths()
        root = Path(env.maps) if env and env.maps else None
    if not root or not root.is_dir():
        return []

    configs = sorted(
        root.glob("*/ShooterGame/Binaries/Win64/ArkApi/Plugins/CustomShop/config.json")
    )
    if not configs:
        return []

    notes: List[str] = []
    for path in configs:
        try:
            folder = path.relative_to(root).parts[0]
        except ValueError:
            folder = _mapas_folder_from_path(str(path))
        if not folder:
            continue
        from .mapas_cross_chat_ids import lookup_cross_chat_server_id

        label = lookup_cross_chat_server_id(folder)
        if not label:
            notes.append(f"{folder}: sem ID em mapas_cross_chat_ids.json")
            continue

        try:
            data = load_plugin_config(path)
        except Exception as exc:
            notes.append(f"{path.name}: leitura falhou ({exc})")
            continue
        cc = data.setdefault("CrossChat", {})
        settings = data.setdefault("Settings", {})
        old_cc = str(cc.get("ServerId") or "").strip()
        old_settings = str(settings.get("ServerId") or "").strip()
        if old_cc == label and old_settings == label:
            continue
        if preview:
            notes.append(
                f"PREVIEW {folder}: CrossChat.ServerId {old_cc!r} / "
                f"Settings.ServerId {old_settings!r} -> {label!r}"
            )
            continue
        cc["ServerId"] = label
        settings["ServerId"] = label
        # Manter Enabled=false se já estava off — não reactivar chat integrado.
        if "Enabled" not in cc:
            cc["Enabled"] = False
        save_plugin_config(path, data)
        notes.append(
            f"{folder}: ServerId CrossChat {old_cc!r} / Settings {old_settings!r} -> {label!r}"
        )

    return notes


def _map_plugin_config_paths() -> List[Path]:
    """Configs CustomShop nos mapas do ambiente ARKLAND (fonte de recuperação)."""
    from .arkland_environment import try_load_environment_paths

    paths = try_load_environment_paths()
    if not paths:
        return []
    maps_root = getattr(paths, "maps", None)
    if not maps_root or not Path(maps_root).is_dir():
        return []
    maps_root = Path(maps_root)
    return sorted(
        maps_root.glob(
            "*/ShooterGame/Binaries/Win64/ArkApi/Plugins/CustomShop/config.json"
        )
    )


def _collect_catalog_search_paths() -> List[Path]:
    return _dedupe_paths(installed_catalog_candidates() + _map_plugin_config_paths())


def _pick_richest_catalog_path(candidates: List[Path]) -> Optional[Path]:
    best: Optional[Path] = None
    best_score = -1
    for p in candidates:
        if not p.is_file():
            continue
        try:
            score = catalog_richness_score(load_plugin_config(p))
        except Exception:
            continue
        if score > best_score:
            best_score = score
            best = p
    return best


def resolve_persistent_catalog_path(
    configured: str | Path = "",
    *,
    shop: Optional["ShopGlobalConfig"] = None,
) -> Path:
    """Devolve o catálogo a ler, sem gravar outra cópia por cima.

    O arquivo que o usuário indicou e salvou é a fonte — mesmo se tiver menos
    itens que uma cópia antiga (repo, mapa, WEBSTORE, AppData). Não copia esse
    arquivo para um mestre canônico e não faz write-back da cópia mais rica.

    Paths efêmeros (_MEI) e a cópia runtime WEBSTORE/config.json não são fonte:
    devolve o canônico se ele já existir, senão outro arquivo existente, sem copy2.
    Gravar de propósito continua em propagar / upload.
    """
    canonical = canonical_master_catalog_path()

    raw_paths: List[Path] = []
    for raw in (
        str(configured or "").strip(),
        (getattr(shop, "catalog_config_path", "") or "").strip() if shop else "",
    ):
        if raw and not is_ephemeral_pyinstaller_path(raw):
            p = Path(raw)
            if is_webstore_catalog_path(p):
                continue
            raw_paths.append(p)

    for p in raw_paths:
        if p.is_file():
            return p

    if canonical.is_file():
        return canonical

    richest = _pick_richest_catalog_path(_collect_catalog_search_paths())
    if richest is not None:
        return richest

    try:
        canonical.parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return canonical


def webstore_data_dir() -> Path:
    """Diretório gravável da Web Store (dev: plugin/; instalado: APPDATA ou ambiente)."""
    import os

    from .arkland_environment import default_webstore_dir, try_load_environment_paths

    override = os.environ.get("ARKSHOP_DATA_DIR", "").strip()
    if override:
        p = Path(override)
    elif try_load_environment_paths():
        p = default_webstore_dir()
    elif getattr(sys, "frozen", False):
        p = Path(os.environ.get("APPDATA", Path.home())) / "ARKLAND-ServerManager" / "arkshop_web"
    else:
        p = _ARKSHOP_WEB_DIR
    p.mkdir(parents=True, exist_ok=True)
    return p


def resolve_web_secret() -> str:
    """Secret Flask da Web Store — env, arquivo persistente ou geração automática."""
    import os
    import secrets

    env_val = os.environ.get("ARKSHOP_WEB_SECRET", "").strip()
    if env_val:
        return env_val

    secret_file = webstore_data_dir() / "web_secret.txt"
    if secret_file.is_file():
        try:
            stored = secret_file.read_text(encoding="utf-8").strip()
            if stored:
                return stored
        except OSError:
            pass

    generated = secrets.token_urlsafe(32)
    try:
        secret_file.write_text(generated, encoding="utf-8")
        logger.info("ARKSHOP_WEB_SECRET gerada em %s", secret_file)
    except OSError as exc:
        logger.warning("Não foi possível gravar web_secret.txt: %s", exc)
    return generated


def _path_mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def _copy_bundled_plugin_info(
    plugin_name: str,
    dest_dir: Path,
    *,
    overwrite: bool = True,
) -> Tuple[List[str], List[str]]:
    """Copia PluginInfo.json do bundle para a pasta do plugin no servidor."""
    ok: List[str] = []
    notes: List[str] = []
    src = bundled_plugin_info_path(plugin_name)
    if not src or not src.is_file():
        return ok, [f"PluginInfo.json de {plugin_name} não encontrado no bundle do app"]
    dest = dest_dir / "PluginInfo.json"
    should_copy = (
        overwrite
        or not dest.is_file()
        or _path_mtime(src) > _path_mtime(dest) + 0.001
    )
    if not should_copy:
        ok.append("PluginInfo.json (já atualizada)")
        return ok, notes
    try:
        shutil.copy2(src, dest)
        ok.append("PluginInfo.json")
    except OSError as exc:
        notes.append(f"PluginInfo.json não copiado: {exc}")
    return ok, notes


def merge_catalog_content_from_source(
    base: Dict[str, Any],
    source: Dict[str, Any],
) -> Dict[str, Any]:
    """Copia seções editáveis do catálogo (Items/Kits/Settings/etc.) preservando URLs TEK do base."""
    out = deepcopy(base)
    for key in SHARED_SYNC_TOP_LEVEL_KEYS:
        if key in source:
            out[key] = deepcopy(source[key])
    ws_settings = source.get("Settings") or {}
    if ws_settings:
        out_settings = out.setdefault("Settings", {})
        for k, v in ws_settings.items():
            if k not in TEK_MANAGED_SETTINGS_KEYS:
                out_settings[k] = deepcopy(v)
    return out


def _webstore_merge_would_shrink_catalog(
    merged: Dict[str, Any],
    ws_data: Dict[str, Any],
) -> bool:
    """True se incorporar WEBSTORE apagaria itens/kits presentes no mestre em memória."""
    for section in ("Items", "ShopItems", "Kits"):
        base_sec = merged.get(section) or {}
        ws_sec = ws_data.get(section) or {}
        if not isinstance(base_sec, dict) or not isinstance(ws_sec, dict):
            continue
        if any(k not in ws_sec for k in base_sec):
            return True
    base_ni, base_nk = catalog_entry_counts(merged)
    ws_ni, ws_nk = catalog_entry_counts(ws_data)
    return ws_ni < base_ni or ws_nk < base_nk


def reconcile_catalog_before_sync(
    catalog_path: Path | str,
    catalog: Dict[str, Any],
) -> Tuple[Path, Dict[str, Any]]:
    """Antes do Sync TEK: incorpora edições legadas da Web Store e recarrega o mestre do disco."""
    master = resolve_persistent_catalog_path(catalog_path)
    merged = deepcopy(catalog)

    if master.is_file():
        disk_master = load_plugin_config(master)
        # Só substitui o catálogo em memória quando o disco tem MAIS entradas (recuperação).
        # Com contagem igual, o caller (UI após persist) é a fonte de verdade.
        if catalog_entry_total(disk_master) > catalog_entry_total(merged):
            merged = disk_master

    ws_path = _webstore_catalog_file()
    if ws_path is None or not ws_path.is_file():
        return master, merged

    try:
        same_file = ws_path.resolve() == master.resolve()
    except OSError:
        same_file = ws_path == master
    if same_file:
        return master, merged

    ws_data = load_plugin_config(ws_path)
    ws_total = catalog_entry_total(ws_data)
    merged_total = catalog_entry_total(merged)
    ws_mtime = _path_mtime(ws_path)
    master_mtime = _path_mtime(master)
    ws_fp = shared_config_fingerprint(ws_data)
    merged_fp = shared_config_fingerprint(merged)

    ws_newer = ws_mtime > master_mtime + 0.001
    ws_diff_newer = ws_fp != merged_fp and ws_mtime + 0.001 >= master_mtime
    should_merge = ws_newer or (
        ws_diff_newer and not _webstore_merge_would_shrink_catalog(merged, ws_data)
    )
    if should_merge:
        merged = merge_catalog_content_from_source(merged, ws_data)
        reason = "mtime" if ws_newer else "Settings/TimedPointsReward"
        logger.info(
            "Sync: edições legadas em WEBSTORE incorporadas (%s, %d entradas) → mestre canônico",
            reason,
            ws_total,
        )
        try:
            save_plugin_config(master, merged)
        except OSError as exc:
            logger.warning("Não foi possível gravar mestre canônico após reconcile: %s", exc)
    elif ws_diff_newer and _webstore_merge_would_shrink_catalog(merged, ws_data):
        logger.warning(
            "Sync: WEBSTORE ignorada — reduziria catálogo mestre (%d itens+kits vs %d no cache)",
            merged_total,
            ws_total,
        )

    return master, merged


def _is_stub_webstore_catalog(path: Path) -> bool:
    """True para config.json vazio/legado (~176 bytes) que quebrava o boot da loja."""
    if not path.is_file():
        return True
    try:
        size = path.stat().st_size
    except OSError:
        return True
    # Stubs históricos ~176 B com Items/Kits vazios — não confundir com edição
    # pequena mas válida (ex.: 1 item) que ainda deve respeitar mtime.
    if size >= 512:
        return False
    try:
        return catalog_entry_total(load_plugin_config(path)) == 0
    except Exception:
        return True


def ensure_webstore_catalog_config(source: Path | str) -> Path:
    """Copia catálogo mestre canônico para WEBSTORE/config.json (cache runtime da Web Store).

    Nunca retorna o destino WEBSTORE como mestre — use resolve_persistent_catalog_path().
    Recupera stubs vazios (legado) mesmo se o mtime do cache for mais recente.
    """
    from .arkland_environment import try_load_environment_paths

    src = Path(source)
    if not try_load_environment_paths():
        return resolve_persistent_catalog_path(src)
    dest = webstore_data_dir() / "config.json"
    if not src.is_file():
        return resolve_persistent_catalog_path(src)

    src_total = catalog_entry_total(load_plugin_config(src))
    should_copy = not dest.is_file() or _is_stub_webstore_catalog(dest)
    if should_copy and dest.is_file() and _is_stub_webstore_catalog(dest):
        logger.warning(
            "WEBSTORE/config.json stub/vazio (%s bytes) — recopiando do mestre %s",
            dest.stat().st_size if dest.is_file() else 0,
            src,
        )
    if dest.is_file() and not should_copy:
        dest_total = catalog_entry_total(load_plugin_config(dest))
        dest_mtime = _path_mtime(dest)
        src_mtime = _path_mtime(src)
        if src_total > dest_total + 5:
            should_copy = True
            logger.info(
                "WEBSTORE cache desatualizado (%d vs mestre %d) — recopiando de %s",
                dest_total, src_total, src,
            )
        elif dest_mtime > src_mtime + 0.001 and dest_total >= src_total:
            # WEBSTORE mais recente e pelo menos tão completo — manter cache local.
            pass
        elif dest_total < src_total:
            should_copy = True
            logger.warning(
                "WEBSTORE incompleto (%d vs mestre %d) — recopiando apesar de mtime",
                dest_total, src_total,
            )

    if should_copy:
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
    return resolve_persistent_catalog_path(src)


def push_catalog_to_webstore(source: Path | str) -> Optional[Path]:
    """Grava catálogo mestre em WEBSTORE/config.json (força convergência após save/sync TEK)."""
    from .arkland_environment import try_load_environment_paths

    if not try_load_environment_paths():
        return None
    src = Path(source)
    if not src.is_file():
        return None
    dest = webstore_data_dir() / "config.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)
    logger.info("WEBSTORE config atualizado a partir do mestre → %s", dest)
    return dest


def _mirror_master_to_bin(master: Path) -> Optional[Path]:
    """Espelho de build: configs/config.json → bin/config.json (dev/repo)."""
    try:
        bin_cfg = _PROJECT_ROOT / "plugin" / "CustomShop" / "bin" / "config.json"
        if not master.is_file():
            return None
        # Só espelha se o mestre for o configs do repo (evita sobrescrever bin com APPDATA).
        try:
            same_tree = master.resolve().parent.parent == bin_cfg.resolve().parent.parent
        except OSError:
            same_tree = False
        if not same_tree and master.resolve() != _DEFAULT_CATALOG.resolve():
            # Em produção ARKLANDSERVER também espelhar se existir pasta bin local no env
            pass
        bin_cfg.parent.mkdir(parents=True, exist_ok=True)
        if master.resolve() != bin_cfg.resolve():
            shutil.copy2(master, bin_cfg)
            logger.info("bin/config.json espelhado a partir do mestre → %s", bin_cfg)
        return bin_cfg
    except Exception as exc:
        logger.warning("Falha ao espelhar mestre → bin/config.json: %s", exc)
        return None


_POLLUTED_KIT_MARKERS = (
    "âmbar",
    "ambar",
    "licença",
    "licenca",
    "50% da",
    "requer ",
    "/ 30 min",
    "renovação",
    "renovacao",
)


def sanitize_polluted_kit_titles(catalog: Dict[str, Any]) -> int:
    """Limpa Name/Description/KitDescription poluídos em kits ItensAlfa.

    Título curto: «KIT ARMAS ETEREO», «KIT FERRAMENTAS ALFA», «KIT ITENSALFA BETA».
    Retorna quantos kits foram corrigidos.
    """
    kits = catalog.get("Kits")
    if not isinstance(kits, dict):
        return 0
    fixed = 0
    for kid, entry in kits.items():
        if not isinstance(entry, dict) or not isinstance(kid, str):
            continue
        key = kid.lower()
        if not key.startswith("kit_itensalfa"):
            continue
        short: Optional[str] = None
        if key.startswith("kit_itensalfa_armas_"):
            tier = key[len("kit_itensalfa_armas_") :].replace("_", " ").upper()
            short = f"KIT ARMAS {tier}"
        elif key.startswith("kit_itensalfa_ferramentas_"):
            tier = key[len("kit_itensalfa_ferramentas_") :].replace("_", " ").upper()
            short = f"KIT FERRAMENTAS {tier}"
        elif key.startswith("kit_itensalfa_"):
            tier = key[len("kit_itensalfa_") :].replace("_", " ").upper()
            if tier and "ARMAS" not in tier and "FERRAMENTAS" not in tier:
                short = f"KIT ITENSALFA {tier}"
        if not short:
            continue
        changed = False
        for field in ("Name", "Description", "KitDescription"):
            cur = str(entry.get(field) or "").strip()
            low = cur.lower()
            polluted = (
                not cur
                or len(cur) > 48
                or any(m in low for m in _POLLUTED_KIT_MARKERS)
            )
            if polluted or cur != short:
                if cur != short:
                    entry[field] = short
                    changed = True
        if changed:
            fixed += 1
    return fixed


def preserve_resource_vitrine_block(data: Dict[str, Any], master: Path) -> None:
    """Não deixa um save do catálogo apagar o bloco ResourceVitrine se o payload não o trouxer."""
    if isinstance(data.get("ResourceVitrine"), dict):
        return
    if not master.is_file():
        return
    old = load_plugin_config(master)
    block = old.get("ResourceVitrine")
    if isinstance(block, dict):
        data["ResourceVitrine"] = deepcopy(block)


def propagate_master_catalog(
    cm: "ConfigManager",
    shop: "ShopGlobalConfig",
    *,
    catalog: Optional[Dict[str, Any]] = None,
    asm_cm: Optional["AsmConfigManager"] = None,
    rcon_reload: bool = False,
    write_ui_catalog_to_master: bool = True,
) -> Tuple[List[str], List[str]]:
    """ÚNICO fluxo seguro: catalog.json → config completo por mapa + espelho WEBSTORE/bin.

    - Fonte: sempre ``canonical_master_catalog_path()`` (= CustomShop/catalog.json).
    - NÃO faz reconcile WEBSTORE→mestre (era a principal fonte de poluição/confusão).
    - Em cada mapa: config completo (Items/Kits + Settings/DB/ServerId).
    """
    from .catalog_sync import apply_catalog_sync

    migrate_catalog_to_canonical()
    master = canonical_master_catalog_path()
    shop.catalog_config_path = str(master)
    ok: List[str] = []
    errors: List[str] = []

    if write_ui_catalog_to_master and catalog is not None:
        try:
            master.parent.mkdir(parents=True, exist_ok=True)
            data = extract_shared_catalog_sections(catalog)
            if catalog_entry_total(data) <= 0:
                data = deepcopy(catalog)
            apply_catalog_sync(data)
            n_clean = sanitize_polluted_kit_titles(data)
            preserve_resource_vitrine_block(data, master)
            save_plugin_config(master, data)
            ok.append(f"Catálogo partilhado gravado → {master}")
            if n_clean:
                ok.append(f"Títulos de kits limpos: {n_clean}")
        except Exception as exc:
            return [], [f"Falha ao gravar catalog.json ({master}): {exc}"]

    if not master.is_file():
        return [], [
            f"Mestre inexistente: {master}. "
            "Edite/salve o catálogo nesse caminho fixo antes de propagar."
        ]

    catalog = load_plugin_config(master)
    try:
        from .shop_catalog_import import sanitize_catalog_blueprints

        sanitize_catalog_blueprints(catalog)
    except Exception as exc:
        logger.warning("propagate: sanitize_catalog_blueprints ignorado: %s", exc)

    apply_catalog_sync(catalog)
    n_clean = sanitize_polluted_kit_titles(catalog)
    try:
        save_plugin_config(master, catalog)
        if n_clean:
            ok.append(f"Títulos de kits limpos no mestre: {n_clean}")
    except Exception as exc:
        errors.append(f"mestre ({master}): {exc}")
        return ok, errors

    ni, nk = catalog_entry_counts(catalog)
    ok.append(f"Fonte mestre: {master} ({ni} itens, {nk} kits)")

    ws = push_catalog_to_webstore(master)
    if ws is not None and ws.is_file():
        ok.append(f"WEBSTORE substituída → {ws}")
    else:
        # Dev sem ARKLANDSERVER: ainda tenta espelho local se webstore_data_dir existir
        try:
            dest = webstore_data_dir() / "config.json"
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(master, dest)
            ok.append(f"WEBSTORE/local substituída → {dest}")
        except Exception as exc:
            errors.append(f"WEBSTORE: {exc}")

    bin_copy = _mirror_master_to_bin(master)
    if bin_copy is not None:
        ok.append(f"bin/config.json espelhado → {bin_copy}")

    shrink_err = check_catalog_shrink_guard(catalog, cm, asm_cm=asm_cm)
    if shrink_err:
        errors.append(shrink_err)
        return ok, errors

    website = resolve_plugin_website_url(shop)
    api = resolve_plugin_api_url(shop)
    api_key = resolve_shop_api_key(shop)
    db_settings = build_plugin_database_settings(shop)
    db_ok, db_msg = validate_plugin_database_settings(db_settings)
    if not db_ok:
        # Não bloqueia a cópia do catálogo — só avisa (senão 0 mapas atualizados).
        errors.append(f"AVISO DB (catálogo mesmo assim propagado): {db_msg}")

    catalog_db = catalog.get("Database", {})
    if catalog_db:
        catalog_db = {k: v for k, v in catalog_db.items() if k != "Password"}
        db_settings = {**catalog_db, **db_settings}

    maps_ok = 0
    for kind, srv in iter_shop_servers(cm, asm_cm):
        path_str = (getattr(srv, "customshop_config_path", "") or "").strip()
        if not path_str:
            path_str = default_customshop_path(getattr(srv, "install_dir", ""))
        if not path_str:
            errors.append(f"{getattr(srv, 'name', '')}: sem install_dir / caminho do plugin")
            continue
        plugin_path = Path(path_str)
        try:
            notes = sync_plugin_at_path(
                catalog,
                plugin_path,
                website,
                api,
                api_key,
                db_settings,
                server_name=getattr(srv, "name", "") or "",
                shop=shop,
                srv=srv,
            )
            maps_ok += 1
            for note in notes:
                ok.append(note)
            ok.append(f"Mapa atualizado ← catalog.json: {getattr(srv, 'name', plugin_path)}")
        except Exception as exc:
            errors.append(f"{getattr(srv, 'name', plugin_path)}: {exc}")

    ok.append(f"{maps_ok} mapa(s) atualizado(s) a partir do mestre")

    if rcon_reload:
        errors.append(
            "RCON reload: use o botão «Propagar + Reload RCON» na UI "
            "(requer o objeto app completo)."
        )

    return ok, errors


def _richest_map_catalog_total(
    cm: "ConfigManager",
    asm_cm: Optional["AsmConfigManager"] = None,
) -> int:
    best = 0
    for kind, srv in iter_shop_servers(cm, asm_cm):
        path_str = (getattr(srv, "customshop_config_path", "") or "").strip()
        if not path_str:
            path_str = default_customshop_path(getattr(srv, "install_dir", ""))
        if not path_str:
            continue
        p = Path(path_str)
        if p.is_file():
            best = max(best, catalog_entry_total(load_plugin_config(p)))
    return best


def check_catalog_shrink_guard(
    catalog: Dict[str, Any],
    cm: "ConfigManager",
    asm_cm: Optional["AsmConfigManager"] = None,
) -> Optional[str]:
    """Bloqueia sync que apagaria catálogo nos mapas (mestre muito menor que plugins)."""
    master_total = catalog_entry_total(catalog)
    richest_map = _richest_map_catalog_total(cm, asm_cm)
    if richest_map >= 50 and master_total < max(10, int(richest_map * 0.25)):
        ni, nk = catalog_entry_counts(catalog)
        return (
            f"Sync abortado: catálogo mestre tem apenas {ni} itens e {nk} kits "
            f"(total {master_total}), mas um mapa tem {richest_map} entradas. "
            "Recarregue o catálogo do mapa ou backup antes de sincronizar."
        )
    return None


def check_catalog_shrink_guard_paths(
    catalog: Dict[str, Any],
    map_paths: List[Path] | List[str],
) -> Optional[str]:
    """Shrink guard sem ConfigManager — compara mestre com configs nos caminhos dados."""
    master_total = catalog_entry_total(catalog)
    richest_map = 0
    for raw in map_paths:
        p = Path(raw)
        if p.is_file():
            try:
                richest_map = max(richest_map, catalog_entry_total(load_plugin_config(p)))
            except Exception:
                continue
    if richest_map >= 50 and master_total < max(10, int(richest_map * 0.25)):
        ni, nk = catalog_entry_counts(catalog)
        return (
            f"Sync abortado: catálogo mestre tem apenas {ni} itens e {nk} kits "
            f"(total {master_total}), mas um mapa tem {richest_map} entradas. "
            "Recarregue o catálogo do mapa ou backup antes de sincronizar."
        )
    return None


def looks_like_customshop_catalog(data: Any) -> bool:
    """True se o JSON parece um catálogo CustomShop (Items/ShopItems e/ou Kits)."""
    if not isinstance(data, dict):
        return False
    items = data.get("Items") if isinstance(data.get("Items"), dict) else None
    if items is None and isinstance(data.get("ShopItems"), dict):
        items = data.get("ShopItems")
    kits = data.get("Kits") if isinstance(data.get("Kits"), dict) else None
    return bool(items or kits)


def write_and_propagate_master_catalog(
    catalog: Dict[str, Any],
    *,
    map_targets: Optional[List[Tuple[str, Path]]] = None,
    skip_shrink_guard: bool = False,
) -> Dict[str, Any]:
    """Grava catálogo como mestre canônico e propaga → WEBSTORE + bin + mapas.

    Mesma semântica de ``propagate_master_catalog`` sem precisar de ConfigManager/TEK:
    - Fonte: ``canonical_master_catalog_path()``
    - Sem reconcile WEBSTORE→mestre
    - Em cada mapa: merge preservando ServerId e senha DB válida

    Retorna relatório estruturado com ``stages``, ``maps``, ``notes``, ``errors``.
    """
    from .catalog_sync import apply_catalog_sync

    notes: List[str] = []
    errors: List[str] = []
    stages: List[Dict[str, Any]] = []
    maps_report: List[Dict[str, Any]] = []
    master = canonical_master_catalog_path()
    data = deepcopy(catalog)
    if "ShopItems" in data and "Items" not in data:
        data["Items"] = data.pop("ShopItems")

    try:
        from .shop_catalog_import import sanitize_catalog_blueprints

        sanitize_catalog_blueprints(data)
    except Exception as exc:
        logger.warning("write_and_propagate: sanitize_catalog_blueprints: %s", exc)

    apply_catalog_sync(data)
    n_clean = sanitize_polluted_kit_titles(data)

    targets = list(map_targets or [])
    if not skip_shrink_guard:
        shrink_err = check_catalog_shrink_guard_paths(
            data, [p for _, p in targets]
        )
        if shrink_err:
            stages.append({
                "id": "shrink_guard",
                "label": "Proteção contra catálogo reduzido",
                "status": "fail",
                "detail": shrink_err,
            })
            return {
                "ok": False,
                "master_path": str(master),
                "items": 0,
                "kits": 0,
                "stages": stages,
                "maps": [],
                "notes": [],
                "errors": [shrink_err],
                "kits_sanitized": n_clean,
            }

    ni, nk = 0, 0
    try:
        master.parent.mkdir(parents=True, exist_ok=True)
        save_plugin_config(master, data)
        ni, nk = catalog_entry_counts(data)
        detail = f"{master} ({ni} itens, {nk} kits)"
        if n_clean:
            detail += f"; títulos de kits limpos: {n_clean}"
        notes.append(f"Mestre gravado → {master}")
        notes.append(f"Fonte mestre: {master} ({ni} itens, {nk} kits)")
        if n_clean:
            notes.append(f"Títulos de kits limpos: {n_clean}")
        stages.append({
            "id": "master_written",
            "label": "Mestre gravado",
            "status": "ok",
            "path": str(master),
            "items": ni,
            "kits": nk,
            "detail": detail,
        })
    except Exception as exc:
        err = f"Falha ao gravar mestre ({master}): {exc}"
        stages.append({
            "id": "master_written",
            "label": "Mestre gravado",
            "status": "fail",
            "path": str(master),
            "detail": err,
        })
        return {
            "ok": False,
            "master_path": str(master),
            "items": 0,
            "kits": 0,
            "stages": stages,
            "maps": [],
            "notes": notes,
            "errors": [err],
            "kits_sanitized": n_clean,
        }

    ws_path: Optional[str] = None
    ws = push_catalog_to_webstore(master)
    if ws is not None and ws.is_file():
        ws_path = str(ws)
        notes.append(f"WEBSTORE substituída → {ws}")
        stages.append({
            "id": "webstore",
            "label": "WEBSTORE atualizada",
            "status": "ok",
            "path": ws_path,
            "detail": ws_path,
        })
    else:
        try:
            dest = webstore_data_dir() / "config.json"
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(master, dest)
            ws_path = str(dest)
            notes.append(f"WEBSTORE/local substituída → {dest}")
            stages.append({
                "id": "webstore",
                "label": "WEBSTORE atualizada",
                "status": "ok",
                "path": ws_path,
                "detail": f"cópia local → {ws_path}",
            })
        except Exception as exc:
            err = f"WEBSTORE: {exc}"
            errors.append(err)
            stages.append({
                "id": "webstore",
                "label": "WEBSTORE atualizada",
                "status": "fail",
                "detail": err,
            })

    bin_copy = _mirror_master_to_bin(master)
    if bin_copy is not None:
        notes.append(f"bin/config.json espelhado → {bin_copy}")
        stages.append({
            "id": "bin_mirror",
            "label": "Espelho bin/config.json",
            "status": "ok",
            "path": str(bin_copy),
            "detail": str(bin_copy),
        })
    else:
        stages.append({
            "id": "bin_mirror",
            "label": "Espelho bin/config.json",
            "status": "skipped",
            "detail": "Não aplicável neste ambiente",
        })

    maps_ok = 0
    for label, plugin_path in targets:
        path = Path(plugin_path)
        try:
            if path.resolve() == master.resolve():
                continue
        except OSError:
            if str(path).lower() == str(master).lower():
                continue
        map_label = str(label or path)
        try:
            existing = load_plugin_config(path) if path.is_file() else {}
            merged = merge_catalog_into_plugin_config(data, existing) if existing else deepcopy(data)
            path.parent.mkdir(parents=True, exist_ok=True)
            save_plugin_config(path, merged)
            mi, mk = catalog_entry_counts(merged)
            maps_ok += 1
            notes.append(f"Mapa substituído ← mestre: {map_label}")
            maps_report.append({
                "label": map_label,
                "path": str(path),
                "status": "ok",
                "items": mi,
                "kits": mk,
                "detail": f"gravado ({mi} itens, {mk} kits)",
            })
        except Exception as exc:
            err = f"{map_label}: {exc}"
            errors.append(err)
            maps_report.append({
                "label": map_label,
                "path": str(path),
                "status": "fail",
                "items": 0,
                "kits": 0,
                "detail": str(exc),
                "error": str(exc),
            })

    notes.append(f"{maps_ok} mapa(s) atualizado(s) a partir do mestre")
    maps_fail = sum(1 for m in maps_report if m.get("status") == "fail")
    if maps_report:
        stages.append({
            "id": "maps_written",
            "label": "Configs dos mapas gravados",
            "status": "ok" if maps_fail == 0 else ("partial" if maps_ok else "fail"),
            "detail": f"{maps_ok} ok / {maps_fail} falha(s) / {len(maps_report)} total",
            "maps_ok": maps_ok,
            "maps_fail": maps_fail,
        })
    else:
        stages.append({
            "id": "maps_written",
            "label": "Configs dos mapas gravados",
            "status": "skipped",
            "detail": "Nenhum caminho de plugin de mapa configurado",
        })

    overall_ok = not errors and maps_fail == 0
    return {
        "ok": overall_ok,
        "master_path": str(master),
        "items": ni,
        "kits": nk,
        "stages": stages,
        "maps": maps_report,
        "notes": notes,
        "errors": errors,
        "kits_sanitized": n_clean,
        "maps_updated": maps_ok,
    }


def reload_customshop_via_rcon_from_servers(
    servers: List[Dict[str, Any]],
    *,
    fallback_password: str = "",
    fallback_host: str = "127.0.0.1",
    fallback_port: int = 27020,
) -> Tuple[List[str], List[str], List[str]]:
    """Shop.Reload via RCON a partir de dicts (Web Store / paths) — sem ARKTEKApp.

    Cada entrada pode ter: label/name, rcon_host, rcon_port, rcon_password.
    Retorna (ok, failed, skipped).
    """
    from .rcon_client import RconClient
    from .rcon_util import CUSTOMSHOP_RELOAD_COMMANDS, sanitize_rcon_password

    ok: List[str] = []
    failed: List[str] = []
    skipped: List[str] = []
    commands = list(CUSTOMSHOP_RELOAD_COMMANDS)
    fb_pass = sanitize_rcon_password(fallback_password)

    for srv in servers:
        if not isinstance(srv, dict):
            continue
        name = str(srv.get("label") or srv.get("name") or srv.get("server_id") or "Servidor")
        if srv.get("shop_exclude"):
            skipped.append(f"{name}: excluído da loja")
            continue
        if srv.get("rcon_enabled") is False:
            skipped.append(f"{name}: RCON desativado")
            continue
        rcon_pass = sanitize_rcon_password(
            str(srv.get("rcon_password") or srv.get("admin_password") or fb_pass or "")
        )
        if not rcon_pass:
            skipped.append(f"{name}: senha RCON/admin não definida")
            continue
        port = int(srv.get("rcon_port") or fallback_port or 27020)
        if port <= 0:
            skipped.append(f"{name}: porta RCON inválida")
            continue

        hosts: List[str] = []
        for candidate in ("127.0.0.1", srv.get("rcon_host"), fallback_host):
            h = str(candidate or "").strip()
            if not h or h in ("0.0.0.0",):
                continue
            if h.lower() == "localhost":
                h = "127.0.0.1"
            if h not in hosts:
                hosts.append(h)
        if not hosts:
            hosts = ["127.0.0.1"]

        success = False
        last_err = ""
        for host in hosts:
            client = RconClient(host, port, rcon_pass)
            try:
                client.connect()
                for cmd in commands:
                    cmd_ok, result = client.send_command_with_retry(cmd, retries=3)
                    if cmd_ok:
                        ok.append(f"{name}: {cmd}")
                        success = True
                        break
                    last_err = (result or "").strip()
                if success:
                    break
            except Exception as exc:
                last_err = str(exc)
            finally:
                try:
                    client.disconnect()
                except Exception:
                    pass
        if not success:
            failed.append(f"{name}: {last_err or 'falha no comando RCON'}")

    return ok, failed, skipped


def resolve_webstore_executable() -> Optional[Path]:
    if not getattr(sys, "frozen", False):
        return None
    exe = Path(sys.executable).resolve().parent / "ARKLAND-WebStore.exe"
    return exe if exe.is_file() else None


def build_webstore_launch(shop: "ShopGlobalConfig") -> Tuple[List[str], str, Path]:
    """Retorna (comando, cwd, caminho do log).

    Antes do arranque: garante secret persistente e recupera WEBSTORE/config.json stub.
    """
    data = webstore_data_dir()
    data.mkdir(parents=True, exist_ok=True)
    try:
        resolve_web_secret()
    except Exception as exc:
        logger.warning("resolve_web_secret no launch: %s", exc)
    try:
        master = resolve_persistent_catalog_path(
            getattr(shop, "catalog_config_path", "") or "",
            shop=shop,
        )
        if master.is_file():
            ensure_webstore_catalog_config(master)
    except Exception as exc:
        logger.warning("ensure_webstore_catalog_config no launch: %s", exc)
    log_path = data / "webstore.log"
    ws_exe = resolve_webstore_executable()
    if ws_exe is not None:
        return [str(ws_exe)], str(ws_exe.parent), log_path
    app_py = _ARKSHOP_WEB_DIR / "app.py"
    return [sys.executable, str(app_py)], str(_ARKSHOP_WEB_DIR), log_path


def read_webstore_log_tail(max_lines: int = 6) -> str:
    log_path = webstore_data_dir() / "webstore.log"
    try:
        lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
        return "\n".join(lines[-max_lines:]).strip()
    except Exception:
        return ""


def is_shop_port_open(
    port: int,
    *,
    host: str = "127.0.0.1",
    timeout: float = 0.4,
) -> bool:
    """True se algo responde TCP na porta da loja (ex.: Web Store já em execução)."""
    if port <= 0:
        return False
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def fetch_webstore_version(
    port: int = DEFAULT_SHOP_PORT,
    *,
    host: str = "127.0.0.1",
    timeout: float = 2.0,
) -> Optional[str]:
    """Versão reportada por GET /api/version, ou None se indisponível."""
    if not is_shop_port_open(port, host=host, timeout=min(timeout, 0.5)):
        return None
    url = f"http://{host}:{port}/api/version"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "ARKLAND/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        ver = str(data.get("version") or "").strip()
        return ver or None
    except Exception:
        return None


def webstore_needs_restart(
    port: int,
    expected_version: str,
    *,
    host: str = "127.0.0.1",
) -> bool:
    """True quando a porta responde mas a versão difere (processo stale pós-update)."""
    if not is_shop_port_open(port, host=host):
        return False
    reported = fetch_webstore_version(port, host=host)
    if not reported:
        return True
    return reported != (expected_version or "").strip()


def get_local_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def fetch_public_ip(timeout: int = 6) -> Tuple[bool, str]:
    """Consulta IP público via api.ipify.org. Retorna (ok, ip_ou_erro)."""
    for url in ("https://api.ipify.org", "https://ifconfig.me/ip"):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "ARKLAND/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                ip = resp.read().decode().strip()
                if ip and not ip.startswith("{"):
                    return True, ip
        except Exception:
            continue
    return False, "Não foi possível detectar o IP público."


def normalize_shop_url(url: str) -> str:
    """Normaliza URL da loja (domínio ou endereço completo)."""
    u = (url or "").strip()
    if not u:
        return ""
    if not re.match(r"^https?://", u, re.I):
        u = f"https://{u}"
    return u.rstrip("/")


def effective_shop_public_url(shop: "ShopGlobalConfig") -> str:
    """Domínio público efetivo da loja (configurado ou padrão arkland.com.br)."""
    return normalize_shop_url(getattr(shop, "public_url", "") or "") or DEFAULT_SHOP_PUBLIC_URL


def resolve_central_url(shop: "ShopGlobalConfig") -> str:
    """URL da loja para sync — domínio remoto; não usa IP desta máquina."""
    override = normalize_shop_url((shop.central_url or "").strip())
    if not override and (shop.central_url or "").strip():
        override = (shop.central_url or "").strip().rstrip("/")
    if shop.mode == "client":
        return override or effective_shop_public_url(shop)
    if override:
        return override
    domain = effective_shop_public_url(shop)
    if domain:
        return domain
    host = (shop.host_ip or "").strip()
    if host:
        port = max(1, int(shop.port or DEFAULT_SHOP_PORT))
        return f"http://{host}:{port}"
    return DEFAULT_SHOP_PUBLIC_URL


def resolve_public_shop_url(shop: "ShopGlobalConfig") -> str:
    """URL pública da loja para jogadores (domínio preferido sobre IP)."""
    domain = normalize_shop_url(getattr(shop, "public_url", "") or "")
    if domain:
        return domain
    pub_ip = (shop.public_ip or "").strip()
    if pub_ip:
        port = max(1, int(shop.port or DEFAULT_SHOP_PORT))
        if port == 80:
            return f"http://{pub_ip}"
        if port == 443:
            return f"https://{pub_ip}"
        return f"http://{pub_ip}:{port}"
    return DEFAULT_SHOP_PUBLIC_URL


def resolve_website_url(shop: "ShopGlobalConfig") -> str:
    """URL exibida ao jogador (/shop, Discord, etc.)."""
    pub = resolve_public_shop_url(shop)
    if pub:
        return pub
    if shop.mode == "client":
        client = normalize_shop_url(shop.central_url or "")
        if client:
            return client
    return resolve_central_url(shop)


def _is_ipv4_literal(host: str) -> bool:
    parts = (host or "").strip().split(".")
    if len(parts) != 4:
        return False
    try:
        return all(p.isdigit() and 0 <= int(p) <= 255 for p in parts)
    except ValueError:
        return False


def is_stale_ip_website_url(url: str) -> bool:
    """True quando WebsiteUrl aponta para IP (ex.: http://179.x.x.x:27199)."""
    raw = (url or "").strip()
    if not raw:
        return False
    try:
        parsed = urlparse(raw if "://" in raw else f"http://{raw}")
        host = (parsed.hostname or "").strip()
        return bool(host and _is_ipv4_literal(host))
    except Exception:
        return False


def needs_website_url_fix(current: str, desired: str) -> bool:
    """Decide se WebsiteUrl no disco deve ser sobrescrito pelo domínio público."""
    cur = (current or "").strip()
    des = (desired or "").strip()
    if not des:
        return False
    if not cur:
        return True
    if is_stale_ip_website_url(cur):
        return cur != des
    return False


def resolve_plugin_website_url(shop: "ShopGlobalConfig") -> str:
    """URL gravada em WebsiteUrl do plugin (/shop, mensagens Nuvem no chat).

    Sempre o domínio público efetivo — nunca IP:porta. WebApiUrl continua em LAN no host.
    """
    return effective_shop_public_url(shop)


def resolve_plugin_api_url(shop: "ShopGlobalConfig") -> str:
    """URL HTTP que o CustomShop.dll usa para a API da web store.

    Modo Host: plugins na LAN usam IP:porta da loja — entrega não depende do
    domínio público (ex.: Cloudflare Tunnel). Modo Cliente: aponta para a loja remota.
    """
    if (shop.mode or "client") == "client":
        domain = effective_shop_public_url(shop)
        if domain:
            return domain
        client = normalize_shop_url((shop.central_url or "").strip())
        if client:
            return client
        return resolve_central_url(shop)

    host = (shop.host_ip or "").strip()
    port = max(1, int(shop.port or DEFAULT_SHOP_PORT))
    if host:
        return f"http://{host}:{port}"
    return f"http://127.0.0.1:{port}"


def shop_access_urls(shop: "ShopGlobalConfig") -> dict[str, str]:
    """Retorna URLs de acesso para exibição na UI."""
    port = max(1, int(shop.port or DEFAULT_SHOP_PORT))
    lan_ip = (shop.host_ip or "").strip()
    pub_ip = (shop.public_ip or "").strip()
    domain = effective_shop_public_url(shop)
    shop_url = resolve_website_url(shop)
    lan_url = f"http://{lan_ip}:{port}" if lan_ip else ""
    if pub_ip:
        if port in (80, 443):
            remote_public_url = f"{'https' if port == 443 else 'http'}://{pub_ip}"
        else:
            remote_public_url = f"http://{pub_ip}:{port}"
    else:
        remote_public_url = ""
    return {
        "lan_ip": lan_ip,
        "public_ip": pub_ip,
        "lan_url": lan_url,
        "remote_public_url": remote_public_url,
        "public_url": domain,
        "shop_url": shop_url,
        "central": resolve_central_url(shop),
        "plugin_api": resolve_plugin_api_url(shop),
        "plugin_website": resolve_plugin_website_url(shop),
        "remote": shop.mode == "client",
    }


def slugify_server_id(name: str, srv_id: str) -> str:
    base = (name or srv_id or "server").strip().lower()
    slug = re.sub(r"[^a-z0-9]+", "_", base).strip("_")
    return slug[:48] or srv_id[:8]


def customshop_plugin_dir(install_dir: str) -> Path:
    p = Path(install_dir)
    if p.name.lower() == "customshop":
        return p
    return (
        p
        / "ShooterGame"
        / "Binaries"
        / "Win64"
        / "ArkApi"
        / "Plugins"
        / "CustomShop"
    )


def customdino_plugin_dir(install_dir: str) -> Path:
    return (
        Path(install_dir)
        / "ShooterGame"
        / "Binaries"
        / "Win64"
        / "ArkApi"
        / "Plugins"
        / "CustomDinoDeliver"
    )


def arkplayer_plugin_dir(install_dir: str) -> Path:
    return (
        Path(install_dir)
        / "ShooterGame"
        / "Binaries"
        / "Win64"
        / "ArkApi"
        / "Plugins"
        / "ArkPlayer"
    )


def arkeventhunt_plugin_dir(install_dir: str) -> Path:
    return (
        Path(install_dir)
        / "ShooterGame"
        / "Binaries"
        / "Win64"
        / "ArkApi"
        / "Plugins"
        / "ArkEventHunt"
    )


def engramlevel_plugin_dir(install_dir: str) -> Path:
    return (
        Path(install_dir)
        / "ShooterGame"
        / "Binaries"
        / "Win64"
        / "ArkApi"
        / "Plugins"
        / "EngramLevel"
    )


def fazendarecursos_plugin_dir(install_dir: str) -> Path:
    return (
        Path(install_dir)
        / "ShooterGame"
        / "Binaries"
        / "Win64"
        / "ArkApi"
        / "Plugins"
        / "FazendaRecursos"
    )


def permissions_plugin_dir(install_dir: str) -> Path:
    return (
        Path(install_dir)
        / "ShooterGame"
        / "Binaries"
        / "Win64"
        / "ArkApi"
        / "Plugins"
        / "Permissions"
    )


def chatarkland_plugin_dir(install_dir: str) -> Path:
    """Retorna a pasta oficial do Chat Arkland no servidor ARK."""
    return (
        Path(install_dir)
        / "ShooterGame"
        / "Binaries"
        / "Win64"
        / "ArkApi"
        / "Plugins"
        / "ChatArkland"
    )


def default_permissions_config_path(install_dir: str) -> str:
    if not install_dir or not install_dir.strip():
        return ""
    return str(permissions_plugin_dir(install_dir) / "config.json")


def permissions_dll_installed(install_dir: str) -> bool:
    if not install_dir or not install_dir.strip():
        return False
    return (permissions_plugin_dir(install_dir) / "Permissions.dll").is_file()


def _default_permissions_template() -> Path:
    if getattr(sys, "frozen", False):
        bundled = Path(sys._MEIPASS) / "Permissions" / "configs" / "config.json"  # type: ignore[attr-defined]
        if bundled.is_file():
            return bundled
    return _PERM_CONFIG_TEMPLATE if _PERM_CONFIG_TEMPLATE.is_file() else _PERM_CONFIG_TEMPLATE


def server_win64_dir(install_dir: str) -> Path:
    return Path(install_dir) / "ShooterGame" / "Binaries" / "Win64"


_WIN64_RUNTIME_DLLS = ("libmariadb.dll", "z.dll")


def default_customshop_path(install_dir: str) -> str:
    if not install_dir or not install_dir.strip():
        return ""
    return str(customshop_plugin_dir(install_dir) / "config.json")


def default_customdino_path(install_dir: str) -> str:
    if not install_dir or not install_dir.strip():
        return ""
    return str(customdino_plugin_dir(install_dir) / "config.json")


def default_arkplayer_path(install_dir: str) -> str:
    if not install_dir or not install_dir.strip():
        return ""
    return str(arkplayer_plugin_dir(install_dir) / "config.json")


def default_arkeventhunt_path(install_dir: str) -> str:
    if not install_dir or not install_dir.strip():
        return ""
    return str(arkeventhunt_plugin_dir(install_dir) / "config.json")


def bundled_customshop_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS) / "plugins"  # type: ignore[attr-defined]
    return _DEV_BIN_DIR


def bundled_customshop_files() -> Dict[str, Path]:
    """Localiza DLLs do CustomShop no bundle PyInstaller, bin/ do projeto ou MariaDB portable."""
    candidates: list[Path] = [bundled_customshop_root(), _DEV_BIN_DIR]
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / "plugins")

    found: Dict[str, Path] = {}
    for name in _CUSTOMSHOP_DLLS:
        for root in candidates:
            p = root / name
            if p.is_file():
                found[name] = p
                break

    if "libmariadb.dll" not in found:
        try:
            from .pages.db_local_server import DbLocalServer

            mariadb_bin = DbLocalServer().mysqld_exe.parent
            lm = mariadb_bin / "libmariadb.dll"
            if lm.is_file():
                found["libmariadb.dll"] = lm
        except Exception:
            pass

    return found


def bundled_customdino_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS) / "plugins"  # type: ignore[attr-defined]
    return _DEV_DINO_BIN_DIR


def bundled_customdino_files() -> Dict[str, Path]:
    """Localiza CustomDinoDeliver.dll no bundle PyInstaller ou bin/ do projeto."""
    candidates: list[Path] = [bundled_customdino_root(), _DEV_DINO_BIN_DIR]
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / "plugins")

    found: Dict[str, Path] = {}
    for name in _CUSTOMDINO_DLLS:
        for root in candidates:
            p = root / name
            if p.is_file():
                found[name] = p
                break
    return found


def _default_customdino_config_template() -> Path:
    """Resolve the safe default config from a frozen bundle or source tree."""
    if getattr(sys, "frozen", False):
        meipass = Path(sys._MEIPASS)  # type: ignore[attr-defined]
        bundled = meipass / "plugins" / "customdino" / "config.json"
        if bundled.is_file():
            return bundled
    for candidate in (_DEFAULT_DINO_CONFIG, _DEV_DINO_BIN_DIR / "config.json"):
        if candidate.is_file():
            return candidate
    return _DEFAULT_DINO_CONFIG


def is_customdino_installed(install_dir: str) -> bool:
    if not install_dir or not install_dir.strip():
        return False
    return (customdino_plugin_dir(install_dir) / "CustomDinoDeliver.dll").is_file()


def deploy_customdino_dll_to_server(
    install_dir: str,
    *,
    overwrite: bool = True,
) -> Tuple[List[str], List[str]]:
    """Copia CustomDinoDeliver.dll (e PluginInfo) do bundle para o servidor.

    overwrite=True: sempre sobrescreve (instalação / sync após update do app).
    overwrite=False: mantém DLL existente, salvo se o bundle for mais novo.
    """
    ok: List[str] = []
    notes: List[str] = []

    if not install_dir or not install_dir.strip():
        return ok, ["install_dir vazio"]

    root = Path(install_dir)
    if not root.is_dir():
        return ok, [f"pasta não encontrada: {install_dir}"]

    bundled = bundled_customdino_files()
    if "CustomDinoDeliver.dll" not in bundled:
        return ok, [
            "CustomDinoDeliver.dll não encontrado no bundle do app — "
            "compile plugin/CustomDinoDeliver ou reinstale o ARKLAND Multi"
        ]

    dest = customdino_plugin_dir(install_dir)
    dest.mkdir(parents=True, exist_ok=True)

    for name, src in bundled.items():
        target = dest / name
        src_mtime = _path_mtime(src)
        dest_mtime = _path_mtime(target)
        should_copy = (
            overwrite
            or not target.is_file()
            or src_mtime > dest_mtime + 0.001
        )
        if not should_copy:
            ok.append(f"{name} (já atualizada)")
            continue
        try:
            shutil.copy2(src, target)
            ok.append(f"{name} → Plugins/CustomDinoDeliver/")
        except OSError as exc:
            notes.append(
                f"{name} não copiada — pare o servidor ARK se estiver online: {exc}"
            )

    info_ok, info_notes = _copy_bundled_plugin_info(
        "CustomDinoDeliver", dest, overwrite=overwrite,
    )
    ok.extend(info_ok)
    notes.extend(info_notes)

    return ok, notes


def install_customdino_to_server(
    install_dir: str,
    *,
    overwrite_dlls: bool = True,
) -> Tuple[List[str], List[str]]:
    """Copia CustomDinoDeliver.dll + PluginInfo/config padrão."""
    ok: List[str] = []
    notes: List[str] = []

    if not install_dir or not install_dir.strip():
        return ok, ["install_dir vazio"]

    root = Path(install_dir)
    if not root.is_dir():
        return ok, [f"pasta não encontrada: {install_dir}"]

    deployed, deploy_notes = deploy_customdino_dll_to_server(
        install_dir, overwrite=overwrite_dlls,
    )
    ok.extend(deployed)
    notes.extend(deploy_notes)
    if not deployed and deploy_notes:
        return ok, notes

    dest = customdino_plugin_dir(install_dir)

    cfg_dest = dest / "config.json"
    if not cfg_dest.is_file():
        template = _default_customdino_config_template()
        if template.is_file():
            shutil.copy2(template, cfg_dest)
            ok.append("config.json (padrão)")
        else:
            notes.append("config.json padrão não encontrado no app")

    return ok, notes


def bundled_arkplayer_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS) / "plugins"  # type: ignore[attr-defined]
    return _DEV_ARKPLAYER_BIN_DIR


def bundled_arkplayer_files() -> Dict[str, Path]:
    """Localiza ArkPlayer.dll no bundle PyInstaller ou bin/ do projeto."""
    candidates: list[Path] = [bundled_arkplayer_root(), _DEV_ARKPLAYER_BIN_DIR]
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / "plugins")

    found: Dict[str, Path] = {}
    for name in _ARKPLAYER_DLLS:
        for root in candidates:
            p = root / name
            if p.is_file():
                found[name] = p
                break
    return found


def _default_arkplayer_config_template() -> Path:
    """Template config.json do ArkPlayer (PyInstaller bundle ou repo).

    Não sobrescreve config existente no servidor — só resolve a origem do
    ficheiro padrão a copiar quando o destino ainda não tem config.json.
    """
    if getattr(sys, "frozen", False):
        meipass = Path(sys._MEIPASS)  # type: ignore[attr-defined]
        for candidate in (
            meipass / "plugins" / "arkplayer" / "config.json",
            meipass / "plugins" / "config.json",
        ):
            if candidate.is_file():
                return candidate
    for candidate in (
        _DEFAULT_ARKPLAYER_CONFIG,
        _PROJECT_ROOT / "plugin" / "ArkPlayer" / "config.json",
        _DEV_ARKPLAYER_BIN_DIR / "config.json",
    ):
        if candidate.is_file():
            return candidate
    return _DEFAULT_ARKPLAYER_CONFIG


def is_arkplayer_installed(install_dir: str) -> bool:
    if not install_dir or not install_dir.strip():
        return False
    return (arkplayer_plugin_dir(install_dir) / "ArkPlayer.dll").is_file()


def deploy_arkplayer_dll_to_server(
    install_dir: str,
    *,
    overwrite: bool = True,
) -> Tuple[List[str], List[str]]:
    """Copia ArkPlayer.dll (e PluginInfo) do bundle para o servidor."""
    ok: List[str] = []
    notes: List[str] = []

    if not install_dir or not install_dir.strip():
        return ok, ["install_dir vazio"]

    root = Path(install_dir)
    if not root.is_dir():
        return ok, [f"pasta não encontrada: {install_dir}"]

    bundled = bundled_arkplayer_files()
    if "ArkPlayer.dll" not in bundled:
        return ok, [
            "ArkPlayer.dll não encontrado no bundle do app — "
            "compile plugin/ArkPlayer ou reinstale o ARKLAND Multi"
        ]

    dest = arkplayer_plugin_dir(install_dir)
    dest.mkdir(parents=True, exist_ok=True)

    for name, src in bundled.items():
        target = dest / name
        src_mtime = _path_mtime(src)
        dest_mtime = _path_mtime(target)
        should_copy = (
            overwrite
            or not target.is_file()
            or src_mtime > dest_mtime + 0.001
        )
        if not should_copy:
            ok.append(f"{name} (já atualizada)")
            continue
        try:
            shutil.copy2(src, target)
            ok.append(f"{name} → Plugins/ArkPlayer/")
        except OSError as exc:
            notes.append(
                f"{name} não copiada — pare o servidor ARK se estiver online: {exc}"
            )

    info_ok, info_notes = _copy_bundled_plugin_info(
        "ArkPlayer", dest, overwrite=overwrite,
    )
    ok.extend(info_ok)
    notes.extend(info_notes)

    return ok, notes


def install_arkplayer_to_server(
    install_dir: str,
    *,
    overwrite_dlls: bool = True,
) -> Tuple[List[str], List[str]]:
    """Copia ArkPlayer.dll + PluginInfo/config padrão (sem sobrescrever config)."""
    ok: List[str] = []
    notes: List[str] = []

    if not install_dir or not install_dir.strip():
        return ok, ["install_dir vazio"]

    root = Path(install_dir)
    if not root.is_dir():
        return ok, [f"pasta não encontrada: {install_dir}"]

    deployed, deploy_notes = deploy_arkplayer_dll_to_server(
        install_dir, overwrite=overwrite_dlls,
    )
    ok.extend(deployed)
    notes.extend(deploy_notes)
    if not deployed and deploy_notes:
        return ok, notes

    dest = arkplayer_plugin_dir(install_dir)

    cfg_dest = dest / "config.json"
    if cfg_dest.is_file():
        ok.append("config.json (já presente)")
    else:
        template = _default_arkplayer_config_template()
        if template.is_file():
            try:
                shutil.copy2(template, cfg_dest)
                ok.append("config.json (padrão)")
            except OSError as exc:
                notes.append(f"config.json não copiado: {exc}")
        else:
            notes.append(
                "config.json padrão não encontrado no app — "
                "copie plugin/ArkPlayer/configs/config.json para "
                "ArkApi/Plugins/ArkPlayer/config.json"
            )

    # Aviso se PlayerUtilities antigo ainda estiver presente
    pu_dll = (
        Path(install_dir)
        / "ShooterGame"
        / "Binaries"
        / "Win64"
        / "ArkApi"
        / "Plugins"
        / "PlayerUtilities"
        / "PlayerUtilities.dll"
    )
    if pu_dll.is_file():
        notes.append(
            "PlayerUtilities.dll ainda presente — remova ArkApi/Plugins/PlayerUtilities/ "
            "para evitar conflito de comandos"
        )

    return ok, notes


def bundled_arkeventhunt_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS) / "plugins"  # type: ignore[attr-defined]
    return _DEV_ARKEVENTHUNT_BIN_DIR


def bundled_arkeventhunt_files() -> Dict[str, Path]:
    """Localiza ArkEventHunt.dll no bundle PyInstaller ou bin/ do projeto."""
    candidates: list[Path] = [bundled_arkeventhunt_root(), _DEV_ARKEVENTHUNT_BIN_DIR]
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / "plugins")

    found: Dict[str, Path] = {}
    for name in _ARKEVENTHUNT_DLLS:
        for root in candidates:
            p = root / name
            if p.is_file():
                found[name] = p
                break
    return found


def _default_arkeventhunt_config_template() -> Path:
    """Template config.json do ArkEventHunt (PyInstaller bundle ou repo)."""
    if getattr(sys, "frozen", False):
        meipass = Path(sys._MEIPASS)  # type: ignore[attr-defined]
        for candidate in (
            meipass / "plugins" / "arkeventhunt" / "config.json",
            meipass / "plugins" / "config.json",
        ):
            if candidate.is_file():
                return candidate
    for candidate in (
        _DEFAULT_ARKEVENTHUNT_CONFIG,
        _PROJECT_ROOT / "plugin" / "ArkEventHunt" / "config.json",
        _DEV_ARKEVENTHUNT_BIN_DIR / "config.json",
    ):
        if candidate.is_file():
            return candidate
    return _DEFAULT_ARKEVENTHUNT_CONFIG


def is_arkeventhunt_installed(install_dir: str) -> bool:
    if not install_dir or not install_dir.strip():
        return False
    return (arkeventhunt_plugin_dir(install_dir) / "ArkEventHunt.dll").is_file()


def deploy_arkeventhunt_dll_to_server(
    install_dir: str,
    *,
    overwrite: bool = True,
) -> Tuple[List[str], List[str]]:
    """Copia ArkEventHunt.dll (e PluginInfo) do bundle para o servidor."""
    ok: List[str] = []
    notes: List[str] = []

    if not install_dir or not install_dir.strip():
        return ok, ["install_dir vazio"]

    root = Path(install_dir)
    if not root.is_dir():
        return ok, [f"pasta não encontrada: {install_dir}"]

    bundled = bundled_arkeventhunt_files()
    if "ArkEventHunt.dll" not in bundled:
        return ok, [
            "ArkEventHunt.dll não encontrado no bundle do app — "
            "compile plugin/ArkEventHunt ou reinstale o ARKLAND Multi"
        ]

    dest = arkeventhunt_plugin_dir(install_dir)
    dest.mkdir(parents=True, exist_ok=True)

    for name, src in bundled.items():
        target = dest / name
        src_mtime = _path_mtime(src)
        dest_mtime = _path_mtime(target)
        should_copy = (
            overwrite
            or not target.is_file()
            or src_mtime > dest_mtime + 0.001
        )
        if not should_copy:
            ok.append(f"{name} (já atualizada)")
            continue
        try:
            shutil.copy2(src, target)
            ok.append(f"{name} → Plugins/ArkEventHunt/")
        except OSError as exc:
            notes.append(
                f"{name} não copiada — pare o servidor ARK se estiver online: {exc}"
            )

    info_ok, info_notes = _copy_bundled_plugin_info(
        "ArkEventHunt", dest, overwrite=overwrite,
    )
    ok.extend(info_ok)
    notes.extend(info_notes)

    return ok, notes


def install_arkeventhunt_to_server(
    install_dir: str,
    *,
    overwrite_dlls: bool = True,
) -> Tuple[List[str], List[str]]:
    """Copia ArkEventHunt.dll + PluginInfo/config padrão (sem sobrescrever config)."""
    ok: List[str] = []
    notes: List[str] = []

    if not install_dir or not install_dir.strip():
        return ok, ["install_dir vazio"]

    root = Path(install_dir)
    if not root.is_dir():
        return ok, [f"pasta não encontrada: {install_dir}"]

    deployed, deploy_notes = deploy_arkeventhunt_dll_to_server(
        install_dir, overwrite=overwrite_dlls,
    )
    ok.extend(deployed)
    notes.extend(deploy_notes)
    if not deployed and deploy_notes:
        return ok, notes

    dest = arkeventhunt_plugin_dir(install_dir)

    cfg_dest = dest / "config.json"
    if cfg_dest.is_file():
        ok.append("config.json (já presente)")
    else:
        template = _default_arkeventhunt_config_template()
        if template.is_file():
            try:
                shutil.copy2(template, cfg_dest)
                ok.append("config.json (padrão)")
            except OSError as exc:
                notes.append(f"config.json não copiado: {exc}")
        else:
            notes.append(
                "config.json padrão não encontrado no app — "
                "copie plugin/ArkEventHunt/configs/config.json para "
                "ArkApi/Plugins/ArkEventHunt/config.json"
            )

    return ok, notes


def bundled_engramlevel_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS) / "plugins"  # type: ignore[attr-defined]
    return _DEV_ENGRAMLEVEL_BIN_DIR


def bundled_engramlevel_files() -> Dict[str, Path]:
    """Localiza EngramLevel.dll no bundle PyInstaller ou bin/ do projeto."""
    candidates: list[Path] = [bundled_engramlevel_root(), _DEV_ENGRAMLEVEL_BIN_DIR]
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / "plugins")

    found: Dict[str, Path] = {}
    for name in _ENGRAMLEVEL_DLLS:
        for root in candidates:
            p = root / name
            if p.is_file():
                found[name] = p
                break
    return found


def bundled_fazendarecursos_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS) / "plugins" / "fazenda"  # type: ignore[attr-defined]
    return _DEV_FARM_BIN_DIR


def bundled_fazendarecursos_files() -> Dict[str, Path]:
    candidates: list[Path] = [bundled_fazendarecursos_root(), _DEV_FARM_BIN_DIR]
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / "plugins" / "fazenda")
    found: Dict[str, Path] = {}
    for name in _FARM_DLLS:
        for root in candidates:
            candidate = root / name
            if candidate.is_file():
                found[name] = candidate
                break
    return found


def _default_fazendarecursos_config_template() -> Path:
    if getattr(sys, "frozen", False):
        candidate = Path(sys._MEIPASS) / "plugins" / "fazenda" / "config.json"  # type: ignore[attr-defined]
        if candidate.is_file():
            return candidate
    return _DEFAULT_FARM_CONFIG


def install_fazendarecursos_to_server(
    install_dir: str,
    *,
    overwrite_dlls: bool = True,
    server_id: str = "default",
    share_key: str = "",
) -> Tuple[List[str], List[str]]:
    """Instala FazendaRecursos e dependencias, preservando config.json existente."""
    ok: List[str] = []
    notes: List[str] = []
    if not install_dir or not install_dir.strip():
        return ok, ["install_dir vazio"]
    if not Path(install_dir).is_dir():
        return ok, [f"pasta nao encontrada: {install_dir}"]

    bundled = bundled_fazendarecursos_files()
    if "FazendaRecursos.dll" not in bundled:
        return ok, ["FazendaRecursos.dll nao encontrado no bundle do app"]
    dest = fazendarecursos_plugin_dir(install_dir)
    dest.mkdir(parents=True, exist_ok=True)
    for name in _FARM_DLLS:
        source = bundled.get(name)
        if source is None:
            if name == "FazendaRecursos.dll":
                notes.append(f"{name} ausente no bundle")
            continue
        target = dest / name
        if target.is_file() and not overwrite_dlls:
            ok.append(f"{name} (ja existia)")
            continue
        try:
            shutil.copy2(source, target)
            ok.append(f"{name} -> Plugins/FazendaRecursos/")
            if name in ("libmysql.dll", "z.dll"):
                win64 = server_win64_dir(install_dir)
                win64.mkdir(parents=True, exist_ok=True)
                win64_target = win64 / name
                if overwrite_dlls or not win64_target.is_file():
                    shutil.copy2(source, win64_target)
                ok.append(f"{name} -> Win64/")
        except OSError as exc:
            notes.append(f"{name} nao copiada; pare o servidor ARK se estiver online: {exc}")

    info_ok, info_notes = _copy_bundled_plugin_info("FazendaRecursos", dest, overwrite=overwrite_dlls)
    ok.extend(info_ok)
    notes.extend(info_notes)

    # ArkApi treats every immediate subdirectory of Plugins as a plugin. Keep
    # support files/backups outside that scan root, retaining their contents.
    notes.extend(_relocate_arkapi_support_directories(install_dir))

    config_path = dest / "config.json"
    if config_path.is_file():
        ok.append("config.json (preservado)")
    else:
        template = _default_fazendarecursos_config_template()
        if not template.is_file():
            notes.append("config.json template da Fazenda ausente no bundle")
        else:
            try:
                data = json.loads(template.read_text(encoding="utf-8-sig"))
                farm = data.setdefault("FazendaRecursos", {})
                key = (share_key or slugify_server_id("", server_id)).strip()[:64]
                farm["ServerId"] = (server_id or "default")[:64]
                farm["FarmShareKey"] = key or "default"
                config_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                ok.append("config.json (novo, com identificadores do servidor)")
            except (OSError, json.JSONDecodeError, TypeError) as exc:
                notes.append(f"config.json nao criado: {exc}")
    return ok, notes


def _relocate_arkapi_support_directories(install_dir: str) -> List[str]:
    """Move known non-plugin folders out of ArkApi/Plugins without deleting data."""
    plugins = Path(install_dir) / "ShooterGame" / "Binaries" / "Win64" / "ArkApi" / "Plugins"
    if not plugins.is_dir():
        return []
    support_root = plugins.parent / "SupportFiles"
    moved: List[str] = []
    for name in ("migrations", "_FazendaRecursos-backups"):
        source = plugins / name
        if not source.is_dir() or (source / f"{name}.dll").is_file():
            continue
        destination = support_root / name
        suffix = 1
        while destination.exists():
            destination = support_root / f"{name}-{suffix}"
            suffix += 1
        try:
            support_root.mkdir(parents=True, exist_ok=True)
            shutil.move(str(source), str(destination))
            moved.append(f"Pasta auxiliar {name} movida para ArkApi/SupportFiles/{destination.name} (conteúdo preservado)")
        except OSError as exc:
            moved.append(f"Pasta auxiliar {name} continua em ArkApi/Plugins; não foi possível movê-la: {exc}")
    return moved


def install_fazendarecursos_all(
    cm: "ConfigManager",
    asm_cm: Optional["AsmConfigManager"] = None,
    *,
    overwrite_dlls: bool = True,
) -> Tuple[List[str], List[str]]:
    ok: List[str] = []
    errors: List[str] = []
    for _kind, srv in iter_shop_servers(cm, asm_cm):
        name = getattr(srv, "name", "") or getattr(srv, "id", "Servidor")
        installed, notes = install_fazendarecursos_to_server(
            getattr(srv, "install_dir", ""),
            overwrite_dlls=overwrite_dlls,
            server_id=slugify_server_id(name, str(getattr(srv, "id", ""))),
        )
        if installed:
            ok.append(f"{name}: {', '.join(installed[:4])}")
        if notes:
            errors.append(f"{name}: {'; '.join(notes)}")
    return ok, errors


def _selected_server_is_stopped(install_dir: Path) -> tuple[bool, str | None]:
    """Return whether no ShooterGameServer process runs from ``install_dir``.

    Native plugin DLLs are locked while the selected map is running and the UI
    state can be stale after a server was started outside the manager, so
    installers refuse to replace files until this check succeeds.
    """
    try:
        import psutil
    except ImportError:
        return False, "psutil indisponível; não foi possível conferir se o servidor está parado."

    expected = (install_dir / "ShooterGame" / "Binaries" / "Win64").resolve()
    try:
        for process in psutil.process_iter(["name", "exe"]):
            try:
                name = str(process.info.get("name") or "").casefold()
                if name != "shootergameserver.exe":
                    continue
                executable = process.info.get("exe")
                if not executable:
                    return False, "Não foi possível conferir o caminho de um servidor ativo; confira os processos antes de instalar."
                if Path(executable).resolve().parent == expected:
                    return False, "Pare somente o servidor selecionado antes de instalar ou substituir a DLL."
            except (psutil.NoSuchProcess, psutil.ZombieProcess):
                continue
            except psutil.AccessDenied:
                return False, "Sem acesso para conferir os processos do servidor; abra o gerenciador como administrador."
    except Exception as exc:
        return False, f"Falha ao verificar o estado do servidor: {exc}"
    return True, None


def bundled_moderation_files() -> Dict[str, Path]:
    """Localiza Moderation.dll no bundle PyInstaller ou bin/ do projeto."""
    candidates: list[Path] = [_DEV_MODERATION_BIN_DIR]
    if getattr(sys, "frozen", False):
        candidates.insert(0, Path(sys._MEIPASS) / "plugins" / "moderation")  # type: ignore[attr-defined]  # PyInstaller runtime attribute
        candidates.append(Path(sys.executable).resolve().parent / "plugins" / "moderation")

    found: Dict[str, Path] = {}
    for name in _MODERATION_DLLS:
        for root in candidates:
            path = root / name
            if path.is_file():
                found[name] = path
                break
    return found


def _default_moderation_config_template() -> Path:
    """Resolve Moderation's default config from the app bundle or source tree."""
    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        candidates.extend((
            Path(sys._MEIPASS) / "plugins" / "moderation" / "config.json",  # type: ignore[attr-defined]  # PyInstaller runtime attribute
            Path(sys.executable).resolve().parent / "plugins" / "moderation" / "config.json",
        ))
    candidates.append(_DEFAULT_MODERATION_CONFIG)
    return next((path for path in candidates if path.is_file()), _DEFAULT_MODERATION_CONFIG)


def _install_native_service(
    install_dir: str,
    plugin_name: str,
    *,
    files: Dict[str, Path],
    config_template: Path,
    overwrite_dlls: bool,
    config_values: Dict[str, Dict[str, Any]],
) -> Tuple[List[str], List[str]]:
    """Install one native plugin, preserving its configuration and runtime files.

    Refuses to run while the selected server is active, backs up replaced
    binaries under ``ArkApi/Backups/<plugin>/<timestamp>`` and restores them if
    the copy fails. ``config.json`` is created only when absent.
    """
    if not install_dir or not install_dir.strip() or not Path(install_dir).is_dir():
        return [], ["Diretório do servidor inválido."]
    stopped, reason = _selected_server_is_stopped(Path(install_dir))
    if not stopped:
        return [], [reason or "Não foi possível confirmar que o servidor está parado."]
    dll_name = plugin_name + ".dll"
    info = bundled_plugin_info_path(plugin_name)
    if dll_name not in files or not info or not info.is_file() or not config_template.is_file():
        return [], [f"Pacote de {plugin_name} incompleto: DLL, PluginInfo ou configuração ausente."]
    dest = Path(install_dir) / "ShooterGame" / "Binaries" / "Win64" / "ArkApi" / "Plugins" / plugin_name
    dest.mkdir(parents=True, exist_ok=True)
    backup: Path | None = None
    ok: List[str] = []
    try:
        if (dest / dll_name).exists():
            from datetime import datetime, timezone

            stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
            backup = dest.parent.parent / "Backups" / plugin_name / stamp
            backup.mkdir(parents=True)
            for name in (*files, "PluginInfo.json", "config.json"):
                if (dest / name).is_file():
                    shutil.copy2(dest / name, backup / name)
        config = dest / "config.json"
        if not config.exists():
            data = json.loads(config_template.read_text(encoding="utf-8-sig"))
            for section, values in config_values.items():
                data.setdefault(section, {}).update(values)
            with config.open("x", encoding="utf-8") as output:
                output.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
            ok.append("config.json criado")
        else:
            ok.append("config.json preservado")
        # Support files first, primary DLL last.
        for name in sorted(files, key=lambda item: item == dll_name):
            if overwrite_dlls or not (dest / name).is_file():
                shutil.copy2(files[name], dest / name)
            ok.append(name)
        if overwrite_dlls or not (dest / "PluginInfo.json").is_file():
            shutil.copy2(info, dest / "PluginInfo.json")
        ok.append("PluginInfo.json")
        return ok, []
    except (OSError, ValueError, TypeError) as exc:
        if backup:
            for name in (*files, "PluginInfo.json"):
                if (backup / name).is_file():
                    shutil.copy2(backup / name, dest / name)
        return [], [f"Instalação não concluída: {exc}"]


def install_moderation_to_server(
    install_dir: str,
    *,
    overwrite_dlls: bool = True,
) -> Tuple[List[str], List[str]]:
    """Instala/atualiza Moderation com o servidor parado, sem sobrescrever config existente."""
    return _install_native_service(
        install_dir,
        "Moderation",
        files=bundled_moderation_files(),
        config_template=_default_moderation_config_template(),
        overwrite_dlls=overwrite_dlls,
        config_values={},
    )


def install_moderation_all(
    cm: "ConfigManager",
    asm_cm: Optional["AsmConfigManager"] = None,
    *,
    overwrite_dlls: bool = True,
) -> Tuple[List[str], List[str]]:
    """Instala ou atualiza Moderation em todos os servidores cadastrados."""
    ok: List[str] = []
    errors: List[str] = []
    for _kind, srv in iter_shop_servers(cm, asm_cm):
        name = getattr(srv, "name", "") or getattr(srv, "id", "")
        if not getattr(srv, "install_dir", ""):
            errors.append(f"{name}: sem install_dir")
            continue
        copied, notes = install_moderation_to_server(
            srv.install_dir,
            overwrite_dlls=overwrite_dlls,
        )
        if not copied and notes:
            errors.append(f"{name}: {'; '.join(notes)}")
            continue
        detail = ", ".join(copied[:4])
        warn = f" — {'; '.join(notes)}" if notes else ""
        ok.append(f"{name}: {detail}{warn}")
    return ok, errors


def bundled_chatarkland_files() -> Dict[str, Path]:
    """Localiza os artefatos do Chat Arkland no bundle ou no checkout."""
    candidates: list[Path] = [_DEV_CHATARKLAND_BIN_DIR]
    if getattr(sys, "frozen", False):
        candidates.insert(0, Path(sys._MEIPASS) / "plugins" / "chatarkland")  # type: ignore[attr-defined]
        candidates.append(Path(sys.executable).resolve().parent / "plugins" / "chatarkland")
    found: Dict[str, Path] = {}
    for name in _CHATARKLAND_DLLS:
        for root in candidates:
            path = root / name
            if path.is_file():
                found[name] = path
                break
    return found


def _default_chatarkland_config_template() -> Path:
    """Resolve ChatArkland's default config from the app bundle or source tree."""
    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        candidates.extend((
            Path(sys._MEIPASS) / "plugins" / "chatarkland" / "config.json",  # type: ignore[attr-defined]
            Path(sys.executable).resolve().parent / "plugins" / "chatarkland" / "config.json",
        ))
    candidates.extend((
        _DEFAULT_CHATARKLAND_CONFIG,
        _DEV_CHATARKLAND_BIN_DIR / "config.json",
    ))
    return next((path for path in candidates if path.is_file()), _DEFAULT_CHATARKLAND_CONFIG)


def install_chatarkland_to_server(
    install_dir: str,
    *,
    overwrite_dlls: bool = True,
    server_key: str = "",
    shop: Optional["ShopGlobalConfig"] = None,
) -> Tuple[List[str], List[str]]:
    """Instala/atualiza Chat Arkland preservando config.json existente.

    When ``server_key`` or ``shop`` is given and no config exists yet, the new
    config.json receives this server's identity and Web Store API endpoint
    (always in ObserveOnly mode). Without them the bundled default is copied
    verbatim. The selected server must be stopped.
    """
    ok: List[str] = []
    notes: List[str] = []
    if not install_dir or not install_dir.strip():
        return ok, ["install_dir vazio"]
    root = Path(install_dir)
    if not root.is_dir():
        return ok, [f"pasta não encontrada: {install_dir}"]
    stopped, reason = _selected_server_is_stopped(root)
    if not stopped:
        return ok, [reason or "Não foi possível confirmar que o servidor está parado."]
    bundled = bundled_chatarkland_files()
    if "ChatArkland.dll" not in bundled:
        return ok, ["ChatArkland.dll não encontrado no bundle do app"]
    dest = chatarkland_plugin_dir(install_dir)
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / "ChatArkland.dll"
    if target.is_file() and not overwrite_dlls:
        ok.append("ChatArkland.dll (já existia)")
    else:
        shutil.copy2(bundled["ChatArkland.dll"], target)
        ok.append("ChatArkland.dll → Plugins/ChatArkland/")
    info_ok, info_notes = _copy_bundled_plugin_info("ChatArkland", dest, overwrite=overwrite_dlls)
    ok.extend(info_ok)
    notes.extend(info_notes)
    cfg = dest / "config.json"
    if not cfg.is_file():
        config_template = _default_chatarkland_config_template()
        if not config_template.is_file():
            notes.append("config.json padrão não encontrado no bundle")
        elif server_key or shop is not None:
            local: Dict[str, Any] = {"ServerKey": server_key, "ObserveOnly": True}
            if shop is not None:
                local.update(
                    ApiUrl=resolve_plugin_api_url(shop),
                    ApiKey=str(getattr(shop, "api_key", "") or ""),
                )
            try:
                data = json.loads(config_template.read_text(encoding="utf-8-sig"))
                if not isinstance(data, dict):
                    raise ValueError("modelo de configuração inválido")
                section = data.setdefault("Local", {})
                if not isinstance(section, dict):
                    raise ValueError("seção Local inválida no modelo")
                section.update(local)
                with cfg.open("x", encoding="utf-8") as output:
                    output.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
                ok.append("config.json criado para este servidor (ObserveOnly)")
            except (OSError, ValueError) as exc:
                notes.append(f"config.json não criado: {exc}")
        else:
            shutil.copy2(config_template, cfg)
            ok.append("config.json padrão criado")
    return ok, notes


def structurelimits_plugin_dir(install_dir: str) -> Path:
    """Return the ArkServerAPI directory for StructureLimits."""
    return (
        Path(install_dir)
        / "ShooterGame"
        / "Binaries"
        / "Win64"
        / "ArkApi"
        / "Plugins"
        / "StructureLimits"
    )


def bundled_structurelimits_files() -> Dict[str, Path]:
    """Locate the StructureLimits runtime payload in a frozen app or source tree."""
    dev_bin = _PROJECT_ROOT / "plugin" / "StructureLimits" / "bin"
    candidates: list[Path] = [dev_bin]
    if getattr(sys, "frozen", False):
        candidates = [
            Path(sys._MEIPASS) / "plugins" / "structurelimits",  # type: ignore[attr-defined]  # PyInstaller runtime attribute
            Path(sys.executable).resolve().parent / "plugins" / "structurelimits",
            dev_bin,
        ]

    for root in candidates:
        payload = {name: root / name for name in _STRUCTURELIMITS_FILES}
        if all(path.is_file() for path in payload.values()):
            return payload
    return {}


def _structurelimits_config_template() -> Path | None:
    """Resolve the disabled example template shipped with StructureLimits."""
    dev_template = _PROJECT_ROOT / "plugin" / "StructureLimits" / "configs" / "config.json.example"
    candidates: list[Path] = [dev_template]
    if getattr(sys, "frozen", False):
        candidates = [
            Path(sys._MEIPASS) / "plugins" / "structurelimits" / "config.json.example",  # type: ignore[attr-defined]  # PyInstaller runtime attribute
            Path(sys.executable).resolve().parent / "plugins" / "structurelimits" / "config.json.example",
            dev_template,
        ]
    return next((path for path in candidates if path.is_file()), None)


def _structurelimits_server_is_running(install_dir: Path) -> tuple[bool, str | None]:
    """Refuse plugin replacement when the selected server process is running.

    Kept for compatibility; returns ``(True, None)`` when the server is stopped.
    """
    return _selected_server_is_stopped(install_dir)


def install_structurelimits_to_server(
    install_dir: str,
    *,
    overwrite_dlls: bool = True,
    map_name: str = "",
) -> Tuple[List[str], List[str]]:
    """Install StructureLimits in observation mode, preserving existing settings.

    New configurations enable only the read-only inventory/chat command path;
    placement pilots and general enforcement remain disabled.
    """
    if not install_dir or not install_dir.strip():
        return [], ["Diretório do servidor vazio."]
    root = Path(install_dir).expanduser()
    if not root.is_dir():
        return [], [f"Pasta do servidor não encontrada: {install_dir}"]
    api_dir = root / "ShooterGame" / "Binaries" / "Win64" / "ArkApi"
    if not api_dir.is_dir():
        return [], ["ArkApi não encontrado no diretório selecionado; instale o ASE Server API primeiro."]
    normalized_map = str(map_name or "").strip()
    if any(ord(char) < 32 for char in normalized_map):
        return [], ["Nome de mapa inválido."]

    stopped, reason = _structurelimits_server_is_running(root)
    if not stopped:
        return [], [reason or "Não foi possível confirmar que o servidor está parado."]

    payload = bundled_structurelimits_files()
    if set(payload) != set(_STRUCTURELIMITS_FILES):
        return [], [
            "Pacote StructureLimits incompleto: StructureLimits.dll e "
            "ARKLAND-OwnerIndexer.exe são obrigatórios. Atualize/recompile o gerenciador."
        ]
    info_source = bundled_plugin_info_path("StructureLimits")
    template = _structurelimits_config_template()
    if not info_source or not info_source.is_file() or template is None:
        return [], ["Pacote StructureLimits incompleto: PluginInfo.json ou config.json.example ausente."]

    try:
        template_data = json.loads(template.read_text(encoding="utf-8-sig"))
        if not isinstance(template_data, dict) or not isinstance(template_data.get("StructureLimits"), dict):
            return [], ["Modelo de configuração StructureLimits inválido."]
    except (OSError, json.JSONDecodeError) as exc:
        return [], [f"Não foi possível ler o modelo de configuração: {exc}"]

    dest = structurelimits_plugin_dir(str(root.resolve()))
    config_path = dest / "config.json"
    # The map name is only needed to seed a new config; updates preserve the
    # existing configuration untouched.
    if not config_path.exists() and not normalized_map:
        return [], ["Mapa não identificado. Selecione um servidor com o nome do mapa configurado."]
    # The initial setup is diagnostic/read-only. This registers /limites but
    # cannot veto construction, start pilots, or activate license enforcement.
    initial_config = {
        "Enabled": True,
        "LiveInventoryEnabled": True,
        "PlacementPilotEnabled": False,
        "GeneralEnforcementEnabled": False,
        "PersistentLicensesEnabled": False,
        "PersistentLicensesFile": "",
        "MapName": normalized_map,
        "InstancePath": str(root.resolve()),
        "LocalSnapshotFile": str((dest / "state" / "snapshot.json").resolve()),
        "LocalOutboxDirectory": str((dest / "state" / "outbox").resolve()),
        "OfflineOwnersFile": str((dest / "offline-owners.json").resolve()),
    }

    try:
        dest.mkdir(parents=True, exist_ok=True)
        notes: list[str] = []
        if not config_path.exists():
            config = template_data
            config["StructureLimits"].update(initial_config)
            with config_path.open("x", encoding="utf-8") as output:
                output.write(json.dumps(config, ensure_ascii=False, indent=2) + "\n")
            config_created = True
        else:
            # Existing settings are intentionally not overwritten. The user
            # can use the manager's status view to see that manual activation
            # may be required if this is an older disabled configuration.
            config_created = False
            try:
                existing_config = json.loads(config_path.read_text(encoding="utf-8-sig"))
                existing_limits = existing_config.get("StructureLimits", {})
                if not (
                    isinstance(existing_limits, dict)
                    and existing_limits.get("Enabled") is True
                    and existing_limits.get("LiveInventoryEnabled") is True
                ):
                    notes.append(
                        "config.json preservado, mas /limites exige Enabled=true e "
                        "LiveInventoryEnabled=true; a configuração não foi alterada."
                    )
            except (OSError, json.JSONDecodeError, AttributeError):
                notes.append(
                    "config.json preservado, mas não foi possível validar se /limites "
                    "será registrado."
                )

        to_copy: dict[str, Path] = {}
        for filename, source in payload.items():
            target = dest / filename
            if overwrite_dlls or not target.is_file():
                to_copy[filename] = source

        info_target = dest / "PluginInfo.json"
        if overwrite_dlls or not info_target.is_file():
            to_copy["PluginInfo.json"] = info_source

        existing_names = {name for name in to_copy if (dest / name).is_file()}
        existing = [dest / name for name in sorted(existing_names)]
        backup_dir: Path | None = None
        if existing:
            from datetime import datetime, timezone

            stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
            backup_dir = api_dir / "Backups" / "StructureLimits" / stamp
            backup_dir.mkdir(parents=True, exist_ok=False)
            manifest: list[dict[str, Any]] = []
            for source_path in existing:
                backup_path = backup_dir / source_path.name
                shutil.copy2(source_path, backup_path)
                digest = hashlib.sha256(backup_path.read_bytes()).hexdigest()
                manifest.append({
                    "file": source_path.name,
                    "size_bytes": backup_path.stat().st_size,
                    "sha256": digest,
                })
            (backup_dir / "manifest.json").write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )

        # Copy support files first and the DLL last so failed dependency
        # copies do not leave a new primary binary in place.
        written_names: set[str] = set()
        for filename in _STRUCTURELIMITS_FILES[1:] + _STRUCTURELIMITS_FILES[:1]:
            if filename in to_copy:
                target = dest / filename
                temporary = dest / f".{filename}.installing"
                shutil.copy2(to_copy[filename], temporary)
                os.replace(temporary, target)
                written_names.add(filename)
        if "PluginInfo.json" in to_copy:
            temporary = dest / ".PluginInfo.json.installing"
            shutil.copy2(to_copy["PluginInfo.json"], temporary)
            os.replace(temporary, info_target)
            written_names.add("PluginInfo.json")

        result = [*to_copy.keys()]
        if config_created:
            result.append("config.json criado em modo observação (fiscalização desligada)")
        else:
            result.append("config.json existente preservado")
        if backup_dir:
            result.append(f"backup verificável criado: {backup_dir}")
        return result, notes
    except (OSError, ValueError, TypeError) as exc:
        if "backup_dir" in locals() and backup_dir:
            for old_file in backup_dir.iterdir():
                if old_file.name == "manifest.json" or not old_file.is_file():
                    continue
                try:
                    shutil.copy2(old_file, dest / old_file.name)
                except OSError:
                    pass
        if "written_names" in locals():
            for filename in written_names - existing_names:
                try:
                    (dest / filename).unlink(missing_ok=True)
                except OSError:
                    pass
        return [], [f"Instalação StructureLimits não concluída: {exc}"]


def _default_engramlevel_config_template() -> Path:
    """Template config.json do EngramLevel (PyInstaller bundle ou repo)."""
    if getattr(sys, "frozen", False):
        meipass = Path(sys._MEIPASS)  # type: ignore[attr-defined]
        for candidate in (
            meipass / "plugins" / "engramlevel" / "config.json",
            meipass / "plugins" / "config.json",
        ):
            if candidate.is_file():
                return candidate
    for candidate in (
        _DEFAULT_ENGRAMLEVEL_CONFIG,
        _PROJECT_ROOT / "plugin" / "EngramLevel" / "config.json",
        _DEV_ENGRAMLEVEL_BIN_DIR / "config.json",
    ):
        if candidate.is_file():
            return candidate
    return _DEFAULT_ENGRAMLEVEL_CONFIG


def is_engramlevel_installed(install_dir: str) -> bool:
    if not install_dir or not install_dir.strip():
        return False
    return (engramlevel_plugin_dir(install_dir) / "EngramLevel.dll").is_file()


def deploy_engramlevel_dll_to_server(
    install_dir: str,
    *,
    overwrite: bool = True,
) -> Tuple[List[str], List[str]]:
    """Copia EngramLevel.dll (e PluginInfo) do bundle para o servidor."""
    ok: List[str] = []
    notes: List[str] = []

    if not install_dir or not install_dir.strip():
        return ok, ["install_dir vazio"]

    root = Path(install_dir)
    if not root.is_dir():
        return ok, [f"pasta não encontrada: {install_dir}"]

    bundled = bundled_engramlevel_files()
    if "EngramLevel.dll" not in bundled:
        return ok, [
            "EngramLevel.dll não encontrado no bundle do app — "
            "compile plugin/EngramLevel ou reinstale o ARKLAND Multi"
        ]

    dest = engramlevel_plugin_dir(install_dir)
    dest.mkdir(parents=True, exist_ok=True)

    for name, src in bundled.items():
        target = dest / name
        src_mtime = _path_mtime(src)
        dest_mtime = _path_mtime(target)
        should_copy = (
            overwrite
            or not target.is_file()
            or src_mtime > dest_mtime + 0.001
        )
        if not should_copy:
            ok.append(f"{name} (já atualizada)")
            continue
        try:
            shutil.copy2(src, target)
            ok.append(f"{name} → Plugins/EngramLevel/")
        except OSError as exc:
            notes.append(
                f"{name} não copiada — pare o servidor ARK se estiver online: {exc}"
            )

    info_ok, info_notes = _copy_bundled_plugin_info(
        "EngramLevel", dest, overwrite=overwrite,
    )
    ok.extend(info_ok)
    notes.extend(info_notes)

    return ok, notes


def install_engramlevel_to_server(
    install_dir: str,
    *,
    overwrite_dlls: bool = True,
) -> Tuple[List[str], List[str]]:
    """Copia EngramLevel.dll + PluginInfo/config padrão (sem sobrescrever config)."""
    ok: List[str] = []
    notes: List[str] = []

    if not install_dir or not install_dir.strip():
        return ok, ["install_dir vazio"]

    root = Path(install_dir)
    if not root.is_dir():
        return ok, [f"pasta não encontrada: {install_dir}"]

    deployed, deploy_notes = deploy_engramlevel_dll_to_server(
        install_dir, overwrite=overwrite_dlls,
    )
    ok.extend(deployed)
    notes.extend(deploy_notes)
    if not deployed and deploy_notes:
        return ok, notes

    dest = engramlevel_plugin_dir(install_dir)

    cfg_dest = dest / "config.json"
    if cfg_dest.is_file():
        ok.append("config.json (já presente)")
    else:
        template = _default_engramlevel_config_template()
        if template.is_file():
            try:
                shutil.copy2(template, cfg_dest)
                ok.append("config.json (padrão)")
            except OSError as exc:
                notes.append(f"config.json não copiado: {exc}")
        else:
            notes.append(
                "config.json padrão não encontrado no app — "
                "copie plugin/EngramLevel/configs/config.json para "
                "ArkApi/Plugins/EngramLevel/config.json"
            )

    return ok, notes


def customshop_install_diagnostics(install_dir: str) -> list[str]:
    """Lista problemas que causam Error 126 ao carregar CustomShop.dll."""
    issues: list[str] = []
    if not install_dir or not install_dir.strip():
        return ["install_dir vazio"]

    plugin = customshop_plugin_dir(install_dir)
    win64 = server_win64_dir(install_dir)

    if not (plugin / "CustomShop.dll").is_file():
        issues.append("CustomShop.dll ausente em ArkApi/Plugins/CustomShop/")

    for dll in _WIN64_RUNTIME_DLLS:
        in_plugin = (plugin / dll).is_file()
        in_win64 = (win64 / dll).is_file()
        if not in_plugin and not in_win64:
            issues.append(
                f"{dll} ausente — copie para Plugins/CustomShop/ e Win64/ (causa Error 126)"
            )
        elif not in_win64:
            issues.append(
                f"{dll} não está em Win64/ — o ARK pode falhar ao carregar o plugin (Error 126)"
            )
    return issues


def is_customshop_installed(install_dir: str) -> bool:
    if not install_dir or not install_dir.strip():
        return False
    plugin = customshop_plugin_dir(install_dir)
    if not (plugin / "CustomShop.dll").is_file():
        return False
    return not customshop_install_diagnostics(install_dir)


def _default_config_template() -> Path:
    """Template legado monolítico (dev). Preferir catalog.json + stub no install."""
    if _DEFAULT_CATALOG.is_file():
        return _DEFAULT_CATALOG
    if _DEFAULT_CATALOG_LEGACY.is_file():
        return _DEFAULT_CATALOG_LEGACY
    fallback = _DEV_BIN_DIR / "config.json"
    return fallback if fallback.is_file() else _DEFAULT_CATALOG_LEGACY


def initialize_customshop_setup(
    install_dir: str | Path | None = None,
    *,
    source_json: str | Path | None = None,
) -> Dict[str, Any]:
    """Cria a estrutura inicial explícita do CustomShop.

    - catálogo compartilhado (CustomShop/catalogo.json)
    - config local completo do plugin (CustomShop/config.json)

    Se ``source_json`` for informado, tenta importar o JSON completo como base do catálogo
    compartilhado; em caso de ausência, cria um catálogo limpo e um stub básico.
    """
    shared = canonical_master_catalog_path()
    shared.parent.mkdir(parents=True, exist_ok=True)

    plugin_root = Path(install_dir) if install_dir else shared.parent
    if plugin_root.name.lower() != "customshop":
        plugin_root = customshop_plugin_dir(str(plugin_root))
    plugin_root.mkdir(parents=True, exist_ok=True)

    final_catalog: Dict[str, Any] = {"Items": {}, "Kits": {}}
    if source_json:
        src_path = Path(source_json)
        try:
            raw = json.loads(src_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                extracted = extract_shared_catalog_sections(raw)
                if catalog_entry_total(extracted) > 0:
                    final_catalog = extracted
                elif any(key in raw for key in ("Items", "Kits", "TimedPointsReward", "ResourceVitrine", "CrossChat")):
                    final_catalog = extract_shared_catalog_sections(raw)
                else:
                    final_catalog = deepcopy(raw)
                if not isinstance(final_catalog.get("Items"), dict):
                    final_catalog["Items"] = {}
                if not isinstance(final_catalog.get("Kits"), dict):
                    final_catalog["Kits"] = {}
                for local_key in tuple(final_catalog.keys()):
                    if local_key not in SHARED_SYNC_TOP_LEVEL_KEYS and local_key not in {"Items", "Kits"}:
                        final_catalog.pop(local_key, None)
        except Exception:
            final_catalog = {"Items": {}, "Kits": {}}

    save_plugin_config(shared, final_catalog)

    local_cfg = merge_catalog_into_plugin_config(final_catalog, {})
    local_cfg.pop("Items", None)
    local_cfg.pop("Kits", None)
    local_cfg.setdefault("Settings", {})
    local_cfg.setdefault("PointPackages", [])
    local_cfg.setdefault("Downloads", [])
    local_cfg.setdefault("CrossChat", {})
    local_cfg.setdefault("TimedPointsReward", {"Enabled": True, "Interval": 30, "StackRewards": True, "Groups": {}})
    local_cfg.setdefault("FeaturedMaps", [])
    # Preserve map-local config while keeping Items/Kits as shared catalog data only.
    for key in ("Items", "Kits"):
        local_cfg.pop(key, None)
    local_cfg[SHARED_CATALOG_PATH_KEY] = str(shared)
    cfg_path = plugin_root / "config.json"
    save_plugin_config(cfg_path, local_cfg)
    return {
        "shared_path": str(shared),
        "local_config_path": str(cfg_path),
        "catalog": final_catalog,
        "created": True,
        "source_json": str(src_path) if source_json else None,
    }


def ensure_customshop_files_for_install(
    install_dir: str,
    *,
    shop: Optional["ShopGlobalConfig"] = None,
) -> Tuple[List[str], List[str]]:
    """Garante que existem catalogo.json e config.json no local esperado.

    - catálogo compartilhado em ``CustomShop/catalogo.json``
    - config local do mapa em ``.../CustomShop/config.json``
    - se houver um ``catalog.json`` legado na mesma pasta, ele é usado como base para o config local.
    """
    ok: List[str] = []
    notes: List[str] = []

    if not install_dir or not install_dir.strip():
        return ok, ["install_dir vazio"]

    plugin_path = customshop_plugin_dir(install_dir)
    if Path(install_dir).name.lower() != "customshop" and "CustomShop" not in {part.lower() for part in Path(install_dir).parts}:
        plugin_path = customshop_plugin_dir(install_dir)
    else:
        plugin_path = Path(install_dir)

    try:
        shared = migrate_catalog_to_canonical()
    except Exception as exc:
        logger.warning("ensure_customshop_files_for_install: migrate_catalog_to_canonical falhou: %s", exc)
        shared = canonical_master_catalog_path()

    if not shared.is_file():
        try:
            shared.parent.mkdir(parents=True, exist_ok=True)
            save_plugin_config(shared, {"Items": {}, "Kits": {}})
            ok.append(f"catalogo.json (criado padrão) → {shared}")
        except Exception as exc:
            notes.append(f"catalogo.json não pôde ser criado: {exc}")
    else:
        ok.append(f"catalogo.json (presente) → {shared}")

    cfg_dest = plugin_path / "config.json"
    legacy_shared = shared.parent / "catalog.json"
    base_source: Dict[str, Any] = {}
    if legacy_shared.is_file():
        try:
            base_source = load_plugin_config(legacy_shared)
        except Exception as exc:
            notes.append(f"catalog.json legado não pôde ser lido: {exc}")
    elif shared.is_file():
        try:
            base_source = load_plugin_config(shared)
        except Exception:
            base_source = {}

    if not cfg_dest.is_file():
        if base_source:
            local_seed = deepcopy(base_source)
            cc = local_seed.get("CrossChat")
            if isinstance(cc, dict):
                cc = deepcopy(cc)
                cc.pop("ServerId", None)
                local_seed["CrossChat"] = cc
            try:
                merged = merge_catalog_into_plugin_config(base_source, local_seed)
                save_plugin_config(cfg_dest, merged)
                ok.append(f"config.json (migrado do catalog.json legado) → {cfg_dest}")
            except Exception as exc:
                notes.append(f"config.json não pôde ser criado a partir do legacy catalog.json: {exc}")
        else:
            merged: Dict[str, Any] = merge_catalog_into_plugin_config(
                load_plugin_config(shared) if shared.is_file() else {"Items": {}, "Kits": {}},
                {},
            )
            try:
                save_plugin_config(cfg_dest, merged)
                ok.append(f"config.json (padrão completo) → {cfg_dest}")
            except Exception as exc:
                notes.append(f"config.json não pôde ser criado: {exc}")

    return ok, notes


def install_customshop_to_server(
    install_dir: str,
    *,
    overwrite_dlls: bool = True,
    shop: Optional["ShopGlobalConfig"] = None,
) -> Tuple[List[str], List[str]]:
    """Copia DLLs embutidas + PluginInfo/config padrão. Retorna (copiados, avisos/erros)."""
    ok: List[str] = []
    notes: List[str] = []

    if not install_dir or not install_dir.strip():
        return ok, ["install_dir vazio"]

    root = Path(install_dir)
    if not root.is_dir():
        return ok, [f"pasta não encontrada: {install_dir}"]

    bundled = bundled_customshop_files()
    if "CustomShop.dll" not in bundled:
        return ok, ["CustomShop.dll não encontrado no bundle do app — reinstale o ARKLAND Multi"]

    dest = customshop_plugin_dir(install_dir)
    dest.mkdir(parents=True, exist_ok=True)
    win64 = server_win64_dir(install_dir)
    win64.mkdir(parents=True, exist_ok=True)

    for name, src in bundled.items():
        target = dest / name
        if target.is_file() and not overwrite_dlls:
            ok.append(f"{name} (já existia)")
        else:
            shutil.copy2(src, target)
            ok.append(f"{name} → Plugins/CustomShop/")
        if name in _WIN64_RUNTIME_DLLS:
            w64_target = win64 / name
            if overwrite_dlls or not w64_target.is_file():
                shutil.copy2(src, w64_target)
                ok.append(f"{name} → Win64/")

    for required in _WIN64_RUNTIME_DLLS:
        if required not in bundled:
            notes.append(
                f"{required} ausente no bundle — reinstale o ARKLAND ou copie manualmente "
                f"para Plugins/CustomShop/ e Win64/ (Error 126)"
            )

    info_ok, info_notes = _copy_bundled_plugin_info(
        "CustomShop", dest, overwrite=overwrite_dlls,
    )
    ok.extend(info_ok)
    notes.extend(info_notes)

    ensure_ok, ensure_notes = ensure_customshop_files_for_install(install_dir, shop=shop)
    ok.extend(ensure_ok)
    notes.extend(ensure_notes)

    cfg_dest = dest / "config.json"
    if not cfg_dest.is_file():
        shared = ""
        try:
            migrate_catalog_to_canonical()
            shared = str(canonical_master_catalog_path())
        except Exception:
            shared = str(canonical_master_catalog_path())
        merged: Dict[str, Any] = {"Items": {}, "Kits": {}, "Settings": {}, "Debug": {"Enabled": False, "Level": "INFO"}}
        if Path(shared).is_file():
            try:
                merged = merge_catalog_into_plugin_config(load_plugin_config(shared), {})
            except Exception:
                pass
        # Se ainda não há catalog.json, cai no template monolítico legado.
        if not Path(shared).is_file():
            template = _default_config_template()
            if template.is_file():
                shutil.copy2(template, cfg_dest)
                ok.append("config.json (padrão monolítico — catalog.json ainda ausente)")
            else:
                save_plugin_config(cfg_dest, merged)
                ok.append("config.json (padrão mínimo)")
                notes.append("config.json padrão / catalog.json não encontrados no app")
        else:
            save_plugin_config(cfg_dest, merged)
            ok.append("config.json (completo a partir do catálogo)")

    perm_notes = _ensure_permissions_config_on_server(install_dir, shop=shop)
    ok.extend(perm_notes[0])
    notes.extend(perm_notes[1])

    return ok, notes


def build_permissions_config_settings(shop: Optional["ShopGlobalConfig"] = None) -> Dict[str, Any]:
    """Monta credenciais MySQL para Permissions/config.json (sempre ark_permission)."""
    port = 3306
    user = "arkland"

    if shop is not None:
        port = int(shop.orders_db_port or port)
        user = (shop.orders_db_user or "").strip() or user

    prefs = _db_manager_prefs()
    host = normalize_orders_db_host(shop)
    port = port or int(prefs.get("port", 3306))
    user = user or prefs.get("user", "arkland")
    password = resolve_shop_db_password(shop)

    return {
        "UseMysql": True,
        "MysqlHost": host,
        "MysqlUser": user,
        "MysqlPass": password,
        "MysqlDB": _PERM_DB_NAME,
        "MysqlPort": port,
    }


def merge_permissions_config(
    existing: Dict[str, Any],
    settings: Dict[str, Any],
) -> Dict[str, Any]:
    out = deepcopy(existing) if existing else {}
    for key in ("UseMysql", "MysqlHost", "MysqlUser", "MysqlPass", "MysqlDB", "MysqlPort"):
        if key in settings and settings[key] not in (None, ""):
            out[key] = settings[key]
    out["UseMysql"] = True
    out["MysqlDB"] = _PERM_DB_NAME
    return out


def sync_permissions_at_path(plugin_path: Path, settings: Dict[str, Any]) -> None:
    existing: Dict[str, Any] = {}
    if plugin_path.exists():
        existing = load_plugin_config(plugin_path)
    elif _default_permissions_template().is_file():
        existing = load_plugin_config(_default_permissions_template())
    merged = merge_permissions_config(existing, settings)
    save_plugin_config(plugin_path, merged)


def _ensure_permissions_config_on_server(
    install_dir: str,
    shop: Optional["ShopGlobalConfig"] = None,
) -> Tuple[List[str], List[str]]:
    """Garante Permissions/config.json no servidor. Retorna (ok, notes)."""
    ok: List[str] = []
    notes: List[str] = []
    if not install_dir or not install_dir.strip():
        return ok, ["install_dir vazio (Permissions)"]

    dest = permissions_plugin_dir(install_dir)
    dest.mkdir(parents=True, exist_ok=True)
    cfg_path = dest / "config.json"
    try:
        sync_permissions_at_path(cfg_path, build_permissions_config_settings(shop))
        ok.append(f"Permissions/config.json → {cfg_path}")
    except Exception as exc:
        notes.append(f"Permissions config: {exc}")
    return ok, notes


def _license_grant_group(entry: Dict[str, Any]) -> str:
    lic = entry.get("LicenseGrant")
    if isinstance(lic, dict):
        return str(lic.get("Group") or "").strip()
    return ""


def collect_groups_from_catalog(catalog: Dict[str, Any]) -> List[str]:
    """Extrai nomes de grupos únicos do catálogo CustomShop (sem VIP legado)."""
    from .catalog_sync import _is_removed_group

    found: set[str] = set()
    def _add_group(name: str) -> None:
        g = str(name).strip()
        if not g or _is_removed_group(g):
            return
        found.add(g)

    for kit in catalog.get("Kits", {}).values():
        if not isinstance(kit, dict):
            continue
        perms = kit.get("Permissions", "")
        if isinstance(perms, list):
            for g in perms:
                _add_group(str(g))
        elif perms:
            for token in str(perms).split(","):
                _add_group(token)
        grant_group = _license_grant_group(kit)
        if grant_group:
            _add_group(grant_group)

    for item in (catalog.get("Items") or catalog.get("ShopItems") or {}).values():
        if not isinstance(item, dict):
            continue
        perms = item.get("Permissions", "")
        if isinstance(perms, list):
            for g in perms:
                _add_group(str(g))
        elif perms:
            for token in str(perms).split(","):
                _add_group(token)
        grant_group = _license_grant_group(item)
        if grant_group:
            _add_group(grant_group)

    for lic in (
        "keyvault",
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
        "Moderacao",
        "STAFF",
    ):
        _add_group(lic)

    timed = catalog.get("TimedPointsReward", {})
    if isinstance(timed, dict):
        groups = timed.get("Groups", {})
        if isinstance(groups, dict):
            for name in groups:
                _add_group(str(name))
    return sorted(found)


def provision_permission_groups_for_servers(
    servers: List[Tuple[str, Any]],
    catalog: Dict[str, Any],
    *,
    server_manager: Any = None,
    app: Any = None,
) -> Tuple[List[str], List[str], List[str]]:
    """Cria grupos via RCON (Permissions.AddGroup). Retorna (ok, erros, ignorados)."""
    from .rcon_client import RconClient
    from .rcon_util import sanitize_rcon_password

    groups = collect_groups_from_catalog(catalog)
    if not groups:
        return [], [], ["Nenhum grupo definido no catálogo"]

    ok: List[str] = []
    failed: List[str] = []
    skipped: List[str] = []

    for _kind, srv in servers:
        name = getattr(srv, "name", "") or getattr(srv, "id", "") or "Servidor"
        if not getattr(srv, "rcon_enabled", False):
            skipped.append(f"{name}: RCON desativado")
            continue
        rcon_pass = sanitize_rcon_password(
            getattr(srv, "rcon_password", "") or getattr(srv, "admin_password", "") or ""
        )
        if not rcon_pass:
            skipped.append(f"{name}: senha RCON/admin não definida")
            continue

        port = int(getattr(srv, "rcon_port", None) or 27020)
        sid = str(getattr(srv, "id", "") or "")

        if app is not None and sid:
            from .mod_server_bridge import mod_get_status
            from .server_config import SERVER_STATUS_RUNNING
            if mod_get_status(app, sid) != SERVER_STATUS_RUNNING:
                skipped.append(f"{name}: servidor não está em execução")
                continue
        elif server_manager is not None:
            inst = server_manager.get_instance(sid)
            if inst is not None and getattr(inst, "status", "") != "running":
                skipped.append(f"{name}: servidor não está em execução")
                continue

        host = _shop_rcon_hosts(srv)[0]
        client = RconClient(host, port, rcon_pass)
        try:
            client.connect()
            for group in groups:
                cmd = f"Permissions.AddGroup {group}"
                cmd_ok, result = client.send_command_with_retry(cmd, retries=2)
                if cmd_ok:
                    ok.append(f"{name}: {group}")
                else:
                    failed.append(f"{name}/{group}: {result or 'falha'}")
        except Exception as exc:
            failed.append(f"{name}: {exc}")
        finally:
            try:
                client.disconnect()
            except Exception:
                pass

    return ok, failed, skipped


def iter_shop_servers(
    cm: "ConfigManager",
    asm_cm: Optional["AsmConfigManager"] = None,
) -> List[Tuple[str, Any]]:
    """Lista (kind, server) — kind é 'classic' ou 'tek'."""
    out: List[Tuple[str, Any]] = []
    for srv in cm.servers:
        out.append(("classic", srv))
    if asm_cm is not None:
        for srv in asm_cm.servers:
            out.append(("tek", srv))
    return out


def iter_shop_rcon_servers(
    cm: "ConfigManager",
    asm_cm: Optional["AsmConfigManager"] = None,
) -> List[Tuple[str, Any]]:
    """Servidores alvo para RCON da loja — TEK primeiro, sem duplicar IDs."""
    out: List[Tuple[str, Any]] = []
    seen: set[str] = set()
    if asm_cm is not None:
        for srv in asm_cm.servers:
            sid = str(getattr(srv, "id", "") or "")
            if sid and sid not in seen:
                seen.add(sid)
                out.append(("tek", srv))
    for srv in cm.servers:
        sid = str(getattr(srv, "id", "") or "")
        if sid and sid not in seen:
            seen.add(sid)
            out.append(("classic", srv))
    return out


def _shop_rcon_hosts(srv: Any) -> List[str]:
    """Hosts para tentativa RCON — 127.0.0.1 primeiro (padrão TEK/broadcast local)."""
    hosts = ["127.0.0.1"]
    ext = (getattr(srv, "server_ip", "") or "").strip()
    if ext and ext.lower() not in ("127.0.0.1", "0.0.0.0", "localhost") and ext not in hosts:
        hosts.append(ext)
    return hosts


def reload_customshop_via_rcon_for_app(
    app: Any,
    *,
    require_running: bool = True,
) -> Tuple[List[str], List[str], List[str]]:
    """Envia Shop.Reload via RCON para todos os servidores da loja. Retorna (ok, erros, ignorados)."""
    from .mod_server_bridge import mod_get_status
    from .rcon_client import RconClient
    from .rcon_util import CUSTOMSHOP_RELOAD_COMMANDS, sanitize_rcon_password
    from .server_config import SERVER_STATUS_RUNNING

    asm_cm = getattr(app, "asm_config_manager", None)
    servers = iter_shop_rcon_servers(app.config_manager, asm_cm)
    ok: List[str] = []
    failed: List[str] = []
    skipped: List[str] = []
    commands = list(CUSTOMSHOP_RELOAD_COMMANDS)

    for _kind, srv in servers:
        name = getattr(srv, "name", "") or getattr(srv, "id", "") or "Servidor"
        if getattr(srv, "shop_exclude", False):
            skipped.append(f"{name}: excluído da loja")
            continue
        if not getattr(srv, "rcon_enabled", False):
            skipped.append(f"{name}: RCON desativado")
            continue
        rcon_pass = sanitize_rcon_password(
            getattr(srv, "rcon_password", "") or getattr(srv, "admin_password", "") or ""
        )
        if not rcon_pass:
            skipped.append(f"{name}: senha RCON/admin não definida")
            continue

        sid = str(getattr(srv, "id", "") or "")
        if require_running and sid:
            if mod_get_status(app, sid) != SERVER_STATUS_RUNNING:
                skipped.append(f"{name}: servidor não está em execução")
                continue

        port = int(getattr(srv, "rcon_port", None) or 27020)
        if port <= 0:
            skipped.append(f"{name}: porta RCON inválida")
            continue

        success = False
        last_err = ""
        for host in _shop_rcon_hosts(srv):
            client = RconClient(host, port, rcon_pass)
            try:
                client.connect()
                for cmd in commands:
                    cmd_ok, result = client.send_command_with_retry(cmd, retries=3)
                    if cmd_ok:
                        ok.append(f"{name}: {cmd}")
                        success = True
                        break
                    last_err = (result or "").strip()
                if success:
                    break
            except Exception as exc:
                last_err = str(exc)
            finally:
                try:
                    client.disconnect()
                except Exception:
                    pass

        if not success:
            failed.append(f"{name}: {last_err or 'falha no comando RCON'}")

    return ok, failed, skipped


def reload_customdino_via_rcon_for_app(
    app: Any,
    *,
    require_running: bool = True,
) -> Tuple[List[str], List[str], List[str]]:
    """Envia DinoDeliver.Reload via RCON para todos os servidores da loja."""
    from .mod_server_bridge import mod_get_status
    from .rcon_client import RconClient
    from .rcon_util import CUSTOMDINO_RELOAD_COMMANDS, sanitize_rcon_password
    from .server_config import SERVER_STATUS_RUNNING

    asm_cm = getattr(app, "asm_config_manager", None)
    servers = iter_shop_rcon_servers(app.config_manager, asm_cm)
    ok: List[str] = []
    failed: List[str] = []
    skipped: List[str] = []
    commands = list(CUSTOMDINO_RELOAD_COMMANDS)

    for _kind, srv in servers:
        name = getattr(srv, "name", "") or getattr(srv, "id", "") or "Servidor"
        if getattr(srv, "shop_exclude", False):
            skipped.append(f"{name}: excluído da loja")
            continue
        if not getattr(srv, "rcon_enabled", False):
            skipped.append(f"{name}: RCON desativado")
            continue
        rcon_pass = sanitize_rcon_password(
            getattr(srv, "rcon_password", "") or getattr(srv, "admin_password", "") or ""
        )
        if not rcon_pass:
            skipped.append(f"{name}: senha RCON/admin não definida")
            continue

        sid = str(getattr(srv, "id", "") or "")
        if require_running and sid:
            if mod_get_status(app, sid) != SERVER_STATUS_RUNNING:
                skipped.append(f"{name}: servidor não está em execução")
                continue

        port = int(getattr(srv, "rcon_port", None) or 27020)
        if port <= 0:
            skipped.append(f"{name}: porta RCON inválida")
            continue

        success = False
        last_err = ""
        for host in _shop_rcon_hosts(srv):
            client = RconClient(host, port, rcon_pass)
            try:
                client.connect()
                for cmd in commands:
                    cmd_ok, result = client.send_command_with_retry(cmd, retries=3)
                    if cmd_ok:
                        ok.append(f"{name}: {cmd}")
                        success = True
                        break
                    last_err = (result or "").strip()
                if success:
                    break
            except Exception as exc:
                last_err = str(exc)
            finally:
                try:
                    client.disconnect()
                except Exception:
                    pass

        if not success:
            failed.append(f"{name}: {last_err or 'falha no comando RCON'}")

    return ok, failed, skipped


def reload_shop_plugins_via_rcon_for_app(
    app: Any,
    *,
    require_running: bool = True,
) -> Tuple[List[str], List[str], List[str]]:
    """Reload RCON do CustomShop e CustomDinoDeliver em todos os servidores."""
    cs_ok, cs_err, cs_skip = reload_customshop_via_rcon_for_app(
        app, require_running=require_running,
    )
    cd_ok, cd_err, cd_skip = reload_customdino_via_rcon_for_app(
        app, require_running=require_running,
    )
    return cs_ok + cd_ok, cs_err + cd_err, cs_skip + cd_skip


def _arkland_ref(kind: str, srv: Any) -> str:
    return f"{kind}:{getattr(srv, 'id', '')}"


def _resolve_machine_label(shop: "ShopGlobalConfig") -> str:
    raw = (getattr(shop, "machine_label", "") or "").strip()
    if raw:
        return raw[:64]
    try:
        return socket.gethostname()[:64] or "arkland-node"
    except Exception:
        return "arkland-node"


def _resolve_buff_event_for_server(srv: Any, buff_manager: Any = None) -> Any:
    if buff_manager is None:
        return None
    try:
        return buff_manager.get_active_event(getattr(srv, "id", ""))
    except Exception:
        return None


def _server_config_snapshot_for(srv: Any, buff_manager: Any = None) -> Dict[str, Any]:
    from .server_config_snapshot import collect_server_snapshot

    buff_event = _resolve_buff_event_for_server(srv, buff_manager)
    return collect_server_snapshot(srv, buff_event=buff_event)


_LOCALHOST_HOSTS = frozenset({"127.0.0.1", "localhost", "::1", "0.0.0.0"})


def _is_local_game_host(host: str) -> bool:
    return (host or "").strip().lower() in _LOCALHOST_HOSTS


def _srv_attr(srv: Any, name: str, default: Any = "") -> Any:
    if isinstance(srv, dict):
        return srv.get(name, default)
    return getattr(srv, name, default)


def _resolve_game_host(
    srv: Any,
    *,
    shop: Optional["ShopGlobalConfig"] = None,
    app_config: Any = None,
    settings: Optional[Dict[str, Any]] = None,
) -> str:
    """Host público para join Steam — servidor, loja global ou settings da web."""
    server_ip = str(_srv_attr(srv, "server_ip") or "").strip()
    public_ip = str(_srv_attr(srv, "public_ip") or "").strip()
    if server_ip and not _is_local_game_host(server_ip):
        return server_ip
    if public_ip:
        return public_ip
    if shop is not None:
        shop_ip = (shop.public_ip or "").strip()
        if shop_ip:
            return shop_ip
    if app_config is not None:
        from .server_visibility import resolve_machine_public_ip

        machine_ip = resolve_machine_public_ip(app_config)
        if machine_ip:
            return machine_ip
    if settings is not None:
        for key in ("public_ip", "join_host"):
            val = str(settings.get(key) or "").strip()
            if val and not _is_local_game_host(val):
                return val
    return server_ip or "127.0.0.1"


def _coerce_query_port(value: Any) -> Optional[int]:
    """QueryPort válida (1-65535) ou None — enviada à Web Store para IP:QueryPort."""
    try:
        port = int(value)
    except (TypeError, ValueError):
        return None
    return port if 0 < port <= 65535 else None


def _server_rcon_entry(
    srv: Any,
    shop: "ShopGlobalConfig",
    *,
    app_config: Any = None,
) -> Dict[str, Any]:
    sid = (getattr(srv, "shop_server_id", "") or "").strip() or slugify_server_id(
        getattr(srv, "name", ""), getattr(srv, "id", ""),
    )
    host = (
        getattr(srv, "server_ip", "") or getattr(srv, "public_ip", "") or "127.0.0.1"
    )
    rcon_pass = (
        getattr(srv, "rcon_password", "") or getattr(srv, "admin_password", "") or ""
    )
    entry: Dict[str, Any] = {
        "server_id": sid,
        "label": getattr(srv, "name", "") or sid,
        "rcon_host": host,
        "rcon_port": int(getattr(srv, "rcon_port", None) or 27020),
        "rcon_password": rcon_pass,
        "delivery_mode": shop.delivery_mode or "plugin",
        "machine_label": _resolve_machine_label(shop),
        "plugin_config_path": (
            getattr(srv, "customshop_config_path", "") or default_customshop_path(getattr(srv, "install_dir", ""))
        ),
        "game_host": _resolve_game_host(srv, shop=shop, app_config=app_config),
        "game_port": int(getattr(srv, "server_port", None) or 7777),
    }
    server_public = str(_srv_attr(srv, "public_ip") or "").strip()
    game_host = str(entry["game_host"] or "").strip()
    if server_public:
        entry["public_ip"] = server_public
    elif game_host and not _is_local_game_host(game_host):
        entry["public_ip"] = game_host
    query_port = _coerce_query_port(getattr(srv, "query_port", None))
    if query_port is not None:
        entry["query_port"] = query_port
    server_map = (getattr(srv, "server_map", "") or "").strip()
    if server_map:
        entry["server_map"] = server_map
    return entry


def install_customshop_all(
    cm: "ConfigManager",
    asm_cm: Optional["AsmConfigManager"] = None,
    *,
    overwrite_dlls: bool = True,
) -> Tuple[List[str], List[str]]:
    """Instala CustomShop em todos os servidores. Retorna (sucessos, erros)."""
    ok: List[str] = []
    errors: List[str] = []
    classic_dirty = False
    tek_dirty = False

    shop = cm.config.shop
    for kind, srv in iter_shop_servers(cm, asm_cm):
        name = getattr(srv, "name", "") or getattr(srv, "id", "")
        if not getattr(srv, "install_dir", ""):
            errors.append(f"{name}: sem install_dir")
            continue
        copied, notes = install_customshop_to_server(
            srv.install_dir, overwrite_dlls=overwrite_dlls, shop=shop,
        )
        if not copied and notes:
            errors.append(f"{name}: {'; '.join(notes)}")
            continue
        path_str = default_customshop_path(srv.install_dir)
        if not getattr(srv, "customshop_config_path", ""):
            srv.customshop_config_path = path_str
            if kind == "tek":
                tek_dirty = True
            else:
                classic_dirty = True
        if not getattr(srv, "shop_server_id", ""):
            srv.shop_server_id = slugify_server_id(name, getattr(srv, "id", ""))
            if kind == "tek":
                tek_dirty = True
            else:
                classic_dirty = True
        detail = ", ".join(copied[:4])
        if len(copied) > 4:
            detail += f" (+{len(copied) - 4})"
        warn = f" — {'; '.join(notes)}" if notes else ""
        ok.append(f"{name}: {detail}{warn}")

    if classic_dirty:
        cm.save_servers()
    if tek_dirty and asm_cm is not None:
        asm_cm.save()
    return ok, errors


def install_customdino_all(
    cm: "ConfigManager",
    asm_cm: Optional["AsmConfigManager"] = None,
    *,
    overwrite_dlls: bool = True,
) -> Tuple[List[str], List[str]]:
    """Instala CustomDinoDeliver em todos os servidores. Retorna (sucessos, erros)."""
    ok: List[str] = []
    errors: List[str] = []

    for kind, srv in iter_shop_servers(cm, asm_cm):
        name = getattr(srv, "name", "") or getattr(srv, "id", "")
        if not getattr(srv, "install_dir", ""):
            errors.append(f"{name}: sem install_dir")
            continue
        copied, notes = install_customdino_to_server(
            srv.install_dir, overwrite_dlls=overwrite_dlls,
        )
        if not copied and notes:
            errors.append(f"{name}: {'; '.join(notes)}")
            continue
        detail = ", ".join(copied[:4])
        if len(copied) > 4:
            detail += f" (+{len(copied) - 4})"
        warn = f" — {'; '.join(notes)}" if notes else ""
        ok.append(f"{name}: {detail}{warn}")

    return ok, errors


def install_chatarkland_all(
    cm: "ConfigManager",
    asm_cm: Optional["AsmConfigManager"] = None,
    *,
    overwrite_dlls: bool = True,
) -> Tuple[List[str], List[str]]:
    """Instala ChatArkland nos servidores cadastrados, preservando configs locais."""
    ok: List[str] = []
    errors: List[str] = []
    shop = getattr(getattr(cm, "config", None), "shop", None)

    for kind, srv in iter_shop_servers(cm, asm_cm):
        name = getattr(srv, "name", "") or getattr(srv, "id", "")
        install_dir = getattr(srv, "install_dir", "")
        if not install_dir:
            errors.append(f"{name}: sem install_dir")
            continue
        copied, notes = install_chatarkland_to_server(
            install_dir,
            overwrite_dlls=overwrite_dlls,
            server_key=f"{kind}:{getattr(srv, 'id', '')}",
            shop=shop,
        )
        if not copied and notes:
            errors.append(f"{name}: {'; '.join(notes)}")
            continue
        detail = ", ".join(copied[:4])
        if len(copied) > 4:
            detail += f" (+{len(copied) - 4})"
        warning = f" — {'; '.join(notes)}" if notes else ""
        ok.append(f"{name}: {detail}{warning}")

    return ok, errors


def install_arkplayer_all(
    cm: "ConfigManager",
    asm_cm: Optional["AsmConfigManager"] = None,
    *,
    overwrite_dlls: bool = True,
) -> Tuple[List[str], List[str]]:
    """Instala ArkPlayer em todos os servidores. Retorna (sucessos, erros)."""
    ok: List[str] = []
    errors: List[str] = []

    for kind, srv in iter_shop_servers(cm, asm_cm):
        name = getattr(srv, "name", "") or getattr(srv, "id", "")
        if not getattr(srv, "install_dir", ""):
            errors.append(f"{name}: sem install_dir")
            continue
        copied, notes = install_arkplayer_to_server(
            srv.install_dir, overwrite_dlls=overwrite_dlls,
        )
        if not copied and notes:
            errors.append(f"{name}: {'; '.join(notes)}")
            continue
        detail = ", ".join(copied[:4])
        if len(copied) > 4:
            detail += f" (+{len(copied) - 4})"
        warn = f" — {'; '.join(notes)}" if notes else ""
        ok.append(f"{name}: {detail}{warn}")

    return ok, errors


def install_arkeventhunt_all(
    cm: "ConfigManager",
    asm_cm: Optional["AsmConfigManager"] = None,
    *,
    overwrite_dlls: bool = True,
) -> Tuple[List[str], List[str]]:
    """Instala ArkEventHunt em todos os servidores. Retorna (sucessos, erros)."""
    ok: List[str] = []
    errors: List[str] = []

    for kind, srv in iter_shop_servers(cm, asm_cm):
        name = getattr(srv, "name", "") or getattr(srv, "id", "")
        if not getattr(srv, "install_dir", ""):
            errors.append(f"{name}: sem install_dir")
            continue
        copied, notes = install_arkeventhunt_to_server(
            srv.install_dir, overwrite_dlls=overwrite_dlls,
        )
        if not copied and notes:
            errors.append(f"{name}: {'; '.join(notes)}")
            continue
        detail = ", ".join(copied[:4])
        if len(copied) > 4:
            detail += f" (+{len(copied) - 4})"
        warn = f" — {'; '.join(notes)}" if notes else ""
        ok.append(f"{name}: {detail}{warn}")

    return ok, errors


def install_engramlevel_all(
    cm: "ConfigManager",
    asm_cm: Optional["AsmConfigManager"] = None,
    *,
    overwrite_dlls: bool = True,
) -> Tuple[List[str], List[str]]:
    """Instala EngramLevel em todos os servidores. Retorna (sucessos, erros)."""
    ok: List[str] = []
    errors: List[str] = []

    for kind, srv in iter_shop_servers(cm, asm_cm):
        name = getattr(srv, "name", "") or getattr(srv, "id", "")
        if not getattr(srv, "install_dir", ""):
            errors.append(f"{name}: sem install_dir")
            continue
        copied, notes = install_engramlevel_to_server(
            srv.install_dir, overwrite_dlls=overwrite_dlls,
        )
        if not copied and notes:
            errors.append(f"{name}: {'; '.join(notes)}")
            continue
        detail = ", ".join(copied[:4])
        if len(copied) > 4:
            detail += f" (+{len(copied) - 4})"
        warn = f" — {'; '.join(notes)}" if notes else ""
        ok.append(f"{name}: {detail}{warn}")

    return ok, errors


def _read_db_prefs_file() -> dict:
    try:
        import os, json as _json
        appdata = os.environ.get("APPDATA", "")
        prefs_file = Path(appdata) / "ARKLAND-ServerManager" / "db_server_prefs.json"
        if prefs_file.exists():
            return _json.loads(prefs_file.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {}


def _db_manager_prefs() -> dict:
    """Credenciais do DB Manager — shop_db tem prioridade; não mistura root com arkland."""
    raw = _read_db_prefs_file()
    shop_db = raw.get("shop_db") or {}
    if (shop_db.get("user") or "").strip() and (shop_db.get("password") or "").strip():
        return shop_db
    last = raw.get("last_connection") or {}
    last_user = (last.get("user") or "").strip().lower()
    if last_user and last_user != "root":
        return last
    return shop_db


_PLACEHOLDER_DB_PASSWORDS = frozenset(
    {"", "SUA_SENHA_AQUI", "changeme", "password", "senha"}
)


def _is_placeholder_db_password(value: str) -> bool:
    return (value or "").strip() in _PLACEHOLDER_DB_PASSWORDS


def _shop_target_user(shop: Optional["ShopGlobalConfig"] = None) -> str:
    if shop is not None:
        user = (shop.orders_db_user or "").strip()
        if user:
            return user
    prefs = _db_manager_prefs()
    return (prefs.get("user") or "").strip() or "arkland"


def _is_local_machine_host(host: str) -> bool:
    """True se o host aponta para esta máquina (localhost ou IP LAN local)."""
    h = (host or "").strip().lower()
    if not h or h in ("127.0.0.1", "localhost", "::1"):
        return True
    try:
        if h == get_local_ip().lower():
            return True
    except Exception:
        pass
    return False


def normalize_orders_db_host(
    shop: Optional["ShopGlobalConfig"] = None,
    *,
    raw_host: str = "",
) -> str:
    """Host MySQL efetivo para plugins — prefere 127.0.0.1 quando bind MariaDB é só localhost."""
    from .pages.db_local_server import DbLocalServer

    host = (raw_host or "").strip()
    if shop is not None and not host:
        host = (shop.orders_db_host or "").strip()

    if not host:
        prefs = _db_manager_prefs()
        host = (prefs.get("host") or "").strip() or "127.0.0.1"

    if not DbLocalServer.get_bind_lan() and _is_local_machine_host(host):
        return "127.0.0.1"

    return host


def resolve_shop_db_password(shop: Optional["ShopGlobalConfig"] = None) -> str:
    """Senha efetiva: loja → shop_db (mesmo usuário). Nunca usa senha do root."""
    target_user = _shop_target_user(shop)
    if shop is not None:
        pwd = (shop.orders_db_password or "").strip()
        if pwd and not _is_placeholder_db_password(pwd):
            return pwd

    prefs = _db_manager_prefs()
    pref_user = (prefs.get("user") or "").strip()
    pref_pass = (prefs.get("password") or "").strip()
    if pref_user == target_user and pref_pass and not _is_placeholder_db_password(pref_pass):
        return pref_pass
    return ""


def build_orders_database_url(shop: "ShopGlobalConfig") -> str:
    explicit = (shop.orders_db_url or "").strip()
    if explicit:
        return explicit
    host     = normalize_orders_db_host(shop)
    port     = int(shop.orders_db_port or 3306)
    name     = (shop.orders_db_name or "").strip()
    user     = (shop.orders_db_user or "").strip()
    password = resolve_shop_db_password(shop)

    # Fallback: usa credenciais do DB Manager se os campos da loja estiverem vazios
    prefs = _db_manager_prefs()
    if not user:
        host = host or prefs.get("host", "127.0.0.1")
        port = port or int(prefs.get("port", 3306))
        name = name or prefs.get("database", "arkland_shop")
        user = prefs.get("user", "")

    name = name or "arkland_shop"
    if user:
        import urllib.parse
        u = urllib.parse.quote_plus(user)
        p = urllib.parse.quote_plus(password)
        return f"mysql+pymysql://{u}:{p}@{host}:{port}/{name}?charset=utf8mb4"
    return f"sqlite:///{webstore_data_dir() / 'orders.db'}"


def _read_dotenv_key(project_dir: Path, key: str) -> str:
    """Lê uma chave do .env do projeto sem expandir variáveis."""
    env_path = project_dir / ".env"
    if not env_path.is_file():
        return ""
    try:
        text = env_path.read_text(encoding="utf-8")
    except OSError:
        return ""
    prefix = f"{key}="
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or not stripped.startswith(prefix):
            continue
        return stripped[len(prefix):].strip()
    return ""


def _read_webstore_settings_steam_api_key() -> str:
    settings_path = webstore_data_dir() / "settings.json"
    if not settings_path.is_file():
        return ""
    try:
        loaded = json.loads(settings_path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            return str(loaded.get("steam_api_key") or "").strip()
    except Exception:
        pass
    return ""


def resolve_webstore_steam_api_key(shop: Optional["ShopGlobalConfig"] = None) -> str:
    """Prioridade: TEK shop.webstore_steam_api_key > settings.json > os.environ > .env (webstore, projeto)."""
    import os

    if shop is not None:
        tek_key = (shop.webstore_steam_api_key or "").strip()
        if tek_key:
            return tek_key
    settings_key = _read_webstore_settings_steam_api_key()
    if settings_key:
        return settings_key
    env_key = (os.environ.get("STEAM_API_KEY") or "").strip()
    if env_key:
        return env_key
    for dotenv_dir in (webstore_data_dir(), _PROJECT_ROOT):
        steam_key = _read_dotenv_key(dotenv_dir, "STEAM_API_KEY")
        if steam_key:
            return steam_key
    return ""


def persist_webstore_steam_api_key_setting(shop: "ShopGlobalConfig") -> None:
    """Grava steam_api_key em settings.json (merge) quando definida no TEK."""
    steam_key = (shop.webstore_steam_api_key or "").strip()
    if not steam_key:
        return
    settings_path = webstore_data_dir() / "settings.json"
    data: Dict[str, Any] = {}
    if settings_path.is_file():
        try:
            loaded = json.loads(settings_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        except Exception:
            return
    if data.get("steam_api_key") == steam_key:
        return
    data["steam_api_key"] = steam_key
    settings_path.parent.mkdir(parents=True, exist_ok=True)
    settings_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def resolve_shop_api_key(shop: Optional["ShopGlobalConfig"] = None) -> str:
    """WebApiKey efetiva (nunca lida de arquivo versionado).

    Prioridade: configuração local protegida do Server Manager (``shop.api_key``, em %APPDATA%) >
    variável de ambiente ``ARKSHOP_API_KEY`` > ``.env`` local da raiz do projeto (ignorado pelo Git).
    Retorna ``""`` quando não configurada; o valor nunca é registrado em log.
    """
    key = str(getattr(shop, "api_key", "") or "").strip()
    if key:
        return key
    env_key = (os.environ.get("ARKSHOP_API_KEY") or "").strip()
    if env_key:
        return env_key
    return _read_dotenv_key(_PROJECT_ROOT, "ARKSHOP_API_KEY").strip().strip("'\"")


def get_shop_subprocess_env(shop: "ShopGlobalConfig") -> Dict[str, str]:
    import os

    env = dict(os.environ)
    env["PORT"] = str(max(1, int(shop.port or DEFAULT_SHOP_PORT)))
    env["ARKSHOP_DATA_DIR"] = str(webstore_data_dir())
    env["ARKSHOP_WEB_SECRET"] = resolve_web_secret()
    api_key = resolve_shop_api_key(shop)
    if api_key:
        env["ARKSHOP_API_KEY"] = api_key
    steam_key = resolve_webstore_steam_api_key(shop)
    if steam_key:
        env["STEAM_API_KEY"] = steam_key
    db_url = build_orders_database_url(shop)
    if db_url:
        env["ARKSHOP_DATABASE_URL"] = db_url
    catalog = resolve_persistent_catalog_path(shop.catalog_config_path, shop=shop)
    if catalog.is_file():
        env["ARKSHOP_CONFIG_PATH"] = str(catalog)
    return env


def test_shop_connection(url: str, api_key: str = "") -> Tuple[bool, str]:
    base = url.strip().rstrip("/")
    if not base:
        return False, "URL vazia"
    if not base.startswith(("http://", "https://")):
        base = f"http://{base}"
    try:
        req = urllib.request.Request(f"{base}/api/auth/me", method="GET")
        with urllib.request.urlopen(req, timeout=4) as resp:
            if resp.status == 200:
                return True, "Loja respondendo"
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403, 404, 405):
            return True, f"Loja online (HTTP {exc.code})"
        return False, f"HTTP {exc.code}"
    except Exception as exc:
        return False, str(exc)
    return False, "Sem resposta"


def probe_public_https(hostname: str) -> Tuple[bool, str]:
    """Testa HTTPS no domínio público (Cloudflare Tunnel, proxy externo, etc.)."""
    host = re.sub(r"^https?://", "", (hostname or "").strip().lower()).split("/")[0].strip()
    if not host:
        return False, "domínio vazio"
    return test_shop_connection(f"https://{host}")


_WEBSTORE_FW_PREFIX = "ARKLAND-WebStore-"


def check_webstore_firewall_rule(port: int) -> bool:
    try:
        rule = f"{_WEBSTORE_FW_PREFIX}{port}"
        cmd = f'netsh advfirewall firewall show rule name="{rule}"'
        result = subprocess.run(
            cmd, shell=True, capture_output=True, text=True, timeout=6,
        )
        return result.returncode == 0
    except Exception:
        return False


def create_webstore_firewall_rule(port: int) -> Tuple[bool, str]:
    """Cria regra de entrada TCP para a Web Store (perfil Any)."""
    from .pages.db_local_server import DbLocalServer

    port = max(1, int(port or DEFAULT_SHOP_PORT))
    rule = f"{_WEBSTORE_FW_PREFIX}{port}"
    if check_webstore_firewall_rule(port):
        return True, f"Regra já existe para porta {port}."

    netsh_cmd = (
        f'netsh advfirewall firewall delete rule name="{rule}" & '
        f'netsh advfirewall firewall add rule name="{rule}" '
        f"protocol=TCP dir=in localport={port} action=allow profile=any "
        f'description="ARKLAND Web Store HTTP"'
    )

    if DbLocalServer.is_admin():
        try:
            result = subprocess.run(
                netsh_cmd, shell=True, capture_output=True, text=True, timeout=10,
            )
            if check_webstore_firewall_rule(port):
                return True, f"Porta {port} liberada no firewall."
            out = (result.stdout + result.stderr).strip()
            return False, out or f"Código {result.returncode}"
        except Exception as exc:
            return False, str(exc)

    try:
        import ctypes
        import tempfile
        import time as _time

        bat = tempfile.NamedTemporaryFile(
            suffix=".bat", mode="w", delete=False, encoding="utf-8",
        )
        bat.write(f"@echo off\n{netsh_cmd}\n")
        bat.close()
        try:
            ret = ctypes.windll.shell32.ShellExecuteW(
                None, "runas", "cmd.exe", f'/c "{bat.name}"', None, 0,
            )
            if ret <= 32:
                return False, "UAC cancelado ou acesso negado."
            for _ in range(16):
                _time.sleep(0.5)
                if check_webstore_firewall_rule(port):
                    return True, f"Porta {port} liberada no firewall."
            return False, "Timeout aguardando criação da regra."
        finally:
            try:
                import os as _os
                _os.unlink(bat.name)
            except Exception:
                pass
    except Exception as exc:
        return False, str(exc)


def resolve_dns_ipv4(hostname: str) -> Tuple[bool, str]:
    """Resolve o primeiro IPv4 de um hostname (domínio da loja)."""
    host = (hostname or "").strip().lower()
    host = re.sub(r"^https?://", "", host).split("/")[0].strip()
    if not host:
        return False, ""
    try:
        for info in socket.getaddrinfo(host, None, socket.AF_INET, socket.SOCK_STREAM):
            return True, info[4][0]
    except OSError as exc:
        return False, str(exc)
    return False, "sem IPv4"


@dataclass
class ShopConnectivityReport:
    """Diagnóstico honesto — não confundir localhost com domínio público."""

    local_ok: bool = False
    local_msg: str = ""
    lan_ok: bool = False
    lan_msg: str = ""
    public_ok: bool = False
    public_msg: str = ""
    www_ok: bool = False
    www_msg: str = ""
    public_url: str = ""
    public_ip: str = ""
    dns_ip: str = ""
    dns_ok: bool = False
    lines: List[str] = field(default_factory=list)

    @property
    def process_up(self) -> bool:
        return self.local_ok

    @property
    def players_ok(self) -> bool:
        return self.public_ok and self.www_ok

    def status_label(self) -> str:
        if not self.process_up:
            return "Offline"
        if self.players_ok:
            return "Online · jogadores"
        if self.lan_ok:
            return "Online · LAN"
        if self.public_ok:
            return "Online · domínio parcial"
        return "Online · só local"

    def status_color(self) -> str:
        if not self.process_up:
            return "#ef4444"
        if self.players_ok:
            return "#22c55e"
        return "#f59e0b"


def diagnose_shop_connectivity(shop: "ShopGlobalConfig") -> ShopConnectivityReport:
    """Testa local, LAN, domínio HTTPS público e coerência DNS."""
    report = ShopConnectivityReport()
    port = max(1, int(shop.port or DEFAULT_SHOP_PORT))
    host = (shop.host_ip or "").strip() or get_local_ip()
    public_url = effective_shop_public_url(shop)
    report.public_url = public_url

    ok_ip, pub_ip = fetch_public_ip(timeout=4)
    report.public_ip = pub_ip if ok_ip else ""

    parsed = urlparse(public_url if "://" in public_url else f"https://{public_url}")
    domain = (parsed.hostname or "").strip().lower()
    if domain:
        ok_dns, dns_ip = resolve_dns_ipv4(domain)
        report.dns_ip = dns_ip if ok_dns else ""
        if ok_dns and report.public_ip:
            report.dns_ok = report.dns_ip == report.public_ip
        elif ok_dns and (shop.public_ip or "").strip():
            report.dns_ok = report.dns_ip == (shop.public_ip or "").strip()

    if shop.mode == "client":
        report.public_ok, report.public_msg = test_shop_connection(public_url)
        report.local_ok = report.public_ok
        report.local_msg = report.public_msg
        report.www_ok = report.public_ok
        report.www_msg = report.public_msg
        report.lines = [
            f"Domínio ({public_url}): {'OK' if report.public_ok else 'FALHOU'} — {report.public_msg}",
        ]
        return report

    local_url = f"http://127.0.0.1:{port}"
    lan_url = f"http://{host}:{port}" if host else ""
    report.local_ok, report.local_msg = test_shop_connection(local_url)
    if lan_url:
        report.lan_ok, report.lan_msg = test_shop_connection(lan_url)
    else:
        report.lan_ok = False
        report.lan_msg = "IP LAN não configurado"

    if domain:
        report.public_ok, report.public_msg = probe_public_https(domain)
        www_host = f"www.{domain}" if not domain.startswith("www.") else domain
        if www_host != domain:
            report.www_ok, report.www_msg = probe_public_https(www_host)
        else:
            report.www_ok, report.www_msg = report.public_ok, report.public_msg
    else:
        report.public_ok = False
        report.public_msg = "domínio não configurado"
        report.www_ok = False
        report.www_msg = report.public_msg

    report.lines.insert(
        0,
        f"Local ({local_url}): {'OK' if report.local_ok else 'FALHOU'} — {report.local_msg}",
    )
    if lan_url:
        fw = "sim" if check_webstore_firewall_rule(port) else "não"
        report.lines.insert(
            1,
            f"LAN ({lan_url}): {'OK' if report.lan_ok else 'FALHOU'} — {report.lan_msg}"
            + ("" if report.lan_ok else f" (firewall {fw})"),
        )
    if domain:
        report.lines.append(
            f"HTTPS ({domain}): {'OK' if report.public_ok else 'FALHOU'} — {report.public_msg}"
        )
        www_host = f"www.{domain}" if not domain.startswith("www.") else domain
        if www_host != domain:
            report.lines.append(
                f"HTTPS (www): {'OK' if report.www_ok else 'FALHOU'} — {report.www_msg}"
            )
    if report.public_ip:
        report.lines.append(f"IP público detectado: {report.public_ip}")
    if report.dns_ip:
        dns_state = "OK" if report.dns_ok else "fora do IP local (túnel/proxy?)"
        report.lines.append(f"DNS {domain} → {report.dns_ip} ({dns_state})")
    if report.local_ok and domain and not report.public_ok:
        report.lines.append(
            "Loja local OK, mas o domínio HTTPS não responde — confira Cloudflare Tunnel / DNS"
        )
    return report


def diagnose_webstore_access(shop: "ShopGlobalConfig") -> Tuple[bool, str, bool]:
    """Compat: retorna (ok, mensagem, local_ok). Em host, ok = jogadores alcançam o domínio."""
    report = diagnose_shop_connectivity(shop)
    if shop.mode == "client":
        return report.public_ok, report.lines[0] if report.lines else report.public_msg, False
    if report.players_ok:
        return True, report.lines[-2] if len(report.lines) > 1 else "Domínio respondendo", report.local_ok
    if report.lan_ok:
        return False, " · ".join(report.lines), report.local_ok
    if report.local_ok:
        return False, " · ".join(report.lines), True
    return False, report.local_msg or "Sem resposta", False


def load_plugin_config(path: Path) -> Dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    if isinstance(data, dict):
        strip_breeding_pack10_kits(data)
    return data if isinstance(data, dict) else {}


def save_plugin_config(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, dict):
        strip_breeding_pack10_kits(data)
    # Preserve previous config as a safety backup before replacing it. This is expected
    # by the legacy plugin workflow and by the stub-sync tests for config.json.
    backup_path = path.with_suffix(f"{path.suffix}.bak") if path.suffix else path.with_suffix(".bak")
    if path.exists():
        backup_path.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def build_plugin_database_settings(shop: "ShopGlobalConfig") -> Dict[str, Any]:
    """Monta bloco Database do config.json do plugin a partir da loja / DB Manager."""
    from .db_setup_resources import probe_mysql_host

    prefs = _db_manager_prefs()
    host = normalize_orders_db_host(shop)
    port = int(shop.orders_db_port or 3306)
    name = (shop.orders_db_name or "").strip() or "arkland_shop"
    user = _shop_target_user(shop)
    password = resolve_shop_db_password(shop)

    port = port or int(prefs.get("port", 3306))
    name = name or prefs.get("database", "arkland_shop")

    if password:
        working_host, probe_msg = probe_mysql_host(
            port=port,
            user=user,
            password=password,
            database=name,
            preferred_host=host,
        )
        if "Conectado" in probe_msg:
            host = working_host

    return {
        "Host": host,
        "Port": port,
        "User": user,
        "Password": password,
        "Database": name,
        "Ssl": False,
    }


def warn_cluster_db_bind_mismatch(shop: "ShopGlobalConfig") -> Optional[str]:
    """Avisa quando mapas remotos precisam de MySQL na LAN mas o bind é só localhost."""
    from .pages.db_local_server import DbLocalServer

    host = (shop.orders_db_host or "").strip() or DEFAULT_REMOTE_SHOP_HOST
    if host in ("127.0.0.1", "localhost", "::1"):
        return None
    if DbLocalServer.get_bind_lan():
        return None
    return (
        f"MariaDB escuta só em 127.0.0.1, mas mapas usam Host={host}. "
        "Servidores de mapa em outras máquinas não conectam — CustomShop aborta "
        "e /shop fica off. No DB Manager: «Abrir porta 3306» → escolha LAN, "
        "reinicie o MariaDB e sincronize os plugins."
    )


def validate_plugin_database_settings(db_settings: Dict[str, Any]) -> Tuple[bool, str]:
    """Valida credenciais antes de gravar no plugin CustomShop."""
    from .db_setup_resources import probe_mysql_host

    user = (db_settings.get("User") or "").strip()
    password = (db_settings.get("Password") or "").strip()
    name = (db_settings.get("Database") or "").strip() or "arkland_shop"
    port = int(db_settings.get("Port") or 3306)
    host = (db_settings.get("Host") or "127.0.0.1").strip()

    if not user:
        return False, "Usuário MySQL não configurado (Banco de Pedidos / DB Manager)."
    if not password or _is_placeholder_db_password(password):
        return False, (
            f"Senha do usuário '{user}' não configurada. "
            "Preencha em CustomShop → Web Store → Banco de Pedidos e salve."
        )

    working_host, probe_msg = probe_mysql_host(
        port=port,
        user=user,
        password=password,
        database=name,
        preferred_host=host,
    )
    if "Conectado" in probe_msg:
        if working_host != host:
            db_settings["Host"] = working_host
        return True, f"MySQL OK ({user}@{working_host})"

    return False, (
        f"MySQL recusou '{user}' em 127.0.0.1 e localhost: {probe_msg}. "
        "No DB Manager, reconecte como arkland ou use «Criar usuário» para "
        "localhost + % com a mesma senha."
    )


_CROSSCHAT_DISABLED_COMMENT = (
    "Desativado pelo Server Manager — use um plugin de cross-chat de terceiros."
)


def is_cross_chat_enabled(shop: Any) -> bool:
    return bool(getattr(shop, "cross_chat_enabled", False))


def build_cross_chat_settings(
    shop: "ShopGlobalConfig",
    srv: Any,
    catalog_cc: Optional[Dict[str, Any]] = None,
    existing_cc: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Monta bloco CrossChat do plugin — desligado por padrão (plugin de terceiros)."""
    if not is_cross_chat_enabled(shop):
        # ServerId permanece mesmo com chat off — usado pelo TribeSync (Minha Tribo).
        return {
            "_comment": _CROSSCHAT_DISABLED_COMMENT,
            "Enabled": False,
            "ServerId": _cross_chat_server_label(srv),
        }

    catalog_cc = catalog_cc or {}
    existing_cc = existing_cc or {}
    merged = {**catalog_cc, **existing_cc}
    enabled = bool(catalog_cc.get("Enabled", True))
    return {
        "_comment": (
            "Chat entre mapas do cluster (captura automatica do chat global). "
            "ServerId definido automaticamente ao sincronizar."
        ),
        "Enabled": enabled,
        "ServerId": _cross_chat_server_label(srv),
        "AutoCapture": bool(merged.get("AutoCapture", True)),
        "IgnoreCommands": bool(merged.get("IgnoreCommands", True)),
        "GlobalChatOnly": bool(merged.get("GlobalChatOnly", True)),
        "Command": str(merged.get("Command") or "/c"),
        "PollIntervalSeconds": max(1, int(merged.get("PollIntervalSeconds") or 2)),
        "MaxMessageLength": max(1, min(500, int(merged.get("MaxMessageLength") or 200))),
        "RateLimitSeconds": max(0, int(merged.get("RateLimitSeconds") or 2)),
        "UseWebApi": bool(merged.get("UseWebApi", False)),
    }


def merge_plugin_config(
    catalog: Dict[str, Any],
    website_url: str,
    api_url: str,
    api_key: str,
    db_settings: Dict[str, Any],
) -> Dict[str, Any]:
    out = deepcopy(catalog)
    settings = out.setdefault("Settings", {})
    settings["WebsiteUrl"] = website_url
    settings["WebApiUrl"] = api_url
    settings["WebApiKey"] = api_key
    if db_settings:
        out["Database"] = deepcopy(db_settings)
    return out


def catalog_permission_diff(
    existing: Dict[str, Any],
    catalog: Dict[str, Any],
) -> List[Tuple[str, str, str, str]]:
    """Compara Permissions de Kits/Items entre servidor e catálogo TEK."""
    changes: List[Tuple[str, str, str, str]] = []
    for section in ("Kits", "Items"):
        cat_sec = catalog.get(section) or {}
        ex_sec = existing.get(section) or {}
        for entry_id in sorted(cat_sec):
            old_p = str((ex_sec.get(entry_id) or {}).get("Permissions") or "")
            new_p = str((cat_sec.get(entry_id) or {}).get("Permissions") or "")
            if old_p != new_p:
                changes.append((section, entry_id, old_p, new_p))
    return changes


def format_permission_sync_note(
    section: str,
    entry_id: str,
    old_perms: str,
    new_perms: str,
) -> str:
    old_label = old_perms if old_perms else "(vazio)"
    new_label = new_perms if new_perms else "(vazio)"
    return f"{section}/{entry_id} Permissions: {old_label} → {new_label}"


def fix_website_url_in_config_file(
    plugin_path: Path,
    desired: str,
    *,
    server_name: str = "",
) -> Tuple[bool, str]:
    """Corrige WebsiteUrl legado (IP) em um config.json. Retorna (alterou, mensagem)."""
    if not plugin_path.is_file():
        return False, ""
    cfg = load_plugin_config(plugin_path)
    settings = cfg.setdefault("Settings", {})
    current = str(settings.get("WebsiteUrl") or "").strip()
    if not needs_website_url_fix(current, desired):
        return False, ""
    settings["WebsiteUrl"] = desired
    save_plugin_config(plugin_path, cfg)
    label = server_name or plugin_path.parent.name or str(plugin_path)
    msg = f"{label}: WebsiteUrl {current or '(vazio)'} → {desired}"
    logger.info("CustomShop migrate WebsiteUrl: %s (%s)", msg, plugin_path)
    return True, msg


def migrate_stale_plugin_website_urls(
    cm: "ConfigManager",
    shop: "ShopGlobalConfig",
    asm_cm: Optional["AsmConfigManager"] = None,
) -> Tuple[List[str], List[str]]:
    """Varre todos os servidores e corrige WebsiteUrl com IP legado."""
    desired = resolve_plugin_website_url(shop)
    fixed: List[str] = []
    errors: List[str] = []
    for kind, srv in iter_shop_servers(cm, asm_cm):
        path_str = (getattr(srv, "customshop_config_path", "") or "").strip()
        if not path_str:
            path_str = default_customshop_path(getattr(srv, "install_dir", ""))
        if not path_str:
            continue
        plugin_path = Path(path_str)
        try:
            changed, msg = fix_website_url_in_config_file(
                plugin_path, desired, server_name=getattr(srv, "name", "") or "",
            )
            if changed and msg:
                fixed.append(msg)
        except Exception as exc:
            errors.append(f"{getattr(srv, 'name', '')}: {exc}")
    catalog_raw = (shop.catalog_config_path or "").strip()
    if catalog_raw:
        catalog_raw = str(resolve_persistent_catalog_path(catalog_raw, shop=shop))
    if catalog_raw:
        try:
            changed, msg = fix_website_url_in_config_file(
                Path(catalog_raw), desired, server_name="catálogo mestre",
            )
            if changed and msg:
                fixed.append(msg)
        except Exception as exc:
            errors.append(f"catálogo mestre: {exc}")
    if fixed:
        logger.info(
            "CustomShop migrate: %d config(s) corrigido(s) → WebsiteUrl=%s",
            len(fixed), desired,
        )
    return fixed, errors


def sync_plugin_at_path(
    catalog: Dict[str, Any],
    plugin_path: Path,
    website_url: str,
    api_url: str,
    api_key: str,
    db_settings: Dict[str, Any],
    *,
    server_name: str = "",
    shop: Optional["ShopGlobalConfig"] = None,
    srv: Any = None,
) -> List[str]:
    """Sincroniza config local do mapa a partir do catálogo mestre (config completo)."""
    existing = load_plugin_config(plugin_path) if plugin_path.exists() else {}
    perm_notes: List[str] = []
    label = server_name or plugin_path.parent.parent.name or str(plugin_path)
    before_ni, before_nk = catalog_entry_counts(existing)
    master_ni, master_nk = catalog_entry_counts(catalog)
    for section, entry_id, old_p, new_p in catalog_permission_diff(existing, catalog):
        note = format_permission_sync_note(section, entry_id, old_p, new_p)
        perm_notes.append(f"{label}: {note}")
        logger.info("CustomShop sync Permissions [%s] %s", label, note)

    old_url = str((existing.get("Settings") or {}).get("WebsiteUrl") or "").strip()
    merged = merge_catalog_into_plugin_config(catalog, existing)
    merge_settings_from_catalog(
        merged, catalog, existing,
        website_url=website_url, api_url=api_url, api_key=api_key,
    )
    if db_settings:
        merged["Database"] = deepcopy(db_settings)
    merged[SHARED_CATALOG_PATH_KEY] = str(canonical_master_catalog_path())
    if shop is not None and srv is not None:
        merged["CrossChat"] = build_cross_chat_settings(
            shop, srv,
            catalog_cc=catalog.get("CrossChat") or {},
            existing_cc=merged.get("CrossChat") or {},
        )
        merged.setdefault("Settings", {})["ServerId"] = _cross_chat_server_label(srv)
        map_sid = _cross_chat_server_label(srv)
        logger.info(
            "CustomShop sync ServerId [%s]: Settings/CrossChat.ServerId=%r (cross_chat=%s)",
            label,
            map_sid,
            "on" if is_cross_chat_enabled(shop) else "off",
        )

    # The per-map config file should keep only local map state and the master catalog pointer.
    # Shared catalog sections remain in the canonical catalog JSON, not in the stub config.
    for key in tuple(merged.keys()):
        if key in SHARED_SYNC_TOP_LEVEL_KEYS and key != "CrossChat":
            merged.pop(key, None)

    # Keep only local map-level settings in the stub; content metadata (ShopName, branding,
    # item/kits and timed rewards) lives in the shared catalog JSON managed by the cluster.
    settings = merged.get("Settings") or {}
    if isinstance(settings, dict):
        filtered = {
            k: deepcopy(v)
            for k, v in settings.items()
            if k in TEK_MANAGED_SETTINGS_KEYS or k in {"WebsiteUrl", "WebApiUrl", "WebApiKey"}
        }
        merged["Settings"] = filtered

    save_plugin_config(plugin_path, merged)
    after_ni, after_nk = catalog_entry_counts(merged)

    logger.info(
        "CustomShop sync catálogo [%s]: itens locais %d→%d kits %d→%d (mestre %d/%d) → %s",
        label,
        before_ni, after_ni,
        before_nk, after_nk,
        master_ni, master_nk,
        plugin_path,
    )
    new_url = ""
    try:
        saved = load_plugin_config(plugin_path)
        new_url = str((saved.get("Settings") or {}).get("WebsiteUrl") or "").strip()
        tp = saved.get("TimedPointsReward") or {}
        if not tp:
            tp = catalog.get("TimedPointsReward") or {}
        tp_groups = tp.get("Groups") or {}
        logger.info(
            "CustomShop sync TimedPointsReward [%s]: enabled=%s interval=%s groups=%s",
            label,
            tp.get("Enabled"),
            tp.get("Interval", 30),
            ",".join(sorted(str(k) for k in tp_groups.keys())) or "(none)",
        )
    except Exception:
        pass
    if old_url != new_url:
        logger.info(
            "CustomShop sync WebsiteUrl: %s → %s (%s)",
            old_url or "(vazio)", new_url, plugin_path,
        )
    return perm_notes


def sync_customdino_at_path(
    plugin_path: Path,
    api_url: str,
    api_key: str,
    *,
    settings: Optional[Dict[str, Any]] = None,
) -> None:
    """Sincroniza WebApiUrl/WebApiKey do CustomDinoDeliver com a loja."""
    existing = load_plugin_config(plugin_path) if plugin_path.exists() else {}
    merged = deepcopy(existing) if existing else {}
    merged["WebApiUrl"] = api_url
    merged["WebStoreUrl"] = api_url
    merged["WebApiKey"] = api_key
    merged["ApiKey"] = api_key
    if settings:
        if "custom_dino_ground_fallback" in settings:
            merged["GroundFallbackOnFullInventory"] = bool(
                settings.get("custom_dino_ground_fallback", True)
            )
        if "custom_dino_spawn_exact" in settings:
            merged["UseSpawnExact"] = bool(
                settings.get("custom_dino_spawn_exact", False)
            )
    save_plugin_config(plugin_path, merged)


def sync_arkeventhunt_at_path(
    plugin_path: Path,
    api_url: str,
    api_key: str,
) -> None:
    """Sincroniza WebApiUrl/WebApiKey do ArkEventHunt (raiz ArkEventHunt.*)."""
    existing = load_plugin_config(plugin_path) if plugin_path.exists() else {}
    merged = deepcopy(existing) if existing else {}
    root = merged.get("ArkEventHunt")
    if not isinstance(root, dict):
        root = {}
        merged["ArkEventHunt"] = root
    root["WebApiUrl"] = api_url
    root["WebApiKey"] = api_key
    save_plugin_config(plugin_path, merged)


def sync_arkshop_web_settings(
    shop: "ShopGlobalConfig",
    catalog_path: Path,
    *,
    website_url: str = "",
    api_url: str = "",
) -> None:
    data: Dict[str, Any] = {}
    settings_path = webstore_data_dir() / "settings.json"
    if settings_path.exists():
        try:
            loaded = json.loads(settings_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        except Exception as exc:
            logger.warning(
                "sync_arkshop_web_settings: settings.json ilegível — sync abortado "
                "para não apagar credenciais (ex.: mp_access_token): %s",
                exc,
            )
            return

    # Arquivo configurado permanece a fonte. Só troca o path quando ele é
    # efêmero (_MEI) ou a cópia runtime WEBSTORE — nunca por ser «menor».
    catalog_path = resolve_persistent_catalog_path(catalog_path, shop=shop)
    if shop and is_ephemeral_pyinstaller_path(shop.catalog_config_path or ""):
        shop.catalog_config_path = str(catalog_path)
    if shop and is_webstore_catalog_path(shop.catalog_config_path or ""):
        shop.catalog_config_path = str(catalog_path)
    ensure_webstore_catalog_config(catalog_path)

    data["port"] = int(shop.port or DEFAULT_SHOP_PORT)
    data["delivery_mode"] = shop.delivery_mode or "plugin"
    data["config_path"] = str(catalog_path)
    data["central_url"] = resolve_central_url(shop)
    data["public_url"] = effective_shop_public_url(shop)
    data["shop_mode"] = shop.mode
    data["machine_label"] = shop.machine_label or ""
    pub_ip = (shop.public_ip or "").strip()
    if pub_ip:
        data["public_ip"] = pub_ip
    if shop.api_key:
        data["api_key"] = shop.api_key
    steam_key = (shop.webstore_steam_api_key or "").strip()
    if steam_key:
        data["steam_api_key"] = steam_key

    db_url = build_orders_database_url(shop)
    if db_url.startswith("sqlite"):
        data["database_url"] = db_url
    else:
        data["database_url"] = db_url
        data["db_host"] = shop.orders_db_host
        data["db_port"] = int(shop.orders_db_port or 3306)
        data["db_name"] = shop.orders_db_name
        data["db_user"] = shop.orders_db_user
        if shop.orders_db_password:
            data["db_password"] = shop.orders_db_password

    settings_path = webstore_data_dir() / "settings.json"
    settings_path.parent.mkdir(parents=True, exist_ok=True)
    settings_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def _merge_arkland_server_entry(
    existing: Optional[Dict[str, Any]],
    entry: Dict[str, Any],
    srv: Any,
) -> Dict[str, Any]:
    """Aplica o nome atual do gerenciador e preserva preferências web compatíveis."""
    out = dict(entry)
    out["arkland_ref"] = entry.get("arkland_ref", "")
    out["managed_by"] = "arkland"
    show_home = getattr(srv, "shop_show_on_home", True)
    if existing and "show_on_home" in existing and existing.get("arkland_ref") == out["arkland_ref"]:
        out["show_on_home"] = bool(existing.get("show_on_home", show_home))
    else:
        out["show_on_home"] = bool(show_home)
    auto_label = entry.get("label", "")
    if existing:
        # O nome público acompanha o gerenciador; rótulos locais antigos não
        # devem sobreviver a uma renomeação recebida pela sincronização.
        join_host = str(existing.get("join_host") or "").strip()
        if join_host:
            out["join_host"] = join_host
        incoming_host = str(out.get("game_host") or "").strip()
        existing_host = str(existing.get("game_host") or "").strip()
        if _is_local_game_host(incoming_host) and existing_host and not _is_local_game_host(existing_host):
            out["game_host"] = existing_host
        elif not join_host:
            effective_host = str(out.get("game_host") or "").strip()
            if effective_host and not _is_local_game_host(effective_host):
                out["join_host"] = effective_host
    elif not str(out.get("join_host") or "").strip():
        effective_host = str(out.get("game_host") or "").strip()
        if effective_host and not _is_local_game_host(effective_host):
            out["join_host"] = effective_host
    if existing and _coerce_query_port(out.get("query_port")) is None:
        prev_query = _coerce_query_port(existing.get("query_port"))
        if prev_query is not None:
            out["query_port"] = prev_query
    out["_auto_label"] = auto_label
    return out


def apply_machine_server_registry(
    by_id: Dict[str, Dict[str, Any]],
    machine_label: str,
    incoming: List[Dict[str, Any]],
    active_refs: set[str],
) -> int:
    """Mescla servidores de uma máquina e remove órfãos só deste machine_label."""

    def _owned(entry: Dict[str, Any]) -> bool:
        ml = str(entry.get("machine_label") or "").strip()
        if not ml:
            return True
        return ml == machine_label

    incoming_by_ref = {
        str(e.get("arkland_ref", "")): e
        for e in incoming
        if e.get("arkland_ref")
    }

    for old_sid, old_entry in list(by_id.items()):
        if not _owned(old_entry):
            continue
        ref = str(old_entry.get("arkland_ref") or "")
        if ref and ref in incoming_by_ref:
            new_sid = str(incoming_by_ref[ref].get("server_id", "")).strip()
            if new_sid and old_sid != new_sid:
                del by_id[old_sid]

    count = 0
    for entry in incoming:
        sid = str(entry.get("server_id", "")).strip()
        if not sid:
            continue
        clean = dict(entry)
        clean.pop("_auto_label", None)
        by_id[sid] = clean
        count += 1

    for sid, e in list(by_id.items()):
        if not _owned(e):
            continue
        ref = str(e.get("arkland_ref") or "")
        if ref and ref not in active_refs:
            del by_id[sid]

    return count


def _collect_server_registry(
    cm: "ConfigManager",
    shop: "ShopGlobalConfig",
    asm_cm: Optional["AsmConfigManager"],
    by_id: Dict[str, Dict[str, Any]],
    *,
    buff_manager: Any = None,
    include_snapshots: bool = True,
) -> Tuple[str, List[Dict[str, Any]], set[str]]:
    machine_label = _resolve_machine_label(shop)
    incoming: List[Dict[str, Any]] = []
    active_refs: set[str] = set()

    for kind, srv in iter_shop_servers(cm, asm_cm):
        ref = _arkland_ref(kind, srv)
        if getattr(srv, "shop_exclude", False):
            continue
        active_refs.add(ref)
        entry = _server_rcon_entry(srv, shop, app_config=getattr(cm, "config", None))
        entry["arkland_ref"] = ref
        # O identificador permanente e o ServerId do plugin são contratos
        # distintos. Envie os aliases atuais para a presença entre mapas.
        entry["identity_server_ids"] = list(dict.fromkeys((
            entry["server_id"], _cross_chat_server_label(srv),
        )))
        entry["machine_label"] = machine_label
        if include_snapshots:
            try:
                entry["config_snapshot"] = _server_config_snapshot_for(srv, buff_manager)
            except Exception as exc:
                logger.warning(
                    "Snapshot de config ignorado para %s: %s",
                    getattr(srv, "name", ""),
                    exc,
                )
        sid = entry["server_id"]
        existing = by_id.get(sid)
        incoming.append(_merge_arkland_server_entry(existing, entry, srv))

    return machine_label, incoming, active_refs


@diag_call(CAT_WEBSTORE, "sync_server_snapshots_to_webstore",
           lambda a, k, r: {"servers_synced": r, "errors": len(k.get("errors") or [])})
def sync_server_snapshots_to_webstore(
    cm: "ConfigManager",
    shop: "ShopGlobalConfig",
    asm_cm: Optional["AsmConfigManager"] = None,
    *,
    buff_manager: Any = None,
    errors: Optional[List[str]] = None,
) -> int:
    """Atualiza config_snapshot em servers.json (host) ou via API (client)."""
    if (shop.mode or "client") == "client":
        return register_arkshop_servers(
            cm, shop, asm_cm=asm_cm, errors=errors, buff_manager=buff_manager,
        )
    return register_arkshop_servers(
        cm, shop, asm_cm=asm_cm, errors=errors, buff_manager=buff_manager,
    )


def _register_arkshop_servers_local(
    cm: "ConfigManager",
    shop: "ShopGlobalConfig",
    asm_cm: Optional["AsmConfigManager"] = None,
    *,
    buff_manager: Any = None,
) -> int:
    servers_path = webstore_data_dir() / "servers.json"
    servers: List[Dict[str, Any]] = []
    if servers_path.exists():
        try:
            raw = json.loads(servers_path.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                servers = [s for s in raw if isinstance(s, dict)]
        except Exception:
            servers = []

    by_id: Dict[str, Dict[str, Any]] = {}
    for s in servers:
        sid = str(s.get("server_id", "")).strip()
        if sid:
            by_id[sid] = s

    machine_label, incoming, active_refs = _collect_server_registry(
        cm, shop, asm_cm, by_id, buff_manager=buff_manager,
    )
    count = apply_machine_server_registry(by_id, machine_label, incoming, active_refs)

    servers_path.parent.mkdir(parents=True, exist_ok=True)
    servers_path.write_text(
        json.dumps(list(by_id.values()), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return count


def _register_arkshop_servers_remote(
    cm: "ConfigManager",
    shop: "ShopGlobalConfig",
    asm_cm: Optional["AsmConfigManager"] = None,
    errors: Optional[List[str]] = None,
    *,
    buff_manager: Any = None,
) -> int:
    """Envia cadastro de servidores desta máquina para a loja central (modo client)."""
    api_key = resolve_shop_api_key(shop)
    if not api_key:
        msg = (
            "Loja remota: defina a API Key na aba Loja para registrar servidores no site central."
        )
        if errors is not None:
            errors.append(msg)
        return 0

    machine_label, incoming, active_refs = _collect_server_registry(
        cm, shop, asm_cm, {}, buff_manager=buff_manager,
    )
    payload_entries: List[Dict[str, Any]] = []
    for entry in incoming:
        clean = dict(entry)
        clean.pop("_auto_label", None)
        payload_entries.append(clean)

    api_url = resolve_plugin_api_url(shop).rstrip("/")
    body = json.dumps({
        "machine_label": machine_label,
        "servers": payload_entries,
        "active_refs": sorted(active_refs),
    }, ensure_ascii=False).encode("utf-8")

    req = urllib.request.Request(
        f"{api_url}/api/servers/sync",
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "X-API-Key": api_key,
            "User-Agent": "ARKLAND-ServerManager",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        if not data.get("ok"):
            msg = str(data.get("error") or "Falha ao registrar servidores na loja central")
            if errors is not None:
                errors.append(msg)
            return 0
        return int(data.get("registered", 0) or len(payload_entries))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:200]
        msg = f"Loja remota HTTP {exc.code}: {detail or exc.reason}"
        if errors is not None:
            errors.append(msg)
        return 0
    except Exception as exc:
        msg = f"Loja remota: não foi possível registrar servidores ({exc})"
        if errors is not None:
            errors.append(msg)
        return 0


def register_arkshop_servers(
    cm: "ConfigManager",
    shop: "ShopGlobalConfig",
    asm_cm: Optional["AsmConfigManager"] = None,
    errors: Optional[List[str]] = None,
    *,
    buff_manager: Any = None,
) -> int:
    if (shop.mode or "client") == "client":
        return _register_arkshop_servers_remote(
            cm, shop, asm_cm=asm_cm, errors=errors, buff_manager=buff_manager,
        )
    return _register_arkshop_servers_local(cm, shop, asm_cm=asm_cm, buff_manager=buff_manager)


@diag_call(CAT_PLUGINS, "sync_all_plugins",
           lambda a, k, r: {"ok": len(r[0]), "errors": len(r[1]), "first_error": (r[1][0] if r[1] else "")})
def sync_all_plugins(
    cm: "ConfigManager",
    shop: "ShopGlobalConfig",
    catalog: Dict[str, Any],
    catalog_path: Path,
    asm_cm: Optional["AsmConfigManager"] = None,
) -> Tuple[List[str], List[str]]:
    """Retorna (sucessos, erros)."""
    from .catalog_sync import apply_catalog_sync, catalog_has_placeholder_kit_prices

    catalog_path = resolve_persistent_catalog_path(catalog_path, shop=shop)
    shop_dirty = False
    if shop and is_ephemeral_pyinstaller_path(shop.catalog_config_path or ""):
        shop.catalog_config_path = str(catalog_path)
        shop_dirty = True
    if is_webstore_catalog_path(shop.catalog_config_path or ""):
        shop.catalog_config_path = str(catalog_path)
        shop_dirty = True

    # NÃO reconciliar WEBSTORE → catálogo (puxava ficheiro errado e bagunçava o sync).
    # Fonte: o arquivo configurado. Não promover um canônico nem a cópia mais cheia.
    if catalog_path.is_file():
        catalog = load_plugin_config(catalog_path)
        ni, nk = catalog_entry_counts(catalog)
        logger.info(
            "CustomShop sync: catálogo configurado recarregado (%d itens, %d kits) ← %s",
            ni, nk, catalog_path,
        )
    sanitize_polluted_kit_titles(catalog)

    try:
        from .shop_catalog_import import sanitize_catalog_blueprints

        sanitize_catalog_blueprints(catalog)
    except Exception as exc:
        logger.warning("CustomShop sync: sanitize_catalog_blueprints ignorado: %s", exc)

    try:
        import sys
        from pathlib import Path

        _root = Path(__file__).resolve().parents[1]
        if str(_root) not in sys.path:
            sys.path.insert(0, str(_root))
        from tools.apply_saddle_armor import apply_saddle_armor

        n_armor, _ = apply_saddle_armor(catalog)
        if n_armor:
            logger.info("CustomShop sync: Armor 350 em %d sela(s) (sela_*)", n_armor)
    except Exception as exc:
        logger.warning("CustomShop sync: apply_saddle_armor ignorado: %s", exc)

    shrink_err = check_catalog_shrink_guard(catalog, cm, asm_cm=asm_cm)
    if shrink_err:
        return [], [shrink_err]

    bind_warn = warn_cluster_db_bind_mismatch(shop)
    if bind_warn:
        logger.warning("CustomShop sync: %s", bind_warn)

    website = resolve_plugin_website_url(shop)
    api = resolve_plugin_api_url(shop)
    api_key = resolve_shop_api_key(shop)
    logger.info("CustomShop sync: WebsiteUrl=%s WebApiUrl=%s", website, api)
    db_settings = build_plugin_database_settings(shop)
    db_ok, db_msg = validate_plugin_database_settings(db_settings)
    if not db_ok:
        errors: List[str] = [f"CustomShop DB: {db_msg}"]
        return [], errors

    ok: List[str] = []
    errors: List[str] = []
    if bind_warn:
        errors.append(f"AVISO: {bind_warn}")

    if is_cross_chat_enabled(shop):
        cc_collisions = find_cross_chat_collisions(cm, asm_cm)
        if cc_collisions:
            errors.extend(cc_collisions)

    had_placeholders = catalog_has_placeholder_kit_prices(catalog)
    cleared, kit_updates = apply_catalog_sync(catalog)
    try:
        catalog_path.parent.mkdir(parents=True, exist_ok=True)
        save_plugin_config(catalog_path, catalog)
        ok.append(f"Catálogo mestre gravado → {catalog_path}")
        ws_copy = push_catalog_to_webstore(catalog_path) or ensure_webstore_catalog_config(catalog_path)
        if ws_copy.is_file() and ws_copy != catalog_path:
            ok.append(f"Web Store atualizada → {ws_copy}")
        if had_placeholders or cleared:
            ok.append(f"Placeholders removidos: {', '.join(cleared[:12]) or '(recalculados)'}")
        if kit_updates and (had_placeholders or cleared):
            ok.append(f"Preços VIP/Tek: {', '.join(kit_updates[:12])}")
    except Exception as exc:
        errors.append(f"catálogo mestre ({catalog_path}): {exc}")

    catalog_db = catalog.get("Database", {})
    if catalog_db:
        # Senha nunca vem do catálogo (template pode ter SUA_SENHA_AQUI).
        catalog_db = {k: v for k, v in catalog_db.items() if k != "Password"}
        db_settings = {**catalog_db, **db_settings}
    classic_dirty = False
    tek_dirty = False

    for kind, srv in iter_shop_servers(cm, asm_cm):
        path_str = (getattr(srv, "customshop_config_path", "") or "").strip()
        if not path_str:
            path_str = default_customshop_path(getattr(srv, "install_dir", ""))
        if not path_str:
            errors.append(f"{getattr(srv, 'name', '')}: sem install_dir / caminho do plugin")
            continue
        plugin_path = Path(path_str)
        try:
            perm_notes = sync_plugin_at_path(
                catalog, plugin_path, website, api, api_key, db_settings,
                server_name=getattr(srv, "name", "") or "",
                shop=shop,
                srv=srv,
            )
            for note in perm_notes:
                ok.append(note)
            sid = (getattr(srv, "shop_server_id", "") or "").strip() or slugify_server_id(
                getattr(srv, "name", ""), getattr(srv, "id", ""),
            )
            if not getattr(srv, "shop_server_id", ""):
                srv.shop_server_id = sid
                if kind == "tek":
                    tek_dirty = True
                else:
                    classic_dirty = True
            if not getattr(srv, "customshop_config_path", ""):
                srv.customshop_config_path = path_str
                if kind == "tek":
                    tek_dirty = True
                else:
                    classic_dirty = True
            ok.append(f"{getattr(srv, 'name', '')} → CustomShop {plugin_path}")

            install_dir = getattr(srv, "install_dir", "") or ""
            dino_path = customdino_plugin_dir(install_dir) / "config.json"
            if dino_path.is_file() or is_customdino_installed(install_dir):
                srv_name = getattr(srv, "name", "") or ""
                try:
                    dll_ok, dll_notes = deploy_customdino_dll_to_server(
                        install_dir, overwrite=True,
                    )
                    for line in dll_ok:
                        ok.append(f"{srv_name} → {line}")
                    for line in dll_notes:
                        errors.append(f"{srv_name} CustomDinoDeliver: {line}")

                    web_settings: Dict[str, Any] = {}
                    settings_path = webstore_data_dir() / "settings.json"
                    if settings_path.is_file():
                        loaded = json.loads(settings_path.read_text(encoding="utf-8"))
                        if isinstance(loaded, dict):
                            web_settings = loaded
                    sync_customdino_at_path(
                        dino_path, api, api_key, settings=web_settings,
                    )
                    ok.append(f"{srv_name} → CustomDinoDeliver {dino_path}")
                except Exception as exc:
                    errors.append(f"{srv_name} CustomDinoDeliver: {exc}")

            hunt_path = arkeventhunt_plugin_dir(install_dir) / "config.json"
            if hunt_path.is_file() or is_arkeventhunt_installed(install_dir):
                srv_name = getattr(srv, "name", "") or ""
                try:
                    dll_ok, dll_notes = deploy_arkeventhunt_dll_to_server(
                        install_dir, overwrite=True,
                    )
                    for line in dll_ok:
                        ok.append(f"{srv_name} → {line}")
                    for line in dll_notes:
                        errors.append(f"{srv_name} ArkEventHunt: {line}")
                    sync_arkeventhunt_at_path(hunt_path, api, api_key)
                    ok.append(f"{srv_name} → ArkEventHunt {hunt_path}")
                except Exception as exc:
                    errors.append(f"{srv_name} ArkEventHunt: {exc}")

            engram_installed = is_engramlevel_installed(install_dir)
            engram_cfg = engramlevel_plugin_dir(install_dir) / "config.json"
            if engram_installed or engram_cfg.is_file():
                srv_name = getattr(srv, "name", "") or ""
                try:
                    dll_ok, dll_notes = deploy_engramlevel_dll_to_server(
                        install_dir, overwrite=True,
                    )
                    for line in dll_ok:
                        ok.append(f"{srv_name} → {line}")
                    for line in dll_notes:
                        errors.append(f"{srv_name} EngramLevel: {line}")
                    ok.append(f"{srv_name} → EngramLevel {engramlevel_plugin_dir(install_dir)}")
                except Exception as exc:
                    errors.append(f"{srv_name} EngramLevel: {exc}")

            if install_dir:
                perm_ok, perm_notes = _ensure_permissions_config_on_server(
                    install_dir, shop=shop,
                )
                for line in perm_ok:
                    ok.append(f"{getattr(srv, 'name', '')} → {line}")
                for line in perm_notes:
                    errors.append(f"{getattr(srv, 'name', '')}: {line}")
        except Exception as exc:
            errors.append(f"{getattr(srv, 'name', '')}: {exc}")

    if classic_dirty:
        cm.save_servers()
    if tek_dirty and asm_cm is not None:
        asm_cm.save()
    if shop_dirty:
        cm.save()
    sync_arkshop_web_settings(shop, catalog_path, website_url=website, api_url=api)
    reg_n = register_arkshop_servers(cm, shop, asm_cm=asm_cm, errors=errors)
    if reg_n:
        ok.append(f"Servidores registrados na loja: {reg_n}")
    # ServerId por pasta MAPAS é necessário para TribeSync mesmo com CrossChat off.
    try:
        from .arkland_environment import try_load_environment_paths

        env = try_load_environment_paths()
        if env and env.maps:
            for note in repair_cross_chat_server_ids_on_disk(env.maps):
                ok.append(note)
    except Exception as exc:
        errors.append(f"CrossChat/TribeSync ServerId: {exc}")
    return ok, errors


def schedule_server_snapshot_sync(app: Any) -> None:
    """Dispara sync de snapshots em thread (startup TEK / restart de servidor)."""
    import threading

    def _worker() -> None:
        try:
            cm = app.config_manager
            shop = cm.config.shop
            asm_cm = getattr(app, "asm_config_manager", None)
            buff_manager = getattr(app, "_buff_manager", None)
            n = sync_server_snapshots_to_webstore(
                cm, shop, asm_cm=asm_cm, buff_manager=buff_manager,
            )
            if n:
                logger.info("Snapshots de servidor sincronizados na Web Store: %d", n)
        except Exception as exc:
            logger.warning("schedule_server_snapshot_sync: %s", exc)

    threading.Thread(target=_worker, daemon=True, name="ServerSnapshotSync").start()


def default_catalog_path(shop: "ShopGlobalConfig") -> Path:
    return resolve_persistent_catalog_path(shop.catalog_config_path, shop=shop)
