"""ArkShop Web Manager — backend com auth Steam, autorização admin e pedidos no DB."""
# flake8: noqa: E402
# ruff: noqa
# pyright: reportUnusedImport=false, reportUnusedVariable=false, reportGeneralTypeIssues=false
from __future__ import annotations

import base64
import functools
import hashlib
import json
import logging
import logging.config
import os
import re
import sys
import threading
import time
import urllib.parse
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from copy import deepcopy
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from collections.abc import Callable
from typing import Any, Optional
from xml.etree import ElementTree

# PyInstaller starts this file as ``__main__``. Several lazily loaded services
# import models and the live DB engine from ``app``; alias this running module
# first so those imports share the same engine instead of loading app.py twice.
sys.modules.setdefault("app", sys.modules[__name__])

from dotenv import load_dotenv

from cryptography.fernet import Fernet

from pix_payments import (
    CARD_PAYER_FORM,
    PIX_PAYER_FORM,
    PayerValidationError,
    PixPaymentError,
    WebhookSignatureError,
    classify_mp_notification,
    is_public_https_url,
    create_boleto_checkout_preference,
    create_card_checkout_preference,
    create_pix_payment,
    extract_checkout_url,
    extract_pix_data,
    fetch_payment,
    map_mp_status,
    normalize_card_payer_input,
    normalize_pix_payer_input,
    verify_mp_webhook_signature,
)
from exchange_rates import estimate_foreign, get_exchange_rates
from flask import Flask, has_request_context, jsonify, make_response, redirect, request, session
from flask_cors import CORS
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from werkzeug.exceptions import HTTPException
from sqlalchemy import BigInteger, Boolean, DateTime, Float, Integer, LargeBinary, String, Text, UniqueConstraint, and_, create_engine, func, or_, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Mapped, load_only, mapped_column, scoped_session, sessionmaker

from db_diagnostics import (
    attach_engine_listeners,
    circuit_allow_request,
    circuit_status,
    clear_request_context,
    mark_checkout_started,
    probe_database,
    record_pool_timeout,
    set_request_context,
)
from db_pool import (
    DEFAULT_DB_MAX_OVERFLOW,
    DEFAULT_DB_POOL_RECYCLE,
    DEFAULT_DB_POOL_SIZE,
    DEFAULT_DB_POOL_TIMEOUT,
    db_session as _db_session_cm,
    resolve_pool_settings,
)
import ttl_cache as _ttl_cache
from waitress_config import resolve_http_threads as _resolve_http_threads
from request_diagnostics import (
    begin_request,
    finish_request,
    record_event,
    set_request_actor,
    set_request_error,
)
from rcon_bridge import rcon_command as _rcon_send, rcon_test_connection as _rcon_test_connection
from server_connect import diagnose_server_connect, public_server_connect_view
from server_runtime_status import get_all_statuses, upsert_statuses

from kit_limits import (
    get_kit_remaining,
    kit_default_amount,
    kit_has_limit,
    kit_limit_status,
    kit_requires_license_group,
    license_permission_groups,
    parse_kit_stash,
    reset_kit_limit,
    reset_kit_limits_for_license,
)

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
from src.rcon_util import CUSTOMSHOP_RELOAD_COMMANDS, sanitize_rcon_password
from src.shop_integration import (
    apply_machine_server_registry,
    _collect_catalog_search_paths,
    _merge_arkland_server_entry,
    _resolve_game_host,
    canonical_master_catalog_path,
    catalog_entry_counts,
    default_customshop_path,
    is_ephemeral_pyinstaller_path,
    looks_like_customshop_catalog,
    load_plugin_config,
    slugify_server_id,
    merge_catalog_into_plugin_config,
    push_catalog_to_webstore,
    resolve_web_secret,
    webstore_data_dir,
    write_and_propagate_master_catalog,
)

# Ã¢â€â‚¬Ã¢â€â‚¬ Logging estruturado Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬

_LOG_LEVEL = (os.environ.get("ARKSHOP_LOG_LEVEL", "INFO") or "INFO").upper()

logging.config.dictConfig({
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "json": {
            "()": "logging.Formatter",
            "fmt": '{"time":"%(asctime)s","level":"%(levelname)s","logger":"%(name)s","msg":%(message)s}',
            "datefmt": "%Y-%m-%dT%H:%M:%SZ",
        },
        "plain": {
            "format": "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
            "datefmt": "%Y-%m-%dT%H:%M:%SZ",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "plain",
        },
    },
    "root": {"level": _LOG_LEVEL, "handlers": ["console"]},
    "loggers": {
        "arkshop": {"level": _LOG_LEVEL},
        "arkshop_web.request": {"level": _LOG_LEVEL},
        "arkshop_web.db_diagnostics": {"level": _LOG_LEVEL},
    },
})

log = logging.getLogger("arkshop")

DEFAULT_SHOP_PUBLIC_URL = "https://arkland.com.br"


def _log(event: str, **kw: Any) -> None:
    parts = " ".join(f'{k}={json.dumps(v)}' for k, v in kw.items())
    log.info('"%s" %s', event, parts)


def _log_error(event: str, **kw: Any) -> None:
    parts = " ".join(f'{k}={json.dumps(v)}' for k, v in kw.items())
    log.error('"%s" %s', event, parts)


def _request_meta() -> tuple[str | None, str | None]:
    try:
        ip = get_remote_address()
        ua = (request.headers.get("User-Agent") or "")[:512]
        return ip, ua
    except Exception:
        return None, None


def _audit_event(
    event_type: str,
    *,
    severity: str = "info",
    source: str = "web",
    actor_type: str = "system",
    actor_steam_id: str | None = None,
    target_steam_id: str | None = None,
    order_id: str | None = None,
    server_id: str | None = None,
    item_type: str | None = None,
    item_id: str | None = None,
    amount: int | None = None,
    status_before: str | None = None,
    status_after: str | None = None,
    message: str | None = None,
    persist: bool = True,
    **payload: Any,
) -> None:
    """Grava evento estruturado no banco (se disponível) e no log de arquivo."""
    ip, ua = _request_meta()
    payload_clean = {k: v for k, v in payload.items() if v is not None}
    payload_str: str | None = None
    if payload_clean:
        try:
            raw = json.dumps(payload_clean, ensure_ascii=False, default=str)
            if len(raw) > 16384:
                payload_clean["truncated"] = True
                raw = json.dumps(payload_clean, ensure_ascii=False, default=str)[:16384]
            payload_str = raw
        except Exception:
            payload_str = str(payload_clean)[:16384]

    log_fn = _log_error if severity == "error" else _log
    log_fn(
        event_type,
        severity=severity,
        source=source,
        actor_type=actor_type,
        actor_steam_id=actor_steam_id,
        target_steam_id=target_steam_id,
        order_id=order_id,
        message=message,
        **payload_clean,
    )

    if not persist or not _db_ready() or _SessionLocal is None:
        return
    # Sessão independente do scoped_session do request/job.
    # Usar _SessionLocal() + remove() no finally matava a sessão do caller
    # (recover_stale, payment jobs, admin writes) a meio da transação.
    maker = getattr(_SessionLocal, "session_factory", None)
    db = maker() if callable(maker) else _SessionLocal()
    try:
        row = AuditEvent(
            event_type=event_type,
            severity=severity,
            source=source,
            actor_type=actor_type,
            actor_steam_id=actor_steam_id,
            target_steam_id=target_steam_id,
            order_id=order_id,
            server_id=server_id,
            item_type=item_type,
            item_id=item_id,
            amount=amount,
            status_before=status_before,
            status_after=status_after,
            message=message,
            payload_json=payload_str,
            ip_address=ip,
            user_agent=ua,
            created_at=_now(),
        )
        db.add(row)
        db.commit()
    except Exception as exc:
        try:
            db.rollback()
        except Exception:
            pass
        _log_error("audit_persist_failed", event_type=event_type, error=str(exc))
    finally:
        try:
            db.close()
        except Exception:
            pass


def _audit_row_dict(row: AuditEvent) -> dict[str, Any]:
    payload: Any = None
    if row.payload_json:
        try:
            payload = json.loads(row.payload_json)
        except Exception:
            payload = row.payload_json
    return {
        "id": row.id,
        "event_type": row.event_type,
        "severity": row.severity,
        "source": row.source,
        "actor_type": row.actor_type,
        "actor_steam_id": row.actor_steam_id,
        "target_steam_id": row.target_steam_id,
        "order_id": row.order_id,
        "server_id": row.server_id,
        "item_type": row.item_type,
        "item_id": row.item_id,
        "amount": row.amount,
        "status_before": row.status_before,
        "status_after": row.status_after,
        "message": row.message,
        "payload": payload,
        "ip_address": row.ip_address,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


# Ã¢â€â‚¬Ã¢â€â‚¬ Paths (dev vs PyInstaller) Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬

def _bundle_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return Path(__file__).resolve().parent


def _data_dir() -> Path:
    return webstore_data_dir()


_BUNDLE_DIR = _bundle_dir()
_DATA_DIR = _data_dir()

# Ã¢â€â‚¬Ã¢â€â‚¬ Load environment variables Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬

# Resolve .env: raiz do projeto (dev), pasta do exe (PyInstaller) e dados persistentes (TEK)
_PROJECT_ROOT = _BUNDLE_DIR.parent.parent if not getattr(sys, "frozen", False) else _BUNDLE_DIR
_ENV_CANDIDATES: list[Path] = []
if not getattr(sys, "frozen", False):
    _ENV_CANDIDATES.append(_PROJECT_ROOT / ".env")
else:
    _ENV_CANDIDATES.append(Path(sys.executable).resolve().parent / ".env")
_ENV_CANDIDATES.append(_DATA_DIR / ".env")
for _env_candidate in _ENV_CANDIDATES:
    if _env_candidate.is_file():
        load_dotenv(dotenv_path=_env_candidate, override=False)


# Ã¢â€â‚¬Ã¢â€â‚¬ App setup Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬

_CORS_ORIGINS = [
    "https://arkland.com.br",
    "https://www.arkland.com.br",
    r"http://localhost:\d+",
    r"http://127.0.0.1:\d+",
]

app = Flask(__name__, static_folder=str(_BUNDLE_DIR / "static"), static_url_path="")
CORS(app, origins=_CORS_ORIGINS, supports_credentials=True)

# Default só quando settings.json não tem config_path. Não migra nem copia outro
# catalog.json por cima — isso reabria uma versão antiga mais «rica».
_env_catalog = os.environ.get("ARKSHOP_CONFIG_PATH", "").strip()
try:
    if _env_catalog and not is_ephemeral_pyinstaller_path(_env_catalog):
        _DEFAULT_CONFIG_PATH = _env_catalog
    else:
        _DEFAULT_CONFIG_PATH = str(canonical_master_catalog_path())
except Exception as _catalog_boot_exc:
    log.warning("Catálogo mestre indisponível no boot: %s", _catalog_boot_exc)
    _DEFAULT_CONFIG_PATH = _env_catalog
_STATE_FILE = _DATA_DIR / "settings.json"
_PLAYERS_FILE = _DATA_DIR / "players.json"
_ADMIN_FILE = _DATA_DIR / "admin_steamids.json"
_ADMIN_EXAMPLE = _BUNDLE_DIR / "admin_steamids.example.json"
_SUPPORT_FILE = _DATA_DIR / "support_steamids.json"
_SUPPORT_EXAMPLE = _BUNDLE_DIR / "support_steamids.example.json"
_SERVERS_FILE = _DATA_DIR / "servers.json"
_TICKET_UPLOADS_DIR = _DATA_DIR / "ticket_uploads"
_ENCOMENDA_SHOWCASE_FILE = _DATA_DIR / "dino_order_color_showcases.json"
_ENCOMENDA_SHOWCASE_UPLOADS_DIR = _DATA_DIR / "encomenda_showcase_uploads"
_HOME_CARD_UPLOADS_DIR = _DATA_DIR / "home_card_uploads"
_ENCOMENDA_VITRINE_FILE = _DATA_DIR / "dino_order_vitrine.json"
_SEASON_PASS_CONFIG_FILE = _DATA_DIR / "season_pass_config.json"
_SEASON_PASS_CLAIMS_FILE = _DATA_DIR / "season_pass_claims.json"
_FAZENDA_CONFIG_FILE = _DATA_DIR / "fazenda_recursos_config.json"
_STEAMID64_RE = re.compile(r"^7656119\d{10}$")
_STEAM_OPENID_URL = "https://steamcommunity.com/openid/login"
_STEAM_CLAIMED_ID_RE = re.compile(r"^https?://steamcommunity\.com/openid/id/(\d+)$")

_DATABASE_URL = os.environ.get("ARKSHOP_DATABASE_URL", "").strip()
_STEAM_SESSION_REQUIRED_MESSAGE = "Faça login com Steam para continuar"
_ACTIVE_DATABASE_URL = ""

_RETRY_INTERVAL_SECONDS = int(os.environ.get("ARKSHOP_RETRY_INTERVAL", "60"))
_RETRY_BATCH_SIZE = int(os.environ.get("ARKSHOP_RETRY_BATCH", "20"))
# Manutenção do scheduler: batches menores + pausa entre jobs sob carga MySQL.
_SCHEDULER_MAINT_BATCH = max(1, int(os.environ.get("ARKSHOP_SCHEDULER_MAINT_BATCH", "15") or 15))
_SCHEDULER_OUTBOX_BATCH = max(1, int(os.environ.get("ARKSHOP_SCHEDULER_OUTBOX_BATCH", "40") or 40))
_SCHEDULER_JOB_PAUSE_SEC = float(os.environ.get("ARKSHOP_SCHEDULER_JOB_PAUSE", "0.5") or "0.5")
_SCHEDULER_TICK_LOCK = threading.Lock()

# Ã¢â€â‚¬Ã¢â€â‚¬ Security Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬

# Secret: env → ficheiro persistente (resolve_web_secret) → só então falha em produção.
# Evita ARKLAND-WebStore.exe a morrer no arranque quando o TEK não injectou ARKSHOP_WEB_SECRET.
_is_production = os.environ.get("ARKSHOP_ENV", "").strip().lower() == "production"
_is_frozen = getattr(sys, "frozen", False)
_secret_from_env = os.environ.get("ARKSHOP_WEB_SECRET", "").strip()
_session_days = max(1, int(os.environ.get("ARKSHOP_SESSION_DAYS", "30") or "30"))
if _secret_from_env:
    app.secret_key = _secret_from_env
elif _is_production or _is_frozen:
    try:
        app.secret_key = resolve_web_secret()
        log.info("ARKSHOP_WEB_SECRET resolvida via web_secret.txt / geração automática")
    except Exception as _sec_exc:
        log.error(
            "ARKSHOP_WEB_SECRET indisponível em produção/frozen — Web Store não inicia: %s",
            _sec_exc,
        )
        sys.exit(1)
else:
    app.secret_key = "arkshop-web-dev-secret-change-me-in-prod"
    log.warning(
        "ARKSHOP_WEB_SECRET não definida! Usando secret de desenvolvimento. "
        "Defina a variável de ambiente ARKSHOP_WEB_SECRET em produção."
    )

app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = _is_production or _is_frozen
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=_session_days)


def _ensure_admin_steamids_file() -> None:
    """Garante admin_steamids.json no diretório de dados (não no repositório)."""
    if _ADMIN_FILE.exists():
        return
    _ADMIN_FILE.parent.mkdir(parents=True, exist_ok=True)
    legacy = _BUNDLE_DIR / "admin_steamids.json"
    if legacy.is_file() and legacy.resolve() != _ADMIN_FILE.resolve():
        try:
            _ADMIN_FILE.write_text(legacy.read_text(encoding="utf-8"), encoding="utf-8")
            log.info("admin_steamids migrado de %s para %s", legacy, _ADMIN_FILE)
            return
        except Exception as exc:
            log.warning("Falha ao migrar admin_steamids legado: %s", exc)
    if _ADMIN_EXAMPLE.is_file():
        _ADMIN_FILE.write_text(_ADMIN_EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
    else:
        _ADMIN_FILE.write_text("[]\n", encoding="utf-8")
    log.info("admin_steamids criado em %s — adicione seu SteamID64", _ADMIN_FILE)


_ensure_admin_steamids_file()


def _ensure_support_steamids_file() -> None:
    """Garante support_steamids.json no diretório de dados (não no repositório)."""
    if _SUPPORT_FILE.exists():
        return
    _SUPPORT_FILE.parent.mkdir(parents=True, exist_ok=True)
    legacy = _BUNDLE_DIR / "support_steamids.json"
    if legacy.is_file() and legacy.resolve() != _SUPPORT_FILE.resolve():
        try:
            _SUPPORT_FILE.write_text(legacy.read_text(encoding="utf-8"), encoding="utf-8")
            log.info("support_steamids migrado de %s para %s", legacy, _SUPPORT_FILE)
            return
        except Exception as exc:
            log.warning("Falha ao migrar support_steamids legado: %s", exc)
    if _SUPPORT_EXAMPLE.is_file():
        _SUPPORT_FILE.write_text(_SUPPORT_EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
    else:
        _SUPPORT_FILE.write_text("[]\n", encoding="utf-8")
    log.info("support_steamids criado em %s — cadastre SteamIDs da equipe de suporte", _SUPPORT_FILE)


_ensure_support_steamids_file()

# API Key for CustomShop Ã¢â€ â€ arkshop_web internal communication
# Must be set via environment variable ARKSHOP_API_KEY
_ARKSHOP_API_KEY = os.environ.get("ARKSHOP_API_KEY", "").strip()
_ENCRYPTED_PREFIX = "ENC:"
_SENSITIVE_SETTINGS_KEYS = ("rcon_password", "db_password", "mp_access_token", "mp_webhook_secret", "steam_api_key", "ticket_discord_token", "server_agent_token", "azure_translator_key", "lumo_webhook_url", "lumo_bot_token")


def _get_lumo_fernet() -> Optional[Fernet]:
    """Lumo refuses to persist a webhook under the repository's public dev key."""
    if app.secret_key == "arkshop-web-dev-secret-change-me-in-prod":
        return None
    return _get_fernet()

_AMBER_SINGULAR = "Ambar"
_AMBER_PLURAL = "Ambares"
_AMBER_ICON_URL = "/ambar.png"
_DEFAULT_PUBLIC_BRAND = "ARKLAND DONATIONS"

# Rate limiter — defaults generosos p/ SPA (várias APIs por navegação).
# Rotas sensíveis usam @limiter.limit(..., override_defaults=True).
limiter = Limiter(
    get_remote_address,
    app=app,
    default_limits=["6000 per day", "600 per hour"],
    storage_uri="memory://",
)


def _is_api_request() -> bool:
    return (request.path or "").startswith("/api/")


@app.errorhandler(HTTPException)
def _api_http_exception_handler(exc: HTTPException):
    """Rotas /api/* sempre respondem JSON — evita HTML do Werkzeug/limiter no fetch()."""
    if not _is_api_request():
        if (
            exc.code == 404
            and request.method in ("GET", "HEAD")
            and "." not in Path(request.path).name
        ):
            return index()
        return exc
    msg = exc.description or exc.name or "Erro HTTP"
    if exc.code == 429:
        msg = "Muitas tentativas. Aguarde um momento e tente novamente."
    elif exc.code == 404:
        msg = "Endpoint não encontrado. Atualize a loja web se o erro persistir."
    return jsonify({"ok": False, "error": str(msg)}), exc.code


@app.errorhandler(Exception)
def _api_unhandled_exception_handler(exc: Exception):
    """500 em /api/* como JSON — sob saturação o browser recebia HTML e o catálogo quebrava."""
    if isinstance(exc, HTTPException):
        return _api_http_exception_handler(exc)
    if not _is_api_request():
        raise exc
    error_id = uuid.uuid4().hex[:12]
    log.exception("api_unhandled error_id=%s path=%s", error_id, getattr(request, "path", "?"))
    return jsonify({
        "ok": False,
        "error": "Erro interno temporário. Tente novamente em instantes.",
        "reference": error_id,
        "degraded": True,
    }), 500


# Encryption key for sensitive settings (RCON passwords etc.)
# Derived from app.secret_key — same key = same encryption
def _get_fernet() -> Optional[Fernet]:
    """Create a Fernet instance from app.secret_key.
    Returns None if secret_key is too short or unset."""
    sk = app.secret_key
    if not sk or len(sk) < 32:
        return None
    # Derive a 32-byte key using SHA-256
    # app.secret_key can be str or bytes; normalise to bytes for sha256
    sk_bytes = sk.encode("utf-8") if isinstance(sk, str) else sk
    key_bytes = hashlib.sha256(sk_bytes).digest()
    key_b64 = base64.urlsafe_b64encode(key_bytes)
    return Fernet(key_b64)


def _encrypt_value(plaintext: str) -> str:
    """Encrypt a value using Fernet. Returns plaintext if encryption is unavailable."""
    if not plaintext:
        return ""
    f = _get_fernet()
    if not f:
        return plaintext
    try:
        return _ENCRYPTED_PREFIX + f.encrypt(plaintext.encode("utf-8")).decode("utf-8")
    except Exception:
        return plaintext


def _decrypt_value(ciphertext: str) -> str:
    """Decrypt a value using Fernet. Returns original value on failure."""
    if not ciphertext:
        return ""
    if not ciphertext.startswith(_ENCRYPTED_PREFIX):
        return ciphertext
    f = _get_fernet()
    if not f:
        return ciphertext
    try:
        token = ciphertext[len(_ENCRYPTED_PREFIX):]
        return f.decrypt(token.encode("utf-8")).decode("utf-8")
    except Exception:
        return ciphertext


# Ã¢â€â‚¬Ã¢â€â‚¬ Idempotency Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬

_used_idempotency_keys: dict[str, datetime] = {}
_IDEMPOTENCY_EXPIRE_SECONDS = 3600

try:
    import idempotency_store as _idempotency_store

    _idempotency_store.configure(_DATA_DIR / "idempotency_keys.sqlite")
    _IDEMPOTENCY_PERSIST = True
except Exception as _idem_cfg_exc:
    _IDEMPOTENCY_PERSIST = False
    log.warning("idempotency_store indisponível — memória only: %s", _idem_cfg_exc)


def _check_idempotency(key: str) -> bool:
    """Returns True if this is the FIRST time this key is seen (not a duplicate)."""
    if not key:
        return True
    if _IDEMPOTENCY_PERSIST:
        try:
            return _idempotency_store.claim(key, ttl_sec=_IDEMPOTENCY_EXPIRE_SECONDS)
        except Exception:
            pass
    now = _now()
    expired = [
        k for k, ts in _used_idempotency_keys.items()
        if (now - ts).total_seconds() > _IDEMPOTENCY_EXPIRE_SECONDS
    ]
    for k in expired:
        _used_idempotency_keys.pop(k, None)
    if key in _used_idempotency_keys:
        return False
    _used_idempotency_keys[key] = now
    return True


def _release_idempotency_key(key: str) -> None:
    if not key:
        return
    if _IDEMPOTENCY_PERSIST:
        try:
            _idempotency_store.release(key)
        except Exception:
            pass
    _used_idempotency_keys.pop(key, None)


# Ã¢â€â‚¬Ã¢â€â‚¬ API Key auth Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬

def api_key_required(allow_admin_session: bool = False) -> Callable[..., Any]:
    """Validate the X-API-Key header for internal arkshop_web communication."""

    def decorator(f: Callable[..., Any]) -> Callable[..., Any]:
        @functools.wraps(f)
        def decorated_function(*args: Any, **kwargs: Any) -> Any:
            api_key = request.headers.get("X-API-Key", "").strip()

            # Check API key first (strict)
            if api_key and _ARKSHOP_API_KEY and api_key == _ARKSHOP_API_KEY:
                return f(*args, **kwargs)

            # Optionally allow admin via session (for development/testing)
            if allow_admin_session:
                steam_id = _steam_id_from_session()
                if steam_id and _is_admin_steamid(steam_id):
                    return f(*args, **kwargs)

            return jsonify({"ok": False, "error": "Unauthorized"}), 401
        return decorated_function

    return decorator


def _warn_missing_arkshop_api_key_on_boot() -> None:
    """Production requires ARKSHOP_API_KEY; CustomShop must authenticate."""
    if os.environ.get("ARKSHOP_SKIP_DB_BOOT") == "1":
        return
    if _ARKSHOP_API_KEY:
        return
    env = (
        os.environ.get("ARKSHOP_ENV", "")
        or os.environ.get("FLASK_ENV", "")
        or os.environ.get("ENV", "")
    ).strip().lower()
    is_prod = env in ("prod", "production")
    require = is_prod or os.environ.get("ARKSHOP_REQUIRE_API_KEY", "").strip() in (
        "1", "true", "yes",
    )
    msg = (
        "ARKSHOP_API_KEY não definida — rotas internas /api/pending/* "
        "rejeitam o CustomShop (401)."
    )
    if require:
        log.error(msg)
        if os.environ.get("ARKSHOP_API_KEY_FAIL_BOOT", "").strip() in ("1", "true", "yes"):
            raise RuntimeError(msg)
    else:
        log.warning(msg)


# Pool dedicado a operações admin pesadas (sync-all, catalog-feed async).
_ADMIN_HEAVY_EXECUTOR = ThreadPoolExecutor(
    max_workers=max(1, min(4, int(os.environ.get("ARKSHOP_ADMIN_WORKERS", "2") or 2))),
    thread_name_prefix="arkshop-admin-heavy",
)


# Ã¢â€â‚¬Ã¢â€â‚¬ ORM Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬

class Base(DeclarativeBase):
    pass


class FarmPlayerState(Base):
    __tablename__ = "farm_player_states"

    steam_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    stock_json: Mapped[str] = mapped_column(Text, default="{}")
    server_id: Mapped[str] = mapped_column(String(64), default="default")
    plugin_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class FarmPlayerResource(Base):
    __tablename__ = "farm_player_resources"

    steam_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    resource_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    share_key: Mapped[str] = mapped_column(String(64), primary_key=True, default="default")
    stock: Mapped[int] = mapped_column(Integer, default=0)
    active: Mapped[bool] = mapped_column(Boolean, default=False)
    last_accrual_utc: Mapped[int] = mapped_column(BigInteger, default=0)
    full_at_utc: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    server_id: Mapped[str] = mapped_column(String(64), default="default")
    plugin_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class FarmResourceCatalog(Base):
    """Configuração carregada pelo plugin e compartilhada com Minha Área."""
    __tablename__ = "farm_resource_catalog"

    server_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    resource_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    share_key: Mapped[str] = mapped_column(String(64), default="default", index=True)
    category: Mapped[str] = mapped_column(String(40), default="default")
    resource_name: Mapped[str] = mapped_column(String(160))
    item_class: Mapped[str] = mapped_column(String(255), default="")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    output_quantity: Mapped[int] = mapped_column(Integer, default=1)
    interval_seconds: Mapped[int] = mapped_column(Integer, default=3600)
    stack_size: Mapped[int] = mapped_column(Integer, default=25)
    capacity: Mapped[int] = mapped_column(Integer, default=200)
    config_revision: Mapped[str] = mapped_column(String(64), default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class FarmShareConfig(Base):
    """Configuração mestre por grupo de servidores da Fazenda."""
    __tablename__ = "farm_share_configs"

    share_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    config_json: Mapped[str] = mapped_column(Text)
    revision: Mapped[str] = mapped_column(String(64), index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class FarmServerConfig(Base):
    """Configuracao mestre independente por servidor da Fazenda."""
    __tablename__ = "farm_server_configs"

    server_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    share_key: Mapped[str] = mapped_column(String(64), default="default", index=True)
    config_json: Mapped[str] = mapped_column(Text)
    revision: Mapped[str] = mapped_column(String(64), index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class FarmUploadedResource(Base):
    __tablename__ = "farm_uploaded_resources"

    steam_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    upload_id: Mapped[str] = mapped_column(String(180), primary_key=True)
    share_key: Mapped[str] = mapped_column(String(64), primary_key=True, default="default")
    resource_id: Mapped[str] = mapped_column(String(100), index=True)
    resource_name: Mapped[str] = mapped_column(String(160))
    item_class: Mapped[str] = mapped_column(String(255), default="")
    display_name: Mapped[str] = mapped_column(String(160), default="")
    item_quantity: Mapped[int] = mapped_column(Integer, default=1)
    blob_size: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(32), default="active", index=True)
    server_id: Mapped[str] = mapped_column(String(64), default="default")
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
    item_blob: Mapped[bytes] = mapped_column(LargeBinary(length=8 * 1024 * 1024))


class FarmRedemption(Base):
    __tablename__ = "farm_redemptions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    steam_id: Mapped[str] = mapped_column(String(32), index=True)
    share_key: Mapped[str] = mapped_column(String(64), default="default", index=True)
    resource_id: Mapped[str] = mapped_column(String(100))
    resource_name: Mapped[str] = mapped_column(String(160))
    amount: Mapped[int] = mapped_column(Integer)
    delivered_amount: Mapped[int] = mapped_column(Integer, default=0)
    stack_size: Mapped[int] = mapped_column(Integer, default=25)
    status: Mapped[str] = mapped_column(String(32), default="PENDENTE", index=True)
    claimed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC), index=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class FarmProducedItem(Base):
    __tablename__ = "farm_produced_items"
    __table_args__ = (UniqueConstraint(
        "share_key", "steam_id", "resource_id", "cycle_id", "stack_index",
        name="uq_farm_produced_cycle_stack"),)

    id: Mapped[str] = mapped_column(String(180), primary_key=True)
    steam_id: Mapped[str] = mapped_column(String(32), index=True)
    share_key: Mapped[str] = mapped_column(String(64), default="default", index=True)
    resource_id: Mapped[str] = mapped_column(String(100), index=True)
    cycle_id: Mapped[str] = mapped_column(String(180))
    stack_index: Mapped[int] = mapped_column(Integer, default=0)
    quantity: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(32), default="AVAILABLE", index=True)
    redemption_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    item_blob: Mapped[bytes] = mapped_column(LargeBinary)
    produced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class FarmRedemptionDelivery(Base):
    __tablename__ = "farm_redemption_deliveries"
    __table_args__ = (UniqueConstraint(
        "redemption_id", "stack_index", name="uq_farm_redemption_stack"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    redemption_id: Mapped[str] = mapped_column(String(36), index=True)
    stack_index: Mapped[int] = mapped_column(Integer)
    quantity: Mapped[int] = mapped_column(Integer)
    produced_item_id: Mapped[str | None] = mapped_column(String(180), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="PENDENTE")
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class FarmRedemptionDeliveryItem(Base):
    __tablename__ = "farm_redemption_delivery_items"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    delivery_id: Mapped[int] = mapped_column(BigInteger, index=True)
    produced_item_id: Mapped[str] = mapped_column(String(180), index=True)
    quantity: Mapped[int] = mapped_column(Integer)


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    steam_id: Mapped[str] = mapped_column(String(32), index=True)
    server_id: Mapped[str] = mapped_column(String(64), default="default", index=True)
    item_type: Mapped[str] = mapped_column(String(32), default="shop")
    item_id: Mapped[str] = mapped_column(String(128), index=True)
    amount: Mapped[int] = mapped_column(Integer, default=1)
    points_spent: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(32), default="PENDENTE", index=True)
    # SeasonLand kits: `__admin_skip_kit_limit__|sp:{season}:{track}:{level}:…`
    # (prod IDs ~67–84 chars; 64 estourou — DataError 1406).
    original_order_id: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    contested: Mapped[bool] = mapped_column(Boolean, default=False)
    payload_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), index=True
    )
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class OrderAttempt(Base):
    __tablename__ = "order_attempts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[str] = mapped_column(String(64), index=True)
    success: Mapped[bool] = mapped_column(Boolean, default=False)
    command: Mapped[str] = mapped_column(Text)
    response: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC), index=True)


class Dispute(Base):
    __tablename__ = "disputes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[str] = mapped_column(String(64), index=True)
    steam_id: Mapped[str] = mapped_column(String(32), index=True)
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), default="ABERTO", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class Rebuy(Base):
    __tablename__ = "rebuys"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    steam_id: Mapped[str] = mapped_column(String(32), index=True)
    original_order_id: Mapped[str] = mapped_column(String(64), index=True)
    new_order_id: Mapped[str] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class ShopAdmin(Base):
    __tablename__ = "shop_admins"

    steam_id: Mapped[str] = mapped_column(String(32), primary_key=True)


class ShopSupport(Base):
    """Equipe de suporte — acesso à fila de tickets sem permissões de admin."""

    __tablename__ = "shop_support"

    steam_id: Mapped[str] = mapped_column(String(32), primary_key=True)


class StoreUser(Base):
    """Conta web — criada no primeiro login Steam; base do painel admin de jogadores."""

    __tablename__ = "store_users"

    steam_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    display_name: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    steam_persona: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    site_access_blocked: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    ban_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), index=True
    )
    last_login_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    regulamento_accepted_version: Mapped[str | None] = mapped_column(String(16), nullable=True)
    regulamento_accepted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    fixed_lottery_number: Mapped[int | None] = mapped_column(Integer, nullable=True, unique=True)


class PointPayment(Base):
    __tablename__ = "point_payments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    payment_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    mp_payment_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    steam_id: Mapped[str] = mapped_column(String(32), index=True)
    package_id: Mapped[str] = mapped_column(String(64))
    amount_brl: Mapped[float] = mapped_column(Float, default=0.0)
    points: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(32), default="PENDENTE", index=True)
    pix_qr_base64: Mapped[str | None] = mapped_column(Text, nullable=True)
    pix_copy_paste: Mapped[str | None] = mapped_column(Text, nullable=True)
    payer_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    payment_method: Mapped[str] = mapped_column(String(16), default="pix", index=True)
    credited: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), index=True
    )
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_type: Mapped[str] = mapped_column(String(64), index=True)
    severity: Mapped[str] = mapped_column(String(16), default="info")
    source: Mapped[str] = mapped_column(String(32), default="web")
    actor_type: Mapped[str] = mapped_column(String(16), default="system")
    actor_steam_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    target_steam_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    order_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    server_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    item_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    item_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    amount: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status_before: Mapped[str | None] = mapped_column(String(32), nullable=True)
    status_after: Mapped[str | None] = mapped_column(String(32), nullable=True)
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    payload_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(45), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), index=True
    )


class AdminReissue(Base):
    __tablename__ = "admin_reissues"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    admin_steam_id: Mapped[str] = mapped_column(String(32), index=True)
    player_steam_id: Mapped[str] = mapped_column(String(32), index=True)
    original_order_id: Mapped[str] = mapped_column(String(64), index=True)
    new_order_id: Mapped[str] = mapped_column(String(64), index=True)
    reason: Mapped[str] = mapped_column(Text)
    force_reset: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class MarketSpecies(Base):
    __tablename__ = "market_species"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    species_key: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    catalog_item_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    display_name: Mapped[str] = mapped_column(String(128))
    blueprint_path: Mapped[str] = mapped_column(String(512), default="")
    reference_level: Mapped[int] = mapped_column(Integer, default=1)
    root_value: Mapped[int] = mapped_column(Integer, default=0)
    tier: Mapped[str] = mapped_column(String(8), default="B")
    breeding_difficulty: Mapped[str | None] = mapped_column(String(32), nullable=True)
    breeding_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="PRE_REGISTERED", index=True)
    shop_price_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    activated_by: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )


class MarketSpeciesStatMultiplier(Base):
    __tablename__ = "market_species_stat_multipliers"
    __table_args__ = (
        UniqueConstraint("species_id", "stat_key", name="uq_market_species_stat"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    species_id: Mapped[int] = mapped_column(Integer, index=True)
    stat_key: Mapped[str] = mapped_column(String(32))
    multiplier: Mapped[int] = mapped_column(Integer, default=0)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class MarketSpeciesAlias(Base):
    """Variantes de loja/blueprint que compartilham a mesma economia (ex.: Rex Tek → rex)."""
    __tablename__ = "market_species_aliases"
    __table_args__ = (
        UniqueConstraint("catalog_item_id", name="uq_market_species_alias_catalog"),
        UniqueConstraint("blueprint_norm", name="uq_market_species_alias_bp"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    species_id: Mapped[int] = mapped_column(Integer, index=True)
    catalog_item_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    blueprint_path: Mapped[str] = mapped_column(String(512), default="")
    blueprint_norm: Mapped[str] = mapped_column(String(512), default="", index=True)
    variant_label: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )


class MarketPlayerProfile(Base):
    __tablename__ = "market_player_profile"

    steam_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    market_display_name: Mapped[str] = mapped_column(String(32))
    name_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    commerce_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )


class MarketCryopodVault(Base):
    __tablename__ = "market_cryopod_vault"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    seller_steam_id: Mapped[str] = mapped_column(String(32), index=True)
    item_blob: Mapped[bytes] = mapped_column(LargeBinary)
    blob_hash: Mapped[str] = mapped_column(String(64), index=True)
    metadata_json: Mapped[str] = mapped_column(Text)
    species_key: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    market_trace_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    parser_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )


class MarketListing(Base):
    __tablename__ = "market_listings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    vault_id: Mapped[int] = mapped_column(Integer)
    seller_steam_id: Mapped[str] = mapped_column(String(32), index=True)
    species_key: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(32), default="DRAFT", index=True)
    price_mode: Mapped[str] = mapped_column(String(16), default="ABSOLUTE")
    price_absolute: Mapped[int | None] = mapped_column(Integer, nullable=True)
    price_offset_percent: Mapped[int | None] = mapped_column(Integer, nullable=True)
    computed_base_value: Mapped[int] = mapped_column(Integer, default=0)
    effective_price: Mapped[int] = mapped_column(Integer, default=0)
    buyer_steam_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    market_trace_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    dino_display_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    custom_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    category: Mapped[str | None] = mapped_column(String(16), nullable=True)
    custom_description: Mapped[str | None] = mapped_column(String(300), nullable=True)
    stat_health: Mapped[int] = mapped_column(Integer, default=0)
    stat_melee: Mapped[int] = mapped_column(Integer, default=0)
    stat_weight: Mapped[int] = mapped_column(Integer, default=0)
    stat_stamina: Mapped[int] = mapped_column(Integer, default=0)
    stat_oxygen: Mapped[int] = mapped_column(Integer, default=0)
    stat_food: Mapped[int] = mapped_column(Integer, default=0)
    stat_speed: Mapped[int] = mapped_column(Integer, default=0)
    mutations_male: Mapped[int] = mapped_column(Integer, default=0)
    mutations_female: Mapped[int] = mapped_column(Integer, default=0)
    dino_level: Mapped[int] = mapped_column(Integer, default=0)
    imprint_pct: Mapped[float] = mapped_column(Float, default=0.0)
    is_female: Mapped[bool] = mapped_column(Boolean, default=False)
    is_neutered: Mapped[bool] = mapped_column(Boolean, default=False)
    metadata_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
        index=True,
    )
    sold_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    tribe_split_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    split_snapshot: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Casal M+F (§8.7.3): vínculo bidirecional; primário = menor listing_id
    pair_mate_listing_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    pair_group_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)


class MarketTransaction(Base):
    __tablename__ = "market_transactions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    listing_id: Mapped[int] = mapped_column(Integer, index=True)
    buyer_steam_id: Mapped[str] = mapped_column(String(32), index=True)
    seller_steam_id: Mapped[str] = mapped_column(String(32), index=True)
    price_paid: Mapped[int] = mapped_column(Integer, default=0)
    base_value_at_sale: Mapped[int] = mapped_column(Integer, default=0)
    fee_amount: Mapped[int] = mapped_column(Integer, default=0)
    buyer_points_before: Mapped[int | None] = mapped_column(Integer, nullable=True)
    buyer_points_after: Mapped[int | None] = mapped_column(Integer, nullable=True)
    seller_points_before: Mapped[int | None] = mapped_column(Integer, nullable=True)
    seller_points_after: Mapped[int | None] = mapped_column(Integer, nullable=True)
    market_trace_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), index=True
    )


class MarketClaim(Base):
    __tablename__ = "market_claims"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    listing_id: Mapped[int] = mapped_column(Integer, index=True)
    recipient_steam_id: Mapped[str] = mapped_column(String(32), index=True)
    claim_type: Mapped[str] = mapped_column(String(32), default="BUYER")
    status: Mapped[str] = mapped_column(String(32), default="PENDENTE", index=True)
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    market_trace_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    claim_reserved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    claim_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    claim_status: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)


class SupportTicket(Base):
    """Ticket de suporte: jogador para administrador (MVP 1.9.149)."""

    __tablename__ = "support_tickets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    steam_id: Mapped[str] = mapped_column(String(32), index=True)
    player_name: Mapped[str] = mapped_column(String(128), default="")
    discord_user_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    discord_username: Mapped[str | None] = mapped_column(String(128), nullable=True)
    subject: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(64), default="geral", index=True)
    priority: Mapped[str] = mapped_column(String(16), default="normal", index=True)
    status: Mapped[str] = mapped_column(String(32), default="AGUARDANDO_SUPORTE", index=True)
    order_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    listing_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    claim_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    market_trace_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    assigned_admin_steam_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SupportTicketMessage(Base):
    __tablename__ = "support_ticket_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticket_id: Mapped[int] = mapped_column(Integer, index=True)
    author_type: Mapped[str] = mapped_column(String(16), default="player")
    author_steam_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    author_name: Mapped[str] = mapped_column(String(128), default="")
    body: Mapped[str] = mapped_column(Text)
    links_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )


class SupportTicketAttachment(Base):
    __tablename__ = "support_ticket_attachments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticket_id: Mapped[int] = mapped_column(Integer, index=True)
    message_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    filename: Mapped[str] = mapped_column(String(255))
    original_filename: Mapped[str] = mapped_column(String(255))
    mime_type: Mapped[str] = mapped_column(String(128), default="application/octet-stream")
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    storage_path: Mapped[str] = mapped_column(String(512))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )


class SupportTicketHistory(Base):
    """Histórico / trilha de auditoria de um ticket."""

    __tablename__ = "support_ticket_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticket_id: Mapped[int] = mapped_column(Integer, index=True)
    event_type: Mapped[str] = mapped_column(String(32))
    actor_steam_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    actor_name: Mapped[str] = mapped_column(String(128), default="")
    field_name: Mapped[str | None] = mapped_column(String(32), nullable=True)
    old_value: Mapped[str | None] = mapped_column(String(256), nullable=True)
    new_value: Mapped[str | None] = mapped_column(String(256), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), index=True
    )


class SupportTicketDiscordLink(Base):
    __tablename__ = "support_ticket_discord_links"

    steam_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    discord_user_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    discord_username: Mapped[str | None] = mapped_column(String(128), nullable=True)
    link_method: Mapped[str] = mapped_column(String(16), default="manual")
    linked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )


class SupportTicketDiscordLinkCode(Base):
    __tablename__ = "support_ticket_discord_link_codes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(96), unique=True, index=True)
    steam_id: Mapped[str] = mapped_column(String(32), index=True)
    discord_user_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    discord_username: Mapped[str | None] = mapped_column(String(128), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), index=True
    )


class UserNotification(Base):
    """Notificação in-app para jogadores."""

    __tablename__ = "user_notifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    steam_id: Mapped[str] = mapped_column(String(32), index=True)
    type: Mapped[str] = mapped_column(String(64), default="general", index=True)
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text, default="")
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    link_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    link_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), index=True
    )


class MarketAuditEvent(Base):
    __tablename__ = "market_audit_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    market_trace_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    event_type: Mapped[str] = mapped_column(String(64), index=True)
    severity: Mapped[str] = mapped_column(String(16), default="INFO")
    steam_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    counterparty_steam_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    market_display_name: Mapped[str | None] = mapped_column(String(32), nullable=True)
    listing_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    vault_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    claim_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    blob_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    computed_base_value: Mapped[int | None] = mapped_column(Integer, nullable=True)
    effective_price: Mapped[int | None] = mapped_column(Integer, nullable=True)
    points_delta: Mapped[int | None] = mapped_column(Integer, nullable=True)
    points_before: Mapped[int | None] = mapped_column(Integer, nullable=True)
    points_after: Mapped[int | None] = mapped_column(Integer, nullable=True)
    parser_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    plugin_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    web_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    source: Mapped[str] = mapped_column(String(16), default="web")
    metadata_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), index=True
    )


# Ã¢â€â‚¬Ã¢â€â‚¬ DB setup Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬
# Fase 1: defaults em db_pool.py (pool_size=20, overflow=10, recycle=1800).
# Waitress threads devem ficar ≤ pool_size (ideal 4–8 — outro agente).
# PROIBIDO segurar sessão durante RCON/Steam/MP → _release_db_session(..., force=True)
# ou helpers _db_session_cm / _release_before_external_io.
_DEFAULT_DB_POOL_SIZE = DEFAULT_DB_POOL_SIZE
_DEFAULT_DB_MAX_OVERFLOW = DEFAULT_DB_MAX_OVERFLOW
_DEFAULT_DB_POOL_RECYCLE = DEFAULT_DB_POOL_RECYCLE
_DEFAULT_DB_POOL_TIMEOUT = DEFAULT_DB_POOL_TIMEOUT

_ENGINE: Any = None
_SessionLocal: Any = None  # set by _configure_database(); None only before first DB config
_DB_CONNECT_ARGS: dict[str, Any] = {}
_STORE_USERS_SCHEMA_READY = False
_STORE_USERS_SCHEMA_LOCK = threading.Lock()
_HOT_PATH_INDEXES_READY = False
_HOT_PATH_INDEXES_LOCK = threading.Lock()
_HOT_PATH_INDEXES_ASYNC_GATE = threading.BoundedSemaphore(1)
_HOT_PATH_INDEXES_NEXT_TRY_AT = 0.0
_HOT_PATH_INDEXES_FAIL_STREAK = 0
_HOT_PATH_INDEXES_LAST_ERROR = ""
_HOT_PATH_INDEXES_AUTH_COOLDOWN_S = 300.0
_STEAM_ID_COLLATION_NORMALIZED = False
_TABLE_EXISTS_CACHE: dict[str, bool] = {}


def _reset_schema_runtime_flags() -> None:
    """Limpa caches de schema ao trocar/recriar o engine."""
    global _STORE_USERS_SCHEMA_READY, _HOT_PATH_INDEXES_READY, _STEAM_ID_COLLATION_NORMALIZED
    global _ENTITLEMENTS_SCHEMA_READY
    global _HOT_PATH_INDEXES_NEXT_TRY_AT, _HOT_PATH_INDEXES_FAIL_STREAK, _HOT_PATH_INDEXES_LAST_ERROR
    _STORE_USERS_SCHEMA_READY = False
    _HOT_PATH_INDEXES_READY = False
    _STEAM_ID_COLLATION_NORMALIZED = False
    _ENTITLEMENTS_SCHEMA_READY = False
    _HOT_PATH_INDEXES_NEXT_TRY_AT = 0.0
    _HOT_PATH_INDEXES_FAIL_STREAK = 0
    _HOT_PATH_INDEXES_LAST_ERROR = ""
    _TABLE_EXISTS_CACHE.clear()


def _db_table_exists(engine: Any, table_name: str) -> bool:
    """Cacheia positivo e negativo — miss negativo sem cache re-inspeta o schema a cada request."""
    if table_name in _TABLE_EXISTS_CACHE:
        return bool(_TABLE_EXISTS_CACHE[table_name])
    try:
        from sqlalchemy import inspect

        exists = table_name in set(inspect(engine).get_table_names())
        _TABLE_EXISTS_CACHE[table_name] = bool(exists)
        return bool(exists)
    except Exception:
        # Não cacheia falha transitória — próximo request pode retentar.
        return False


def _clear_table_exists_cache() -> None:
    _TABLE_EXISTS_CACHE.clear()


def _safe_db_log_fields(url: str) -> dict[str, Any]:
    """Extrai host/database para log sem expor credenciais."""
    s = (url or "").strip()
    if not s:
        return {}
    try:
        after_at = s.split("@", 1)[1] if "@" in s else s
        host_part, _, path_part = after_at.partition("/")
        host_port = host_part.split("?")[0]
        if ":" in host_port:
            host, _, port_s = host_port.rpartition(":")
            port = int(port_s) if port_s.isdigit() else None
        else:
            host, port = host_port, None
        db_name = path_part.split("?")[0] if path_part else None
        out: dict[str, Any] = {}
        if host:
            out["host"] = host
        if port:
            out["port"] = port
        if db_name:
            out["database"] = db_name
        return out
    except Exception:
        return {"configured": True}


def _build_database_url_from_settings(settings: dict[str, Any]) -> str:
    explicit_url = str(settings.get("database_url", "")).strip()
    if explicit_url:
        return explicit_url

    host = str(settings.get("db_host", "")).strip()
    name = str(settings.get("db_name", "")).strip()
    user = str(settings.get("db_user", "")).strip()
    password = str(settings.get("db_password", "")).strip()
    port = int(settings.get("db_port", 3306) or 3306)
    if not host or not name or not user:
        return ""

    user_q = urllib.parse.quote_plus(user)
    pass_q = urllib.parse.quote_plus(password)
    return f"mysql+pymysql://{user_q}:{pass_q}@{host}:{port}/{name}?charset=utf8mb4"


def _load_state_settings_snapshot() -> dict[str, Any]:
    if not _STATE_FILE.exists():
        return {}
    try:
        raw = json.loads(_STATE_FILE.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


def _resolve_database_url(settings: dict[str, Any] | None = None) -> str:
    # Se settings foram explicitamente fornecidas, tenta construir a URL a partir delas primeiro.
    # Isso garante que 'save_settings' use as novas credenciais salvas, não a env var antiga.
    if settings is not None:
        url_from_settings = _build_database_url_from_settings(settings)
        if url_from_settings:
            return url_from_settings
    # Fallback: env var de ambiente (definida no início do processo)
    if _DATABASE_URL:
        return _DATABASE_URL
    # Último fallback: lê settings do disco
    if settings is None:
        settings = _load_state_settings_snapshot()
    return _build_database_url_from_settings(settings)


_STEAM_ID_COLLATION = "utf8mb4_unicode_ci"

# Colunas steam_id usadas em JOINs/comparações entre tabelas (legado vs SQLAlchemy).
_STEAM_ID_VARCHAR_COLUMNS: tuple[tuple[str, str], ...] = (
    ("store_users", "steam_id"),
    ("players", "steam_id"),
    ("market_player_profile", "steam_id"),
    ("orders", "steam_id"),
    ("point_payments", "steam_id"),
    ("player_entitlements", "steam_id"),
    ("shop_admins", "steam_id"),
    ("shop_support", "steam_id"),
    ("rebuys", "steam_id"),
    ("disputes", "steam_id"),
    ("market_cryopod_vault", "seller_steam_id"),
    ("market_listings", "seller_steam_id"),
    ("market_listings", "buyer_steam_id"),
    ("market_transactions", "buyer_steam_id"),
    ("market_transactions", "seller_steam_id"),
    ("market_claims", "recipient_steam_id"),
    ("market_audit_events", "steam_id"),
    ("market_audit_events", "counterparty_steam_id"),
    ("support_tickets", "steam_id"),
    ("support_tickets", "assigned_admin_steam_id"),
    ("support_ticket_messages", "author_steam_id"),
    ("support_ticket_discord_links", "steam_id"),
    ("support_ticket_discord_link_audit", "steam_id"),
)


def _steam_id_on_sql(left: str, right: str, *, mysql: bool = True) -> str:
    """Comparação steam_id segura quando collations divergem (general_ci vs unicode_ci).

    Após `_ensure_steam_id_collation`, usa igualdade simples para o optimizer
    conseguir usar índices em JOINs (COLLATE nas duas pontas impede index lookup).
    """
    if not mysql or _STEAM_ID_COLLATION_NORMALIZED:
        return f"{left} = {right}"
    coll = _STEAM_ID_COLLATION
    return f"{left} COLLATE {coll} = {right} COLLATE {coll}"


def _column_is_primary_key(conn: Any, table: str, column: str) -> bool:
    """True se a coluna faz parte da PRIMARY KEY da tabela (information_schema)."""
    row = conn.execute(
        text(
            "SELECT 1 FROM information_schema.KEY_COLUMN_USAGE "
            "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = :tbl "
            "AND COLUMN_NAME = :col AND CONSTRAINT_NAME = 'PRIMARY' LIMIT 1"
        ),
        {"tbl": table, "col": column},
    ).fetchone()
    return row is not None


def _is_multiple_primary_key_error(exc: BaseException) -> bool:
    orig = getattr(exc, "orig", None)
    if orig is not None and getattr(orig, "args", None):
        if orig.args[0] == 1068:
            return True
    msg = str(exc).lower()
    return "1068" in msg or "multiple primary key" in msg


def _build_steam_id_collation_modify_sql(
    table: str,
    column: str,
    col_type: str,
    null_sql: str,
    *,
    key_flag: str,
    is_pk_column: bool,
) -> str:
    """ALTER MODIFY só para collation — não redeclara PK existente (MariaDB erro 1068)."""
    key_sql = ""
    if key_flag == "PRI" and not is_pk_column:
        key_sql = " PRIMARY KEY"
    return (
        f"ALTER TABLE `{table}` MODIFY `{column}` {col_type} "
        f"CHARACTER SET utf8mb4 COLLATE {_STEAM_ID_COLLATION} "
        f"{null_sql}{key_sql}"
    )


def _ensure_steam_id_collation(engine: Any) -> None:
    """Normaliza collation de colunas steam_id para evitar erro 1267 em JOINs MySQL."""
    if "mysql" not in str(engine.url).lower():
        return
    changed = 0
    with engine.connect() as conn:
        for table, column in _STEAM_ID_VARCHAR_COLUMNS:
            if not _db_table_exists(engine, table):
                continue
            row = conn.execute(
                text(f"SHOW FULL COLUMNS FROM `{table}` LIKE :col"),
                {"col": column},
            ).fetchone()
            if row is None:
                continue
            col_type = str(row[1] or "")
            collation = str(row[2] or "")
            null_flag = str(row[3] or "")
            key_flag = str(row[4] or "")
            if not col_type.lower().startswith("varchar") or collation == _STEAM_ID_COLLATION:
                continue
            null_sql = "NULL" if null_flag == "YES" else "NOT NULL"
            is_pk = _column_is_primary_key(conn, table, column)
            alter_sql = _build_steam_id_collation_modify_sql(
                table,
                column,
                col_type,
                null_sql,
                key_flag=key_flag,
                is_pk_column=is_pk,
            )
            try:
                conn.execute(text(alter_sql))
            except Exception as exc:
                if _is_multiple_primary_key_error(exc):
                    log.warning(
                        "steam_id: %s.%s — retry MODIFY sem PRIMARY KEY (1068)",
                        table,
                        column,
                    )
                    conn.execute(
                        text(
                            _build_steam_id_collation_modify_sql(
                                table,
                                column,
                                col_type,
                                null_sql,
                                key_flag="",
                                is_pk_column=True,
                            )
                        )
                    )
                else:
                    raise
            changed += 1
        if changed:
            conn.commit()
            log.info(
                "steam_id: %s coluna(s) normalizadas para %s",
                changed,
                _STEAM_ID_COLLATION,
            )
    global _STEAM_ID_COLLATION_NORMALIZED
    _STEAM_ID_COLLATION_NORMALIZED = True


def _ensure_audit_text_utf8mb4(engine: Any) -> None:
    """Permite que audit_events persista Unicode completo em bancos legados."""
    if "mysql" not in str(engine.url).lower():
        return

    changed: list[str] = []
    with engine.connect() as conn:
        if conn.execute(text("SHOW TABLES LIKE 'audit_events'")).fetchone() is None:
            return
        for column in ("message", "payload_json"):
            row = conn.execute(
                text("SHOW FULL COLUMNS FROM `audit_events` LIKE :col"),
                {"col": column},
            ).fetchone()
            if row is None:
                continue
            collation = str(row[2] or "").lower()
            if collation.startswith("utf8mb4_"):
                continue

            # The model uses Text; keep a text-family width already in use so
            # this migration never narrows existing audit data.
            col_type = str(row[1] or "").lower()
            if col_type not in {"tinytext", "text", "mediumtext", "longtext"}:
                col_type = "text"
            conn.execute(
                text(
                    f"ALTER TABLE `audit_events` MODIFY `{column}` {col_type.upper()} "
                    "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL"
                )
            )
            changed.append(column)
        if changed:
            conn.commit()
            log.info(
                "audit_events: coluna(s) %s normalizadas para utf8mb4",
                ", ".join(changed),
            )


def _mysql_index_exists(conn: Any, table: str, index_name: str) -> bool:
    row = conn.execute(
        text(
            "SELECT 1 FROM information_schema.statistics "
            "WHERE table_schema = DATABASE() AND table_name = :tbl "
            "AND index_name = :idx LIMIT 1"
        ),
        {"tbl": table, "idx": index_name},
    ).fetchone()
    return row is not None


_HOT_PATH_INDEX_SPECS: list[tuple[str, str, str]] = [
    # Jogadores / contas web
    ("store_users", "ix_store_users_last_login_at", "(last_login_at)"),
    ("store_users", "ix_store_users_created_at", "(created_at)"),
    # Pedidos / entregas pendentes
    ("orders", "ix_orders_original_order_id", "(original_order_id)"),
    ("orders", "ix_orders_steam_created", "(steam_id, created_at)"),
    ("orders", "ix_orders_steam_type_status", "(steam_id, item_type, status)"),
    ("orders", "ix_orders_status_created", "(status, created_at)"),
    ("orders", "ix_orders_steam_status", "(steam_id, status)"),
    # Pagamentos / Dpações
    ("point_payments", "ix_point_payments_steam_created", "(steam_id, created_at)"),
    ("point_payments", "ix_point_payments_status_created", "(status, created_at)"),
    # Mercado (listings / claims / txs)
    ("market_listings", "idx_market_listings_seller_status", "(seller_steam_id, status)"),
    ("market_listings", "idx_market_listings_status_price", "(status, species_key, effective_price)"),
    ("market_listings", "idx_market_listings_status_updated", "(status, updated_at)"),
    ("market_claims", "idx_market_claims_recipient_status", "(recipient_steam_id, status)"),
    ("market_claims", "idx_market_claims_status_expires", "(status, claim_expires_at)"),
    ("market_transactions", "idx_market_tx_seller_created", "(seller_steam_id, created_at)"),
    # Audit admin
    ("audit_events", "idx_audit_events_type_created", "(event_type, created_at)"),
    # Tribos (tabelas criadas por ensure_tribe_schema — skip se ausentes)
    ("tribe_sync_requests", "ix_tribe_sync_req_steam_status", "(steam_id, status)"),
    ("tribe_logs", "ix_tribe_logs_server_captured", "(server_id, captured_at)"),
    ("tribe_join_requests", "ix_tribe_join_req_group_status", "(cluster_group_id, status)"),
]


def _ddl_database_url(engine: Any) -> Any:
    """URL object com password real — NUNCA str(engine.url) (mascara como ***).

    SQLAlchemy 2: str(URL) / repr ocultam a password → create_engine autentica
    com '***' e MySQL devolve 1045, enquanto o pool principal (URL original) OK.
    """
    active = (_ACTIVE_DATABASE_URL or "").strip()
    if active and "mysql" in active.lower():
        return make_url(active)
    url_obj = getattr(engine, "url", None)
    if url_obj is not None:
        try:
            rendered = url_obj.render_as_string(hide_password=False)
            if rendered and "mysql" in rendered.lower() and "***" not in rendered.split("@", 1)[0]:
                return url_obj
        except Exception:
            pass
    return url_obj


def _ddl_engine_for(engine: Any) -> Any:
    """Engine DDL — mesmo host/user/password do pool; sem read_timeout curto HTTP.

    Preferência: reutilizar engine principal quando possível (zero reconstrução URL).
    """
    url_obj = getattr(engine, "url", None)
    if url_obj is None or "mysql" not in str(url_obj).lower():
        return engine
    ddl_url = _ddl_database_url(engine)
    if ddl_url is None:
        log.warning("hot_path_indexes: sem URL DDL — a reutilizar engine principal")
        return engine
    url_s = ddl_url.render_as_string(hide_password=False)
    if "***" in url_s.split("@", 1)[0]:
        log.warning(
            "hot_path_indexes: URL DDL com password mascarada — a reutilizar engine principal"
        )
        return engine
    connect_args: dict[str, Any] = {
        "connect_timeout": int(os.environ.get("ARKSHOP_DB_CONNECT_TIMEOUT", "5") or 5),
        "read_timeout": int(os.environ.get("ARKSHOP_DB_DDL_READ_TIMEOUT", "0") or 0) or None,
        "write_timeout": int(os.environ.get("ARKSHOP_DB_DDL_WRITE_TIMEOUT", "0") or 0) or None,
    }
    for key in ("init_command",):
        if key in _DB_CONNECT_ARGS:
            connect_args[key] = _DB_CONNECT_ARGS[key]
    return create_engine(
        ddl_url,
        future=True,
        pool_pre_ping=True,
        pool_size=1,
        max_overflow=0,
        pool_recycle=1800,
        connect_args={k: v for k, v in connect_args.items() if v is not None},
    )


def _hot_path_indexes_all_present(conn: Any, engine: Any, *, is_mysql: bool) -> bool:
    """True só se TODOS os índices exigidos existem (tabelas em falta = skip, não falha)."""
    for table, idx_name, _cols in _HOT_PATH_INDEX_SPECS:
        if not _db_table_exists(engine, table):
            continue
        if is_mysql:
            if not _mysql_index_exists(conn, table, idx_name):
                return False
        else:
            row = conn.execute(
                text(
                    "SELECT 1 FROM sqlite_master "
                    "WHERE type='index' AND name=:idx LIMIT 1"
                ),
                {"idx": idx_name},
            ).fetchone()
            if row is None:
                return False
    return True


def _hot_path_indexes_schedule_backoff(exc: BaseException | str | None = None) -> None:
    """Backoff exponencial após falha (auth/permissão/DDL) — evita spam 1×/s."""
    global _HOT_PATH_INDEXES_NEXT_TRY_AT, _HOT_PATH_INDEXES_FAIL_STREAK, _HOT_PATH_INDEXES_LAST_ERROR
    _HOT_PATH_INDEXES_FAIL_STREAK = min(12, int(_HOT_PATH_INDEXES_FAIL_STREAK) + 1)
    err = str(exc or "").strip()
    is_auth = "1045" in err or "access denied for user" in err.lower()
    # 30s → 60s → 120s → 240s → 300s. Auth 1045: cooldown fixo 5min.
    delay = (
        _HOT_PATH_INDEXES_AUTH_COOLDOWN_S
        if is_auth
        else min(300.0, 30.0 * (2 ** max(0, _HOT_PATH_INDEXES_FAIL_STREAK - 1)))
    )
    _HOT_PATH_INDEXES_NEXT_TRY_AT = time.time() + delay
    if err and err != _HOT_PATH_INDEXES_LAST_ERROR:
        _HOT_PATH_INDEXES_LAST_ERROR = err
        log.warning(
            "hot_path_indexes: incompletos — READY NÃO marcado; próximo try em %.0fs (%s)",
            delay,
            err[:240],
        )
    else:
        log.debug(
            "hot_path_indexes: ainda incompletos; backoff %.0fs (streak=%s)",
            delay,
            _HOT_PATH_INDEXES_FAIL_STREAK,
        )


def _ensure_hot_path_indexes(engine: Any) -> None:
    """Índices compostos para detalhe/lista admin.

    Só marca `_HOT_PATH_INDEXES_READY` quando TODOS os índices estão confirmados.
    Falha parcial (ex.: read_timeout no CREATE) NÃO marca READY — re-tenta com
    backoff (self-heal). Auth/permissão não degradam UX da loja.
    """
    global _HOT_PATH_INDEXES_READY, _HOT_PATH_INDEXES_FAIL_STREAK, _HOT_PATH_INDEXES_NEXT_TRY_AT
    global _HOT_PATH_INDEXES_LAST_ERROR
    if _HOT_PATH_INDEXES_READY or engine is None:
        return
    now = time.time()
    if now < float(_HOT_PATH_INDEXES_NEXT_TRY_AT or 0):
        return
    with _HOT_PATH_INDEXES_LOCK:
        if _HOT_PATH_INDEXES_READY:
            return
        if time.time() < float(_HOT_PATH_INDEXES_NEXT_TRY_AT or 0):
            return
        is_mysql = "mysql" in str(getattr(engine, "url", "") or "").lower()
        ddl_engine = _ddl_engine_for(engine)
        created = 0
        all_present = False
        last_exc: BaseException | None = None
        try:
            with ddl_engine.connect() as conn:
                if _hot_path_indexes_all_present(conn, engine, is_mysql=is_mysql):
                    all_present = True
                else:
                    for table, idx_name, cols in _HOT_PATH_INDEX_SPECS:
                        if not _db_table_exists(engine, table):
                            continue
                        try:
                            if is_mysql:
                                if _mysql_index_exists(conn, table, idx_name):
                                    continue
                                conn.execute(
                                    text(f"CREATE INDEX `{idx_name}` ON `{table}` {cols}")
                                )
                            else:
                                conn.execute(
                                    text(
                                        f"CREATE INDEX IF NOT EXISTS {idx_name} "
                                        f"ON {table} {cols}"
                                    )
                                )
                            created += 1
                        except Exception as exc:
                            last_exc = exc
                            log.warning(
                                "hot_path_index %s.%s falhou: %s",
                                table,
                                idx_name,
                                exc,
                            )
                    if created:
                        conn.commit()
                        log.info("hot_path_indexes: %s índice(s) criados", created)
                    all_present = _hot_path_indexes_all_present(
                        conn, engine, is_mysql=is_mysql
                    )
        except Exception as exc:
            last_exc = exc
            # Log completo só na 1ª falha deste erro; retries vão para backoff/debug.
            if str(exc) != _HOT_PATH_INDEXES_LAST_ERROR:
                log.warning("hot_path_indexes: migrate falhou: %s", exc)
            all_present = False
        finally:
            if ddl_engine is not engine:
                try:
                    ddl_engine.dispose()
                except Exception:
                    pass
        if all_present:
            _HOT_PATH_INDEXES_READY = True
            _HOT_PATH_INDEXES_FAIL_STREAK = 0
            _HOT_PATH_INDEXES_NEXT_TRY_AT = 0.0
            _HOT_PATH_INDEXES_LAST_ERROR = ""
        else:
            _hot_path_indexes_schedule_backoff(last_exc or "indexes incomplete")


def _start_hot_path_indexes_self_heal(engine: Any, *, reason: str = "") -> bool:
    """Agenda CREATE/validação dos índices hot-path sem bloquear request HTTP."""
    if _HOT_PATH_INDEXES_READY:
        return True
    if engine is None:
        return False
    if time.time() < float(_HOT_PATH_INDEXES_NEXT_TRY_AT or 0):
        return False
    if not _HOT_PATH_INDEXES_ASYNC_GATE.acquire(blocking=False):
        _log(
            "hot_path_indexes_self_heal_already_running",
            reason=str(reason or "unknown"),
        )
        return False

    def _worker() -> None:
        try:
            _log("hot_path_indexes_self_heal_start", reason=str(reason or "unknown"))
            _ensure_hot_path_indexes(engine)
            _log(
                "hot_path_indexes_self_heal_done",
                ready=bool(_HOT_PATH_INDEXES_READY),
                reason=str(reason or "unknown"),
            )
        except Exception as exc:  # pragma: no cover - defensivo
            _log_error(
                "hot_path_indexes_self_heal_failed",
                reason=str(reason or "unknown"),
                error=str(exc),
            )
            try:
                _hot_path_indexes_schedule_backoff(exc)
            except Exception:
                pass
        finally:
            try:
                if _SessionLocal is not None:
                    _SessionLocal.remove()
            except Exception:
                pass
            try:
                _HOT_PATH_INDEXES_ASYNC_GATE.release()
            except Exception:
                pass

    threading.Thread(
        target=_worker,
        name="hot-path-index-self-heal",
        daemon=True,
    ).start()
    return False


def _hot_path_indexes_ready_or_schedule(reason: str) -> bool:
    """True se pronto; em MySQL agenda self-heal sem bloquear o request crítico."""
    if _HOT_PATH_INDEXES_READY:
        return True
    if _ENGINE is None:
        return False
    if time.time() < float(_HOT_PATH_INDEXES_NEXT_TRY_AT or 0):
        return False
    if "mysql" not in str(getattr(_ENGINE, "url", "")).lower():
        try:
            _ensure_hot_path_indexes(_ENGINE)
        except Exception as exc:
            _log_error("hot_path_indexes_inline_check_failed", reason=reason, error=str(exc))
    if _HOT_PATH_INDEXES_READY:
        return True
    _start_hot_path_indexes_self_heal(_ENGINE, reason=reason)
    return False


def _ensure_store_users_schema(engine: Any) -> None:
    """Garante store_users e colunas — uma vez por processo (lista admin não faz SHOW COLUMNS)."""
    global _STORE_USERS_SCHEMA_READY
    if _STORE_USERS_SCHEMA_READY:
        return
    with _STORE_USERS_SCHEMA_LOCK:
        if _STORE_USERS_SCHEMA_READY:
            return
        is_mysql = "mysql" in str(engine.url).lower()
        if not _db_table_exists(engine, "store_users"):
            Base.metadata.create_all(bind=engine, tables=[StoreUser.__table__])
            _TABLE_EXISTS_CACHE["store_users"] = True
            _STORE_USERS_SCHEMA_READY = True
            return
        if not is_mysql:
            with engine.connect() as conn:
                cols = {
                    str(row[1])
                    for row in conn.execute(text("PRAGMA table_info(store_users)")).fetchall()
                }
                if "steam_persona" not in cols:
                    conn.execute(text("ALTER TABLE store_users ADD COLUMN steam_persona VARCHAR(128)"))
                if "fixed_lottery_number" not in cols:
                    conn.execute(text("ALTER TABLE store_users ADD COLUMN fixed_lottery_number INTEGER"))
                    conn.execute(
                        text(
                            "CREATE UNIQUE INDEX IF NOT EXISTS uq_store_users_fixed_lottery_number "
                            "ON store_users (fixed_lottery_number) WHERE fixed_lottery_number IS NOT NULL"
                        )
                    )
                conn.commit()
                if "steam_persona" not in cols or "fixed_lottery_number" not in cols:
                    log.info("store_users: colunas sqlite adicionadas")
            _STORE_USERS_SCHEMA_READY = True
            return
        with engine.connect() as conn:
            cols = {
                str(row[0])
                for row in conn.execute(text("SHOW COLUMNS FROM `store_users`")).fetchall()
            }
            alters: list[str] = []
            if "site_access_blocked" not in cols:
                alters.append(
                    "ADD COLUMN `site_access_blocked` TINYINT(1) NOT NULL DEFAULT 0"
                )
            if "ban_reason" not in cols:
                alters.append("ADD COLUMN `ban_reason` TEXT NULL")
            if "last_login_at" not in cols:
                alters.append("ADD COLUMN `last_login_at` DATETIME NULL")
            if "display_name" not in cols:
                alters.append("ADD COLUMN `display_name` VARCHAR(128) NULL")
            if "steam_persona" not in cols:
                alters.append("ADD COLUMN `steam_persona` VARCHAR(128) NULL")
            if "created_at" not in cols:
                alters.append(
                    "ADD COLUMN `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP"
                )
            if "regulamento_accepted_version" not in cols:
                alters.append("ADD COLUMN `regulamento_accepted_version` VARCHAR(16) NULL")
            if "regulamento_accepted_at" not in cols:
                alters.append("ADD COLUMN `regulamento_accepted_at` DATETIME NULL")
            if "fixed_lottery_number" not in cols:
                alters.append("ADD COLUMN `fixed_lottery_number` SMALLINT NULL")
            for fragment in alters:
                conn.execute(text(f"ALTER TABLE `store_users` {fragment}"))
            if alters:
                conn.commit()
                log.info("store_users: colunas do painel admin adicionadas (%s)", len(alters))
            if "fixed_lottery_number" not in cols:
                idx_row = conn.execute(
                    text(
                        "SELECT 1 FROM information_schema.statistics "
                        "WHERE table_schema = DATABASE() AND table_name = 'store_users' "
                        "AND index_name = 'uq_store_users_fixed_lottery_number' LIMIT 1"
                    )
                ).fetchone()
                if idx_row is None:
                    conn.execute(
                        text(
                            "CREATE UNIQUE INDEX uq_store_users_fixed_lottery_number "
                            "ON store_users (fixed_lottery_number)"
                        )
                    )
                    conn.commit()
        _STORE_USERS_SCHEMA_READY = True


_ORDERS_ORIGINAL_ORDER_ID_WIDTH = 255


def _ensure_orders_original_order_id_width(conn: Any) -> None:
    """Alarga orders.original_order_id para IDs SeasonLand + prefixo skip-kit.

    Prod: sp:season-delta-…:dino:… (~67) e __admin_skip_kit_limit__|sp:…:kit:… (~84)
    estouavam VARCHAR(64) → DataError 1406 no claim.
    """
    row = conn.execute(
        text("SHOW COLUMNS FROM `orders` LIKE 'original_order_id'")
    ).fetchone()
    if row is None:
        return
    col_type = str(row[1] or "").lower()
    m = re.match(r"varchar\((\d+)\)", col_type)
    if m and int(m.group(1)) >= _ORDERS_ORIGINAL_ORDER_ID_WIDTH:
        return
    null_sql = "NULL" if str(row[2] or "").upper() == "YES" else "NOT NULL"
    log.warning(
        "Migrando orders — original_order_id %s → VARCHAR(%s)",
        col_type or "?",
        _ORDERS_ORIGINAL_ORDER_ID_WIDTH,
    )
    conn.execute(
        text(
            f"ALTER TABLE `orders` MODIFY `original_order_id` "
            f"VARCHAR({_ORDERS_ORIGINAL_ORDER_ID_WIDTH}) {null_sql}"
        )
    )
    conn.commit()


def _ensure_blueprint_index(engine: Any) -> None:
    """Cria blueprint_index e sincroniza as fontes do projeto. Não altera outras tabelas."""
    try:
        from blueprint_index_service import ensure_blueprint_index_schema, sync_blueprint_index

        ensure_blueprint_index_schema(engine)
        sync_blueprint_index(engine)
    except Exception as exc:
        log.warning("Índice de blueprints: migrate falhou: %s", exc)


def _migrate_schema(engine: Any) -> None:
    """Alinha schema MySQL com os modelos SQLAlchemy (incl. setup_db.sql legado)."""
    global _ENTITLEMENTS_SCHEMA_READY
    is_mysql = "mysql" in str(engine.url).lower()
    if not is_mysql:
        Base.metadata.create_all(bind=engine)
        with engine.begin() as conn:
            columns = {
                str(row[1]) for row in conn.execute(text("PRAGMA table_info(farm_player_resources)")).fetchall()
            }
            if columns and "full_at_utc" not in columns:
                conn.execute(text("ALTER TABLE farm_player_resources ADD COLUMN full_at_utc BIGINT NULL"))
        with engine.connect() as conn:
            conn.execute(text(
                "CREATE TABLE IF NOT EXISTS players ("
                "  steam_id VARCHAR(20) PRIMARY KEY NOT NULL,"
                "  points INTEGER NOT NULL DEFAULT 0,"
                "  kits TEXT DEFAULT '{}'"
                ")"
            ))
            conn.commit()
        try:
            from market_migrate import ensure_market_schema

            ensure_market_schema(engine, bootstrap=False)
        except Exception as exc:
            log.warning("Mercado (sqlite dev): migrate falhou: %s", exc)
        with engine.connect() as conn:
            conn.execute(text(_entitlements_ddl_sqlite()))
            conn.commit()
        _ENTITLEMENTS_SCHEMA_READY = True
        _ensure_store_users_schema(engine)
        _ensure_steam_id_collation(engine)
        _ensure_hot_path_indexes(engine)
        _backfill_store_users(engine)
        try:
            from amber_ledger import ensure_amber_schema

            ensure_amber_schema(engine)
        except Exception as exc:
            log.warning("Ambarômetro (sqlite dev): migrate falhou: %s", exc)
        try:
            from arkbank_service import ensure_arkbank_schema

            ensure_arkbank_schema(engine)
        except Exception as exc:
            log.warning("ARKBANK (sqlite dev): migrate falhou: %s", exc)
        try:
            from season_pass_service import ensure_season_pass_schema

            ensure_season_pass_schema(engine)
        except Exception as exc:
            log.warning("Season Pass (sqlite dev): migrate falhou: %s", exc)
        try:
            from lottery_service import ensure_lottery_schema

            ensure_lottery_schema(engine)
        except Exception as exc:
            log.warning("Sorteio (sqlite dev): migrate falhou: %s", exc)
        try:
            from custom_dino_service import ensure_custom_dino_schema

            ensure_custom_dino_schema(engine)
        except Exception as exc:
            log.warning("Dino Lab (sqlite dev): migrate falhou: %s", exc)
        try:
            from dino_lab_block_service import ensure_dino_lab_block_schema

            ensure_dino_lab_block_schema(engine)
        except Exception as exc:
            log.warning("Dino Lab block (sqlite dev): migrate falhou: %s", exc)
        try:
            from catalog_dino_audit_service import (
                ensure_catalog_dino_code_reservations_schema,
                ensure_catalog_dino_generations_schema,
            )

            ensure_catalog_dino_generations_schema(engine)
            ensure_catalog_dino_code_reservations_schema(engine)
        except Exception as exc:
            log.warning("Catalog dino audit (sqlite dev): migrate falhou: %s", exc)
        try:
            from tribe_service import ensure_tribe_schema

            ensure_tribe_schema(engine)
        except Exception as exc:
            log.warning("?rea de Tribo (sqlite dev): migrate falhou: %s", exc)
        try:
            from team_service import ensure_team_schema

            ensure_team_schema(engine)
        except Exception as exc:
            log.warning("Modo Equipe (sqlite dev): migrate falhou: %s", exc)
        try:
            from event_hunt_service import ensure_event_hunt_schema

            ensure_event_hunt_schema(engine)
        except Exception as exc:
            log.warning("Event Hunt (sqlite dev): migrate falhou: %s", exc)
        try:
            from itensalfa_licenses_migrate import ensure_itensalfa_licenses_schema

            ensure_itensalfa_licenses_schema(engine)
        except Exception as exc:
            log.warning("ItensAlfa licenses (sqlite dev): migrate falhou: %s", exc)
        try:
            _repair_entitlement_sku_group_names(engine)
        except Exception as exc:
            log.warning("entitlement SKU repair (sqlite dev): %s", exc)
        try:
            from home_notice_service import ensure_home_notice_schema

            ensure_home_notice_schema(engine)
        except Exception as exc:
            log.warning("Mural home (sqlite dev): migrate falhou: %s", exc)
        try:
            from system_status_center import ensure_system_status_schema

            ensure_system_status_schema(engine)
        except Exception as exc:
            log.warning("Central de status: migrate falhou: %s", exc)
        _ensure_blueprint_index(engine)
        return
    with engine.connect() as conn:
        tbl_row = conn.execute(text("SHOW TABLES LIKE 'orders'")).fetchone()
        if tbl_row is not None:
            order_id_row = conn.execute(text("SHOW COLUMNS FROM `orders` LIKE 'order_id'")).fetchone()
            id_row = conn.execute(text("SHOW COLUMNS FROM `orders` LIKE 'id'")).fetchone()
            if order_id_row is None:
                log.warning("Schema antigo detectado (orders sem order_id) — recriando tabelas")
                conn.execute(text("SET FOREIGN_KEY_CHECKS=0"))
                for tbl in ("order_attempts", "rebuys", "disputes", "point_payments", "orders"):
                    conn.execute(text(f"DROP TABLE IF EXISTS `{tbl}`"))
                conn.execute(text("SET FOREIGN_KEY_CHECKS=1"))
                conn.commit()
            elif id_row is None:
                log.warning("Schema legado (orders.order_id como PK, sem id) — migrando")
                conn.execute(text("ALTER TABLE `orders` DROP PRIMARY KEY"))
                conn.execute(text(
                    "ALTER TABLE `orders` ADD COLUMN `id` INT NOT NULL AUTO_INCREMENT PRIMARY KEY FIRST"
                ))
                idx_rows = conn.execute(text(
                    "SHOW INDEX FROM `orders` WHERE Column_name = 'order_id' AND Non_unique = 0"
                )).fetchall()
                if not idx_rows:
                    conn.execute(text(
                        "ALTER TABLE `orders` ADD UNIQUE INDEX `ix_orders_order_id` (`order_id`)"
                    ))
                conn.commit()
        pp_row = conn.execute(text("SHOW TABLES LIKE 'point_payments'")).fetchone()
        if pp_row is not None:
            payer_col = conn.execute(text(
                "SHOW COLUMNS FROM `point_payments` LIKE 'payer_email'"
            )).fetchone()
            if payer_col is None:
                log.warning("Migrando point_payments — adicionando payer_email")
                conn.execute(text(
                    "ALTER TABLE `point_payments` ADD COLUMN `payer_email` VARCHAR(255) NULL"
                ))
                conn.commit()
            pm_col = conn.execute(text(
                "SHOW COLUMNS FROM `point_payments` LIKE 'payment_method'"
            )).fetchone()
            if pm_col is None:
                log.warning("Migrando point_payments — adicionando payment_method")
                conn.execute(text(
                    "ALTER TABLE `point_payments` ADD COLUMN `payment_method` VARCHAR(16) NOT NULL DEFAULT 'pix'"
                ))
                conn.execute(text(
                    "UPDATE `point_payments` SET `payment_method` = 'card' "
                    "WHERE `pix_copy_paste` IS NULL AND `pix_qr_base64` IS NULL"
                ))
                conn.commit()
        orders_row = conn.execute(text("SHOW TABLES LIKE 'orders'")).fetchone()
        if orders_row is not None:
            pts_col = conn.execute(text(
                "SHOW COLUMNS FROM `orders` LIKE 'points_spent'"
            )).fetchone()
            if pts_col is None:
                log.warning("Migrando orders — adicionando points_spent")
                conn.execute(text(
                    "ALTER TABLE `orders` ADD COLUMN `points_spent` INT NOT NULL DEFAULT 0"
                ))
                conn.commit()
            payload_col = conn.execute(text(
                "SHOW COLUMNS FROM `orders` LIKE 'payload_json'"
            )).fetchone()
            if payload_col is None:
                log.warning("Migrando orders — adicionando payload_json")
                conn.execute(text(
                    "ALTER TABLE `orders` ADD COLUMN `payload_json` TEXT NULL"
                ))
                conn.commit()
            _ensure_orders_original_order_id_width(conn)
        conn.execute(text(_entitlements_ddl_mysql()))
        conn.commit()
    Base.metadata.create_all(bind=engine)
    if is_mysql:
        # create_all() does not alter an existing table. FazendaRedemption
        # gained these fields after the initial table was deployed, so ensure
        # older WebStore databases are upgraded before player_farm_overview
        # selects the ORM model (which includes every mapped column).
        with engine.begin() as conn:
            table = conn.execute(text("SHOW TABLES LIKE 'farm_redemptions'")).fetchone()
            if table is not None:
                existing = {
                    str(row[0]) for row in conn.execute(
                        text("SHOW COLUMNS FROM `farm_redemptions`")
                    ).fetchall()
                }
                farm_redemption_columns = {
                    "share_key": "VARCHAR(64) NOT NULL DEFAULT 'default'",
                    "delivered_amount": "INT NOT NULL DEFAULT 0",
                    "stack_size": "INT NOT NULL DEFAULT 25",
                }
                for column, definition in farm_redemption_columns.items():
                    if column not in existing:
                        conn.execute(text(
                            f"ALTER TABLE `farm_redemptions` ADD COLUMN `{column}` {definition}"
                        ))
                        log.info("farm_schema_migrated table=farm_redemptions column=%s", column)
            resource_table = conn.execute(text("SHOW TABLES LIKE 'farm_player_resources'")).fetchone()
            if resource_table is not None:
                resource_columns = {
                    str(row[0]) for row in conn.execute(
                        text("SHOW COLUMNS FROM `farm_player_resources`")
                    ).fetchall()
                }
                if "full_at_utc" not in resource_columns:
                    conn.execute(text(
                        "ALTER TABLE `farm_player_resources` ADD COLUMN `full_at_utc` BIGINT NULL AFTER `last_accrual_utc`"
                    ))
                    log.info("farm_schema_migrated table=farm_player_resources column=full_at_utc")
        try:
            _ensure_audit_text_utf8mb4(engine)
        except Exception as exc:
            # Audit persistence is best-effort; a charset migration problem
            # must be visible without preventing the WebStore from starting.
            log.warning("audit_events: migração utf8mb4 falhou: %s", exc)
    _ENTITLEMENTS_SCHEMA_READY = True
    _ensure_store_users_schema(engine)
    _ensure_steam_id_collation(engine)
    _ensure_hot_path_indexes(engine)
    _backfill_store_users(engine)
    try:
        from market_migrate import ensure_market_schema

        ensure_market_schema(engine, bootstrap=True)
        _ensure_steam_id_collation(engine)
        _ensure_hot_path_indexes(engine)
    except Exception as exc:
        log.warning("Mercado: migrate falhou (será retentado pelo watcher): %s", exc)
    try:
        from ticket_service import ensure_ticket_schema

        ensure_ticket_schema(engine)
    except Exception as exc:
        log.warning("Tickets: migrate falhou: %s", exc)
    try:
        from notification_service import ensure_notification_schema

        ensure_notification_schema(engine)
    except Exception as exc:
        log.warning("Notificações: migrate falhou: %s", exc)
    try:
        from poll_service import ensure_poll_schema

        ensure_poll_schema(engine)
    except Exception as exc:
        log.warning("Votações: migrate falhou: %s", exc)
    try:
        from suggestion_service import ensure_suggestion_schema

        ensure_suggestion_schema(engine)
    except Exception as exc:
        log.warning("Sugestões: migrate falhou: %s", exc)
    try:
        from media_service import ensure_media_schema

        ensure_media_schema(engine)
    except Exception as exc:
        log.warning("Mídias: migrate falhou: %s", exc)
    try:
        from amber_ledger import ensure_amber_schema

        ensure_amber_schema(engine)
    except Exception as exc:
        log.warning("Ambarômetro: migrate falhou: %s", exc)
    try:
        from arkbank_service import ensure_arkbank_schema

        ensure_arkbank_schema(engine)
    except Exception as exc:
        log.warning("ARKBANK: migrate falhou: %s", exc)
    try:
        from season_pass_service import ensure_season_pass_schema

        ensure_season_pass_schema(engine)
    except Exception as exc:
        log.warning("Season Pass: migrate falhou: %s", exc)
    try:
        from lottery_service import ensure_lottery_schema

        ensure_lottery_schema(engine)
    except Exception as exc:
        log.warning("Sorteio: migrate falhou: %s", exc)
    try:
        from custom_dino_service import ensure_custom_dino_schema

        ensure_custom_dino_schema(engine)
    except Exception as exc:
        log.warning("Dino Lab: migrate falhou: %s", exc)
    try:
        from dino_lab_block_service import ensure_dino_lab_block_schema

        ensure_dino_lab_block_schema(engine)
    except Exception as exc:
        log.warning("Dino Lab block: migrate falhou: %s", exc)
    try:
        from catalog_dino_audit_service import (
            ensure_catalog_dino_code_reservations_schema,
            ensure_catalog_dino_generations_schema,
        )

        ensure_catalog_dino_generations_schema(engine)
        ensure_catalog_dino_code_reservations_schema(engine)
    except Exception as exc:
        log.warning("Catalog dino audit: migrate falhou: %s", exc)
    try:
        from tribe_service import ensure_tribe_schema

        ensure_tribe_schema(engine)
    except Exception as exc:
        log.warning("Área de Tribo: migrate falhou: %s", exc)
    try:
        from team_service import ensure_team_schema

        ensure_team_schema(engine)
    except Exception as exc:
        log.warning("Modo Equipe: migrate falhou: %s", exc)
    try:
        from event_hunt_service import ensure_event_hunt_schema

        ensure_event_hunt_schema(engine)
    except Exception as exc:
        log.warning("Event Hunt: migrate falhou: %s", exc)
    try:
        from itensalfa_licenses_migrate import ensure_itensalfa_licenses_schema

        ensure_itensalfa_licenses_schema(engine)
    except Exception as exc:
        log.warning("ItensAlfa licenses: migrate falhou: %s", exc)
    try:
        _repair_entitlement_sku_group_names(engine)
    except Exception as exc:
        log.warning("entitlement SKU repair: %s", exc)
    try:
        from home_notice_service import ensure_home_notice_schema

        ensure_home_notice_schema(engine)
    except Exception as exc:
        log.warning("Mural home: migrate falhou: %s", exc)
    try:
        from system_status_center import ensure_system_status_schema

        ensure_system_status_schema(engine)
    except Exception as exc:
        log.warning("Central de status: migrate falhou: %s", exc)
    _ensure_blueprint_index(engine)


_db_reconnect_thread: threading.Thread | None = None
_db_reconnect_stop   = threading.Event()


def _start_db_reconnect_watcher() -> None:
    """Inicia um thread que fica tentando migrate_schema a cada 5 s até ter sucesso."""
    global _db_reconnect_thread

    if _db_reconnect_thread is not None and _db_reconnect_thread.is_alive():
        return  # já existe um watcher ativo

    _db_reconnect_stop.clear()

    def _watcher() -> None:
        log.info("DB reconnect watcher iniciado — tentando a cada 5 s…")
        while not _db_reconnect_stop.wait(5):
            engine = _ENGINE
            if engine is None:
                continue
            try:
                _migrate_schema(engine)
                log.info("DB reconnect watcher: schema OK — encerrando")
                break
            except Exception as exc:
                log.debug("DB reconnect watcher: ainda sem conexão (%s)", exc)

    _db_reconnect_thread = threading.Thread(
        target=_watcher, name="arkshop-db-reconnect", daemon=True
    )
    _db_reconnect_thread.start()


def _configure_database(url: str) -> None:
    """Configura engine/sessão. Single-flight por processo — evita migrate/reconcile duplicados."""
    normalized = (url or "").strip()
    with _CONFIGURE_DB_LOCK:
        if normalized and normalized == _ACTIVE_DATABASE_URL and _SessionLocal is not None:
            return
        _configure_database_locked(normalized)


def _configure_database_locked(normalized: str) -> None:
    global _ENGINE, _SessionLocal, _ACTIVE_DATABASE_URL, _DB_CONNECT_ARGS, _MIGRATE_ASYNC_STARTED
    global _ENTITLEMENTS_RECONCILE_STARTED

    # URL mudou de verdade → permite novo migrate; senão mantém flags do pid.
    url_changed = normalized != _ACTIVE_DATABASE_URL
    if url_changed:
        # These caches are keyed by Steam ID, not by engine. A new DB may have
        # different orders for the same player, so never carry them across.
        _invalidate_pending_delivery_cache()
        _MIGRATE_ASYNC_STARTED = False
        _ENTITLEMENTS_RECONCILE_STARTED = False
        try:
            os.environ.pop(_migrate_done_env_key(), None)
            os.environ.pop(_reconcile_done_env_key(), None)
        except Exception:
            pass

    # Para o watcher de reconexão da URL anterior (se houver)
    _db_reconnect_stop.set()

    old_session = _SessionLocal
    old_engine = _ENGINE

    if not normalized:
        if old_session is not None:
            try:
                old_session.remove()
            except Exception:
                pass
        if old_engine is not None:
            try:
                old_engine.dispose()
            except Exception:
                pass
        _ENGINE = None
        _SessionLocal = None
        _ACTIVE_DATABASE_URL = ""
        _reset_schema_runtime_flags()
        return

    # Timeouts: default 5s (antes 3s). MySQL remoto com jitter gerava falsos
    # positivos no circuit breaker; pool_timeout continua a falhar rápido no checkout.
    # Override: ARKSHOP_DB_CONNECT_TIMEOUT / ARKSHOP_DB_READ_TIMEOUT / WRITE.
    connect_args: dict[str, Any] = {}
    if "mysql" in normalized.lower():
        read_to = int(os.environ.get("ARKSHOP_DB_READ_TIMEOUT", "5") or 5)
        write_to = int(os.environ.get("ARKSHOP_DB_WRITE_TIMEOUT", "5") or 5)
        connect_args = {
            "connect_timeout": int(os.environ.get("ARKSHOP_DB_CONNECT_TIMEOUT", "5") or 5),
            "read_timeout": max(2, read_to),
            "write_timeout": max(2, write_to),
            # Keepalive: evita conexões stale que disparam pre_ping + read_timeout longo.
            "init_command": (
                "SET SESSION wait_timeout=600, interactive_timeout=600, net_read_timeout=30"
            ),
        }

    pool_cfg = resolve_pool_settings()
    pool_size = pool_cfg["pool_size"]
    max_overflow = pool_cfg["max_overflow"]
    pool_recycle = pool_cfg["pool_recycle"]
    pool_timeout = pool_cfg["pool_timeout"]

    engine = create_engine(
        normalized,
        future=True,
        pool_pre_ping=True,
        pool_size=pool_size,
        max_overflow=max_overflow,
        pool_recycle=pool_recycle,
        pool_timeout=pool_timeout,
        connect_args=connect_args,
    )
    attach_engine_listeners(engine)
    session_local = scoped_session(sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True))

    # Swap atómico: só limpa o engine antigo DEPOIS do novo estar pronto
    # (evita race onde outro thread vê _SessionLocal=None e reconfigura).
    _ENGINE = engine
    _SessionLocal = session_local
    _ACTIVE_DATABASE_URL = normalized
    _DB_CONNECT_ARGS = dict(connect_args)
    if url_changed:
        _reset_schema_runtime_flags()

    if old_session is not None and old_session is not session_local:
        try:
            old_session.remove()
        except Exception:
            pass
    if old_engine is not None and old_engine is not engine:
        try:
            old_engine.dispose()
        except Exception:
            pass

    _log(
        "db_configured",
        pid=os.getpid(),
        **_safe_db_log_fields(normalized),
        pool_size=pool_size,
        max_overflow=max_overflow,
        pool_timeout=pool_timeout,
        pool_recycle=pool_recycle,
        read_timeout=connect_args.get("read_timeout"),
        connect_timeout=connect_args.get("connect_timeout"),
    )

    if os.environ.get("ARKSHOP_SYNC_DB_MIGRATE") == "1":
        try:
            _migrate_schema(engine)
            log.info("DB schema migrate concluído (sync)")
        except Exception as exc:
            log.warning(
                "DB schema setup falhou (%s): %s",
                _safe_db_log_fields(normalized),
                exc,
            )
        return

    def _migrate_async() -> None:
        global _MIGRATE_ASYNC_STARTED
        done_key = _migrate_done_env_key()
        if os.environ.get(done_key) == "1":
            log.debug("DB schema migrate já concluído neste pid=%s — skip", os.getpid())
            return
        if _MIGRATE_ASYNC_STARTED:
            log.debug("DB schema migrate já em curso (pid=%s) — skip", os.getpid())
            return
        _MIGRATE_ASYNC_STARTED = True
        try:
            _migrate_schema(engine)
            os.environ[done_key] = "1"
            log.info("DB schema migrate concluído (pid=%s)", os.getpid())
            _schedule_entitlements_reconcile()
        except Exception as exc:
            log.warning(
                "DB schema setup falhou (%s): %s — background thread tentará reconectar",
                _safe_db_log_fields(normalized),
                exc,
            )
            _start_db_reconnect_watcher()
            _MIGRATE_ASYNC_STARTED = False

    threading.Thread(target=_migrate_async, daemon=True, name="arkshop-db-migrate").start()


_CONFIGURE_DB_LOCK = threading.Lock()
_DB_INIT_LOCK = threading.Lock()
_DB_INITIALIZED = False
_DB_BOOT_THREAD: threading.Thread | None = None
_DB_BOOT_KICKED = False
_MIGRATE_ASYNC_STARTED = False
_ENTITLEMENTS_SCHEMA_LOCK = threading.Lock()
_ENTITLEMENTS_SCHEMA_READY = False
_ENTITLEMENTS_RECONCILE_STARTED = False
_ENTITLEMENTS_RECONCILE_LOCK = threading.Lock()

_HEALTH_DB_CACHE: dict[str, Any] = {
    "reachable": None,
    "checked_at": 0.0,
    "ping_inflight": False,
}
_HEALTH_DB_CACHE_TTL = 5.0
_HEALTH_DB_PING_TIMEOUT = 2.0
_ADMIN_DB_QUERY_TIMEOUT = 2.0


def _migrate_done_env_key() -> str:
    return f"ARKSHOP_MIGRATE_DONE_{os.getpid()}"


def _reconcile_done_env_key() -> str:
    return f"ARKSHOP_RECONCILE_DONE_{os.getpid()}"


def _kick_background_db_init() -> None:
    """Inicia configuração do DB em thread — nunca bloqueia respostas HTTP."""
    global _DB_BOOT_THREAD, _DB_BOOT_KICKED
    if _DB_INITIALIZED:
        return
    with _DB_INIT_LOCK:
        if _DB_INITIALIZED:
            return
        if _DB_BOOT_KICKED and _DB_BOOT_THREAD is not None and _DB_BOOT_THREAD.is_alive():
            return

        def _boot() -> None:
            try:
                _initialize_database_if_needed()
            except Exception as exc:
                log.warning("DB background boot failed: %s", exc)

        _DB_BOOT_KICKED = True
        _DB_BOOT_THREAD = threading.Thread(target=_boot, name="arkshop-db-boot", daemon=True)
        _DB_BOOT_THREAD.start()


def _initialize_database_if_needed() -> None:
    global _DB_INITIALIZED
    if _DB_INITIALIZED:
        return
    if _db_ready() and (_ACTIVE_DATABASE_URL or _DATABASE_URL):
        _DB_INITIALIZED = True
        return
    with _DB_INIT_LOCK:
        if _DB_INITIALIZED:
            return
        if _db_ready() and (_ACTIVE_DATABASE_URL or _DATABASE_URL):
            _DB_INITIALIZED = True
            return
        try:
            startup_settings = _load_state_settings_snapshot()
            for key in _SENSITIVE_SETTINGS_KEYS:
                if key in startup_settings and startup_settings[key]:
                    try:
                        startup_settings[key] = _decrypt_value(startup_settings[key])
                    except Exception:
                        pass
            startup_url = (
                _build_database_url_from_settings(startup_settings)
                or _DATABASE_URL
                or f"sqlite:///{_DATA_DIR / 'orders.db'}"
            )
            _configure_database(startup_url)
            _DB_INITIALIZED = True
        except Exception as exc:
            log.warning("DB lazy initialization failed: %s", exc)


# Ã¢â€â‚¬Ã¢â€â‚¬ Helpers Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬

def _now() -> datetime:
    return datetime.now(UTC)


def _db_ready() -> bool:
    return _SessionLocal is not None


def _db_session_factory():
    """Sessão SQLAlchemy atual — usado por market_routes (não capturar _SessionLocal na importação)."""
    mark_checkout_started()
    try:
        return _SessionLocal()
    except Exception as exc:
        if exc.__class__.__name__ == "TimeoutError" or "QueuePool limit" in str(exc):
            record_pool_timeout(endpoint=request.path if has_request_context() else "", error=str(exc))
        raise


def _get_db_session():
    """Get a database session, or None if not ready."""
    if _SessionLocal is not None:
        mark_checkout_started()
        try:
            return _SessionLocal()
        except Exception as exc:
            if exc.__class__.__name__ == "TimeoutError" or "QueuePool limit" in str(exc):
                record_pool_timeout(endpoint=request.path if has_request_context() else "", error=str(exc))
            raise
    return None


def _release_db_session(db: Any | None = None, *, force: bool = False) -> None:
    """Devolve conexão ao pool.

    Por omissão só remove fora de request Flask (teardown cuida do fim do request).
    `force=True` libera MESMO durante request — obrigatório antes de I/O externo
    (Steam/RCON/HTTP) para não segurar conexão do pool 4–18s e provocar starvation.
    Preferir `_release_before_external_io(_release_db_session, db)` ou
    `with _db_session_cm(_SessionLocal, release=_release_db_session): ...`.
    """
    if _SessionLocal is None:
        return
    if has_request_context() and not force:
        return
    if db is not None:
        if force:
            try:
                db.rollback()
            except Exception:
                pass
        try:
            db.close()
        except Exception:
            pass
    try:
        _SessionLocal.remove()
    except Exception:
        pass


def _short_db_session(*, commit: bool = False):
    """Context manager: abrir → query → devolver ao pool (force release).

    Usar em blocos curtos antes de RCON/Steam/MP. Ver db_pool.db_session.
    """
    if _SessionLocal is None:
        raise RuntimeError("database not configured")
    return _db_session_cm(_SessionLocal, release=_release_db_session, commit=commit)


def _require_db():
    if not _db_ready():
        _kick_background_db_init()
        _initialize_database_if_needed()
    if not _db_ready():
        return jsonify({
            "ok": False,
            "error": "Banco não configurado. Configure as credenciais em Configurações → DB.",
            "db_offline": True,
        }), 503
    if not circuit_allow_request():
        st = circuit_status()
        rem = float(st.get("cooldown_remaining_s") or st.get("retry_after_s") or 0)
        rem_i = max(0, int(rem + 0.999))  # ceil
        user_msg = (
            f"Base de dados temporariamente indisponível (proteção automática). "
            f"Tente novamente em ~{rem_i}s."
            if rem_i > 0
            else (
                "Base de dados temporariamente indisponível (proteção automática). "
                "A recuperar — tente novamente em alguns segundos."
            )
        )
        return jsonify({
            "ok": False,
            "error": "db_circuit_open",
            "message": user_msg,
            "user_message": user_msg,
            "retry_after_s": rem_i,
            "cooldown_remaining_s": rem,
            "db_offline": True,
            "circuit": st,
            "hint": "retry_after_cooldown",
        }), 503
    return None


_BOOT_SKIP_EXACT = frozenset({"/", "/favicon.ico"})
_BOOT_SKIP_PREFIXES = ("/api/health", "/api/auth/me", "/static/", "/logo")


_RUNTIME_WORKERS_STARTED = False
_RUNTIME_WORKERS_LOCK = threading.Lock()
_PENDING_STALE_SCHEDULER_OK = False


def _ensure_pending_stale_scheduler() -> None:
    """DeliverPending stale ~10s — idempotente; retenta falha de boot e thread morta.

    Sempre chama ``start_pending_stale_scheduler`` (lock + is_alive lá dentro):
    early-return só com flag OK deixava thread morta sem restart.
    """
    global _PENDING_STALE_SCHEDULER_OK
    try:
        from pending_jobs import (
            is_pending_stale_scheduler_alive,
            start_pending_stale_scheduler,
        )

        start_pending_stale_scheduler(interval_sec=10.0)
        # Flag só True se a thread está viva — INLINE em prod era "OK" mentiroso.
        _PENDING_STALE_SCHEDULER_OK = bool(is_pending_stale_scheduler_alive())
    except Exception as exc:
        _PENDING_STALE_SCHEDULER_OK = False
        log.warning("pending_stale_scheduler start failed: %s", exc)


def _ensure_catalog_feed_scheduler() -> None:
    """Catalog feed — retenta se o 1.º boot falhou (start_* já é idempotente)."""
    try:
        from catalog_feed_service import start_catalog_feed_scheduler_if_needed

        start_catalog_feed_scheduler_if_needed()
    except Exception as exc:
        log.warning("catalog_feed_scheduler start failed: %s", exc)


def _ensure_tribe_log_poller() -> None:
    """Tribe log poller — retenta se o 1.º boot falhou."""
    try:
        from tribe_log_poller import start_tribe_log_poller_if_needed

        start_tribe_log_poller_if_needed()
    except Exception as exc:
        log.warning("tribe_log_poller start failed: %s", exc)


def _ensure_secondary_runtime_workers() -> None:
    """Workers que podem falhar no 1.º request — re-tentar em requests seguintes."""
    _ensure_pending_stale_scheduler()
    _ensure_catalog_feed_scheduler()
    _ensure_tribe_log_poller()
    _start_mp_auto_reconcile_worker()


def _start_runtime_workers_once() -> None:
    """Schedulers/pollers — idempotente (evita trabalho repetido em todo request)."""
    global _RUNTIME_WORKERS_STARTED
    if _RUNTIME_WORKERS_STARTED:
        # Retenta retry-scheduler se a thread morreu + secondary workers.
        _initialize_scheduler_if_needed()
        _ensure_secondary_runtime_workers()
        return
    with _RUNTIME_WORKERS_LOCK:
        if _RUNTIME_WORKERS_STARTED:
            _initialize_scheduler_if_needed()
            _ensure_secondary_runtime_workers()
            return
        _initialize_scheduler_if_needed()
        _ensure_secondary_runtime_workers()
        _RUNTIME_WORKERS_STARTED = True
        _log("runtime_workers_started", pid=os.getpid())


def _ensure_runtime_initialized_before_request() -> None:
    """Nunca bloqueia em migrate/conexão MySQL — DB sobe em background."""
    path = request.path or ""
    rid = set_request_context(endpoint=path or request.endpoint)
    steam_id = _steam_id_from_session()
    begin_request(
        request_id=rid,
        route=path,
        method=request.method,
        steam_id=steam_id,
    )
    if path in _BOOT_SKIP_EXACT or any(path.startswith(p) for p in _BOOT_SKIP_PREFIXES):
        return
    _start_runtime_workers_once()
    _kick_background_db_init()


app.before_request(_ensure_runtime_initialized_before_request)


@app.after_request
def _log_request_diagnostics(response: Any) -> Any:
    """Log estruturado por request + detecção de falhas JSON em /api/*."""
    path = request.path or ""
    try:
        if steam_id := _steam_id_from_session():
            set_request_actor(steam_id=steam_id)
        if path.startswith("/api/") and response.status_code < 500:
            body = (response.get_data(as_text=True) or "").strip()
            if body.startswith("{"):
                try:
                    parsed = json.loads(body)
                    if isinstance(parsed, dict) and parsed.get("ok") is False:
                        err = (
                            parsed.get("error")
                            or parsed.get("message")
                            or parsed.get("detail")
                            or "api_ok_false"
                        )
                        set_request_error(api_error=str(err)[:300])
                        if path.startswith("/api/store/bootstrap") or path.startswith("/api/config"):
                            record_event(
                                "api_failure",
                                level="warning",
                                route=path,
                                error=str(err)[:200],
                                status=response.status_code,
                            )
                except Exception:
                    pass
        entry = finish_request(status_code=response.status_code)
        if entry and entry.get("request_id"):
            response.headers["X-Request-Id"] = str(entry["request_id"])
    except Exception:
        pass
    return response


@app.teardown_appcontext
def _teardown_db_session(_exc: BaseException | None = None) -> None:
    """Libera scoped_session por request — evita vazamento de conexões entre threads Flask."""
    try:
        if _SessionLocal is not None:
            if _exc is not None:
                try:
                    has_sess = getattr(_SessionLocal.registry, "has", None)
                    if callable(has_sess) and has_sess():
                        _SessionLocal.rollback()
                except Exception:
                    pass
            # Testes por vezes monkeypatcham _SessionLocal com factory simples.
            remove = getattr(_SessionLocal, "remove", None)
            if callable(remove):
                remove()
    finally:
        clear_request_context()


def _resolve_settings_catalog_path(configured: str = "") -> str:
    """Path que a Web Store lê e grava: o ``config_path`` configurado.

    Não chama ``resolve_persistent_catalog_path``. Essa função (migração do app
    desktop) devolve o mestre canônico e, se o arquivo configurado parecer
    «truncado» frente a outra cópia, copia a mais rica por cima do disco.
    """
    raw = (configured or "").strip()
    if not raw:
        raw = os.environ.get("ARKSHOP_CONFIG_PATH", "").strip()
    if raw and is_ephemeral_pyinstaller_path(raw):
        raw = ""
    if raw:
        return raw
    return str(_DEFAULT_CONFIG_PATH)


def _load_settings() -> dict[str, Any]:
    defaults: dict[str, Any] = {
        "catalog_path": _resolve_settings_catalog_path(_DEFAULT_CONFIG_PATH),
        "config_path": _resolve_settings_catalog_path(_DEFAULT_CONFIG_PATH),
        "rcon_host": "127.0.0.1",
        "rcon_port": 27020,
        "rcon_password": "",
        "delivery_command_template": "Shop.Deliver {steam_id} {item_id} {amount}",
        "delivery_mode": "plugin",
        "server_id": "default",
        "retry_max_attempts": 10,
        # Shop/kit (plugin): minutos para reabrir ENTREGANDO preso (0 = off).
        "shop_stale_entregando_minutes": 5,
        # Após N releases com o mesmo fail_reason → ERRO (não reabrir forever).
        "shop_identical_fail_max": 5,
        "database_url": "",
        "db_host": "",
        "db_port": 3306,
        "db_name": "arkland_shop",
        "db_user": "",
        "db_password": "",
        "ticket_discord_enabled": False,
        "ticket_discord_channel_id": "",
        "ticket_discord_token": "",
        "lumo_webhook_url": "",
        "lumo_webhook_status": "not_configured",
        "lumo_webhook_checked_at": "",
        "lumo_webhook_channel_id": "",
        "lumo_webhook_guild_id": "",
        "lumo_webhook_error": "",
        "lumo_last_published_at": "",
        "lumo_assistant_enabled": False,
        "lumo_bot_token": "",
        "lumo_guild_id": "",
        "lumo_interaction_channel_id": "",
        "lumo_status_channel_id": "",
        "lumo_game_chat_enabled": False,
        "lumo_game_chat_channel_id": "",
        "lumo_game_chat_webhooks_enabled": False,
        "lumo_game_chat_keywords_enabled": False,
        "lumo_game_chat_announcements_enabled": False,
        "lumo_game_general_announcements_enabled": False,
        "lumo_game_auto_betland_enabled": False,
        "lumo_game_auto_polls_enabled": False,
        "lumo_game_general_next_at": "",
        "lumo_game_auto_betland_next_at": "",
        "lumo_game_auto_polls_next_at": "",
        "lumo_game_announcements_not_before": "",
        "lumo_game_chat_greeting_cooldown_seconds": 600,
        "lumo_game_chat_topic_cooldown_seconds": 120,
        "lumo_game_chat_user_topic_cooldown_seconds": 300,
        "lumo_game_chat_global_cooldown_seconds": 5,
        "lumo_game_chat_max_chars": 250,
        "lumo_game_chat_trigger_aliases": {},
        "lumo_game_chat_topic_enabled": {"BETLAND": True, "VOTACAO": True, "SEASON": True, "SUPPORT": True, "SITE": True, "LINK": True, "STARTER": True, "CATALOG": True, "STATUS": True, "LIMIT": True, "LUMO": True},
        "lumo_bot_user_id": "",
        "lumo_media_assets": [],
        "lumo_asset_retention_days": 30,
        "lumo_asset_cleanup_at": "",
        "lumo_trigger_enabled": {"STATUS": True, "BETLAND": True, "LICENCAS": True, "VOTACAO": True},
        "lumo_trigger_aliases": {},
        "lumo_user_cooldown_seconds": 15,
        "lumo_trigger_cooldown_seconds": 20,
        "lumo_global_cooldown_seconds": 3,
        "lumo_global_hourly_limit": 40,
        "lumo_auto_betland_enabled": False,
        "lumo_auto_polls_enabled": False,
        "lumo_auto_betland_next_at": "",
        "lumo_auto_polls_next_at": "",
        "lumo_auto_betland_last_at": "",
        "lumo_auto_polls_last_at": "",
        "lumo_last_auto_announcement_at": "",
        "lumo_greeting_replies": [],
        "server_agent_url": "",
        "server_agent_token": "",
        "discord_validation_channel_id": "",
        "discord_validation_role_id": "",
        "discord_engagement_guild_id": "",
        "discord_engagement_text_channel_ids": "",
        "discord_engagement_voice_reward": 0,
        "discord_engagement_voice_interval_minutes": 30,
        "discord_engagement_voice_daily_cap": 0,
        "discord_engagement_text_reward": 0,
        "discord_engagement_text_daily_cap": 0,
        "discord_engagement_text_min_chars": 20,
        "discord_engagement_text_cooldown_minutes": 5,
        "point_packages": [],
        "mp_access_token": "",
        "mp_webhook_secret": "",
        "steam_api_key": "",
        "mp_sandbox": False,
        "paypal_enabled": False,
        "paypal_instructions": DEFAULT_PAYPAL_INSTRUCTIONS,
        "paypal_qr_path": DEFAULT_PAYPAL_QR_PATH,
        "boleto_mp_enabled": False,
        "boleto_manual_enabled": False,
        "boleto_manual_instructions": DEFAULT_BOLETO_MANUAL_INSTRUCTIONS,
        "teams_lottery_post_confirm_policy": "freeze",
    }
    if _STATE_FILE.exists():
        try:
            data = json.loads(_STATE_FILE.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                return dict(defaults)
            for key in _SENSITIVE_SETTINGS_KEYS:
                if key in data and isinstance(data[key], str):
                    data[key] = _decrypt_value(data[key])
            # Stub só com config_path: preenche defaults em memória; no disco só
            # atualiza o path (não expandir stub e apagar credenciais do TEK sync).
            merged = {**defaults, **data}
            cp = str(
                data.get("catalog_path")
                or data.get("config_path")
                or merged.get("catalog_path")
                or merged.get("config_path")
                or ""
            ).strip()
            canonical = _resolve_settings_catalog_path(cp)
            default_catalog = _resolve_settings_catalog_path(_DEFAULT_CONFIG_PATH)
            if (
                cp
                and not Path(canonical).is_file()
                and Path(default_catalog).is_file()
            ):
                log.warning(
                    "Caminho de catálogo persistido não existe; usando o catálogo configurado pelo gerenciador: %s",
                    default_catalog,
                )
                canonical = default_catalog
            persisted_catalog = str(data.get("catalog_path") or "").strip()
            persisted_config = str(data.get("config_path") or "").strip()
            merged["catalog_path"] = canonical
            merged["config_path"] = canonical
            if persisted_catalog != canonical or persisted_config != canonical:
                try:
                    if len(data) > 1:
                        _save_settings(merged)
                    else:
                        stub = dict(data)
                        stub["catalog_path"] = canonical
                        stub["config_path"] = canonical
                        _STATE_FILE.write_text(
                            json.dumps(stub, indent=2, ensure_ascii=False),
                            encoding="utf-8",
                        )
                except OSError:
                    pass
            return merged
        except Exception:
            pass
    return dict(defaults)


def _save_settings(data: dict[str, Any]) -> None:
    safe_data = data.copy()
    cp = str(safe_data.get("catalog_path") or safe_data.get("config_path") or "").strip()
    resolved_catalog = _resolve_settings_catalog_path(cp)
    safe_data["catalog_path"] = resolved_catalog
    safe_data["config_path"] = resolved_catalog
    # Encrypt sensitive fields
    for key in _SENSITIVE_SETTINGS_KEYS:
        if key in safe_data:
            safe_data[key] = _encrypt_value(str(safe_data[key]))
    _STATE_FILE.write_text(json.dumps(safe_data, indent=2, ensure_ascii=False), encoding="utf-8")
    # Fase 4 — configs sistema / status servidores (join_host, public_ip, …)
    _ttl_cache.system_config.invalidate()
    _ttl_cache.servers_status.invalidate()


def _normalize_steam_id64(value: Any) -> str | None:
    """SteamID64 canônico (strip + rejeita inválidos)."""
    sid = str(value or "").strip()
    if sid.endswith(".0") and sid[:-2].isdigit():
        sid = sid[:-2]
    return sid if _STEAMID64_RE.match(sid) else None


def _is_valid_steamid64(value: str) -> bool:
    return _normalize_steam_id64(value) is not None


def _load_players() -> list[dict[str, str]]:
    if not _PLAYERS_FILE.exists():
        return []
    try:
        data = json.loads(_PLAYERS_FILE.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [p for p in data if isinstance(p, dict)]
    except Exception:
        pass
    return []


def _save_players(players: list[dict[str, str]]) -> None:
    players_sorted = sorted(players, key=lambda p: ((p.get("name") or "").lower(), p.get("steam_id") or ""))
    _PLAYERS_FILE.write_text(json.dumps(players_sorted, indent=2, ensure_ascii=False), encoding="utf-8")


def _display_name_needs_steam_backfill(display_name: str | None, steam_id: str) -> bool:
    nm = (display_name or "").strip()
    return not nm or nm == steam_id


def _steam_persona_needs_backfill(steam_persona: str | None, steam_id: str) -> bool:
    nm = (steam_persona or "").strip()
    return not nm or nm == steam_id


def _admin_player_persona_label(
    steam_id: str,
    *,
    steam_persona: str | None = None,
) -> str:
    """Nome exibido no admin: apenas steam_persona (nick Steam real)."""
    if steam_persona and str(steam_persona).strip() and str(steam_persona).strip() != steam_id:
        return str(steam_persona).strip()[:128]
    for p in _load_players():
        if str(p.get("steam_id", "")).strip() == steam_id:
            nm = str(p.get("name") or "").strip()
            if nm and nm != steam_id:
                return nm[:128]
    return steam_id


def _resolve_player_display_name(
    steam_id: str,
    *,
    store_name: str | None = None,
) -> str:
    """Nome de sistema (store_users.display_name); nunca usa market_display_name."""
    if store_name and str(store_name).strip():
        name = str(store_name).strip()
        if name != steam_id:
            return name[:128]
    for p in _load_players():
        if str(p.get("steam_id", "")).strip() == steam_id:
            nm = str(p.get("name") or "").strip()
            if nm:
                return nm[:128]
    return steam_id


def _touch_store_user_login(steam_id: str) -> None:
    """Registra ou atualiza conta web no login Steam — sempre sobrescreve steam_persona."""
    if not _db_ready() or not _is_valid_steamid64(steam_id):
        return
    norm_sid = _normalize_steam_id64(steam_id) or steam_id
    if _steam_api_key_configured():
        try:
            _refresh_steam_personas(None, [norm_sid], timeout=5.0)
        except Exception as exc:
            log.warning("steam persona no login %s: %s", steam_id, exc)
    db = _SessionLocal()
    try:
        now = _now()
        row = db.get(StoreUser, steam_id)
        if row is None:
            row = StoreUser(steam_id=steam_id, last_login_at=now)
            db.add(row)
        row.last_login_at = now
        try:
            from lottery_service import ensure_fixed_lottery_number

            ensure_fixed_lottery_number(db, steam_id)
        except Exception as lot_exc:
            log.warning("fixed_lottery_number no login %s: %s", steam_id, lot_exc)
        db.commit()
    except Exception as exc:
        db.rollback()
        _log_error("touch_store_user_login", steam_id=steam_id, error=str(exc))
    finally:
        _release_db_session(db)


def _backfill_store_users(engine: Any) -> None:
    """Popula store_users a partir de perfis, saldos e pedidos existentes (uma vez)."""
    try:
        with engine.connect() as conn:
            existing = conn.execute(text("SELECT COUNT(*) FROM store_users")).scalar() or 0
            if int(existing) > 0:
                return
    except Exception:
        return

    db = _SessionLocal()
    try:
        now = _now()
        steam_ids: set[str] = set()
        for row in db.execute(text("SELECT steam_id FROM players")).fetchall():
            sid = str(row[0] or "").strip()
            if _is_valid_steamid64(sid):
                steam_ids.add(sid)
        try:
            for row in db.query(MarketPlayerProfile.steam_id).all():
                sid = str(row[0] or "").strip()
                if _is_valid_steamid64(sid):
                    steam_ids.add(sid)
        except Exception:
            pass
        for row in db.query(Order.steam_id).distinct().all():
            sid = str(row[0] or "").strip()
            if _is_valid_steamid64(sid):
                steam_ids.add(sid)
        for row in db.query(PointPayment.steam_id).distinct().all():
            sid = str(row[0] or "").strip()
            if _is_valid_steamid64(sid):
                steam_ids.add(sid)
        for sid in steam_ids:
            if db.get(StoreUser, sid) is not None:
                continue
            db.add(StoreUser(
                steam_id=sid,
                display_name=_resolve_player_display_name(sid),
                created_at=now,
            ))
        db.commit()
        if steam_ids:
            _log("store_users_backfill", count=len(steam_ids))
    except Exception as exc:
        db.rollback()
        log.warning("store_users backfill falhou: %s", exc)
    finally:
        _release_db_session(db)


def _is_player_site_blocked(steam_id: str) -> bool:
    if not _db_ready() or _is_admin_steamid(steam_id):
        return False
    db = _SessionLocal()
    try:
        row = db.get(StoreUser, str(steam_id))
        return bool(row and row.site_access_blocked)
    except Exception:
        return False
    finally:
        _release_db_session(db)


def _store_user_blocked_fields(steam_id: str, *, db: Any | None = None) -> dict[str, Any]:
    if not _db_ready() and db is None:
        return {"site_access_blocked": False, "ban_reason": None}
    owns_session = db is None
    if owns_session:
        db = _SessionLocal()
    try:
        row = db.get(StoreUser, str(steam_id))
        if not row:
            return {"site_access_blocked": False, "ban_reason": None}
        return {
            "site_access_blocked": bool(row.site_access_blocked),
            "ban_reason": row.ban_reason,
        }
    finally:
        if owns_session:
            _release_db_session(db)


def _dt_iso(value: Any) -> str | None:
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def _list_admin_players(
    *,
    q: str = "",
    sort: str = "last_login",
    order: str = "desc",
    offset: int = 0,
    limit: int = 50,
) -> dict[str, Any]:
    """Lista admin completa (nome, âmbar, status, licenças, cargos, login).

    Path HTTP: só SQL (store_users + LEFT JOIN players + entitlements batch).
    Fora do path: Steam API, DDL/self-heal, RCON — backfill de nick em background.
    """
    if not _db_ready():
        return {"ok": False, "error": "Banco não configurado"}
    limit = max(1, min(200, int(limit)))
    offset = max(0, int(offset))
    q = (q or "").strip()
    sort_key = sort if sort in ("last_login", "display_name", "points", "created_at") else "last_login"
    sort_dir = "ASC" if str(order).lower() == "asc" else "DESC"
    t0 = time.perf_counter()
    timing: dict[str, int] = {}
    db = _SessionLocal()
    try:
        bind = db.get_bind()
        # Sem DDL/self-heal aqui. Cache de existência (sem re-inspect a cada request).
        is_mysql = _is_mysql_engine(bind)
        has_market_profile = _db_table_exists(bind, "market_player_profile")
        params: dict[str, Any] = {"lim": limit, "off": offset}
        where = "WHERE 1=1"
        if q:
            params["q"] = f"%{q}%"
            params["qexact"] = q
            search_bits = [
                "su.steam_id LIKE :q",
                "su.display_name LIKE :q",
                "su.steam_persona LIKE :q",
                "su.steam_id = :qexact",
            ]
            if has_market_profile:
                search_bits.append("mp.market_display_name LIKE :q")
            where += f" AND ({' OR '.join(search_bits)})"
        market_join_for_search = (
            f"LEFT JOIN market_player_profile mp ON {_steam_id_on_sql('mp.steam_id', 'su.steam_id', mysql=is_mysql)} "
            if has_market_profile and q
            else ""
        )
        players_join = (
            f"LEFT JOIN players p ON {_steam_id_on_sql('p.steam_id', 'su.steam_id', mysql=is_mysql)} "
        )
        points_expr = "COALESCE(p.points, 0)"
        sort_col = {
            "last_login": "su.last_login_at",
            "display_name": "COALESCE(su.steam_persona, su.display_name, su.steam_id)",
            "points": points_expr,
            "created_at": "su.created_at",
        }[sort_key]
        t_count = time.perf_counter()
        if q and has_market_profile:
            count_sql = (
                f"SELECT COUNT(*) FROM store_users su {market_join_for_search}{where}"
            )
        else:
            count_sql = f"SELECT COUNT(*) FROM store_users su {where}"
        total = int(db.execute(text(count_sql), params).scalar() or 0)
        timing["count_ms"] = int((time.perf_counter() - t_count) * 1000)
        t_rows = time.perf_counter()
        rows = db.execute(
            text(
                "SELECT su.steam_id, su.display_name, su.steam_persona, "
                f"{points_expr}, su.site_access_blocked, su.ban_reason, "
                "su.created_at, su.last_login_at "
                "FROM store_users su "
                f"{players_join}"
                f"{market_join_for_search}"
                f"{where} "
                f"ORDER BY {sort_col} {sort_dir}, su.steam_id ASC "
                "LIMIT :lim OFFSET :off"
            ),
            params,
        ).fetchall()
        timing["rows_ms"] = int((time.perf_counter() - t_rows) * 1000)
        steam_ids = [
            _normalize_steam_id64(r[0]) or str(r[0]).strip()
            for r in rows
        ]
        t_ents = time.perf_counter()
        ents_by_sid = _get_player_entitlements_batch(
            db, [s for s in steam_ids if s], allow_ddl=False,
        )
        timing["ents_ms"] = int((time.perf_counter() - t_ents) * 1000)
        persona_entries: list[tuple[str, str | None]] = []
        for r in rows:
            sid = _normalize_steam_id64(r[0]) or str(r[0]).strip()
            cached_persona = (str(r[2]).strip() if r[2] else "") or None
            if cached_persona == sid:
                cached_persona = None
            persona_entries.append((sid, cached_persona))

        # A listagem administrativa nunca espera a Steam: responde com os
        # nomes já persistidos e agenda os IDs sem cache em segundo plano.
        # Assim uma API externa lenta não segura o painel; a lista seguinte
        # mostrará os nicks depois que o worker persistir os resultados.
        db.commit()
        t_steam = time.perf_counter()
        personas = {
            sid: persona.strip()
            for sid, persona in persona_entries
            if persona and persona.strip() and persona.strip() != sid
        }
        missing_personas = [
            sid for sid, persona in persona_entries
            if sid and (not persona or not persona.strip() or persona.strip() == sid)
        ]
        steam_api_configured = _steam_api_key_configured()
        if missing_personas and steam_api_configured:
            _schedule_steam_persona_backfill(missing_personas)
        elif missing_personas:
            _warn_steam_api_key_missing("admin_players_list")
        persona_meta = {
            "steam_api_configured": steam_api_configured,
            "steam_persona_warning": (
                _STEAM_PERSONA_ADMIN_WARNING if missing_personas and not steam_api_configured else None
            ),
        }
        timing["steam_ms"] = int((time.perf_counter() - t_steam) * 1000)
        items: list[dict[str, Any]] = []
        for r in rows:
            sid = _normalize_steam_id64(r[0]) or str(r[0]).strip()
            persona = personas.get(sid)
            # O campo display_name pode conter um rótulo antigo/máscara; para
            # esta tela, somente steam_persona é um nick Steam confirmado.
            label = persona or sid
            ents = ents_by_sid.get(sid) or []
            license_groups = [e["group"] for e in ents if not _is_staff_role_group(e["group"])]
            staff_roles = [e["group"] for e in ents if _is_staff_role_group(e["group"])]
            items.append({
                "steam_id": sid,
                "steam_persona": persona if persona and str(persona).strip() != sid else None,
                "display_name": label,
                "points": int(r[3] or 0),
                "site_access_blocked": bool(r[4]),
                "ban_reason": r[5],
                "created_at": _dt_iso(r[6]),
                "last_login_at": _dt_iso(r[7]),
                "licenses": license_groups,
                "staff_roles": staff_roles,
            })
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        timing["total_ms"] = elapsed_ms
        _log(
            "get_admin_players_list",
            elapsed_ms=elapsed_ms,
            **timing,
            total=total,
            page=len(items),
            q_len=len(q),
            sort=sort_key,
        )
        return {
            "ok": True,
            "items": items,
            "total": total,
            "offset": offset,
            "limit": limit,
            "steam_api_configured": persona_meta.get("steam_api_configured", False),
            "steam_persona_warning": persona_meta.get("steam_persona_warning"),
            "timing": timing,
        }
    except Exception as exc:
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        _log_error("get_admin_players_list", error=str(exc), elapsed_ms=elapsed_ms)
        return {"ok": False, "error": str(exc)}
    finally:
        _release_db_session(db, force=True)


def _get_admin_player_detail(
    steam_id: str,
    *,
    cancel: threading.Event | None = None,
) -> dict[str, Any]:
    if not _db_ready():
        return {"ok": False, "error": "Banco não configurado"}
    steam_id = str(steam_id or "").strip()
    if not _is_valid_steamid64(steam_id):
        return {"ok": False, "error": "SteamID64 inválido"}
    if cancel is not None and cancel.is_set():
        return {"ok": False, "error": "cancelled", "cancelled": True}
    t0 = time.perf_counter()
    db = _SessionLocal()
    try:
        su = db.get(StoreUser, steam_id)
        if cancel is not None and cancel.is_set():
            return {"ok": False, "error": "cancelled", "cancelled": True}
        prof = _safe_market_profile(db, steam_id)
        # Reutilizar a mesma sessão — evita 2–3 connects extra sob pressão do Werkzeug.
        # points + kits vêm da MESMA row de `players` numa única query (menos 1 round-trip).
        points = 0
        kit_stash: dict[str, Any] = {}
        try:
            prow = db.execute(
                text("SELECT points, kits FROM players WHERE steam_id = :sid"),
                {"sid": steam_id},
            ).fetchone()
            if prow is not None:
                points = int(prow[0]) if prow[0] is not None else 0
                kit_stash = parse_kit_stash(prow[1])
        except Exception:
            points = _get_player_points(steam_id, db=db) or 0
            kit_stash = {}
        if cancel is not None and cancel.is_set():
            return {"ok": False, "error": "cancelled", "cancelled": True}
        entitlements = _get_player_entitlements(steam_id, db=db)
        if cancel is not None and cancel.is_set():
            return {"ok": False, "error": "cancelled", "cancelled": True}
        # ESSENCIAL = só leituras baratas por PK/índice (StoreUser PK, players PK,
        # player_entitlements por unique key, market_profile PK). NUNCA varre as
        # tabelas grandes orders/point_payments/market_listings nem o pending de
        # kits — isso escala com o VOLUME do jogador (griao com 10k pedidos) e
        # estourava o budget → parcial eterno. Pedidos, Dpações, listings e limites
        # de kits ficam no endpoint /heavy (lazy). Assim o essencial responde <8s
        # SEMPRE, mesmo para jogadores pesados, independente dos índices hot-path.
        cached_persona = None
        if su and su.steam_persona:
            cached_persona = str(su.steam_persona).strip() or None
            if cached_persona == steam_id:
                cached_persona = None
        persona = cached_persona
        display_name = _admin_player_persona_label(steam_id, steam_persona=persona)
        reg_fields = _auth_regulamento_fields(steam_id, db=db)
        # Catálogos vêm de cache em memória (mtime) — sem reparsear 1MB×N mapas.
        result = {
            "ok": True,
            "partial": True,
            "partial_reason": "deferred",
            "partial_retry_after_ms": 0,
            "hot_path_indexes_ready": bool(_HOT_PATH_INDEXES_READY),
            "partial_sections": [
                "recent_orders",
                "recent_donations",
                "kit_limits",
                "listings_count",
            ],
            "player": {
                "steam_id": steam_id,
                "steam_persona": persona if persona and str(persona).strip() != steam_id else None,
                "display_name": display_name,
                "points": points,
                "site_access_blocked": bool(su and su.site_access_blocked),
                "ban_reason": su.ban_reason if su else None,
                "created_at": _dt_iso(su.created_at) if su else None,
                "last_login_at": _dt_iso(su.last_login_at) if su else None,
                "market_display_name": (prof.market_display_name if prof else None),
                "commerce_enabled": bool(prof.commerce_enabled) if prof else False,
                "entitlements": _filter_license_entitlements(entitlements),
                "staff_roles": _get_player_staff_roles_from_list(entitlements),
                "kit_stash": kit_stash,
                "kit_limits": [],
                "listings_count": None,
                **reg_fields,
            },
            "recent_orders": [],
            "recent_donations": [],
            "license_catalog": _catalog_license_options(),
            "staff_role_catalog": _staff_role_catalog(),
            "kit_catalog": _catalog_kit_options(),
            "deliver_catalog": _admin_deliver_catalog_payload(),
        }
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        if elapsed_ms >= 500:
            _log(
                "get_admin_player_detail_slow",
                steam_id=steam_id,
                elapsed_ms=elapsed_ms,
            )
        return result
    except Exception as exc:
        _log_error("get_admin_player_detail", steam_id=steam_id, error=str(exc))
        return {"ok": False, "error": str(exc)}
    finally:
        _release_db_session(db, force=True)


# Budget curto do detalhe admin — o frontend aborta aos 15s. Preferimos SEMPRE uma
# resposta parcial rápida a segurar o worker até o browser desistir (200 órfão →
# «Falha ao carregar»). Override por env; <=0 desliga o budget.
_ADMIN_DETAIL_BUDGET_MS = max(0, int(os.environ.get("ARKSHOP_ADMIN_DETAIL_BUDGET_MS", "9000") or 0))
_ADMIN_DETAIL_HEAVY_BUDGET_MS = max(
    1000,
    int(os.environ.get("ARKSHOP_ADMIN_DETAIL_HEAVY_BUDGET_MS", "12000") or 12000),
)
# Bootstrap / kit-limits: alvo <2–3s. Frontend mantém timeout 15s — nunca aumentar.
_STORE_BOOTSTRAP_BUDGET_MS = max(
    0, int(os.environ.get("ARKSHOP_STORE_BOOTSTRAP_BUDGET_MS", "2500") or 0)
)
_KIT_LIMITS_BUDGET_MS = max(
    0, int(os.environ.get("ARKSHOP_KIT_LIMITS_BUDGET_MS", "2500") or 0)
)
# Limita threads órfãs do detalhe após budget — cada uma pode segurar 1 conexão do pool
# até o cancel libertar a sessão entre queries.
_ADMIN_DETAIL_BG_SLOTS = threading.BoundedSemaphore(
    max(1, int(os.environ.get("ARKSHOP_ADMIN_DETAIL_BG_SLOTS", "2") or 2))
)
_ADMIN_DETAIL_HEAVY_SLOTS = threading.BoundedSemaphore(
    max(1, int(os.environ.get("ARKSHOP_ADMIN_DETAIL_HEAVY_SLOTS", "2") or 2))
)


def _admin_player_detail_partial(
    steam_id: str,
    *,
    reason: str = "budget",
) -> dict[str, Any]:
    """Payload essencial e barato para quando o detalhe completo estoura o budget.

    Só toca em queries baratas (PK get + points/kits por steam_id). Qualquer secção que
    possa esperar índice/scan fica para o endpoint heavy, evitando somar 9s de budget
    + consultas lentas até bater no abort de 15s do browser.
    """
    steam_id = str(steam_id or "").strip()
    su = None
    points = 0
    persona: str | None = None
    reg_fields = _auth_regulamento_fields_offline()
    if _db_ready():
        db = _SessionLocal()
        try:
            su = db.get(StoreUser, steam_id)
            try:
                prow = db.execute(
                    text("SELECT points FROM players WHERE steam_id = :sid"),
                    {"sid": steam_id},
                ).fetchone()
                points = int(prow[0]) if prow and prow[0] is not None else 0
            except Exception:
                points = 0
            try:
                reg_fields = _auth_regulamento_fields(steam_id, db=db)
            except Exception:
                reg_fields = _auth_regulamento_fields_offline()
        except Exception as exc:
            _log_error("get_admin_player_detail_partial", steam_id=steam_id, error=str(exc))
        finally:
            _release_db_session(db)
    if su and su.steam_persona:
        cached = str(su.steam_persona).strip()
        persona = cached if cached and cached != steam_id else None
    display_name = _admin_player_persona_label(steam_id, steam_persona=persona)
    return {
        "ok": True,
        "partial": True,
        "partial_reason": str(reason or "budget"),
        "partial_retry_after_ms": 1500 if _HOT_PATH_INDEXES_READY else 4000,
        "hot_path_indexes_ready": bool(_HOT_PATH_INDEXES_READY),
        "partial_sections": [
            "entitlements",
            "recent_orders",
            "recent_donations",
            "kit_limits",
            "listings_count",
        ],
        "player": {
            "steam_id": steam_id,
            "steam_persona": persona,
            "display_name": display_name,
            "points": points,
            "site_access_blocked": bool(su and su.site_access_blocked),
            "ban_reason": su.ban_reason if su else None,
            "created_at": _dt_iso(su.created_at) if su else None,
            "last_login_at": _dt_iso(su.last_login_at) if su else None,
            "market_display_name": None,
            "commerce_enabled": False,
            "entitlements": [],
            "staff_roles": [],
            "kit_stash": {},
            "kit_limits": [],
            "listings_count": None,
            **reg_fields,
        },
        "recent_orders": [],
        "recent_donations": [],
        "license_catalog": _catalog_license_options(),
        "staff_role_catalog": _staff_role_catalog(),
        "kit_catalog": _catalog_kit_options(),
        "deliver_catalog": _admin_deliver_catalog_payload(),
    }


def _get_admin_player_detail_heavy(
    steam_id: str,
    *,
    cancel: threading.Event | None = None,
) -> dict[str, Any]:
    """Secções pesadas do detalhe admin, chamadas depois do essencial."""
    if not _db_ready():
        return {"ok": False, "error": "Banco não configurado"}
    steam_id = str(steam_id or "").strip()
    if not _is_valid_steamid64(steam_id):
        return {"ok": False, "error": "SteamID64 inválido"}
    if not _hot_path_indexes_ready_or_schedule("admin_player_detail_heavy"):
        return {
            "ok": True,
            "partial": True,
            "partial_reason": "indexes_not_ready",
            "partial_retry_after_ms": 4000,
            "hot_path_indexes_ready": False,
            "player": {
                "steam_id": steam_id,
                "entitlements": [],
                "staff_roles": [],
                "kit_stash": {},
                "kit_limits": [],
                "listings_count": None,
            },
            "recent_orders": [],
            "recent_donations": [],
        }
    if cancel is not None and cancel.is_set():
        return {"ok": False, "error": "cancelled", "cancelled": True}

    t0 = time.perf_counter()
    db = _SessionLocal()
    try:
        kit_stash: dict[str, Any] = {}
        try:
            prow = db.execute(
                text("SELECT kits FROM players WHERE steam_id = :sid"),
                {"sid": steam_id},
            ).fetchone()
            if prow is not None:
                kit_stash = parse_kit_stash(prow[0])
        except Exception:
            kit_stash = {}
        if cancel is not None and cancel.is_set():
            return {"ok": False, "error": "cancelled", "cancelled": True}

        entitlements = _get_player_entitlements(steam_id, db=db)
        if cancel is not None and cancel.is_set():
            return {"ok": False, "error": "cancelled", "cancelled": True}

        orders = (
            db.query(Order)
            .filter(Order.steam_id == steam_id)
            .order_by(Order.created_at.desc())
            .limit(20)
            .all()
        )
        if cancel is not None and cancel.is_set():
            return {"ok": False, "error": "cancelled", "cancelled": True}

        donations = (
            db.query(PointPayment)
            .filter(PointPayment.steam_id == steam_id)
            .order_by(PointPayment.created_at.desc())
            .limit(10)
            .all()
        )
        if cancel is not None and cancel.is_set():
            return {"ok": False, "error": "cancelled", "cancelled": True}

        listings_count = 0
        try:
            listings_count = (
                db.query(MarketListing)
                .filter(MarketListing.seller_steam_id == steam_id)
                .count()
            )
        except Exception:
            listings_count = 0
        if cancel is not None and cancel.is_set():
            return {"ok": False, "error": "cancelled", "cancelled": True}

        kit_limits = _build_player_kit_limits(db, steam_id, kit_stash=kit_stash)
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        if elapsed_ms >= 500:
            _log(
                "get_admin_player_detail_heavy_slow",
                steam_id=steam_id,
                elapsed_ms=elapsed_ms,
            )
        return {
            "ok": True,
            "partial": False,
            "hot_path_indexes_ready": True,
            "player": {
                "steam_id": steam_id,
                "entitlements": _filter_license_entitlements(entitlements),
                "staff_roles": _get_player_staff_roles_from_list(entitlements),
                "kit_stash": kit_stash,
                "kit_limits": kit_limits,
                "listings_count": listings_count,
            },
            "recent_orders": [
                {
                    "order_id": o.order_id,
                    "item_type": o.item_type,
                    "item_id": o.item_id,
                    "amount": o.amount,
                    "status": o.status,
                    "points_spent": o.points_spent,
                    "created_at": _dt_iso(o.created_at),
                }
                for o in orders
            ],
            "recent_donations": [
                {
                    "payment_id": p.payment_id,
                    "package_id": p.package_id,
                    "points": p.points,
                    "status": p.status,
                    "credited": p.credited,
                    "created_at": _dt_iso(p.created_at),
                }
                for p in donations
            ],
        }
    except Exception as exc:
        _log_error("get_admin_player_detail_heavy", steam_id=steam_id, error=str(exc))
        return {"ok": False, "error": str(exc)}
    finally:
        _release_db_session(db, force=True)


def _get_admin_player_detail_heavy_budgeted(steam_id: str) -> dict[str, Any]:
    budget_ms = min(_ADMIN_DETAIL_HEAVY_BUDGET_MS, 12500)
    if budget_ms <= 0:
        return _get_admin_player_detail_heavy(steam_id)
    if not _ADMIN_DETAIL_HEAVY_SLOTS.acquire(blocking=False):
        _log("get_admin_player_detail_heavy_slots_full", steam_id=str(steam_id or "").strip())
        return {
            "ok": True,
            "partial": True,
            "partial_reason": "heavy_slots_full",
            "partial_retry_after_ms": 2500,
            "hot_path_indexes_ready": bool(_HOT_PATH_INDEXES_READY),
            "player": {
                "steam_id": str(steam_id or "").strip(),
                "entitlements": [],
                "staff_roles": [],
                "kit_stash": {},
                "kit_limits": [],
                "listings_count": None,
            },
            "recent_orders": [],
            "recent_donations": [],
        }

    box: dict[str, Any] = {}
    done = threading.Event()
    cancel = threading.Event()

    def _worker() -> None:
        try:
            box["result"] = _get_admin_player_detail_heavy(steam_id, cancel=cancel)
        except Exception as exc:  # pragma: no cover - defensivo
            box["error"] = exc
        finally:
            done.set()
            try:
                if _SessionLocal is not None:
                    _SessionLocal.remove()
            except Exception:
                pass
            try:
                _ADMIN_DETAIL_HEAVY_SLOTS.release()
            except Exception:
                pass

    threading.Thread(
        target=_worker, name="admin-player-detail-heavy", daemon=True
    ).start()
    if done.wait(budget_ms / 1000.0):
        if "result" in box:
            result = box["result"]
            if isinstance(result, dict) and result.get("cancelled"):
                return {
                    "ok": True,
                    "partial": True,
                    "partial_reason": "heavy_cancelled",
                    "partial_retry_after_ms": 2500,
                    "hot_path_indexes_ready": bool(_HOT_PATH_INDEXES_READY),
                    "player": {
                        "steam_id": str(steam_id or "").strip(),
                        "entitlements": [],
                        "staff_roles": [],
                        "kit_stash": {},
                        "kit_limits": [],
                        "listings_count": None,
                    },
                    "recent_orders": [],
                    "recent_donations": [],
                }
            return result
        return {"ok": False, "error": str(box.get("error") or "detail_heavy_failed")}

    cancel.set()
    _log(
        "get_admin_player_detail_heavy_budget_exceeded",
        steam_id=str(steam_id or "").strip(),
        budget_ms=budget_ms,
    )
    return {
        "ok": True,
        "partial": True,
        "partial_reason": "heavy_budget",
        "partial_retry_after_ms": 2500 if _HOT_PATH_INDEXES_READY else 4000,
        "hot_path_indexes_ready": bool(_HOT_PATH_INDEXES_READY),
        "player": {
            "steam_id": str(steam_id or "").strip(),
            "entitlements": [],
            "staff_roles": [],
            "kit_stash": {},
            "kit_limits": [],
            "listings_count": None,
        },
        "recent_orders": [],
        "recent_donations": [],
    }


def _get_admin_player_detail_budgeted(steam_id: str) -> dict[str, Any]:
    """Corre o detalhe completo com deadline; se estourar, devolve parcial rápido.

    Após o budget: `cancel` solicita à thread órfã a liberação da scoped_session entre
    queries (não segura o pool para sempre). Slots limitados evitam tempestade de
    órfãs sob carga.
    """
    budget_ms = _ADMIN_DETAIL_BUDGET_MS
    if budget_ms <= 0:
        return _get_admin_player_detail(steam_id)
    # Só AGENDA o self-heal dos índices (necessários ao /heavy) — NÃO bloqueia o
    # essencial: este caminho já não toca nas tabelas grandes, logo é rápido mesmo
    # com índices ainda a criar. Antes devolvia o parcial mínimo e o admin ficava
    # sem o cartão do jogador enquanto o DDL corria.
    if not _HOT_PATH_INDEXES_READY:
        _hot_path_indexes_ready_or_schedule("admin_player_detail")

    if not _ADMIN_DETAIL_BG_SLOTS.acquire(blocking=False):
        _log(
            "get_admin_player_detail_bg_slots_full",
            steam_id=str(steam_id or "").strip(),
        )
        try:
            return _admin_player_detail_partial(steam_id)
        except Exception as exc:  # pragma: no cover
            _log_error(
                "get_admin_player_detail_partial_failed",
                steam_id=str(steam_id or "").strip(),
                error=str(exc),
            )
            return {
                "ok": True,
                "partial": True,
                "partial_reason": "budget_hard",
                "player": {
                    "steam_id": str(steam_id or "").strip(),
                    "steam_persona": None,
                    "display_name": str(steam_id or "").strip(),
                    "points": 0,
                    "site_access_blocked": False,
                    "ban_reason": None,
                    "created_at": None,
                    "last_login_at": None,
                    "market_display_name": None,
                    "commerce_enabled": False,
                    "entitlements": [],
                    "staff_roles": [],
                    "kit_stash": {},
                    "kit_limits": [],
                    "listings_count": None,
                    **_auth_regulamento_fields_offline(),
                },
                "recent_orders": [],
                "recent_donations": [],
                "license_catalog": _catalog_license_options(),
                "staff_role_catalog": _staff_role_catalog(),
                "kit_catalog": _catalog_kit_options(),
                "deliver_catalog": _admin_deliver_catalog_payload(),
            }

    box: dict[str, Any] = {}
    done = threading.Event()
    cancel = threading.Event()

    def _worker() -> None:
        try:
            box["result"] = _get_admin_player_detail(steam_id, cancel=cancel)
        except Exception as exc:  # pragma: no cover - defensivo
            box["error"] = exc
        finally:
            done.set()
            try:
                if _SessionLocal is not None:
                    _SessionLocal.remove()
            except Exception:
                pass
            try:
                _ADMIN_DETAIL_BG_SLOTS.release()
            except Exception:
                pass

    threading.Thread(
        target=_worker, name="admin-player-detail", daemon=True
    ).start()
    if done.wait(budget_ms / 1000.0):
        if "result" in box:
            result = box["result"]
            if isinstance(result, dict) and result.get("cancelled"):
                try:
                    return _admin_player_detail_partial(steam_id)
                except Exception:
                    pass
            return result
        return {"ok": False, "error": str(box.get("error") or "detail_failed")}
    # Budget esgotado: cancela a órfã (liberta sessão no próximo checkpoint) e
    # responde parcial na thread do request.
    cancel.set()
    _log(
        "get_admin_player_detail_budget_exceeded",
        steam_id=str(steam_id or "").strip(),
        budget_ms=budget_ms,
    )
    try:
        return _admin_player_detail_partial(steam_id)
    except Exception as exc:  # pragma: no cover - defensivo
        _log_error(
            "get_admin_player_detail_partial_failed",
            steam_id=str(steam_id or "").strip(),
            error=str(exc),
        )
    return {
        "ok": True,
        "partial": True,
        "partial_reason": "budget_hard",
        "player": {
            "steam_id": str(steam_id or "").strip(),
            "steam_persona": None,
            "display_name": str(steam_id or "").strip(),
            "points": 0,
            "site_access_blocked": False,
            "ban_reason": None,
            "created_at": None,
            "last_login_at": None,
            "market_display_name": None,
            "commerce_enabled": False,
            "entitlements": [],
            "staff_roles": [],
            "kit_stash": {},
            "kit_limits": [],
            "listings_count": None,
            **_auth_regulamento_fields_offline(),
        },
        "recent_orders": [],
        "recent_donations": [],
        "license_catalog": _catalog_license_options(),
        "staff_role_catalog": _staff_role_catalog(),
        "kit_catalog": _catalog_kit_options(),
        "deliver_catalog": _admin_deliver_catalog_payload(),
    }


_LICENSE_GROUP_SKIP = frozenset({"Admins", "Staff", "Default", "VIPDoacao", ""})
_LICENSE_ID_GROUP_FALLBACK: dict[str, str] = {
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
    "vip_bronze": "VIPBronze",
    "vip_prata": "VIPPrata",
    "vip_ouro": "VIPOuro",
    "vip_diamante": "VIPDiamante",
}


def _is_catalog_license_item(entry: dict[str, Any], item_id: str = "") -> bool:
    """Item concedível como licença — alinhado ao editor/catálogo público."""
    from catalog_enrich import _is_license_entry

    return _is_license_entry(entry, item_id or "item")


def _catalog_license_group(entry: dict[str, Any], item_id: str) -> str:
    lic = _get_license_grant(entry, item_id)
    if lic and str(lic.get("Group") or "").strip():
        return _normalize_entitlement_group(str(lic["Group"]).strip())
    for perm in _parse_permissions_field(entry):
        if perm not in _LICENSE_GROUP_SKIP:
            return _normalize_entitlement_group(perm)
    key = str(item_id or "").strip().lower()
    if key.startswith("licenca_"):
        suffix = key[8:]
        if suffix.endswith("_renovacao"):
            suffix = suffix[: -len("_renovacao")]
        if suffix in _LICENSE_ID_GROUP_FALLBACK:
            return _LICENSE_ID_GROUP_FALLBACK[suffix]
        parts = suffix.split("_")
        if len(parts) == 2 and parts[0] == "vip":
            tier = parts[1]
            return "VIP" + (tier[:1].upper() + tier[1:] if tier else "")
        # Nunca persistir SKU `licenca_*` como PermissionGroup.
        return ""
    return str(item_id or "").strip()


def _catalog_license_days(entry: dict[str, Any], item_id: str = "") -> int:
    lic = entry.get("LicenseGrant")
    if isinstance(lic, dict) and lic.get("Days") is not None:
        return int(lic.get("Days", 30) or 30)
    cmd_grant = _license_grant_from_commands(entry)
    if cmd_grant and cmd_grant.get("Days") is not None:
        return int(cmd_grant.get("Days", 30) or 30)
    return 30


def _count_catalog_license_items(data: dict[str, Any]) -> int:
    items = _catalog_item_map(data)
    return sum(
        1
        for key, entry in items.items()
        if isinstance(entry, dict) and _is_catalog_license_item(entry, key)
    )


_RICHEST_LICENSE_CONFIG_CACHE: dict[str, Any] = {"fingerprint": "", "data": None}
_LICENSE_OPTIONS_CACHE: dict[str, Any] = {"fingerprint": "", "items": None}
_KIT_OPTIONS_CACHE: dict[str, Any] = {"fingerprint": "", "items": None}
_SHOP_DELIVER_OPTIONS_CACHE: dict[str, Any] = {"fingerprint": "", "data": None}


def _catalog_files_fingerprint() -> str:
    """mtime+size dos configs candidatos — barato; evita reparse JSON de 1MB×N mapas."""
    parts: list[str] = []
    try:
        s = _load_settings()
        primary = Path(s.get("config_path", _DEFAULT_CONFIG_PATH))
        paths = [primary, *_collect_catalog_search_paths()]
    except Exception:
        paths = list(_collect_catalog_search_paths())
    seen: set[str] = set()
    for path in paths:
        try:
            if not path.is_file():
                continue
            key = str(path.resolve())
            if key in seen:
                continue
            seen.add(key)
            st = path.stat()
            parts.append(f"{key}:{st.st_mtime_ns}:{st.st_size}")
        except OSError:
            continue
    return "|".join(parts)


def _read_richest_license_catalog_config() -> dict[str, Any]:
    """Licenças do catalog.json configurado.

    Antes varria mapas/repo e ficava com o arquivo que tinha mais licenças —
    a loja mostrava itens de uma cópia antiga.
    """
    data = _read_shop_config()
    return data if isinstance(data, dict) else {}


def _catalog_license_options() -> list[dict[str, Any]]:
    fingerprint = _catalog_files_fingerprint()
    cached_items = _LICENSE_OPTIONS_CACHE.get("items")
    if (
        fingerprint
        and _LICENSE_OPTIONS_CACHE.get("fingerprint") == fingerprint
        and isinstance(cached_items, list)
    ):
        return cached_items
    data = _read_richest_license_catalog_config()
    items = _catalog_item_map(data)
    out: list[dict[str, Any]] = []
    seen_groups: set[str] = set()
    for key, entry in items.items():
        if not isinstance(entry, dict) or not _is_catalog_license_item(entry, key):
            continue
        group = _catalog_license_group(entry, key)
        if not group or group in seen_groups:
            continue
        days = _catalog_license_days(entry, key)
        seen_groups.add(group)
        label = str(
            entry.get("Description")
            or entry.get("Name")
            or key
        ).strip()
        out.append({
            "item_id": key,
            "group": group,
            "label": label,
            "days": days,
            "permanent": days <= 0,
        })
    out.sort(key=lambda x: (x["label"].lower(), x["group"].lower()))
    _LICENSE_OPTIONS_CACHE["fingerprint"] = fingerprint
    _LICENSE_OPTIONS_CACHE["items"] = out
    return out


def _catalog_kit_options() -> list[dict[str, Any]]:
    fingerprint = _catalog_files_fingerprint()
    cached_items = _KIT_OPTIONS_CACHE.get("items")
    if (
        fingerprint
        and _KIT_OPTIONS_CACHE.get("fingerprint") == fingerprint
        and isinstance(cached_items, list)
    ):
        return cached_items
    kits = _read_shop_config().get("Kits") or {}
    out: list[dict[str, Any]] = []
    if isinstance(kits, dict):
        for key, entry in kits.items():
            if not isinstance(entry, dict):
                continue
            out.append({
                "kit_id": key,
                "label": str(entry.get("Description") or key),
                "price": int(entry.get("Price", 0) or 0),
            })
    out.sort(key=lambda x: x["label"].lower())
    _KIT_OPTIONS_CACHE["fingerprint"] = fingerprint
    _KIT_OPTIONS_CACHE["items"] = out
    return out


def _catalog_entry_dino_level(entry: dict[str, Any]) -> int:
    """Nível do dino no catálogo (Dinos[0].Level; tolerante a catálogos antigos)."""
    from dino_levels import entry_dino_level

    return entry_dino_level(entry)


def _catalog_shop_deliver_options() -> dict[str, list[dict[str, Any]]]:
    """SKUs resgatáveis do catálogo Items, alinhados às abas Itens / Dinos (todos os níveis).

    ``dinos200`` é alias legado (subconjunto de ``dinos`` com nível 200) para clientes antigos.
    """
    fingerprint = _catalog_files_fingerprint()
    cached = _SHOP_DELIVER_OPTIONS_CACHE.get("data")
    if (
        fingerprint
        and _SHOP_DELIVER_OPTIONS_CACHE.get("fingerprint") == fingerprint
        and isinstance(cached, dict)
    ):
        return cached
    items_map = _catalog_item_map(_read_shop_config())
    items_out: list[dict[str, Any]] = []
    dinos_out: list[dict[str, Any]] = []
    dinos200_out: list[dict[str, Any]] = []
    for key, entry in items_map.items():
        if not isinstance(entry, dict):
            continue
        if _is_catalog_license_item(entry, key):
            continue
        label = str(entry.get("Description") or entry.get("Name") or key).strip() or key
        price = int(entry.get("Price", 0) or 0)
        typ = str(entry.get("Type") or "item").lower()
        row: dict[str, Any] = {
            "item_id": key,
            "label": label,
            "price": price,
            "type": typ,
        }
        if typ == "dino":
            level = _catalog_entry_dino_level(entry)
            row["dino_level"] = level
            if level != 1:
                row["label"] = f"{label} (Nv.{level})"
            dinos_out.append(row)
            if level == 200:
                dinos200_out.append(row)  # alias legado
        else:
            items_out.append(row)
    items_out.sort(key=lambda x: x["label"].lower())
    dinos_out.sort(key=lambda x: x["label"].lower())
    dinos200_out.sort(key=lambda x: x["label"].lower())
    result = {"items": items_out, "dinos": dinos_out, "dinos200": dinos200_out}
    _SHOP_DELIVER_OPTIONS_CACHE["fingerprint"] = fingerprint
    _SHOP_DELIVER_OPTIONS_CACHE["data"] = result
    return result


def _admin_deliver_catalog_payload() -> dict[str, Any]:
    """Payload único para o seletor admin: itens, dinos, dinos200 e kits."""
    shop = _catalog_shop_deliver_options()
    kits = [
        {
            "item_id": k["kit_id"],
            "label": k["label"],
            "price": int(k.get("price") or 0),
            "type": "kit",
        }
        for k in _catalog_kit_options()
    ]
    return {
        "items": list(shop.get("items") or []),
        "dinos": list(shop.get("dinos") or []),
        "dinos200": list(shop.get("dinos200") or []),
        "kits": kits,
    }


def _subtract_player_points_tx(db: Any, steam_id: str, amount: int) -> int:
    if amount <= 0:
        raise ValueError("amount must be positive")
    current = _player_points_tx(db, steam_id)
    if current < amount:
        raise ValueError("insufficient_balance")
    return _set_player_points_tx(db, steam_id, current - amount)


def _admin_player_points_adjust(
    steam_id: str,
    *,
    mode: str,
    amount: int,
    reason: str = "",
) -> dict[str, Any]:
    steam_id = str(steam_id or "").strip()
    if not _is_valid_steamid64(steam_id):
        return {"ok": False, "error": "SteamID64 inválido"}
    if not _db_ready():
        return {"ok": False, "error": "Banco não configurado"}
    mode = str(mode or "add").strip().lower()
    amount = int(amount or 0)
    db = _SessionLocal()
    try:
        before = _get_player_points(steam_id) or 0
        if mode == "add":
            if amount <= 0:
                return {"ok": False, "error": "Quantidade deve ser maior que zero"}
            after = _add_player_points_tx(db, steam_id, amount)
            event_type = "admin_player_points_add"
        elif mode == "subtract":
            if amount <= 0:
                return {"ok": False, "error": "Quantidade deve ser maior que zero"}
            after = _subtract_player_points_tx(db, steam_id, amount)
            event_type = "admin_player_points_subtract"
        elif mode == "set":
            if amount < 0:
                return {"ok": False, "error": "Saldo não pode ser negativo"}
            after = _set_player_points_tx(db, steam_id, amount)
            event_type = "admin_player_points_set"
        else:
            return {"ok": False, "error": f"Modo inválido: {mode}"}
        db.commit()
        delta = after - before
        if delta != 0:
            try:
                from amber_ledger import record_admin_adjust

                record_admin_adjust(
                    db,
                    steam_id=steam_id,
                    delta=delta,
                    event_type=event_type,
                    idempotency_key=f"admin:player:{steam_id}:{int(_now().timestamp() * 1000000)}",
                    commit=True,
                )
            except Exception as amber_exc:
                log.warning("Ambarômetro admin player hook: %s", amber_exc)
        _audit_event(
            event_type,
            actor_type="admin",
            actor_steam_id=str(_steam_id_from_session() or ""),
            target_steam_id=steam_id,
            amount=after,
            status_before=str(before),
            status_after=str(after),
            message=reason or f"Saldo: {before} → {after}",
            mode=mode,
            delta=delta,
        )
        return {"ok": True, "steam_id": steam_id, "points": after, "before": before, "after": after}
    except Exception as exc:
        db.rollback()
        return {"ok": False, "error": str(exc)}
    finally:
        _release_db_session(db)


def _admin_player_ban(steam_id: str, *, blocked: bool, reason: str = "") -> dict[str, Any]:
    steam_id = str(steam_id or "").strip()
    if not _is_valid_steamid64(steam_id):
        return {"ok": False, "error": "SteamID64 inválido"}
    if _is_admin_steamid(steam_id):
        return {"ok": False, "error": "Não é possível bloquear um administrador"}
    if not _db_ready():
        return {"ok": False, "error": "Banco não configurado"}
    db = _SessionLocal()
    try:
        row = db.get(StoreUser, steam_id)
        if row is None:
            row = StoreUser(steam_id=steam_id, display_name=steam_id)
            db.add(row)
        before = bool(row.site_access_blocked)
        row.site_access_blocked = bool(blocked)
        ban_reason_val = (reason or "").strip()[:2000] if blocked else None
        row.ban_reason = ban_reason_val
        db.commit()
        _audit_event(
            "admin_player_unban" if not blocked else "admin_player_ban",
            actor_type="admin",
            actor_steam_id=str(_steam_id_from_session() or ""),
            target_steam_id=steam_id,
            status_before="blocked" if before else "active",
            status_after="blocked" if blocked else "active",
            message=reason or ("Acesso liberado" if not blocked else "Acesso bloqueado"),
        )
        return {
            "ok": True,
            "steam_id": steam_id,
            "site_access_blocked": bool(blocked),
            "ban_reason": ban_reason_val,
        }
    except Exception as exc:
        db.rollback()
        return {"ok": False, "error": str(exc)}
    finally:
        _release_db_session(db)


def _admin_player_license(
    steam_id: str,
    *,
    action: str,
    group: str = "",
    days: int = 30,
    reason: str = "",
) -> dict[str, Any]:
    steam_id = str(steam_id or "").strip()
    group = _normalize_entitlement_group(str(group or "").strip())
    if not _is_valid_steamid64(steam_id):
        return {"ok": False, "error": "SteamID64 inválido"}
    if not group:
        return {"ok": False, "error": "Grupo de licença obrigatório"}
    if _is_staff_role_group(group):
        return {
            "ok": False,
            "error": "MOD/STAFF são cargos da equipe — use a seção Cargos no painel do jogador.",
        }
    action = str(action or "grant").strip().lower()
    if not _db_ready():
        return {"ok": False, "error": "Banco não configurado"}
    admin_sid = str(_steam_id_from_session() or "")
    perm_sync: list[dict[str, Any]] = []
    try:
        if action == "grant":
            _grant_player_entitlement(
                steam_id,
                group,
                int(days),
                source=f"admin:{admin_sid}",
                notes=reason or "grant_admin",
            )
            perm_sync = _sync_license_permissions_all_servers(
                steam_id, group, grant=True, days=int(days),
            )
            _audit_event(
                "admin_player_license_grant",
                actor_type="admin",
                actor_steam_id=admin_sid,
                target_steam_id=steam_id,
                item_id=group,
                amount=int(days),
                message=reason or f"Licença {group} concedida",
            )
        elif action == "revoke":
            _revoke_player_entitlement_by_group(steam_id, group)
            perm_sync = _sync_license_permissions_all_servers(
                steam_id, group, grant=False,
            )
            _audit_event(
                "admin_player_license_revoke",
                actor_type="admin",
                actor_steam_id=admin_sid,
                target_steam_id=steam_id,
                item_id=group,
                message=reason or f"Licença {group} revogada",
            )
        else:
            return {"ok": False, "error": f"Ação inválida: {action}"}
        return {
            "ok": True,
            "steam_id": steam_id,
            "group": group,
            "action": action,
            "entitlements": _filter_license_entitlements(_get_player_entitlements(steam_id)),
            "permissions_sync": perm_sync,
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def _is_staff_role_group(group: str) -> bool:
    return str(group or "").strip() in STAFF_ROLE_GROUPS


def _staff_role_catalog() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for group in sorted(STAFF_ROLE_GROUPS, key=lambda g: STAFF_ROLE_LABELS.get(g, g)):
        out.append({
            "group": group,
            "label": STAFF_ROLE_LABELS.get(group, group),
            "timed_bonus": _timed_points_bonus_for_group(group),
            "permanent": True,
        })
    return out


def _filter_license_entitlements(entitlements: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [e for e in entitlements if not _is_staff_role_group(str(e.get("group") or ""))]


def _get_player_staff_roles_from_list(entitlements: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [e for e in entitlements if _is_staff_role_group(str(e.get("group") or ""))]


def _get_player_staff_roles(steam_id: str) -> list[dict[str, Any]]:
    return _get_player_staff_roles_from_list(_get_player_entitlements(steam_id))


def _sync_permissions_all_servers(
    steam_id: str,
    group: str,
    *,
    grant: bool,
) -> list[dict[str, Any]]:
    """Sincroniza grupo MOD/STAFF no plugin Permissions (MySQL + RCON)."""
    results: list[dict[str, Any]] = []
    shop_url = _ACTIVE_DATABASE_URL or _resolve_database_url()
    try:
        from permission_db_sync import grant_group_in_permission_db, revoke_group_in_permission_db

        if grant:
            db_res = grant_group_in_permission_db(shop_url, steam_id, group, days=0)
        else:
            db_res = revoke_group_in_permission_db(shop_url, steam_id, group)
        results.append({
            "server_id": "mysql",
            "label": "ark_permission (MySQL)",
            "ok": bool(db_res.get("ok")),
            "error": db_res.get("error"),
            "response": db_res.get("note") or "OK",
        })
    except Exception as exc:
        results.append({
            "server_id": "mysql",
            "label": "ark_permission (MySQL)",
            "ok": False,
            "error": str(exc),
        })

    cmd = (
        f"Permissions.Add {steam_id} {group}"
        if grant
        else f"Permissions.Remove {steam_id} {group}"
    )
    results.extend(_rcon_permission_fanout(cmd))
    return results


def _parse_entitlement_expires(raw: Any) -> datetime | None:
    if raw is None:
        return None
    if isinstance(raw, datetime):
        return raw if raw.tzinfo else raw.replace(tzinfo=UTC)
    try:
        parsed = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        return parsed
    except Exception:
        return None


def _entitlement_hours_remaining(
    steam_id: str,
    group: str,
    *,
    fallback_days: int = 30,
    entitlements: list[dict[str, Any]] | None = None,
) -> int:
    """Horas restantes da licença em player_entitlements (após renovação com soma)."""
    ents = entitlements if entitlements is not None else _get_player_entitlements(steam_id)
    for ent in ents:
        if str(ent.get("group") or "") != str(group):
            continue
        if ent.get("permanent"):
            return 0
        exp = _parse_entitlement_expires(ent.get("expires_at") or ent.get("expires"))
        if exp is None:
            return 0
        now = datetime.now(UTC)
        secs = (exp - now).total_seconds()
        return max(1, int((secs + 3599) // 3600))  # ceil hours
    return max(1, int(fallback_days or 30) * 24)


def _rcon_permission_fanout(
    cmd: str,
    *,
    settings: dict[str, Any] | None = None,
    servers: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Envia comando Permissions.* a todos os mapas em PARALELO (não sequencial).

    Cada mapa é limitado pelo timeout do rcon_command; com N mapas offline o
    pior caso é ~1×timeout (paralelo) em vez de N×timeout (sequencial).
    """
    settings = settings if settings is not None else _load_settings()
    servers = servers if servers is not None else _load_servers()
    targets: list[dict[str, Any] | None] = list(servers) if servers else [None]

    def _one(srv: dict[str, Any] | None) -> dict[str, Any]:
        sid = str(srv.get("server_id") or "").strip() if srv else None
        label = str(srv.get("label") or sid or "padrão") if srv else "padrão"
        host, port, password, _ = _resolve_rcon_target(sid, settings)
        if not password:
            return {
                "server_id": sid or "default",
                "label": label,
                "ok": False,
                "error": "RCON sem senha configurada",
            }
        try:
            resp = _rcon_command(host, port, password, cmd, connect_retries=2)
            return {
                "server_id": sid or "default",
                "label": label,
                "ok": True,
                "response": resp[:120],
            }
        except Exception as exc:
            return {
                "server_id": sid or "default",
                "label": label,
                "ok": False,
                "error": str(exc),
            }

    if len(targets) == 1:
        return [_one(targets[0])]
    results: list[dict[str, Any]] = []
    with ThreadPoolExecutor(
        max_workers=min(8, len(targets)), thread_name_prefix="perm-fanout",
    ) as pool:
        futures = [pool.submit(_one, srv) for srv in targets]
        for fut in futures:
            try:
                results.append(fut.result())
            except Exception as exc:
                results.append({"server_id": "?", "label": "?", "ok": False, "error": str(exc)})
    return results


def _rcon_permission_fanout_background(cmd: str, *, context: str = "") -> None:
    """Fan-out RCON em thread daemon — hot paths (compra/claim) não esperam RCON."""
    settings = _load_settings()
    servers = _load_servers()

    def _worker() -> None:
        try:
            results = _rcon_permission_fanout(cmd, settings=settings, servers=servers)
            failed = [r for r in results if not r.get("ok")]
            if failed:
                _log(
                    "license_perm_rcon_fanout_partial",
                    context=context,
                    command=cmd,
                    ok=len(results) - len(failed),
                    total=len(results),
                    errors=[f"{r.get('label')}: {r.get('error')}" for r in failed][:6],
                )
        except Exception as exc:
            _log_error("license_perm_rcon_fanout", context=context, command=cmd, error=str(exc))

    threading.Thread(
        target=_worker, daemon=True, name="arkshop-perm-rcon-fanout",
    ).start()


def _sync_license_permissions_all_servers(
    steam_id: str,
    group: str,
    *,
    grant: bool,
    days: int = 0,
    rcon_async: bool = False,
) -> list[dict[str, Any]]:
    """Sincroniza licença no Permissions (MySQL directo + RCON nos mapas).

    Em grant temporário usa horas restantes de player_entitlements (após renovação
    que soma dias) — não só days*24 a partir de agora.

    rcon_async=True (hot paths de jogador): MySQL síncrono (fonte de verdade do
    plugin), fan-out RCON em background — request não espera mapas offline.
    """
    results: list[dict[str, Any]] = []
    shop_url = _ACTIVE_DATABASE_URL or _resolve_database_url()
    hours_for_rcon = max(1, int(days or 0) * 24) if int(days or 0) > 0 else 0
    try:
        from permission_db_sync import grant_group_in_permission_db, revoke_group_in_permission_db

        if grant:
            # Espelha expires real (inclui residual + dias novos) em ark_permission.
            ents = _get_player_entitlements(steam_id)
            if any(
                str(e.get("group") or "") == str(group)
                for e in ents
            ):
                db_res_list = _sync_player_entitlements_to_permission_db(steam_id, ents)
                results.extend(db_res_list)
                hours_for_rcon = _entitlement_hours_remaining(
                    steam_id, group, fallback_days=int(days or 30), entitlements=ents,
                )
            else:
                db_res = grant_group_in_permission_db(
                    shop_url, steam_id, group, days=int(days or 0),
                )
                results.append({
                    "server_id": "mysql",
                    "label": "ark_permission (MySQL)",
                    "ok": bool(db_res.get("ok")),
                    "error": db_res.get("error"),
                    "response": "OK",
                })
        else:
            db_res = revoke_group_in_permission_db(shop_url, steam_id, group)
            results.append({
                "server_id": "mysql",
                "label": "ark_permission (MySQL)",
                "ok": bool(db_res.get("ok")),
                "error": db_res.get("error"),
                "response": "OK",
            })
    except Exception as exc:
        results.append({
            "server_id": "mysql",
            "label": "ark_permission (MySQL)",
            "ok": False,
            "error": str(exc),
        })

    if grant:
        cmd = (
            f"Permissions.Add {steam_id} {group}"
            if int(days) <= 0 and hours_for_rcon <= 0
            else f"Permissions.AddTimed {steam_id} {group} {int(hours_for_rcon)}"
        )
    else:
        cmd = f"Permissions.Remove {steam_id} {group}"
    if rcon_async:
        _rcon_permission_fanout_background(cmd, context=f"license:{group}:{steam_id}")
        results.append({
            "server_id": "rcon",
            "label": "RCON (mapas)",
            "ok": True,
            "response": "fan-out em background",
            "queued": True,
        })
        return results
    results.extend(_rcon_permission_fanout(cmd))
    return results


def _license_perm_sync_spec(steam_id: str, group: str, days: int) -> dict[str, Any]:
    return {
        "steam_id": str(steam_id),
        "group": str(group),
        "days": int(days or 30),
    }


def _flush_deferred_license_perm_syncs(specs: list[dict[str, Any]]) -> None:
    """Sync ark_permission + RCON fora de sessão web — evita pool starvation."""
    for spec in specs:
        try:
            _sync_license_permissions_all_servers(
                spec["steam_id"],
                spec["group"],
                grant=True,
                days=int(spec.get("days") or 30),
                rcon_async=True,
            )
        except Exception as exc:
            _log_error(
                "deferred_license_perm_sync",
                steam_id=spec.get("steam_id"),
                group=spec.get("group"),
                error=str(exc),
            )


def _admin_player_staff_role(
    steam_id: str,
    *,
    action: str,
    group: str = "",
    reason: str = "",
) -> dict[str, Any]:
    steam_id = str(steam_id or "").strip()
    group = str(group or "").strip()
    if not _is_valid_steamid64(steam_id):
        return {"ok": False, "error": "SteamID64 inválido"}
    if not group:
        return {"ok": False, "error": "Cargo obrigatório"}
    if not _is_staff_role_group(group):
        return {"ok": False, "error": f"Cargo inválido: {group}"}
    action = str(action or "grant").strip().lower()
    if not _db_ready():
        return {"ok": False, "error": "Banco não configurado"}
    admin_sid = str(_steam_id_from_session() or "")
    try:
        if action == "grant":
            _grant_player_entitlement(
                steam_id,
                group,
                0,
                source=f"staff_role:admin:{admin_sid}",
                notes=reason or "staff_grant",
            )
            _audit_event(
                "admin_player_staff_role_grant",
                actor_type="admin",
                actor_steam_id=admin_sid,
                target_steam_id=steam_id,
                item_id=group,
                message=reason or f"Cargo {group} concedido",
            )
            perm_sync = _sync_permissions_all_servers(steam_id, group, grant=True)
        elif action == "revoke":
            _revoke_player_entitlement_by_group(steam_id, group)
            _audit_event(
                "admin_player_staff_role_revoke",
                actor_type="admin",
                actor_steam_id=admin_sid,
                target_steam_id=steam_id,
                item_id=group,
                message=reason or f"Cargo {group} removido",
            )
            perm_sync = _sync_permissions_all_servers(steam_id, group, grant=False)
        else:
            return {"ok": False, "error": f"Ação inválida: {action}"}
        return {
            "ok": True,
            "steam_id": steam_id,
            "group": group,
            "action": action,
            "staff_roles": _get_player_staff_roles(steam_id),
            "permissions_sync": perm_sync,
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def _admin_player_kit(
    steam_id: str,
    *,
    mode: str,
    kit_id: str,
    amount: int = 1,
    reason: str = "",
) -> dict[str, Any]:
    steam_id = str(steam_id or "").strip()
    kit_id = str(kit_id or "").strip()
    amount = max(1, int(amount or 1))
    mode = str(mode or "deliver").strip().lower()
    if not _is_valid_steamid64(steam_id):
        return {"ok": False, "error": "SteamID64 inválido"}
    if not kit_id:
        return {"ok": False, "error": "kit_id obrigatório"}
    entry = _catalog_entry("kit", kit_id)
    if not entry:
        return {"ok": False, "error": f"Kit «{kit_id}» não encontrado no catálogo"}
    admin_sid = str(_steam_id_from_session() or "")
    if mode == "stash":
        if not _db_ready():
            return {"ok": False, "error": "Banco não configurado"}
        db = _SessionLocal()
        try:
            row = db.execute(
                text("SELECT kits FROM players WHERE steam_id = :sid"),
                {"sid": steam_id},
            ).fetchone()
            stash: dict[str, Any] = {}
            if row and row[0]:
                try:
                    stash = json.loads(row[0]) if isinstance(row[0], str) else {}
                except Exception:
                    stash = {}
            resolved = _resolve_catalog_item_id("kit", kit_id)
            cur = int((stash.get(resolved) or {}).get("Amount", 0) or 0)
            stash[resolved] = {"Amount": cur + amount}
            kits_json = json.dumps(stash, ensure_ascii=False)
            if _is_mysql_engine(db):
                db.execute(
                    text(
                        "INSERT INTO players (steam_id, points, kits) VALUES (:sid, 0, :kits) "
                        "ON DUPLICATE KEY UPDATE kits = :kits"
                    ),
                    {"sid": steam_id, "kits": kits_json},
                )
            else:
                db.execute(
                    text(
                        "INSERT INTO players (steam_id, points, kits) VALUES (:sid, 0, :kits) "
                        "ON CONFLICT(steam_id) DO UPDATE SET kits = :kits"
                    ),
                    {"sid": steam_id, "kits": kits_json},
                )
            db.commit()
            _audit_event(
                "admin_player_kit_stash",
                actor_type="admin",
                actor_steam_id=admin_sid,
                target_steam_id=steam_id,
                item_type="kit",
                item_id=resolved,
                amount=amount,
                message=reason or f"Kit {resolved} +{amount} no stash",
            )
            return {"ok": True, "mode": "stash", "kit_id": resolved, "stash": stash}
        except Exception as exc:
            db.rollback()
            return {"ok": False, "error": str(exc)}
        finally:
            _release_db_session(db)
    if mode == "deliver":
        order, error = _create_order(
            steam_id, "kit", kit_id, amount, admin_skip_kit_limit=True,
        )
        if error:
            return {"ok": False, "error": error}
        assert order is not None
        result = _process_order_delivery(order.order_id)
        _audit_event(
            "admin_player_kit_deliver",
            actor_type="admin",
            actor_steam_id=admin_sid,
            target_steam_id=steam_id,
            order_id=order.order_id,
            item_type="kit",
            item_id=order.item_id,
            amount=amount,
            message=reason or f"Entrega admin kit {order.item_id}",
            delivery_ok=bool(result.get("ok")),
        )
        result["order_id"] = order.order_id
        return result
    return {"ok": False, "error": f"Modo inválido: {mode}"}


def _admin_player_catalog_deliver(
    steam_id: str,
    *,
    category: str,
    item_id: str,
    amount: int = 1,
    reason: str = "",
) -> dict[str, Any]:
    """Enfileira entrega admin de qualquer SKU resgatável (itens, dinos, dinos200, kits)."""
    steam_id = str(steam_id or "").strip()
    item_id = str(item_id or "").strip()
    amount = max(1, int(amount or 1))
    category = str(category or "").strip().lower()
    reason = str(reason or "").strip()
    if not _is_valid_steamid64(steam_id):
        return {"ok": False, "error": "SteamID64 inválido"}
    if not item_id:
        return {"ok": False, "error": "item_id obrigatório"}

    if category in ("kit", "kits"):
        return _admin_player_kit(
            steam_id, mode="deliver", kit_id=item_id, amount=amount, reason=reason,
        )

    cat_aliases = {
        "item": "items",
        "dino": "dinos",
        "dinos_200": "dinos200",
        "dino200": "dinos200",
    }
    category = cat_aliases.get(category, category)
    if category == "dinos200":
        category = "dinos"  # alias legado: categoria Dinos 200 foi unificada em Dinos
    if category not in ("items", "dinos"):
        return {"ok": False, "error": f"Categoria inválida: {category}"}

    entry = _catalog_entry("shop", item_id)
    if not entry:
        return {"ok": False, "error": f"SKU «{item_id}» não encontrado no catálogo"}

    typ = str(entry.get("Type") or "item").lower()
    if category == "dinos":
        # Categoria única «Dinos»: qualquer nível válido do catálogo (sem trava L1/L200).
        if typ != "dino":
            return {"ok": False, "error": f"«{item_id}» não é um dino do catálogo"}
    else:
        if typ == "dino":
            return {"ok": False, "error": "Use a categoria Dinos"}
        if _is_catalog_license_item(entry, item_id):
            return {
                "ok": False,
                "error": "Use o bloco Licença para conceder/revogar licenças",
            }

    admin_sid = str(_steam_id_from_session() or "")
    resolved = _resolve_catalog_item_id("shop", item_id)
    order, error = _create_order(
        steam_id, "shop", resolved, amount, admin_skip_kit_limit=True,
    )
    if error:
        return {"ok": False, "error": error}
    assert order is not None
    result = _process_order_delivery(order.order_id)
    audit_type = (
        "admin_player_dino_deliver" if typ == "dino" else "admin_player_item_deliver"
    )
    _audit_event(
        audit_type,
        actor_type="admin",
        actor_steam_id=admin_sid,
        target_steam_id=steam_id,
        order_id=order.order_id,
        item_type="shop",
        item_id=order.item_id,
        amount=amount,
        message=reason or f"Entrega admin {category} {order.item_id}",
        delivery_ok=bool(result.get("ok")),
        category=category,
    )
    result["order_id"] = order.order_id
    result["category"] = category
    result["item_id"] = order.item_id
    return result


_ADMIN_STEAMIDS_CACHE: dict[str, Any] = {
    "ids": None,
    "expires": 0.0,
    "db_skip_until": 0.0,
}
_ADMIN_STEAMIDS_CACHE_TTL = 30.0
_ADMIN_STEAMIDS_DB_BACKOFF = 60.0
_ADMIN_STEAMIDS_MERGE_LOCK = threading.Lock()


def _load_admin_steamids_from_file() -> set[str]:
    if not _ADMIN_FILE.exists():
        return set()
    try:
        data = json.loads(_ADMIN_FILE.read_text(encoding="utf-8"))
    except Exception:
        return set()

    values = data if isinstance(data, list) else data.get("steam_ids", []) if isinstance(data, dict) else []
    return {str(v).strip() for v in values if isinstance(v, (str, int)) and _is_valid_steamid64(str(v))}


def _merge_admin_steamids_from_db(ids: set[str], *, timeout: float) -> set[str]:
    """Mescla admins do MySQL com timeout — nunca bloqueia a thread HTTP por mais que timeout."""
    if not _db_ready() or _SessionLocal is None:
        return ids
    now = time.monotonic()
    if now < float(_ADMIN_STEAMIDS_CACHE.get("db_skip_until") or 0):
        return ids

    merged = set(ids)
    done = threading.Event()
    err: list[Exception | None] = [None]

    def _worker() -> None:
        db = _SessionLocal()
        try:
            rows = db.query(ShopAdmin).all()
            for row in rows:
                sid = str(getattr(row, "steam_id", "") or "").strip()
                if _is_valid_steamid64(sid):
                    merged.add(sid)
        except Exception as exc:
            err[0] = exc
        finally:
            _release_db_session(db)
            done.set()

    threading.Thread(target=_worker, name="arkshop-admin-db", daemon=True).start()
    if not done.wait(timeout):
        _ADMIN_STEAMIDS_CACHE["db_skip_until"] = now + _ADMIN_STEAMIDS_DB_BACKOFF
        log.warning(
            "ShopAdmin timeout (%ss) — usando admins do arquivo por %ss",
            timeout,
            int(_ADMIN_STEAMIDS_DB_BACKOFF),
        )
        return ids
    if err[0] is not None:
        _ADMIN_STEAMIDS_CACHE["db_skip_until"] = now + _ADMIN_STEAMIDS_DB_BACKOFF
        log.warning(
            "ShopAdmin indisponível — usando admins do arquivo por %ss",
            int(_ADMIN_STEAMIDS_DB_BACKOFF),
        )
        return ids
    return merged


def _admin_steamids_file_cache_key() -> str:
    try:
        path = _ADMIN_FILE.resolve()
        if path.is_file():
            return f"{path}:{path.stat().st_mtime_ns}"
    except OSError:
        pass
    return str(_ADMIN_FILE)


def _load_admin_steamids(*, db_timeout: float = _ADMIN_DB_QUERY_TIMEOUT) -> set[str]:
    """Lista admins — arquivo primeiro; DB opcional com cache, backoff e timeout."""
    now = time.monotonic()
    cached = _ADMIN_STEAMIDS_CACHE.get("ids")
    file_key = _admin_steamids_file_cache_key()
    if (
        isinstance(cached, set)
        and now < float(_ADMIN_STEAMIDS_CACHE.get("expires") or 0)
        and _ADMIN_STEAMIDS_CACHE.get("file_key") == file_key
    ):
        return cached

    # Single-flight: evita stampede de threads MySQL quando o cache expira sob carga.
    with _ADMIN_STEAMIDS_MERGE_LOCK:
        now = time.monotonic()
        cached = _ADMIN_STEAMIDS_CACHE.get("ids")
        file_key = _admin_steamids_file_cache_key()
        if (
            isinstance(cached, set)
            and now < float(_ADMIN_STEAMIDS_CACHE.get("expires") or 0)
            and _ADMIN_STEAMIDS_CACHE.get("file_key") == file_key
        ):
            return cached

        ids = _load_admin_steamids_from_file()
        if _db_ready():
            ids = _merge_admin_steamids_from_db(ids, timeout=db_timeout)

        _ADMIN_STEAMIDS_CACHE["ids"] = ids
        _ADMIN_STEAMIDS_CACHE["file_key"] = file_key
        _ADMIN_STEAMIDS_CACHE["expires"] = now + _ADMIN_STEAMIDS_CACHE_TTL
        return ids


def _is_admin_steamid(steam_id: str) -> bool:
    return steam_id in _load_admin_steamids()


_SUPPORT_STEAMIDS_CACHE: dict[str, Any] = {
    "ids": None,
    "expires": 0.0,
    "db_skip_until": 0.0,
}
_SUPPORT_STEAMIDS_CACHE_TTL = 30.0
_SUPPORT_STEAMIDS_DB_BACKOFF = 60.0
_SUPPORT_STEAMIDS_MERGE_LOCK = threading.Lock()


def _load_support_steamids_from_file() -> set[str]:
    if not _SUPPORT_FILE.exists():
        return set()
    try:
        data = json.loads(_SUPPORT_FILE.read_text(encoding="utf-8"))
    except Exception:
        return set()

    values = data if isinstance(data, list) else data.get("steam_ids", []) if isinstance(data, dict) else []
    return {str(v).strip() for v in values if isinstance(v, (str, int)) and _is_valid_steamid64(str(v))}


def _merge_support_steamids_from_db(ids: set[str], *, timeout: float) -> set[str]:
    if not _db_ready() or _SessionLocal is None:
        return ids
    now = time.monotonic()
    if now < float(_SUPPORT_STEAMIDS_CACHE.get("db_skip_until") or 0):
        return ids

    merged = set(ids)
    done = threading.Event()
    err: list[Exception | None] = [None]

    def _worker() -> None:
        db = _SessionLocal()
        try:
            rows = db.query(ShopSupport).all()
            for row in rows:
                sid = str(getattr(row, "steam_id", "") or "").strip()
                if _is_valid_steamid64(sid):
                    merged.add(sid)
        except Exception as exc:
            err[0] = exc
        finally:
            _release_db_session(db)
            done.set()

    threading.Thread(target=_worker, name="arkshop-support-db", daemon=True).start()
    if not done.wait(timeout):
        _SUPPORT_STEAMIDS_CACHE["db_skip_until"] = now + _SUPPORT_STEAMIDS_DB_BACKOFF
        log.warning(
            "ShopSupport timeout (%ss) — usando suporte do arquivo por %ss",
            timeout,
            int(_SUPPORT_STEAMIDS_DB_BACKOFF),
        )
        return ids
    if err[0] is not None:
        _SUPPORT_STEAMIDS_CACHE["db_skip_until"] = now + _SUPPORT_STEAMIDS_DB_BACKOFF
        log.warning(
            "ShopSupport indisponível — usando suporte do arquivo por %ss",
            int(_SUPPORT_STEAMIDS_DB_BACKOFF),
        )
        return ids
    return merged


def _load_support_steamids(*, db_timeout: float = _ADMIN_DB_QUERY_TIMEOUT) -> set[str]:
    now = time.monotonic()
    cached = _SUPPORT_STEAMIDS_CACHE.get("ids")
    if isinstance(cached, set) and now < float(_SUPPORT_STEAMIDS_CACHE.get("expires") or 0):
        return cached

    with _SUPPORT_STEAMIDS_MERGE_LOCK:
        now = time.monotonic()
        cached = _SUPPORT_STEAMIDS_CACHE.get("ids")
        if isinstance(cached, set) and now < float(_SUPPORT_STEAMIDS_CACHE.get("expires") or 0):
            return cached

        ids = _load_support_steamids_from_file()
        if _db_ready():
            ids = _merge_support_steamids_from_db(ids, timeout=db_timeout)

        _SUPPORT_STEAMIDS_CACHE["ids"] = ids
        _SUPPORT_STEAMIDS_CACHE["expires"] = now + _SUPPORT_STEAMIDS_CACHE_TTL
        return ids


def _invalidate_support_steamids_cache() -> None:
    _SUPPORT_STEAMIDS_CACHE["ids"] = None
    _SUPPORT_STEAMIDS_CACHE["expires"] = 0.0


def _is_support_steamid(steam_id: str) -> bool:
    if _is_admin_steamid(steam_id):
        return False
    return steam_id in _load_support_steamids()


def _can_manage_tickets(steam_id: str) -> bool:
    return _is_admin_steamid(steam_id) or steam_id in _load_support_steamids()


def _get_player_points(steam_id: str, db: Any | None = None) -> int | None:
    """Returns points balance from the shared MySQL players table, or None if unavailable."""
    if not _db_ready():
        return None
    owns_session = db is None
    if owns_session:
        db = _SessionLocal()
    try:
        row = db.execute(
            text("SELECT points FROM players WHERE steam_id = :sid"),
            {"sid": steam_id},
        ).fetchone()
        return int(row[0]) if row else 0
    except Exception as exc:
        _log_error("get_player_points", steam_id=steam_id, error=str(exc))
        return None
    finally:
        if owns_session:
            _release_db_session(db)


def _add_player_points(steam_id: str, amount: int) -> int | None:
    """Credita pontos ao jogador. Retorna novo saldo ou None."""
    if not _db_ready() or amount <= 0:
        return None
    db = _SessionLocal()
    try:
        new_balance = _add_player_points_tx(db, steam_id, amount)
        db.commit()
        return new_balance
    except Exception as exc:
        db.rollback()
        _log_error("add_player_points", steam_id=steam_id, amount=amount, error=str(exc))
        return None
    finally:
        _release_db_session(db)


def _db_engine_url(db: Any | None = None) -> str:
    if db is not None:
        try:
            bind = db.get_bind()
            if bind is not None:
                return str(bind.url).lower()
        except Exception:
            pass
        legacy = getattr(db, "bind", None)
        if legacy is not None:
            return str(legacy.url).lower()
    return str(_ACTIVE_DATABASE_URL or "").lower()


def _is_mysql_engine(db: Any | None = None) -> bool:
    return "mysql" in _db_engine_url(db)


def _player_points_tx(db: Any, steam_id: str) -> int:
    row = db.execute(
        text("SELECT points FROM players WHERE steam_id = :sid"),
        {"sid": str(steam_id)},
    ).fetchone()
    return int(row[0]) if row else 0


def _add_player_points_tx(db: Any, steam_id: str, amount: int) -> int:
    """Credita pontos na sessão atual (sem commit)."""
    if amount <= 0:
        raise ValueError("amount must be positive")
    if _is_mysql_engine(db):
        db.execute(
            text(
                "INSERT INTO players (steam_id, points, kits) VALUES (:sid, :pts, '{}') "
                "ON DUPLICATE KEY UPDATE points = points + :pts"
            ),
            {"sid": steam_id, "pts": amount},
        )
    else:
        db.execute(
            text(
                "INSERT INTO players (steam_id, points, kits) VALUES (:sid, :pts, '{}') "
                "ON CONFLICT(steam_id) DO UPDATE SET points = points + :pts"
            ),
            {"sid": steam_id, "pts": amount},
        )
    db.flush()
    row = db.execute(
        text("SELECT points FROM players WHERE steam_id = :sid"),
        {"sid": steam_id},
    ).fetchone()
    if not row:
        raise RuntimeError("player row missing after credit")
    return int(row[0])


def _set_player_points_tx(db: Any, steam_id: str, amount: int) -> int:
    """Define saldo absoluto na sessão atual (sem commit)."""
    amount = max(0, int(amount))
    if _is_mysql_engine(db):
        db.execute(
            text(
                "INSERT INTO players (steam_id, points) VALUES (:sid, :pts) "
                "ON DUPLICATE KEY UPDATE points = :pts"
            ),
            {"sid": steam_id, "pts": amount},
        )
    else:
        db.execute(
            text(
                "INSERT INTO players (steam_id, points) VALUES (:sid, :pts) "
                "ON CONFLICT(steam_id) DO UPDATE SET points = :pts"
            ),
            {"sid": steam_id, "pts": amount},
        )
    row = db.execute(
        text("SELECT points FROM players WHERE steam_id = :sid"),
        {"sid": steam_id},
    ).fetchone()
    if not row:
        raise RuntimeError("player row missing after set")
    return int(row[0])


def _admin_points_action(action: str, steam_id: str, amount: int = 0) -> dict[str, Any]:
    """Consulta, credita ou define pontos diretamente no banco central."""
    steam_id = str(steam_id or "").strip()
    if not steam_id:
        return {"ok": False, "error": "SteamID64 é obrigatório"}
    if not _db_ready():
        return {"ok": False, "error": "Banco não configurado. Configure as credenciais em Configurações → DB."}

    db = _SessionLocal()
    try:
        before_balance = _get_player_points(steam_id) or 0
        if action == "get":
            return {
                "ok": True,
                "steam_id": steam_id,
                "points": before_balance,
                "response": f"Saldo: {before_balance:,}".replace(",", "."),
            }
        if action == "add":
            if amount <= 0:
                return {"ok": False, "error": "Quantidade deve ser maior que zero"}
            new_balance = _add_player_points_tx(db, steam_id, amount)
            db.commit()
            try:
                from amber_ledger import record_admin_adjust

                record_admin_adjust(
                    db,
                    steam_id=steam_id,
                    delta=amount,
                    event_type="admin_points_add",
                    idempotency_key=f"admin:api:add:{steam_id}:{int(_now().timestamp() * 1000000)}",
                    commit=True,
                )
            except Exception as amber_exc:
                log.warning("Ambarômetro admin points add hook: %s", amber_exc)
            _audit_event(
                "admin_points_add",
                actor_type="admin",
                actor_steam_id=str(_steam_id_from_session() or ""),
                target_steam_id=steam_id,
                amount=amount,
                message=f"Saldo após crédito: {new_balance}",
            )
            return {
                "ok": True,
                "steam_id": steam_id,
                "points": new_balance,
                "response": f"+{amount:,} → saldo {new_balance:,}".replace(",", "."),
            }
        if action == "set":
            if amount < 0:
                return {"ok": False, "error": "Saldo não pode ser negativo"}
            new_balance = _set_player_points_tx(db, steam_id, amount)
            db.commit()
            delta = new_balance - before_balance
            if delta != 0:
                try:
                    from amber_ledger import record_admin_adjust

                    record_admin_adjust(
                        db,
                        steam_id=steam_id,
                        delta=delta,
                        event_type="admin_points_set",
                        idempotency_key=f"admin:api:set:{steam_id}:{int(_now().timestamp() * 1000000)}",
                        commit=True,
                    )
                except Exception as amber_exc:
                    log.warning("Ambarômetro admin points set hook: %s", amber_exc)
            _audit_event(
                "admin_points_set",
                actor_type="admin",
                actor_steam_id=str(_steam_id_from_session() or ""),
                target_steam_id=steam_id,
                amount=new_balance,
                message=f"Saldo definido: {new_balance}",
            )
            return {
                "ok": True,
                "steam_id": steam_id,
                "points": new_balance,
                "response": f"Saldo definido: {new_balance:,}".replace(",", "."),
            }
        return {"ok": False, "error": f"Ação inválida: {action}"}
    except Exception as exc:
        db.rollback()
        _log_error("admin_points", action=action, steam_id=steam_id, amount=amount, error=str(exc))
        return {"ok": False, "error": str(exc)}
    finally:
        _release_db_session(db)


_CONFIG_CACHE: dict[str, Any] = {"path": "", "mtime": 0.0, "data": {}}
_RESOLVED_CATALOG_CACHE: dict[str, Any] = {
    "preferred": "",
    "preferred_mtime": 0.0,
    "resolved_path": "",
    "data": {},
    "note": None,
}
_HEAL_RICHEST_CACHE: dict[str, Any] = {"expires": 0.0, "path": ""}
_TIMED_POINTS_AMOUNTS_CACHE: dict[str, Any] = {"fingerprint": "", "amounts": None}

# Home pública: payload partilhado (sem PII) — evita 50s+ sob fila Waitress.
# CRÍTICO: build NUNCA dentro do lock (antes empilhava todas as threads Waitress).
_PUBLIC_HOME_CACHE_TTL_SEC = float(os.environ.get("ARKSHOP_HOME_CACHE_TTL_SEC", "45") or 45)
_PUBLIC_HOME_STALE_MAX_SEC = float(os.environ.get("ARKSHOP_HOME_STALE_MAX_SEC", "300") or 300)
_PUBLIC_HOME_CACHE_LOCK = threading.Lock()
_PUBLIC_HOME_BUILD_SLOTS = threading.BoundedSemaphore(1)
_PUBLIC_HOME_READY = threading.Event()
_PUBLIC_HOME_CACHE: dict[str, Any] = {
    "expires": 0.0,
    "fingerprint": "",
    "payload": None,
    "built_ms": 0,
    "built_at": 0.0,
}

# Catálogo público (/api/catalog + parte partilhada do bootstrap) — enrich O(n) caro.
# Fase 4: TTL default 15s (faixa 5–15); override via ARKSHOP_CATALOG_CACHE_TTL_SEC.
_PUBLIC_CATALOG_CACHE_TTL_SEC = float(
    os.environ.get("ARKSHOP_CATALOG_CACHE_TTL_SEC", "15") or 15
)
_PUBLIC_CATALOG_STALE_MAX_SEC = float(
    os.environ.get("ARKSHOP_CATALOG_STALE_MAX_SEC", "180") or 180
)
_PUBLIC_CATALOG_CACHE_LOCK = threading.Lock()
_PUBLIC_CATALOG_BUILD_SLOTS = threading.BoundedSemaphore(1)
_PUBLIC_CATALOG_READY = threading.Event()
_PUBLIC_CATALOG_CACHE: dict[str, Any] = {
    "expires": 0.0,
    "fingerprint": "",
    "payload": None,
    "built_ms": 0,
    "built_at": 0.0,
}

# Métricas leves p/ /api/admin/metrics (observabilidade).
_PUBLIC_CACHE_METRICS_LOCK = threading.Lock()
_PUBLIC_CACHE_METRICS: dict[str, int] = {
    "home_hits": 0,
    "home_misses": 0,
    "catalog_hits": 0,
    "catalog_misses": 0,
    "etag_304": 0,
    "pending_empty_hits": 0,
    "pending_get_hits": 0,
}

_ENTITLEMENTS_CACHE_TTL_SEC = float(
    os.environ.get("ARKSHOP_ENTITLEMENTS_CACHE_TTL_SEC", "30") or 30
)
_ENTITLEMENTS_CACHE_LOCK = threading.Lock()
_ENTITLEMENTS_CACHE: dict[str, tuple[float, list[dict[str, Any]]]] = {}

# Fila de entregas (plugin): cache curto de fila vazia + snapshot GET.
# Invalidar ao criar Order PENDENTE (e ao reabrir PENDENTE). Multi-worker:
# TTL baixo mitiga stale entre processos (mesmo padrão dos outros caches).
_PENDING_EMPTY_CACHE_TTL_SEC = float(
    os.environ.get("ARKSHOP_PENDING_EMPTY_CACHE_TTL_SEC", "8") or 8
)
_PENDING_GET_CACHE_TTL_SEC = float(
    os.environ.get("ARKSHOP_PENDING_GET_CACHE_TTL_SEC", "3") or 3
)
_PENDING_CACHE_LOCK = threading.Lock()
# steam_id -> expires_mono (fila vazia confirmada)
_PENDING_EMPTY_CACHE: dict[str, float] = {}
# steam_id -> (expires_mono, items) — só GET; claim nunca usa snapshot
_PENDING_GET_CACHE: dict[str, tuple[float, list[dict[str, Any]]]] = {}
_PENDING_BATCH_MAX_STEAM_IDS = 64


def _record_public_cache_metric(key: str, *, delta: int = 1) -> None:
    with _PUBLIC_CACHE_METRICS_LOCK:
        _PUBLIC_CACHE_METRICS[key] = int(_PUBLIC_CACHE_METRICS.get(key, 0)) + delta


def _invalidate_entitlements_cache(steam_id: str | None = None) -> None:
    with _ENTITLEMENTS_CACHE_LOCK:
        if steam_id:
            _ENTITLEMENTS_CACHE.pop(str(steam_id), None)
        else:
            _ENTITLEMENTS_CACHE.clear()


def _invalidate_pending_delivery_cache(steam_id: str | None = None) -> None:
    """Invalida cache de fila vazia / GET pending (criar ou reabrir PENDENTE)."""
    with _PENDING_CACHE_LOCK:
        if steam_id:
            sid = str(steam_id)
            _PENDING_EMPTY_CACHE.pop(sid, None)
            _PENDING_GET_CACHE.pop(sid, None)
        else:
            _PENDING_EMPTY_CACHE.clear()
            _PENDING_GET_CACHE.clear()


def _pending_empty_cache_hit(steam_id: str) -> bool:
    if _PENDING_EMPTY_CACHE_TTL_SEC <= 0:
        return False
    sid = str(steam_id)
    now = time.monotonic()
    with _PENDING_CACHE_LOCK:
        exp = _PENDING_EMPTY_CACHE.get(sid)
        if exp is None:
            return False
        if exp <= now:
            _PENDING_EMPTY_CACHE.pop(sid, None)
            return False
        return True


def _mark_pending_empty_cached(steam_id: str) -> None:
    if _PENDING_EMPTY_CACHE_TTL_SEC <= 0:
        return
    sid = str(steam_id)
    exp = time.monotonic() + _PENDING_EMPTY_CACHE_TTL_SEC
    with _PENDING_CACHE_LOCK:
        _PENDING_EMPTY_CACHE[sid] = exp
        _PENDING_GET_CACHE.pop(sid, None)


def _pending_get_cache_get(steam_id: str) -> list[dict[str, Any]] | None:
    if _PENDING_GET_CACHE_TTL_SEC <= 0:
        return None
    sid = str(steam_id)
    now = time.monotonic()
    with _PENDING_CACHE_LOCK:
        entry = _PENDING_GET_CACHE.get(sid)
        if not entry:
            return None
        exp, items = entry
        if exp <= now:
            _PENDING_GET_CACHE.pop(sid, None)
            return None
        return [dict(x) for x in items]


def _pending_get_cache_set(steam_id: str, items: list[dict[str, Any]]) -> None:
    if _PENDING_GET_CACHE_TTL_SEC <= 0 or not items:
        return
    sid = str(steam_id)
    exp = time.monotonic() + _PENDING_GET_CACHE_TTL_SEC
    with _PENDING_CACHE_LOCK:
        _PENDING_GET_CACHE[sid] = (exp, [dict(x) for x in items])
        _PENDING_EMPTY_CACHE.pop(sid, None)


def _order_to_pending_item(order: Any) -> dict[str, Any]:
    item_type = str(getattr(order, "item_type", None) or "shop")
    item_id = str(getattr(order, "item_id", None) or "")
    return {
        "order_id": getattr(order, "order_id", None),
        "item_id": _resolve_catalog_item_id(item_type, item_id),
        "catalog_item_id": getattr(order, "item_id", None),
        "amount": getattr(order, "amount", 1),
        "item_type": item_type,
        "skip_kit_limit": str(
            getattr(order, "original_order_id", None) or ""
        ).startswith("__admin_skip_kit_limit__"),
    }


def _public_payload_etag(payload: dict[str, Any], fingerprint: str) -> str:
    basis = json.dumps(payload, sort_keys=True, default=str) + "|" + str(fingerprint)
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()[:16]


def _respond_public_cached_json(
    payload: dict[str, Any],
    *,
    fingerprint: str,
    cache_control: str,
    cache_header: str,
    cache_status: str,
) -> Any:
    etag = _public_payload_etag(payload, fingerprint)
    inm = (request.headers.get("If-None-Match") or "").strip().strip('"')
    if inm and inm == etag:
        _record_public_cache_metric("etag_304")
        resp = make_response("", 304)
        resp.headers["ETag"] = f'"{etag}"'
        resp.headers["Cache-Control"] = cache_control
        resp.headers[cache_header] = cache_status
        return resp
    resp = jsonify(payload)
    resp.headers["ETag"] = f'"{etag}"'
    resp.headers["Cache-Control"] = cache_control
    resp.headers[cache_header] = cache_status
    return resp


def _invalidate_public_home_cache() -> None:
    with _PUBLIC_HOME_CACHE_LOCK:
        _PUBLIC_HOME_CACHE.update({
            "expires": 0.0,
            "fingerprint": "",
            "payload": None,
            "built_ms": 0,
            "built_at": 0.0,
        })
    _PUBLIC_HOME_READY.clear()


def _invalidate_public_catalog_cache() -> None:
    with _PUBLIC_CATALOG_CACHE_LOCK:
        _PUBLIC_CATALOG_CACHE.update({
            "expires": 0.0,
            "fingerprint": "",
            "payload": None,
            "built_ms": 0,
            "built_at": 0.0,
        })
    _PUBLIC_CATALOG_READY.clear()


def _invalidate_shop_config_cache() -> None:
    _CONFIG_CACHE.update({"path": "", "mtime": 0.0, "mtime_ns": 0, "size": 0, "data": {}})
    _RESOLVED_CATALOG_CACHE.update({
        "preferred": "",
        "preferred_mtime": 0.0,
        "preferred_mtime_ns": None,
        "preferred_size": None,
        "resolved_path": "",
        "data": {},
        "note": None,
    })
    _HEAL_RICHEST_CACHE.update({"expires": 0.0, "path": ""})
    _RICHEST_LICENSE_CONFIG_CACHE.update({"fingerprint": "", "data": None})
    _LICENSE_OPTIONS_CACHE.update({"fingerprint": "", "items": None})
    _KIT_OPTIONS_CACHE.update({"fingerprint": "", "items": None})
    _SHOP_DELIVER_OPTIONS_CACHE.update({"fingerprint": "", "data": None})
    _TIMED_POINTS_AMOUNTS_CACHE.update({"fingerprint": "", "amounts": None})
    _invalidate_public_home_cache()
    _invalidate_public_catalog_cache()
    # Fase 4 — caches curtos (produtos / config sistema)
    _ttl_cache.products.invalidate()
    _ttl_cache.system_config.invalidate()


def _catalog_file_token(path: Path) -> tuple[int, int]:
    """mtime_ns e tamanho do catalog.json. Os dois invalidam o cache."""
    try:
        if path.is_file():
            st = path.stat()
            return int(st.st_mtime_ns), int(st.st_size)
    except OSError:
        pass
    return 0, 0


def _configured_catalog_fingerprint_part() -> str:
    """Path configurado + mtime + tamanho, lidos do disco (não do cache em memória)."""
    try:
        s = _load_settings()
        path = Path(str(s.get("config_path") or _DEFAULT_CONFIG_PATH))
    except Exception:
        path = Path(str(_DEFAULT_CONFIG_PATH))
    mtime_ns, size = _catalog_file_token(path)
    return f"{path}|{mtime_ns}|{size}"


def _cache_shop_config_file(path: Path, data: dict[str, Any]) -> None:
    try:
        path_key = str(path.resolve())
        if path.is_file():
            st = path.stat()
            mtime = st.st_mtime
            mtime_ns = int(st.st_mtime_ns)
            size = int(st.st_size)
        else:
            mtime, mtime_ns, size = 0.0, 0, 0
    except OSError:
        path_key = str(path)
        mtime, mtime_ns, size = 0.0, 0, 0
    _CONFIG_CACHE.update({
        "path": path_key,
        "mtime": mtime,
        "mtime_ns": mtime_ns,
        "size": size,
        "data": data,
    })


def _remember_resolved_catalog(
    preferred_key: str,
    token: tuple[int, int],
    resolved: Path,
    data: dict[str, Any],
    note: str | None,
) -> None:
    mtime_ns, size = token
    _cache_shop_config_file(resolved, data)
    _RESOLVED_CATALOG_CACHE.update({
        "preferred": preferred_key,
        "preferred_mtime": (mtime_ns / 1_000_000_000) if mtime_ns else 0.0,
        "preferred_mtime_ns": mtime_ns,
        "preferred_size": size,
        "resolved_path": str(resolved),
        "data": data,
        "note": note,
    })
    log.info(
        "Catálogo recarregado path=%s mtime=%s size=%s",
        resolved,
        mtime_ns,
        size,
    )


def _resolve_shop_catalog(
    *,
    persist_healed_path: bool = False,
    copy: bool = True,
) -> tuple[Path, dict[str, Any], str | None]:
    """Lê o catalog.json de ``config_path``.

    Cache em memória vale só enquanto mtime e tamanho não mudam. Arquivo
    configurado que existe nunca é trocado por outra cópia. `copy=False`
    devolve a referência em cache (só leitura).
    """
    s = _load_settings()
    preferred = Path(str(s.get("config_path") or _DEFAULT_CONFIG_PATH))
    pref_key = str(preferred)
    token = _catalog_file_token(preferred)
    mtime_ns, size = token

    cache = _RESOLVED_CATALOG_CACHE
    cached_resolved = Path(str(cache.get("resolved_path") or preferred))
    same_path = True
    if preferred.is_file():
        try:
            same_path = cached_resolved.resolve() == preferred.resolve()
        except OSError:
            same_path = str(cached_resolved) == pref_key
    if (
        cache.get("preferred") == pref_key
        and cache.get("preferred_mtime_ns") == mtime_ns
        and cache.get("preferred_size") == size
        and same_path
        and isinstance(cache.get("data"), dict)
    ):
        data = cache["data"]
        return cached_resolved, (dict(data) if copy else data), cache.get("note")

    note: str | None = None
    resolved = preferred
    data: dict[str, Any] = {}

    if preferred.is_file():
        data = _read_json_file(preferred)
        items_n, kits_n = _catalog_shop_counts(_normalize_config_to_web(dict(data)))
        if items_n + kits_n == 0:
            note = (
                f"config.json sem itens/kits em {preferred}. "
                "Verifique Configurações → caminho do catálogo ou restaure o mestre CustomShop."
            )
            record_event(
                "catalog_empty",
                level="warning",
                config_path=str(preferred),
                items_count=items_n,
                kits_count=kits_n,
                note=note[:200],
            )
        _remember_resolved_catalog(pref_key, token, preferred, data, note)
        return preferred, (dict(data) if copy else data), note

    record_event(
        "config_path_missing",
        level="warning",
        config_path=str(preferred),
    )
    resolved, data, note = _heal_empty_shop_config_path(preferred)
    if note and "recuperado" in note.lower():
        items_n, kits_n = _catalog_shop_counts(_normalize_config_to_web(dict(data or {})))
        record_event(
            "config_path_healed",
            level="info",
            config_path=str(resolved),
            items_count=items_n,
            kits_count=kits_n,
            note=note[:200],
        )
    elif note:
        record_event(
            "catalog_load_failure",
            level="warning",
            config_path=str(resolved),
            note=note[:200],
        )
    if persist_healed_path and note and resolved.is_file():
        resolved_key = str(resolved)
        if resolved_key != pref_key:
            try:
                s["config_path"] = resolved_key
                _save_settings(s)
                _CONFIG_CACHE.update({
                    "path": "", "mtime": 0.0, "mtime_ns": 0, "size": 0, "data": {},
                })
                _HEAL_RICHEST_CACHE.update({"expires": 0.0, "path": ""})
            except Exception as exc:
                _log_error("heal_shop_config_persist", error=str(exc))

    payload = data if isinstance(data, dict) else {}
    _remember_resolved_catalog(pref_key, token, resolved, payload, note)
    return resolved, (dict(payload) if copy and payload else payload), note


def _read_shop_config() -> dict[str, Any]:
    _, data, _ = _resolve_shop_catalog(persist_healed_path=False)
    return data


def _peek_shop_config() -> dict[str, Any]:
    """Catálogo em cache para leitura — sem shallow-copy do JSON completo."""
    _, data, _ = _resolve_shop_catalog(persist_healed_path=False, copy=False)
    return data if isinstance(data, dict) else {}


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
# Sem limite de tiers pagos distintos activos; renovar o mesmo SKU só empilha +N dias.
# keyvault (Nuvem) continua independente e fora de PAID_LICENSE_GROUPS.
LICENSE_TIMED_BONUS = {
    "Default": 25,
    "Delta": 5,
    "Gamma": 25,
    "Beta": 50,
    "Alfa": 75,
    "Omega": 90,
    "Transcendente": 105,
    "Etereo": 120,
    "Universal": 135,
    "Onipotente": 150,
    "Surreal": 165,
    "Imaterial": 180,
    "Exotico": 200,
    "Moderacao": 500,
    "STAFF": 1000,
}
# Renovação recente (−10%) até N dias após expirar; antecipada (−20%) via SKU *_renovacao.
LICENSE_RECENT_RENEWAL_DAYS = 7
LICENSE_RECENT_RENEWAL_FACTOR = 0.90
STAFF_ROLE_GROUPS = frozenset({"Moderacao", "Mod", "STAFF"})
STAFF_ROLE_LABELS: dict[str, str] = {
    "Moderacao": "MOD",
    "Mod": "MOD",
    "STAFF": "STAFF",
}


def _parse_permissions_field(entry: dict[str, Any]) -> list[str]:
    raw = entry.get("Permissions") or entry.get("RequiredPermissions") or ""
    if isinstance(raw, list):
        return [str(g).strip() for g in raw if str(g).strip()]
    if not raw:
        return []
    return [t.strip() for t in str(raw).split(",") if t.strip()]


def _license_grant_from_commands(entry: dict[str, Any]) -> dict[str, Any] | None:
    """Fallback legado: licenças Type command com Permissions.AddTimed no catálogo."""
    commands = entry.get("Commands")
    if not isinstance(commands, list):
        return None
    for raw in commands:
        if isinstance(raw, dict):
            cmd = str(raw.get("Command") or raw.get("command") or "")
        else:
            cmd = str(raw or "")
        if "Permissions.AddTimed" not in cmd and "Permissions.Add " not in cmd:
            continue
        for group in (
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
            "VIPBronze",
            "VIPPrata",
            "VIPOuro",
            "VIPDiamante",
        ):
            if group in cmd:
                hours_m = re.search(r"Permissions\.AddTimed\s+\{?SteamID\}?\s+\S+\s+(\d+)", cmd, re.I)
                days = 30
                if hours_m:
                    try:
                        days = max(1, int(hours_m.group(1)) // 24)
                    except ValueError:
                        days = 30
                return {"Group": group, "Days": days, "Redeemable": True}
    return None


def _get_license_grant(entry: dict[str, Any], item_id: str = "") -> dict[str, Any] | None:
    lic = entry.get("LicenseGrant")
    if isinstance(lic, dict) and str(lic.get("Group") or "").strip():
        return lic
    from catalog_enrich import _is_license_entry

    key = str(item_id or "").strip().lower()
    if _is_license_entry(entry, key or "item"):
        if key.startswith("licenca_"):
            suffix = key[8:]
            if suffix.endswith("_renovacao"):
                suffix = suffix[: -len("_renovacao")]
            if suffix in _LICENSE_ID_GROUP_FALLBACK:
                return {
                    "Group": _LICENSE_ID_GROUP_FALLBACK[suffix],
                    "Days": _catalog_license_days(entry, key),
                    "Redeemable": True,
                }
        cmd_grant = _license_grant_from_commands(entry)
        if cmd_grant:
            return cmd_grant
    return None


def _catalog_item_map(data: dict[str, Any]) -> dict[str, Any]:
    raw = data.get("Items") or data.get("ShopItems") or {}
    return raw if isinstance(raw, dict) else {}


_MIGRATION_ALIASES_CACHE: dict[str, Any] = {"mtime": None, "data": {}}


def _catalog_id_migration_aliases() -> dict[str, str]:
    """Aliases de IDs antigos da loja (migração L1 por blueprint)."""
    path = Path(__file__).resolve().parents[2] / "tools" / "catalog_id_migration.json"
    if not path.is_file():
        return {}
    try:
        mtime = path.stat().st_mtime
        cached = _MIGRATION_ALIASES_CACHE.get("data")
        if (
            _MIGRATION_ALIASES_CACHE.get("mtime") == mtime
            and isinstance(cached, dict)
        ):
            return cached
        data = json.loads(path.read_text(encoding="utf-8"))
        raw = data.get("aliases") or {}
        aliases = {str(k): str(v) for k, v in raw.items() if k and v}
        _MIGRATION_ALIASES_CACHE["mtime"] = mtime
        _MIGRATION_ALIASES_CACHE["data"] = aliases
        return aliases
    except (OSError, json.JSONDecodeError, TypeError):
        return {}


def _resolve_kit_id_in_catalog(kit_id: str, kits: dict[str, Any]) -> str:
    """Alias de kit no catálogo já carregado — sem reler ficheiro."""
    if kit_id in kits:
        return kit_id
    lower = kit_id.lower()
    if lower in kits:
        return lower
    return kit_id


def _resolve_catalog_item_id(item_type: str, item_id: str) -> str:
    """Resolve aliases (ex.: Gamma → licenca_gamma) para o ID canônico no config."""
    item_id = str(item_id or "").strip()
    if not item_id:
        return item_id
    migration = _catalog_id_migration_aliases()
    if item_id in migration:
        return migration[item_id]
    lower = item_id.lower()
    if lower in migration:
        return migration[lower]
    data = _read_shop_config()
    if item_type == "kit":
        kits = data.get("Kits") or {}
        if item_id in kits:
            return item_id
        lower = item_id.lower()
        if lower in kits:
            return lower
        return item_id

    items = _catalog_item_map(data)
    if item_id in items:
        return item_id
    lower = item_id.lower()
    if lower in items:
        return lower
    lic_key = f"licenca_{lower}"
    if lic_key in items:
        return lic_key
    return item_id


def _catalog_entry(item_type: str, item_id: str) -> dict[str, Any]:
    data = _read_shop_config()
    resolved = _resolve_catalog_item_id(item_type, item_id)
    if item_type == "kit":
        return (data.get("Kits") or {}).get(resolved) or {}
    return _catalog_item_map(data).get(resolved) or {}


def _player_kit_remaining(db, steam_id: str, kit_id: str, entry: dict[str, Any]) -> int:
    """Resgates restantes do kit (DefaultAmount na 1ª vez; depois players.kits)."""
    if not kit_has_limit(entry):
        return 999_999
    row = db.execute(
        text("SELECT kits FROM players WHERE steam_id = :sid"),
        {"sid": str(steam_id)},
    ).fetchone()
    stash = parse_kit_stash(row[0] if row else None)
    resolved = _resolve_catalog_item_id("kit", kit_id)
    return get_kit_remaining(stash, resolved, entry)

def _pending_kit_order_counts(
    db: Any,
    steam_id: str,
    *,
    kits_catalog: dict[str, Any] | None = None,
) -> dict[str, int]:
    """Uma query agregada: pedidos kit PENDENTE/ENTREGANDO por item_id resolvido.

    GROUP BY evita fetchall sem teto (jogadores com milhares de pedidos) e também
    corrige regressão do LIMIT/CAP — pendentes fora do cap não podem sumir do restante.
    MySQL: MAX_EXECUTION_TIME evita scan de 2+ minutos se o índice hot-path faltar.
    """
    is_mysql = _is_mysql_engine(db)
    # 2.5s — alinhado ao budget do bootstrap/kit-limits; melhor falhar rápido que
    # segurar o worker até o abort de 15s do browser.
    max_ms = max(500, int(os.environ.get("ARKSHOP_KIT_PENDING_MAX_MS", "2500") or 2500))
    hint = f"/*+ MAX_EXECUTION_TIME({max_ms}) */ " if is_mysql else ""
    try:
        rows = db.execute(
            text(
                f"SELECT {hint}item_id, COUNT(*) AS cnt FROM orders "
                "WHERE steam_id = :sid AND item_type = 'kit' "
                "AND status IN ('PENDENTE', 'ENTREGANDO') "
                "GROUP BY item_id"
            ),
            {"sid": str(steam_id)},
        ).fetchall()
    except Exception as exc:
        # Timeout / lock / tabela em falta — não derruba bootstrap.
        _log_error("pending_kit_order_counts", steam_id=str(steam_id), error=str(exc))
        try:
            db.rollback()
        except Exception:
            pass
        _hot_path_indexes_ready_or_schedule("kit_pending_counts")
        return {}
    counts: dict[str, int] = {}
    migration = _catalog_id_migration_aliases()
    kits = kits_catalog if kits_catalog is not None else (_read_shop_config().get("Kits") or {})
    for row in rows:
        raw_id = str(row[0] or "")
        oid = raw_id
        if raw_id in migration:
            oid = migration[raw_id]
        elif raw_id.lower() in migration:
            oid = migration[raw_id.lower()]
        else:
            oid = _resolve_kit_id_in_catalog(raw_id, kits)
        if not oid:
            continue
        counts[oid] = counts.get(oid, 0) + int(row[1] or 0)
    return counts


def _count_pending_kit_orders(
    db: Any,
    steam_id: str,
    kit_id: str,
    *,
    pending_counts: dict[str, int] | None = None,
) -> int:
    """Pedidos de kit ainda não entregues — reservam slot de resgate."""
    resolved = _resolve_catalog_item_id("kit", kit_id)
    if pending_counts is not None:
        return int(pending_counts.get(resolved, 0))
    return int(_pending_kit_order_counts(db, steam_id).get(resolved, 0))


def _effective_kit_remaining(
    db,
    steam_id: str,
    kit_id: str,
    entry: dict[str, Any],
) -> int:
    if not kit_has_limit(entry):
        return 999_999
    remaining = _player_kit_remaining(db, steam_id, kit_id, entry)
    pending = _count_pending_kit_orders(db, steam_id, kit_id)
    return max(0, remaining - pending)


def _load_player_kit_stash(db, steam_id: str) -> dict[str, Any]:
    row = db.execute(
        text("SELECT kits FROM players WHERE steam_id = :sid"),
        {"sid": str(steam_id)},
    ).fetchone()
    return parse_kit_stash(row[0] if row else None)


def _save_player_kit_stash(db, steam_id: str, stash: dict[str, Any]) -> None:
    kits_json = json.dumps(stash, ensure_ascii=False)
    if _is_mysql_engine(db):
        db.execute(
            text(
                "INSERT INTO players (steam_id, points, kits) VALUES (:sid, 0, :kits) "
                "ON DUPLICATE KEY UPDATE kits = :kits"
            ),
            {"sid": str(steam_id), "kits": kits_json},
        )
    else:
        db.execute(
            text(
                "INSERT INTO players (steam_id, points, kits) VALUES (:sid, 0, :kits) "
                "ON CONFLICT(steam_id) DO UPDATE SET kits = :kits"
            ),
            {"sid": str(steam_id), "kits": kits_json},
        )


def _reset_dependent_kit_limits_tx(db: Any, steam_id: str, license_group: str) -> list[str]:
    """Na renovação de licença, restaura resgates dos kits que dependem dela."""
    data = _read_shop_config()
    kits = data.get("Kits") or {}
    if not isinstance(kits, dict) or not kits:
        _log(
            "kit_limits_reset_skipped_empty_catalog",
            steam_id=str(steam_id),
            license_group=str(license_group or ""),
        )
        return []
    stash = _load_player_kit_stash(db, steam_id)
    pending_by_kit: dict[str, int] = {}
    for kit_id, entry in kits.items():
        if not isinstance(entry, dict) or not kit_has_limit(entry):
            continue
        if not kit_requires_license_group(entry, license_group):
            continue
        resolved = _resolve_catalog_item_id("kit", str(kit_id))
        pending = _count_pending_kit_orders(db, steam_id, resolved)
        if pending > 0:
            pending_by_kit[str(kit_id)] = pending
            if resolved != str(kit_id):
                pending_by_kit[resolved] = pending
    new_stash, reset_ids = reset_kit_limits_for_license(
        stash, kits, license_group, pending_by_kit=pending_by_kit,
    )
    if reset_ids:
        _save_player_kit_stash(db, steam_id, new_stash)
        _log(
            "kit_limits_reset_on_license_grant",
            steam_id=str(steam_id),
            license_group=str(license_group or ""),
            reset_ids=reset_ids,
            pending_by_kit=pending_by_kit or None,
        )
    return reset_ids


def _build_player_kit_limits(
    db,
    steam_id: str,
    *,
    kit_stash: dict[str, Any] | None = None,
    shop_config: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Lista kits com DefaultAmount > 0 e contagem usada/limite.

    Path quente: 1× SELECT players.kits + 1× GROUP BY orders (sem N+1, sem DDL).
    `shop_config` opcional — evita I/O de catálogo enquanto a sessão DB está aberta.
    """
    data = shop_config if shop_config is not None else _read_shop_config()
    kits = data.get("Kits") or {}
    stash = kit_stash if kit_stash is not None else _load_player_kit_stash(db, steam_id)
    # Uma query de pending para todos os kits — evita N×SELECT (há ~40 kits com limite).
    pending_counts = _pending_kit_order_counts(db, steam_id, kits_catalog=kits)
    out: list[dict[str, Any]] = []
    for kit_id, entry in kits.items():
        if not isinstance(entry, dict) or not kit_has_limit(entry):
            continue
        # Chave do catálogo já é canónica — resolve só aliases em pending_counts.
        resolved = str(kit_id)
        pending = int(pending_counts.get(resolved, 0))
        if pending == 0:
            alt = _resolve_kit_id_in_catalog(str(kit_id), kits)
            if alt != resolved:
                pending = int(pending_counts.get(alt, 0))
                resolved = alt
        status = kit_limit_status(
            stash,
            resolved,
            entry,
            pending_orders=pending,
        )
        out.append({
            "kit_id": resolved,
            "label": str(entry.get("Description") or entry.get("Name") or kit_id),
            **status,
        })
    return sorted(out, key=lambda row: row["kit_id"].lower())


def _admin_revoke_kit_limit(
    steam_id: str,
    kit_id: str,
    *,
    reason: str = "",
) -> dict[str, Any]:
    steam_id = str(steam_id or "").strip()
    kit_id = str(kit_id or "").strip()
    if not _is_valid_steamid64(steam_id):
        return {"ok": False, "error": "SteamID64 inválido"}
    if not kit_id:
        return {"ok": False, "error": "kit_id obrigatório"}
    entry = _catalog_entry("kit", kit_id)
    if not entry:
        return {"ok": False, "error": f"Kit «{kit_id}» não encontrado no catálogo"}
    if not kit_has_limit(entry):
        return {
            "ok": False,
            "error": "Este kit não possui limite de resgates (DefaultAmount=0).",
        }
    if not _db_ready():
        return {"ok": False, "error": "Banco não configurado"}
    resolved = _resolve_catalog_item_id("kit", kit_id)
    admin_sid = str(_steam_id_from_session() or "")
    db = _SessionLocal()
    try:
        stash = _load_player_kit_stash(db, steam_id)
        new_stash = reset_kit_limit(stash, resolved, entry)
        _save_player_kit_stash(db, steam_id, new_stash)
        db.commit()
        limit = kit_default_amount(entry)
        _audit_event(
            "admin_kit_limit_revoke",
            actor_type="admin",
            actor_steam_id=admin_sid,
            target_steam_id=steam_id,
            item_type="kit",
            item_id=resolved,
            message=reason or f"Limite de resgates resetado para {resolved} ({limit} usos)",
        )
        return {
            "ok": True,
            "kit_id": resolved,
            "limit": limit,
            "remaining": limit,
            "stash": new_stash,
            "kit_limits": _build_player_kit_limits(db, steam_id, kit_stash=new_stash),
        }
    except Exception as exc:
        db.rollback()
        return {"ok": False, "error": str(exc)}
    finally:
        _release_db_session(db)


def _catalog_price(entry: dict[str, Any], amount: int = 1) -> int:
    return max(0, int(entry.get("Price", 0) or 0)) * max(1, amount)


def _license_group_from_item_id(item_id: str) -> str:
    key = str(item_id or "").strip().lower()
    if not key.startswith("licenca_"):
        return ""
    suffix = key[8:]
    if suffix.endswith("_renovacao"):
        suffix = suffix[: -len("_renovacao")]
    return _LICENSE_ID_GROUP_FALLBACK.get(suffix, "")


def _fold_entitlement_group_key(group: str) -> str:
    """lower + sem acentos + espaços/hífens → underscore («Licença Delta» → licenca_delta)."""
    import unicodedata

    folded = unicodedata.normalize("NFKD", str(group or ""))
    folded = folded.encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[\s\-]+", "_", folded.strip().lower())


def _normalize_entitlement_group(group: str) -> str:
    """SKU `licenca_delta` / aliases → PermissionGroup canónico (`Delta`).

    `group_name` em player_entitlements deve ser o grupo Permissions/TimedPoints,
    nunca o ID de catálogo. keyvault e cargos ficam intactos. Rows legadas podem
    vir com acento/caixa («Licença_Delta») — fold antes do lookup.
    """
    g = str(group or "").strip()
    if not g:
        return ""
    if g in PAID_LICENSE_GROUPS or g in LICENSE_TIMED_BONUS or g == "keyvault":
        return g
    if _is_staff_role_group(g):
        return "Moderacao" if g in ("Mod", "MOD") else g
    from_sku = _license_group_from_item_id(g)
    if from_sku:
        return from_sku
    key = _fold_entitlement_group_key(g)
    if key.startswith("licenca_"):
        suffix = key[len("licenca_"):]
        if suffix.endswith("_renovacao"):
            suffix = suffix[: -len("_renovacao")]
        mapped = _LICENSE_ID_GROUP_FALLBACK.get(suffix)
        if mapped:
            return mapped
    mapped = _LICENSE_ID_GROUP_FALLBACK.get(key)
    if mapped:
        return mapped
    # Caixa errada do grupo canónico (ex.: «delta», «IMATERIAL»).
    for canonical in PAID_LICENSE_GROUPS:
        if key == canonical.lower():
            return canonical
    return g


def _timed_points_groups_amounts() -> dict[str, int]:
    """Amount por grupo a partir de TimedPointsReward.Groups (fonte de verdade do plugin)."""
    _read_shop_config()
    cache = _RESOLVED_CATALOG_CACHE
    fingerprint = (
        f"{cache.get('preferred', '')}:{cache.get('preferred_mtime_ns', 0)}:"
        f"{cache.get('preferred_size', 0)}"
    )
    tp_cache = _TIMED_POINTS_AMOUNTS_CACHE
    if tp_cache.get("fingerprint") == fingerprint and isinstance(tp_cache.get("amounts"), dict):
        return dict(tp_cache["amounts"])
    data = _read_shop_config()
    raw = (data.get("TimedPointsReward") or {}).get("Groups") or {}
    out: dict[str, int] = {}
    if not isinstance(raw, dict):
        tp_cache.update({"fingerprint": fingerprint, "amounts": out})
        return out
    for key, val in raw.items():
        if not isinstance(val, dict):
            continue
        try:
            out[str(key)] = int(val.get("Amount", 0) or 0)
        except (TypeError, ValueError):
            out[str(key)] = 0
    tp_cache.update({"fingerprint": fingerprint, "amounts": out})
    return out


def _timed_points_bonus_for_group(
    group: str,
    *,
    amounts: dict[str, int] | None = None,
) -> int:
    """Bónus Â/ciclo do grupo (SKU normalizado). keyvault sem TimedPoints → 0."""
    canonical = _normalize_entitlement_group(group)
    if not canonical:
        return 0
    lookup = amounts if amounts is not None else _timed_points_groups_amounts()
    if canonical in lookup:
        return max(0, int(lookup[canonical]))
    return max(0, int(LICENSE_TIMED_BONUS.get(canonical, 0) or 0))


def _repair_entitlement_sku_group_names(engine: Any) -> int:
    """Migra group_name SKU (`licenca_*`) → PermissionGroup; funde se já existir canónico."""
    if engine is None:
        return 0
    repaired = 0
    try:
        with engine.begin() as conn:
            rows = conn.execute(
                text(
                    "SELECT steam_id, group_name, expires, source, notes "
                    "FROM player_entitlements"
                )
            ).fetchall()
            for row in rows:
                steam_id = str(row[0])
                raw_group = str(row[1] or "")
                canonical = _normalize_entitlement_group(raw_group)
                if not canonical or canonical == raw_group:
                    continue
                expires, source, notes = row[2], row[3], row[4]
                existing = conn.execute(
                    text(
                        "SELECT expires, source, notes FROM player_entitlements "
                        "WHERE steam_id = :sid AND group_name = :grp"
                    ),
                    {"sid": steam_id, "grp": canonical},
                ).fetchone()
                if existing:
                    # Mantém o expires mais tarde (None = permanente vence).
                    keep_exp = existing[0]
                    sku_exp = expires
                    if keep_exp is None:
                        pass
                    elif sku_exp is None:
                        conn.execute(
                            text(
                                "UPDATE player_entitlements SET expires = NULL, "
                                "source = :src, notes = :notes "
                                "WHERE steam_id = :sid AND group_name = :grp"
                            ),
                            {
                                "sid": steam_id,
                                "grp": canonical,
                                "src": source or existing[1],
                                "notes": notes or existing[2],
                            },
                        )
                    else:
                        # Compara como string ISO / datetime — GREATEST no SQL.
                        conn.execute(
                            text(
                                "UPDATE player_entitlements SET "
                                "expires = CASE "
                                "  WHEN expires IS NULL THEN NULL "
                                "  WHEN :sku_exp IS NULL THEN NULL "
                                "  WHEN expires < :sku_exp THEN :sku_exp "
                                "  ELSE expires END, "
                                "source = COALESCE(NULLIF(:src, ''), source), "
                                "notes = COALESCE(NULLIF(:notes, ''), notes) "
                                "WHERE steam_id = :sid AND group_name = :grp"
                            ),
                            {
                                "sid": steam_id,
                                "grp": canonical,
                                "sku_exp": sku_exp,
                                "src": source or "",
                                "notes": notes or "",
                            },
                        )
                    conn.execute(
                        text(
                            "DELETE FROM player_entitlements "
                            "WHERE steam_id = :sid AND group_name = :grp"
                        ),
                        {"sid": steam_id, "grp": raw_group},
                    )
                else:
                    conn.execute(
                        text(
                            "UPDATE player_entitlements SET group_name = :canon "
                            "WHERE steam_id = :sid AND group_name = :raw"
                        ),
                        {"canon": canonical, "sid": steam_id, "raw": raw_group},
                    )
                repaired += 1
                log.info(
                    "entitlement SKU repair: %s %r → %r",
                    steam_id, raw_group, canonical,
                )
    except Exception as exc:
        log.warning("entitlement SKU group repair falhou: %s", exc)
        return 0
    if repaired:
        log.info("entitlement SKU group repair: %s row(s) normalizada(s)", repaired)
    return repaired


def _days_since_license_expiry(steam_id: str, group: str) -> int | None:
    """Dias desde o vencimento da última entitlement do grupo; None se nunca teve / ainda ativa."""
    if not group or not _db_ready():
        return None
    db = _SessionLocal()
    try:
        _ensure_entitlements_schema(db)
        row = db.execute(
            text(
                "SELECT expires FROM player_entitlements "
                "WHERE steam_id = :sid AND group_name = :grp LIMIT 1"
            ),
            {"sid": str(steam_id), "grp": group},
        ).fetchone()
        if not row:
            return None
        expires = row[0]
        if expires is None:
            return None  # permanente
        if hasattr(expires, "timestamp"):
            exp_ts = float(expires.timestamp())
        else:
            try:
                from datetime import datetime as _dt

                exp_ts = _dt.fromisoformat(str(expires).replace("Z", "+00:00")).timestamp()
            except ValueError:
                return None
        now_ts = _now().timestamp() if hasattr(_now(), "timestamp") else float(__import__("time").time())
        if exp_ts > now_ts:
            return None  # ainda ativa — use SKU *_renovacao (−20%)
        return max(0, int((now_ts - exp_ts) // 86400))
    except Exception:
        return None
    finally:
        _release_db_session(db)


def _effective_license_price(
    steam_id: str,
    entry: dict[str, Any],
    item_id: str,
    amount: int = 1,
) -> int:
    """Preço de licença com renovação recente −10% (0–7 dias após expirar).

    Renovação antecipada −20% usa IDs `licenca_*_renovacao` no catálogo (já com preço).
    """
    base = _catalog_price(entry, amount)
    key = str(item_id or "").strip().lower()
    if key.endswith("_renovacao"):
        return base
    lic = _get_license_grant(entry, item_id)
    group = ""
    if isinstance(lic, dict):
        group = str(lic.get("Group") or "").strip()
    if not group:
        group = _license_group_from_item_id(item_id)
    if group not in PAID_LICENSE_GROUPS:
        return base
    days_gone = _days_since_license_expiry(str(steam_id), group)
    if days_gone is None:
        return base
    if 0 <= days_gone <= LICENSE_RECENT_RENEWAL_DAYS:
        return max(0, int(round(base * LICENSE_RECENT_RENEWAL_FACTOR)))
    return base


def _entitlements_ddl_mysql() -> str:
    return (
        "CREATE TABLE IF NOT EXISTS player_entitlements ("
        "  id INT AUTO_INCREMENT PRIMARY KEY,"
        "  steam_id VARCHAR(20) NOT NULL,"
        "  group_name VARCHAR(32) NOT NULL,"
        "  expires DATETIME DEFAULT NULL,"
        "  source VARCHAR(64) DEFAULT NULL,"
        "  notes VARCHAR(255) DEFAULT NULL,"
        "  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,"
        "  UNIQUE KEY uq_steam_group (steam_id, group_name),"
        "  INDEX idx_steam_expires (steam_id, expires)"
        ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4"
    )


def _entitlements_ddl_sqlite() -> str:
    return (
        "CREATE TABLE IF NOT EXISTS player_entitlements ("
        "  id INTEGER PRIMARY KEY AUTOINCREMENT,"
        "  steam_id VARCHAR(20) NOT NULL,"
        "  group_name VARCHAR(32) NOT NULL,"
        "  expires DATETIME DEFAULT NULL,"
        "  source VARCHAR(64) DEFAULT NULL,"
        "  notes VARCHAR(255) DEFAULT NULL,"
        "  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,"
        "  UNIQUE (steam_id, group_name)"
        ")"
    )


def _ensure_entitlements_schema(conn: Any) -> None:
    """Cria player_entitlements uma única vez — DDL repetido bloqueava o MySQL para todos."""
    global _ENTITLEMENTS_SCHEMA_READY
    if _ENTITLEMENTS_SCHEMA_READY:
        return
    with _ENTITLEMENTS_SCHEMA_LOCK:
        if _ENTITLEMENTS_SCHEMA_READY:
            return
        ddl = _entitlements_ddl_mysql() if _is_mysql_engine(conn) else _entitlements_ddl_sqlite()
        conn.execute(text(ddl))
        if not _is_mysql_engine(conn):
            conn.commit()
        _ENTITLEMENTS_SCHEMA_READY = True


def _entitlements_query_allowed(db: Any) -> bool:
    """Hot path: flag False durante migrate async; N\u00c3O implica tabela ausente."""
    global _ENTITLEMENTS_SCHEMA_READY
    if _ENTITLEMENTS_SCHEMA_READY:
        return True
    try:
        bind = db.get_bind() if db is not None else _ENGINE
    except Exception:
        bind = _ENGINE
    if bind is None:
        return False
    if _db_table_exists(bind, "player_entitlements"):
        with _ENTITLEMENTS_SCHEMA_LOCK:
            if _db_table_exists(bind, "player_entitlements"):
                _ENTITLEMENTS_SCHEMA_READY = True
        return True
    return False


def _active_paid_license_groups_tx(db: Any, steam_id: str) -> set[str]:
    """Tiers pagos com entitlement activo (expires NULL ou futuro)."""
    _ensure_entitlements_schema(db)
    expires_clause = (
        "(expires IS NULL OR expires > NOW())"
        if _is_mysql_engine(db)
        else "(expires IS NULL OR expires > datetime('now'))"
    )
    # Inclui SKUs legado (`licenca_delta`) — normaliza para o PermissionGroup.
    rows = db.execute(
        text(
            "SELECT group_name FROM player_entitlements "
            f"WHERE steam_id = :sid AND {expires_clause}"
        ),
        {"sid": str(steam_id)},
    ).fetchall()
    out: set[str] = set()
    for r in rows:
        if not r or not r[0]:
            continue
        g = _normalize_entitlement_group(str(r[0]))
        if g in PAID_LICENSE_GROUPS:
            out.add(g)
    return out


def _can_accept_paid_license_tx(
    db: Any, steam_id: str, group: str,
) -> tuple[bool, str]:
    """Sempre aceita: tiers distintos ilimitados; mesmo tier → renovação/stack."""
    return True, ""


def _apply_entitlement_grant_tx(
    db: Any,
    steam_id: str,
    group: str,
    days: int,
    *,
    source: str = "",
    notes: str = "",
) -> list[str]:
    """Grant/stack entitlement e restaura limites de kits dependentes. Retorna kit_ids resetados."""
    _ensure_entitlements_schema(db)
    group = _normalize_entitlement_group(str(group))
    if not group:
        raise ValueError("Grupo de licença inválido ou vazio")
    ok_slot, slot_err = _can_accept_paid_license_tx(db, str(steam_id), group)
    if not ok_slot:
        raise ValueError(slot_err)
    params = {
        "sid": str(steam_id),
        "grp": group,
        "days": days,
        "src": source,
        "notes": notes,
        "src_up": source,
        "notes_up": notes,
    }
    if days <= 0:
        if _is_mysql_engine(db):
            db.execute(
                text(
                    "INSERT INTO player_entitlements (steam_id, group_name, expires, source, notes) "
                    "VALUES (:sid, :grp, NULL, :src, :notes) "
                    "ON DUPLICATE KEY UPDATE expires = NULL, source = :src_up, notes = :notes_up"
                ),
                params,
            )
        else:
            db.execute(
                text(
                    "INSERT INTO player_entitlements (steam_id, group_name, expires, source, notes) "
                    "VALUES (:sid, :grp, NULL, :src, :notes) "
                    "ON CONFLICT(steam_id, group_name) DO UPDATE SET "
                    "expires = NULL, source = excluded.source, notes = excluded.notes"
                ),
                params,
            )
    elif _is_mysql_engine(db):
        db.execute(
            text(
                "INSERT INTO player_entitlements (steam_id, group_name, expires, source, notes) "
                "VALUES (:sid, :grp, DATE_ADD(NOW(), INTERVAL :days DAY), :src, :notes) "
                "ON DUPLICATE KEY UPDATE "
                "expires = DATE_ADD(GREATEST(COALESCE(expires, NOW()), NOW()), INTERVAL :days DAY), "
                "source = :src_up, notes = :notes_up"
            ),
            params,
        )
    else:
        # SQLite: soma dias a partir do maior entre agora e expires actual (paridade MySQL).
        db.execute(
            text(
                "INSERT INTO player_entitlements (steam_id, group_name, expires, source, notes) "
                "VALUES (:sid, :grp, datetime('now', '+' || :days || ' days'), :src, :notes) "
                "ON CONFLICT(steam_id, group_name) DO UPDATE SET "
                "expires = datetime("
                "  CASE WHEN expires IS NULL OR expires < datetime('now') "
                "       THEN datetime('now') ELSE expires END,"
                "  '+' || :days || ' days'"
                "), "
                "source = excluded.source, notes = excluded.notes"
            ),
            params,
        )
    return _reset_dependent_kit_limits_tx(db, steam_id, group)


def _entitlement_rows_to_list(
    rows: list[Any],
    *,
    group_idx: int = 0,
    timed_amounts: dict[str, int] | None = None,
) -> list[dict[str, Any]]:
    """Dedup por grupo canónico (legado com SKU `licenca_*` + tier correcto)."""
    amounts = timed_amounts if timed_amounts is not None else _timed_points_groups_amounts()
    by_group: dict[str, dict[str, Any]] = {}
    for row in rows:
        grp = _normalize_entitlement_group(str(row[group_idx]))
        if not grp:
            continue
        bonus = _timed_points_bonus_for_group(grp, amounts=amounts)
        exp_raw = row[group_idx + 1]
        if exp_raw is not None and hasattr(exp_raw, "isoformat"):
            exp_iso = exp_raw.isoformat()
        elif exp_raw is not None:
            exp_iso = str(exp_raw)
        else:
            exp_iso = None
        entry = {
            "group": grp,
            "expires_at": exp_iso,
            "permanent": exp_raw is None,
            "source": row[group_idx + 2],
            "notes": row[group_idx + 3],
            "timed_points_bonus": bonus,
        }
        prev = by_group.get(grp)
        if prev is None:
            by_group[grp] = entry
            continue
        if entry["permanent"]:
            by_group[grp] = entry
        elif not prev["permanent"] and (entry["expires_at"] or "") > (
            prev["expires_at"] or ""
        ):
            by_group[grp] = entry
    return list(by_group.values())


def _get_player_entitlements(
    steam_id: str,
    db: Any | None = None,
    *,
    allow_ddl: bool = True,
    use_cache: bool = True,
) -> list[dict[str, Any]]:
    sid = str(steam_id)
    if use_cache and _ENTITLEMENTS_CACHE_TTL_SEC > 0:
        now_mono = time.monotonic()
        with _ENTITLEMENTS_CACHE_LOCK:
            entry = _ENTITLEMENTS_CACHE.get(sid)
            if entry and now_mono < float(entry[0]):
                return list(entry[1])
    result = _get_player_entitlements_uncached(
        sid, db=db, allow_ddl=allow_ddl,
    )
    if use_cache and _ENTITLEMENTS_CACHE_TTL_SEC > 0:
        with _ENTITLEMENTS_CACHE_LOCK:
            _ENTITLEMENTS_CACHE[sid] = (
                time.monotonic() + _ENTITLEMENTS_CACHE_TTL_SEC,
                list(result),
            )
    return result


def _get_player_entitlements_uncached(
    steam_id: str,
    db: Any | None = None,
    *,
    allow_ddl: bool = True,
) -> list[dict[str, Any]]:
    if not _db_ready():
        return []
    owns_session = db is None
    if owns_session:
        db = _SessionLocal()
    try:
        if allow_ddl:
            _ensure_entitlements_schema(db)
        elif not _entitlements_query_allowed(db):
            # Tabela ainda não existe — bootstrap/self-heal em curso.
            return []
        expires_clause = (
            "(expires IS NULL OR expires > NOW())"
            if _is_mysql_engine(db)
            else "(expires IS NULL OR expires > datetime('now'))"
        )
        rows = db.execute(
            text(
                f"SELECT group_name, expires, source, notes, created_at "
                f"FROM player_entitlements "
                f"WHERE steam_id = :sid AND {expires_clause} "
                f"ORDER BY expires IS NULL DESC, expires ASC"
            ),
            {"sid": str(steam_id)},
        ).fetchall()
        return _entitlement_rows_to_list(rows)
    except Exception as exc:
        _log_error("get_player_entitlements", steam_id=steam_id, error=str(exc))
        return []
    finally:
        if owns_session:
            _release_db_session(db)


def _get_player_entitlements_batch(
    db: Any,
    steam_ids: list[str],
    *,
    allow_ddl: bool = True,
) -> dict[str, list[dict[str, Any]]]:
    """Entitlements activos para vários SteamIDs numa única query (lista admin)."""
    out: dict[str, list[dict[str, Any]]] = {}
    norm_ids: list[str] = []
    for raw in steam_ids:
        sid = _normalize_steam_id64(raw) or str(raw or "").strip()
        if not sid:
            continue
        out.setdefault(sid, [])
        if sid not in norm_ids:
            norm_ids.append(sid)
    if not norm_ids:
        return out
    try:
        if allow_ddl:
            _ensure_entitlements_schema(db)
        elif not _entitlements_query_allowed(db):
            return out
        expires_clause = (
            "(expires IS NULL OR expires > NOW())"
            if _is_mysql_engine(db)
            else "(expires IS NULL OR expires > datetime('now'))"
        )
        params: dict[str, Any] = {}
        placeholders: list[str] = []
        for i, sid in enumerate(norm_ids):
            key = f"sid{i}"
            params[key] = sid
            placeholders.append(f":{key}")
        rows = db.execute(
            text(
                f"SELECT steam_id, group_name, expires, source, notes, created_at "
                f"FROM player_entitlements "
                f"WHERE steam_id IN ({', '.join(placeholders)}) AND {expires_clause} "
                f"ORDER BY steam_id ASC, expires IS NULL DESC, expires ASC"
            ),
            params,
        ).fetchall()
        by_sid: dict[str, list[Any]] = {sid: [] for sid in norm_ids}
        for row in rows:
            sid = _normalize_steam_id64(row[0]) or str(row[0] or "").strip()
            if sid not in by_sid:
                by_sid[sid] = []
            by_sid[sid].append(row)
        timed_amounts = _timed_points_groups_amounts()
        for sid, sid_rows in by_sid.items():
            out[sid] = _entitlement_rows_to_list(
                sid_rows, group_idx=1, timed_amounts=timed_amounts,
            )
        return out
    except Exception as exc:
        _log_error("get_player_entitlements_batch", error=str(exc), count=len(norm_ids))
        return out


def _compute_timed_points_total(groups: list[str]) -> int:
    """Soma Amount de todos os grupos activos (igual a StackRewards=true no C++).

    Default + staff/MOD + keyvault (se Amount>0) + todos os tiers pagos.
    Ex.: Alfa+Delta → 25+75+5 = 105. StackRewards=false no plugin usa só o
    maior absoluto — a UI da loja reflecte o modo stack (default de produção).
    """
    amounts = _timed_points_groups_amounts()
    default_amount = amounts.get("Default", LICENSE_TIMED_BONUS.get("Default", 25))
    total = max(0, int(default_amount or 0))
    for raw in groups:
        g = _normalize_entitlement_group(str(raw))
        if not g or g == "Default":
            continue
        total += _timed_points_bonus_for_group(g, amounts=amounts)
    return total


def _schedule_entitlements_reconcile() -> None:
    """Ao subir a Web Store, reconcilia entitlements com ark_permission em background."""
    global _ENTITLEMENTS_RECONCILE_STARTED
    done_key = _reconcile_done_env_key()
    if os.environ.get(done_key) == "1":
        return
    with _ENTITLEMENTS_RECONCILE_LOCK:
        if _ENTITLEMENTS_RECONCILE_STARTED or os.environ.get(done_key) == "1":
            return
        _ENTITLEMENTS_RECONCILE_STARTED = True

    def _worker() -> None:
        if not _db_ready():
            return
        shop_url = _ACTIVE_DATABASE_URL or _resolve_database_url()
        if not shop_url or "sqlite" in shop_url.lower():
            return
        try:
            from permission_db_sync import reconcile_entitlements_with_permission_db

            res = reconcile_entitlements_with_permission_db(shop_url)
            os.environ[done_key] = "1"
            if res.get("ok"):
                log.info(
                    "Reconciliação entitlements→ark_permission: verificados=%s irregulares=%s corrigidos=%s",
                    res.get("checked", 0),
                    res.get("irregular", 0),
                    res.get("synced", 0),
                )
            else:
                log.warning("Reconciliação entitlements falhou: %s", res.get("error"))
        except Exception as exc:
            log.warning("Reconciliação entitlements exceção: %s", exc)

    threading.Thread(
        target=_worker, daemon=True, name="entitlements-reconcile",
    ).start()


def _reconcile_all_entitlements_to_permission_db(*, dry_run: bool = False) -> dict[str, Any]:
    shop_url = _ACTIVE_DATABASE_URL or _resolve_database_url()
    if not shop_url or "sqlite" in shop_url.lower():
        return {"ok": False, "error": "Banco MySQL não configurado"}
    try:
        from permission_db_sync import reconcile_entitlements_with_permission_db

        return reconcile_entitlements_with_permission_db(shop_url, dry_run=dry_run)
    except Exception as exc:
        _log_error("reconcile_all_entitlements", error=str(exc))
        return {"ok": False, "error": str(exc)}


def _sync_player_entitlements_to_permission_db(
    steam_id: str,
    entitlements: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Espelha player_entitlements (arkland_shop) em ark_permission.players."""
    ents = entitlements if entitlements is not None else _get_player_entitlements(steam_id)
    shop_url = _ACTIVE_DATABASE_URL or _resolve_database_url()
    try:
        from permission_db_sync import sync_entitlements_to_permission_db

        res = sync_entitlements_to_permission_db(shop_url, str(steam_id), ents)
        return [{
            "server_id": "mysql",
            "label": "ark_permission (MySQL)",
            "ok": bool(res.get("ok")),
            "error": res.get("error"),
            "response": ",".join(res.get("timed_groups") or []) or "OK",
        }]
    except Exception as exc:
        _log_error("sync_entitlements_permission_db", steam_id=steam_id, error=str(exc))
        return [{
            "server_id": "mysql",
            "label": "ark_permission (MySQL)",
            "ok": False,
            "error": str(exc),
        }]


def _player_has_license(steam_id: str, group: str) -> bool:
    if group == "Default":
        return True
    for ent in _get_player_entitlements(steam_id):
        if ent["group"] == group:
            return True
    return False


def _check_entry_permissions(steam_id: str, entry: dict[str, Any]) -> tuple[bool, list[str]]:
    """Gate de licença na loja — ignora Admins/Staff (só tiers pagos / keyvault)."""
    groups = license_permission_groups(entry)
    if not groups:
        # Só staff/Default no campo, ou vazio → aberto para jogadores.
        return True, []
    mode = str(entry.get("PermissionsMode", "any")).strip().lower()
    active = [g for g in groups if _player_has_license(steam_id, g)]
    if mode == "all":
        ok = len(active) == len(groups)
    else:
        ok = len(active) > 0
    missing = [g for g in groups if g not in active]
    return ok, missing


def _order_license_group(order: Order) -> str | None:
    item_type = str(order.item_type or "shop")
    item_id = str(order.item_id or "")
    resolved_id = _resolve_catalog_item_id(item_type, item_id)
    entry = _catalog_entry(
        "kit" if item_type == "kit" else "shop",
        item_id,
    )
    lic = _get_license_grant(entry, resolved_id)
    if not lic or lic.get("Redeemable") is False:
        return None
    group = str(lic.get("Group") or "").strip()
    return group or None


def _order_license_already_fulfilled(order: Order) -> bool:
    """True só se ESTE pedido já gravou o entitlement (source=order_id).

    Ter o grupo activo por residual antigo NÃO conta — renovação deve
    sincronizar Permissions / AddTimed com o novo expires.
    """
    group = _order_license_group(order)
    if not group:
        return False
    oid = str(order.order_id or "")
    for ent in _get_player_entitlements(str(order.steam_id)):
        if ent.get("group") == group and str(ent.get("source") or "") == oid:
            return True
    return False


def _finalize_license_order_if_fulfilled(
    db,
    order: Order,
    *,
    reason: str,
    deferred_perm_syncs: list[dict[str, Any]] | None = None,
) -> bool:
    """Marca ENTREGUE quando o entitlement deste pedido já existe; re-sync Permissions."""
    if not _order_license_already_fulfilled(order):
        return False
    group = _order_license_group(order) or ""
    before = order.status
    order.status = "ENTREGUE"
    order.last_error = None
    order.updated_at = _now()
    _audit_event(
        "delivery_confirmed",
        source="web",
        actor_type="system",
        target_steam_id=str(order.steam_id),
        order_id=order.order_id,
        server_id=order.server_id,
        item_type=order.item_type,
        item_id=order.item_id,
        amount=order.amount,
        status_before=before,
        status_after="ENTREGUE",
        message=f"Licença já activa neste pedido; finalizado ({reason})",
        reason=reason,
    )
    if group:
        days_hint = 30
        entry = _catalog_entry(
            "kit" if str(order.item_type or "") == "kit" else "shop",
            str(order.item_id or ""),
        )
        if entry:
            lic = _get_license_grant(entry, str(order.item_id or ""))
            if lic:
                days_hint = int(lic.get("Days", 30) or 30)
        spec = _license_perm_sync_spec(str(order.steam_id), group, days_hint)
        if deferred_perm_syncs is not None:
            deferred_perm_syncs.append(spec)
        else:
            try:
                _sync_license_permissions_all_servers(
                    spec["steam_id"],
                    spec["group"],
                    grant=True,
                    days=spec["days"],
                    rcon_async=True,
                )
            except Exception as exc:
                _log_error(
                    "finalize_license_perm_resync",
                    order_id=order.order_id,
                    steam_id=str(order.steam_id),
                    group=group,
                    error=str(exc),
                )
    return True


def _ensure_license_entitlement_for_order(order: Order, *, reason: str = "") -> bool:
    """Garante player_entitlements para pedidos de licença (reparo pós-entrega)."""
    item_type = str(order.item_type or "shop")
    item_id = str(order.item_id or "")
    entry = _catalog_entry(
        "kit" if item_type == "kit" else "shop",
        item_id,
    )
    lic = _get_license_grant(entry, item_id)
    if not lic or lic.get("Redeemable") is False:
        return False
    group = str(lic.get("Group") or "").strip()
    if not group:
        return False
    if _player_has_license(str(order.steam_id), group):
        return True
    note = reason or f"repair:{item_id}"
    try:
        _grant_player_entitlement(
            str(order.steam_id),
            group,
            int(lic.get("Days", 30)),
            source=str(order.order_id),
            notes=note,
        )
        _log(
            "license_entitlement_repaired",
            order_id=order.order_id,
            steam_id=str(order.steam_id),
            group=group,
            item_id=item_id,
            reason=reason or "missing_after_delivery",
        )
        return True
    except Exception as exc:
        _log_error(
            "license_entitlement_repair_failed",
            order_id=order.order_id,
            steam_id=str(order.steam_id),
            group=group,
            error=str(exc),
        )
        return False


def _grant_player_entitlement(
    steam_id: str,
    group: str,
    days: int,
    *,
    source: str = "",
    notes: str = "",
    db: Any | None = None,
) -> None:
    owns_session = db is None
    if owns_session:
        db = _SessionLocal()
    try:
        _apply_entitlement_grant_tx(
            db, steam_id, group, days, source=source, notes=notes,
        )
        db.commit()
        _invalidate_entitlements_cache(str(steam_id))
    except Exception:
        db.rollback()
        raise
    finally:
        if owns_session:
            _release_db_session(db)


def _revoke_player_entitlement_by_group(
    steam_id: str,
    group: str,
    db: Any | None = None,
) -> None:
    owns_session = db is None
    if owns_session:
        db = _SessionLocal()
    try:
        _ensure_entitlements_schema(db)
        canonical = _normalize_entitlement_group(str(group))
        names = {str(group), canonical}
        if canonical in PAID_LICENSE_GROUPS:
            names.add(f"licenca_{canonical.lower()}")
        for name in names:
            if not name:
                continue
            db.execute(
                text(
                    "DELETE FROM player_entitlements "
                    "WHERE steam_id = :sid AND group_name = :grp"
                ),
                {"sid": str(steam_id), "grp": name},
            )
        db.commit()
        _invalidate_entitlements_cache(str(steam_id))
    except Exception:
        db.rollback()
        raise
    finally:
        if owns_session:
            _release_db_session(db)


def _revoke_entitlement_for_order(steam_id: str, order_id: str, db: Any | None = None) -> None:
    """Remove entitlement vinculado ao pedido. Se `db` for passado, usa a sessão atual."""
    sql = text(
        "DELETE FROM player_entitlements "
        "WHERE steam_id = :sid AND source = :oid"
    )
    params = {"sid": str(steam_id), "oid": order_id}
    if db is not None:
        db.execute(sql, params)
        return
    sess = _SessionLocal()
    try:
        sess.execute(sql, params)
        sess.commit()
    finally:
        _release_db_session(sess)


def _load_point_packages() -> list[dict[str, Any]]:
    cfg = _read_shop_config()
    packages = cfg.get("PointPackages")
    return packages if isinstance(packages, list) else []


def _normalize_point_packages(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        return []
    out: list[dict[str, Any]] = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        pkg_id = str(entry.get("id") or "").strip()
        label = str(entry.get("label") or entry.get("name") or "").strip()
        try:
            points = int(entry.get("points") or 0)
            price_brl = float(entry.get("price_brl") or 0)
        except (TypeError, ValueError):
            continue
        if not pkg_id or not label or points <= 0 or price_brl <= 0:
            continue
        pkg: dict[str, Any] = {"id": pkg_id, "label": label, "points": points, "price_brl": price_brl}
        note = str(entry.get("note") or "").strip()
        if note:
            pkg["note"] = note
        out.append(pkg)
    return out


def _persist_point_packages_to_catalog(
    packages: list[dict[str, Any]],
    settings: dict[str, Any],
) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """Grava PointPackages no catálogo mestre e destinos de sync do CustomShop."""
    master_path = _resolve_settings_catalog_path(
        str(settings.get("config_path") or _DEFAULT_CONFIG_PATH)
    )
    existing = _read_json_file(Path(master_path))
    if not existing:
        existing = _read_shop_config()
    body = dict(existing)
    body["PointPackages"] = packages
    written, errors = _write_config_all_targets(body, settings)
    _invalidate_shop_config_cache()
    if not errors:
        try:
            from src.shop_integration import push_catalog_to_webstore

            master_written = next(
                (w["path"] for w in written if "mestre" in w.get("label", "").lower()),
                master_path,
            )
            push_catalog_to_webstore(master_written)
        except Exception:
            pass
    return written, errors


def _package_label(package_id: str) -> str:
    pid = str(package_id or "").strip()
    if not pid:
        return "Doação PIX"
    for pkg in _load_point_packages():
        if str(pkg.get("id", "")).strip() == pid:
            return str(pkg.get("label") or pkg.get("name") or pid)
    return pid


DEFAULT_PAYPAL_QR_PATH = "/paypal-qr.jpeg"
DEFAULT_PAYPAL_INSTRUCTIONS = (
    "Doação livre via PayPal — escolha o valor que desejar.\n\n"
    "Após pagar, abra um ticket (categoria «Doação») informando:\n"
    "• Comprovante ou print do pagamento\n"
    "• Seu SteamID\n"
    "• Valor doado\n\n"
    "Um administrador creditará Ambares manualmente (R$ 1 = 1.000 Ambares). "
    "Doação definitiva — sem reembolso."
)
DEFAULT_BOLETO_MANUAL_INSTRUCTIONS = (
    "Doação via boleto bancário (depósito manual).\n\n"
    "Use os dados bancários / PIX da conta informada pela staff abaixo (ou no ticket).\n"
    "Após pagar o boleto ou transferência, abra um ticket (categoria «Doação») com:\n"
    "• Comprovante do pagamento\n"
    "• Seu SteamID\n"
    "• Valor doado\n\n"
    "Um administrador creditará Ambares manualmente (R$ 1 = 1.000 Ambares). "
    "Doação definitiva — sem reembolso. Compensação de boleto pode levar 1–3 dias úteis."
)


def _get_mp_access_token() -> str:
    """Token MP: settings.json (admin UI) tem prioridade sobre env (evita env vazio/stale)."""
    settings_token = str(_load_settings().get("mp_access_token", "")).strip()
    env_token = os.environ.get("MP_ACCESS_TOKEN", "").strip()
    if settings_token:
        return settings_token
    return env_token


def _get_mp_webhook_secret() -> str:
    """Secret HMAC do webhook MP — painel MP > Webhooks > Revelar assinatura."""
    settings_secret = str(_load_settings().get("mp_webhook_secret", "")).strip()
    env_secret = os.environ.get("MP_WEBHOOK_SECRET", "").strip()
    if settings_secret:
        return settings_secret
    return env_secret


def _pix_enabled() -> bool:
    return bool(_get_mp_access_token())


def _paypal_enabled() -> bool:
    return bool(_load_settings().get("paypal_enabled"))


def _paypal_qr_url() -> str:
    s = _load_settings()
    path = str(s.get("paypal_qr_path") or DEFAULT_PAYPAL_QR_PATH).strip() or DEFAULT_PAYPAL_QR_PATH
    if path.startswith("http://") or path.startswith("https://"):
        return path
    if not path.startswith("/"):
        path = f"/{path}"
    return path


def _paypal_instructions() -> str:
    raw = str(_load_settings().get("paypal_instructions") or "").strip()
    return raw or DEFAULT_PAYPAL_INSTRUCTIONS


def _boleto_mp_enabled() -> bool:
    return bool(_get_mp_access_token()) and bool(_load_settings().get("boleto_mp_enabled"))


def _boleto_manual_enabled() -> bool:
    return bool(_load_settings().get("boleto_manual_enabled"))


def _boleto_manual_instructions() -> str:
    raw = str(_load_settings().get("boleto_manual_instructions") or "").strip()
    return raw or DEFAULT_BOLETO_MANUAL_INSTRUCTIONS


def _mp_sandbox() -> bool:
    return bool(_load_settings().get("mp_sandbox"))


def _payments_enabled() -> bool:
    return _pix_enabled()


def _steam_id_from_session() -> str | None:
    value = session.get("steam_id")
    if isinstance(value, str) and _is_valid_steamid64(value):
        return value
    return None


def _shop_public_base_url() -> str:
    """URL pública HTTPS da loja — usada em callbacks Mercado Pago (não localhost)."""
    s = _load_settings()
    configured = str(s.get("public_url") or "").strip().rstrip("/")
    if configured:
        if "://" not in configured:
            configured = f"https://{configured}"
        return configured.rstrip("/")
    return DEFAULT_SHOP_PUBLIC_URL.rstrip("/")


_MP_WEBHOOK_PUBLIC_WARNED: set[str] = set()


def _mp_webhook_expected_url() -> str:
    """URL do webhook que deve estar cadastrada no painel MP (Webhooks > Pagamentos)."""
    return f"{_shop_public_base_url()}/api/payments/webhook"


def _mp_notification_url() -> str:
    """``notification_url`` explícita enviada ao MP (opcional; vazia = usa o painel MP).

    Configure em settings (``mp_notification_url``) ou env ``MP_NOTIFICATION_URL``.
    URL não pública (localhost/IP privado/http) é descartada com aviso — o MP não alcança.
    """
    explicit = str(
        _load_settings().get("mp_notification_url") or os.environ.get("MP_NOTIFICATION_URL") or ""
    ).strip()
    expected = _mp_webhook_expected_url()
    if not is_public_https_url(expected) and expected not in _MP_WEBHOOK_PUBLIC_WARNED:
        _MP_WEBHOOK_PUBLIC_WARNED.add(expected)
        log.warning(
            "URL do webhook MP (%s) não é pública/HTTPS — o Mercado Pago não conseguirá notificar. "
            "Ajuste public_url nas configurações da Web Store.", expected,
        )
    if not explicit:
        return ""
    if is_public_https_url(explicit):
        return explicit
    if explicit not in _MP_WEBHOOK_PUBLIC_WARNED:
        _MP_WEBHOOK_PUBLIC_WARNED.add(explicit)
        log.warning(
            "mp_notification_url NÃO é pública (HTTPS/host público) — ignorada: o Mercado Pago "
            "não conseguiria notificar. Corrija em settings/MP_NOTIFICATION_URL."
        )
    return ""


def _mp_webhook_diagnostics() -> dict[str, Any]:
    """Estado da integração de notificações MP (sem expor segredos)."""
    expected = _mp_webhook_expected_url()
    explicit = str(
        _load_settings().get("mp_notification_url") or os.environ.get("MP_NOTIFICATION_URL") or ""
    ).strip()
    warnings: list[str] = []
    if not is_public_https_url(expected):
        warnings.append(
            f"URL pública da loja ({expected}) não é HTTPS/pública — o Mercado Pago não conseguirá notificar."
        )
    if explicit and not is_public_https_url(explicit):
        warnings.append("mp_notification_url configurada não é pública (HTTPS) e está sendo ignorada.")
    if not _get_mp_webhook_secret():
        warnings.append("Secret do webhook não configurado: assinatura x-signature não é validada.")
    if not _get_mp_access_token():
        warnings.append("Access Token do Mercado Pago ausente: nenhum pagamento pode ser confirmado.")
    return {
        "expected_webhook_url": expected,
        "expected_webhook_url_public": is_public_https_url(expected),
        "explicit_notification_url_set": bool(explicit),
        "explicit_notification_url_public": bool(explicit) and is_public_https_url(explicit),
        "webhook_secret_set": bool(_get_mp_webhook_secret()),
        "webhook_strict_signature": _mp_webhook_strict_signature(),
        "access_token_set": bool(_get_mp_access_token()),
        "auto_reconcile_enabled": _mp_auto_reconcile_enabled(),
        "warnings": warnings,
    }


def _mp_webhook_strict_signature() -> bool:
    """Assinatura inválida não encerra a validação: o pagamento é relido do MP com o token."""
    raw = _load_settings().get("mp_webhook_strict_signature")
    if raw is None:
        raw = os.environ.get("MP_WEBHOOK_STRICT_SIGNATURE", "")
    return str(raw).strip().lower() in ("1", "true", "yes", "on")


def _mp_auto_reconcile_enabled() -> bool:
    """Varredura periódica de Dpações pendentes/abandonadas (desligada por padrão)."""
    raw = _load_settings().get("mp_auto_reconcile")
    if raw is None:
        raw = os.environ.get("MP_AUTO_RECONCILE", "")
    return str(raw).strip().lower() in ("1", "true", "yes", "on")


_MP_AUTO_RECONCILE_INTERVAL_SEC = 300.0


def _mp_auto_reconcile_tick() -> None:
    """Tick do worker: no-op se ``mp_auto_reconcile`` estiver desligado (re-lido a cada tick)."""
    if not _mp_auto_reconcile_enabled():
        return
    from payment_jobs import reconcile_pending_payments

    reconcile_pending_payments(source="auto_reconcile")


def _start_mp_auto_reconcile_worker() -> None:
    """Agenda a reconciliação periódica (idempotente por nome; cheio de no-op se desligada)."""
    try:
        from background_tasks import start_interval_worker

        start_interval_worker(
            _mp_auto_reconcile_tick,
            interval_sec=_MP_AUTO_RECONCILE_INTERVAL_SEC,
            name="mp-auto-reconcile",
        )
    except Exception as exc:
        log.warning("mp auto reconcile worker não iniciou: %s", exc)


def _build_base_url() -> str:
    """URL base para redirects (Steam login, MP). Preferência: settings > proxy > fallback público."""
    public = _shop_public_base_url()
    proto = (request.headers.get("X-Forwarded-Proto") or request.scheme or "https").split(",")[0].strip()
    host = (
        request.headers.get("X-Forwarded-Host")
        or request.headers.get("Host")
        or request.host
        or ""
    ).split(",")[0].strip()
    if host.startswith("127.0.0.1") or host.startswith("localhost"):
        return public
    if proto and host:
        return f"{proto}://{host}".rstrip("/")
    root = (request.url_root or "").rstrip("/")
    if root and "127.0.0.1" not in root and "localhost" not in root:
        return root
    return public


# Ã¢â€â‚¬Ã¢â€â‚¬ Servers registry Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬

def _load_servers(*, decrypt_secrets: bool = True) -> list[dict[str, Any]]:
    """Carrega servers.json. Home pública usa decrypt_secrets=False (sem Fernet)."""
    if not _SERVERS_FILE.exists():
        return []
    try:
        data = json.loads(_SERVERS_FILE.read_text(encoding="utf-8"))
        if isinstance(data, list):
            if decrypt_secrets:
                for item in data:
                    if (
                        isinstance(item, dict)
                        and "rcon_password" in item
                        and isinstance(item["rcon_password"], str)
                    ):
                        item["rcon_password"] = _decrypt_value(item["rcon_password"])
            return data
    except Exception:
        pass
    return []


def _save_servers(servers: list[dict[str, Any]]) -> None:
    safe_servers = []
    for s in servers:
        safe = s.copy()
        if "rcon_password" in safe:
            safe["rcon_password"] = _encrypt_value(str(safe["rcon_password"]))
        safe_servers.append(safe)
    _SERVERS_FILE.write_text(json.dumps(safe_servers, indent=2, ensure_ascii=False), encoding="utf-8")
    _ttl_cache.servers_status.invalidate()


def _get_server_settings(server_id: str) -> dict[str, Any]:
    """Returns settings for a server_id, merged over global defaults."""
    base = _load_settings()
    servers = _load_servers()
    for s in servers:
        if str(s.get("server_id", "")).strip() == server_id:
            return {**base, **s}
    return base


# Ã¢â€â‚¬Ã¢â€â‚¬ Steam OpenID Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬

def _verify_steam_openid(query_params: dict[str, str]) -> bool:
    payload = {k: v for k, v in query_params.items() if k.startswith("openid.")}
    payload["openid.mode"] = "check_authentication"
    encoded = urllib.parse.urlencode(payload).encode("utf-8")
    req = urllib.request.Request(_STEAM_OPENID_URL, data=encoded, headers={"Content-Type": "application/x-www-form-urlencoded"}, method="POST")
    with urllib.request.urlopen(req, timeout=10) as response:
        text_body = response.read().decode("utf-8", errors="replace")
    return "is_valid:true" in text_body


def _extract_steam_id_from_claimed_id(claimed_id: str) -> str | None:
    m = _STEAM_CLAIMED_ID_RE.match(claimed_id.strip())
    if not m:
        return None
    candidate = m.group(1)
    return candidate if _is_valid_steamid64(candidate) else None


def _get_steam_api_key() -> str:
    """Chave Steam Web API — settings.json (TEK/admin UI) > env STEAM_API_KEY."""
    settings_key = str(_load_settings().get("steam_api_key", "")).strip()
    if settings_key:
        return settings_key
    return (os.environ.get("STEAM_API_KEY") or "").strip()


def _steam_api_key_configured() -> bool:
    return bool(_get_steam_api_key())


_STEAM_PERSONA_BATCH_SIZE = 100
_STEAM_API_KEY_WARNED = False
_STEAM_PERSONA_ADMIN_WARNING = (
    "Nicknames Steam indisponíveis — configure a Chave Steam Web API no TEK "
    "(CustomShop → Web Store) ou em Configurações do admin web "
    "(https://steamcommunity.com/dev/apikey) e reinicie a Web Store. "
    "Verifique GET /api/health → steam_api_configured."
)
_STEAM_PERSONA_FETCH_WARNING = (
    "A Steam Web API não retornou nicknames para esta página — perfis privados, "
    "rede bloqueada ou chave inválida. Veja webstore.log."
)


def _warn_steam_api_key_missing(context: str = "") -> None:
    global _STEAM_API_KEY_WARNED
    if _steam_api_key_configured() or _STEAM_API_KEY_WARNED:
        return
    _STEAM_API_KEY_WARNED = True
    suffix = f" ({context})" if context else ""
    log.warning(
        "STEAM_API_KEY não configurada — nicknames Steam indisponíveis%s. "
        "Configure no TEK (CustomShop → Web Store) ou em https://steamcommunity.com/dev/apikey",
        suffix,
    )


def _fetch_steam_community_persona_names(
    steam_ids: list[str],
    *,
    timeout: float,
) -> dict[str, str]:
    """Fallback via perfil XML público quando a Web API rejeita a chave (403)."""
    valid = list(dict.fromkeys(
        sid for raw in steam_ids if (sid := _normalize_steam_id64(raw))
    ))[:25]
    if not valid:
        return {}

    def fetch_one(sid: str) -> tuple[str, str | None]:
        url = f"https://steamcommunity.com/profiles/{sid}/?xml=1"
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (compatible; ARKLAND-ServerManager/1.0)",
                "Accept": "application/xml,text/xml,*/*;q=0.8",
            },
            method="GET",
        )
        try:
            with urllib.request.urlopen(req, timeout=max(2.0, float(timeout))) as response:
                root = ElementTree.fromstring(response.read(256 * 1024))
            name = (root.findtext("steamID") or "").strip()
            if name and name != sid:
                return sid, name[:128]
        except Exception as exc:
            log.debug("Steam Community profile indisponível para %s: %s", sid, exc)
        return sid, None

    found: dict[str, str] = {}
    with ThreadPoolExecutor(max_workers=min(8, len(valid)), thread_name_prefix="steam-community") as pool:
        futures = [pool.submit(fetch_one, sid) for sid in valid]
        for future in as_completed(futures):
            sid, name = future.result()
            if name:
                found[sid] = name
    log.info("Steam Community fallback: nicks obtidos=%s de=%s", len(found), len(valid))
    return found


def _admin_steam_persona_meta(
    requested_ids: list[str],
    fetched: dict[str, str],
) -> dict[str, Any]:
    configured = _steam_api_key_configured()
    meta: dict[str, Any] = {"steam_api_configured": configured, "steam_persona_warning": None}
    if not requested_ids:
        return meta
    if not configured:
        meta["steam_persona_warning"] = _STEAM_PERSONA_ADMIN_WARNING
        return meta
    if not fetched:
        meta["steam_persona_warning"] = _STEAM_PERSONA_FETCH_WARNING
        return meta
    missing = [sid for sid in requested_ids if sid not in fetched]
    if missing:
        meta["steam_persona_warning"] = (
            f"Nick Steam parcial: {len(fetched)}/{len(requested_ids)} obtidos via API. "
            "Perfis privados ou indisponíveis exibem …últimos dígitos do SteamID."
        )
    return meta


def _fetch_steam_persona_names_batch(
    steam_ids: list[str],
    *,
    timeout: float = 12.0,
) -> dict[str, str]:
    """Persona Steam em lote (até 100 por request); requer STEAM_API_KEY."""
    api_key = _get_steam_api_key()
    if not api_key:
        _warn_steam_api_key_missing("GetPlayerSummaries")
        return {}
    valid: list[str] = []
    seen: set[str] = set()
    for raw in steam_ids:
        sid = _normalize_steam_id64(raw)
        if sid and sid not in seen:
            seen.add(sid)
            valid.append(sid)
    if not valid:
        return {}
    result: dict[str, str] = {}
    community_fallback_ids: list[str] = []
    req_timeout = max(2.0, float(timeout))
    for i in range(0, len(valid), _STEAM_PERSONA_BATCH_SIZE):
        chunk = valid[i:i + _STEAM_PERSONA_BATCH_SIZE]
        ids_param = ",".join(chunk)
        url = (
            "https://api.steampowered.com/ISteamUser/GetPlayerSummaries/v0002/"
            f"?key={urllib.parse.quote(api_key, safe='')}"
            f"&steamids={ids_param}"
        )
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "arkshop-web"}, method="GET")
            with urllib.request.urlopen(req, timeout=req_timeout) as response:
                data = json.loads(response.read().decode("utf-8", errors="replace"))
            response_block = data.get("response") or {}
            api_error = response_block.get("error") or data.get("error")
            if api_error:
                log.warning(
                    "Steam GetPlayerSummaries erro API (%s ids): %s",
                    len(chunk),
                    api_error,
                )
                continue
            players = response_block.get("players") or []
            for player in players:
                sid = str(player.get("steamid") or "").strip()
                name = str(player.get("personaname") or "").strip()
                if sid and name:
                    result[sid] = name[:128]
            if chunk and not players:
                log.warning(
                    "Steam GetPlayerSummaries retornou 0 jogadores (%s ids solicitados)",
                    len(chunk),
                )
        except urllib.error.HTTPError as exc:
            log.warning(
                "Steam GetPlayerSummaries batch falhou (%s ids): HTTP %s",
                len(chunk), exc.code,
            )
            if exc.code == 403:
                community_fallback_ids.extend(chunk)
        except Exception as exc:
            log.warning(
                "Steam GetPlayerSummaries batch falhou (%s ids): %s",
                len(chunk),
                exc,
            )
    if community_fallback_ids:
        result.update(_fetch_steam_community_persona_names(
            community_fallback_ids,
            timeout=req_timeout,
        ))
    return result


def _persist_steam_personas(db: Any, persona_map: dict[str, str]) -> None:
    """Grava nick Steam em store_users.steam_persona (fonte única de exibição)."""
    if not persona_map:
        return
    for sid, persona in persona_map.items():
        norm_sid = _normalize_steam_id64(sid) or sid
        row = db.get(StoreUser, norm_sid)
        if row is None:
            row = db.get(StoreUser, sid)
        if row is None:
            row = StoreUser(steam_id=norm_sid, steam_persona=persona, display_name=persona)
            db.add(row)
        else:
            row.steam_persona = persona
            row.display_name = persona
    db.commit()


def _persist_steam_personas_isolated(persona_map: dict[str, str]) -> None:
    """Persiste personas em sessão própria — evita conflito com SELECT raw do admin."""
    if not persona_map or not _db_ready():
        return
    db = _SessionLocal()
    try:
        _persist_steam_personas(db, persona_map)
    except Exception as exc:
        db.rollback()
        log.warning("persist steam personas falhou: %s", exc)
    finally:
        _release_db_session(db)


def _refresh_steam_personas(
    db: Any,
    steam_ids: list[str],
    *,
    return_status: bool = False,
    timeout: float = 12.0,
) -> dict[str, str] | tuple[dict[str, str], dict[str, Any]]:
    """Consulta Steam API e persiste — ignora cache DB (lista admin)."""
    valid_ids: list[str] = []
    seen: set[str] = set()
    for raw in steam_ids:
        sid = _normalize_steam_id64(raw)
        if sid and sid not in seen:
            seen.add(sid)
            valid_ids.append(sid)
    if not valid_ids:
        meta = _admin_steam_persona_meta([], {})
        return ({}, meta) if return_status else {}
    if not _steam_api_key_configured():
        _warn_steam_api_key_missing("refresh_steam_personas")
        meta = _admin_steam_persona_meta(valid_ids, {})
        return ({}, meta) if return_status else {}
    fetched = _fetch_steam_persona_names_batch(valid_ids, timeout=timeout)
    meta = _admin_steam_persona_meta(valid_ids, fetched)
    if fetched:
        _persist_steam_personas_isolated(fetched)
    return (fetched, meta) if return_status else fetched


def _refresh_steam_persona(steam_id: str, *, db: Any | None = None) -> str | None:
    """Atualiza steam_persona de um jogador via Steam API (login).

    Timeout curto (5s): Steam fora do ar não pode segurar o callback de login;
    em falha cai no nick em cache do DB. I/O Steam NUNCA com sessão web aberta.
    """
    norm_sid = _normalize_steam_id64(steam_id)
    if not norm_sid:
        return None
    persona_map = _refresh_steam_personas(None, [norm_sid], timeout=5.0)
    if norm_sid in persona_map:
        return persona_map[norm_sid]
    owns_session = db is None and _db_ready()
    if owns_session:
        db = _SessionLocal()
    try:
        if db is not None:
            row = db.get(StoreUser, norm_sid) or db.get(StoreUser, steam_id)
            if row and (row.steam_persona or "").strip():
                p = str(row.steam_persona).strip()
                return p if p != steam_id else None
    finally:
        if owns_session:
            _release_db_session(db)
    return None


_STEAM_PERSONA_BG_LOCK = threading.Lock()
_STEAM_PERSONA_BG_PENDING: set[str] = set()
_STEAM_PERSONA_BG_RUNNING = False


def _schedule_steam_persona_backfill(steam_ids: list[str]) -> None:
    """Fila refresh Steam em background — nunca bloqueia HTTP (lista/auth/bootstrap)."""
    global _STEAM_PERSONA_BG_RUNNING
    if not steam_ids or not _steam_api_key_configured() or not _db_ready():
        return
    with _STEAM_PERSONA_BG_LOCK:
        for raw in steam_ids:
            sid = _normalize_steam_id64(raw)
            if sid:
                _STEAM_PERSONA_BG_PENDING.add(sid)
        if _STEAM_PERSONA_BG_RUNNING or not _STEAM_PERSONA_BG_PENDING:
            return
        _STEAM_PERSONA_BG_RUNNING = True

    def _worker() -> None:
        global _STEAM_PERSONA_BG_RUNNING
        try:
            while True:
                with _STEAM_PERSONA_BG_LOCK:
                    batch = list(_STEAM_PERSONA_BG_PENDING)
                    _STEAM_PERSONA_BG_PENDING.clear()
                if not batch:
                    break
                try:
                    _refresh_steam_personas(None, batch, timeout=8.0)
                except Exception as exc:
                    log.warning("steam persona bg backfill falhou: %s", exc)
        finally:
            with _STEAM_PERSONA_BG_LOCK:
                _STEAM_PERSONA_BG_RUNNING = bool(_STEAM_PERSONA_BG_PENDING)
                restart = _STEAM_PERSONA_BG_RUNNING
            if restart:
                threading.Thread(
                    target=_worker, name="steam-persona-bg", daemon=True,
                ).start()

    threading.Thread(target=_worker, name="steam-persona-bg", daemon=True).start()


def _backfill_steam_personas(
    db: Any,
    entries: list[tuple[str, str | None]],
    *,
    return_status: bool = False,
) -> dict[str, str] | tuple[dict[str, str], dict[str, Any]]:
    """Admin list: usa cache DB; só chama Steam API para IDs sem persona válida (timeout curto)."""
    cached: dict[str, str] = {}
    missing: list[str] = []
    seen: set[str] = set()
    for raw, cached_persona in entries:
        sid = _normalize_steam_id64(raw)
        if not sid or sid in seen:
            continue
        seen.add(sid)
        persona = (str(cached_persona).strip() if cached_persona else "") or None
        if persona and persona != sid:
            cached[sid] = persona
        else:
            missing.append(sid)

    fetched: dict[str, str] = {}
    if missing and _steam_api_key_configured():
        fetched = _fetch_steam_persona_names_batch(missing, timeout=4.0)
        if fetched:
            _persist_steam_personas_isolated(fetched)
    elif missing and not _steam_api_key_configured():
        _warn_steam_api_key_missing("backfill_steam_personas")

    resolved = {**cached, **fetched}
    meta: dict[str, Any] = {
        "steam_api_configured": _steam_api_key_configured(),
        "steam_persona_warning": None,
    }
    if missing:
        if not _steam_api_key_configured():
            meta["steam_persona_warning"] = _STEAM_PERSONA_ADMIN_WARNING
        elif not fetched:
            meta["steam_persona_warning"] = _STEAM_PERSONA_FETCH_WARNING
        else:
            still_missing = [sid for sid in missing if sid not in fetched]
            if still_missing:
                meta["steam_persona_warning"] = (
                    f"Nick Steam parcial: {len(fetched)}/{len(missing)} obtidos via API. "
                    "Perfis privados ou indisponíveis exibem …últimos dígitos do SteamID."
                )
    return (resolved, meta) if return_status else resolved


def _fetch_steam_persona_name(steam_id: str) -> str | None:
    """Persona Steam (personaname) via Web API; requer STEAM_API_KEY no ambiente."""
    if not _is_valid_steamid64(steam_id):
        return None
    return _fetch_steam_persona_names_batch([steam_id]).get(steam_id)


def _steam_persona_label(steam_id: str, persona: str | None) -> str | None:
    if persona and str(persona).strip() and str(persona).strip() != steam_id:
        return str(persona).strip()[:128]
    return None


def _resolve_auth_player_name(steam_id: str, *, enrich: bool = True) -> str | None:
    """Nick Steam para header — apenas steam_persona, nunca market_display_name."""
    if enrich:
        persona = _refresh_steam_persona(steam_id)
        label = _steam_persona_label(steam_id, persona)
        if label:
            return label
    elif _db_ready():
        db = _SessionLocal()
        try:
            row = db.get(StoreUser, steam_id)
            persona = row.steam_persona if row else None
            label = _steam_persona_label(steam_id, persona)
            if label:
                return label
        finally:
            _release_db_session(db)
    return None


# Ã¢â€â‚¬Ã¢â€â‚¬ Auth decorators Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬

def login_required(fn: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(fn)
    def _wrapper(*args: Any, **kwargs: Any):
        steam_id = _steam_id_from_session()
        if not steam_id:
            return jsonify({"ok": False, "error": "Não autenticado", "message": _STEAM_SESSION_REQUIRED_MESSAGE}), 401
        if _is_player_site_blocked(steam_id):
            return jsonify({
                "ok": False,
                "error": "Seu acesso ao site foi bloqueado. Contate a administração.",
                "site_access_blocked": True,
            }), 403
        return fn(*args, **kwargs)

    return _wrapper


def _local_preview_enabled() -> bool:
    """Preview local. Produção não define ARKLAND_LOCAL_PREVIEW."""
    return (os.environ.get("ARKLAND_LOCAL_PREVIEW") or "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


_LOCAL_PREVIEW_API_PATHS = frozenset({
    "/api/admin/blueprint-index",
    "/api/admin/blueprint-index/refresh",
})


def _local_preview_api_bypass() -> bool:
    """Libera só a busca de blueprints, e só neste processo.

    A ficha Primal Fear é JSON estático. Equipes, pontos e o resto do admin
    continuam em admin_required.
    """
    if not _local_preview_enabled() or not has_request_context():
        return False
    path = (request.path or "").rstrip("/") or "/"
    return path in _LOCAL_PREVIEW_API_PATHS


def admin_required(fn: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(fn)
    def _wrapper(*args: Any, **kwargs: Any):
        if _local_preview_api_bypass():
            return fn(*args, **kwargs)
        steam_id = _steam_id_from_session()
        if not steam_id:
            return jsonify({"ok": False, "error": "Não autenticado", "message": _STEAM_SESSION_REQUIRED_MESSAGE}), 401
        if not _is_admin_steamid(steam_id):
            return jsonify({"ok": False, "error": "Acesso negado"}), 403
        return fn(*args, **kwargs)

    return _wrapper


def ticket_staff_required(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Admin ou membro da equipe de suporte (fila de tickets)."""
    @functools.wraps(fn)
    def _wrapper(*args: Any, **kwargs: Any):
        steam_id = _steam_id_from_session()
        if not steam_id:
            return jsonify({"ok": False, "error": "Não autenticado", "message": _STEAM_SESSION_REQUIRED_MESSAGE}), 401
        if not _can_manage_tickets(steam_id):
            return jsonify({"ok": False, "error": "Acesso negado"}), 403
        return fn(*args, **kwargs)

    return _wrapper


def _safe_market_profile(db: Any, steam_id: str) -> Any | None:
    """Perfil de comércio ou None se tabela/DB indisponível."""
    from market_listings import get_profile
    from sqlalchemy.exc import OperationalError

    try:
        return get_profile(db, steam_id)
    except OperationalError:
        return None


def _auth_display_name_fields(
    steam_id: str,
    is_admin: bool,
    *,
    db: Any | None = None,
) -> dict[str, Any]:
    """Campos de /api/auth/me — usa cache DB e tenta resolver Steam API se faltar persona."""
    persona: str | None = None
    owns_session = db is None and _db_ready()
    if owns_session:
        db = _SessionLocal()
    try:
        if db is not None:
            row = db.get(StoreUser, steam_id)
            cached = (row.steam_persona if row else None)
            if cached and cached.strip() and cached.strip() != steam_id:
                if not is_admin:
                    prof = _safe_market_profile(db, steam_id)
                    if prof is not None:
                        market_name = str(prof.market_display_name or "").strip()
                        if market_name and market_name == cached.strip():
                            cached = None
            persona = _steam_persona_label(steam_id, cached)
            if not persona:
                if _steam_api_key_configured():
                    persona = _refresh_steam_persona(steam_id)
                if not persona:
                    _schedule_steam_persona_backfill([steam_id])
    finally:
        if owns_session:
            _release_db_session(db)
    return {
        "steam_persona": persona,
        "display_name": persona,
        "market_display_name": None,
        "needs_display_name": False,
    }


def _guard_player_display_name(steam_id: str) -> Any:
    """Removido: nick Steam vem da API, não há nome editável separado."""
    return None


def _auth_regulamento_fields(steam_id: str, *, db: Any | None = None) -> dict[str, Any]:
    from regulamento_service import auth_regulamento_fields

    own_db = db is None
    if own_db:
        db = _SessionLocal()
    try:
        return auth_regulamento_fields(
            steam_id,
            db_get_store_user=lambda sid: db.get(StoreUser, sid),
        )
    finally:
        if own_db:
            _release_db_session(db)


def _auth_regulamento_fields_offline() -> dict[str, Any]:
    from regulamento_service import REGULAMENTO_VERSION

    return {
        "needs_regulamento_accept": True,
        "regulamento_version_current": REGULAMENTO_VERSION,
        "regulamento_version_accepted": None,
        "regulamento_accepted_at": None,
    }


def _guard_regulamento_accepted(steam_id: str) -> Any:
    """Bloqueia ações sem aceite do regulamento vigente."""
    if not _db_ready():
        return None
    from regulamento_service import guard_regulamento_accepted

    db = _SessionLocal()
    try:
        return guard_regulamento_accepted(
            steam_id,
            db_get_store_user=lambda sid: db.get(StoreUser, sid),
        )
    finally:
        _release_db_session(db)


def _guard_player_commerce(steam_id: str) -> Any:
    """Regulamento aceito + nome de exibição (mercado/resgates/Dpações)."""
    if (reg_err := _guard_regulamento_accepted(steam_id)) is not None:
        return reg_err
    return _guard_player_display_name(steam_id)


# Ã¢â€â‚¬Ã¢â€â‚¬ RCON Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬

def _rcon_command(
    host: str,
    port: int,
    password: str,
    command: str,
    timeout: float = 18.0,
    *,
    connect_retries: int = 1,
) -> str:
    """Envia comando RCON via RconClient compartilhado (thread pool, ASE)."""
    return _rcon_send(
        host,
        port,
        password,
        command,
        timeout=max(timeout, 12.0),
        connect_retries=connect_retries,
    )


# Comandos que o painel web / banco central já cobrem — não devem ir via RCON.
_RCON_BLOCKED_COMMANDS = frozenset({
    "shop.addpoints",
    "shop.setpoints",
    "shop.getpoints",
    "shop.deliver",
    "arkshopdeliver",
})


def _rcon_command_blocked_reason(command: str) -> str | None:
    token = (command.strip().split() or [""])[0].lower()
    if token in _RCON_BLOCKED_COMMANDS:
        return (
            "Este comando é gerenciado fora do jogo (banco central / painel web). "
            "Use Gerenciar Jogadores para pontos e entregas."
        )
    return None


def _resolve_rcon_target(
    server_id: str | None,
    settings: dict[str, Any],
) -> tuple[str, int, str, str]:
    """Resolve host, porta, senha e label para RCON (servidor específico ou fallback global)."""
    if server_id:
        for srv in _load_servers():
            if str(srv.get("server_id", "")).strip() == str(server_id).strip():
                return (
                    str(srv.get("rcon_host") or settings.get("rcon_host") or "127.0.0.1"),
                    int(srv.get("rcon_port") or settings.get("rcon_port") or 27020),
                    sanitize_rcon_password(
                        str(srv.get("rcon_password") or settings.get("rcon_password") or "")
                    ),
                    str(srv.get("label") or server_id),
                )
    return (
        str(settings.get("rcon_host") or "127.0.0.1"),
        int(settings.get("rcon_port") or 27020),
        sanitize_rcon_password(str(settings.get("rcon_password") or "")),
        "padrão",
    )


def _rcon_hosts_to_try(srv: dict[str, Any], settings: dict[str, Any]) -> list[str]:
    """127.0.0.1 primeiro (TEK local), depois host do servidor e fallback global."""
    hosts: list[str] = []
    for candidate in (
        "127.0.0.1",
        srv.get("rcon_host"),
        settings.get("rcon_host"),
        (srv.get("config_snapshot") or {}).get("server_ip") if isinstance(srv.get("config_snapshot"), dict) else None,
    ):
        h = str(candidate or "").strip()
        if not h or h in ("0.0.0.0",):
            continue
        if h.lower() == "localhost":
            h = "127.0.0.1"
        if h not in hosts:
            hosts.append(h)
    return hosts or ["127.0.0.1"]


def _load_manager_app_config() -> Any:
    """Lê config.json do Server Manager (machine_public_ip, shop.public_ip)."""
    cfg_path = Path(os.environ.get("APPDATA", "")) / "ARKLAND-ServerManager" / "config.json"
    if not cfg_path.is_file():
        return None
    try:
        raw = json.loads(cfg_path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(raw, dict):
        return None
    shop_raw = raw.get("shop") if isinstance(raw.get("shop"), dict) else {}

    class _Cfg:
        machine_public_ip = str(raw.get("machine_public_ip") or "").strip()

        class _Shop:
            public_ip = str(shop_raw.get("public_ip") or "").strip()

        shop = _Shop()

    return _Cfg()


def _connect_fields_from_asm_raw(
    srv: dict[str, Any],
    settings: dict[str, Any],
) -> dict[str, Any]:
    app_cfg = _load_manager_app_config()
    game_host = _resolve_game_host(
        srv,
        app_config=app_cfg,
        settings=settings,
    )
    game_port = int(srv.get("server_port") or 7777)
    out: dict[str, Any] = {
        "game_host": game_host,
        "game_port": game_port,
    }
    if srv.get("query_port") not in (None, ""):
        try:
            out["query_port"] = int(srv.get("query_port"))
        except (TypeError, ValueError):
            pass
    server_public = str(srv.get("public_ip") or "").strip()
    if server_public:
        out["public_ip"] = server_public
    elif game_host and game_host not in ("127.0.0.1", "localhost", "::1", "0.0.0.0"):
        out["public_ip"] = game_host
    return out


def _server_dict_from_asm_raw(
    srv: dict[str, Any],
    settings: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    if srv.get("shop_exclude"):
        return None
    if srv.get("rcon_enabled") is False:
        return None
    pwd = sanitize_rcon_password(
        str(srv.get("rcon_password") or srv.get("admin_password") or "")
    )
    if not pwd:
        return None
    sid = str(srv.get("shop_server_id") or "").strip() or slugify_server_id(
        str(srv.get("name") or ""), str(srv.get("id") or ""),
    )
    if not sid:
        return None
    install = str(srv.get("install_dir") or "")
    entry = {
        "server_id": sid,
        "label": str(srv.get("name") or sid),
        "rcon_host": str(srv.get("server_ip") or "127.0.0.1"),
        "rcon_port": int(srv.get("rcon_port") or 27020),
        "rcon_password": pwd,
        "plugin_config_path": str(
            srv.get("customshop_config_path") or default_customshop_path(install)
        ),
        "arkland_ref": f"tek:{srv.get('id')}",
    }
    entry.update(_connect_fields_from_asm_raw(srv, settings or {}))
    return entry


def _server_dict_from_classic_raw(
    srv: dict[str, Any],
    settings: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    if srv.get("shop_exclude"):
        return None
    if srv.get("rcon_enabled") is False:
        return None
    pwd = sanitize_rcon_password(
        str(srv.get("rcon_password") or srv.get("admin_password") or "")
    )
    if not pwd:
        return None
    sid = str(srv.get("shop_server_id") or "").strip() or slugify_server_id(
        str(srv.get("name") or ""), str(srv.get("id") or ""),
    )
    if not sid:
        return None
    install = str(srv.get("install_dir") or "")
    entry = {
        "server_id": sid,
        "label": str(srv.get("name") or sid),
        "rcon_host": str(srv.get("server_ip") or srv.get("public_ip") or "127.0.0.1"),
        "rcon_port": int(srv.get("rcon_port") or 27020),
        "rcon_password": pwd,
        "plugin_config_path": str(
            srv.get("customshop_config_path") or default_customshop_path(install)
        ),
        "arkland_ref": f"classic:{srv.get('id')}",
    }
    entry.update(_connect_fields_from_asm_raw(srv, settings or {}))
    return entry


def _discover_local_rcon_servers() -> list[dict[str, Any]]:
    """Lê asm_servers.json e servers.json do Server Manager (host local)."""
    cfg_dir = Path(os.environ.get("APPDATA", "")) / "ARKLAND-ServerManager"
    if not cfg_dir.is_dir():
        return []

    settings = _load_settings()
    out: list[dict[str, Any]] = []
    seen: set[str] = set()

    asm_path = cfg_dir / "asm_servers.json"
    if asm_path.exists():
        try:
            raw = json.loads(asm_path.read_text(encoding="utf-8"))
            items = raw if isinstance(raw, list) else []
            for item in items:
                if not isinstance(item, dict):
                    continue
                entry = _server_dict_from_asm_raw(item, settings)
                if entry and entry["server_id"] not in seen:
                    seen.add(entry["server_id"])
                    out.append(entry)
        except Exception:
            pass

    classic_path = cfg_dir / "servers.json"
    if classic_path.exists():
        try:
            raw = json.loads(classic_path.read_text(encoding="utf-8"))
            items = raw if isinstance(raw, list) else []
            for item in items:
                if not isinstance(item, dict):
                    continue
                entry = _server_dict_from_classic_raw(item, settings)
                if entry and entry["server_id"] not in seen:
                    seen.add(entry["server_id"])
                    out.append(entry)
        except Exception:
            pass

    return out


def _merge_rcon_server_entry(existing: dict[str, Any], incoming: dict[str, Any]) -> dict[str, Any]:
    merged = dict(existing)
    for key, value in incoming.items():
        if value in (None, ""):
            continue
        if key == "rcon_password" and merged.get("rcon_password"):
            continue
        if not merged.get(key):
            merged[key] = value
    return merged


def _resolve_rcon_reload_targets(settings: dict[str, Any]) -> list[dict[str, Any]]:
    """Servidores para Shop.Reload — servers.json da web + descoberta local ASM."""
    by_id: dict[str, dict[str, Any]] = {}
    for srv in _load_servers():
        if not isinstance(srv, dict):
            continue
        sid = str(srv.get("server_id") or "").strip()
        if sid:
            by_id[sid] = srv

    for discovered in _discover_local_rcon_servers():
        sid = str(discovered.get("server_id") or "").strip()
        if not sid:
            continue
        if sid in by_id:
            by_id[sid] = _merge_rcon_server_entry(by_id[sid], discovered)
        else:
            by_id[sid] = discovered

    targets = list(by_id.values())
    if targets:
        return targets

    # Fallback: destinos de config no disco (usa senha RCON global das settings)
    for target in _plugin_sync_targets(settings):
        if target.get("kind") != "server":
            continue
        sid = slugify_server_id(str(target.get("label") or ""), str(target.get("path") or ""))
        if sid and sid not in by_id:
            by_id[sid] = {
                "server_id": sid,
                "label": str(target.get("label") or sid),
                "plugin_config_path": str(target.get("path") or ""),
            }
    return list(by_id.values())


def _classify_rcon_error(exc: BaseException | str) -> str:
    """Classifica falha RCON: timeout | auth_fail | refused | fail."""
    msg = str(exc or "").lower()
    if "timeout" in msg or "excedeu" in msg or "timed out" in msg:
        return "timeout"
    if any(x in msg for x in ("auth", "password", "senha", "invalid login", "authentication")):
        return "auth_fail"
    if any(x in msg for x in ("refused", "recusou", "10061", "econnrefused", "actively refused")):
        return "refused"
    return "fail"


def _rcon_reload_one_server(srv: dict[str, Any], settings: dict[str, Any]) -> dict[str, Any]:
    """Shop.Reload num mapa — relatório detalhado (conectividade + comando)."""
    sid = str(srv.get("server_id") or "server")
    label = str(srv.get("label") or sid)
    plugin_path = str(srv.get("plugin_config_path") or srv.get("customshop_config_path") or "")
    port = int(srv.get("rcon_port") or settings.get("rcon_port") or 27020)
    hosts = _rcon_hosts_to_try(srv, settings)
    endpoint = f"{hosts[0] if hosts else '127.0.0.1'}:{port}"

    base: dict[str, Any] = {
        "server_id": sid,
        "label": label,
        "plugin_config_path": plugin_path,
        "rcon_host": hosts[0] if hosts else "",
        "rcon_port": port,
        "endpoint": endpoint,
        "hosts_tried": [],
        "connectivity": "unknown",
        "command_sent": False,
        "command": None,
        "response": None,
        "status": "fail",
        "ok": False,
        "error": None,
        "reason": None,
    }

    if srv.get("shop_exclude"):
        base.update({
            "status": "skipped",
            "connectivity": "skipped",
            "reason": "excluído da loja",
            "error": "excluído da loja",
        })
        return base
    if srv.get("rcon_enabled") is False:
        base.update({
            "status": "skipped",
            "connectivity": "skipped",
            "reason": "RCON desativado",
            "error": "RCON desativado",
        })
        return base

    password = sanitize_rcon_password(
        str(srv.get("rcon_password") or settings.get("rcon_password") or "")
    )
    if not password:
        base.update({
            "status": "skipped",
            "connectivity": "skipped",
            "reason": "senha RCON não configurada (cadastre em Servidores ou ASM)",
            "error": "senha RCON não configurada (cadastre em Servidores ou ASM)",
        })
        return base
    if port <= 0:
        base.update({
            "status": "skipped",
            "connectivity": "skipped",
            "reason": "porta RCON inválida",
            "error": "porta RCON inválida",
        })
        return base

    last_err = ""
    last_conn = "fail"
    for host in hosts:
        base["hosts_tried"].append(f"{host}:{port}")
        for cmd in CUSTOMSHOP_RELOAD_COMMANDS:
            try:
                resp = _rcon_command(host, port, password, cmd, connect_retries=5)
                return {
                    **base,
                    "ok": True,
                    "status": "ok",
                    "rcon_host": host,
                    "endpoint": f"{host}:{port}",
                    "connectivity": "ok",
                    "command_sent": True,
                    "command": cmd,
                    "response": (resp or "")[:200],
                    "error": None,
                    "reason": None,
                }
            except Exception as exc:
                kind = _classify_rcon_error(exc)
                last_conn = kind
                last_err = f"{host}:{port} {cmd}: {exc}"
                # Auth fail no primeiro host: não adianta tentar outros comandos no mesmo host
                if kind == "auth_fail":
                    break

    base.update({
        "ok": False,
        "status": "fail",
        "connectivity": last_conn,
        "command_sent": False,
        "error": last_err or "falha RCON",
        "reason": last_err or "falha RCON",
    })
    return base


def _tribe_sync_rcon_one(srv: dict[str, Any], settings: dict[str, Any]) -> dict[str, Any]:
    """Shop.TribeSync num mapa (usado em paralelo pelo fan-out)."""
    sid = str(srv.get("server_id") or "server")
    label = str(srv.get("label") or sid)
    port = int(srv.get("rcon_port") or settings.get("rcon_port") or 27020)
    password = sanitize_rcon_password(
        str(srv.get("rcon_password") or settings.get("rcon_password") or "")
    )
    if not password:
        return {
            "server_id": sid,
            "label": label,
            "ok": False,
            "error": "senha RCON não configurada",
        }
    last_err = ""
    for host in _rcon_hosts_to_try(srv, settings):
        try:
            resp = _rcon_command(
                host, port, password, "Shop.TribeSync", connect_retries=2,
            )
            return {
                "server_id": sid,
                "label": label,
                "ok": True,
                "host": host,
                "response": (resp or "")[:200],
            }
        except Exception as exc:
            last_err = f"{host}:{port}: {exc}"
    return {
        "server_id": sid,
        "label": label,
        "ok": False,
        "error": last_err or "falha RCON",
    }


def _trigger_tribe_sync_rcon_all() -> list[dict[str, Any]]:
    """Dispara Shop.TribeSync via RCON em todos os mapas (paralelo, multi-host)."""
    settings = _load_settings()
    targets = _resolve_rcon_reload_targets(settings)
    if not targets:
        return []
    if len(targets) == 1:
        return [_tribe_sync_rcon_one(targets[0], settings)]

    results: list[dict[str, Any]] = []
    max_workers = min(8, max(1, len(targets)))
    with ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="tribe-sync") as pool:
        futures = {
            pool.submit(_tribe_sync_rcon_one, srv, settings): srv
            for srv in targets
        }
        for fut in as_completed(futures):
            try:
                results.append(fut.result())
            except Exception as exc:
                srv = futures[fut]
                results.append({
                    "server_id": str(srv.get("server_id") or "?"),
                    "label": str(srv.get("label") or "?"),
                    "ok": False,
                    "error": str(exc),
                })
    results.sort(key=lambda r: str(r.get("label") or r.get("server_id") or ""))
    return results


def _enqueue_tribe_sync_rcon() -> list[dict[str, Any]]:
    """Agenda TribeSync RCON em background — request HTTP não espera mapas offline."""
    from background_tasks import submit as _bg_submit

    queued = _bg_submit(
        _trigger_tribe_sync_rcon_all,
        dedupe_key="tribe-sync-rcon-all",
        name="tribe-sync-rcon",
    )
    return [{"ok": True, "queued": bool(queued), "label": "Shop.TribeSync (background)"}]


def _enqueue_shop_reload(settings: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Agenda Shop.Reload multi-mapa em background."""
    from background_tasks import submit as _bg_submit

    s = settings if settings is not None else _load_settings()

    def _job() -> None:
        try:
            results = _reload_all_plugins(s)
            ok_n = sum(1 for r in results if r.get("ok"))
            _log("shop_reload_bg", ok=ok_n, total=len(results))
        except Exception as exc:
            _log_error("shop_reload_bg", error=str(exc))

    queued = _bg_submit(_job, dedupe_key="shop-reload-all", name="shop-reload")
    return [{"ok": True, "queued": bool(queued), "label": "Shop.Reload (background)"}]


def _reload_all_plugins(settings: dict[str, Any]) -> list[dict[str, Any]]:
    """Shop.Reload via RCON em todos os mapas (multi-host, alinhado ao Sync TEK)."""
    targets = _resolve_rcon_reload_targets(settings)
    if not targets:
        host, port, password, label = _resolve_rcon_target(None, settings)
        stub = {"server_id": "default", "label": label, "rcon_host": host, "rcon_port": port, "rcon_password": password}
        return [_rcon_reload_one_server(stub, settings)]

    results: list[dict[str, Any]] = []
    max_workers = min(8, max(1, len(targets)))
    with ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="shop-reload") as pool:
        futures = {
            pool.submit(_rcon_reload_one_server, srv, settings): srv
            for srv in targets
        }
        for fut in as_completed(futures):
            try:
                results.append(fut.result())
            except Exception as exc:
                srv = futures[fut]
                results.append({
                    "server_id": str(srv.get("server_id") or "?"),
                    "label": str(srv.get("label") or "?"),
                    "ok": False,
                    "error": str(exc),
                })

    results.sort(key=lambda r: str(r.get("label") or r.get("server_id") or ""))
    return results


def _build_delivery_command(template: str, steam_id: str, item_type: str, item_id: str, amount: int) -> str:
    return template.format(steam_id=steam_id, item_type=item_type, item_id=item_id, amount=amount)


def _delivery_mode(settings: dict[str, Any] | None = None) -> str:
    """plugin = CustomShop entrega via fila pending; rcon = legado via Shop.Deliver."""
    s = settings if settings is not None else _load_settings()
    return str(s.get("delivery_mode", "plugin")).strip().lower()


def _attempt_delivery(order: Order, settings: dict[str, Any]) -> tuple[bool, str | None, str | None, str]:
    host = settings.get("rcon_host", "127.0.0.1")
    port = int(settings.get("rcon_port", 27020))
    password = settings.get("rcon_password", "")
    template = str(settings.get("delivery_command_template", "")).strip()
    command = _build_delivery_command(template, order.steam_id, order.item_type, order.item_id, order.amount)
    try:
        response = _rcon_command(host, port, password, command)
        _log("delivery_attempt", order_id=order.order_id, server_id=order.server_id, steam_id=order.steam_id, success=True)
        return True, response, None, command
    except Exception as exc:
        _log_error("delivery_attempt", order_id=order.order_id, server_id=order.server_id, steam_id=order.steam_id, success=False, error=str(exc))
        return False, None, str(exc), command


# Ã¢â€â‚¬Ã¢â€â‚¬ Order core Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬

def _create_order(steam_id: str, item_type: str, item_id: str, amount: int,
                  original_order_id: str | None = None,
                  points_spent: int = 0,
                  *,
                  admin_skip_kit_limit: bool = False) -> tuple[Order | None, str | None]:
    if not _db_ready():
        return None, "Banco não configurado. Defina ARKSHOP_DATABASE_URL ou configure DB em Settings"

    if not _is_valid_steamid64(steam_id):
        return None, "SteamID64 inválido"
    if not item_id:
        return None, "item_id é obrigatório"
    if amount <= 0:
        return None, "amount deve ser maior que zero"

    s = _load_settings()
    if admin_skip_kit_limit and not original_order_id:
        original_order_id = "__admin_skip_kit_limit__"
    order = Order(
        order_id=str(uuid.uuid4()),
        steam_id=steam_id,
        server_id=str(s.get("server_id", "default")),
        item_type=item_type or "shop",
        item_id=item_id,
        amount=amount,
        points_spent=max(0, int(points_spent)),
        status="PENDENTE",
        original_order_id=original_order_id,
        created_at=_now(),
        updated_at=_now(),
    )

    db = _SessionLocal()
    try:
        db.add(order)
        db.commit()
        db.refresh(order)
        try:
            db.expunge(order)
        except Exception:
            pass
        _invalidate_pending_delivery_cache(steam_id)
        _log("order_created", order_id=order.order_id, steam_id=steam_id, item_id=item_id, amount=amount, server_id=order.server_id)
        return order, None
    finally:
        _release_db_session(db)


def _process_order_delivery(order_id: str, *, force_rcon: bool = False) -> dict[str, Any]:
    """Entrega pedido via RCON sem segurar FOR UPDATE / conexão durante I/O externo.

    Fase 1 (curta): claim row + liberta sessão.
    Fase 2 (sem DB): RCON.
    Fase 3 (curta): grava resultado.
    """
    if not _db_ready():
        return {"ok": False, "error": "Banco não configurado. Defina ARKSHOP_DATABASE_URL ou configure DB em Settings"}

    # Ã¢â€â‚¬Ã¢â€â‚¬ Fase 1: claim curto Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬
    db = _SessionLocal()
    try:
        order = db.query(Order).filter(Order.order_id == order_id).with_for_update().first()
        if not order:
            return {"ok": False, "error": "Pedido não encontrado"}

        if order.status == "ENTREGUE":
            return {"ok": True, "order_id": order.order_id, "status": order.status, "skipped": True}

        server_settings = _get_server_settings(order.server_id)
        if not force_rcon and _delivery_mode(server_settings) != "rcon":
            _log(
                "order_queued_for_plugin",
                order_id=order.order_id,
                steam_id=order.steam_id,
                server_id=order.server_id,
            )
            return {
                "ok": True,
                "order_id": order.order_id,
                "status": "PENDENTE",
                "queued": True,
                "delivery_mode": "plugin",
            }

        # Snapshot para RCON fora da transação — NÃO segurar lock durante rede.
        order_snap = Order(
            order_id=order.order_id,
            steam_id=order.steam_id,
            server_id=order.server_id,
            item_type=order.item_type,
            item_id=order.item_id,
            amount=order.amount,
            status=order.status,
            retry_count=int(order.retry_count or 0),
        )
        # Marca ENTREGANDO e COMMIT imediato → liberta FOR UPDATE antes do RCON.
        order.status = "ENTREGANDO"
        order.updated_at = _now()
        db.commit()
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        raise
    finally:
        _release_db_session(db, force=True)

    # Ã¢â€â‚¬Ã¢â€â‚¬ Fase 2: RCON sem conexão do pool Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬
    success, response, error, command = _attempt_delivery(order_snap, server_settings)

    # Ã¢â€â‚¬Ã¢â€â‚¬ Fase 3: persistir resultado (sessão curta) Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬
    db2 = _SessionLocal()
    try:
        order2 = db2.query(Order).filter(Order.order_id == order_id).with_for_update().first()
        if not order2:
            return {"ok": False, "error": "Pedido não encontrado após entrega"}

        attempt = OrderAttempt(
            order_id=order2.order_id,
            success=success,
            command=command,
            response=response,
            error=error,
            attempted_at=_now(),
        )
        db2.add(attempt)

        if success:
            order2.status = "ENTREGUE"
            order2.last_error = None
        else:
            order2.retry_count = int(order2.retry_count or 0) + 1
            max_attempts = int(server_settings.get("retry_max_attempts", 10))
            order2.status = "ERRO" if order2.retry_count >= max_attempts else "PENDENTE"
            order2.last_error = error
        order2.updated_at = _now()
        db2.commit()

        _log(
            "order_processed",
            order_id=order2.order_id,
            status=order2.status,
            retry_count=order2.retry_count,
            success=success,
        )
        return {
            "ok": success,
            "order_id": order2.order_id,
            "status": order2.status,
            "command": command,
            "response": response,
            "error": error,
            "retry_count": order2.retry_count,
        }
    except Exception:
        try:
            db2.rollback()
        except Exception:
            pass
        raise
    finally:
        _release_db_session(db2, force=True)


# Ã¢â€â‚¬Ã¢â€â‚¬ Background retry scheduler Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬

_scheduler_thread: threading.Thread | None = None
_scheduler_stop = threading.Event()


def _scheduler_pool_busy(*, threshold: float = 0.7) -> bool:
    """True se o pool MySQL está sob pressão — jobs de manutenção devem ceder."""
    if _ENGINE is None:
        return False
    try:
        pool = _ENGINE.pool
        checked = int(pool.checkedout() or 0)
        size = int(pool.size() or 0)
        max_ov = int(getattr(pool, "_max_overflow", 0) or 0)
        capacity = max(1, size + max(0, max_ov))
        return checked >= max(1, int(capacity * threshold))
    except Exception:
        return False


def _scheduler_job_pause() -> None:
    pause = _SCHEDULER_JOB_PAUSE_SEC
    if pause > 0:
        _scheduler_stop.wait(pause)


def _retry_worker() -> None:
    _log(
        "scheduler_started",
        interval_seconds=_RETRY_INTERVAL_SECONDS,
        batch_size=_RETRY_BATCH_SIZE,
        maint_batch=_SCHEDULER_MAINT_BATCH,
        outbox_batch=_SCHEDULER_OUTBOX_BATCH,
    )
    while not _scheduler_stop.wait(_RETRY_INTERVAL_SECONDS):
        if not _db_ready():
            continue
        # Skip-if-busy: tick anterior ainda a correr (long_transaction / fila).
        if not _SCHEDULER_TICK_LOCK.acquire(blocking=False):
            _log("scheduler_tick_skipped", reason="busy")
            continue
        try:
            if _scheduler_pool_busy():
                _log("scheduler_tick_skipped", reason="pool_busy")
                continue

            try:
                from market_listings import expire_stale_claims

                mdb = _SessionLocal()
                try:
                    result = expire_stale_claims(mdb, batch_size=_SCHEDULER_MAINT_BATCH)
                    if result.get("processed"):
                        _log("market_claims_expired", **result)
                finally:
                    _release_db_session(mdb)
            except Exception as exc:
                _log_error("market_claims_expire_worker", error=str(exc))

            try:
                from resource_vitrine_service import expire_resource_claims

                rdb = _SessionLocal()
                try:
                    rv_result = expire_resource_claims(rdb, batch_size=_SCHEDULER_MAINT_BATCH)
                    if rv_result.get("processed"):
                        _log("market_resource_claims_expired", **rv_result)
                finally:
                    _release_db_session(rdb)
            except Exception as exc:
                _log_error("market_resource_claims_expire_worker", error=str(exc))

            _scheduler_job_pause()
            if _scheduler_stop.is_set() or _scheduler_pool_busy():
                continue

            try:
                odb = _SessionLocal()
                try:
                    result = expire_stale_pending_orders(
                        odb, batch_size=_SCHEDULER_MAINT_BATCH
                    )
                    if result.get("processed"):
                        _log("shop_orders_auto_cancelled", **{
                            k: v for k, v in result.items() if k != "cancelled"
                        })
                finally:
                    _release_db_session(odb)
            except Exception as exc:
                _log_error("shop_orders_auto_cancel_worker", error=str(exc))

            _scheduler_job_pause()
            if _scheduler_stop.is_set() or _scheduler_pool_busy():
                continue

            try:
                from lottery_service import process_due_draws

                ldb = _SessionLocal()
                try:
                    n = process_due_draws(ldb)
                    if n:
                        _log("lottery_draws_processed", count=n)
                finally:
                    _release_db_session(ldb)
            except Exception as exc:
                _log_error("lottery_draw_worker", error=str(exc))

            _scheduler_job_pause()
            if _scheduler_stop.is_set() or _scheduler_pool_busy():
                continue

            try:
                from arkbank_service import process_timed_outbox

                adb = _SessionLocal()
                try:
                    result = process_timed_outbox(
                        adb, batch_size=_SCHEDULER_OUTBOX_BATCH
                    )
                    if result.get("processed"):
                        _log("arkbank_timed_outbox_processed", **result)
                finally:
                    _release_db_session(adb)
            except Exception as exc:
                _log_error("arkbank_timed_outbox_worker", error=str(exc))

            _scheduler_job_pause()
            if _scheduler_stop.is_set() or _scheduler_pool_busy():
                continue

            try:
                from team_service import process_team_inactive_kicks, teams_enabled

                if teams_enabled():
                    tdb = _SessionLocal()
                    try:
                        result = process_team_inactive_kicks(tdb)
                        if result.get("processed"):
                            _log("team_inactive_kicks", **{
                                k: v for k, v in result.items() if k != "kicked"
                            })
                    finally:
                        _release_db_session(tdb)
            except Exception as exc:
                _log_error("team_inactive_kicks_worker", error=str(exc))

            if _delivery_mode() != "rcon":
                continue
            if _scheduler_pool_busy():
                _log("scheduler_retry_skipped", reason="pool_busy")
                continue
            db = _SessionLocal()
            try:
                pending = (
                    db.query(Order)
                    .filter(Order.status == "PENDENTE")
                    .order_by(Order.created_at.asc())
                    .limit(_RETRY_BATCH_SIZE)
                    .all()
                )
                order_ids = [o.order_id for o in pending]
            finally:
                _release_db_session(db)

            if order_ids:
                # Usa ix_orders_status_created (status, created_at) — PENDENTE + ORDER BY created_at.
                _log("scheduler_retry_batch", count=len(order_ids))
                for oid in order_ids:
                    if _scheduler_stop.is_set() or _scheduler_pool_busy():
                        break
                    _process_order_delivery(oid)
        finally:
            _SCHEDULER_TICK_LOCK.release()


_SCHEDULER_INIT_LOCK = threading.Lock()
_SCHEDULER_INITIALIZED = False


def _start_scheduler() -> None:
    """Arranca (ou re-arranca) a thread arkshop-retry se não estiver viva."""
    global _scheduler_thread
    if _scheduler_thread is not None and _scheduler_thread.is_alive():
        return
    _scheduler_stop.clear()
    _scheduler_thread = threading.Thread(target=_retry_worker, name="arkshop-retry", daemon=True)
    _scheduler_thread.start()


def _initialize_scheduler_if_needed() -> None:
    """Idempotente; retenta se a thread morreu (mesmo padrão de pending_stale)."""
    global _SCHEDULER_INITIALIZED
    if (
        _SCHEDULER_INITIALIZED
        and _scheduler_thread is not None
        and _scheduler_thread.is_alive()
    ):
        return
    with _SCHEDULER_INIT_LOCK:
        if (
            _SCHEDULER_INITIALIZED
            and _scheduler_thread is not None
            and _scheduler_thread.is_alive()
        ):
            return
        _start_scheduler()
        _SCHEDULER_INITIALIZED = True


# Ã¢â€â‚¬Ã¢â€â‚¬ CustomShop internal API (requires X-API-Key header) Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬

def _pending_items_json(items: list[dict[str, Any]]) -> Any:
    """Resposta JSON padronizada para fila de entregas (nunca corpo vazio)."""
    return jsonify({"ok": True, "items": items, "orders": items})


@app.after_request
def _api_pending_never_empty_body(response: Any) -> Any:
    """Garante JSON válido nas rotas /api/pending/* (evita parse error no plugin)."""
    path = request.path or ""
    if not path.startswith("/api/pending/"):
        return response
    if response.status_code >= 400:
        return response
    body = (response.get_data(as_text=True) or "").strip()
    if body:
        return response
    return jsonify({"ok": True, "items": [], "orders": []})


@app.route("/api/pending/<steam_id>", methods=["GET"])
@api_key_required(allow_admin_session=False)
@limiter.limit("60 per minute")
def get_pending_deliveries(steam_id: str):
    """Fetch pending orders for a player (legado / ops).

    CustomShop 1.10+ usa só POST /api/pending/claim (sem GET prévio).
    Cache: fila vazia TTL ~8s; snapshot GET com itens TTL ~3s.
    """
    if (err := _require_db()) is not None:
        return err
    sid = str(steam_id or "").strip()
    if not sid or not _is_valid_steamid64(sid):
        return jsonify({"ok": False, "error": "steam_id inválido"}), 400

    if _pending_empty_cache_hit(sid):
        _record_public_cache_metric("pending_empty_hits")
        resp = _pending_items_json([])
        resp.headers["X-Pending-Cache"] = "EMPTY"
        return resp

    cached_items = _pending_get_cache_get(sid)
    if cached_items is not None:
        _record_public_cache_metric("pending_get_hits")
        resp = _pending_items_json(cached_items)
        resp.headers["X-Pending-Cache"] = "HIT"
        return resp

    db = _get_db_session()
    if db is None:
        return jsonify({"ok": False, "error": "Database not available"}), 500
    try:
        # Colunas mínimas — plugin/ops só precisam destes campos.
        orders = (
            db.query(Order)
            .options(
                load_only(
                    Order.order_id,
                    Order.item_id,
                    Order.amount,
                    Order.item_type,
                    Order.original_order_id,
                    Order.status,
                    Order.steam_id,
                )
            )
            .filter(
                Order.steam_id == sid,
                Order.status.in_(("PENDENTE", "ENTREGANDO")),
                Order.item_type != "custom_dino",
            )
            .all()
        )
        items = [_order_to_pending_item(o) for o in orders]
        if items:
            _pending_get_cache_set(sid, items)
            _audit_event(
                "pending_polled",
                source="plugin",
                actor_type="plugin",
                target_steam_id=sid,
                message=f"Plugin consultou {len(items)} pedido(s) pendente(s)",
                persist=True,
                pending_count=len(items),
                order_ids=[i["order_id"] for i in items],
            )
        else:
            _mark_pending_empty_cached(sid)
        resp = _pending_items_json(items)
        resp.headers["X-Pending-Cache"] = "MISS"
        return resp
    except Exception as exc:
        _log_error("get_pending_deliveries", steam_id=sid, error=str(exc))
        return jsonify({"ok": False, "error": str(exc)}), 500
    finally:
        _release_db_session(db)


SHOP_STALE_ENTREGANDO_MINUTES_DEFAULT = 5
SHOP_IDENTICAL_FAIL_MAX_DEFAULT = 5
_STALE_ENTREGANDO_ERR = (
    "Recuperado automaticamente: entrega anterior expirou (timeout ENTREGANDO)"
)


def get_shop_stale_entregando_minutes() -> int:
    """Minutos antes de reabrir shop/kit ENTREGANDO presos (0 = desabilitado)."""
    raw = _load_settings().get(
        "shop_stale_entregando_minutes", SHOP_STALE_ENTREGANDO_MINUTES_DEFAULT
    )
    try:
        return max(0, int(raw if raw is not None else SHOP_STALE_ENTREGANDO_MINUTES_DEFAULT))
    except (TypeError, ValueError):
        return SHOP_STALE_ENTREGANDO_MINUTES_DEFAULT


def get_shop_identical_fail_max() -> int:
    """Após N releases com o mesmo fail_reason → ERRO (0 = nunca)."""
    raw = _load_settings().get(
        "shop_identical_fail_max", SHOP_IDENTICAL_FAIL_MAX_DEFAULT
    )
    try:
        return max(0, int(raw if raw is not None else SHOP_IDENTICAL_FAIL_MAX_DEFAULT))
    except (TypeError, ValueError):
        return SHOP_IDENTICAL_FAIL_MAX_DEFAULT


def recover_stale_entregando_shop_orders(
    db: Any,
    steam_id: str,
    *,
    minutes: int | None = None,
) -> int:
    """Reabre pedidos shop/kit (incl. SeasonLand sp:) ENTREGANDO cujo claim expirou.

    Espelha custom_dino: ENTREGANDO → PENDENTE + last_error + retry_count++ + audit.
    Não toca item_type=custom_dino (rota própria).
    Fast-path: SELECT 1 LIMIT 1 antes do SELECT completo + UPDATE.
    """
    stale_minutes = (
        get_shop_stale_entregando_minutes() if minutes is None else max(0, int(minutes))
    )
    if stale_minutes <= 0:
        return 0
    cutoff = (_now() - timedelta(minutes=stale_minutes))
    if getattr(cutoff, "tzinfo", None) is not None:
        cutoff = cutoff.replace(tzinfo=None)
    now = _now()
    if getattr(now, "tzinfo", None) is not None:
        now_naive = now.replace(tzinfo=None)
    else:
        now_naive = now

    sid = str(steam_id)
    # Fast-path: maioria dos polls não tem ENTREGANDO stale.
    has_stale = db.execute(
        text(
            "SELECT 1 FROM orders "
            "WHERE steam_id = :sid AND status = 'ENTREGANDO' "
            "AND item_type != 'custom_dino' AND updated_at < :cutoff LIMIT 1"
        ),
        {"sid": sid, "cutoff": cutoff},
    ).fetchone()
    if not has_stale:
        return 0

    # Fetch ids for audit before update (SQLite/MySQL rowcount ok; audit needs detail).
    stale_rows = db.execute(
        text(
            "SELECT order_id, item_type, item_id, original_order_id FROM orders "
            "WHERE steam_id = :sid AND status = 'ENTREGANDO' "
            "AND item_type != 'custom_dino' AND updated_at < :cutoff"
        ),
        {"sid": sid, "cutoff": cutoff},
    ).fetchall()
    if not stale_rows:
        return 0

    result = db.execute(
        text(
            "UPDATE orders SET status = 'PENDENTE', updated_at = :now, "
            "last_error = :err, retry_count = retry_count + 1 "
            "WHERE steam_id = :sid AND status = 'ENTREGANDO' "
            "AND item_type != 'custom_dino' AND updated_at < :cutoff"
        ),
        {
            "now": now_naive if isinstance(now_naive, datetime) else now,
            "cutoff": cutoff,
            "sid": sid,
            "err": _STALE_ENTREGANDO_ERR,
        },
    )
    recovered = int(getattr(result, "rowcount", 0) or 0)
    if recovered <= 0:
        return 0

    # Commit ANTES do audit / force-release: sem isto o UPDATE era rollback
    # no finally do caller (pending_jobs usa force=True → rollback).
    db.commit()

    _invalidate_pending_delivery_cache(sid)
    _log(
        "shop_stale_entregando_recovered",
        severity="warning",
        steam_id=steam_id,
        recovered=recovered,
        minutes=stale_minutes,
    )
    for row in stale_rows:
        oid = str(row[0] or "")
        _audit_event(
            "shop_stale_entregando_recovered",
            severity="warning",
            source="web",
            actor_type="system",
            target_steam_id=sid,
            order_id=oid or None,
            item_type=str(row[1] or "") or None,
            item_id=str(row[2] or "") or None,
            status_before="ENTREGANDO",
            status_after="PENDENTE",
            message=_STALE_ENTREGANDO_ERR,
            original_order_id=str(row[3] or "") or None,
            stale_minutes=stale_minutes,
        )
    return recovered


def _pending_stale_scheduler_healthy() -> bool:
    """True se o recover ENTREGANDO periódico está de facto a correr."""
    if not _PENDING_STALE_SCHEDULER_OK:
        return False
    try:
        from pending_jobs import is_pending_stale_scheduler_alive

        return bool(is_pending_stale_scheduler_alive())
    except Exception:
        return False


def _maybe_recover_stale_on_claim(db: Any, steam_id: str) -> int:
    """Safety net: se o scheduler ~10s estiver morto, recover neste claim.

    Hot path feliz (scheduler vivo) NÃO chama recover — evita trabalho extra
    em cada poll do plugin. Chicken-egg / INLINE / crash da thread → recupera.
    """
    if _pending_stale_scheduler_healthy():
        return 0
    try:
        n = int(recover_stale_entregando_shop_orders(db, steam_id) or 0)
        if n:
            _log(
                "shop_stale_entregando_claim_fallback",
                severity="warning",
                steam_id=steam_id,
                recovered=n,
            )
        return n
    except Exception as exc:
        _log_error("claim_stale_fallback", steam_id=steam_id, error=str(exc))
        return 0


def _has_entregando_shop_orders(db: Any, steam_id: str) -> bool:
    """True se há ENTREGANDO (não custom_dino) — fila 'vazia' de PENDENTE é mentirosa."""
    try:
        row = db.execute(
            text(
                "SELECT 1 FROM orders WHERE steam_id = :sid AND status = 'ENTREGANDO' "
                "AND item_type != 'custom_dino' LIMIT 1"
            ),
            {"sid": str(steam_id)},
        ).fetchone()
        return row is not None
    except Exception:
        return False


@app.route("/api/pending/claim", methods=["POST"])
@api_key_required(allow_admin_session=False)
@limiter.limit("60 per minute")
def claim_pending_orders():
    """Reserva pedidos PENDENTE para entrega atômica (evita duplicar AddTimed).

    Hot path do CustomShop (claim-only, sem GET prévio). Cache de fila vazia
    evita DB+recover quando o jogador não tem pedidos (TTL curto).
    """
    if (err := _require_db()) is not None:
        return err
    body = request.get_json(force=True, silent=True) or {}
    steam_id = str(body.get("steam_id", "")).strip()
    raw_ids = body.get("order_ids") or []
    if not steam_id or not _is_valid_steamid64(steam_id):
        return jsonify({"ok": False, "error": "steam_id inválido"}), 400

    # order_ids explícitos: nunca short-circuit (claim pontual).
    targets_pre = (
        [str(x).strip() for x in raw_ids if str(x).strip()]
        if isinstance(raw_ids, list) and raw_ids
        else None
    )
    # Empty-cache só é seguro se o scheduler de stale está vivo — senão
    # ENTREGANDO órfão ficava escondido para sempre (claim nunca via DB).
    if (
        not targets_pre
        and _pending_empty_cache_hit(steam_id)
        and _pending_stale_scheduler_healthy()
    ):
        _record_public_cache_metric("pending_empty_hits")
        resp = _pending_items_json([])
        resp.headers["X-Pending-Cache"] = "EMPTY"
        return resp

    db = _get_db_session()
    if db is None:
        return jsonify({"ok": False, "error": "Database not available"}), 500
    claimed: list[dict[str, Any]] = []
    deferred_perm_syncs: list[dict[str, Any]] = []
    try:
        # recover_stale: scheduler ~10s; fallback no claim se scheduler morto.
        _maybe_recover_stale_on_claim(db, steam_id)
        targets = targets_pre
        q = db.query(Order).options(
            load_only(
                Order.order_id,
                Order.item_id,
                Order.amount,
                Order.item_type,
                Order.original_order_id,
                Order.status,
                Order.steam_id,
                Order.created_at,
            )
        ).filter(
            Order.steam_id == steam_id,
            Order.status == "PENDENTE",
            Order.item_type != "custom_dino",
        )
        if targets:
            q = q.filter(Order.order_id.in_(targets))
        pending = q.order_by(Order.created_at.asc()).all()

        # Fila PENDENTE vazia + ENTREGANDO stale: o scheduler pode estar
        # "alive" mas saltar recover (pool_busy / circuit) — claim devolvia
        # items=[] ("no pending deliveries") com UI ainda em ENTREGANDO.
        # Fast-path do recover (SELECT 1) é barato quando não há stale.
        if not pending and not targets:
            try:
                n_reopen = int(
                    recover_stale_entregando_shop_orders(db, steam_id) or 0
                )
                if n_reopen:
                    _log(
                        "shop_stale_entregando_claim_empty_reopen",
                        severity="warning",
                        steam_id=steam_id,
                        recovered=n_reopen,
                    )
                    pending = q.order_by(Order.created_at.asc()).all()
            except Exception as reopen_exc:
                _log_error(
                    "claim_stale_empty_reopen",
                    steam_id=steam_id,
                    error=str(reopen_exc),
                )

        now = _now()
        for order in pending:
            if _finalize_license_order_if_fulfilled(
                db, order, reason="claim_skip_already_licensed",
                deferred_perm_syncs=deferred_perm_syncs,
            ):
                continue
            updated = db.execute(
                text(
                    "UPDATE orders SET status = 'ENTREGANDO', updated_at = :now "
                    "WHERE order_id = :oid AND steam_id = :sid AND status = 'PENDENTE'"
                ),
                {"now": now, "oid": order.order_id, "sid": steam_id},
            )
            if int(getattr(updated, "rowcount", 0) or 0) <= 0:
                continue
            pending_item = _order_to_pending_item(order)
            try:
                from catalog_dino_audit_service import reserve_public_codes_for_order

                codes = reserve_public_codes_for_order(
                    db,
                    order_id=str(getattr(order, "order_id", "") or ""),
                    steam_id=steam_id,
                    item_type=str(getattr(order, "item_type", None) or "shop"),
                    item_id=str(pending_item.get("item_id") or getattr(order, "item_id", "") or ""),
                    amount=int(getattr(order, "amount", 1) or 1),
                    catalog=_peek_shop_config(),
                )
                if codes:
                    pending_item["public_codes"] = codes
            except Exception as code_exc:
                log.warning(
                    "catalog_dino reserve codes falhou order=%s: %s",
                    getattr(order, "order_id", ""),
                    code_exc,
                )
            claimed.append(pending_item)
        db.commit()
        if claimed:
            _invalidate_pending_delivery_cache(steam_id)
        elif _has_entregando_shop_orders(db, steam_id):
            # Há ENTREGANDO: NÃO cachear "vazio" — senão esconde recover futuro.
            _invalidate_pending_delivery_cache(steam_id)
        else:
            _mark_pending_empty_cached(steam_id)
        response = _pending_items_json(claimed)
        response.headers["X-Pending-Cache"] = "MISS"
    except Exception as exc:
        db.rollback()
        _log_error("claim_pending_orders", steam_id=steam_id, error=str(exc))
        return jsonify({"ok": False, "error": str(exc)}), 500
    finally:
        _release_db_session(db, force=True)

    _flush_deferred_license_perm_syncs(deferred_perm_syncs)
    return response


@app.route("/api/pending/batch", methods=["POST"])
@api_key_required(allow_admin_session=False)
@limiter.limit("30 per minute")
def pending_batch_status():
    """Consulta em lote: quais steam_ids têm fila (status, sem claim).

    Pensado para reduzir O(N) polls quando o plugin (C++) passar a enviar
    a lista de online duma vez. CustomShop actual continua claim-only por
    jogador — este endpoint é opt-in / forward-compatible.

    Body: {steam_ids: [...], include_items?: bool}
    """
    if (err := _require_db()) is not None:
        return err
    body = request.get_json(force=True, silent=True) or {}
    raw_ids = body.get("steam_ids") or []
    include_items = bool(body.get("include_items"))
    if not isinstance(raw_ids, list) or not raw_ids:
        return jsonify({"ok": False, "error": "steam_ids é obrigatório"}), 400

    steam_ids: list[str] = []
    seen: set[str] = set()
    for raw in raw_ids:
        sid = str(raw or "").strip()
        if not sid or sid in seen or not _is_valid_steamid64(sid):
            continue
        seen.add(sid)
        steam_ids.append(sid)
        if len(steam_ids) >= _PENDING_BATCH_MAX_STEAM_IDS:
            break
    if not steam_ids:
        return jsonify({"ok": False, "error": "nenhum steam_id válido"}), 400

    results: dict[str, Any] = {}
    need_db: list[str] = []
    for sid in steam_ids:
        if _pending_empty_cache_hit(sid):
            _record_public_cache_metric("pending_empty_hits")
            entry: dict[str, Any] = {"count": 0, "empty": True}
            if include_items:
                entry["items"] = []
            results[sid] = entry
        else:
            need_db.append(sid)

    if not need_db:
        return jsonify({
            "ok": True,
            "results": results,
            "note": (
                "batch status only — claim continua em POST /api/pending/claim; "
                "plugin C++ precisa de mudança para usar batch no poll online"
            ),
        })

    db = _get_db_session()
    if db is None:
        return jsonify({"ok": False, "error": "Database not available"}), 500
    try:
        rows = (
            db.query(Order)
            .options(
                load_only(
                    Order.order_id,
                    Order.item_id,
                    Order.amount,
                    Order.item_type,
                    Order.original_order_id,
                    Order.status,
                    Order.steam_id,
                )
            )
            .filter(
                Order.steam_id.in_(need_db),
                Order.status.in_(("PENDENTE", "ENTREGANDO")),
                Order.item_type != "custom_dino",
            )
            .all()
        )
        by_sid: dict[str, list[dict[str, Any]]] = {s: [] for s in need_db}
        for order in rows:
            by_sid.setdefault(str(order.steam_id), []).append(
                _order_to_pending_item(order)
            )
        for sid in need_db:
            items = by_sid.get(sid) or []
            if items:
                if include_items:
                    _pending_get_cache_set(sid, items)
                entry = {"count": len(items), "empty": False}
                if include_items:
                    entry["items"] = items
                results[sid] = entry
            else:
                _mark_pending_empty_cached(sid)
                entry = {"count": 0, "empty": True}
                if include_items:
                    entry["items"] = []
                results[sid] = entry
        return jsonify({
            "ok": True,
            "results": results,
            "note": (
                "batch status only — claim continua em POST /api/pending/claim; "
                "plugin C++ precisa de mudança para usar batch no poll online"
            ),
        })
    except Exception as exc:
        _log_error("pending_batch_status", error=str(exc))
        return jsonify({"ok": False, "error": str(exc)}), 500
    finally:
        _release_db_session(db)


@app.route("/api/pending/release", methods=["POST"])
@api_key_required(allow_admin_session=False)
@limiter.limit("60 per minute")
def release_pending_orders():
    """Reabre pedidos ENTREGANDO após falha na entrega pelo plugin.

    Body opcional: errors=[{order_id, fail_reason}] — após N falhas idênticas → ERRO.
    """
    if (err := _require_db()) is not None:
        return err
    body = request.get_json(force=True, silent=True) or {}
    steam_id = str(body.get("steam_id", "")).strip()
    raw_ids = body.get("order_ids") or []
    if not steam_id or not isinstance(raw_ids, list) or not raw_ids:
        return jsonify({"ok": False, "error": "steam_id e order_ids são obrigatórios"}), 400

    fail_by_oid: dict[str, str] = {}
    raw_errors = body.get("errors") or []
    if isinstance(raw_errors, list):
        for ent in raw_errors:
            if not isinstance(ent, dict):
                continue
            oid = str(ent.get("order_id") or "").strip()
            reason = str(ent.get("fail_reason") or ent.get("error") or "").strip()
            if oid and reason:
                fail_by_oid[oid] = reason

    db = _get_db_session()
    if db is None:
        return jsonify({"ok": False, "error": "Database not available"}), 500
    released: list[str] = []
    errored: list[str] = []
    fulfilled: list[str] = []
    deferred_perm_syncs: list[dict[str, Any]] = []
    fail_max = get_shop_identical_fail_max()
    try:
        now = _now()
        for raw_id in raw_ids:
            order_id = str(raw_id).strip()
            if not order_id:
                continue
            order = db.query(Order).filter(
                Order.steam_id == steam_id,
                Order.order_id == order_id,
                Order.status == "ENTREGANDO",
            ).first()
            if not order:
                continue
            if _finalize_license_order_if_fulfilled(
                db, order, reason="release_skip_already_licensed",
                deferred_perm_syncs=deferred_perm_syncs,
            ):
                fulfilled.append(order_id)
                continue

            fail_reason = fail_by_oid.get(order_id) or "delivery_failed"
            prev_err = str(order.last_error or "").strip()
            if prev_err == fail_reason:
                new_retry = int(order.retry_count or 0) + 1
            else:
                new_retry = 1

            to_erro = bool(fail_max > 0 and new_retry >= fail_max)
            new_status = "ERRO" if to_erro else "PENDENTE"
            updated = db.execute(
                text(
                    "UPDATE orders SET status = :st, updated_at = :now, "
                    "last_error = :err, retry_count = :rc "
                    "WHERE order_id = :oid AND steam_id = :sid AND status = 'ENTREGANDO'"
                ),
                {
                    "st": new_status,
                    "now": now,
                    "err": fail_reason,
                    "rc": new_retry,
                    "oid": order_id,
                    "sid": steam_id,
                },
            )
            if int(getattr(updated, "rowcount", 0) or 0) <= 0:
                continue
            if to_erro:
                errored.append(order_id)
                try:
                    from catalog_dino_audit_service import release_public_code_reservations

                    release_public_code_reservations(db, [order_id])
                except Exception:
                    pass
                _audit_event(
                    "shop_delivery_erro_after_identical_fails",
                    severity="error",
                    source="plugin",
                    actor_type="plugin",
                    target_steam_id=steam_id,
                    order_id=order_id,
                    item_type=order.item_type,
                    item_id=order.item_id,
                    status_before="ENTREGANDO",
                    status_after="ERRO",
                    message=(
                        f"Pedido em ERRO após {new_retry} falhas idênticas "
                        f"({fail_reason}) — staff: reenviar ou corrigir SKU"
                    ),
                    fail_reason=fail_reason,
                    retry_count=new_retry,
                    identical_fail_max=fail_max,
                    original_order_id=str(order.original_order_id or "") or None,
                )
            else:
                released.append(order_id)
                _invalidate_pending_delivery_cache(steam_id)
                _audit_event(
                    "shop_delivery_released",
                    severity="warning",
                    source="plugin",
                    actor_type="plugin",
                    target_steam_id=steam_id,
                    order_id=order_id,
                    item_type=order.item_type,
                    item_id=order.item_id,
                    status_before="ENTREGANDO",
                    status_after="PENDENTE",
                    message=f"Release após falha: {fail_reason}",
                    fail_reason=fail_reason,
                    retry_count=new_retry,
                    original_order_id=str(order.original_order_id or "") or None,
                )
        db.commit()
        payload = {
            "ok": True,
            "released": released,
            "errored": errored,
            "fulfilled": fulfilled,
        }
    except Exception as exc:
        db.rollback()
        _log_error("release_pending_orders", steam_id=steam_id, error=str(exc))
        return jsonify({"ok": False, "error": str(exc)}), 500
    finally:
        _release_db_session(db, force=True)

    _flush_deferred_license_perm_syncs(deferred_perm_syncs)
    return jsonify(payload)


@app.route("/api/pending/delivered", methods=["POST"])
@api_key_required(allow_admin_session=False)
@limiter.limit("30 per minute")
def mark_pending_delivered_batch():
    """Marca vários pedidos como entregues (CustomShop plugin)."""
    if (err := _require_db()) is not None:
        return err
    body = request.get_json(force=True, silent=True) or {}
    steam_id = str(body.get("steam_id", "")).strip()
    player_name = str(body.get("player_name", "")).strip()
    order_ids = body.get("order_ids") or []
    deliveries = body.get("deliveries") or []
    dino_records = body.get("dino_records") or []
    if not steam_id or not _is_valid_steamid64(steam_id):
        return jsonify({"ok": False, "error": "steam_id inválido"}), 400
    if not isinstance(order_ids, list) or not order_ids:
        return jsonify({"ok": False, "error": "order_ids é obrigatório"}), 400

    db = _get_db_session()
    if db is None:
        return jsonify({"ok": False, "error": "Database not available"}), 500
    delivered: list[str] = []
    catalog_dino_inserted = 0
    try:
        for raw_id in order_ids:
            order_id = str(raw_id).strip()
            if not order_id:
                continue
            order = db.query(Order).filter(
                Order.steam_id == steam_id,
                Order.order_id == order_id,
            ).first()
            if not order:
                continue
            if order.status not in ("PENDENTE", "ENTREGANDO"):
                continue
            before = order.status
            order.status = "ENTREGUE"
            order.last_error = None
            order.updated_at = _now()
            delivered.append(order_id)
            _ensure_license_entitlement_for_order(order, reason="post_delivery_repair")
            delivery_detail = next(
                (d for d in deliveries if isinstance(d, dict) and str(d.get("order_id", "")) == order_id),
                None,
            )
            _audit_event(
                "delivery_confirmed",
                source="plugin",
                actor_type="plugin",
                target_steam_id=steam_id,
                order_id=order_id,
                server_id=order.server_id,
                item_type=order.item_type,
                item_id=order.item_id,
                amount=order.amount,
                status_before=before,
                status_after="ENTREGUE",
                message=f"Plugin confirmou entrega de {order.item_id}",
                delivery=delivery_detail,
            )
        if isinstance(dino_records, list) and dino_records:
            try:
                from catalog_dino_audit_service import register_catalog_dino_records

                catalog_dino_inserted = register_catalog_dino_records(
                    db,
                    steam_id=steam_id,
                    dino_records=dino_records,
                    delivered_at=_now(),
                    catalog=_read_shop_config(),
                    player_name=player_name,
                )
            except Exception as audit_exc:
                log.warning(
                    "catalog_dino_audit register falhou steam=%s: %s",
                    steam_id,
                    audit_exc,
                )
        db.commit()
        _audit_event(
            "orders_marked_delivered",
            source="plugin",
            actor_type="plugin",
            target_steam_id=steam_id,
            message=f"{len(delivered)} pedido(s) marcado(s) ENTREGUE",
            count=len(delivered),
            order_ids=delivered,
            catalog_dino_inserted=catalog_dino_inserted,
        )
        return jsonify({
            "ok": True,
            "delivered": delivered,
            "catalog_dino_inserted": catalog_dino_inserted,
        })
    except Exception as exc:
        db.rollback()
        _log_error("mark_pending_delivered_batch", steam_id=steam_id, error=str(exc))
        return jsonify({"ok": False, "error": str(exc)}), 500
    finally:
        _release_db_session(db)


@app.route("/api/pending/<steam_id>/<order_id>", methods=["POST"])
@api_key_required(allow_admin_session=False)
@limiter.limit("30 per minute")
def mark_pending_delivered(steam_id: str, order_id: str):
    """Mark a pending order as delivered (called by CustomShop plugin)."""
    if (err := _require_db()) is not None:
        return err
    db = _get_db_session()
    if db is None:
        return jsonify({"ok": False, "error": "Database not available"}), 500
    try:
        order = db.query(Order).filter(
            Order.steam_id == steam_id,
            Order.order_id == order_id
        ).first()
        if not order:
            return jsonify({"ok": False, "error": "Order not found"}), 404
        order.status = "ENTREGUE"
        order.updated_at = _now()
        db.commit()
        _log("order_marked_delivered", order_id=order_id, steam_id=steam_id)
        return jsonify({"ok": True})
    except Exception as exc:
        _log_error("mark_pending_delivered", order_id=order_id, steam_id=steam_id, error=str(exc))
        return jsonify({"ok": False, "error": str(exc)}), 500
    finally:
        _release_db_session(db)


# Ã¢â€â‚¬Ã¢â€â‚¬ Auth routes Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬

def _web_build_id() -> str:
    """Versão do app para cache-bust de assets estáticos (?v=)."""
    rel = _get_project_release()
    v = str(rel.get("version") or "").strip()
    return v or "dev"


@app.route("/")
def index():
    static_dir = Path(app.static_folder or "static")
    html_path = static_dir / "index.html"
    html = html_path.read_text(encoding="utf-8")
    build = _web_build_id()
    html = html.replace("__WEB_BUILD__", build)
    if _local_preview_enabled():
        html = html.replace("<body>", '<body class="local-preview">', 1)
    resp = make_response(html)
    resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    resp.headers["Pragma"] = "no-cache"
    resp.headers["Expires"] = "0"
    return resp


@app.route("/static/<path:filename>", methods=["GET", "HEAD"])
def legacy_static_prefix(filename: str):
    """Serve caminhos /static/... legados além dos assets servidos na raiz."""
    return app.send_static_file(filename)



@app.route("/<path:frontend_path>", methods=["GET", "HEAD"])
def frontend_spa_fallback(frontend_path: str):
    if frontend_path.startswith("api/"):
        return jsonify({
            "ok": False,
            "error": "Endpoint não encontrado. Atualize a loja web se o erro persistir.",
        }), 404
    if "." in Path(frontend_path).name:
        return "Not Found", 404
    return index()

@app.route("/dinos200")
@app.route("/dinos-200")
@app.route("/dinos_200")
@app.route("/loja/dinos200")
@app.route("/catalogo/dinos200")
def legacy_dinos200_redirect():
    """URLs antigas da aba “Dinos 200” → Dinos com filtro de nível 200 (SPA lê ?tab=&nivel=)."""
    from dino_levels import LEGACY_DINOS200_LEVEL

    return redirect(f"/?tab=dinos&nivel={LEGACY_DINOS200_LEVEL}", code=301)


@app.route("/manifest.webmanifest")
def pwa_manifest():
    resp = make_response(app.send_static_file("manifest.webmanifest"))
    resp.headers["Content-Type"] = "application/manifest+json"
    resp.headers["Cache-Control"] = "no-cache"
    return resp


@app.route("/service-worker.js")
def pwa_service_worker():
    resp = make_response(app.send_static_file("service-worker.js"))
    resp.headers["Content-Type"] = "application/javascript; charset=utf-8"
    resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    resp.headers["Service-Worker-Allowed"] = "/"
    return resp


@app.route("/api/auth/login", methods=["GET"])
def auth_login():
    base = _build_base_url()
    params = {
        "openid.ns": "http://specs.openid.net/auth/2.0",
        "openid.mode": "checkid_setup",
        "openid.claimed_id": "http://specs.openid.net/auth/2.0/identifier_select",
        "openid.identity": "http://specs.openid.net/auth/2.0/identifier_select",
        "openid.return_to": f"{base}/api/auth/callback",
        "openid.realm": base,
    }
    return redirect(f"{_STEAM_OPENID_URL}?{urllib.parse.urlencode(params)}")


@app.route("/api/auth/callback", methods=["GET"])
def auth_callback():
    qp = {k: v for k, v in request.args.items()}
    if qp.get("openid.mode", "") != "id_res":
        return redirect("/")

    steam_id = _extract_steam_id_from_claimed_id(qp.get("openid.claimed_id", ""))
    if not steam_id:
        return redirect("/")

    try:
        valid = _verify_steam_openid(qp)
    except Exception:
        valid = False
    if not valid:
        return redirect("/")

    session.permanent = True
    session["steam_id"] = steam_id
    _touch_store_user_login(steam_id)
    _log("auth_login", steam_id=steam_id, is_admin=_is_admin_steamid(steam_id))
    return redirect("/")


@app.route("/api/auth/logout", methods=["POST"])
def auth_logout():
    steam_id = _steam_id_from_session()
    session.pop("steam_id", None)
    _log("auth_logout", steam_id=steam_id)
    return jsonify({"ok": True})


def _kick_db_health_ping_if_stale() -> None:
    """Dispara ping SELECT 1 em background — resposta de /api/health nunca espera."""
    if not _db_ready() or _SessionLocal is None:
        _HEALTH_DB_CACHE["reachable"] = False
        _HEALTH_DB_CACHE["checked_at"] = time.monotonic()
        return
    now = time.monotonic()
    if now - float(_HEALTH_DB_CACHE.get("checked_at") or 0) < _HEALTH_DB_CACHE_TTL:
        return
    if _HEALTH_DB_CACHE.get("ping_inflight"):
        return
    _HEALTH_DB_CACHE["ping_inflight"] = True

    def _worker() -> None:
        reachable = False
        done = threading.Event()

        def _ping() -> None:
            nonlocal reachable
            try:
                db = _SessionLocal()
                try:
                    db.execute(text("SELECT 1")).fetchone()
                    reachable = True
                finally:
                    _release_db_session(db)
            except Exception:
                reachable = False
            finally:
                done.set()

        threading.Thread(target=_ping, name="arkshop-db-ping", daemon=True).start()
        if not done.wait(_HEALTH_DB_PING_TIMEOUT):
            log.debug("DB health ping timeout (%ss)", _HEALTH_DB_PING_TIMEOUT)
        _HEALTH_DB_CACHE["reachable"] = reachable
        _HEALTH_DB_CACHE["checked_at"] = time.monotonic()
        _HEALTH_DB_CACHE["ping_inflight"] = False

    threading.Thread(target=_worker, name="arkshop-db-health", daemon=True).start()


@app.route("/api/health", methods=["GET"])
@limiter.limit("300 per minute; 10000 per hour", override_defaults=True)
def health_check():
    """Ping leve — zero I/O bloqueante; db_reachable vem de cache em background."""
    if _db_ready():
        _kick_db_health_ping_if_stale()
    return jsonify({
        "ok": True,
        "db_configured": _db_ready(),
        "db_reachable": _HEALTH_DB_CACHE.get("reachable") if _db_ready() else None,
        "steam_api_configured": _steam_api_key_configured(),
        "version": _get_project_release().get("version", ""),
        "db_circuit": circuit_status() if _db_ready() else None,
    })


@app.route("/api/admin/diagnostics/database", methods=["GET"])
@admin_required
@limiter.limit("30 per minute")
def admin_diagnostics_database():
    """Probe admin-only — prova connect_ms / pool_wait_ms / query_ms no host.

    Não-destrutivo: SELECT 1, pool stats, fresh connect, slow fingerprints.
    Com DB vazio, se timeouts persistirem: olhe fresh_connect_ms e pool_wait_*.
    """
    if not _db_ready() or _ENGINE is None or _SessionLocal is None:
        return jsonify({"ok": False, "error": "db_not_configured"}), 503
    result = probe_database(
        _ENGINE,
        _SessionLocal,
        safe_db_fields=_safe_db_log_fields,
        active_url=_ACTIVE_DATABASE_URL,
        connect_args=_DB_CONNECT_ARGS or None,
    )
    pool_cfg = resolve_pool_settings()
    http_cfg = _resolve_http_threads(pool_size=pool_cfg["pool_size"])
    result["config"] = {
        "pool_size": pool_cfg["pool_size"],
        "max_overflow": pool_cfg["max_overflow"],
        "pool_timeout": pool_cfg["pool_timeout"],
        "pool_recycle": pool_cfg["pool_recycle"],
        "read_timeout": _DB_CONNECT_ARGS.get("read_timeout"),
        "write_timeout": _DB_CONNECT_ARGS.get("write_timeout"),
        "connect_timeout": _DB_CONNECT_ARGS.get("connect_timeout"),
        "http_threads": http_cfg["threads"],
        "http_threads_source": http_cfg["source"],
        "http_workers_formula": http_cfg["workers_formula"],
    }
    return jsonify(result)


def _build_auth_me_payload(*, db: Any | None = None) -> dict[str, Any]:
    """Monta o payload de /api/auth/me (reutilizado pelo bootstrap agregado).

    Com `db` partilhado (bootstrap): 1 sessão para persona + regulamento + ban.
    Sem `db`: abre sessões próprias (path /api/auth/me isolado).
    """
    steam_id = _steam_id_from_session()
    if not steam_id:
        return {
            "authenticated": False,
            "is_admin": False,
            "is_support": False,
            "can_manage_tickets": False,
            "local_preview": _local_preview_enabled(),
            "steam_id": None,
            "steam_persona": None,
            "display_name": None,
            "needs_display_name": False,
            "market_display_name": None,
            "needs_regulamento_accept": False,
            "regulamento_version_current": None,
            "regulamento_version_accepted": None,
        }
    file_admins = _load_admin_steamids_from_file()
    is_admin = steam_id in file_admins
    # Timeout curto — cache de admins costuma bater; não segurar bootstrap 1.5s+.
    admin_db_timeout = 0.4 if db is not None else 1.5
    if not is_admin and _db_ready():
        if db is not None:
            # Bootstrap: reutiliza a sessão partilhada — evita 2.º checkout do pool.
            try:
                is_admin = db.get(ShopAdmin, steam_id) is not None
            except Exception:
                is_admin = False
        else:
            is_admin = steam_id in _load_admin_steamids(db_timeout=admin_db_timeout)
    if is_admin:
        is_support = False
    elif db is not None and _db_ready():
        try:
            is_support = db.get(ShopSupport, steam_id) is not None
        except Exception:
            is_support = False
    else:
        is_support = steam_id in _load_support_steamids(db_timeout=admin_db_timeout)
    can_manage_tickets = is_admin or is_support
    payload: dict[str, Any] = {
        "authenticated": True,
        "is_admin": is_admin,
        "is_support": is_support,
        "can_manage_tickets": can_manage_tickets,
        "local_preview": _local_preview_enabled(),
        "steam_id": steam_id,
    }
    owns_session = db is None and _db_ready()
    if owns_session:
        db = _SessionLocal()
    try:
        payload.update(_auth_display_name_fields(steam_id, is_admin, db=db))
        if db is not None:
            payload.update(_auth_regulamento_fields(steam_id, db=db))
        else:
            payload.update(_auth_regulamento_fields_offline())
        if not is_admin:
            payload.update(_store_user_blocked_fields(steam_id, db=db if db is not None else None))
    finally:
        if owns_session:
            _release_db_session(db)
    return payload


@app.route("/api/auth/me", methods=["GET"])
@limiter.limit("120 per minute; 3000 per hour", override_defaults=True)
def auth_me():
    return jsonify(_build_auth_me_payload())


# Ã¢â€â‚¬Ã¢â€â‚¬ Settings routes Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬

@app.route("/api/settings", methods=["GET"])
@admin_required
def get_settings():
    """Configs do sistema — cache curto 5–15s (Fase 4). Sem DB no path típico."""
    cached = _ttl_cache.system_config.get("settings")
    if cached is not None:
        resp = jsonify(cached)
        resp.headers["X-Short-Cache"] = "HIT"
        return resp

    s = _load_settings()
    safe = {k: v for k, v in s.items() if k not in ("rcon_password", "db_password", "mp_access_token", "mp_webhook_secret", "steam_api_key", "ticket_discord_token", "server_agent_token")}
    safe["rcon_password_set"] = bool(s.get("rcon_password"))
    safe["db_password_set"] = bool(s.get("db_password"))
    safe["mp_access_token_set"] = bool(_get_mp_access_token())
    safe["mp_webhook_secret_set"] = bool(_get_mp_webhook_secret())
    safe["steam_api_key_set"] = bool(_get_steam_api_key())
    safe["ticket_discord_token_set"] = bool(s.get("ticket_discord_token"))
    safe["server_agent_token_set"] = bool(s.get("server_agent_token"))
    safe["pix_enabled"] = _pix_enabled()
    safe["card_enabled"] = _payments_enabled()
    safe["paypal_enabled"] = _paypal_enabled()
    safe["paypal_qr_url"] = _paypal_qr_url()
    safe["paypal_instructions"] = _paypal_instructions()
    safe["boleto_mp_enabled"] = bool(s.get("boleto_mp_enabled"))
    safe["boleto_manual_enabled"] = _boleto_manual_enabled()
    safe["boleto_manual_instructions"] = _boleto_manual_instructions()
    safe["boleto_mp_available"] = _boleto_mp_enabled()
    safe["mp_sandbox"] = _mp_sandbox()
    safe["point_packages"] = _load_point_packages()
    safe["db_configured"] = _db_ready()
    safe["db_from_env"] = bool(_DATABASE_URL)
    _ttl_cache.system_config.set("settings", safe)
    resp = jsonify(safe)
    resp.headers["X-Short-Cache"] = "MISS"
    return resp


@app.route("/api/settings", methods=["POST"])
@admin_required
def save_settings():
    body = request.get_json(force=True)
    s = _load_settings()
    for key in (
        "catalog_path",
        "config_path",
        "rcon_host",
        "rcon_port",
        "delivery_command_template",
        "delivery_mode",
        "server_id",
        "retry_max_attempts",
        "shop_stale_entregando_minutes",
        "shop_identical_fail_max",
        "database_url",
        "db_host",
        "db_port",
        "db_name",
        "db_user",
        "ticket_discord_enabled",
        "ticket_discord_channel_id",
        "ticket_discord_token",
        "discord_validation_channel_id",
        "discord_validation_role_id",
        "discord_engagement_guild_id",
        "discord_engagement_text_channel_ids",
        "discord_engagement_voice_reward",
        "discord_engagement_voice_interval_minutes",
        "discord_engagement_voice_daily_cap",
        "discord_engagement_text_reward",
        "discord_engagement_text_daily_cap",
        "discord_engagement_text_min_chars",
        "discord_engagement_text_cooldown_minutes",
        "point_packages",
        "mp_sandbox",
        "public_ip",
        "join_host",
        "lottery_enabled",
        "teams_enabled",
        "event_hunt_enabled",
        "teams_max_members",
        "teams_amber_bonus_pp",
        "teams_amber_bonus_cap",
        "teams_lottery_shortfall_refund",
        "teams_lottery_post_confirm_policy",
        "teams_founding_fee",
        "teams_lottery_numbers_per_member",
        "teams_warehouse_cap_default",
        "teams_warehouse_caps",
        "teams_marco_preview_ttl_sec",
        "teams_max_special_roles",
        "teams_rename_cooldown_hours",
        "teams_rename_cost_amber",
        "teams_market_split_sender_pct",
        "teams_ranking_prizes_enabled",
        "teams_ranking_prize_1",
        "teams_ranking_prize_2",
        "teams_ranking_prize_3",
        "custom_dino_enabled",
        "custom_dino_require_ticket",
        "custom_dino_ground_fallback",
        "custom_dino_spawn_exact",
        "custom_dino_level_max",
        "dino_lab_block_debug",
        "dino_order_enabled",
        "dino_order_alpha",
        "dino_order_beta",
        "dino_order_delta_uniform",
        "dino_order_delta_base",
        "dino_order_delta_region",
        "dino_order_kappa",
        "dino_order_absolute_max",
        "dino_order_auto_approve_max",
        "paypal_enabled",
        "paypal_instructions",
        "paypal_qr_path",
        "boleto_mp_enabled",
        "boleto_manual_enabled",
        "boleto_manual_instructions",
    ):
        if key in body:
            s[key] = body[key]
    if "custom_dino_level_max" in body:
        try:
            s["custom_dino_level_max"] = max(0, int(body["custom_dino_level_max"]))
        except (TypeError, ValueError):
            s["custom_dino_level_max"] = 0
    if "rcon_password" in body and body["rcon_password"] != "":
        s["rcon_password"] = body["rcon_password"]
    if "db_password" in body and body["db_password"] != "":
        s["db_password"] = body["db_password"]
    if "mp_access_token" in body and body["mp_access_token"] != "":
        s["mp_access_token"] = body["mp_access_token"]
    if "mp_webhook_secret" in body and body["mp_webhook_secret"] != "":
        s["mp_webhook_secret"] = body["mp_webhook_secret"]
    if "steam_api_key" in body and body["steam_api_key"] != "":
        s["steam_api_key"] = body["steam_api_key"]
    if "ticket_discord_token" in body and body["ticket_discord_token"] != "":
        s["ticket_discord_token"] = str(body["ticket_discord_token"]).strip()
    point_packages_sync_errors: list[dict[str, str]] = []
    if "point_packages" in body:
        s["point_packages"] = _normalize_point_packages(body["point_packages"])
    # Compatibilidade: catálogo mestre sempre sincronizado entre catalog_path e config_path.
    if "catalog_path" in body or "config_path" in body:
        chosen_path = str(
            body.get("catalog_path")
            or body.get("config_path")
            or s.get("catalog_path")
            or s.get("config_path")
            or ""
        ).strip()
        resolved = _resolve_settings_catalog_path(chosen_path)
        s["catalog_path"] = resolved
        s["config_path"] = resolved
    _save_settings(s)

    if "point_packages" in body:
        _written, point_packages_sync_errors = _persist_point_packages_to_catalog(
            s["point_packages"],
            s,
        )
        if point_packages_sync_errors:
            _log_error(
                "point_packages_sync",
                admin=_steam_id_from_session(),
                errors=point_packages_sync_errors,
            )

    reconnect_error = None
    try:
        _configure_database(_resolve_database_url(s))
    except Exception as exc:
        reconnect_error = str(exc)

    _log("settings_saved", admin=_steam_id_from_session(), db_ok=_db_ready())
    ok = reconnect_error is None and not point_packages_sync_errors
    error = reconnect_error
    if not error and point_packages_sync_errors:
        error = point_packages_sync_errors[0].get("error") or "Falha ao gravar PointPackages no catálogo"
    return jsonify({
        "ok": ok,
        "db_configured": _db_ready(),
        "db_from_env": bool(_DATABASE_URL),
        "error": error,
        "point_packages_sync_errors": point_packages_sync_errors or None,
    }), 200 if ok else 500


# Ã¢â€â‚¬Ã¢â€â‚¬ Servers routes Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬

@app.route("/api/servers", methods=["GET"])
@admin_required
def get_servers():
    """Lista servidores — cache curto 5–15s (Fase 4)."""
    cached = _ttl_cache.servers_status.get("list")
    if cached is not None:
        resp = jsonify(cached)
        resp.headers["X-Short-Cache"] = "HIT"
        return resp

    servers = _load_servers()
    safe = []
    for s in servers:
        entry = {k: v for k, v in s.items() if k not in ("rcon_password",)}
        entry["rcon_password_set"] = bool(s.get("rcon_password"))
        safe.append(entry)
    payload = {"ok": True, "items": safe}
    _ttl_cache.servers_status.set("list", payload)
    resp = jsonify(payload)
    resp.headers["X-Short-Cache"] = "MISS"
    return resp


@app.route("/api/servers", methods=["POST"])
@admin_required
def upsert_server():
    body = request.get_json(force=True)
    server_id = str(body.get("server_id", "")).strip()
    if not server_id:
        return jsonify({"ok": False, "error": "server_id é obrigatório"}), 400

    servers = _load_servers()
    entry: dict[str, Any] = {
        "server_id": server_id,
        "label": str(body.get("label", server_id)).strip(),
        "plugin_config_path": str(body.get("plugin_config_path") or "").strip(),
        "retry_max_attempts": int(body.get("retry_max_attempts", 10)),
        "show_on_home": body.get("show_on_home", True) is not False,
    }
    for key in (
        "rcon_host",
        "rcon_port",
        "rcon_password",
        "delivery_command_template",
        "delivery_mode",
        "join_host",
        "game_host",
        "game_port",
        "public_ip",
        "server_map",
        "query_port",
        "machine_label",
    ):
        if key in body and body[key] not in (None, ""):
            entry[key] = body[key]

    for existing in servers:
        if existing.get("server_id") == server_id:
            if not entry["plugin_config_path"]:
                entry["plugin_config_path"] = str(existing.get("plugin_config_path") or "").strip()
            for key in (
                "rcon_host",
                "rcon_port",
                "rcon_password",
                "delivery_command_template",
                "delivery_mode",
                "arkland_ref",
                "managed_by",
                "join_host",
                "game_host",
                "game_port",
                "public_ip",
                "server_map",
                "query_port",
                "machine_label",
            ):
                if key not in entry and existing.get(key) not in (None, ""):
                    entry[key] = existing[key]
            break

    replaced = False
    for idx, s in enumerate(servers):
        if s.get("server_id") == server_id:
            servers[idx] = entry
            replaced = True
            break
    if not replaced:
        servers.append(entry)

    _save_servers(servers)
    _log("server_upserted", server_id=server_id, admin=_steam_id_from_session())
    return jsonify({"ok": True, "updated": replaced})


@app.route("/api/servers/<server_id>", methods=["DELETE"])
@admin_required
def delete_server(server_id: str):
    server_id = server_id.strip()
    servers = _load_servers()
    kept = [s for s in servers if s.get("server_id") != server_id]
    _save_servers(kept)
    _log("server_deleted", server_id=server_id, admin=_steam_id_from_session())
    return jsonify({"ok": True, "removed": len(servers) - len(kept)})


@app.route("/api/servers/connect-status", methods=["GET"])
@admin_required
def servers_connect_status():
    """Diagnóstico admin: botões Jogar/Copiar IP — cache curto 5–15s (Fase 4)."""
    cached = _ttl_cache.servers_status.get("connect_status")
    if cached is not None:
        resp = jsonify(cached)
        resp.headers["X-Short-Cache"] = "HIT"
        return resp

    settings = _load_settings()
    items = [diagnose_server_connect(srv, settings) for srv in _load_servers()]
    visible = sum(1 for i in items if i.get("show_on_home"))
    connectable = sum(1 for i in items if i.get("can_connect"))
    payload = {
        "ok": True,
        "summary": {
            "total": len(items),
            "visible_on_home": visible,
            "connectable": connectable,
            "settings_join_host": str(settings.get("join_host") or ""),
            "settings_public_ip": str(settings.get("public_ip") or ""),
        },
        "items": items,
    }
    _ttl_cache.servers_status.set("connect_status", payload)
    resp = jsonify(payload)
    resp.headers["X-Short-Cache"] = "MISS"
    return resp


@app.route("/api/servers/runtime-status", methods=["POST"])
@api_key_required(allow_admin_session=False)
def servers_runtime_status_push():
    """TEK envia PARADO/INICIANDO/ATUALIZANDO/ONLINE por server_id (home pública)."""
    body = request.get_json(silent=True) or {}
    items = body.get("servers")
    if not isinstance(items, list):
        return jsonify({"ok": False, "error": "servers[] obrigatório"}), 400
    n = upsert_statuses(items)
    try:
        _invalidate_public_home_cache()
    except Exception:
        pass
    return jsonify({"ok": True, "updated": n})


@app.route("/api/public/server-status", methods=["GET"])
def public_server_status():
    """Status público leve para refresh da home (sem rebuild completo)."""
    by_id = get_all_statuses(max_age_s=600.0)
    from src.server_config_snapshot import snapshot_public_view

    public_servers = [
        srv for srv in _load_servers(decrypt_secrets=False)
        if isinstance(srv, dict)
        and str(srv.get("server_id") or "").strip()
        and srv.get("show_on_home", True) is not False
    ]
    server_ids = {str(srv.get("server_id") or "").strip() for srv in public_servers}
    rows = []
    for srv in sorted(public_servers, key=lambda item: str(item.get("server_id") or "").casefold()):
        sid = str(srv.get("server_id") or "").strip()
        runtime = by_id.get(sid, {})
        raw_snapshot = srv.get("config_snapshot")
        rows.append({
            "server_id": sid,
            "label": str(srv.get("label") or sid),
            "status": runtime.get("status") or "",
            "listing_status": runtime.get("listing_status") or "",
            "status_detail": runtime.get("status_detail") or "",
            "display_name": runtime.get("display_name") or srv.get("label") or "",
            "updated_at": runtime.get("updated_at") or "",
            "players": runtime.get("players"),
            "max_players": runtime.get("max_players"),
            "config": snapshot_public_view(raw_snapshot) if isinstance(raw_snapshot, dict) else None,
        })
    # Preserve runtime-only rows for compatibility with existing status consumers.
    for sid, runtime in sorted(by_id.items()):
        if sid in server_ids:
            continue
        rows.append({
            "server_id": sid,
            "status": runtime.get("status"),
            "listing_status": runtime.get("listing_status") or "",
            "status_detail": runtime.get("status_detail") or "",
            "display_name": runtime.get("display_name") or "",
            "updated_at": runtime.get("updated_at") or "",
            "players": runtime.get("players"),
            "max_players": runtime.get("max_players"),
            "config": None,
        })
    return jsonify({
        "ok": True,
        "servers": rows,
    })


_PUBLIC_ONLINE_PLAYERS_LOCK = threading.Lock()
_PUBLIC_ONLINE_PLAYERS_CACHE: dict[str, Any] = {"fetched_at": 0.0, "payload": None}


def _public_online_players_snapshot() -> dict[str, Any]:
    """Cached public view of connected character names, without account IDs."""
    now = time.monotonic()
    with _PUBLIC_ONLINE_PLAYERS_LOCK:
        cached = _PUBLIC_ONLINE_PLAYERS_CACHE.get("payload")
        if cached is not None and now - float(_PUBLIC_ONLINE_PLAYERS_CACHE.get("fetched_at") or 0.0) < 30.0:
            return cached

        targets = [s for s in _load_servers() if isinstance(s, dict) and str(s.get("server_id") or "").strip()]

        def query_server(server: dict[str, Any]) -> dict[str, Any]:
            server_id = str(server.get("server_id") or "").strip()
            label = str(server.get("label") or server_id)
            cfg = _get_server_settings(server_id)
            try:
                port = int(server.get("rcon_port") or cfg.get("rcon_port") or 27020)
            except (TypeError, ValueError):
                port = 27020
            password = sanitize_rcon_password(str(server.get("rcon_password") or cfg.get("rcon_password") or ""))
            if not password:
                return {"server_id": server_id, "label": label, "status": "unavailable", "players": []}

            last_error: BaseException | None = None
            for host in _rcon_hosts_to_try(server, cfg):
                try:
                    response = _rcon_command(host, port, password, "ListPlayers", timeout=6.0, connect_retries=1)
                    # Nicknames are public in this list; SteamIDs and raw RCON output are never returned.
                    players = [
                        {"name": str(p.get("name") or "Jogador")[:48]}
                        for p in _parse_agent_list_players(response)
                    ]
                    return {"server_id": server_id, "label": label, "status": "online", "players": players}
                except Exception as exc:
                    last_error = exc
            reason = _classify_rcon_error(last_error or "falha RCON")
            return {"server_id": server_id, "label": label, "status": "offline" if reason == "refused" else "unavailable", "players": []}

        results: list[dict[str, Any]] = []
        if targets:
            with ThreadPoolExecutor(max_workers=min(8, len(targets)), thread_name_prefix="public-online") as pool:
                futures = [pool.submit(query_server, server) for server in targets]
                for future in as_completed(futures):
                    try:
                        results.append(future.result())
                    except Exception as exc:
                        log.warning("public online players query failed: %s", exc)
        results.sort(key=lambda item: str(item.get("label") or "").casefold())
        payload = {
            "ok": True,
            "updated_at": datetime.now(UTC).isoformat(),
            "servers": results,
        }
        _PUBLIC_ONLINE_PLAYERS_CACHE.update({"fetched_at": time.monotonic(), "payload": payload})
        return payload


@app.route("/api/public/online-players", methods=["GET"])
@limiter.limit("30 per minute")
def public_online_players():
    return jsonify(_public_online_players_snapshot())


@app.route("/api/admin/map-members/online", methods=["GET"])
@admin_required
@limiter.limit("6 per minute")
def admin_map_members_online():
    """Lista nomes conectados por mapa via RCON, sem persistir dados de jogador."""
    settings = _load_settings()
    targets = [s for s in _load_servers() if isinstance(s, dict) and str(s.get("server_id") or "").strip()]

    def query_server(server: dict[str, Any]) -> dict[str, Any]:
        server_id = str(server.get("server_id") or "").strip()
        label = str(server.get("label") or server_id)
        cfg = _get_server_settings(server_id)
        try:
            port = int(server.get("rcon_port") or cfg.get("rcon_port") or 27020)
        except (TypeError, ValueError):
            port = 27020
        password = sanitize_rcon_password(str(server.get("rcon_password") or cfg.get("rcon_password") or ""))
        if not password:
            return {"server_id": server_id, "label": label, "status": "unavailable", "players": [], "error": "Senha RCON não configurada."}

        last_error: BaseException | None = None
        for host in _rcon_hosts_to_try(server, cfg):
            try:
                response = _rcon_command(host, port, password, "ListPlayers", timeout=8.0, connect_retries=1)
                return {
                    "server_id": server_id,
                    "label": label,
                    "status": "online",
                    "players": _parse_agent_list_players(response),
                }
            except Exception as exc:
                last_error = exc

        reason = _classify_rcon_error(last_error or "falha RCON")
        if reason == "refused":
            status, error = "offline", "Servidor offline ou RCON recusou a conexão."
        elif reason == "auth_fail":
            status, error = "unavailable", "Autenticação RCON recusada; confira a senha configurada."
        elif reason == "timeout":
            status, error = "unavailable", "Tempo de resposta RCON excedido."
        else:
            status, error = "unavailable", "Não foi possível consultar o RCON deste mapa."
        return {"server_id": server_id, "label": label, "status": status, "players": [], "error": error}

    results: list[dict[str, Any]] = []
    if targets:
        with ThreadPoolExecutor(max_workers=min(8, len(targets)), thread_name_prefix="map-online") as pool:
            futures = [pool.submit(query_server, server) for server in targets]
            for future in as_completed(futures):
                try:
                    results.append(future.result())
                except Exception as exc:
                    log.warning("map-members online query failed: %s", exc)
    results.sort(key=lambda item: str(item.get("label") or item.get("server_id") or "").casefold())
    return jsonify({"ok": True, "updated_at": datetime.now(UTC).isoformat(), "servers": results})


@app.route("/api/admin/command-center/audit", methods=["POST"])
@admin_required
@limiter.limit("120 per hour")
def admin_command_center_audit():
    """Audita intenção de cópia sem registrar argumentos nem executar RCON."""
    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        return jsonify({"ok": False, "error": "JSON inválido"}), 400
    command_name = str(body.get("command_name") or "").strip()
    server_id = str(body.get("server_id") or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_. -]{1,100}", command_name):
        return jsonify({"ok": False, "error": "Nome de comando inválido"}), 400
    if server_id and not any(
        str(server.get("server_id") or "").strip() == server_id
        for server in _load_servers(decrypt_secrets=False)
        if isinstance(server, dict)
    ):
        return jsonify({"ok": False, "error": "Mapa não encontrado"}), 404
    _log(
        "admin_command_copied",
        admin=_steam_id_from_session(),
        command=command_name,
        server_id=server_id or None,
    )
    return jsonify({"ok": True})


@app.route("/api/servers/sync", methods=["POST"])
@api_key_required(allow_admin_session=False)
def sync_servers_from_client():
    """Recebe cadastro de servidores de uma máquina cliente (modo cross / multi-host)."""
    body = request.get_json(force=True, silent=True) or {}
    machine_label = str(body.get("machine_label") or "").strip()
    if not machine_label:
        return jsonify({"ok": False, "error": "machine_label é obrigatório"}), 400

    raw_servers = body.get("servers") or []
    if not isinstance(raw_servers, list):
        return jsonify({"ok": False, "error": "servers deve ser uma lista"}), 400

    active_refs = {
        str(r).strip()
        for r in (body.get("active_refs") or [])
        if str(r).strip()
    }

    servers = _load_servers()
    by_id: dict[str, Any] = {}
    for s in servers:
        if not isinstance(s, dict):
            continue
        sid = str(s.get("server_id", "")).strip()
        if sid:
            by_id[sid] = s

    incoming: list[dict[str, Any]] = []
    for raw in raw_servers:
        if not isinstance(raw, dict):
            continue
        sid = str(raw.get("server_id", "")).strip()
        if not sid:
            continue
        entry = {
            k: v
            for k, v in raw.items()
            if k in (
                "server_id", "label", "rcon_host", "rcon_port", "rcon_password",
                "delivery_mode", "machine_label", "plugin_config_path",
                "arkland_ref", "show_on_home", "retry_max_attempts",
                "delivery_command_template", "config_snapshot",
                "join_host", "game_host", "game_port", "public_ip",
                "server_map", "query_port",
            ) and v not in (None, "")
        }
        entry["server_id"] = sid
        entry["machine_label"] = machine_label
        entry.setdefault("show_on_home", True)
        if raw.get("arkland_ref"):
            entry["arkland_ref"] = str(raw.get("arkland_ref"))
        existing = by_id.get(sid)
        srv_stub = type("Srv", (), {"shop_show_on_home": entry.get("show_on_home", True)})()
        incoming.append(_merge_arkland_server_entry(existing, entry, srv_stub))

    registered = apply_machine_server_registry(
        by_id, machine_label, incoming, active_refs,
    )
    _save_servers(list(by_id.values()))
    _invalidate_public_home_cache()
    _log(
        "servers_synced",
        machine_label=machine_label,
        registered=registered,
        active_refs=len(active_refs),
    )
    return jsonify({"ok": True, "registered": registered, "total": len(by_id)})


# Ã¢â€â‚¬Ã¢â€â‚¬ Players routes Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬

@app.route("/api/players", methods=["GET"])
@admin_required
def get_players():
    return jsonify(_load_players())


@app.route("/api/players", methods=["POST"])
@admin_required
def upsert_player():
    body = request.get_json(force=True)
    steam_id = str(body.get("steam_id", "")).strip()
    if not _is_valid_steamid64(steam_id):
        return jsonify({"ok": False, "error": "SteamID64 inválido"}), 400

    new_player = {
        "steam_id": steam_id,
        "name": str(body.get("name", "")).strip(),
        "tribe": str(body.get("tribe", "")).strip(),
        "note": str(body.get("note", "")).strip(),
    }
    players = _load_players()
    replaced = False
    for idx, player in enumerate(players):
        if str(player.get("steam_id", "")).strip() == steam_id:
            players[idx] = new_player
            replaced = True
            break
    if not replaced:
        players.append(new_player)
    _save_players(players)
    return jsonify({"ok": True, "updated": replaced})


@app.route("/api/players/<steam_id>", methods=["DELETE"])
@admin_required
def delete_player(steam_id: str):
    steam_id = steam_id.strip()
    if not _is_valid_steamid64(steam_id):
        return jsonify({"ok": False, "error": "SteamID64 inválido"}), 400
    players = _load_players()
    kept = [p for p in players if str(p.get("steam_id", "")).strip() != steam_id]
    _save_players(kept)
    return jsonify({"ok": True, "removed": len(players) - len(kept)})


# Ã¢â€â‚¬Ã¢â€â‚¬ Config routes Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬

def _normalize_config_to_web(data: dict) -> dict:
    """Normaliza config.json (CustomShop: 'Items') para o formato web (ShopItems).
    Aceita ambos os formatos — não destrói dados já no formato correto.
    """
    if "Items" in data and "ShopItems" not in data:
        data = dict(data)
        data["ShopItems"] = data.pop("Items")
    if "Kits" in data and not isinstance(data.get("Kits"), dict):
        pass  # mantém como está
    return data


def _normalize_config_to_file(data: dict) -> dict:
    """Normaliza de volta para CustomShop ('ShopItems' -> 'Items') ao salvar."""
    if "ShopItems" in data and "Items" not in data:
        data = dict(data)
        data["Items"] = data.pop("ShopItems")
    try:
        from src.shop_catalog_import import sanitize_catalog_blueprints

        sanitize_catalog_blueprints(data)
    except Exception:
        pass
    try:
        # Dinos: Level explícito + categoria «Dinos 200» → «Dinos» (idempotente).
        from dino_levels import migrate_catalog_dinos

        migrate_catalog_dinos(data)
    except Exception:
        pass
    return data


def _read_json_file(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        text_body = path.read_text(encoding="utf-8-sig")
        try:
            data = json.loads(text_body)
        except json.JSONDecodeError:
            cleaned = re.sub(r"//[^\n]*", "", text_body)
            data = json.loads(cleaned)
    except Exception:
        return {}
    if not isinstance(data, dict):
        return {}
    try:
        from src.shop_integration import strip_breeding_pack10_kits

        removed = strip_breeding_pack10_kits(data)
        if removed:
            try:
                path.write_text(
                    json.dumps(data, indent=2, ensure_ascii=False),
                    encoding="utf-8",
                )
                log.info(
                    "strip_breeding_pack10_kits: removeu %s kits em %s",
                    removed,
                    path,
                )
            except OSError as exc:
                log.warning(
                    "strip_breeding_pack10_kits: falha ao persistir %s: %s",
                    path,
                    exc,
                )
    except Exception:
        pass
    return data


def _merge_catalog_into_plugin(existing: dict[str, Any], catalog: dict[str, Any]) -> dict[str, Any]:
    """Mescla catálogo mestre no config de um servidor, preservando ServerId e senha DB locais."""
    return merge_catalog_into_plugin_config(catalog, existing)


def _plugin_sync_targets(settings: dict[str, Any]) -> list[dict[str, str]]:
    """Destinos onde o config.json do CustomShop deve ser gravado (sem duplicatas)."""
    targets: list[dict[str, str]] = []
    seen: set[str] = set()

    master = _resolve_settings_catalog_path(str(settings.get("config_path") or _DEFAULT_CONFIG_PATH))
    if master:
        targets.append({"label": "Catálogo mestre", "path": master, "kind": "master"})
        seen.add(master.lower())

    for srv in _load_servers():
        path = str(
            srv.get("plugin_config_path")
            or srv.get("customshop_config_path")
            or ""
        ).strip()
        if not path:
            continue
        key = path.lower()
        if key in seen:
            continue
        seen.add(key)
        label = str(srv.get("label") or srv.get("server_id") or path).strip()
        targets.append({"label": label, "path": path, "kind": "server"})

    return targets


def _write_config_all_targets(body: dict[str, Any], settings: dict[str, Any]) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """Grava catálogo em todos os destinos. Retorna (written, errors)."""
    written: list[dict[str, str]] = []
    errors: list[dict[str, str]] = []
    file_body = _normalize_config_to_file(body)
    try:
        from src.catalog_sync import normalize_timed_points_reward_groups

        normalize_timed_points_reward_groups(file_body)
    except Exception:
        pass

    for target in _plugin_sync_targets(settings):
        path = Path(target["path"])
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            existing = _read_json_file(path)
            merged = _merge_catalog_into_plugin(existing, file_body) if existing else file_body
            path.write_text(json.dumps(merged, indent=2, ensure_ascii=False), encoding="utf-8")
            written.append({"label": target["label"], "path": str(path)})
        except Exception as exc:
            errors.append({"label": target["label"], "path": str(path), "error": str(exc)})

    return written, errors


def _catalog_shop_counts(data: dict[str, Any]) -> tuple[int, int]:
    items = data.get("ShopItems") or data.get("Items") or {}
    if not isinstance(items, dict):
        items = {}
    kits = data.get("Kits") or {}
    if not isinstance(kits, dict):
        kits = {}
    return len(items), len(kits)


def _heal_empty_shop_config_path(preferred: Path) -> tuple[Path, dict[str, Any] | None, str | None]:
    """Não troca o path configurado e não copia outro catalog.json por cima.

    Arquivo ausente fica ausente. A cópia «mais rica» (mapa, repo, WEBSTORE)
    regravava a versão antiga depois de um save menor.
    """
    if preferred.is_file():
        data = _read_json_file(preferred)
        items_n, kits_n = _catalog_shop_counts(_normalize_config_to_web(dict(data)))
        if items_n + kits_n > 0:
            return preferred, data, None
        return preferred, data, (
            f"config.json sem itens/kits em {preferred}. "
            "Verifique Configurações → caminho do catálogo (catalog_path) ou restaure o mestre CustomShop."
        )

    return preferred, {}, (
        f"config.json em falta: {preferred}. "
        "Defina o caminho em Configurações → caminho do catálogo (catalog_path)."
    )


def _shop_config_ttl_fresh(payload: dict[str, Any]) -> bool:
    """O TTL de /api/config não pode devolver o JSON se o arquivo mudou."""
    path = Path(str(payload.get("_config_path") or ""))
    if not str(path):
        return False
    mtime_ns, size = _catalog_file_token(path)
    try:
        return (
            int(payload.get("_catalog_mtime_ns")) == mtime_ns
            and int(payload.get("_catalog_size")) == size
        )
    except (TypeError, ValueError):
        return False


@app.route("/api/config", methods=["GET"])
@admin_required
def get_config():
    """Config admin (itens/kits) — ficheiro JSON, zero MySQL no path.

    Cache curto 5–15s (Fase 4). Nunca devolve ShopItems/Kits vazios em silêncio
    quando existe fonte recuperável.
    """
    t0 = time.perf_counter()
    cached = _ttl_cache.system_config.get("shop_config")
    if isinstance(cached, dict) and _shop_config_ttl_fresh(cached):
        resp = jsonify(cached)
        resp.headers["X-Short-Cache"] = "HIT"
        return resp
    try:
        healed_path, raw, note = _resolve_shop_catalog(persist_healed_path=True)
        data = _normalize_config_to_web(dict(raw or {}))
        items_n, kits_n = _catalog_shop_counts(data)

        data["_config_path"] = str(healed_path)
        data["_config_exists"] = healed_path.is_file()
        data["_items_count"] = items_n
        data["_kits_count"] = kits_n
        if items_n + kits_n == 0:
            data["_config_path_missing"] = str(healed_path)
            data["ok"] = False
            data["error"] = (
                note
                or f"config.json sem itens/kits em {healed_path}. "
                "Defina o caminho em Configurações → config_path."
            )
            _log(
                "get_config_empty",
                path=str(healed_path),
                note=note,
            )
            # 200 + error: UI lê a mensagem; não fingir catálogo vazio «válido».
            # Não cachear estados de erro/recuperação.
            return jsonify(data)
        if note:
            data["_config_healed"] = note
            _log("get_config_healed", path=str(healed_path), note=note, items=items_n, kits=kits_n)
        data["ok"] = True
        data["_timing_ms"] = int((time.perf_counter() - t0) * 1000)
        mtime_ns, size = _catalog_file_token(healed_path)
        data["_catalog_mtime_ns"] = mtime_ns
        data["_catalog_size"] = size
        _ttl_cache.system_config.set("shop_config", data)
        _ttl_cache.products.set("admin_config_counts", {
            "items": items_n,
            "kits": kits_n,
            "path": str(healed_path),
        })
        resp = jsonify(data)
        resp.headers["X-Short-Cache"] = "MISS"
        return resp
    except Exception as exc:
        _log_error("get_config", error=str(exc))
        return jsonify({"error": str(exc), "ShopItems": {}, "Kits": {}}), 500


@app.route("/api/config", methods=["POST"])
@admin_required
def save_config():
    s = _load_settings()
    body = request.get_json(force=True) or {}
    do_reload = body.pop("reload", True)
    if not isinstance(do_reload, bool):
        do_reload = True
    payload, status = _persist_shop_catalog(body, s, do_reload=do_reload)
    return jsonify(payload), status


def _persist_shop_catalog(
    body: dict[str, Any],
    s: dict[str, Any],
    *,
    do_reload: bool = True,
) -> tuple[dict[str, Any], int]:
    """Valida e grava o catálogo (formato web) em todos os destinos + caches/feed/reload.

    Fluxo único usado por ``POST /api/config`` e pelas ações em lote de Itens da Loja
    (``POST /api/admin/shop-items/bulk``). Retorna ``(payload_json, http_status)``.
    """
    settings = body.get("Settings")
    if isinstance(settings, dict) and settings.get("ShopName"):
        settings["ShopName"] = _public_brand_name(str(settings["ShopName"]))
    try:
        from dino_levels import dino_level_max, validate_catalog_dino_levels

        _lvl_cap = dino_level_max(s)
        level_errors = validate_catalog_dino_levels(body, max_level=_lvl_cap)
    except Exception:
        level_errors, _lvl_cap = [], 0
    if level_errors:
        return {
            "ok": False,
            "error": level_errors[0]["error"],
            "level_errors": level_errors[:50],
            "dino_level_max": _lvl_cap,
        }, 400
    written, write_errors = _write_config_all_targets(body, s)
    if not written and write_errors:
        return {"ok": False, "error": write_errors[0]["error"], "written": [], "errors": write_errors}, 500
    _log(
        "config_saved",
        paths=[w["path"] for w in written],
        admin=_steam_id_from_session(),
        errors=len(write_errors),
    )
    _invalidate_shop_config_cache()
    catalog_feed_result = None
    try:
        from catalog_feed_service import maybe_feed_on_catalog_save

        catalog_feed_result = maybe_feed_on_catalog_save(body)
    except Exception as exc:
        log.debug("catalog_feed on save skipped: %s", exc)
    master_path = next((w["path"] for w in written if "mestre" in w.get("label", "").lower()), "")
    if master_path:
        try:
            from src.shop_integration import push_catalog_to_webstore

            push_catalog_to_webstore(master_path)
        except Exception:
            pass

    reload_results: list[dict[str, Any]] = []
    if do_reload:
        try:
            reload_results = _enqueue_shop_reload(s)
            _log(
                "config_reload_rcon_queued",
                admin=_steam_id_from_session(),
                queued=True,
            )
        except Exception as exc:
            reload_results = [{"ok": False, "error": str(exc), "label": "reload"}]

    reload_ok = sum(1 for r in reload_results if r.get("ok"))
    return {
        "ok": True,
        "written": written,
        "errors": write_errors,
        "sync_count": len(written),
        "reload_results": reload_results,
        "reload_count": reload_ok,
        "reload_total": len(reload_results),
        "catalog_feed": catalog_feed_result,
    }, 200


# Ã¢â€â‚¬Ã¢â€â‚¬ Ações em lote — Itens da Loja (admin) Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬
# Para estender (ex.: «alterar categoria» em lote): escreva um ``apply(items, key, entry, params)``
# que muta ``items`` e devolva o status curto, e registre em ``_SHOP_BULK_ACTIONS``.
SHOP_BULK_MAX_IDS = 200
_SHOP_BULK_LOCK = threading.Lock()


def _shop_bulk_is_dino(entry: Any) -> bool:
    """Mesmo critério de «dinossauro» do pré-cadastro/Comércio e da aba Dinos: ``Type == dino``."""
    return isinstance(entry, dict) and str(entry.get("Type") or "").strip().lower() == "dino"


def _shop_bulk_apply_market_include(items: dict, key: str, entry: dict, params: dict) -> str:
    entry["MarketInclude"] = True  # mesma flag do checkbox «Incluir no Comércio» (confirmItem)
    return "market_included"


def _shop_bulk_apply_market_exclude(items: dict, key: str, entry: dict, params: dict) -> str:
    entry.pop("MarketInclude", None)
    return "market_removed"


def _shop_bulk_apply_delete(items: dict, key: str, entry: dict, params: dict) -> str:
    del items[key]
    return "deleted"


def _shop_bulk_after_market_include(keys: list[str], catalog: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Pré-cadastra a espécie no Comércio (como o fluxo individual após salvar)."""
    extra: dict[str, dict[str, Any]] = {}
    if not keys:
        return extra
    if not _db_ready():
        for k in keys:
            extra[k] = {"warning": "Banco não configurado — flag gravada, pré-cadastro do Comércio pendente"}
        return extra
    from market_service import pre_register_catalog_item

    db = _db_session_factory()
    try:
        for k in keys:
            try:
                res = pre_register_catalog_item(db, catalog, k)
                extra[k] = {"species_key": res.get("species_key"), "market_status": res.get("status")}
            except Exception as exc:
                try:
                    db.rollback()
                except Exception:
                    pass
                try:
                    db.expunge_all()
                except Exception:
                    pass
                extra[k] = {"warning": f"Pré-cadastro do Comércio falhou: {exc}"}
    finally:
        db.close()
    return extra


_SHOP_BULK_ACTIONS: dict[str, dict[str, Any]] = {
    "market_include": {
        "label": "Incluir no Comércio",
        "dino_only": True,
        "destructive": False,
        "apply": _shop_bulk_apply_market_include,
        "after_save": _shop_bulk_after_market_include,
    },
    "market_exclude": {
        "label": "Remover do Comércio",
        "dino_only": True,
        "destructive": False,
        "apply": _shop_bulk_apply_market_exclude,
        "after_save": None,
    },
    "delete": {
        "label": "Deletar",
        "dino_only": True,
        "destructive": True,
        "apply": _shop_bulk_apply_delete,
        "after_save": None,
    },
}


@app.route("/api/admin/shop-items/bulk", methods=["POST"])
@admin_required
def admin_shop_items_bulk():
    """Ação em lote sobre itens do catálogo (hoje: só dinos).

    Body: ``{"action": "market_include|market_exclude|delete", "ids": [...], "confirm": true, "reload": true}``.
    ``confirm`` é obrigatório para ações destrutivas (delete). Persistência pelo mesmo fluxo de
    ``POST /api/config`` (todos os destinos + caches + feed + push WEBSTORE + Shop.Reload).
    """
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({"ok": False, "error": "Corpo JSON inválido."}), 400
    action = str(body.get("action") or "").strip()
    spec = _SHOP_BULK_ACTIONS.get(action)
    if spec is None:
        return jsonify({
            "ok": False,
            "error": f"Ação inválida: {action or '(vazia)'}.",
            "actions": sorted(_SHOP_BULK_ACTIONS),
        }), 400
    raw_ids = body.get("ids")
    if not isinstance(raw_ids, list) or not raw_ids:
        return jsonify({"ok": False, "error": "Informe 'ids' (lista não vazia de IDs de itens)."}), 400
    ids: list[str] = []
    seen: set[str] = set()
    for raw in raw_ids:
        if not isinstance(raw, str) or not raw.strip() or len(raw.strip()) > 200:
            return jsonify({"ok": False, "error": "Cada ID deve ser um texto não vazio (até 200 caracteres)."}), 400
        key = raw.strip()
        if key not in seen:
            seen.add(key)
            ids.append(key)
    if len(ids) > SHOP_BULK_MAX_IDS:
        return jsonify({
            "ok": False,
            "error": f"Máximo de {SHOP_BULK_MAX_IDS} itens por requisição (recebido: {len(ids)}).",
            "max_ids": SHOP_BULK_MAX_IDS,
        }), 400
    if spec["destructive"] and body.get("confirm") is not True:
        return jsonify({"ok": False, "error": "Ação destrutiva: envie confirm=true."}), 400
    do_reload = body.get("reload", True)
    if not isinstance(do_reload, bool):
        do_reload = True

    s = _load_settings()
    with _SHOP_BULK_LOCK:
        try:
            _, raw_catalog, note = _resolve_shop_catalog(persist_healed_path=False)
        except Exception as exc:
            _log_error("shop_bulk_resolve", error=str(exc))
            return jsonify({"ok": False, "error": f"Falha ao ler o catálogo: {exc}"}), 500
        catalog = _normalize_config_to_web(deepcopy(raw_catalog or {}))
        items = catalog.get("ShopItems")
        if not isinstance(items, dict) or not items:
            return jsonify({
                "ok": False,
                "error": note or "Catálogo vazio ou indisponível — nada foi alterado.",
            }), 409

        results: list[dict[str, Any]] = []
        applied: list[str] = []
        for key in ids:
            entry = items.get(key)
            if not isinstance(entry, dict):
                results.append({"id": key, "ok": False, "error": "Item não encontrado no catálogo."})
                continue
            if spec["dino_only"] and not _shop_bulk_is_dino(entry):
                results.append({"id": key, "ok": False, "error": "Item não é dinossauro (Type != dino)."})
                continue
            try:
                status = spec["apply"](items, key, entry, body)
            except Exception as exc:
                results.append({"id": key, "ok": False, "error": str(exc)})
                continue
            applied.append(key)
            results.append({"id": key, "ok": True, "status": status})

        persisted: dict[str, Any] | None = None
        if applied:
            payload, http_status = _persist_shop_catalog(catalog, s, do_reload=do_reload)
            if http_status != 200 or not payload.get("ok"):
                err = payload.get("error") or "Falha ao gravar o catálogo."
                for r in results:
                    if r["ok"]:
                        r.update({"ok": False, "status": None, "error": f"Não gravado: {err}"})
                _log_error("shop_bulk_persist_failed", action=action, error=err)
                return jsonify({
                    "ok": False,
                    "action": action,
                    "error": err,
                    "requested": len(ids),
                    "succeeded": 0,
                    "failed": len(ids),
                    "results": results,
                    "level_errors": payload.get("level_errors"),
                }), http_status if http_status >= 400 else 500
            persisted = payload
            after = spec.get("after_save")
            if after:
                extras = after(applied, catalog)
                for r in results:
                    if r["ok"] and r["id"] in extras:
                        r.update(extras[r["id"]])

    succeeded = len(applied)
    failed = len(ids) - succeeded
    try:
        _audit_event(
            f"SHOP_ITEMS_BULK_{action.upper()}",
            source="admin",
            actor_type="admin",
            actor_steam_id=_steam_id_from_session(),
            message=f"{spec['label']}: {succeeded} ok, {failed} falha(s)",
            requested=len(ids),
            succeeded=succeeded,
            failed=failed,
            item_ids=applied[:100],
        )
    except Exception as exc:
        log.debug("shop bulk audit skipped: %s", exc)

    resp: dict[str, Any] = {
        "ok": failed == 0,
        "action": action,
        "requested": len(ids),
        "succeeded": succeeded,
        "failed": failed,
        "results": results,
    }
    if persisted:
        resp.update({
            "sync_count": persisted.get("sync_count"),
            "reload_count": persisted.get("reload_count"),
            "reload_total": persisted.get("reload_total"),
            "errors": persisted.get("errors"),
        })
    return jsonify(resp), (200 if succeeded else 422)


@app.route("/api/admin/catalog/import", methods=["POST"])
@admin_required
def admin_catalog_import():
    """Upload de config.json → mestre canônico → mapas + WEBSTORE → Shop.Reload RCON.

    Mesma semântica do TEK «Propagar mestre → mapas + loja» (sem WEBSTORE→mestre).
    Resposta inclui stages, maps (ficheiro) e rcon (por mapa) para auditoria.
    """
    stages: list[dict[str, Any]] = []

    upload = request.files.get("file") or request.files.get("config")
    if upload is None or not getattr(upload, "filename", None):
        return jsonify({
            "ok": False,
            "overall": "fail",
            "error": "Envie um ficheiro config.json (campo file).",
            "stages": [{
                "id": "parse",
                "label": "Upload / parse JSON",
                "status": "fail",
                "detail": "Nenhum ficheiro enviado",
            }],
        }), 400

    raw = upload.read()
    if not raw:
        return jsonify({
            "ok": False,
            "overall": "fail",
            "error": "Ficheiro vazio.",
            "stages": [{
                "id": "parse",
                "label": "Upload / parse JSON",
                "status": "fail",
                "detail": "Ficheiro vazio",
            }],
        }), 400
    if len(raw) > 80 * 1024 * 1024:
        return jsonify({
            "ok": False,
            "overall": "fail",
            "error": "Ficheiro demasiado grande (máx. 80 MB).",
            "stages": [{
                "id": "parse",
                "label": "Upload / parse JSON",
                "status": "fail",
                "detail": "Ficheiro > 80 MB",
            }],
        }), 400

    try:
        text_body = raw.decode("utf-8-sig")
        try:
            catalog = json.loads(text_body)
        except json.JSONDecodeError:
            cleaned = re.sub(r"//[^\n]*", "", text_body)
            catalog = json.loads(cleaned)
    except Exception as exc:
        return jsonify({
            "ok": False,
            "overall": "fail",
            "error": f"JSON inválido: {exc}",
            "stages": [{
                "id": "parse",
                "label": "Upload / parse JSON",
                "status": "fail",
                "detail": str(exc),
            }],
        }), 400

    if not looks_like_customshop_catalog(catalog):
        return jsonify({
            "ok": False,
            "overall": "fail",
            "error": "O ficheiro não parece um catálogo CustomShop (faltam Items/ShopItems e Kits).",
            "stages": [{
                "id": "parse",
                "label": "Upload / parse JSON",
                "status": "fail",
                "detail": "Sem Items/ShopItems nem Kits",
            }],
        }), 400

    catalog = _normalize_config_to_file(dict(catalog))
    settings_block = catalog.get("Settings")
    if isinstance(settings_block, dict) and settings_block.get("ShopName"):
        settings_block["ShopName"] = _public_brand_name(str(settings_block["ShopName"]))

    ni0, nk0 = catalog_entry_counts(catalog)
    stages.append({
        "id": "parse",
        "label": "Upload / parse JSON",
        "status": "ok",
        "detail": f"JSON válido ({ni0} itens, {nk0} kits)",
        "items": ni0,
        "kits": nk0,
        "filename": getattr(upload, "filename", "") or "config.json",
    })

    s = _load_settings()
    master_path = str(canonical_master_catalog_path())
    if str(s.get("config_path") or "").strip() != master_path:
        s["config_path"] = master_path
        try:
            _save_settings(s)
        except Exception:
            pass

    map_targets: list[tuple[str, Path]] = []
    for target in _plugin_sync_targets(s):
        if target.get("kind") == "server":
            map_targets.append((str(target.get("label") or ""), Path(target["path"])))

    for discovered in _discover_local_rcon_servers():
        path = str(discovered.get("plugin_config_path") or "").strip()
        if not path:
            continue
        label = str(discovered.get("label") or discovered.get("server_id") or path)
        key = path.lower()
        if any(str(p).lower() == key for _, p in map_targets):
            continue
        map_targets.append((label, Path(path)))

    skip_guard = str(request.form.get("force") or request.args.get("force") or "").lower() in (
        "1", "true", "yes",
    )
    prop = write_and_propagate_master_catalog(
        catalog,
        map_targets=map_targets,
        skip_shrink_guard=skip_guard,
    )
    stages.extend(prop.get("stages") or [])
    maps_written = list(prop.get("maps") or [])
    notes = list(prop.get("notes") or [])
    errors = list(prop.get("errors") or [])
    master_path = str(prop.get("master_path") or master_path)
    ni = int(prop.get("items") or ni0)
    nk = int(prop.get("kits") or nk0)

    if not prop.get("ok") and not maps_written and any(
        st.get("id") in ("shrink_guard", "master_written") and st.get("status") == "fail"
        for st in (prop.get("stages") or [])
    ):
        return jsonify({
            "ok": False,
            "overall": "fail",
            "error": (errors[0] if errors else "Falha na propagação"),
            "errors": errors,
            "notes": notes,
            "master_path": master_path,
            "items": ni,
            "kits": nk,
            "stages": stages,
            "maps": maps_written,
            "rcon": [],
        }), 409 if errors and "abortado" in (errors[0] or "").lower() else 500

    _invalidate_shop_config_cache()
    catalog_feed_result = None
    try:
        from catalog_feed_service import maybe_feed_on_catalog_save

        catalog_feed_result = maybe_feed_on_catalog_save(catalog)
    except Exception as exc:
        log.debug("catalog_feed on import skipped: %s", exc)

    do_reload = str(request.form.get("reload") or request.args.get("reload") or "1").lower() not in (
        "0", "false", "no",
    )
    reload_results: list[dict[str, Any]] = []
    if do_reload:
        try:
            path_by_sid: dict[str, str] = {}
            for label, p in map_targets:
                sid_guess = slugify_server_id(label, str(p))
                if sid_guess:
                    path_by_sid[sid_guess] = str(p)
            for m in maps_written:
                lbl = str(m.get("label") or "")
                path_by_sid[slugify_server_id(lbl, str(m.get("path") or ""))] = str(
                    m.get("path") or ""
                )

            reload_results = _enqueue_shop_reload(s)
            for r in reload_results:
                sid = str(r.get("server_id") or "")
                if not r.get("plugin_config_path") and sid in path_by_sid:
                    r["plugin_config_path"] = path_by_sid[sid]
                written = next(
                    (
                        m for m in maps_written
                        if str(m.get("path") or "").lower()
                        == str(r.get("plugin_config_path") or "").lower()
                        or str(m.get("label") or "").lower()
                        == str(r.get("label") or "").lower()
                    ),
                    None,
                )
                r["file_written"] = bool(written and written.get("status") == "ok")
                if written:
                    r["file_path"] = written.get("path")
                    r["file_items"] = written.get("items")
                    r["file_kits"] = written.get("kits")
        except Exception as exc:
            reload_results = [{
                "server_id": "reload",
                "label": "reload",
                "ok": False,
                "status": "fail",
                "connectivity": "fail",
                "command_sent": False,
                "error": str(exc),
                "reason": str(exc),
            }]
    else:
        stages.append({
            "id": "rcon_reload",
            "label": "Reload RCON (Shop.Reload)",
            "status": "skipped",
            "detail": "Reload desativado neste pedido",
        })

    reload_ok_n = sum(1 for r in reload_results if r.get("status") == "ok" or r.get("ok"))
    reload_fail_n = sum(
        1 for r in reload_results
        if r.get("status") == "fail" or (not r.get("ok") and r.get("status") != "skipped")
    )
    reload_skip_n = sum(1 for r in reload_results if r.get("status") == "skipped")

    if do_reload:
        if not reload_results:
            stages.append({
                "id": "rcon_reload",
                "label": "Reload RCON (Shop.Reload)",
                "status": "skipped",
                "detail": "Nenhum servidor RCON configurado",
            })
        else:
            st = "ok" if reload_fail_n == 0 and reload_ok_n > 0 else (
                "partial" if reload_ok_n > 0 else (
                    "skipped" if reload_ok_n == 0 and reload_skip_n else "fail"
                )
            )
            stages.append({
                "id": "rcon_reload",
                "label": "Reload RCON (Shop.Reload)",
                "status": st,
                "detail": (
                    f"{reload_ok_n} ok / {reload_fail_n} falha(s) / {reload_skip_n} ignorado(s)"
                ),
                "ok_count": reload_ok_n,
                "fail_count": reload_fail_n,
                "skip_count": reload_skip_n,
            })

    maps_fail_n = sum(1 for m in maps_written if m.get("status") == "fail")
    maps_ok_n = sum(1 for m in maps_written if m.get("status") == "ok")
    hard_fail = any(
        st.get("status") == "fail" and st.get("id") in ("parse", "master_written", "shrink_guard")
        for st in stages
    )
    if hard_fail or (maps_written and maps_ok_n == 0 and maps_fail_n > 0):
        overall = "fail"
    elif errors or maps_fail_n or reload_fail_n or any(
        st.get("status") == "partial" for st in stages
    ):
        overall = "partial"
    elif any(st.get("status") == "fail" for st in stages):
        overall = "partial"
    else:
        overall = "success"

    _log(
        "catalog_import",
        admin=_steam_id_from_session(),
        master=master_path,
        items=ni,
        kits=nk,
        maps=maps_ok_n,
        reload_ok=reload_ok_n,
        reload_total=len(reload_results),
        overall=overall,
        errors=len(errors),
    )

    return jsonify({
        "ok": overall != "fail",
        "overall": overall,
        "master_path": master_path,
        "items": ni,
        "kits": nk,
        "maps_updated": maps_ok_n,
        "notes": notes,
        "errors": errors,
        "stages": stages,
        "maps": maps_written,
        "rcon": reload_results,
        "reload_results": reload_results,
        "reload_ok": [r for r in reload_results if r.get("ok") or r.get("status") == "ok"],
        "reload_fail": [
            r for r in reload_results
            if r.get("status") == "fail" or (not r.get("ok") and r.get("status") != "skipped")
        ],
        "reload_skipped": [r for r in reload_results if r.get("status") == "skipped"],
        "reload_count": reload_ok_n,
        "reload_total": len(reload_results),
        "catalog_feed": catalog_feed_result,
    })


# Ã¢â€â‚¬Ã¢â€â‚¬ DB test Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬

@app.route("/api/db/test", methods=["POST"])
@admin_required
def test_db_connection():
    """Testa a conectividade com o banco de dados atual."""
    if not _db_ready():
        return jsonify({"ok": False, "error": "Banco não configurado. Preencha as credenciais em Configurações."}), 200
    try:
        session = _get_db_session()
        if session is None:
            return jsonify({"ok": False, "error": "SessionLocal não inicializado."}), 200
        session.execute(text("SELECT 1")).fetchone()
        _release_db_session(session)
        db_info = _safe_db_log_fields(_ACTIVE_DATABASE_URL)
        label = db_info.get("database") or db_info.get("host") or "ok"
        return jsonify({"ok": True, "info": f"Banco conectado ({label})"})
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 200


# Ã¢â€â‚¬Ã¢â€â‚¬ Público (home + catálogo sem login) Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬

def _catalog_public_stats(data: dict[str, Any]) -> dict[str, int]:
    """Contagens públicas do catálogo para a home."""
    items_map = data.get("Items") or data.get("ShopItems") or {}
    items_n = dinos_n = 0
    for entry in items_map.values():
        if not isinstance(entry, dict):
            continue
        if str(entry.get("Type") or "item").lower() == "dino":
            dinos_n += 1
        else:
            items_n += 1
    kits_n = len(data.get("Kits") or {})
    return {"items": items_n, "dinos": dinos_n, "kits": kits_n}


def _public_currency() -> dict[str, str]:
    return {
        "singular": _AMBER_SINGULAR,
        "plural": _AMBER_PLURAL,
        "image_url": _AMBER_ICON_URL,
    }


def _public_brand_name(raw: str) -> str:
    """Nome público do portal — nunca exibe 'Shop' (evita conotação de loja comercial)."""
    name = str(raw or "").strip()
    if not name:
        return _DEFAULT_PUBLIC_BRAND
    if re.search(r"\bshop\b", name, re.IGNORECASE):
        base = re.sub(r"\s*\bshop\b", "", name, flags=re.IGNORECASE).strip()
        if not base or re.fullmatch(r"arkland", base, re.IGNORECASE):
            return _DEFAULT_PUBLIC_BRAND
        if re.search(r"\bdonations?\b", base, re.IGNORECASE):
            return base.upper() if base.upper().startswith("ARKLAND") else base
        return _DEFAULT_PUBLIC_BRAND if re.fullmatch(r"arkland", base, re.IGNORECASE) else base
    if re.fullmatch(r"arkland", name, re.IGNORECASE):
        return _DEFAULT_PUBLIC_BRAND
    return name


def _default_amber_lore() -> dict[str, Any]:
    return {
        "title": "A Lenda do Ambar de Arkland",
        "sections": [
            {
                "paragraphs": [
                "Antes dos sobreviventes erguerem muralhas, antes das tribos dominarem os céus "
                "com Wyverns e os mares com Mosassauros, existia apenas o silêncio.",
                "Dizem que, quando os primeiros Obeliscos surgiram sobre Arkland, uma chuva dourada "
                "caiu dos céus durante sete dias e sete noites. Não era fogo, nem cristal. Eram "
                "fragmentos de uma substância desconhecida que brilhava como o sol ao amanhecer.",
                "Os sobreviventes que encontraram esses fragmentos perceberam algo estranho. "
                "Dentro deles havia memórias.",
                "Alguns continham folhas de árvores extintas. Outros guardavam insetos ancestrais. "
                "Os mais raros aprisionavam fragmentos da essência das criaturas primordiais.",
                "Um caçador encontrou um pedaço tão puro que dentro dele podia ser visto o crânio "
                "de um Rex ancestral.",
                "Quando o fragmento foi levado até o Grande Obelisco, o cristal reagiu. "
                "A luz dos Obeliscos reconhecia aquela substância.",
                "Naquele momento nasceu o nome que atravessaria gerações: Âmbar.",
                "Os sábios de Arkland descobriram que cada pedaço de Âmbar continha energia "
                "ancestral condensada durante milhares de anos. Não era apenas uma pedra. "
                "Era tempo solidificado. Era a memória viva do mundo primitivo.",
                "Por isso nenhuma tribo ousava destruí-lo. Nenhum comerciante recusava recebê-lo. "
                "Nenhum governante conseguia ignorar seu valor.",
                "Com o passar dos anos, o Âmbar tornou-se a moeda oficial de Arkland. "
                "Não porque alguém decretou. Mas porque todos concordaram que nada era mais valioso "
                "do que a própria história do mundo.",
                ],
            },
            {
                "heading": "Valor Cultural",
                "paragraphs": [
                    "Para os habitantes de Arkland:",
                    "Ouro representa riqueza.",
                    "Cristais representam tecnologia.",
                    "Elemento representa poder.",
                    "Mas o Âmbar representa algo maior: Legado.",
                    "Cada moeda é considerada um fragmento preservado da Era Primitiva.",
                    "Ao trocar Âmbares, os sobreviventes acreditam estar transferindo parte da "
                    "história de Arkland para outra pessoa.",
                ],
            },
            {
                "heading": "A Coroa de Ambar",
                "paragraphs": [
                    "Entre todas as moedas já cunhadas, existe uma categoria lendária. "
                    "As Coroas de Âmbar.",
                    "Produzidas apenas pelos Guardiões dos Obeliscos, elas utilizam os fragmentos "
                    "mais puros já encontrados.",
                    "Acredita-se que cada Coroa de Âmbar contenha a essência de um Alfa ancestral.",
                    "Possuir uma delas não significa apenas riqueza. Significa prestígio. "
                    "Significa que o próprio Ark reconheceu seu valor.",
                ],
                "blockquote": (
                    "O ouro compra ferramentas.\n"
                    "O cristal compra poder.\n"
                    "Mas o Ambar compra o respeito do tempo."
                ),
                "blockquote_attribution": "Uma antiga inscrição encontrada em uma ruína",
            },
        ],
        "quote": {
            "label": "Frase oficial da moeda",
            "title": "Ambar",
            "text": (
                "Quando os dinossauros desaparecerem, quando as tribos ruírem e quando os obeliscos "
                "se apagarem, o Ambar ainda contará a história de quem viveu aqui."
            ),
        },
    }


def _amber_lore_block(settings_block: dict[str, Any]) -> dict[str, Any]:
    """Lore do Ambar — editável via Settings.AmberLore / AmberLoreTitle no config da loja."""
    default = _default_amber_lore()
    title = str(settings_block.get("AmberLoreTitle") or default["title"]).strip()
    raw = str(settings_block.get("AmberLore") or "").strip()
    if raw:
        return {
            "title": title,
            "paragraphs": [p.strip() for p in raw.split("\n\n") if p.strip()],
            "sections": [],
            "quote": default.get("quote"),
            "image_url": _AMBER_ICON_URL,
        }
    return {
        "title": title,
        "sections": default["sections"],
        "paragraphs": [],
        "quote": default.get("quote"),
        "image_url": _AMBER_ICON_URL,
    }


@app.route("/api/public/home", methods=["GET"])
def public_home():
    """Dados públicos para a página inicial (sem autenticação).

    Cache in-memory TTL ~45s + stale-while-revalidate — sob saturação Waitress
    evita rebuilds empilhados no lock (antes 50s+ na fila; hit/stale ~ms).
    """
    _kick_background_db_init()
    t0 = time.perf_counter()
    payload, cache_status = _get_cached_public_home_payload()
    duration_ms = int((time.perf_counter() - t0) * 1000)
    if cache_status == "HIT":
        _record_public_cache_metric("home_hits")
    else:
        _record_public_cache_metric("home_misses")
    _log(
        "public_home",
        duration_ms=duration_ms,
        cache_hit=cache_status == "HIT",
        cache_status=cache_status,
        built_ms=_PUBLIC_HOME_CACHE.get("built_ms") or 0,
    )
    fp = _public_home_sources_fingerprint()
    return _respond_public_cached_json(
        payload,
        fingerprint=fp,
        cache_control=(
            f"public, max-age={int(_PUBLIC_HOME_CACHE_TTL_SEC)}, stale-while-revalidate=120"
        ),
        cache_header="X-Home-Cache",
        cache_status=cache_status,
    )


def _public_home_sources_fingerprint() -> str:
    """Invalida cache se o catalog.json configurado ou servers.json mudarem."""
    try:
        srv_m = _SERVERS_FILE.stat().st_mtime_ns if _SERVERS_FILE.exists() else 0
    except OSError:
        srv_m = -1
    return f"{_configured_catalog_fingerprint_part()}|{srv_m}"


def _store_public_home_payload(payload: dict[str, Any], built_ms: int) -> dict[str, Any]:
    fp = _public_home_sources_fingerprint()
    with _PUBLIC_HOME_CACHE_LOCK:
        _PUBLIC_HOME_CACHE.update({
            "payload": payload,
            "expires": time.monotonic() + _PUBLIC_HOME_CACHE_TTL_SEC,
            "fingerprint": fp,
            "built_ms": built_ms,
            "built_at": time.monotonic(),
        })
    _PUBLIC_HOME_READY.set()
    return payload


def _get_cached_public_home_payload() -> tuple[dict[str, Any], str]:
    """HIT / STALE / MISS — build sempre fora do lock (single-flight + SWR)."""
    now = time.monotonic()
    fp = _public_home_sources_fingerprint()
    with _PUBLIC_HOME_CACHE_LOCK:
        cached = _PUBLIC_HOME_CACHE.get("payload")
        expires = float(_PUBLIC_HOME_CACHE.get("expires") or 0)
        cache_fp = _PUBLIC_HOME_CACHE.get("fingerprint")
        built_at = float(_PUBLIC_HOME_CACHE.get("built_at") or 0)
        if isinstance(cached, dict) and cache_fp == fp and now < expires:
            return cached, "HIT"
        stale = None
        if (
            isinstance(cached, dict)
            and cache_fp == fp
            and built_at > 0
            and (now - built_at) < _PUBLIC_HOME_STALE_MAX_SEC
        ):
            stale = cached

    if stale is not None:
        if _PUBLIC_HOME_BUILD_SLOTS.acquire(blocking=False):
            def _bg_refresh() -> None:
                try:
                    t_build = time.perf_counter()
                    payload = _build_public_home_payload()
                    _store_public_home_payload(
                        payload, int((time.perf_counter() - t_build) * 1000)
                    )
                except Exception as exc:
                    log.warning("public_home cache refresh failed: %s", exc)
                finally:
                    _PUBLIC_HOME_BUILD_SLOTS.release()

            threading.Thread(
                target=_bg_refresh, daemon=True, name="public-home-swr"
            ).start()
        return stale, "STALE"

    acquired = _PUBLIC_HOME_BUILD_SLOTS.acquire(timeout=8.0)
    try:
        now = time.monotonic()
        fp = _public_home_sources_fingerprint()
        with _PUBLIC_HOME_CACHE_LOCK:
            cached = _PUBLIC_HOME_CACHE.get("payload")
            expires = float(_PUBLIC_HOME_CACHE.get("expires") or 0)
            cache_fp = _PUBLIC_HOME_CACHE.get("fingerprint")
            if isinstance(cached, dict) and cache_fp == fp and now < expires:
                return cached, "HIT"
            if isinstance(cached, dict) and cache_fp == fp:
                return cached, "STALE"
        if not acquired:
            _PUBLIC_HOME_READY.wait(timeout=2.0)
            with _PUBLIC_HOME_CACHE_LOCK:
                cached = _PUBLIC_HOME_CACHE.get("payload")
                if isinstance(cached, dict):
                    return cached, "STALE"
            # Último recurso: build sem slot (evita home vazia permanente).
            t_build = time.perf_counter()
            payload = _build_public_home_payload()
            return _store_public_home_payload(
                payload, int((time.perf_counter() - t_build) * 1000)
            ), "MISS"
        t_build = time.perf_counter()
        payload = _build_public_home_payload()
        return _store_public_home_payload(
            payload, int((time.perf_counter() - t_build) * 1000)
        ), "MISS"
    finally:
        if acquired:
            _PUBLIC_HOME_BUILD_SLOTS.release()


def _build_public_home_payload() -> dict[str, Any]:
    """Monta o JSON da home numa passagem — sem N× catálogo / N× settings / N× servers."""
    from src.server_config_snapshot import snapshot_public_view

    s = _load_settings()
    data = _peek_shop_config()
    settings_block = data.get("Settings") if isinstance(data.get("Settings"), dict) else {}
    shop_name = _public_brand_name(
        settings_block.get("ShopName")
        or data.get("ShopName")
        or data.get("shop_name")
        or _DEFAULT_PUBLIC_BRAND
    )
    public_url = str(s.get("public_url") or "").strip() or DEFAULT_SHOP_PUBLIC_URL
    website_url = str(
        settings_block.get("WebsiteUrl") or settings_block.get("WebApiUrl") or public_url
    ).strip()
    discord_url = str(settings_block.get("DiscordUrl") or "").strip()

    servers_raw = _load_servers(decrypt_secrets=False)
    runtime = get_all_statuses(max_age_s=600.0)
    servers = []
    for srv in servers_raw:
        if not isinstance(srv, dict):
            continue
        if not srv.get("server_id") or srv.get("show_on_home", True) is False:
            continue
        entry = {
            "server_id": srv.get("server_id", ""),
            "label": srv.get("label") or srv.get("server_id", ""),
            "machine_label": str(srv.get("machine_label") or "").strip(),
            "config": snapshot_public_view(srv.get("config_snapshot"))
            if isinstance(srv.get("config_snapshot"), dict) else None,
        }
        entry.update(public_server_connect_view(srv, s))
        rt = runtime.get(str(entry["server_id"] or "").strip())
        if rt:
            entry["runtime_status"] = rt.get("status") or ""
            entry["runtime_detail"] = rt.get("status_detail") or ""
            entry["listing_status"] = rt.get("listing_status") or ""
            entry["runtime_updated_at"] = rt.get("updated_at") or ""
            entry["players"] = rt.get("players")
            entry["max_players"] = rt.get("max_players")
        else:
            entry["runtime_status"] = ""
            entry["runtime_detail"] = ""
            entry["listing_status"] = ""
            entry["runtime_updated_at"] = ""
            entry["players"] = None
            entry["max_players"] = None
        servers.append(entry)

    packages_raw = data.get("PointPackages")
    packages = packages_raw if isinstance(packages_raw, list) else []

    utilities = [
        d for d in (data.get("Downloads") or [])
        if isinstance(d, dict) and not d.get("_auto")
    ]

    stats = _catalog_public_stats(data)
    stats["kits"] = stats.get("kits", 0)
    stats["packages"] = len(packages)
    stats["utilities"] = len(utilities)
    stats["servers"] = len(servers)

    messages = data.get("Messages") if isinstance(data.get("Messages"), dict) else {}
    welcome = str(
        messages.get("Welcome")
        or messages.get("HomeWelcome")
        or messages.get("MOTD")
        or ""
    ).strip()

    default_description = (
        "O ARKLAND é um ecossistema de servidores ARK: Survival Evolved pensado para "
        "comunidades que jogam em cluster, com loja integrada, entrega automática in-game "
        "e suporte a Dpações voluntárias via PIX. Aqui você apoia o servidor e resgata "
        "recompensas simbólicas em Ambares — itens, dinos e kits entregues quando você conecta."
    )

    mp_token = str(s.get("mp_access_token") or "").strip() or os.environ.get(
        "MP_ACCESS_TOKEN", ""
    ).strip()
    pix_on = bool(mp_token)
    paypal_path = str(s.get("paypal_qr_path") or DEFAULT_PAYPAL_QR_PATH).strip() or DEFAULT_PAYPAL_QR_PATH
    if not (paypal_path.startswith("http://") or paypal_path.startswith("https://")):
        if not paypal_path.startswith("/"):
            paypal_path = f"/{paypal_path}"
    paypal_instructions = (
        str(s.get("paypal_instructions") or "").strip() or DEFAULT_PAYPAL_INSTRUCTIONS
    )
    boleto_manual_instructions = (
        str(s.get("boleto_manual_instructions") or "").strip()
        or DEFAULT_BOLETO_MANUAL_INSTRUCTIONS
    )

    # Mapas + mural: ficheiros já em memória; DB só no mural (sessão curta + force release).
    featured_maps = _load_featured_maps_public(servers=servers_raw, catalog=data)
    featured_section = _featured_maps_section_meta(catalog=data)
    mural = _public_home_mural()

    return {
        "ok": True,
        "shop_name": shop_name,
        "public_url": public_url,
        "website_url": website_url,
        "discord_url": discord_url,
        "currency": _public_currency(),
        "amber_lore": _amber_lore_block(settings_block),
        "pix_enabled": pix_on,
        "card_enabled": pix_on,
        "paypal_enabled": bool(s.get("paypal_enabled")),
        "paypal_qr_url": paypal_path,
        "paypal_instructions": paypal_instructions,
        "boleto_mp_enabled": pix_on and bool(s.get("boleto_mp_enabled")),
        "boleto_manual_enabled": bool(s.get("boleto_manual_enabled")),
        "boleto_manual_instructions": boleto_manual_instructions,
        "starting_points": int(settings_block.get("StartingPoints") or 0),
        "servers": servers,
        "stats": stats,
        "tagline": (
            "Dpações voluntárias · Ambar simbólico · Entrega automática no ARK"
        ),
        "description": (
            str(settings_block.get("HomeDescription") or "").strip()
            or welcome
            or default_description
        ),
        "welcome_message": welcome,
        "donation_packages": [
            {
                "id": p.get("id", ""),
                "label": p.get("label", ""),
                "points": int(p.get("points", 0) or 0),
                "price_brl": float(p.get("price_brl", 0) or 0),
                "estimate_usd": estimate_foreign(float(p.get("price_brl", 0) or 0))["USD"],
                "estimate_eur": estimate_foreign(float(p.get("price_brl", 0) or 0))["EUR"],
            }
            for p in packages[:6]
            if isinstance(p, dict)
        ],
        "exchange_rates": get_exchange_rates(),
        "utilities_preview": [
            {
                "id": u.get("id", ""),
                "label": u.get("label", ""),
                "description": u.get("description", ""),
                "icon": u.get("icon", "link"),
                "category": u.get("category", "Geral"),
                "url": u.get("url", ""),
            }
            for u in utilities[:8]
        ],
        "seasonal_events": {
            "title": "Eventos Sazonais",
            "description": (
                "Utilizamos um sistema de Eventos Sazonais semelhante ao dos servidores oficiais da Wildcard. "
                "Em cada ciclo, um evento sazonal é definido para o cluster — Fear Evolved, Winter Wonderland, "
                "Summer Bash e outros — e todos os mapas passam a operar com rates e regras específicas "
                "ajustadas periodicamente de acordo com o evento ativo."
            ),
            "highlights": [
                "Rates de XP, reprodução, consumo e coleta calibrados por evento, em todos os mapas do cluster.",
                "Rotação periódica — a experiência muda ao longo da temporada, como nos servidores oficiais.",
                "Anúncios no Discord e neste portal quando um novo evento entra em vigor.",
            ],
        },
        "featured_maps": featured_maps,
        "featured_maps_section": featured_section,
        **mural,
    }


def _public_home_mural() -> dict[str, Any]:
    """Mural da home (aviso legado + cards) numa única sessão DB — evita empty-state falso."""
    empty_notice: dict[str, Any] = {
        "title": "",
        "body": "",
        "updated_at": None,
        "updated_by_steam_id": None,
        "has_content": False,
    }
    if not _db_ready():
        return {
            "home_notice": empty_notice,
            "home_cards": [],
            "home_mural_degraded": True,
            "home_mural_message": "Carrossel indisponível — banco ainda inicializando.",
        }
    db = _SessionLocal()
    try:
        from home_notice_service import get_home_notice, list_home_cards

        return {
            "home_notice": get_home_notice(db),
            "home_cards": list_home_cards(db, active_only=True),
            "home_mural_degraded": False,
            "home_mural_message": None,
        }
    except Exception as exc:
        _log_error("public_home_mural", error=str(exc))
        try:
            db.rollback()
        except Exception:
            pass
        return {
            "home_notice": empty_notice,
            "home_cards": [],
            "home_mural_degraded": True,
            "home_mural_message": "Não foi possível carregar o mural agora.",
        }
    finally:
        # force=True: devolve conexão ao pool antes do jsonify/serialização.
        _release_db_session(db, force=True)


@app.route("/api/public/amber-stats", methods=["GET"])
@limiter.limit("120 per minute; 2000 per hour", override_defaults=True)
def public_amber_stats():
    """Totais públicos do Ambarômetro (sem PII)."""
    from amber_ledger import degraded_public_stats, get_public_stats

    _kick_background_db_init()
    _initialize_database_if_needed()
    if not _db_ready():
        payload = degraded_public_stats(
            message="Banco ainda inicializando",
            currency=_public_currency(),
        )
        resp = make_response(jsonify(payload))
        resp.headers["Cache-Control"] = "no-cache"
        return resp
    db = _SessionLocal()
    try:
        payload = get_public_stats(db, currency=_public_currency)
    except Exception as exc:
        _log_error("public_amber_stats", error=str(exc))
        try:
            db.rollback()
            from amber_ledger import _ensure_schema_ready

            _ensure_schema_ready(db)
            payload = get_public_stats(db, currency=_public_currency, force_refresh=True)
        except Exception as retry_exc:
            _log_error("public_amber_stats_retry", error=str(retry_exc))
            payload = degraded_public_stats(
                message="Erro ao carregar estatísticas",
                currency=_public_currency(),
            )
    finally:
        _release_db_session(db, force=True)
    resp = make_response(jsonify(payload))
    resp.headers["Cache-Control"] = "no-cache" if payload.get("degraded") else "public, max-age=60"
    return resp


@app.route("/api/public/exchange-rates", methods=["GET"])
@limiter.limit("120 per minute; 2000 per hour", override_defaults=True)
def public_exchange_rates():
    """Cotações BRL → USD/EUR para estimativas na UI (cache 1h no servidor)."""
    payload = get_exchange_rates()
    resp = make_response(jsonify({"ok": True, **payload}))
    resp.headers["Cache-Control"] = "public, max-age=300"
    return resp


# Ã¢â€â‚¬Ã¢â€â‚¬ Catalog (público, sem autenticação) Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬

def _public_catalog_sources_fingerprint() -> str:
    """Invalida cache se o catalog.json configurado ou settings.json mudarem."""
    try:
        st_m = _STATE_FILE.stat().st_mtime_ns if _STATE_FILE.exists() else 0
    except OSError:
        st_m = -1
    return f"{_configured_catalog_fingerprint_part()}|{st_m}"


def _get_cached_catalog_payload() -> tuple[dict[str, Any], str]:
    """HIT / STALE / MISS — enrich O(n) fora do lock (single-flight + SWR)."""
    now = time.monotonic()
    fp = _public_catalog_sources_fingerprint()
    with _PUBLIC_CATALOG_CACHE_LOCK:
        cached = _PUBLIC_CATALOG_CACHE.get("payload")
        expires = float(_PUBLIC_CATALOG_CACHE.get("expires") or 0)
        cache_fp = _PUBLIC_CATALOG_CACHE.get("fingerprint")
        built_at = float(_PUBLIC_CATALOG_CACHE.get("built_at") or 0)
        if isinstance(cached, dict) and cache_fp == fp and now < expires:
            return cached, "HIT"
        stale = None
        if (
            isinstance(cached, dict)
            and cache_fp == fp
            and built_at > 0
            and (now - built_at) < _PUBLIC_CATALOG_STALE_MAX_SEC
        ):
            stale = cached

    if stale is not None:
        if _PUBLIC_CATALOG_BUILD_SLOTS.acquire(blocking=False):
            def _bg_refresh() -> None:
                try:
                    t_build = time.perf_counter()
                    payload = _build_catalog_payload()
                    _store_catalog_payload(
                        payload, int((time.perf_counter() - t_build) * 1000)
                    )
                except Exception as exc:
                    log.warning("catalog cache refresh failed: %s", exc)
                finally:
                    _PUBLIC_CATALOG_BUILD_SLOTS.release()

            threading.Thread(
                target=_bg_refresh, daemon=True, name="catalog-swr"
            ).start()
        return stale, "STALE"

    acquired = _PUBLIC_CATALOG_BUILD_SLOTS.acquire(timeout=8.0)
    try:
        now = time.monotonic()
        fp = _public_catalog_sources_fingerprint()
        with _PUBLIC_CATALOG_CACHE_LOCK:
            cached = _PUBLIC_CATALOG_CACHE.get("payload")
            expires = float(_PUBLIC_CATALOG_CACHE.get("expires") or 0)
            cache_fp = _PUBLIC_CATALOG_CACHE.get("fingerprint")
            if isinstance(cached, dict) and cache_fp == fp and now < expires:
                return cached, "HIT"
            if isinstance(cached, dict) and cache_fp == fp:
                return cached, "STALE"
        if not acquired:
            _PUBLIC_CATALOG_READY.wait(timeout=2.0)
            with _PUBLIC_CATALOG_CACHE_LOCK:
                cached = _PUBLIC_CATALOG_CACHE.get("payload")
                if isinstance(cached, dict):
                    return cached, "STALE"
            t_build = time.perf_counter()
            payload = _build_catalog_payload()
            return _store_catalog_payload(
                payload, int((time.perf_counter() - t_build) * 1000)
            ), "MISS"
        t_build = time.perf_counter()
        payload = _build_catalog_payload()
        return _store_catalog_payload(
            payload, int((time.perf_counter() - t_build) * 1000)
        ), "MISS"
    finally:
        if acquired:
            _PUBLIC_CATALOG_BUILD_SLOTS.release()


def _store_catalog_payload(payload: dict[str, Any], built_ms: int) -> dict[str, Any]:
    fp = _public_catalog_sources_fingerprint()
    with _PUBLIC_CATALOG_CACHE_LOCK:
        _PUBLIC_CATALOG_CACHE.update({
            "payload": payload,
            "expires": time.monotonic() + _PUBLIC_CATALOG_CACHE_TTL_SEC,
            "fingerprint": fp,
            "built_ms": built_ms,
            "built_at": time.monotonic(),
        })
    _PUBLIC_CATALOG_READY.set()
    return payload


def _build_catalog_payload() -> dict:
    """Monta o catálogo público (itens, kits, pacotes) — reutilizado pelo bootstrap."""
    from ark_species_registry import TIER_ICON_URLS
    from catalog_enrich import CATEGORY_ICONS, enrich_catalog_payload

    s = _load_settings()
    resolved_path, data, catalog_note = _resolve_shop_catalog(persist_healed_path=False)
    config_path = resolved_path
    items = data.get("Items") or data.get("ShopItems") or {}
    kits = data.get("Kits") or {}
    items, kits = enrich_catalog_payload(items, kits)
    # Publica apenas o bônus efetivo por produto de licença para o catálogo
    # separar visualmente benefícios especiais dos que geram Âmbares por tempo.
    # A origem continua sendo a configuração TimedPointsReward já usada pelo jogo.
    timed_amounts = _timed_points_groups_amounts()
    for item_id, entry in items.items():
        if not isinstance(entry, dict) or not _is_catalog_license_item(entry, str(item_id)):
            continue
        group = _catalog_license_group(entry, str(item_id))
        entry["license_timed_bonus"] = _timed_points_bonus_for_group(
            group, amounts=timed_amounts,
        ) if group else 0
    settings_block = data.get("Settings") or {}
    shop_name = _public_brand_name(
        settings_block.get("ShopName")
        or data.get("ShopName")
        or data.get("shop_name")
        or _DEFAULT_PUBLIC_BRAND
    )
    packages = _load_point_packages()
    fx = get_exchange_rates()
    enriched_packages = []
    for p in packages:
        entry = dict(p)
        est = estimate_foreign(float(p.get("price_brl", 0) or 0), fx["rates"])
        entry["estimate_usd"] = est["USD"]
        entry["estimate_eur"] = est["EUR"]
        enriched_packages.append(entry)
    public_url = str(s.get("public_url") or "").strip() or DEFAULT_SHOP_PUBLIC_URL

    def _kit_price(kit_id: str) -> int | None:
        raw = (kits.get(kit_id) or data.get("Kits", {}).get(kit_id) or {})
        if not isinstance(raw, dict):
            return None
        price = raw.get("Price")
        return int(price) if price is not None else None

    def _kit_perms(kit_id: str) -> str:
        raw = (kits.get(kit_id) or data.get("Kits", {}).get(kit_id) or {})
        if not isinstance(raw, dict):
            return ""
        return str(raw.get("Permissions") or "")

    placeholder_kits_detected = False
    try:
        from src.catalog_sync import catalog_has_placeholder_kit_prices

        placeholder_kits_detected = catalog_has_placeholder_kit_prices(data)
    except Exception:
        pass

    items_n = len(items) if isinstance(items, dict) else 0
    kits_n = len(kits) if isinstance(kits, dict) else 0
    try:
        from dino_levels import collect_level_options, dino_level_max

        dino_level_options = collect_level_options(
            e for e in (items or {}).values()
            if isinstance(e, dict) and str(e.get("Type") or "").lower() == "dino"
        )
        dino_level_cap = dino_level_max(s)
    except Exception:
        dino_level_options, dino_level_cap = [], 500
    catalog_meta = {
        "dino_levels": dino_level_options,
        "dino_level_max": dino_level_cap,
        "config_path": str(config_path.resolve()) if config_path.exists() else str(config_path),
        "config_exists": config_path.is_file(),
        "items_count": items_n,
        "kits_count": kits_n,
        "catalog_empty": items_n + kits_n == 0,
        "catalog_note": catalog_note,
        "placeholder_kits_detected": placeholder_kits_detected,
        "vip_sample": {
            "vip_bronze": {"price": _kit_price("vip_bronze"), "permissions": _kit_perms("vip_bronze")},
            "ouro": {"price": _kit_price("ouro"), "permissions": _kit_perms("ouro")},
            "diamante": {"price": _kit_price("diamante"), "permissions": _kit_perms("diamante")},
            "kit_tek_padrao_alfa": {"price": _kit_price("kit_tek_padrao_alfa")},
        },
    }

    return {
        "items": items,
        "kits": kits,
        "shop_name": shop_name,
        "point_packages": enriched_packages,
        "currency": _public_currency(),
        "pix_enabled": _pix_enabled(),
        "card_enabled": _payments_enabled(),
        "paypal_enabled": _paypal_enabled(),
        "paypal_qr_url": _paypal_qr_url(),
        "paypal_instructions": _paypal_instructions(),
        "boleto_mp_enabled": _boleto_mp_enabled(),
        "boleto_manual_enabled": _boleto_manual_enabled(),
        "boleto_manual_instructions": _boleto_manual_instructions(),
        "mp_sandbox": _mp_sandbox(),
        "public_url": public_url,
        "shop_url": public_url,
        "exchange_rates": fx,
        "tier_icon_urls": TIER_ICON_URLS,
        "category_icons": CATEGORY_ICONS,
        "catalog_meta": catalog_meta,
    }


def _catalog_fingerprint(catalog: dict) -> str:
    """Impressão digital barata para invalidar cache local do catálogo."""
    meta = catalog.get("catalog_meta") or {}
    basis = "|".join(str(x) for x in (
        meta.get("items_count"),
        meta.get("kits_count"),
        len(catalog.get("point_packages") or []),
        catalog.get("shop_name"),
        catalog.get("currency", {}).get("singular") if isinstance(catalog.get("currency"), dict) else None,
        bool(catalog.get("pix_enabled")),
        bool(catalog.get("card_enabled")),
        bool(catalog.get("paypal_enabled")),
    ))
    return hashlib.sha1(basis.encode("utf-8")).hexdigest()[:16]


@app.route("/api/catalog/dino-levels", methods=["GET"])
def get_catalog_dino_levels():
    """Níveis existentes no catálogo (chips dinâmicos da aba Dinos) + teto de cadastro."""
    catalog, _status = _get_cached_catalog_payload()
    meta = (catalog or {}).get("catalog_meta") or {}
    return jsonify({
        "ok": True,
        "levels": meta.get("dino_levels") or [],
        "max_level": meta.get("dino_level_max"),
    })


@app.route("/api/catalog", methods=["GET"])
def get_catalog():
    """Retorna catálogo público (itens, kits, pacotes de doação).

    Cache in-memory TTL ~15s (Fase 4, faixa 5–15) + SWR — evita enrich O(n)
    repetido sob fila Waitress. Lista de produtos da loja.
    """
    t0 = time.perf_counter()
    catalog, cache_status = _get_cached_catalog_payload()
    duration_ms = int((time.perf_counter() - t0) * 1000)
    if cache_status == "HIT":
        _record_public_cache_metric("catalog_hits")
    else:
        _record_public_cache_metric("catalog_misses")
    _log(
        "get_catalog",
        duration_ms=duration_ms,
        cache_hit=cache_status == "HIT",
        cache_status=cache_status,
        built_ms=_PUBLIC_CATALOG_CACHE.get("built_ms") or 0,
    )
    fp = _public_catalog_sources_fingerprint()
    return _respond_public_cached_json(
        catalog,
        fingerprint=fp,
        cache_control=(
            f"public, max-age={int(_PUBLIC_CATALOG_CACHE_TTL_SEC)}, stale-while-revalidate=120"
        ),
        cache_header="X-Catalog-Cache",
        cache_status=cache_status,
    )


@app.route("/api/public/catalog-dinos", methods=["GET"])
@limiter.limit("60 per minute")
def public_catalog_dinos():
    """Auditoria pública: dinos (qualquer nível) gerados via catálogo (sem Steam ID cru)."""
    if (err := _require_db()) is not None:
        return err
    level_raw = str(request.args.get("level") or "").strip()
    level: int | None = None
    if level_raw:
        from dino_levels import dino_level_max, parse_dino_level

        _lvl_cap = dino_level_max(_load_settings())
        level = parse_dino_level(level_raw, max_level=_lvl_cap)
        if level is None:
            return jsonify({
                "ok": False,
                "error": f"level deve ser um inteiro entre 1 e {_lvl_cap}",
            }), 400
    species = str(request.args.get("species") or "").strip() or None
    try:
        page = int(request.args.get("page") or 1)
    except ValueError:
        page = 1
    try:
        page_size = int(request.args.get("page_size") or request.args.get("per_page") or 50)
    except ValueError:
        page_size = 50
    db = _get_db_session()
    if db is None:
        return jsonify({"ok": False, "error": "Database not available"}), 500
    try:
        from catalog_dino_audit_service import list_public_catalog_dinos

        result = list_public_catalog_dinos(
            db,
            level=level,
            species=species,
            page=page,
            page_size=page_size,
        )
        # Nicknames ausentes no momento da entrega são resolvidos via Steam em
        # background; os SteamIDs nunca são enviados ao cliente.
        _schedule_steam_persona_backfill(result.pop("_missing_steam_ids", []))
        return jsonify(result)
    except Exception as exc:
        _log_error("public_catalog_dinos", error=str(exc))
        return jsonify({"ok": False, "error": str(exc)}), 500
    finally:
        _release_db_session(db)


@app.route("/api/plugin/catalog-dino/lookup", methods=["POST", "GET"])
@api_key_required(allow_admin_session=False)
@limiter.limit("120 per minute")
def plugin_catalog_dino_lookup():
    """Plugin: resolve public_code a partir de dino_id1/dino_id2 ou canonical_id."""
    if (err := _require_db()) is not None:
        return err
    body: dict = {}
    if request.method == "POST":
        raw = request.get_json(silent=True)
        if isinstance(raw, dict):
            body = raw
    else:
        body = {
            "dino_id1": request.args.get("dino_id1"),
            "dino_id2": request.args.get("dino_id2"),
            "canonical_id": request.args.get("canonical_id")
            or request.args.get("canonical")
            or request.args.get("id"),
        }
    # Prefer parse flexível do Lab (par / canonical / hex colado).
    from dino_lab_block_service import parse_dino_id_input

    pair = parse_dino_id_input(body)
    db = _get_db_session()
    if db is None:
        return jsonify({"ok": False, "error": "Database not available"}), 500
    try:
        from catalog_dino_audit_service import lookup_catalog_dino_by_identity

        if pair:
            result = lookup_catalog_dino_by_identity(
                db, dino_id1=pair[0], dino_id2=pair[1]
            )
        else:
            result = lookup_catalog_dino_by_identity(
                db,
                dino_id1=body.get("dino_id1"),
                dino_id2=body.get("dino_id2"),
                canonical=str(
                    body.get("canonical_id")
                    or body.get("canonical")
                    or body.get("id")
                    or ""
                ),
            )
        status = 400 if result.get("error") == "invalid_id" else 200
        return jsonify(result), status
    except Exception as exc:
        _log_error("plugin_catalog_dino_lookup", error=str(exc))
        return jsonify({"ok": False, "found": False, "error": str(exc)}), 500
    finally:
        _release_db_session(db)


@app.route("/api/store/bootstrap", methods=["GET"])
@limiter.limit("60 per minute; 1200 per hour", override_defaults=True)
def store_bootstrap():
    """Warmup agregado: catálogo + me + kit_limits + entitlements num único JSON.

    Path quente:
    - catálogo primeiro (cache TTL partilhado; zero DB / zero I/O externo bloqueante)
    - 1 sessão DB para me + entitlements + kit_limits (sem DDL, sem Steam API;
      shop_config pré-lido — sem I/O de catálogo com sessão aberta)
    - budget ~2.5s → devolve parcial em vez de long_transaction 24–170s
    """
    t0 = time.perf_counter()
    timing: dict[str, int] = {}
    partial = False
    partial_sections: list[str] = []

    t_cat = time.perf_counter()
    catalog, catalog_cache_status = _get_cached_catalog_payload()
    timing["catalog_ms"] = int((time.perf_counter() - t_cat) * 1000)
    timing["catalog_cache_hit"] = 1 if catalog_cache_status == "HIT" else 0
    timing["catalog_cache_status"] = catalog_cache_status
    # Pré-ler catálogo para kit_limits — evita I/O com sessão MySQL aberta.
    shop_config = _peek_shop_config()

    kit_limits = None
    entitlements = None
    timed_points_total = None
    steam_id = str(_steam_id_from_session() or "")
    me: dict[str, Any]

    if not steam_id:
        me = _build_auth_me_payload()
    elif not _db_ready():
        me = _build_auth_me_payload()
    else:
        # Self-heal de índices em background — nunca no path HTTP.
        _hot_path_indexes_ready_or_schedule("store_bootstrap")
        db = _SessionLocal()
        try:
            t_me = time.perf_counter()
            me = _build_auth_me_payload(db=db)
            timing["me_ms"] = int((time.perf_counter() - t_me) * 1000)

            budget = _STORE_BOOTSTRAP_BUDGET_MS
            elapsed_so_far = int((time.perf_counter() - t0) * 1000)
            skip_heavy = bool(budget > 0 and elapsed_so_far >= max(800, int(budget * 0.7)))

            if skip_heavy:
                partial = True
                partial_sections.extend(["entitlements", "kit_limits"])
            else:
                t_ent = time.perf_counter()
                try:
                    ents = _get_player_entitlements(steam_id, db=db, allow_ddl=False)
                    entitlements = ents
                    timed_points_total = _compute_timed_points_total(
                        [e["group"] for e in ents]
                    )
                except Exception as exc:
                    _log_error(
                        "store_bootstrap.entitlements",
                        steam_id=steam_id,
                        error=str(exc),
                    )
                    partial = True
                    partial_sections.append("entitlements")
                timing["ents_ms"] = int((time.perf_counter() - t_ent) * 1000)

                elapsed_so_far = int((time.perf_counter() - t0) * 1000)
                if budget > 0 and elapsed_so_far >= budget:
                    partial = True
                    partial_sections.append("kit_limits")
                else:
                    t_kit = time.perf_counter()
                    try:
                        kit_limits = _build_player_kit_limits(
                            db, steam_id, shop_config=shop_config
                        )
                    except Exception as exc:
                        _log_error(
                            "store_bootstrap.kit_limits",
                            steam_id=steam_id,
                            error=str(exc),
                        )
                        try:
                            db.rollback()
                        except Exception:
                            pass
                        partial = True
                        partial_sections.append("kit_limits")
                    timing["kit_ms"] = int((time.perf_counter() - t_kit) * 1000)
        finally:
            _release_db_session(db, force=True)

    timing["total_ms"] = int((time.perf_counter() - t0) * 1000)
    _log(
        "store_bootstrap",
        elapsed_ms=timing["total_ms"],
        **timing,
        authenticated=bool(me.get("authenticated")),
        partial=partial,
        partial_sections=partial_sections,
    )

    body: dict[str, Any] = {
        "ok": True,
        "me": me,
        "catalog": catalog,
        "kit_limits": kit_limits,
        "entitlements": entitlements,
        "timed_points_total": timed_points_total,
        "fingerprint": _catalog_fingerprint(catalog),
        "server_time": _now().isoformat(),
        "timing": timing,
    }
    if partial:
        body["partial"] = True
        body["partial_sections"] = partial_sections
    resp = jsonify(body)
    resp.headers["Cache-Control"] = "private, no-store, max-age=0"
    resp.headers["X-Catalog-Cache"] = catalog_cache_status
    return resp


# Ã¢â€â‚¬Ã¢â€â‚¬ Downloads (público + admin CRUD) Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬

_VERSION_JSON = _BUNDLE_DIR / "version.json"
if not _VERSION_JSON.is_file() and not getattr(sys, "frozen", False):
    _VERSION_JSON = Path(__file__).resolve().parent.parent.parent / "version.json"


def _get_project_release() -> dict:
    """Lê version.json e retorna os dados da versão atual do projeto."""
    try:
        if _VERSION_JSON.exists():
            return json.loads(_VERSION_JSON.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {}


def _load_downloads() -> list:
    """Retorna links de utilidades cadastrados manualmente no config.json."""
    data = _read_catalog_data()
    if not data:
        return []
    return [d for d in (data.get("Downloads") or []) if not d.get("_auto")]


def _save_downloads(downloads: list) -> None:
    """Persiste a lista de downloads no catálogo mestre (com sync aos mapas)."""
    data = _read_catalog_data()
    if not data:
        return
    data["Downloads"] = downloads
    if not _write_catalog_data(data):
        log.error("Erro ao salvar downloads no catálogo mestre")


_DEFAULT_FEATURED_MAPS_INTRO = (
    "O ARKLAND não é só mais um cluster — somos um ecossistema construído em torno de mapas MOD "
    "de alta qualidade. A maioria dos nossos servidores roda cenários customizados, curados à mão "
    "para PvE/PvP, performance em dedicado e integração total com eventos sazonais."
)

# Mapas oficiais vanilla — demais nomes são tratados como MOD na home.
_OFFICIAL_ARK_MAP_SLUGS = frozenset({
    "the_island", "the_center", "scorched_earth", "ragnarok", "aberration",
    "extinction", "valguero", "genesis", "genesis_1", "genesis_2", "genesis2",
    "crystal_isles", "lost_island", "fjordur", "aquatica",
})


def _guess_mod_map(server_map: str, display_name: str = "") -> bool:
    from src.server_config_snapshot import norm_slug

    for raw in (server_map, display_name):
        slug = norm_slug(str(raw or ""))
        if slug and slug in _OFFICIAL_ARK_MAP_SLUGS:
            return False
    return True


def _featured_slug_keys(raw: str) -> set[str]:
    """Variantes de slug para casar label curta (CRYSTAL) com Crystal Isles / crystal_isles."""
    from src.server_config_snapshot import norm_slug

    slug = norm_slug(str(raw or ""))
    if not slug:
        return set()
    keys = {slug, slug.replace("_", "")}
    if slug.startswith("the_"):
        rest = slug[4:]
        keys.add(rest)
        keys.add(rest.replace("_", ""))
    parts = [p for p in slug.split("_") if p]
    if len(parts) >= 2:
        keys.add(parts[0])
        keys.add("".join(parts))
        if parts[-1].isdigit():
            keys.add(f"{parts[0]}{parts[-1]}")
            keys.add(f"{parts[0]}_{parts[-1]}")
    # Aliases curtos usados como label na home (GEN2, VOLCANO, …)
    aliases = {
        "gen2": ("genesis_2", "genesis2"),
        "genesis2": ("genesis_2", "gen2"),
        "genesis_2": ("genesis2", "gen2"),
        "crystal": ("crystal_isles", "crystalisles"),
        "crystalisles": ("crystal_isles", "crystal"),
        "crystal_isles": ("crystalisles", "crystal"),
        "volcano": ("the_volcano", "thevolcano"),
        "thevolcano": ("the_volcano", "volcano"),
        "the_volcano": ("volcano", "thevolcano"),
    }
    for key in list(keys):
        for alias in aliases.get(key, ()):
            keys.add(alias)
            keys.add(alias.replace("_", ""))
    return {k for k in keys if k}


def _featured_map_overrides_index(
    manual_maps: list[dict[str, Any]],
    *,
    include_disabled: bool = False,
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Índice de overrides opcionais (texto/badge) por server_id ou slug do nome."""
    by_id: dict[str, dict[str, Any]] = {}
    by_slug: dict[str, dict[str, Any]] = {}
    for m in manual_maps:
        if not include_disabled and m.get("enabled", True) is False:
            continue
        sid = str(m.get("server_id") or "").strip()
        if sid:
            by_id[sid] = m
        for key in (m.get("name"), m.get("id")):
            for slug in _featured_slug_keys(str(key or "")):
                # Preferir chave mais longa já indexada; não sobrescrever com token curto
                prev = by_slug.get(slug)
                if prev is None:
                    by_slug[slug] = m
                elif slug in _featured_slug_keys(str(prev.get("id") or "")) or slug in _featured_slug_keys(
                    str(prev.get("name") or "")
                ):
                    # mesma família — manter entrada com descrição mais completa
                    if str(m.get("description") or "").strip() and not str(prev.get("description") or "").strip():
                        by_slug[slug] = m
    return by_id, by_slug


def _lookup_featured_override(
    srv: dict[str, Any],
    by_id: dict[str, dict[str, Any]],
    by_slug: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    sid = str(srv.get("server_id") or "").strip()
    if sid and sid in by_id:
        return by_id[sid]
    label = str(srv.get("label") or "").strip()
    server_map = str(srv.get("server_map") or "").strip()
    best_for_hit: dict[int, tuple[int, dict[str, Any]]] = {}
    for raw in (label, server_map, sid):
        for key in _featured_slug_keys(raw):
            hit = by_slug.get(key)
            if not hit:
                continue
            oid = id(hit)
            prev = best_for_hit.get(oid)
            if prev is None or len(key) > prev[0]:
                best_for_hit[oid] = (len(key), hit)
    if not best_for_hit:
        return None
    candidates = list(best_for_hit.values())
    candidates.sort(key=lambda item: (-item[0], -len(str(item[1].get("description") or ""))))
    return candidates[0][1]


def _featured_description_fallback(
    srv: dict[str, Any],
    ov: dict[str, Any] | None,
    *,
    defaults: list[dict[str, Any]] | None = None,
) -> str:
    """Descrição do override, ou default do mapa quando o match/admin veio sem texto."""
    if ov:
        desc = str(ov.get("description") or "").strip()
        if desc:
            return desc
    defaults = defaults if defaults is not None else _default_featured_maps()
    _, by_slug = _featured_map_overrides_index(defaults)
    hit = _lookup_featured_override(srv, {}, by_slug)
    if hit:
        return str(hit.get("description") or "").strip()
    if ov:
        hit = _lookup_featured_override(
            {"label": ov.get("name"), "server_map": ov.get("id"), "server_id": ""},
            {},
            by_slug,
        )
        if hit:
            return str(hit.get("description") or "").strip()
    return ""


def _default_featured_maps() -> list[dict[str, Any]]:
    return [
        {
            "id": "brighamia",
            "name": "Brighamia",
            "mod_map": True,
            "description": (
                "Mapa mod de alta qualidade — paisagens únicas, exploração recompensadora e "
                "ótimo desempenho em servidor dedicado. Uma das joias do nosso cluster."
            ),
            "sort_order": 0,
            "enabled": True,
        },
        {
            "id": "alps",
            "name": "Alps",
            "mod_map": True,
            "description": (
                "Mapa mod alpino com biomas dramáticos, rotas de voo desafiadoras e bases "
                "espetaculares. Excelente para tribos que buscam cenário épico e variedade."
            ),
            "sort_order": 1,
            "enabled": True,
        },
        {
            "id": "the_volcano",
            "name": "The Volcano",
            "mod_map": True,
            "description": (
                "Mapa mod vulcânico com biomas extremos, recursos únicos e desafio constante — "
                "ideal para tribos que buscam risco e recompensa."
            ),
            "sort_order": 2,
            "enabled": True,
        },
        {
            "id": "amissa",
            "name": "Amissa",
            "mod_map": True,
            "description": (
                "Mapa mod com paisagens variadas e exploração profunda, integrado ao cluster "
                "com rates e eventos sazonais do ARKLAND."
            ),
            "sort_order": 3,
            "enabled": True,
        },
        {
            "id": "crystal_isles",
            "name": "Crystal Isles",
            "mod_map": False,
            "description": (
                "Mapa oficial com ilhas flutuantes, biomas cristalinos e criaturas exclusivas. "
                "Um dos cenários vanilla mais impressionantes — integrado ao cluster com rates ARKLAND."
            ),
            "sort_order": 4,
            "enabled": True,
        },
        {
            "id": "genesis_2",
            "name": "Genesis 2",
            "mod_map": False,
            "description": (
                "Mapa oficial de endgame com bioma espacial, missões e conteúdo Tek avançado. "
                "Complementa o cluster com a progressão completa da expansão Genesis Part 2."
            ),
            "sort_order": 5,
            "enabled": True,
        },
    ]


def _read_catalog_data() -> dict[str, Any]:
    """Lê catálogo via _resolve_shop_catalog — alinhado ao admin/loja pública."""
    _, data, _ = _resolve_shop_catalog(persist_healed_path=False)
    return dict(data or {})


def _write_catalog_data(data: dict[str, Any]) -> bool:
    """Grava catálogo no mestre canónico e destinos CustomShop (servers.json)."""
    s = _load_settings()
    written, errors = _write_config_all_targets(data, s)
    _invalidate_shop_config_cache()
    if not written:
        if errors:
            log.error("Erro ao salvar config catálogo: %s", errors[0].get("error"))
        return False
    try:
        from src.shop_integration import push_catalog_to_webstore

        master_written = next(
            (w["path"] for w in written if "mestre" in w.get("label", "").lower()),
            _resolve_settings_catalog_path(str(s.get("config_path") or _DEFAULT_CONFIG_PATH)),
        )
        push_catalog_to_webstore(master_written)
    except Exception:
        pass
    if errors:
        log.warning("Catálogo gravado parcialmente: %s", errors)
    return True


def _load_featured_maps_raw(catalog: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Overrides gravados no catálogo (texto, badge, ativo). Sem defaults embutidos."""
    data = catalog if isinstance(catalog, dict) else _read_catalog_data()
    raw = data.get("FeaturedMaps")
    if not isinstance(raw, list) or not raw:
        return []
    out: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        out.append({
            "id": str(item.get("id") or name.lower().replace(" ", "_"))[:48],
            "name": name,
            "mod_map": bool(item.get("mod_map", False)),
            "description": str(item.get("description") or "").strip(),
            "sort_order": int(item.get("sort_order", 0) or 0),
            "enabled": item.get("enabled", True) is not False,
            "server_id": str(item.get("server_id") or "").strip(),
        })
    out.sort(key=lambda m: (int(m.get("sort_order", 0) or 0), m.get("name", "")))
    return out


def _home_servers_for_featured(
    servers: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Servidores sincronizados que entram na home (show_on_home)."""
    if servers is None:
        servers = _load_servers(decrypt_secrets=False)
    out: list[dict[str, Any]] = []
    for srv in servers or []:
        if not isinstance(srv, dict):
            continue
        if not str(srv.get("server_id") or "").strip():
            continue
        if srv.get("show_on_home", True) is False:
            continue
        out.append(srv)
    return out


def _reconcile_featured_maps(
    servers: list[dict[str, Any]] | None = None,
    catalog: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Lista da página Mapas da Home: só servidores syncados agora.

    Texto promocional, badge Mod/oficial, ordem e «ativo» salvos para um mapa
    que ainda existe são preservados. Entrada antiga do catálogo ou default
    embutido que não casa com um servidor atual não volta para a lista.
    """
    home_servers = _home_servers_for_featured(servers)
    stored = _load_featured_maps_raw(catalog)
    by_id, by_slug = _featured_map_overrides_index(stored, include_disabled=True)
    used_ids: set[str] = set()
    out: list[dict[str, Any]] = []
    ordered = sorted(
        home_servers,
        key=lambda s: str(s.get("label") or s.get("server_id") or "").lower(),
    )
    for idx, srv in enumerate(ordered):
        sid = str(srv.get("server_id") or "").strip()
        label = str(srv.get("label") or sid).strip()
        server_map = str(srv.get("server_map") or "").strip()
        ov = _lookup_featured_override(srv, by_id, by_slug)
        ov_id = str(ov.get("id") or "").strip() if ov else ""
        if ov_id and ov_id in used_ids:
            ov = None
            ov_id = ""
        if ov_id:
            used_ids.add(ov_id)
        if ov:
            name = str(ov.get("name") or label).strip() or label
            mod_map = (
                bool(ov.get("mod_map"))
                if "mod_map" in ov
                else _guess_mod_map(server_map, name)
            )
            description = str(ov.get("description") or "").strip()
            sort_order = int(ov.get("sort_order", idx) or 0)
            enabled = ov.get("enabled", True) is not False
            map_id = ov_id or sid
            server_id = sid
        else:
            name = label or server_map or sid
            mod_map = _guess_mod_map(server_map, name)
            description = ""
            sort_order = 1000 + idx
            enabled = True
            map_id = sid
            server_id = sid
        if not description:
            description = _featured_description_fallback(srv, ov)
        out.append({
            "id": map_id[:48],
            "name": name,
            "mod_map": mod_map,
            "description": description,
            "sort_order": sort_order,
            "enabled": enabled,
            "server_id": server_id,
        })
    out.sort(key=lambda m: (int(m.get("sort_order", 0) or 0), str(m.get("name") or "")))
    return out


def _save_featured_maps(maps: list[dict[str, Any]]) -> bool:
    data = _read_catalog_data()
    if not data:
        return False
    data["FeaturedMaps"] = maps
    return _write_catalog_data(data)


def _featured_maps_section_meta(catalog: dict[str, Any] | None = None) -> dict[str, str]:
    data = catalog if isinstance(catalog, dict) else _read_catalog_data()
    settings = data.get("Settings") or {}
    return {
        "title": str(settings.get("HomeMapsTitle") or "Mapas do cluster").strip(),
        "intro": str(settings.get("HomeMapsIntro") or _DEFAULT_FEATURED_MAPS_INTRO).strip(),
    }


def _load_featured_maps_public(
    *,
    servers: list[dict[str, Any]] | None = None,
    catalog: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    from src.server_config_snapshot import (
        build_snapshot_indexes,
        match_snapshot_for_map,
        snapshot_public_view,
    )

    if servers is None:
        servers = _load_servers(decrypt_secrets=False)
    rows = [
        row for row in _reconcile_featured_maps(servers, catalog)
        if row.get("enabled", True) is not False
    ]
    by_sid = {
        str(s.get("server_id") or "").strip(): s
        for s in (servers or [])
        if isinstance(s, dict) and str(s.get("server_id") or "").strip()
    }
    snap_indexes = None
    out: list[dict[str, Any]] = []
    for row in rows:
        sid = str(row.get("server_id") or "").strip()
        srv = by_sid.get(sid) if sid else None
        entry: dict[str, Any] = {
            "name": row.get("name") or "",
            "mod_map": bool(row.get("mod_map")),
            "description": str(row.get("description") or ""),
        }
        snap = srv.get("config_snapshot") if isinstance(srv, dict) else None
        stats = snapshot_public_view(snap) if isinstance(snap, dict) else None
        if not stats:
            if snap_indexes is None:
                snap_indexes = build_snapshot_indexes(servers)
            stats = match_snapshot_for_map(
                {
                    "server_id": sid,
                    "name": row.get("name"),
                    "id": row.get("id") or sid,
                },
                *snap_indexes,
            )
        if stats:
            entry["stats"] = stats
        out.append(entry)
    return out


@app.route("/api/featured-maps", methods=["GET"])
def get_featured_maps():
    return jsonify({"ok": True, "maps": _load_featured_maps_public()})


@app.route("/api/featured-maps/admin", methods=["GET"])
@admin_required
def get_featured_maps_admin():
    section = _featured_maps_section_meta()
    return jsonify({
        "ok": True,
        "maps": _reconcile_featured_maps(),
        "section": section,
    })


@app.route("/api/featured-maps/settings", methods=["PUT"])
@admin_required
def save_featured_maps_settings():
    body = request.get_json(force=True, silent=True) or {}
    data = _read_catalog_data()
    if not data:
        return jsonify({"ok": False, "error": "config.json não encontrado"}), 400
    settings = data.setdefault("Settings", {})
    if "title" in body:
        settings["HomeMapsTitle"] = str(body.get("title") or "").strip()
    if "intro" in body:
        settings["HomeMapsIntro"] = str(body.get("intro") or "").strip()
    if not _write_catalog_data(data):
        return jsonify({"ok": False, "error": "Falha ao salvar config"}), 500
    return jsonify({"ok": True, "section": _featured_maps_section_meta()})


@app.route("/api/featured-maps", methods=["POST"])
@admin_required
def create_featured_map():
    body = request.get_json(force=True, silent=True) or {}
    name = str(body.get("name", "")).strip()
    if not name:
        return jsonify({"ok": False, "error": "name é obrigatório"}), 400
    import uuid as _uuid
    maps = _load_featured_maps_raw()
    entry = {
        "id": str(body.get("id") or _uuid.uuid4().hex[:8]),
        "name": name,
        "mod_map": body.get("mod_map", True) is not False,
        "description": str(body.get("description", "")).strip(),
        "sort_order": int(body.get("sort_order", len(maps)) or 0),
        "enabled": body.get("enabled", True) is not False,
        "server_id": str(body.get("server_id") or "").strip(),
    }
    existing_ids = {m.get("id") for m in maps}
    while entry["id"] in existing_ids:
        entry["id"] = _uuid.uuid4().hex[:8]
    maps.append(entry)
    if not _save_featured_maps(maps):
        return jsonify({"ok": False, "error": "Falha ao salvar"}), 500
    _log("featured_map_created", id=entry["id"], name=name, admin=_steam_id_from_session())
    return jsonify({"ok": True, "map": entry})


@app.route("/api/featured-maps/<map_id>", methods=["PUT"])
@admin_required
def update_featured_map(map_id: str):
    body = request.get_json(force=True, silent=True) or {}
    maps = _load_featured_maps_raw()
    for i, m in enumerate(maps):
        if m.get("id") == map_id:
            maps[i] = {
                "id": map_id,
                "name": str(body.get("name", m.get("name", ""))).strip(),
                "mod_map": body.get("mod_map", m.get("mod_map", True)) is not False,
                "description": str(body.get("description", m.get("description", ""))).strip(),
                "sort_order": int(body.get("sort_order", m.get("sort_order", 0)) or 0),
                "enabled": body.get("enabled", m.get("enabled", True)) is not False,
                "server_id": str(body.get("server_id", m.get("server_id", "")) or "").strip(),
            }
            if not _save_featured_maps(maps):
                return jsonify({"ok": False, "error": "Falha ao salvar"}), 500
            _log("featured_map_updated", id=map_id, admin=_steam_id_from_session())
            return jsonify({"ok": True, "map": maps[i]})
    live = next(
        (
            row for row in _reconcile_featured_maps()
            if row.get("id") == map_id or row.get("server_id") == map_id
        ),
        None,
    )
    if not live:
        return jsonify({"ok": False, "error": "Mapa não encontrado"}), 404
    entry = {
        "id": map_id,
        "name": str(body.get("name", live.get("name", ""))).strip(),
        "mod_map": body.get("mod_map", live.get("mod_map", True)) is not False,
        "description": str(body.get("description", live.get("description", ""))).strip(),
        "sort_order": int(body.get("sort_order", live.get("sort_order", 0)) or 0),
        "enabled": body.get("enabled", live.get("enabled", True)) is not False,
        "server_id": str(body.get("server_id", live.get("server_id", "")) or "").strip(),
    }
    maps.append(entry)
    if not _save_featured_maps(maps):
        return jsonify({"ok": False, "error": "Falha ao salvar"}), 500
    _log("featured_map_updated", id=map_id, admin=_steam_id_from_session())
    return jsonify({"ok": True, "map": entry})


@app.route("/api/featured-maps/<map_id>", methods=["DELETE"])
@admin_required
def delete_featured_map(map_id: str):
    maps = _load_featured_maps_raw()
    live = next(
        (
            row for row in _reconcile_featured_maps()
            if row.get("id") == map_id or row.get("server_id") == map_id
        ),
        None,
    )
    if live:
        # Servidor ainda sincronizado: esconde da home pública e mantém o texto.
        found = False
        for i, m in enumerate(maps):
            if m.get("id") == map_id or m.get("id") == live.get("id"):
                updated = dict(m)
                updated["enabled"] = False
                updated["server_id"] = str(live.get("server_id") or m.get("server_id") or "")
                maps[i] = updated
                found = True
                break
        if not found:
            maps.append({
                "id": str(live.get("id") or map_id)[:48],
                "name": str(live.get("name") or map_id),
                "mod_map": bool(live.get("mod_map")),
                "description": str(live.get("description") or ""),
                "sort_order": int(live.get("sort_order", 0) or 0),
                "enabled": False,
                "server_id": str(live.get("server_id") or ""),
            })
        if not _save_featured_maps(maps):
            return jsonify({"ok": False, "error": "Falha ao salvar"}), 500
        _log("featured_map_deleted", id=map_id, admin=_steam_id_from_session())
        return jsonify({"ok": True, "removed": 1, "enabled": False})
    new_list = [m for m in maps if m.get("id") != map_id]
    if len(new_list) == len(maps):
        return jsonify({"ok": False, "error": "Mapa não encontrado"}), 404
    if not _save_featured_maps(new_list):
        return jsonify({"ok": False, "error": "Falha ao salvar"}), 500
    _log("featured_map_deleted", id=map_id, admin=_steam_id_from_session())
    return jsonify({"ok": True, "removed": 1})


@app.route("/api/downloads", methods=["GET"])
def get_downloads():
    """Retorna links de download (público)."""
    return jsonify({"ok": True, "downloads": _load_downloads()})


@app.route("/api/downloads", methods=["POST"])
@admin_required
def create_download():
    """Cria um novo link de download."""
    body = request.get_json(force=True, silent=True) or {}
    label = str(body.get("label", "")).strip()
    url   = str(body.get("url",   "")).strip()
    if not label or not url:
        return jsonify({"ok": False, "error": "label e url são obrigatórios"}), 400
    import uuid as _uuid
    entry = {
        "id":          body.get("id") or _uuid.uuid4().hex[:8],
        "label":       label,
        "description": str(body.get("description", "")).strip(),
        "url":         url,
        "icon":        str(body.get("icon", "link")).strip() or "link",
        "category":    str(body.get("category", "Geral")).strip() or "Geral",
    }
    downloads = _load_downloads()
    # Garante que o id é único
    existing_ids = {d.get("id") for d in downloads}
    while entry["id"] in existing_ids:
        entry["id"] = _uuid.uuid4().hex[:8]
    downloads.append(entry)
    _save_downloads(downloads)
    _log("download_created", id=entry["id"], label=label, admin=_steam_id_from_session())
    return jsonify({"ok": True, "download": entry})


@app.route("/api/downloads/<dl_id>", methods=["PUT"])
@admin_required
def update_download(dl_id: str):
    """Atualiza um link de download existente."""
    body = request.get_json(force=True, silent=True) or {}
    downloads = _load_downloads()
    for i, d in enumerate(downloads):
        if d.get("id") == dl_id:
            downloads[i] = {
                "id":          dl_id,
                "label":       str(body.get("label", d.get("label", ""))).strip(),
                "description": str(body.get("description", d.get("description", ""))).strip(),
                "url":         str(body.get("url", d.get("url", ""))).strip(),
                "icon":        str(body.get("icon", d.get("icon", "link"))).strip() or "link",
                "category":    str(body.get("category", d.get("category", "Geral"))).strip() or "Geral",
            }
            _save_downloads(downloads)
            _log("download_updated", id=dl_id, admin=_steam_id_from_session())
            return jsonify({"ok": True, "download": downloads[i]})
    return jsonify({"ok": False, "error": "Download não encontrado"}), 404


@app.route("/api/downloads/<dl_id>", methods=["DELETE"])
@admin_required
def delete_download(dl_id: str):
    """Remove um link de download."""
    downloads = _load_downloads()
    new_list = [d for d in downloads if d.get("id") != dl_id]
    if len(new_list) == len(downloads):
        return jsonify({"ok": False, "error": "Download não encontrado"}), 404
    _save_downloads(new_list)
    _log("download_deleted", id=dl_id, admin=_steam_id_from_session())
    return jsonify({"ok": True})


# Ã¢â€â‚¬Ã¢â€â‚¬ Versão / release info (público) Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬

@app.route("/api/version", methods=["GET"])
def get_version():
    """Retorna a versão atual do projeto e o link de download do instalador."""
    response = jsonify(_get_project_release())
    response.headers["Cache-Control"] = "no-store, max-age=0"
    return response


# Ã¢â€â‚¬Ã¢â€â‚¬ Admin: pontos e entregas (banco + fila plugin) Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬

@app.route("/api/admin/points", methods=["POST"])
@admin_required
@limiter.limit("60 per hour")
def admin_points():
    body = request.get_json(force=True)
    action = str(body.get("action", "get")).strip().lower()
    steam_id = str(body.get("steam_id") or body.get("player") or "").strip()
    amount = int(body.get("amount", 0) or 0)
    result = _admin_points_action(action, steam_id, amount)
    status = 200 if result.get("ok") else 400 if "inválida" in str(result.get("error", "")).lower() else 500
    return jsonify(result), status


@app.route("/api/admin/deliver", methods=["POST"])
@admin_required
def admin_deliver():
    return _admin_deliver_order()


@app.route("/api/rcon/status", methods=["GET"])
@admin_required
@limiter.limit("60 per minute")
def rcon_status():
    s = _load_settings()
    server_id = str(request.args.get("server_id") or "").strip() or None
    host, port, password, label = _resolve_rcon_target(server_id, s)
    ok, message = _rcon_test_connection(host, port, password)
    return jsonify({
        "ok": ok,
        "connected": ok,
        "server": label,
        "host": host,
        "port": port,
        "message": message,
    }), 200 if ok else 503


@app.route("/api/admin/cloud-inventory", methods=["GET"])
@admin_required
@limiter.limit("120 per hour")
def admin_cloud_inventory_list():
    """Lista slots da nuvem por grupo e SteamID; os blobs são opacos ao servidor web."""
    if (err := _require_db()) is not None:
        return err
    group = str(request.args.get("group") or "").strip()[:64]
    steam_id = str(request.args.get("steam_id") or "").strip()
    if steam_id and not _is_valid_steamid64(steam_id):
        return jsonify({"ok": False, "error": "SteamID64 inválido"}), 400
    try:
        page = max(1, min(100000, int(request.args.get("page", "1"))))
        page_size = max(1, min(100, int(request.args.get("page_size", "50"))))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "Paginação inválida"}), 400
    db = _SessionLocal()
    try:
        groups = [str(r[0]) for r in db.execute(text(
            "SELECT DISTINCT cloud_group FROM player_cloud_inventory ORDER BY cloud_group"
        )).fetchall()]
        clauses, params = [], {}
        if group:
            clauses.append("i.cloud_group = :group_name")
            params["group_name"] = group
        if steam_id:
            clauses.append("i.steam_id = :steam_id")
            params["steam_id"] = steam_id
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        total = int(db.execute(text("SELECT COUNT(*) FROM player_cloud_inventory i" + where), params).scalar() or 0)
        rows = db.execute(text(
            "SELECT i.cloud_group, i.steam_id, i.slot, i.item_count, i.uploaded_at, i.source_map, "
            "COUNT(b.id) AS blob_count, COALESCE(SUM(LENGTH(b.item_blob)), 0) AS bytes_total "
            "FROM player_cloud_inventory i LEFT JOIN player_cloud_items b "
            "ON b.cloud_group=i.cloud_group AND b.steam_id=i.steam_id AND b.slot=i.slot"
            + where + " GROUP BY i.cloud_group, i.steam_id, i.slot, i.item_count, i.uploaded_at, i.source_map "
            "ORDER BY i.uploaded_at DESC, i.steam_id, i.slot LIMIT :limit OFFSET :offset"
        ), {**params, "limit": page_size, "offset": (page - 1) * page_size}).mappings().all()
        steam_ids = list(dict.fromkeys(str(r["steam_id"]) for r in rows))
        cached_personas: dict[str, str | None] = {}
        if steam_ids:
            cached_personas = {
                str(sid): str(persona) if persona else None
                for sid, persona in db.query(StoreUser.steam_id, StoreUser.steam_persona)
                .filter(StoreUser.steam_id.in_(steam_ids)).all()
            }
        # Finish the read transaction before the persona helper persists fetched
        # names through its own session (important for SQLite installs).
        db.commit()
        personas, persona_meta = _backfill_steam_personas(
            db,
            [(sid, cached_personas.get(sid)) for sid in steam_ids],
            return_status=True,
        )
        payload = [{
            "cloud_group": str(r["cloud_group"]), "steam_id": str(r["steam_id"]),
            "player_name": personas.get(str(r["steam_id"])),
            "slot": int(r["slot"]), "item_count": int(r["item_count"] or 0),
            "blob_count": int(r["blob_count"] or 0), "bytes_total": int(r["bytes_total"] or 0),
            "uploaded_at": str(r["uploaded_at"] or ""), "source_map": str(r["source_map"] or ""),
        } for r in rows]
        return jsonify({"ok": True, "groups": groups, "items": payload, "total": total,
                        "page": page, "page_size": page_size,
                        "steam_api_configured": persona_meta.get("steam_api_configured", False),
                        "steam_persona_warning": persona_meta.get("steam_persona_warning")})
    except Exception as exc:
        log.exception("cloud_inventory_admin_list_failed")
        return jsonify({"ok": False, "error": "Não foi possível ler a nuvem. Confira se a migração cloud_group foi aplicada.",
                        "detail": str(exc)[:240]}), 503
    finally:
        _release_db_session(db, force=True)


@app.route("/api/admin/cloud-inventory/<cloud_group>/<steam_id>", methods=["DELETE"])
@admin_required
@limiter.limit("30 per hour")
def admin_cloud_inventory_purge(cloud_group: str, steam_id: str):
    """Remove os quatro slots do jogador somente dentro do grupo informado."""
    if (err := _require_db()) is not None:
        return err
    cloud_group = str(cloud_group or "").strip()
    steam_id = str(steam_id or "").strip()
    if not cloud_group or len(cloud_group) > 64 or not _is_valid_steamid64(steam_id):
        return jsonify({"ok": False, "error": "Grupo ou SteamID inválido"}), 400
    db = _SessionLocal()
    try:
        db.execute(text("DELETE FROM player_cloud_items WHERE cloud_group=:g AND steam_id=:s"), {"g": cloud_group, "s": steam_id})
        result = db.execute(text("DELETE FROM player_cloud_inventory WHERE cloud_group=:g AND steam_id=:s"), {"g": cloud_group, "s": steam_id})
        db.commit()
        deleted = int(result.rowcount or 0)
        _log("admin_cloud_inventory_purge", admin=_steam_id_from_session(), cloud_group=cloud_group,
             steam_id=steam_id, slots_deleted=deleted)
        return jsonify({"ok": True, "slots_deleted": deleted})
    except Exception as exc:
        db.rollback()
        log.exception("cloud_inventory_admin_purge_failed")
        return jsonify({"ok": False, "error": "Não foi possível remover os dados da nuvem. Confira a migração.",
                        "detail": str(exc)[:240]}), 503
    finally:
        _release_db_session(db, force=True)


@app.route("/api/admin/cloud-inventory/<cloud_group>/<steam_id>/slot/<int:slot>", methods=["GET", "DELETE"])
@admin_required
@limiter.limit("120 per hour")
def admin_cloud_inventory_slot(cloud_group: str, steam_id: str, slot: int):
    if (err := _require_db()) is not None:
        return err
    cloud_group, steam_id = str(cloud_group or "").strip(), str(steam_id or "").strip()
    if not cloud_group or len(cloud_group) > 64 or not _is_valid_steamid64(steam_id) or slot not in range(4):
        return jsonify({"ok": False, "error": "Grupo, SteamID ou slot inválido"}), 400
    db = _SessionLocal()
    try:
        if request.method == "GET":
            rows = db.execute(text(
                "SELECT sort_order, LENGTH(item_blob) AS blob_size, HEX(SUBSTR(item_blob,1,24)) AS preview "
                "FROM player_cloud_items WHERE cloud_group=:g AND steam_id=:s AND slot=:slot ORDER BY sort_order"
            ), {"g": cloud_group, "s": steam_id, "slot": slot}).mappings().all()
            return jsonify({"ok": True, "cloud_group": cloud_group, "steam_id": steam_id, "slot": slot,
                            "items": [{"sort_order": int(r["sort_order"]), "bytes": int(r["blob_size"] or 0),
                                       "hex_preview": str(r["preview"] or "")} for r in rows]})
        db.execute(text("DELETE FROM player_cloud_items WHERE cloud_group=:g AND steam_id=:s AND slot=:slot"),
                   {"g": cloud_group, "s": steam_id, "slot": slot})
        result = db.execute(text("DELETE FROM player_cloud_inventory WHERE cloud_group=:g AND steam_id=:s AND slot=:slot"),
                            {"g": cloud_group, "s": steam_id, "slot": slot})
        db.commit()
        deleted = int(result.rowcount or 0)
        _log("admin_cloud_inventory_slot_purge", admin=_steam_id_from_session(), cloud_group=cloud_group,
             steam_id=steam_id, slot=slot, deleted=deleted)
        return jsonify({"ok": True, "slots_deleted": deleted})
    except Exception as exc:
        db.rollback()
        log.exception("cloud_inventory_admin_slot_failed")
        return jsonify({"ok": False, "error": "Não foi possível acessar esse slot. Confira a migração cloud_group.",
                        "detail": str(exc)[:240]}), 503
    finally:
        _release_db_session(db, force=True)


def _server_agent_token_value(value: Any) -> str:
    """Accept either the raw bearer token or the Server Manager identity code."""
    token = str(value or "").strip()
    if not token:
        return ""
    try:
        encoded = token.encode("ascii")
        encoded += b"=" * (-len(encoded) % 4)
        payload = json.loads(base64.urlsafe_b64decode(encoded).decode("utf-8"))
    except Exception:
        return token
    if isinstance(payload, dict) and all(key in payload for key in ("n", "h", "p", "t")):
        embedded_token = payload.get("t")
        if isinstance(embedded_token, str) and embedded_token.strip():
            return embedded_token.strip()
    return token


def _server_agent_config() -> tuple[str, str]:
    settings = _load_settings()
    return (
        str(settings.get("server_agent_url") or os.environ.get("ARKSHOP_SERVER_AGENT_URL") or os.environ.get("ARKSHOP_TRIBE_LOG_REMOTE_URL") or "").strip().rstrip("/"),
        _server_agent_token_value(settings.get("server_agent_token") or os.environ.get("ARKSHOP_SERVER_AGENT_TOKEN") or os.environ.get("ARKSHOP_TRIBE_LOG_REMOTE_TOKEN") or ""),
    )


@app.route("/api/admin/server-agent/config", methods=["GET"])
@admin_required
@limiter.limit("60 per minute")
def admin_get_server_agent_config():
    settings = _load_settings()
    env_url = os.environ.get("ARKSHOP_SERVER_AGENT_URL") or os.environ.get("ARKSHOP_TRIBE_LOG_REMOTE_URL") or ""
    env_token = os.environ.get("ARKSHOP_SERVER_AGENT_TOKEN") or os.environ.get("ARKSHOP_TRIBE_LOG_REMOTE_TOKEN") or ""
    saved_url = str(settings.get("server_agent_url") or "").strip().rstrip("/")
    saved_token = _server_agent_token_value(settings.get("server_agent_token"))
    url = saved_url or str(env_url).strip().rstrip("/")
    token_set = bool(saved_token or env_token)
    return jsonify({
        "ok": True,
        "url": url,
        "token_set": token_set,
        "configured": bool(url and token_set),
        "source": "site" if saved_url or saved_token else ("environment" if env_url or env_token else "none"),
    })


@app.route("/api/admin/server-agent/config", methods=["POST"])
@admin_required
@limiter.limit("20 per hour")
def admin_save_server_agent_config():
    body = request.get_json(silent=True) or {}
    url = str(body.get("url") or "").strip().rstrip("/")
    token = str(body.get("token") or "").strip()
    clear_token = bool(body.get("clear_token"))
    if len(url) > 500 or len(token) > 2048:
        return jsonify({"ok": False, "error": "URL ou token excede o tamanho permitido."}), 400
    if url:
        parsed = urllib.parse.urlsplit(url)
        if (parsed.scheme not in {"http", "https"} or not parsed.hostname
                or parsed.username or parsed.password or parsed.query or parsed.fragment
                or parsed.path not in {"", "/"}):
            return jsonify({"ok": False, "error": "Informe uma URL http(s) com host e porta opcionais, sem caminho, usuário ou parâmetros."}), 400
    settings = _load_settings()
    settings["server_agent_url"] = url
    if clear_token:
        settings["server_agent_token"] = ""
    elif token:
        settings["server_agent_token"] = _server_agent_token_value(token)
    _save_settings(settings)
    saved_token = str(settings.get("server_agent_token") or "").strip()
    _log("server_agent_config_saved", admin=_steam_id_from_session(), configured=bool(url and saved_token), token_changed=bool(token or clear_token))
    return jsonify({"ok": True, "url": url, "token_set": bool(saved_token), "configured": bool(url and saved_token)})


def _server_agent_request(method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    base, token = _server_agent_config()
    if not base or not token:
        raise RuntimeError("Controle de servidores não configurado. Defina ARKSHOP_SERVER_AGENT_URL e ARKSHOP_SERVER_AGENT_TOKEN no ambiente do site.")
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method, headers={
        "Authorization": f"Bearer {token}", "Accept": "application/json", "Content-Type": "application/json",
    })
    try:
        with urllib.request.urlopen(req, timeout=8.0) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:300]
        if exc.code == 401:
            raise RuntimeError(
                "O agente recusou o token (HTTP 401). Cole o token puro ou o código de identidade completo do Acesso Remoto e salve novamente."
            ) from exc
        raise RuntimeError(f"Agente de servidores respondeu HTTP {exc.code}: {body}") from exc
    if not isinstance(data, dict):
        raise RuntimeError("Resposta inválida do agente de servidores")
    return data


def _valid_agent_server_id(server_id: str) -> bool:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", server_id or ""):
        return False
    payload = _server_agent_request("GET", "/servers")
    return any(str(s.get("id") or "") == server_id for s in payload.get("servers", []) if isinstance(s, dict))


def _parse_agent_list_players(response: str) -> list[dict[str, str]]:
    players = []
    for line in str(response or "").splitlines():
        match = re.search(r"^\s*\d+\.\s*(.+?),\s*(\d{17})\b", line.strip())
        if match:
            players.append({"name": match.group(1).strip(), "steam_id": match.group(2)})
    return players


@app.route("/api/staff/game-servers", methods=["GET"])
@ticket_staff_required
@limiter.limit("60 per minute")
def staff_game_servers():
    try:
        data = _server_agent_request("GET", "/servers")
        servers = data.get("servers", [])
        return jsonify({"ok": True, "servers": [{
            "server_id": str(s.get("id") or ""), "name": str(s.get("name") or s.get("map") or s.get("id") or "Servidor"),
            "map": str(s.get("map") or ""), "status": str(s.get("status") or "unknown"),
            "players": s.get("players"), "pid": s.get("pid"),
        } for s in servers if isinstance(s, dict) and s.get("id")]})
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 503


@app.route("/api/staff/game-servers/<server_id>/players", methods=["GET"])
@ticket_staff_required
@limiter.limit("60 per minute")
def staff_game_server_players(server_id: str):
    try:
        if not _valid_agent_server_id(server_id):
            return jsonify({"ok": False, "error": "Servidor não encontrado no agente"}), 404
        data = _server_agent_request("POST", f"/server/{urllib.parse.quote(server_id, safe='')}/rcon", {"command": "ListPlayers"})
        response = str(data.get("response") or "")
        players = _parse_agent_list_players(response)
        return jsonify({"ok": bool(data.get("ok")), "players": players, "raw": response})
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 503


@app.route("/api/staff/game-servers/<server_id>/action", methods=["POST"])
@ticket_staff_required
@limiter.limit("12 per hour")
def staff_game_server_action(server_id: str):
    body = request.get_json(silent=True) or {}
    action = str(body.get("action") or "").strip().lower()
    paths = {"start": "start", "stop": "stop", "restart": "restart"}
    if action not in paths:
        return jsonify({"ok": False, "error": "Ação inválida"}), 400
    try:
        if not _valid_agent_server_id(server_id):
            return jsonify({"ok": False, "error": "Servidor não encontrado no agente"}), 404
        data = _server_agent_request("POST", f"/server/{urllib.parse.quote(server_id, safe='')}/{paths[action]}")
        ok = bool(data.get("ok"))
        _log("staff_game_server_action", staff=_steam_id_from_session(), server_id=server_id, action=action, ok=ok)
        return jsonify({"ok": ok, "action": action, "result": data}), 200 if ok else 503
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 503


@app.route("/api/staff/game-servers/<server_id>/kick", methods=["POST"])
@ticket_staff_required
@limiter.limit("30 per hour")
def staff_game_server_kick(server_id: str):
    body = request.get_json(silent=True) or {}
    steam_id = str(body.get("steam_id") or "").strip()
    if not _is_valid_steamid64(steam_id):
        return jsonify({"ok": False, "error": "SteamID64 inválido"}), 400
    try:
        if not _valid_agent_server_id(server_id):
            return jsonify({"ok": False, "error": "Servidor não encontrado no agente"}), 404
        root = f"/server/{urllib.parse.quote(server_id, safe='')}/rcon"
        listed = _server_agent_request("POST", root, {"command": "ListPlayers"})
        if not listed.get("ok") or steam_id not in {p["steam_id"] for p in _parse_agent_list_players(str(listed.get("response") or ""))}:
            return jsonify({"ok": False, "error": "Esse jogador não consta como conectado nesse servidor"}), 409
        result = _server_agent_request("POST", root, {"command": f"KickPlayer {steam_id}"})
        ok = bool(result.get("ok"))
        _log("staff_game_server_kick", staff=_steam_id_from_session(), server_id=server_id, target_steam_id=steam_id, ok=ok)
        return jsonify({"ok": ok, "response": result.get("response", "")}), 200 if ok else 503
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 503


@app.route("/api/rcon/reload", methods=["POST"])
@admin_required
@limiter.limit("30 per hour")
def rcon_reload():
    s = _load_settings()
    body = request.get_json(silent=True) or {}
    server_id = str(body.get("server_id") or "").strip() or None
    if server_id:
        host, port, password, label = _resolve_rcon_target(server_id, s)
        try:
            resp = _rcon_command(host, port, password, "Shop.Reload", connect_retries=5)
            results = [{"server_id": server_id, "label": label, "ok": True, "response": resp[:200]}]
        except Exception as exc:
            results = [{"server_id": server_id, "label": label, "ok": False, "error": str(exc)}]
    else:
        results = _enqueue_shop_reload(s)
    ok_count = sum(1 for r in results if r.get("ok"))
    all_ok = ok_count == len(results) and bool(results)
    _log("rcon_reload", admin=_steam_id_from_session(), ok=ok_count, total=len(results), queued=any(r.get("queued") for r in results))
    return jsonify({
        "ok": all_ok or ok_count > 0,
        "results": results,
        "reload_count": ok_count,
        "reload_total": len(results),
    }), 200 if all_ok or ok_count > 0 else 500


@app.route("/api/rcon/points", methods=["POST"])
@admin_required
@limiter.limit("60 per hour")
def rcon_points():
    body = request.get_json(force=True)
    result = _admin_points_action(
        str(body.get("action", "get")).strip().lower(),
        str(body.get("player") or body.get("steam_id") or "").strip(),
        int(body.get("amount", 0) or 0),
    )
    status = 200 if result.get("ok") else 400 if "inválida" in str(result.get("error", "")).lower() else 500
    return jsonify(result), status


@app.route("/api/rcon/command", methods=["POST"])
@admin_required
@limiter.limit("60 per minute; 300 per hour")
def rcon_custom():
    s = _load_settings()
    body = request.get_json(force=True)
    cmd = str(body.get("command", "")).strip()
    server_id = str(body.get("server_id") or "").strip() or None
    if not cmd:
        return jsonify({"ok": False, "error": "Comando vazio"}), 400
    blocked = _rcon_command_blocked_reason(cmd)
    if blocked:
        return jsonify({"ok": False, "error": blocked}), 400
    host, port, password, label = _resolve_rcon_target(server_id, s)
    try:
        resp = _rcon_command(host, port, password, cmd)
        return jsonify({"ok": True, "response": resp, "server": label})
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc), "server": label}), 500


@app.route("/api/rcon/purchase", methods=["POST"])
@admin_required
def rcon_purchase_admin():
    return _admin_deliver_order()


def _admin_deliver_order():
    body = request.get_json(force=True)
    steam_id = str(body.get("steam_id", "")).strip()
    item_id = str(body.get("item_id", "")).strip()
    item_type = str(body.get("item_type", "shop")).strip() or "shop"
    amount = int(body.get("amount", 1))

    if (err := _require_db()) is not None:
        return err

    order, error = _create_order(steam_id, item_type, item_id, amount)
    if error:
        return jsonify({"ok": False, "error": error}), 400
    assert order is not None
    result = _process_order_delivery(order.order_id)
    result["order_id"] = order.order_id
    return jsonify(result), 200 if result.get("ok") else 500


# Ã¢â€â‚¬Ã¢â€â‚¬ Player routes Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬

def _purchase_user_message(
    result: dict[str, Any],
    *,
    item_type: str,
    item_id: str,
    price: int,
) -> str:
    """Mensagem amigável em PT-BR para o jogador após tentativa de resgate."""
    if result.get("ok"):
        if result.get("queued"):
            kind = "kit" if item_type == "kit" else "item"
            return (
                f"Resgate de {kind} «{item_id}» registrado! Entre no servidor ARKLAND — "
                "os itens serão entregues automaticamente na Nuvem (/shop)."
            )
        if result.get("skipped"):
            return "Este pedido já foi entregue anteriormente."
        return f"Resgate concluído: {item_id}."
    err = str(result.get("error") or "").strip()
    low = err.lower()
    if "limite" in low or "sem_usos" in low or "kit_limit" in low:
        return err or "Você já usou todos os resgates disponíveis deste kit."
    if "saldo" in low or "insufficient" in low or "afford" in low:
        return err or "Saldo de Ambares insuficiente para este resgate."
    if "licen" in low or "permission" in low:
        return err or "Você não possui a licença necessária para este item ou kit."
    if "não encontrado" in low or "not found" in low or "unknown" in low:
        label = "Kit" if item_type == "kit" else "Item"
        return err or f"{label} «{item_id}» não encontrado no catálogo da loja."
    if "duplicad" in low or "idempotency" in low:
        return "Este resgate j\u00e1 foi processado \u2014 verifique Minha \u00c1rea."
    if "rcon" in low or "connection" in low or "timeout" in low:
        return (
            "Servidor indisponível no momento. Seu pedido ficou pendente — "
            "entre no jogo ou tente novamente em alguns minutos."
        )
    if "invent" in low or "weight" in low or "encumber" in low:
        return "Inventário cheio ou sobrecarregado — libere espaço e entre no servidor."
    if err:
        return err
    if price > 0:
        return f"N\u00e3o foi poss\u00edvel concluir o resgate de \xab{item_id}\xbb. Verifique Minha \u00c1rea ou contate um admin."
    return f"Falha ao resgatar «{item_id}». Tente novamente ou contate um admin."


@app.route("/api/player/purchase", methods=["POST"])
@login_required
@limiter.limit("10 per minute; 50 per hour")
def player_purchase():
    body = request.get_json(force=True)
    steam_id = _steam_id_from_session()
    if (dn_err := _guard_player_commerce(str(steam_id))) is not None:
        return dn_err
    item_id = str(body.get("item_id", "")).strip()
    item_type = str(body.get("item_type", "shop")).strip() or "shop"
    amount = int(body.get("amount", 1))

    if (err := _require_db()) is not None:
        return err

    discord_db = _SessionLocal()
    try:
        if not _farm_discord_linked(discord_db, str(steam_id)):
            return jsonify({
                "ok": False,
                "discord_link_required": True,
                "error": "Vincule sua conta Discord antes de resgatar itens no site.",
                "tutorial": [
                    "Abra Minha Área e selecione Conta e resumo.",
                    "Na seção Discord, gere um código de verificação.",
                    "Envie o código no canal de validação do Discord ARKLAND.",
                    "Volte ao site e clique em Revalidar para concluir o vínculo.",
                ],
            }), 403
    except Exception:
        log.exception("purchase_discord_link_check_failed")
        return jsonify({"ok": False, "error": "Não foi possível confirmar o vínculo Discord agora. Tente novamente."}), 503
    finally:
        _release_db_session(discord_db)

    idempotency_key = str(body.get("idempotency_key", "")).strip()
    if idempotency_key:
        if not _check_idempotency(idempotency_key):
            _log("purchase_duplicate_idempotency", steam_id=str(steam_id),
                 idempotency_key=idempotency_key)
            return jsonify({"ok": False, "error": "Pedido duplicado — este resgate já foi processado",
                           "idempotency_key": idempotency_key}), 409

    entry = _catalog_entry("kit" if item_type == "kit" else "shop", item_id)
    if not entry:
        if idempotency_key:
            _release_idempotency_key(idempotency_key)
        resolved = _resolve_catalog_item_id(item_type, item_id)
        hint = f" (tentou também '{resolved}')" if resolved != item_id else ""
        return jsonify({"ok": False, "error": f"Item não encontrado no catálogo{hint}"}), 404

    lic = _get_license_grant(entry, item_id)
    if str(entry.get("Type", "")).strip().lower() == "license" and not lic:
        if idempotency_key:
            _release_idempotency_key(idempotency_key)
        return jsonify({
            "ok": False,
            "error": "Item de licença mal configurado (sem LicenseGrant no catálogo). Contate um admin.",
        }), 500

    if lic and (lic.get("AdminOnly") or lic.get("Redeemable") is False):
        if idempotency_key:
            _release_idempotency_key(idempotency_key)
        return jsonify({"ok": False, "error": "Esta licença não pode ser resgatada na loja"}), 403

    can_buy, missing = _check_entry_permissions(str(steam_id), entry)
    if not can_buy:
        if idempotency_key:
            _release_idempotency_key(idempotency_key)
        need = ", ".join(missing)
        return jsonify({
            "ok": False,
            "error": f"Licença necessária: {need}",
            "missing_licenses": missing,
        }), 403

    if item_type == "kit" and kit_has_limit(entry):
        resolved_kit = _resolve_catalog_item_id("kit", item_id)
        db_limit = _SessionLocal()
        try:
            remaining = _effective_kit_remaining(db_limit, str(steam_id), resolved_kit, entry)
        finally:
            _release_db_session(db_limit)
        if remaining <= 0:
            if idempotency_key:
                _release_idempotency_key(idempotency_key)
            return jsonify({
                "ok": False,
                "error": (
                    f"Você já usou todos os resgates disponíveis do kit «{resolved_kit}». "
                    "Contate um admin se precisar de ajuda."
                ),
                "kit_limit_reached": True,
            }), 403

    price = _catalog_price(entry, amount)
    if lic or str(entry.get("Type", "")).strip().lower() == "license":
        price = _effective_license_price(str(steam_id), entry, item_id, amount)
    if price > 0:
        balance = _get_player_points(str(steam_id))
        if balance is not None and balance < price:
            if idempotency_key:
                _release_idempotency_key(idempotency_key)
            return jsonify({
                "ok": False,
                "error": f"Saldo insuficiente ({balance} pts, necessário {price} pts)",
            }), 402

    order, error = _create_order(str(steam_id), item_type, item_id, amount, points_spent=price)
    if error:
        if idempotency_key:
            _release_idempotency_key(idempotency_key)
        return jsonify({"ok": False, "error": error}), 400
    assert order is not None

    db = _SessionLocal()
    purchase_db_error: str | None = None
    kits_reset: list[str] = []
    try:
        if price > 0:
            if _is_mysql_engine(db):
                debit_sql = (
                    "UPDATE players SET points = GREATEST(0, points - :price) "
                    "WHERE steam_id = :sid AND points >= :price"
                )
            else:
                debit_sql = (
                    "UPDATE players SET points = MAX(points - :price, 0) "
                    "WHERE steam_id = :sid AND points >= :price"
                )
            updated = db.execute(
                text(debit_sql),
                {"price": price, "sid": str(steam_id)},
            )
            if int(getattr(updated, "rowcount", 0) or 0) <= 0:
                row = db.execute(
                    text("SELECT points FROM players WHERE steam_id = :sid"),
                    {"sid": str(steam_id)},
                ).fetchone()
                balance_now = int(row[0]) if row else 0
                db.rollback()
                cancel_db = _SessionLocal()
                try:
                    orphan = (
                        cancel_db.query(Order)
                        .filter(Order.order_id == order.order_id)
                        .first()
                    )
                    if orphan and orphan.status == "PENDENTE":
                        orphan.status = "CANCELADO"
                        orphan.updated_at = _now()
                        cancel_db.commit()
                finally:
                    _release_db_session(cancel_db)
                if idempotency_key:
                    _release_idempotency_key(idempotency_key)
                return jsonify({
                    "ok": False,
                    "error": f"Saldo insuficiente ({balance_now} pts, necessário {price} pts)",
                }), 402

        if lic and lic.get("Redeemable", True):
            kits_reset = _apply_entitlement_grant_tx(
                db,
                str(steam_id),
                str(lic["Group"]),
                int(lic.get("Days", 30)),
                source=order.order_id,
                notes=f"web:{item_id}",
            ) or []
        db.commit()
        if price > 0:
            try:
                from amber_ledger import record_shop_debit

                record_shop_debit(
                    db,
                    order_id=order.order_id,
                    steam_id=str(steam_id),
                    points=price,
                    commit=True,
                )
            except Exception as amber_exc:
                log.warning("Ambarômetro shop debit hook: %s", amber_exc)
            try:
                from arkbank_service import credit_catalog_spend

                credit_catalog_spend(
                    db,
                    order_id=order.order_id,
                    steam_id=str(steam_id),
                    points=price,
                    commit=True,
                )
            except Exception as ark_exc:
                log.warning("ARKBANK catalog_spend hook: %s", ark_exc)
    except Exception as exc:
        db.rollback()
        purchase_db_error = str(exc)
        _log_error(
            "purchase_db_tx",
            steam_id=str(steam_id),
            item_id=item_id,
            order_id=order.order_id,
            error=purchase_db_error,
        )
    finally:
        _release_db_session(db)

    if purchase_db_error:
        if idempotency_key:
            _release_idempotency_key(idempotency_key)
        return jsonify({
            "ok": False,
            "error": (
                "Não foi possível concluir o resgate da licença. "
                "Seu saldo não foi alterado — tente novamente em instantes."
            ),
            "detail": purchase_db_error,
        }), 500

    if lic and lic.get("Redeemable", True):
        try:
            _sync_license_permissions_all_servers(
                str(steam_id),
                str(lic["Group"]),
                grant=True,
                days=int(lic.get("Days", 30)),
                rcon_async=True,
            )
        except Exception as exc:
            _log_error(
                "purchase_license_perm_sync",
                steam_id=str(steam_id),
                item_id=item_id,
                order_id=order.order_id,
                group=str(lic.get("Group") or ""),
                error=str(exc),
            )

    result = _process_order_delivery(order.order_id)
    result["order_id"] = order.order_id
    result["new_balance"] = _get_player_points(str(steam_id))
    result["points_spent"] = price
    result["user_message"] = _purchase_user_message(
        result, item_type=item_type, item_id=item_id, price=price,
    )
    if kits_reset:
        result["kits_reset"] = list(kits_reset)
    if not result.get("error") and not result.get("ok"):
        result["error"] = result["user_message"]
    new_balance = result.get("new_balance")
    purchase_ok = bool(result.get("ok"))
    _audit_event(
        "purchase_created" if purchase_ok else "purchase_failed",
        severity="info" if purchase_ok else "error",
        actor_type="player",
        actor_steam_id=str(steam_id),
        target_steam_id=str(steam_id),
        order_id=order.order_id,
        server_id=order.server_id,
        item_type=item_type,
        item_id=item_id,
        amount=amount,
        status_after=order.status,
        message=result.get("user_message") or f"Resgate: {item_id}",
        price=price,
        idempotency_key=idempotency_key or None,
        points_after=new_balance,
        delivery_mode=result.get("delivery_mode"),
        queued=result.get("queued"),
        kits_reset=kits_reset or None,
        error=result.get("error") if not result.get("ok") else None,
    )
    return jsonify(result), 200 if result.get("ok") else 500


@app.route("/api/player/orders/<order_id>/cancel", methods=["POST"])
@login_required
@limiter.limit("20 per minute")
def player_cancel_order(order_id: str):
    """Desistência — cancela pedido PENDENTE e reembolsa Ambar."""
    if (err := _require_db()) is not None:
        return err
    steam_id = str(_steam_id_from_session())
    if (dn_err := _guard_player_commerce(steam_id)) is not None:
        return dn_err
    db = _SessionLocal()
    refund = 0
    paid_amount = 0
    new_balance = None
    item_type = "shop"
    item_id = ""
    try:
        order = (
            db.query(Order)
            .filter(Order.order_id == order_id, Order.steam_id == steam_id)
            .with_for_update()
            .first()
        )
        if not order:
            return jsonify({"ok": False, "error": "Pedido não encontrado"}), 404

        policy = _order_cancel_policy(order)
        if not policy["can_cancel"]:
            code = policy.get("cancel_blocked_code") or "cancel_blocked"
            status = 409 if code == "not_pending" else 403
            return jsonify({
                "ok": False,
                "error": policy.get("cancel_blocked_reason") or "Não é possível desistir deste pedido",
                "code": code,
                "cancel_available_at": policy.get("cancel_available_at"),
                "is_license": bool(policy.get("is_license")),
                "is_season_pass": bool(policy.get("is_season_pass")),
            }), status

        item_type = str(order.item_type or "shop")
        item_id = str(order.item_id or "")

        refund = max(0, _order_desist_refund_amount(order, db))
        paid_amount = max(0, _order_refund_amount(order, db))
        new_balance = _credit_order_refund_tx(db, steam_id, refund)

        order.status = "CANCELADO"
        order.updated_at = _now()
        _revoke_entitlement_for_order(steam_id, order_id, db=db)
        db.commit()
        if refund > 0:
            try:
                from amber_ledger import record_shop_refund

                record_shop_refund(
                    db,
                    order_id=order_id,
                    steam_id=steam_id,
                    refund=refund,
                    event_type="order_cancelled",
                    commit=True,
                )
            except Exception as amber_exc:
                log.warning("Ambarômetro order_cancel hook: %s", amber_exc)
            try:
                from arkbank_service import debit_catalog_refund_clawback

                debit_catalog_refund_clawback(
                    db,
                    order_id=order_id,
                    steam_id=steam_id,
                    refunded=refund,
                    event="cancel",
                    commit=True,
                )
            except Exception as ark_exc:
                log.warning("ARKBANK catalog_refund clawback hook: %s", ark_exc)
    except Exception as exc:
        db.rollback()
        _log_error("player_cancel_order", order_id=order_id, steam_id=steam_id, error=str(exc))
        return jsonify({"ok": False, "error": str(exc)}), 500
    finally:
        _release_db_session(db)

    if new_balance is None:
        new_balance = _get_player_points(steam_id)

    _audit_event(
        "order_cancelled",
        actor_type="player",
        actor_steam_id=steam_id,
        target_steam_id=steam_id,
        order_id=order_id,
        item_type=item_type,
        item_id=item_id,
        status_before="PENDENTE",
        status_after="CANCELADO",
        message=(
            f"Desistência — reembolso de {refund} Ambar "
            f"(90% de {paid_amount}; retenção 10%)"
            if refund > 0
            else "Desistência — cancelado sem reembolso"
        ),
        price=refund,
        points_after=new_balance,
        paid_amount=paid_amount,
        refund_factor=_ORDER_DESIST_REFUND_FACTOR,
    )
    return jsonify({
        "ok": True,
        "order_id": order_id,
        "status": "CANCELADO",
        "refunded": refund,
        "paid_amount": paid_amount,
        "refund_factor": _ORDER_DESIST_REFUND_FACTOR,
        "new_balance": new_balance,
    })


@app.route("/api/player/entitlements", methods=["GET"])
@login_required
def player_entitlements():
    steam_id = str(_steam_id_from_session())
    ents = _get_player_entitlements(steam_id)
    groups = [e["group"] for e in ents]
    timed_amounts = _timed_points_groups_amounts()
    timed_config = (_read_shop_config().get("TimedPointsReward") or {})
    timed_points_enabled = bool(timed_config.get("Enabled", False))
    stack_rewards = bool(timed_config.get("StackRewards", True))
    try:
        timed_interval_min = max(1, int(timed_config.get("Interval", 30) or 30))
    except (TypeError, ValueError):
        timed_interval_min = 30
    return jsonify({
        "ok": True,
        "entitlements": ents,
        "timed_points_total": _compute_timed_points_total(groups),
        "default_timed_points": max(0, int(timed_amounts.get("Default", LICENSE_TIMED_BONUS.get("Default", 25)) or 0)),
        "timed_points_interval_min": timed_interval_min,
        "timed_points_enabled": timed_points_enabled,
        "timed_points_stack_rewards": stack_rewards,
    })


def _farm_omega_default_resources() -> list[dict[str, Any]]:
    definitions = [
        ("omega_paragon_shard", "Paragon Shard", "Souls/PrimalItem_ParagonShard", 25),
        ("omega_soul_shard", "Soul Shard", "Souls/PrimalItem_SoulShard", 25),
        ("omega_chest_shard", "Chest Shard", "Souls/PrimalItem_ChestShard", 25),
        ("omega_paragon_soul", "Paragon Soul", "Souls/GodSouls/PrimalItem_SpeciesSoul", 1),
        ("omega_lucky_soul", "Lucky Soul", "Souls/PrimalItem_LuckySoul", 25),
        ("omega_paragon_breaker", "Paragon Breaker", "Souls/GodSouls/PrimalItem_ParagonBreaker", 1),
        ("omega_ancient_god_soul", "Ancient God Soul", "Souls/GodSouls/PrimalItem_AncientGodSoul", 1),
        ("omega_god_soul", "God Soul", "Souls/GodSouls/PrimalItem_GodSoul", 1),
        ("omega_group_god_soul", "Group God Soul", "Souls/GodSouls/PrimalItem_GroupGodSoul", 1),
        ("omega_unique_god_soul", "Unique God Soul", "Souls/GodSouls/PrimalItem_UniqueGodSoul", 1),
        ("omega_unique_group_god_soul", "Unique Group God Soul", "Souls/GodSouls/PrimalItem_UniqueGroupGodSoul", 1),
        ("omega_zodiac_soul", "Zodiac Soul", "Souls/GodSouls/PrimalItem_ZodiacSoul", 1),
        ("omega_perfect_soul", "Perfect Soul", "Souls/GodSouls/PrimalItem_PerfectSoul", 1),
        ("omega_darkness_soul", "Darkness Soul", "Souls/GodSouls/PrimalItem_DarknessSoul", 1),
        ("omega_perfect_soul_2", "Perfect Soul 2", "Souls/GodSouls/PrimalItem_PerfectSoul2", 1),
        ("omega_deity_soul", "Deity Soul", "Souls/GodSouls/PrimalItem_DeitySoul", 1),
        ("omega_endless_soul", "Endless Soul", "Souls/GodSouls/PrimalItem_EndlessSoul", 1),
        ("omega_unique_token", "Unique Token", "Souls/Tokens/PrimalItem_UniqueToken", 1),
        ("omega_unique_token_craftable", "Unique Token Craftable", "Souls/Tokens/PrimalItem_UniqueTokenCraftable", 1),
        ("omega_cosmic_soul", "Cosmic Soul", "Souls/PrimalItem_CosmicSoul", 25),
        ("omega_elemental_soul", "Elemental Soul", "Souls/PrimalItem_ElementalSoul", 25),
        ("omega_ethereal_soul", "Ethereal Soul", "Souls/PrimalItem_EtherealSoul", 25),
        ("omega_guardian_soul", "Guardian Soul", "Souls/PrimalItem_GuardianSoul", 25),
        ("omega_mythical_soul", "Mythical Soul", "Souls/PrimalItem_MythicalSoul", 25),
        ("omega_nature_soul", "Nature Soul", "Souls/PrimalItem_NatureSoul", 25),
        ("omega_nightmare_soul", "Nightmare Soul", "Souls/PrimalItem_NightmareSoul", 25),
        ("omega_rage_soul", "Rage Soul", "Souls/PrimalItem_RageSoul", 25),
        ("omega_resource_soul", "Resource Soul", "Souls/PrimalItem_ResourceSoul", 25),
        ("omega_summoner_soul", "Summoner Soul", "Souls/PrimalItem_SummonerSoul", 25),
        ("omega_unstable_soul", "Unstable Soul", "Souls/PrimalItem_UnstableSoul", 25),
        ("omega_utility_soul", "Utility Soul", "Souls/PrimalItem_UtilitySoul", 25),
        ("omega_basic_essence", "Basic Essence", "Essence/PrimalItem_BasicEssence", 25),
        ("omega_beta_essence", "Beta Essence", "Essence/PrimalItem_BetaEssence", 25),
        ("omega_alpha_essence", "Alpha Essence", "Essence/PrimalItem_AlphaEssence", 25),
        ("omega_prime_essence", "Prime Essence", "Essence/PrimalItem_PrimeEssence", 25),
        ("omega_ultimate_essence", "Ultimate Essence", "Essence/PrimalItem_UltimateEssence", 25),
        ("omega_omega_essence", "Omega Essence", "Essence/PrimalItem_OmegaEssence", 25),
        ("omega_god_essence", "God Essence", "Essence/PrimalItem_GodEssence", 25),
        ("omega_ancient_essence", "Ancient Essence", "Essence/PrimalItem_AncientEssence", 25),
        ("omega_boss_essence", "Boss Essence", "Essence/PrimalItem_BossEssence", 25),
        ("omega_souls", "Souls", "Souls/PrimalItem_Souls", 25),
        ("omega_boss_soul", "Boss Soul", "Souls/GodSouls/PrimalItem_BossSoul", 1),
        ("omega_omega_soul", "Omega Soul", "Souls/GodSouls/PrimalItem_OmegaSoul", 1),
        ("omega_alpha_unique_token", "Alpha Unique Token", "Souls/Tokens/PrimalItem_AlphaUniqueToken", 1),
        ("omega_ancient_god_token", "Ancient God Token", "Souls/Tokens/PrimalItem_AncientGodToken", 1),
        ("omega_beta_unique_token", "Beta Unique Token", "Souls/Tokens/PrimalItem_BetaUniqueToken", 1),
        ("omega_omega_unique_token", "Omega Unique Token", "Souls/Tokens/PrimalItem_OmegaUniqueToken", 1),
        ("omega_prime_unique_token", "Prime Unique Token", "Souls/Tokens/PrimalItem_PrimeUniqueToken", 1),
        ("omega_ultimate_unique_token", "Ultimate Unique Token", "Souls/Tokens/PrimalItem_UltimateUniqueToken", 1),
        ("omega_unique_god_token", "Unique God Token", "Souls/Tokens/PrimalItem_UniqueGodToken", 1),
        ("omega_unique_saddle_token", "Unique Saddle Token", "Gamble/PrimalItem_UniqueSaddleToken", 1),
    ]
    return [{
        "Id": resource_id,
        "Name": name,
        "ItemClass": f"/Game/Mods/ArkOmega/Items/{asset}.{asset.rsplit('/', 1)[-1]}_C",
        "InputClass": f"/Game/Mods/ArkOmega/Items/{asset}.{asset.rsplit('/', 1)[-1]}_C",
        "InputQuantity": 1,
        "OutputQuantity": 1,
        "IntervalSeconds": 3600,
        "StackSize": stack_size,
        "Capacity": 200,
        "Enabled": True,
    } for resource_id, name, asset, stack_size in definitions]


def _farm_primal_fear_default_resources() -> list[dict[str, Any]]:
    definitions = [
        ("primal_fear_celestial_soul", "Celestial Soul", "Souls/Celestial/PrimalItemResource_CelestialSoul", 25),
        ("primal_fear_creator_soul", "Creator Soul", "Souls/Creator/PrimalItemResource_CreatorSoul", 25),
        ("primal_fear_demonic_soul", "Demonic Soul", "Souls/Demonic/PrimalItemResource_DemonicSoul", 25),
        ("primal_fear_origin_soul", "Origin Soul", "Souls/Origin/PrimalItemResource_OriginSoul", 25),
        ("primal_fear_celestial_emperor_soul", "Celestial Emperor Soul", "Souls/Celestial/PrimalItemResource_Emp_CelestialSoul", 1),
        ("primal_fear_reaper_empress_soul", "Reaper Empress Soul", "Souls/Demonic/PrimalItemResource_Emp_DemonicSoul", 1),
        ("primal_fear_primal_soul", "Primal Soul", "Souls/Primal/PrimalItemResource_PrimalSoul", 25),
        ("primal_fear_destroyer_soul", "Destroyer Soul", "Souls/Destroyer/PrimalItemResource_DestroyerSoul", 1),
        ("primal_fear_toxic_hide", "Toxic Hide", "Hide/PrimalItemResource_Hide_Toxic", 100),
        ("primal_fear_alpha_hide", "Alpha Hide", "Hide/PrimalItemResource_Hide_Alpha", 100),
        ("primal_fear_apex_hide", "Apex Hide", "Hide/PrimalItemResource_Hide_Apex", 100),
        ("primal_fear_elemental_hide", "Elemental Hide", "Hide/PrimalItemResource_Hide_Elemental", 100),
        ("primal_fear_fabled_hide", "Fabled Hide", "Hide/PrimalItemResource_Hide_Fabled", 100),
        ("primal_fear_omega_hide", "Omega Hide", "Hide/PrimalItemResource_Hide_Omega", 100),
        ("primal_fear_demonic_hide", "Demonic Hide", "Hide/PrimalItemResource_Hide_Demonic", 100),
        ("primal_fear_celestial_hide", "Celestial Hide", "Hide/PrimalItemResource_Hide_Celestial", 100),
        ("primal_fear_primal_hide", "Primal Hide", "Hide/PrimalItemResource_Hide_Primal", 100),
        ("primal_fear_origin_hide", "Origin Hide", "Hide/PrimalItemResource_Hide_Origin", 100),
    ]
    return [{
        "Id": resource_id,
        "Name": name,
        "ItemClass": f"/Game/Mods/Primal_Fear/Resources/{asset}.{asset.rsplit('/', 1)[-1]}_C",
        "InputClass": f"/Game/Mods/Primal_Fear/Resources/{asset}.{asset.rsplit('/', 1)[-1]}_C",
        "InputQuantity": 1,
        "OutputQuantity": 1,
        "IntervalSeconds": 3600,
        "StackSize": stack_size,
        "Capacity": 200,
        "Enabled": True,
    } for resource_id, name, asset, stack_size in definitions]


def _farm_base_default_resources() -> list[dict[str, Any]]:
    element_class = "/Game/PrimalEarth/CoreBlueprints/Resources/PrimalItemResource_Element.PrimalItemResource_Element_C"
    return [{
        "Id": "element",
        "Name": "Element",
        "ItemClass": element_class,
        "InputClass": element_class,
        "InputQuantity": 1,
        "OutputQuantity": 1,
        "IntervalSeconds": 3600,
        "StackSize": 100,
        "Capacity": 200,
        "Enabled": True,
    }]


def _farm_default_config() -> dict[str, Any]:
    return {"FazendaRecursos": {
        "Enabled": True,
        "LicenseGroup": "keyfarm",
        "ServerId": "default",
        "FarmShareKey": "default",
        "InitialCapacityPerResource": 200,
        "TickSeconds": 60,
        "PreviewLifetimeSeconds": 120,
        "DiagnosticAdminGroups": ["Admins"],
        "Categories": {
            "default": {"Enabled": True, "Required": True, "DisplayName": "Recursos do jogo base",
                        "Resources": _farm_base_default_resources()},
            "omega": {"Enabled": True, "Required": False, "DisplayName": "ARK Omega",
                      "Resources": _farm_omega_default_resources()},
            "primal_fear": {"Enabled": True, "Required": False, "DisplayName": "Primal Fear",
                            "Resources": _farm_primal_fear_default_resources()},
        },
        "Messages": {},
    }}


def _normalize_arkomega_config_paths(data: dict[str, Any]) -> bool:
    root = data.get("FazendaRecursos")
    categories = root.get("Categories") if isinstance(root, dict) else None
    omega = categories.get("omega") if isinstance(categories, dict) else None
    resources = omega.get("Resources") if isinstance(omega, dict) else None
    if not isinstance(resources, list):
        return False
    changed = False
    workshop_prefix = "/Game/Mods/2447186973/"
    for resource in resources:
        if not isinstance(resource, dict):
            continue
        for key in ("ItemClass", "InputClass"):
            value = resource.get(key)
            if isinstance(value, str) and value.lower().startswith(workshop_prefix.lower()):
                resource[key] = "/Game/Mods/ArkOmega/" + value[len(workshop_prefix):]
                changed = True
    return changed


def _persist_arkomega_path_migration(db: Any, row: Any, data: dict[str, Any]) -> bool:
    if not _normalize_arkomega_config_paths(data):
        return False
    serialized = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    row.config_json = serialized
    row.revision = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
    row.updated_at = datetime.now(UTC)
    db.commit()
    log.info("farm_arkomega_paths_migrated", extra={"revision": row.revision})
    return True


def _merge_farm_default_resources(data: dict[str, Any]) -> dict[str, Any]:
    root = data.get("FazendaRecursos")
    if not isinstance(root, dict):
        return data
    categories = root.get("Categories")
    if not isinstance(categories, dict):
        return data
    base = categories.setdefault("default", {
        "Enabled": True, "Required": True, "DisplayName": "Recursos do jogo base", "Resources": []
    })
    if isinstance(base, dict):
        base_resources = base.get("Resources")
        if not isinstance(base_resources, list):
            base_resources = []
            base["Resources"] = base_resources
        known_base = {str(row.get("Id") or "") for row in base_resources if isinstance(row, dict)}
        base_resources.extend(resource for resource in _farm_base_default_resources()
                              if resource["Id"] not in known_base)
    omega = categories.setdefault("omega", {
        "Enabled": True, "Required": False, "DisplayName": "ARK Omega", "Resources": []
    })
    if not isinstance(omega, dict):
        return data
    existing = omega.get("Resources")
    if not isinstance(existing, list):
        existing = []
        omega["Resources"] = existing
    _normalize_arkomega_config_paths(data)
    known = {str(row.get("Id") or "") for row in existing if isinstance(row, dict)}
    existing.extend(resource for resource in _farm_omega_default_resources()
                    if resource["Id"] not in known)
    primal_fear = categories.setdefault("primal_fear", {
        "Enabled": True, "Required": False, "DisplayName": "Primal Fear", "Resources": []
    })
    if not isinstance(primal_fear, dict):
        return data
    primal_fear_resources = primal_fear.get("Resources")
    if not isinstance(primal_fear_resources, list):
        primal_fear_resources = []
        primal_fear["Resources"] = primal_fear_resources
    known_primal_fear = {str(row.get("Id") or "") for row in primal_fear_resources if isinstance(row, dict)}
    primal_fear_resources.extend(resource for resource in _farm_primal_fear_default_resources()
                                 if resource["Id"] not in known_primal_fear)
    return data


def _read_farm_config(server_id: str = "default") -> dict[str, Any]:
    server_id = str(server_id or "default")[:64]
    db = _get_db_session()
    if db is not None:
        try:
            row = db.get(FarmServerConfig, server_id)
            if row:
                data = json.loads(row.config_json)
                if isinstance(data, dict):
                    _persist_arkomega_path_migration(db, row, data)
                    return _merge_farm_default_resources(data)
            catalog = db.query(FarmResourceCatalog.share_key).filter(
                FarmResourceCatalog.server_id == server_id
            ).order_by(FarmResourceCatalog.updated_at.desc()).first()
            share_key = str(catalog[0] or "default") if catalog else "default"
            legacy = db.get(FarmShareConfig, share_key)
            if legacy:
                data = json.loads(legacy.config_json)
                if isinstance(data, dict):
                    _persist_arkomega_path_migration(db, legacy, data)
                    root = data.setdefault("FazendaRecursos", {})
                    if isinstance(root, dict):
                        root["ServerId"] = server_id
                        root["FarmShareKey"] = share_key
                    return _merge_farm_default_resources(data)
        except Exception:
            log.exception("farm_server_config_read_failed", extra={"server_id": server_id})
        finally:
            _release_db_session(db)
    try:
        data = json.loads(_FAZENDA_CONFIG_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            root = data.setdefault("FazendaRecursos", {})
            if isinstance(root, dict):
                root["ServerId"] = server_id
            return _merge_farm_default_resources(data)
    except (OSError, ValueError):
        pass
    data = _farm_default_config()
    data["FazendaRecursos"]["ServerId"] = server_id
    return data

def _validate_farm_config(payload: Any) -> tuple[dict[str, Any] | None, str | None]:
    if not isinstance(payload, dict) or not isinstance(payload.get("FazendaRecursos"), dict):
        return None, "A configuração deve conter o objeto FazendaRecursos."
    root = payload["FazendaRecursos"]
    if str(root.get("LicenseGroup") or "").strip().lower() != "keyfarm":
        return None, "LicenseGroup precisa ser keyfarm."
    server_id = str(root.get("ServerId") or "default").strip()
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", server_id):
        return None, "ServerId deve conter somente letras, números, ponto, hífen ou sublinhado."
    root["ServerId"] = server_id
    share_key = str(root.get("FarmShareKey") or "default").strip()
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", share_key):
        return None, "FarmShareKey deve conter somente letras, números, ponto, hífen ou sublinhado."
    root["FarmShareKey"] = share_key
    categories = root.get("Categories")
    if (not isinstance(categories, dict) or not isinstance(categories.get("default"), dict)
            or not isinstance(categories.get("omega"), dict)):
        return None, "As categorias default e omega são obrigatórias."
    categories["default"]["Enabled"] = True
    categories["default"]["Required"] = True
    for category_id, category in categories.items():
        if not re.fullmatch(r"[a-z][a-z0-9_-]{0,39}", str(category_id)) or not isinstance(category, dict):
            return None, "Identificador ou definição de categoria inválido."
        if not isinstance(category.get("Resources", []), list) or len(category.get("Resources", [])) > 1000:
            return None, f"Lista de recursos inválida na categoria {category_id}."
        if category_id != "default" and not isinstance(category.get("Enabled", False), bool):
            return None, f"Enabled inválido na categoria {category_id}."
        if not isinstance(category.get("DisplayName", ""), str) or len(category.get("DisplayName", "")) > 120:
            return None, f"DisplayName inválido na categoria {category_id}."
        for resource in category.get("Resources", []):
            if not isinstance(resource, dict):
                return None, f"Definição de recurso inválida na categoria {category_id}."
            if category_id == "omega":
                workshop_prefix = "/Game/Mods/2447186973/"
                for key in ("ItemClass", "InputClass"):
                    value = resource.get(key)
                    if isinstance(value, str) and value.lower().startswith(workshop_prefix.lower()):
                        value = "/Game/Mods/ArkOmega/" + value[len(workshop_prefix):]
                        resource[key] = value
            if not isinstance(resource.get("Enabled", False), bool):
                return None, f"Enabled inválido em um recurso da categoria {category_id}."
            if not str(resource.get("Id") or "").strip() or not str(resource.get("ItemClass") or "").strip():
                return None, f"Todo recurso precisa de Id e ItemClass na categoria {category_id}."
            for key, max_len in (("Id", 100), ("Name", 160), ("ItemClass", 500), ("InputClass", 500)):
                if len(str(resource.get(key) or "")) > max_len:
                    return None, f"Campo {key} excede o limite permitido."
            for key, low, high in (("InputQuantity", 1, 1000000), ("OutputQuantity", 1, 1000000),
                                   ("IntervalSeconds", 1, 31536000), ("StackSize", 1, 1000000),
                                   ("Capacity", 1, 1000000)):
                try:
                    value = int(resource.get(key, 1))
                except (TypeError, ValueError):
                    return None, f"Campo {key} precisa ser um número inteiro."
                if value < low or value > high:
                    return None, f"Campo {key} fora do intervalo permitido."
                resource[key] = value
            if resource.get("InputQuantity", 1) != 1:
                return None, "InputQuantity deve ser 1: cada envio consome exatamente uma unidade do jogador."
    root["InitialCapacityPerResource"] = 200
    root["ManagedByWeb"] = True
    return payload, None


def _farm_apply_accrual(
    row: FarmPlayerResource,
    *,
    capacity: int,
    output_quantity: int,
    interval_seconds: int,
    enabled: bool,
    now_epoch: int,
) -> None:
    """Accrue complete production cycles, anchoring the clock when stock is full."""
    if not enabled or not bool(row.active):
        return
    cap = max(1, int(capacity or 1))
    output = max(1, int(output_quantity or 1))
    interval = max(1, int(interval_seconds or 1))
    stock = max(0, int(row.stock or 0))
    last = max(0, int(row.last_accrual_utc or 0))
    full_at = max(0, int(row.full_at_utc or 0))

    if stock >= cap:
        if not full_at:
            full_at = int(now_epoch)
            row.full_at_utc = full_at
        if last != full_at:
            row.last_accrual_utc = full_at
        return

    if not last:
        last = int(now_epoch)
        row.last_accrual_utc = last
        return
    elapsed_cycles = max(0, (int(now_epoch) - last) // interval)
    cycles_to_full = (cap - stock + output - 1) // output
    cycles = min(elapsed_cycles, cycles_to_full)
    if cycles <= 0:
        return
    next_stock = min(cap, stock + cycles * output)
    next_tick = last + cycles * interval
    row.stock = next_stock
    row.last_accrual_utc = next_tick
    if next_stock >= cap:
        row.full_at_utc = next_tick


def _farm_project_production(
    row: FarmPlayerResource | None,
    *,
    capacity: int,
    output_quantity: int,
    interval_seconds: int,
    enabled: bool,
    now_epoch: int,
) -> dict[str, Any]:
    """Return current projected stock and its next full timestamp without mutating storage."""
    cap = max(1, int(capacity or 1))
    stock = max(0, int(row.stock or 0)) if row else 0
    last = max(0, int(row.last_accrual_utc or 0)) if row else 0
    full_at = max(0, int(row.full_at_utc or 0)) if row else 0
    active = bool(enabled and row and row.active)
    projected = stock
    next_full_at = full_at if stock >= cap and full_at else None
    if active and stock < cap:
        output = max(1, int(output_quantity or 1))
        interval = max(1, int(interval_seconds or 1))
        if last <= 0:
            last = int(now_epoch)
        elapsed_cycles = max(0, (int(now_epoch) - last) // interval)
        cycles_to_full = (cap - stock + output - 1) // output
        projected_cycles = min(elapsed_cycles, cycles_to_full)
        projected = min(cap, stock + projected_cycles * output)
        next_full_at = last + cycles_to_full * interval
        if projected >= cap:
            full_at = next_full_at
    return {
        "stock": projected,
        "stored_stock": stock,
        "full_at_utc": full_at or None,
        "next_full_at_utc": next_full_at,
        "production_active": active,
    }


def _farm_discord_linked(db, steam_id: str) -> bool:
    """Farm and cloud access require a verified Discord identity on the web account."""
    link = db.get(SupportTicketDiscordLink, str(steam_id))
    return bool(link and str(link.discord_user_id or "").strip())


def _farm_discord_required_response():
    return jsonify({
        "ok": False,
        "discord_link_required": True,
        "error": "Vincule sua conta Discord à conta do site para usar a Fazenda.",
        "tutorial": [
            "Abra Minha Área e selecione Conta e resumo.",
            "Na seção Discord, gere um código de verificação.",
            "Envie o código no canal de validação do Discord ARKLAND.",
            "Volte ao site e clique em Revalidar para concluir o vínculo.",
        ],
    }), 403


@app.route("/api/player/farm", methods=["GET"])
@login_required
@limiter.limit("60 per minute")
def player_farm_overview():
    steam_id = str(_steam_id_from_session())
    entitlements = _get_player_entitlements(steam_id)
    keyfarm = next((e for e in entitlements if str(e.get("group") or "").strip().lower() == "keyfarm"), None)
    requested_share_key = str(request.args.get("share_key") or "").strip()
    db = _get_db_session()
    if db is None:
        return jsonify({"ok": False, "error": "Banco temporariamente indisponível."}), 503
    try:
        if not _farm_discord_linked(db, steam_id):
            return _farm_discord_required_response()
        state = db.get(FarmPlayerState, steam_id)
        resource_rows_all = db.query(FarmPlayerResource).filter(FarmPlayerResource.steam_id == steam_id).all()
        groups = {str(row.share_key or "default") for row in resource_rows_all}
        groups.update(str(row[0] or "default") for row in db.query(FarmUploadedResource.share_key).filter(
            FarmUploadedResource.steam_id == steam_id).distinct().all())
        groups.update(str(row[0] or "default") for row in db.query(FarmResourceCatalog.share_key).distinct().all())
        groups.update(str(row[0] or "default") for row in db.query(FarmServerConfig.share_key).all())
        groups = sorted(groups or {"default"})
        if requested_share_key and requested_share_key not in groups:
            return jsonify({"ok": False, "error": "Chave de estoque indisponível para este jogador."}), 404
        if requested_share_key:
            share_key = requested_share_key
        elif resource_rows_all:
            share_key = str(max(resource_rows_all,
                key=lambda row: row.updated_at.timestamp() if row.updated_at else 0).share_key or "default")
        else:
            share_key = groups[0]
        resource_rows = [row for row in resource_rows_all if row.share_key == share_key]
        latest_server = max(resource_rows, key=lambda row: row.updated_at.timestamp() if row.updated_at else 0).server_id if resource_rows else ""
        if not latest_server:
            server_row = db.query(FarmResourceCatalog.server_id).filter(
                FarmResourceCatalog.share_key == share_key
            ).order_by(FarmResourceCatalog.updated_at.desc()).first()
            latest_server = str(server_row[0]) if server_row else "default"
        # Cada servidor fornece seu pr??prio config.json; a share key continua agrupando estoque.
        selected_root = _read_farm_config(latest_server).get("FazendaRecursos", {})
        selected_categories = selected_root.get("Categories", {}) if isinstance(selected_root, dict) else {}
        resources = []
        for category_id, category in selected_categories.items() if isinstance(selected_categories, dict) else []:
            if not isinstance(category, dict):
                continue
            for resource in category.get("Resources", []):
                if isinstance(resource, dict):
                    resources.append({"id": resource.get("Id"), "name": resource.get("Name") or resource.get("Id"),
                                     "category": category_id, "capacity": resource.get("Capacity", 200),
                                     "output_quantity": resource.get("OutputQuantity", 1),
                                     "interval_seconds": resource.get("IntervalSeconds", 3600),
                                     "stack_size": resource.get("StackSize", 25),
                                     "enabled": bool(category.get("Enabled", category_id == "default") and resource.get("Enabled", False)), "share_key": share_key})
        # O estoque numérico do MySQL é a quantidade produzida e resgatável.
        # Keep config resources visible if the plugin's MySQL catalog is stale.
        catalog_rows = db.query(FarmResourceCatalog).filter(
            FarmResourceCatalog.share_key == share_key
        ).order_by(FarmResourceCatalog.updated_at.desc()).all()
        catalog_from_mysql = bool(catalog_rows)
        if catalog_rows:
            player_server_by_resource = {
                row.resource_id: row.server_id for row in resource_rows if row.server_id
            }
            latest_catalog_by_id = {}
            for catalog in catalog_rows:
                if latest_server and catalog.server_id != latest_server:
                    continue
                if catalog.resource_id in latest_catalog_by_id:
                    continue
                player_server = player_server_by_resource.get(catalog.resource_id)
                if player_server and catalog.server_id != player_server:
                    continue
                latest_catalog_by_id[catalog.resource_id] = catalog
            for resource in resources:
                catalog = latest_catalog_by_id.get(str(resource.get("id") or ""))
                if catalog:
                    resource.update({
                        "name": catalog.resource_name or resource["name"],
                        "category": catalog.category or resource["category"],
                        "capacity": catalog.capacity,
                        "output_quantity": catalog.output_quantity,
                        "interval_seconds": catalog.interval_seconds,
                        "stack_size": catalog.stack_size,
                        "server_id": catalog.server_id,
                    })
        latest_player_sync = max((row.updated_at for row in resource_rows if row.updated_at), default=None)
        synced_at_value = latest_player_sync or (state.updated_at if state else None)
        synced_at = synced_at_value.isoformat() if synced_at_value else None
        fresh = bool(synced_at_value and (datetime.now(UTC) - synced_at_value.replace(
            tzinfo=UTC if synced_at_value.tzinfo is None else synced_at_value.tzinfo)).total_seconds() <= 300)
        rows = db.query(FarmRedemption).filter(FarmRedemption.steam_id == steam_id,
            FarmRedemption.share_key == share_key).order_by(FarmRedemption.created_at.desc()).limit(50).all()
        uploads = db.query(FarmUploadedResource).options(load_only(
            FarmUploadedResource.steam_id, FarmUploadedResource.upload_id,
            FarmUploadedResource.resource_id, FarmUploadedResource.resource_name,
            FarmUploadedResource.item_class, FarmUploadedResource.display_name,
            FarmUploadedResource.item_quantity, FarmUploadedResource.blob_size,
            FarmUploadedResource.status, FarmUploadedResource.uploaded_at,
        )).filter(FarmUploadedResource.steam_id == steam_id,
            FarmUploadedResource.share_key == share_key).order_by(
            FarmUploadedResource.uploaded_at.desc()).limit(100).all()
        reserved_rows = db.query(FarmRedemption.resource_id,
                                 (FarmRedemption.amount - FarmRedemption.delivered_amount)).filter(
            FarmRedemption.steam_id == steam_id, FarmRedemption.share_key == share_key,
            FarmRedemption.status.in_(["PENDENTE", "PROCESSANDO"])).all()
        reserved = {}
        for resource_id, amount in reserved_rows:
            reserved[resource_id] = reserved.get(resource_id, 0) + int(amount or 0)
        orders = [{"id": row.id, "resource_id": row.resource_id, "resource_name": row.resource_name,
                   "amount": row.amount, "delivered_amount": row.delivered_amount or 0,
                   "status": row.status, "created_at": row.created_at.isoformat(),
                   "completed_at": row.completed_at.isoformat() if row.completed_at else None}
                  for row in rows]
        uploaded_resources = [{
            "upload_id": row.upload_id, "resource_id": row.resource_id,
            "resource_name": row.resource_name or row.resource_id,
            "display_name": row.display_name, "item_class": row.item_class,
            "item_quantity": row.item_quantity, "status": row.status,
            "uploaded_at": row.uploaded_at.isoformat() if row.uploaded_at else None,
            "blob_size": row.blob_size,
        } for row in uploads]
    except Exception:
        log.exception("farm_player_overview_failed", extra={"steam_id": steam_id})
        return jsonify({"ok": False, "error": "Farm overview unavailable; check WebStore log."}), 503
    finally:
        _release_db_session(db)
    now_epoch = int(datetime.now(UTC).timestamp())
    resource_state_by_id = {str(row.resource_id): row for row in resource_rows}
    for resource in resources:
        state_row = resource_state_by_id.get(str(resource.get("id") or ""))
        projection = _farm_project_production(
            state_row,
            capacity=int(resource.get("capacity") or 1),
            output_quantity=int(resource.get("output_quantity") or 1),
            interval_seconds=int(resource.get("interval_seconds") or 1),
            enabled=bool(resource.get("enabled")),
            now_epoch=now_epoch,
        )
        resource.update(projection)
        resource["reserved"] = int(reserved.get(resource["id"], 0))
        resource["available"] = max(0, int(resource["stock"]) - resource["reserved"])
    return jsonify({"ok": True, "license_active": bool(keyfarm), "license": keyfarm,
                    "resources": resources, "orders": orders, "uploads": uploaded_resources,
                    "share_key": share_key, "share_keys": groups,
                    "catalog_from_mysql": catalog_from_mysql,
                    "stock_available": fresh,
                    "orders_available": fresh, "integration_ready": fresh,
                    "last_sync_at": synced_at})


@app.route("/api/player/farm/redemptions", methods=["POST"])
@login_required
@limiter.limit("10 per hour")
def player_create_farm_redemption():
    steam_id = str(_steam_id_from_session())
    body = request.get_json(silent=True) or {}
    resource_id = str(body.get("resource_id") or "").strip()
    share_key = str(body.get("share_key") or "default").strip()
    try:
        amount = int(body.get("amount", 0))
    except (TypeError, ValueError):
        amount = 0
    if not resource_id or amount < 1 or amount > 1000000 or not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", share_key):
        return jsonify({"ok": False, "error": "Selecione recurso e quantidade validos."}), 400
    db = _get_db_session()
    if db is None:
        return jsonify({"ok": False, "error": "Banco indisponivel."}), 503
    try:
        if not _farm_discord_linked(db, steam_id):
            return _farm_discord_required_response()
        state = db.query(FarmPlayerResource).filter(
            FarmPlayerResource.steam_id == steam_id,
            FarmPlayerResource.share_key == share_key,
            FarmPlayerResource.resource_id == resource_id,
        ).with_for_update().first()
        if not state or not state.updated_at:
            return jsonify({"ok": False, "error": "Servidor ainda nao sincronizou a Fazenda."}), 409
        last_sync = state.updated_at.replace(tzinfo=UTC if state.updated_at.tzinfo is None else state.updated_at.tzinfo)
        if (datetime.now(UTC) - last_sync).total_seconds() > 300:
            return jsonify({"ok": False, "error": "Estoque desatualizado; aguarde a sincronizacao."}), 409
        catalog = db.query(FarmResourceCatalog).filter(
            FarmResourceCatalog.share_key == share_key,
            FarmResourceCatalog.resource_id == resource_id,
            FarmResourceCatalog.enabled.is_(True),
        ).order_by(FarmResourceCatalog.updated_at.desc()).first()
        if not catalog:
            return jsonify({"ok": False, "error": "Recurso nao habilitado no catalogo carregado."}), 404
        _farm_apply_accrual(
            state,
            capacity=int(catalog.capacity or 1),
            output_quantity=int(catalog.output_quantity or 1),
            interval_seconds=int(catalog.interval_seconds or 1),
            enabled=bool(catalog.enabled),
            now_epoch=int(datetime.now(UTC).timestamp()),
        )
        reserved = int(db.query(func.coalesce(func.sum(
            FarmRedemption.amount - FarmRedemption.delivered_amount), 0)).filter(
            FarmRedemption.steam_id == steam_id,
            FarmRedemption.share_key == share_key,
            FarmRedemption.resource_id == resource_id,
            FarmRedemption.status.in_(["PENDENTE", "PROCESSANDO"]),
        ).scalar() or 0)
        available = max(0, int(state.stock or 0) - reserved)
        if amount > available:
            return jsonify({"ok": False, "error": f"Estoque insuficiente. Disponivel: {available}."}), 409
        order = FarmRedemption(id=str(uuid.uuid4()), steam_id=steam_id, share_key=share_key,
            resource_id=resource_id, resource_name=catalog.resource_name, amount=amount,
            stack_size=max(1, int(catalog.stack_size or 1)), status="PENDENTE")
        db.add(order)
        db.flush()
        remaining = amount
        stack_index = 0
        while remaining > 0:
            quantity = min(order.stack_size, remaining)
            db.add(FarmRedemptionDelivery(redemption_id=order.id, stack_index=stack_index,
                quantity=quantity, status="PENDENTE"))
            remaining -= quantity
            stack_index += 1
        db.commit()
        _log("farm_redemption_created", steam_id=steam_id, redemption_id=order.id,
             resource_id=resource_id, amount=amount, share_key=share_key)
        return jsonify({"ok": True, "order": {"id": order.id, "resource_id": resource_id,
            "resource_name": order.resource_name, "amount": amount, "status": order.status,
            "stacks": stack_index,
            "message": "Retirada agendada. Use /fazresgatar no jogo para receber os itens."}}), 201
    except Exception:
        db.rollback()
        log.exception("farm_redemption_create_failed")
        return jsonify({"ok": False, "error": "Nao foi possivel agendar o resgate."}), 500
    finally:
        _release_db_session(db)


@app.route("/api/player/farm/redemptions/<redemption_id>/cancel", methods=["POST"])
@login_required
@limiter.limit("30 per hour")
def player_cancel_farm_redemption(redemption_id: str):
    steam_id = str(_steam_id_from_session())
    db = _get_db_session()
    if db is None:
        return jsonify({"ok": False, "error": "Banco temporariamente indisponível."}), 503
    try:
        row = db.query(FarmRedemption).filter(FarmRedemption.id == redemption_id,
                                             FarmRedemption.steam_id == steam_id).first()
        if not row:
            return jsonify({"ok": False, "error": "Pedido não encontrado."}), 404
        if row.status != "PENDENTE":
            return jsonify({"ok": False, "error": "O pedido já está sendo processado ou foi concluído."}), 409
        row.status = "CANCELADO"
        row.completed_at = datetime.now(UTC)
        deliveries = db.query(FarmRedemptionDelivery).filter(
            FarmRedemptionDelivery.redemption_id == row.id,
            FarmRedemptionDelivery.status == "PENDENTE",
        ).all()
        for delivery in deliveries:
            delivery.status = "CANCELADO"
        db.commit()
        return jsonify({"ok": True, "status": row.status})
    except Exception:
        db.rollback()
        log.exception("farm_redemption_cancel_failed")
        return jsonify({"ok": False, "error": "Não foi possível cancelar o pedido."}), 500
    finally:
        _release_db_session(db)


@app.route("/api/plugin/farm/sync", methods=["POST"])
@api_key_required(allow_admin_session=False)
@limiter.limit("600 per minute")
def plugin_farm_sync():
    body = request.get_json(silent=True) or {}
    steam_id = str(body.get("steam_id") or "").strip()
    stock = body.get("stock")
    if not _is_valid_steamid64(steam_id) or not isinstance(stock, dict) or len(stock) > 1000:
        return jsonify({"ok": False, "error": "Payload de sincronização inválido."}), 400
    config = _read_farm_config(str(body.get("server_id") or "default")).get("FazendaRecursos", {})
    configured = {}
    for category_id, category in (config.get("Categories") or {}).items():
        if category_id != "default" and not category.get("Enabled"):
            continue
        for resource in category.get("Resources", []):
            if resource.get("Enabled") and resource.get("Id"):
                configured[str(resource["Id"])] = max(1, int(resource.get("Capacity", 200)))
    clean_stock = {}
    for key, value in stock.items():
        resource_id = str(key)
        if len(resource_id) > 100 or resource_id not in configured:
            return jsonify({"ok": False, "error": "Identificador de recurso inválido."}), 400
        try:
            quantity = int(value)
        except (TypeError, ValueError):
            return jsonify({"ok": False, "error": "Quantidade inválida no estoque."}), 400
        if quantity < 0 or quantity > configured[resource_id]:
            return jsonify({"ok": False, "error": f"Quantidade fora da capacidade configurada para {resource_id}."}), 400
        clean_stock[resource_id] = quantity
    db = _get_db_session()
    if db is None:
        return jsonify({"ok": False, "error": "Banco temporariamente indisponível."}), 503
    try:
        state = db.query(FarmPlayerState).filter(FarmPlayerState.steam_id == steam_id).with_for_update().first()
        if not state:
            state = FarmPlayerState(steam_id=steam_id)
            db.add(state)
        state.stock_json = json.dumps(clean_stock, separators=(",", ":"))
        state.server_id = str(body.get("server_id") or "default")[:64]
        state.plugin_version = str(body.get("plugin_version") or "")[:32] or None
        state.updated_at = datetime.now(UTC)
        for resource_id, quantity in clean_stock.items():
            row = db.query(FarmPlayerResource).filter_by(steam_id=steam_id, resource_id=resource_id).with_for_update().first()
            if row is None:
                row = FarmPlayerResource(steam_id=steam_id, resource_id=resource_id)
                db.add(row)
            row.stock = quantity
            row.server_id = state.server_id
            row.plugin_version = state.plugin_version
            row.updated_at = state.updated_at
        db.commit()
        return jsonify({"ok": True, "synced_at": state.updated_at.isoformat()})
    except Exception:
        db.rollback()
        log.exception("farm_sync_failed")
        return jsonify({"ok": False, "error": "Falha ao sincronizar estoque."}), 500
    finally:
        _release_db_session(db)


@app.route("/api/plugin/farm/uploads/sync", methods=["POST"])
@api_key_required(allow_admin_session=False)
@limiter.limit("600 per minute")
def plugin_farm_upload_sync():
    body = request.get_json(silent=True) or {}
    steam_id = str(body.get("steam_id") or "").strip()
    upload_id = str(body.get("upload_id") or "").strip()
    resource_id = str(body.get("resource_id") or "").strip()
    status = str(body.get("status") or "active").strip().lower()
    blob_encoded = body.get("blob_base64")
    if (not _is_valid_steamid64(steam_id) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,180}", upload_id)
            or not isinstance(blob_encoded, str) or len(blob_encoded) > 11_184_812):
        return jsonify({"ok": False, "error": "Upload de recurso inválido."}), 400
    if status not in {"active", "recovered", "rolled_back"}:
        return jsonify({"ok": False, "error": "Status de upload inválido."}), 400
    config = _read_farm_config(str(body.get("server_id") or "default")).get("FazendaRecursos", {})
    resources = {}
    for category_id, category in (config.get("Categories") or {}).items():
        if category_id != "default" and not category.get("Enabled"):
            continue
        for resource in category.get("Resources", []):
            if resource.get("Enabled") and resource.get("Id"):
                resources[str(resource["Id"])] = str(resource.get("Name") or resource["Id"])
    if resource_id not in resources or len(resource_id) > 100:
        return jsonify({"ok": False, "error": "Recurso não está habilitado na Fazenda."}), 400
    try:
        item_blob = base64.b64decode(blob_encoded, validate=True)
    except (ValueError, base64.binascii.Error):
        return jsonify({"ok": False, "error": "Blob de item inválido."}), 400
    if not item_blob or len(item_blob) > 8 * 1024 * 1024:
        return jsonify({"ok": False, "error": "Tamanho do item fora do limite."}), 413
    uploaded_epoch = body.get("uploaded_at")
    try:
        uploaded_at = datetime.fromtimestamp(max(0, int(uploaded_epoch)), UTC) if uploaded_epoch else datetime.now(UTC)
    except (TypeError, ValueError, OSError):
        return jsonify({"ok": False, "error": "Data de upload inválida."}), 400
    try:
        quantity = int(body.get("item_quantity", 1))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "Quantidade de itens inválida."}), 400
    if quantity < 1 or quantity > 100_000:
        return jsonify({"ok": False, "error": "Quantidade de itens fora do limite."}), 400

    db = _get_db_session()
    if db is None:
        return jsonify({"ok": False, "error": "Banco temporariamente indisponível."}), 503
    try:
        if status == "active" and not _farm_discord_linked(db, steam_id):
            return jsonify({"ok": False, "discord_link_required": True,
                            "error": "Conta Discord vinculada obrigatória para usar a Fazenda."}), 403
        row = db.query(FarmUploadedResource).filter_by(steam_id=steam_id, upload_id=upload_id).with_for_update().first()
        if row:
            if row.item_blob != item_blob or row.resource_id != resource_id:
                db.rollback()
                return jsonify({"ok": False, "error": "ID de upload já existe com outros dados."}), 409
            row.status = status
            row.server_id = str(body.get("server_id") or "default")[:64]
        else:
            row = FarmUploadedResource(
                steam_id=steam_id, upload_id=upload_id, resource_id=resource_id,
                resource_name=resources[resource_id],
                item_class=str(body.get("item_class") or "")[:255],
                display_name=str(body.get("display_name") or "")[:160],
                item_quantity=quantity, blob_size=len(item_blob), status=status,
                server_id=str(body.get("server_id") or "default")[:64],
                uploaded_at=uploaded_at, item_blob=item_blob,
            )
            db.add(row)
        db.commit()
        return jsonify({"ok": True, "upload_id": upload_id, "stored_bytes": len(item_blob),
                        "status": row.status})
    except Exception:
        db.rollback()
        log.exception("farm_upload_sync_failed")
        return jsonify({"ok": False, "error": "Falha ao salvar o upload da Fazenda."}), 500
    finally:
        _release_db_session(db)


@app.route("/api/plugin/farm/redemptions/claim", methods=["POST"])
@api_key_required(allow_admin_session=False)
@limiter.limit("120 per minute")
def plugin_farm_claim_redemptions():
    body = request.get_json(silent=True) or {}
    sid = str(body.get("steam_id") or "").strip()
    server_id = str(body.get("server_id") or "").strip()[:64]
    if not _is_valid_steamid64(sid) or not server_id:
        return jsonify({"ok": False, "error": "steam_id e server_id são obrigatórios."}), 400
    db = _get_db_session()
    if db is None:
        return jsonify({"ok": False, "error": "Banco temporariamente indisponível."}), 503
    try:
        if not _farm_discord_linked(db, sid):
            return jsonify({"ok": False, "discord_link_required": True,
                            "error": "Conta Discord vinculada obrigatória para resgatar recursos da Fazenda."}), 403
        now = datetime.now(UTC)
        lease_expired = now - timedelta(minutes=2)
        candidates = db.query(FarmRedemption).filter(
            FarmRedemption.steam_id == sid,
            or_(FarmRedemption.status == "PENDENTE",
                and_(FarmRedemption.status == "PROCESSANDO", FarmRedemption.claimed_at < lease_expired))
        ).order_by(FarmRedemption.created_at.asc()).limit(25).all()
        rows = []
        for candidate in candidates:
            updated = db.query(FarmRedemption).filter(
                FarmRedemption.id == candidate.id,
                or_(FarmRedemption.status == "PENDENTE",
                    and_(FarmRedemption.status == "PROCESSANDO", FarmRedemption.claimed_at < lease_expired))
            ).update({FarmRedemption.status: "PROCESSANDO", FarmRedemption.claimed_by: server_id,
                      FarmRedemption.claimed_at: now}, synchronize_session=False)
            if updated:
                rows.append({"id": candidate.id, "resource_id": candidate.resource_id,
                             "amount": candidate.amount, "status": "PROCESSANDO"})
        db.commit()
        return jsonify({"ok": True, "orders": rows})
    except Exception:
        db.rollback()
        log.exception("farm_redemption_claim_failed")
        return jsonify({"ok": False, "error": "Falha ao reservar os pedidos."}), 500
    finally:
        _release_db_session(db)


@app.route("/api/plugin/farm/redemptions/<redemption_id>/result", methods=["POST"])
@api_key_required(allow_admin_session=False)
@limiter.limit("120 per minute")
def plugin_farm_redemption_result(redemption_id: str):
    body = request.get_json(silent=True) or {}
    status = str(body.get("status") or "").upper()
    if status not in {"ENTREGUE", "ERRO"}:
        return jsonify({"ok": False, "error": "Status de conclusão inválido."}), 400
    db = _get_db_session()
    if db is None:
        return jsonify({"ok": False, "error": "Banco temporariamente indisponível."}), 503
    try:
        row = db.query(FarmRedemption).filter(FarmRedemption.id == redemption_id).with_for_update().first()
        if not row:
            return jsonify({"ok": False, "error": "Pedido não encontrado."}), 404
        if row.status not in {"PENDENTE", "PROCESSANDO"}:
            return jsonify({"ok": True, "status": row.status, "duplicate": True})
        if row.status == "PROCESSANDO" and row.claimed_by != str(body.get("server_id") or ""):
            return jsonify({"ok": False, "error": "Pedido reservado por outra instância do servidor."}), 409
        row.status = status
        row.completed_at = datetime.now(UTC)
        db.commit()
        return jsonify({"ok": True, "status": row.status})
    except Exception:
        db.rollback()
        log.exception("farm_redemption_result_failed")
        return jsonify({"ok": False, "error": "Falha ao atualizar pedido."}), 500
    finally:
        _release_db_session(db)


@app.route("/api/admin/farm/config", methods=["GET"])
@admin_required
@limiter.limit("30 per minute")
def admin_get_farm_config():
    server_id = str(request.args.get("server_id") or "default").strip()
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", server_id):
        return jsonify({"ok": False, "error": "ServerId invalido."}), 400
    db = _get_db_session()
    if db is None:
        return jsonify({"ok": False, "error": "Banco temporariamente indisponivel."}), 503
    try:
        catalog_rows = db.query(FarmResourceCatalog.server_id, FarmResourceCatalog.share_key).order_by(
            FarmResourceCatalog.updated_at.desc()).all()
        server_keys: dict[str, str] = {}
        for sid, key in catalog_rows:
            server_keys.setdefault(str(sid), str(key or "default"))
        registered_server_count = len(server_keys)
        config_rows = db.query(FarmServerConfig).all()
        for saved in config_rows:
            server_keys[saved.server_id] = saved.share_key or "default"
        if not server_keys:
            server_keys["default"] = "default"
        if server_id not in server_keys:
            server_id = next(iter(sorted(server_keys)))
        row = db.get(FarmServerConfig, server_id)
        source = "mysql" if row else "default"
        if row:
            config = json.loads(row.config_json)
            if isinstance(config, dict) and _persist_arkomega_path_migration(db, row, config):
                source = "mysql_migrated"
        else:
            share_key = server_keys.get(server_id, "default")
            legacy = db.get(FarmShareConfig, share_key)
            if legacy:
                config = json.loads(legacy.config_json)
                if isinstance(config, dict) and _persist_arkomega_path_migration(db, legacy, config):
                    source = "legacy_migrated"
                source = "legacy"
            else:
                config = _farm_default_config()
        config = _merge_farm_default_resources(config if isinstance(config, dict) else _farm_default_config())
        root = config.get("FazendaRecursos")
        if not isinstance(root, dict):
            config = _farm_default_config()
            root = config["FazendaRecursos"]
        root["ServerId"] = server_id
        root["FarmShareKey"] = server_keys.get(server_id, root.get("FarmShareKey", "default"))
        return jsonify({"ok": True, "config": config, "server_id": server_id,
                        "servers": [{"server_id": sid, "share_key": key} for sid, key in sorted(server_keys.items())],
                        "server_count": registered_server_count,
                        "source": source, "revision": row.revision if row else None})
    except (ValueError, TypeError):
        log.exception("farm_server_config_read_failed", extra={"server_id": server_id})
        return jsonify({"ok": False, "error": "Configuracao da Fazenda invalida no MySQL."}), 500
    finally:
        _release_db_session(db)


@app.route("/api/admin/farm/config", methods=["PUT"])
@admin_required
@limiter.limit("20 per hour")
def admin_put_farm_config():
    payload, error = _validate_farm_config(request.get_json(silent=True))
    if error:
        return jsonify({"ok": False, "error": error}), 400
    root = payload["FazendaRecursos"]
    server_id = root["ServerId"]
    share_key = root["FarmShareKey"]
    serialized = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    revision = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
    db = _get_db_session()
    if db is None:
        return jsonify({"ok": False, "error": "Banco temporariamente indisponivel."}), 503
    try:
        registered = {str(row[0]) for row in db.query(FarmResourceCatalog.server_id).distinct().all()}
        if registered and server_id not in registered:
            return jsonify({"ok": False, "error": "Servidor nao registrado pela Fazenda; sincronize o plugin antes de configurar."}), 409
        row = db.get(FarmServerConfig, server_id)
        if row is None:
            row = FarmServerConfig(server_id=server_id, share_key=share_key, config_json=serialized,
                                   revision=revision, updated_at=datetime.now(UTC))
            db.add(row)
        else:
            row.share_key = share_key
            row.config_json = serialized
            row.revision = revision
            row.updated_at = datetime.now(UTC)
        db.commit()
    except Exception:
        db.rollback()
        log.exception("farm_server_config_save_failed", extra={"server_id": server_id})
        return jsonify({"ok": False, "error": "Nao foi possivel salvar a configuracao deste servidor no MySQL."}), 500
    finally:
        _release_db_session(db)
    _log("farm_server_config_saved", admin=_steam_id_from_session(), server_id=server_id,
         share_key=share_key, revision=revision)
    return jsonify({"ok": True, "config": payload, "server_id": server_id,
                    "source": "mysql", "revision": revision,
                    "message": "Configuracao individual salva no MySQL; servidores com o mesmo ServerId aplicarao esta revisao."})

@app.route("/api/player/points", methods=["GET"])
@login_required
@limiter.limit("120 per minute; 3000 per hour", override_defaults=True)
def player_points():
    steam_id = str(_steam_id_from_session())
    if not _db_ready():
        return jsonify({
            "ok": False,
            "error": "Banco temporariamente indisponível. Recarregue em alguns segundos.",
            "db_offline": True,
        }), 503
    try:
        balance = _get_player_points(steam_id)
    except Exception as exc:
        _log_error("player_points", steam_id=steam_id, error=str(exc))
        return jsonify({
            "ok": False,
            "error": "Não foi possível consultar seu saldo. Tente novamente.",
            "db_offline": True,
        }), 503
    if balance is None:
        return jsonify({
            "ok": False,
            "error": "Saldo indisponível no momento. Tente novamente.",
            "db_offline": True,
        }), 503
    return jsonify({"ok": True, "steam_id": steam_id, "points": balance})


def _describe_catalog_entry(item_type: str, item_id: str) -> dict[str, Any]:
    data = _read_shop_config()
    if item_type == "kit":
        entry = (data.get("Kits") or {}).get(item_id) or {}
    else:
        entry = (data.get("Items") or data.get("ShopItems") or {}).get(item_id) or {}
    out: dict[str, Any] = {
        "name": entry.get("Description") or item_id,
        "description": entry.get("Description") or "",
        "price": int(entry.get("Price", 0) or 0),
        "type": entry.get("Type") or ("kit" if item_type == "kit" else "item"),
    }
    try:
        from dino_levels import dino_card_meta, is_dino_entry

        if isinstance(entry, dict) and is_dino_entry(entry):
            m = dino_card_meta(entry, item_id)
            out.update({
                "dino_level": m["dino_level"],
                "dino_levels": m.get("dino_levels"),
                "dino_gender": m["dino_gender"],
                "dino_gender_label": m["dino_gender_label"],
                "dino_count": m["dino_count"],
            })
    except Exception:
        pass
    return out


def _resolve_payment_method(row: PointPayment) -> str:
    """Retorna 'pix', 'card' ou 'boleto' — usa coluna persistida ou infere por dados legados."""
    pm = str(row.payment_method or "").strip().lower()
    if pm in ("pix", "card", "boleto"):
        return pm
    try:
        if getattr(row, 'pix_copy_paste', None) or getattr(row, 'pix_qr_base64', None):
            return "pix"
    except Exception:
        pass
    return "card"


def _finalize_pix_payment(db: Any, payment: PointPayment, mp_status: str, *, source: str = "web") -> None:
    mapped = map_mp_status(mp_status)
    locked = (
        db.query(PointPayment)
        .filter(PointPayment.payment_id == payment.payment_id)
        .with_for_update()
        .first()
    )
    if not locked:
        return
    payment = locked
    payment_id = payment.payment_id
    old_status = payment.status
    if payment.status == "ABANDONADO" and mapped == "PENDENTE":
        return
    # Doação já paga/creditada: notificação tardia de OUTRA tentativa (recusada/expirada/
    # pendente) não pode rebaixar o status — só estorno altera uma doação aprovada.
    if (payment.credited or old_status == "APROVADO") and mapped in ("PENDENTE", "RECUSADO", "EXPIRADO"):
        return
    payment.status = mapped
    payment.updated_at = _now()
    if old_status != mapped:
        _audit_event(
            "pix_status_updated",
            actor_steam_id=payment.steam_id,
            order_id=payment.payment_id,
            item_id=payment.package_id,
            amount=payment.points,
            status_before=old_status,
            status_after=mapped,
            message=f"Doação {old_status} → {mapped}",
            source=source,
            mp_payment_id=payment.mp_payment_id,
            mp_status_raw=mp_status,
            amount_brl=payment.amount_brl,
            package_label=_package_label(payment.package_id),
            credited=payment.credited,
            payment_method=_resolve_payment_method(payment),
            persist=False,
        )
        payment = (
            db.query(PointPayment)
            .filter(PointPayment.payment_id == payment_id)
            .with_for_update()
            .first()
        )
        if not payment:
            return
    if mapped == "APROVADO" and not payment.credited:
        try:
            new_balance = _add_player_points_tx(db, payment.steam_id, payment.points)
            payment.credited = True
            pm = _resolve_payment_method(payment)
            _audit_event(
                "pix_credited",
                actor_steam_id=payment.steam_id,
                order_id=payment.payment_id,
                item_id=payment.package_id,
                amount=payment.points,
                status_after="APROVADO",
                message=f"Doação creditada ({pm}) — {_package_label(payment.package_id)}",
                source=source,
                mp_payment_id=payment.mp_payment_id,
                amount_brl=payment.amount_brl,
                new_balance=new_balance,
                package_label=_package_label(payment.package_id),
                payment_method=pm,
                persist=False,
            )
            _log(
                "pix_credited",
                payment_id=payment.payment_id,
                steam_id=payment.steam_id,
                points=payment.points,
                new_balance=new_balance,
            )
            try:
                from amber_ledger import record_donation

                record_donation(
                    db,
                    payment_id=payment.payment_id,
                    steam_id=payment.steam_id,
                    points=int(payment.points),
                )
            except Exception as amber_exc:
                log.warning("Ambarômetro donation hook: %s", amber_exc)
            try:
                from lottery_service import on_donation_credited

                on_donation_credited(
                    db,
                    payment_id=payment.payment_id,
                    steam_id=payment.steam_id,
                    amount_brl=float(payment.amount_brl or 0),
                )
            except Exception as lottery_exc:
                log.warning("Sorteio donation hook: %s", lottery_exc)
            try:
                from arkbank_service import credit_donation_brl

                credit_donation_brl(
                    db,
                    payment_id=payment.payment_id,
                    steam_id=payment.steam_id,
                    amount_brl=float(payment.amount_brl or 0),
                    payment_method=pm,
                    commit=False,
                )
            except Exception as ark_exc:
                log.warning("ARKBANK donation_brl hook: %s", ark_exc)
        except Exception as exc:
            _audit_event(
                "pix_credit_failed",
                severity="error",
                actor_steam_id=payment.steam_id,
                order_id=payment.payment_id,
                item_id=payment.package_id,
                amount=payment.points,
                status_after=mapped,
                message=f"Falha ao creditar Ambares: {exc}",
                source=source,
                mp_payment_id=payment.mp_payment_id,
                amount_brl=payment.amount_brl,
                error=str(exc),
                persist=False,
            )
            _log_error(
                "pix_credit_failed",
                payment_id=payment.payment_id,
                steam_id=payment.steam_id,
                points=payment.points,
                error=str(exc),
            )
            raise
    if mapped == "ESTORNADO":
        try:
            from lottery_service import revoke_lottery_numbers_for_payment

            revoke_lottery_numbers_for_payment(db, payment_id=payment_id)
        except Exception as lottery_revoke_exc:
            log.warning("Sorteio revoke hook: %s", lottery_revoke_exc)
        try:
            from arkbank_service import debit_donation_clawback

            debit_donation_clawback(
                db,
                payment_id=payment_id,
                steam_id=str(payment.steam_id or ""),
                amount_brl=float(payment.amount_brl or 0),
                commit=False,
            )
        except Exception as ark_exc:
            log.warning("ARKBANK donation clawback hook: %s", ark_exc)


@app.route("/api/player/available", methods=["GET"])
@login_required
def player_available():
    """Itens/kits pendentes de resgate e ofertas gratuitas."""
    if (err := _require_db()) is not None:
        return err
    steam_id = str(_steam_id_from_session())
    db = _SessionLocal()
    try:
        pending_rows = (
            db.query(Order)
            .options(
                load_only(
                    Order.order_id,
                    Order.item_type,
                    Order.item_id,
                    Order.amount,
                    Order.status,
                    Order.last_error,
                    Order.retry_count,
                    Order.points_spent,
                    Order.original_order_id,
                    Order.created_at,
                    Order.steam_id,
                )
            )
            .filter(
                Order.steam_id == steam_id,
                Order.status.in_(("PENDENTE", "ENTREGANDO", "ERRO")),
                Order.item_type != "custom_dino",
            )
            .order_by(Order.created_at.desc())
            .limit(50)
            .all()
        )
        pending = []
        for row in pending_rows:
            meta = _describe_catalog_entry(row.item_type, row.item_id)
            policy = _order_cancel_policy(row)
            st = str(row.status or "PENDENTE").upper()
            delivery_state = {
                "PENDENTE": "queued",
                "ENTREGANDO": "delivering",
                "ERRO": "failed",
            }.get(st, "queued")
            pending.append({
                "order_id": row.order_id,
                "item_type": row.item_type,
                "item_id": row.item_id,
                "amount": row.amount,
                "status": row.status,
                "delivery_state": delivery_state,
                "last_error": row.last_error,
                "retry_count": int(row.retry_count or 0),
                "points_spent": int(row.points_spent or 0),
                "can_cancel": bool(policy["can_cancel"]) and st == "PENDENTE",
                "is_license": bool(policy["is_license"]),
                "is_season_pass": bool(policy.get("is_season_pass")),
                "cancel_blocked_code": policy.get("cancel_blocked_code"),
                "cancel_blocked_reason": policy.get("cancel_blocked_reason"),
                "cancel_available_at": policy.get("cancel_available_at"),
                "name": meta["name"],
                "description": meta["description"],
                "dino_level": meta.get("dino_level"),
                "dino_levels": meta.get("dino_levels"),
                "dino_gender": meta.get("dino_gender"),
                "dino_gender_label": meta.get("dino_gender_label"),
                "dino_count": meta.get("dino_count"),
                "created_at": row.created_at.isoformat() if row.created_at else None,
            })

        redeemable: list[dict[str, Any]] = []
        cfg = _read_shop_config()
        for key, itm in (cfg.get("Items") or cfg.get("ShopItems") or {}).items():
            if not isinstance(itm, dict):
                continue
            price = int(itm.get("Price", 0) or 0)
            if price == 0:
                redeemable.append({
                    "key": key,
                    "catalog_kind": "item",
                    "purchase_type": "shop",
                    "name": itm.get("Description") or key,
                    "description": itm.get("Description") or "",
                    "price": 0,
                    "type": itm.get("Type") or "item",
                })
        for key, kit in (cfg.get("Kits") or {}).items():
            if not isinstance(kit, dict):
                continue
            price = int(kit.get("Price", 0) or 0)
            if price == 0:
                redeemable.append({
                    "key": key,
                    "catalog_kind": "kit",
                    "purchase_type": "kit",
                    "name": kit.get("Name") or kit.get("Description") or key,
                    "description": kit.get("KitDescription") or kit.get("Description") or "",
                    "price": 0,
                    "type": "kit",
                })

        return jsonify({
            "ok": True,
            "pending": pending,
            "redeemable": redeemable,
            "cancel_policy": {
                "cooldown_hours": _ORDER_CANCEL_COOLDOWN_HOURS,
                "auto_cancel_hours": _ORDER_AUTO_EXPIRE_HOURS,
                "desist_refund_factor": _ORDER_DESIST_REFUND_FACTOR,
                "licenses_irrevocable": True,
                "full_refund_requires_contest_ticket": True,
            },
        })
    except Exception as exc:
        _log_error("player_available", steam_id=steam_id, error=str(exc))
        return jsonify({"ok": False, "error": str(exc)}), 500
    finally:
        _release_db_session(db)


@app.route("/api/player/pix/payer-form", methods=["GET"])
@login_required
def player_pix_payer_form():
    """Campos exigidos ao jogador antes de gerar PIX (Mercado Pago / Brasil)."""
    return jsonify({"ok": True, "fields": PIX_PAYER_FORM})


@app.route("/api/player/card/payer-form", methods=["GET"])
@login_required
def player_card_payer_form():
    """Campos para checkout com cartão (internacional — documento opcional)."""
    return jsonify({"ok": True, "fields": CARD_PAYER_FORM})


@app.route("/api/player/pix/checkout", methods=["POST"])
@login_required
@limiter.limit("5 per minute; 20 per hour")
def player_pix_checkout():
    if (err := _require_db()) is not None:
        return err
    steam_id = str(_steam_id_from_session())
    if (dn_err := _guard_player_commerce(steam_id)) is not None:
        return dn_err
    if not _pix_enabled():
        return jsonify({"ok": False, "error": "Doação PIX não configurada (indisponível)"}), 503

    body = request.get_json(force=True, silent=True) or {}
    package_id = str(body.get("package_id", "")).strip()
    packages = _load_point_packages()
    package = next((p for p in packages if str(p.get("id")) == package_id), None)
    if not package:
        return jsonify({"ok": False, "error": "Pacote de pontos inválido"}), 400

    try:
        payer = normalize_pix_payer_input(body.get("payer"))
    except PayerValidationError as exc:
        return jsonify({"ok": False, "error": str(exc), "field": exc.field}), 400

    points = int(package.get("points", 0) or 0)
    price_brl = float(package.get("price_brl", 0) or 0)
    if points <= 0 or price_brl <= 0:
        return jsonify({"ok": False, "error": "Pacote mal configurado"}), 400

    steam_id = str(_steam_id_from_session())
    payment_id = str(uuid.uuid4())
    label = str(package.get("label") or f"{points:,}".replace(",", ".") + f" {_AMBER_SINGULAR if points == 1 else _AMBER_PLURAL}")
    description = f"Doação ARKLAND — {label} ({steam_id})"

    try:
        mp_resp = create_pix_payment(
            _get_mp_access_token(),
            amount_brl=price_brl,
            description=description,
            external_reference=payment_id,
            idempotency_key=payment_id,
            payer=payer,
            notification_url=_mp_notification_url() or None,
        )
    except PixPaymentError as exc:
        _audit_event(
            "pix_checkout_failed",
            severity="error",
            actor_steam_id=steam_id,
            item_id=package_id,
            amount=points,
            message=f"Mercado Pago recusou checkout: {exc}",
            amount_brl=price_brl,
            package_label=label,
            error=str(exc),
        )
        return jsonify({"ok": False, "error": f"Mercado Pago: {exc}"}), 502

    mp_id, qr_b64, copy_paste = extract_pix_data(mp_resp)
    if not mp_id:
        return jsonify({"ok": False, "error": "Resposta PIX inválida do Mercado Pago"}), 502

    payment_status = map_mp_status(str(mp_resp.get("status", "pending")))
    db = _SessionLocal()
    try:
        row = PointPayment(
            payment_id=payment_id,
            mp_payment_id=mp_id,
            steam_id=steam_id,
            package_id=package_id,
            amount_brl=price_brl,
            points=points,
            status=payment_status,
            pix_qr_base64=qr_b64,
            pix_copy_paste=copy_paste,
            payer_email=payer.get("email"),
            payment_method="pix",
            created_at=_now(),
            updated_at=_now(),
        )
        db.add(row)
        db.commit()
        _audit_event(
            "pix_checkout_created",
            actor_steam_id=steam_id,
            order_id=payment_id,
            item_id=package_id,
            amount=points,
            status_after=payment_status,
            message=f"Tentativa PIX — {label} — R$ {price_brl:.2f}",
            amount_brl=price_brl,
            mp_payment_id=mp_id,
            payer_email=payer.get("email"),
            package_label=label,
            payment_method="pix",
        )
        _log("pix_checkout", payment_id=payment_id, steam_id=steam_id, package_id=package_id, mp_id=mp_id)
        return jsonify({
            "ok": True,
            "payment_id": payment_id,
            "mp_payment_id": mp_id,
            "status": payment_status,
            "points": points,
            "amount_brl": price_brl,
            "label": label,
            "pix_qr_base64": str(qr_b64) if qr_b64 is not None else None,
            "pix_copy_paste": str(copy_paste) if copy_paste is not None else None,
        })
    except Exception as exc:
        db.rollback()
        _log_error("pix_checkout_db", payment_id=payment_id, error=str(exc))
        return jsonify({"ok": False, "error": str(exc)}), 500
    finally:
        _release_db_session(db)


def _resolve_point_package(package_id: str) -> tuple[dict[str, Any] | None, str | None]:
    """Resolve pacote pelo id — preço e pontos sempre do servidor."""
    pid = str(package_id or "").strip()
    if not pid:
        return None, "Pacote de pontos inválido"
    package = next((p for p in _load_point_packages() if str(p.get("id")) == pid), None)
    if not package:
        return None, "Pacote de pontos inválido"
    points = int(package.get("points", 0) or 0)
    price_brl = float(package.get("price_brl", 0) or 0)
    if points <= 0 or price_brl <= 0:
        return None, "Pacote mal configurado"
    return package, None


@app.route("/api/player/card/checkout", methods=["POST"])
@login_required
@limiter.limit("5 per minute; 20 per hour")
def player_card_checkout():
    if (err := _require_db()) is not None:
        return err
    steam_id = str(_steam_id_from_session())
    if (dn_err := _guard_player_commerce(steam_id)) is not None:
        return dn_err
    if not _payments_enabled():
        return jsonify({"ok": False, "error": "Doação por cartão não configurada (indisponível)"}), 503

    body = request.get_json(force=True, silent=True) or {}
    package_id = str(body.get("package_id", "")).strip()
    package, pkg_err = _resolve_point_package(package_id)
    if pkg_err:
        return jsonify({"ok": False, "error": pkg_err}), 400

    try:
        payer = normalize_card_payer_input(body.get("payer"))
    except PayerValidationError as exc:
        return jsonify({"ok": False, "error": str(exc), "field": exc.field}), 400

    points = int(package.get("points", 0) or 0)
    price_brl = float(package.get("price_brl", 0) or 0)
    payment_id = str(uuid.uuid4())
    label = str(package.get("label") or f"{points:,}".replace(",", ".") + f" {_AMBER_SINGULAR if points == 1 else _AMBER_PLURAL}")
    description = f"Doação ARKLAND — {label} ({steam_id})"
    base = _shop_public_base_url()
    back_urls = {
        "success": f"{base}/?mp_card_return=success",
        "failure": f"{base}/?mp_card_return=failure",
        "pending": f"{base}/?mp_card_return=pending",
    }

    try:
        mp_resp = create_card_checkout_preference(
            _get_mp_access_token(),
            amount_brl=price_brl,
            description=description,
            external_reference=payment_id,
            payer=payer,
            back_urls=back_urls,
            notification_url=_mp_notification_url() or None,
        )
    except PixPaymentError as exc:
        _audit_event(
            "card_checkout_failed",
            severity="error",
            actor_steam_id=steam_id,
            item_id=package_id,
            amount=points,
            message=f"Mercado Pago recusou checkout cartão: {exc}",
            amount_brl=price_brl,
            package_label=label,
            error=str(exc),
        )
        return jsonify({"ok": False, "error": f"Mercado Pago: {exc}"}), 502

    checkout_url = extract_checkout_url(mp_resp, sandbox=_mp_sandbox())
    if not checkout_url:
        return jsonify({"ok": False, "error": "Resposta de checkout inválida do Mercado Pago"}), 502

    db = _SessionLocal()
    try:
        row = PointPayment(
            payment_id=payment_id,
            mp_payment_id=None,
            steam_id=steam_id,
            package_id=package_id,
            amount_brl=price_brl,
            points=points,
            status="PENDENTE",
            payer_email=payer.get("email"),
            payment_method="card",
            created_at=_now(),
            updated_at=_now(),
        )
        db.add(row)
        db.commit()
        _audit_event(
            "card_checkout_created",
            actor_steam_id=steam_id,
            order_id=payment_id,
            item_id=package_id,
            amount=points,
            status_after=row.status,
            message=f"Tentativa cartão — {label} — R$ {price_brl:.2f}",
            amount_brl=price_brl,
            payer_email=payer.get("email"),
            package_label=label,
            payment_method="card",
        )
        _log("card_checkout", payment_id=payment_id, steam_id=steam_id, package_id=package_id)
        return jsonify({
            "ok": True,
            "payment_id": payment_id,
            "status": "PENDENTE",
            "points": points,
            "amount_brl": price_brl,
            "label": label,
            "checkout_url": checkout_url,
            "sandbox": bool(_mp_sandbox()),
        })
    except Exception as exc:
        db.rollback()
        return jsonify({"ok": False, "error": str(exc)}), 500
    finally:
        _release_db_session(db)


@app.route("/api/player/boleto/checkout", methods=["POST"])
@login_required
@limiter.limit("5 per minute; 20 per hour")
def player_boleto_checkout():
    if (err := _require_db()) is not None:
        return err
    steam_id = str(_steam_id_from_session())
    if (dn_err := _guard_player_commerce(steam_id)) is not None:
        return dn_err
    if not _boleto_mp_enabled():
        return jsonify({"ok": False, "error": "Doação por boleto não configurada (indisponível)"}), 503

    body = request.get_json(force=True, silent=True) or {}
    package_id = str(body.get("package_id", "")).strip()
    package, pkg_err = _resolve_point_package(package_id)
    if pkg_err:
        return jsonify({"ok": False, "error": pkg_err}), 400

    try:
        # Mesmos campos do PIX (CPF obrigatório) — Checkout Pro boleto exige documento.
        payer = normalize_pix_payer_input(body.get("payer"))
    except PayerValidationError as exc:
        return jsonify({"ok": False, "error": str(exc), "field": exc.field}), 400

    points = int(package.get("points", 0) or 0)
    price_brl = float(package.get("price_brl", 0) or 0)
    payment_id = str(uuid.uuid4())
    label = str(package.get("label") or f"{points:,}".replace(",", ".") + f" {_AMBER_SINGULAR if points == 1 else _AMBER_PLURAL}")
    description = f"Doação ARKLAND — {label} ({steam_id})"
    base = _shop_public_base_url()
    back_urls = {
        "success": f"{base}/?mp_boleto_return=success",
        "failure": f"{base}/?mp_boleto_return=failure",
        "pending": f"{base}/?mp_boleto_return=pending",
    }

    try:
        mp_resp = create_boleto_checkout_preference(
            _get_mp_access_token(),
            amount_brl=price_brl,
            description=description,
            external_reference=payment_id,
            payer=payer,
            back_urls=back_urls,
            notification_url=_mp_notification_url() or None,
        )
    except PixPaymentError as exc:
        _audit_event(
            "boleto_checkout_failed",
            severity="error",
            actor_steam_id=steam_id,
            item_id=package_id,
            amount=points,
            message=f"Mercado Pago recusou checkout boleto: {exc}",
            amount_brl=price_brl,
            package_label=label,
            error=str(exc),
        )
        return jsonify({"ok": False, "error": f"Mercado Pago: {exc}"}), 502

    checkout_url = extract_checkout_url(mp_resp, sandbox=_mp_sandbox())
    if not checkout_url:
        return jsonify({"ok": False, "error": "Resposta de checkout inválida do Mercado Pago"}), 502

    db = _SessionLocal()
    try:
        row = PointPayment(
            payment_id=payment_id,
            mp_payment_id=None,
            steam_id=steam_id,
            package_id=package_id,
            amount_brl=price_brl,
            points=points,
            status="PENDENTE",
            payer_email=payer.get("email"),
            payment_method="boleto",
            created_at=_now(),
            updated_at=_now(),
        )
        db.add(row)
        db.commit()
        _audit_event(
            "boleto_checkout_created",
            actor_steam_id=steam_id,
            order_id=payment_id,
            item_id=package_id,
            amount=points,
            status_after=row.status,
            message=f"Tentativa boleto — {label} — R$ {price_brl:.2f}",
            amount_brl=price_brl,
            payer_email=payer.get("email"),
            package_label=label,
            payment_method="boleto",
        )
        _log("boleto_checkout", payment_id=payment_id, steam_id=steam_id, package_id=package_id)
        return jsonify({
            "ok": True,
            "payment_id": payment_id,
            "status": "PENDENTE",
            "points": points,
            "amount_brl": price_brl,
            "label": label,
            "checkout_url": checkout_url,
            "sandbox": bool(_mp_sandbox()),
        })
    except Exception as exc:
        db.rollback()
        return jsonify({"ok": False, "error": str(exc)}), 500
    finally:
        _release_db_session(db)


# Throttle de poll externo ao Mercado Pago por pagamento — o frontend re-polla
# a cada poucos segundos; sem isto cada poll fazia HTTP síncrono (30s timeout)
# segurando worker + sessão MySQL durante instabilidade do MP.
_PIX_MP_POLL_MIN_INTERVAL = 8.0
_PIX_MP_POLL_TIMEOUT = 8.0
_MP_WEBHOOK_FETCH_TIMEOUT = 8.0
_PIX_TERMINAL_STATUSES = frozenset({"RECUSADO", "EXPIRADO", "ESTORNADO"})
_PIX_MP_POLL_LAST: dict[str, float] = {}
_PIX_MP_POLL_LOCK = threading.Lock()


def _payment_needs_mp_poll(payment: PointPayment) -> bool:
    """True se vale consultar o MP — inclui ABANDONADO (jogador pode ter pago após fechar o modal)."""
    if payment.credited or payment.status == "APROVADO":
        return False
    if payment.status in _PIX_TERMINAL_STATUSES:
        return False
    return bool(payment.mp_payment_id)


def _pix_mp_poll_allowed(payment_id: str) -> bool:
    """True se já passou o intervalo mínimo desde o último fetch MP deste pagamento."""
    now = time.monotonic()
    with _PIX_MP_POLL_LOCK:
        last = _PIX_MP_POLL_LAST.get(payment_id, 0.0)
        if now - last < _PIX_MP_POLL_MIN_INTERVAL:
            return False
        _PIX_MP_POLL_LAST[payment_id] = now
        if len(_PIX_MP_POLL_LAST) > 500:
            cutoff = now - 3600.0
            for key in [k for k, v in _PIX_MP_POLL_LAST.items() if v < cutoff]:
                _PIX_MP_POLL_LAST.pop(key, None)
        return True


@app.route("/api/player/pix/<payment_id>/status", methods=["GET"])
@login_required
@limiter.limit("20 per minute; 300 per hour", override_defaults=True)
def player_pix_status(payment_id: str):
    """Status PIX — tempo-real; NÃO cachear (Fase 4). Confirmação MP em background."""
    if (err := _require_db()) is not None:
        return err
    steam_id = str(_steam_id_from_session())
    mp_id_hint = str(request.args.get("mp_id", "")).strip()

    poll_error = None
    mp_poll_queued = False
    needs_mp_poll = False
    mp_payment_id = None
    already_credited = False
    resp_status = "PENDENTE"
    resp_credited = False
    resp_points = 0
    new_balance = None

    db = _SessionLocal()
    try:
        payment = db.query(PointPayment).filter(
            PointPayment.payment_id == payment_id,
            PointPayment.steam_id == steam_id,
        ).first()
        if not payment:
            return jsonify({"ok": False, "error": "Doação não encontrada"}), 404

        if mp_id_hint and not payment.mp_payment_id:
            payment.mp_payment_id = mp_id_hint
            payment.updated_at = _now()
            db.commit()

        needs_retry_credit = not payment.credited and payment.status == "APROVADO"
        needs_mp_poll = _payment_needs_mp_poll(payment)
        mp_payment_id = payment.mp_payment_id
        already_credited = bool(payment.credited)

        if needs_retry_credit:
            try:
                _finalize_pix_payment(db, payment, "approved")
                db.commit()
                db.refresh(payment)
            except Exception as exc:
                db.rollback()
                poll_error = str(exc)
                _log_error("pix_status_retry_credit", payment_id=payment_id, error=poll_error)

        resp_status = payment.status
        resp_credited = bool(payment.credited)
        resp_points = payment.points
        new_balance = _get_player_points(steam_id, db=db) if resp_credited else None
    finally:
        _release_db_session(db, force=True)

    if needs_mp_poll and not already_credited and not resp_credited:
        token = _get_mp_access_token()
        if not token:
            poll_error = "Access Token do Mercado Pago não configurado"
        elif mp_payment_id and _pix_mp_poll_allowed(payment_id):
            try:
                from payment_jobs import enqueue_mp_payment_confirm

                mp_poll_queued = enqueue_mp_payment_confirm(
                    mp_payment_id=str(mp_payment_id),
                    payment_id=payment_id,
                    source="status_poll",
                )
            except Exception as exc:
                poll_error = str(exc)
                _log_error("pix_status_enqueue", payment_id=payment_id, error=poll_error)

    return jsonify({
        "ok": True,
        "payment_id": payment_id,
        "status": resp_status,
        "credited": resp_credited,
        "points": resp_points,
        "new_balance": new_balance,
        "mp_status": None,
        "mp_poll_queued": bool(mp_poll_queued),
        "poll_error": poll_error,
    })


@app.route("/api/player/pix/<payment_id>/abandon", methods=["POST"])
@login_required
@limiter.limit("30 per hour")
def player_pix_abandon(payment_id: str):
    """Jogador fechou o modal PIX sem concluir a doação — rastreio para suporte."""
    if (err := _require_db()) is not None:
        return err
    steam_id = str(_steam_id_from_session())
    db = _SessionLocal()
    try:
        payment = db.query(PointPayment).filter(
            PointPayment.payment_id == payment_id,
            PointPayment.steam_id == steam_id,
        ).first()
        if not payment:
            return jsonify({"ok": False, "error": "Doação PIX não encontrada"}), 404
        if payment.credited or payment.status == "APROVADO":
            return jsonify({"ok": True, "ignored": True, "status": payment.status})
        if payment.status == "ABANDONADO":
            return jsonify({"ok": True, "status": payment.status})
        if payment.status not in ("PENDENTE",):
            return jsonify({"ok": True, "ignored": True, "status": payment.status})

        old_status = payment.status
        payment.status = "ABANDONADO"
        payment.updated_at = _now()
        db.commit()
        _audit_event(
            "pix_abandoned",
            severity="warn",
            actor_steam_id=steam_id,
            order_id=payment.payment_id,
            item_id=payment.package_id,
            amount=payment.points,
            status_before=old_status,
            status_after="ABANDONADO",
            message=f"Doação PIX abandonada pelo jogador — {_package_label(payment.package_id)}",
            amount_brl=payment.amount_brl,
            mp_payment_id=payment.mp_payment_id,
            package_label=_package_label(payment.package_id),
            payer_email=payment.payer_email,
        )
        return jsonify({"ok": True, "status": "ABANDONADO"})
    except Exception as exc:
        db.rollback()
        return jsonify({"ok": False, "error": str(exc)}), 500
    finally:
        _release_db_session(db)


@app.route("/api/payments/webhook", methods=["GET", "POST"])
@limiter.limit("3000 per hour; 300 per minute", override_defaults=True)
def payments_webhook():
    """Webhook Mercado Pago — ACK imediato; fetch+crédito em background.

    Segurança: o corpo da notificação NUNCA define status/valor — o pagamento é sempre
    re-lido do MP com o Access Token. Por isso assinatura inválida só bloqueia em modo
    estrito (``mp_webhook_strict_signature``); no padrão é registrada e o fluxo segue,
    evitando perder doação paga por secret/relógio errado.
    """
    body = request.get_json(force=True, silent=True) if request.method == "POST" else None
    body = body if isinstance(body, dict) else {}
    topic, mp_id = classify_mp_notification(body, request.args)
    if request.method == "GET" and not mp_id:
        # Validação de URL no painel MP.
        return jsonify({"ok": True}), 200

    sig_problem = ""
    webhook_secret = _get_mp_webhook_secret()
    if webhook_secret:
        sig_id = (request.args.get("data.id") or request.args.get("id") or mp_id or "").strip()
        try:
            verify_mp_webhook_signature(
                request.headers.get("x-signature"),
                request.headers.get("x-request-id"),
                sig_id or None,
                webhook_secret,
            )
        except WebhookSignatureError as exc:
            sig_problem = str(exc)
            log.warning("webhook MP assinatura inválida: %s (topic=%s id=%s)", exc, topic, mp_id)
    notif = {
        "topic": topic,
        "data_id": mp_id or None,
        "action": str(body.get("action") or "")[:64] or None,
        "live_mode": body.get("live_mode"),
        "signature_problem": sig_problem or None,
        "has_signature": bool(request.headers.get("x-signature")),
    }
    if sig_problem and _mp_webhook_strict_signature():
        _audit_event(
            "mp_webhook_rejected", severity="warn", source="webhook",
            message=f"Webhook MP rejeitado (assinatura): {sig_problem}", **notif,
        )
        return jsonify({"ok": False, "error": "Invalid webhook signature"}), 401
    if (err := _require_db()) is not None:
        return err
    if not mp_id:
        return jsonify({"ok": True, "ignored": True})
    if topic != "payment":
        # merchant_order etc.: o id NÃO é de pagamento — consultar /v1/payments daria 404.
        _audit_event(
            "mp_webhook_ignored", source="webhook",
            message=f"Webhook MP ignorado (tópico {topic})", **notif,
        )
        return jsonify({"ok": True, "ignored": True, "topic": topic})

    token = _get_mp_access_token()
    if not token:
        _audit_event(
            "mp_webhook_rejected", severity="error", source="webhook",
            message="Webhook MP recebido mas Access Token ausente", **notif,
        )
        return jsonify({"ok": False, "error": "Pagamentos não configurados"}), 503

    try:
        from payment_jobs import enqueue_mp_payment_confirm

        queued = enqueue_mp_payment_confirm(
            mp_payment_id=mp_id,
            source="webhook",
        )
    except Exception as exc:
        log.warning("webhook enqueue falhou mp_id=%s: %s", mp_id, exc)
        _audit_event(
            "mp_webhook_rejected", severity="error", source="webhook",
            message=f"Webhook MP: falha ao enfileirar: {str(exc)[:200]}", **notif,
        )
        return jsonify({"ok": False, "error": str(exc)}), 500

    _audit_event(
        "mp_webhook_received", source="webhook",
        message=f"Webhook MP recebido (payment {mp_id})", queued=bool(queued), **notif,
    )
    return jsonify({"ok": True, "queued": bool(queued), "mp_payment_id": mp_id})


@app.route("/api/player/summary", methods=["GET"])
@login_required
def player_summary():
    if (err := _require_db()) is not None:
        return err
    steam_id = str(_steam_id_from_session())
    db = _SessionLocal()
    try:
        # Uma query agregada em vez de 6 COUNT(*) separados (+ sessão extra de points).
        order_stats = db.execute(
            text(
                "SELECT "
                "COUNT(*) AS total_orders, "
                "SUM(CASE WHEN status = 'ENTREGUE' THEN 1 ELSE 0 END) AS delivered, "
                "SUM(CASE WHEN status = 'PENDENTE' THEN 1 ELSE 0 END) AS pending, "
                "SUM(CASE WHEN contested THEN 1 ELSE 0 END) AS contested "
                "FROM orders WHERE steam_id = :sid"
            ),
            {"sid": steam_id},
        ).fetchone()
        donation_stats = db.execute(
            text(
                "SELECT "
                "COUNT(*) AS donations_total, "
                "SUM(CASE WHEN credited THEN 1 ELSE 0 END) AS donations_credited "
                "FROM point_payments WHERE steam_id = :sid"
            ),
            {"sid": steam_id},
        ).fetchone()
        balance = _get_player_points(steam_id, db=db)
        return jsonify({
            "ok": True,
            "steam_id": steam_id,
            "points": balance if balance is not None else 0,
            "stats": {
                "total_orders": int(order_stats[0] or 0) if order_stats else 0,
                "delivered": int(order_stats[1] or 0) if order_stats else 0,
                "pending": int(order_stats[2] or 0) if order_stats else 0,
                "contested": int(order_stats[3] or 0) if order_stats else 0,
                "donations_total": int(donation_stats[0] or 0) if donation_stats else 0,
                "donations_credited": int(donation_stats[1] or 0) if donation_stats else 0,
            },
        })
    except Exception as exc:
        _log_error("player_summary", steam_id=steam_id, error=str(exc))
        err_str = str(exc)
        if "10061" in err_str or "Can't connect" in err_str or "Connection refused" in err_str:
            msg = "Banco de dados temporariamente offline. Aguarde alguns segundos e recarregue a página."
        else:
            msg = f"Erro ao consultar banco: {exc}"
        return jsonify({"ok": False, "error": msg, "db_offline": "10061" in err_str}), 503
    finally:
        _release_db_session(db)


@app.route("/api/player/myarea", methods=["GET"])
@login_required
@limiter.limit("30 per minute; 300 per hour", override_defaults=True)
def player_myarea():
    """Agregado Minha \u00c1rea \u2014 resumo + primeira p\u00e1gina do hist\u00f3rico de doa\u00e7\u00f5es (menos fan-out HTTP)."""
    if (err := _require_db()) is not None:
        return err
    steam_id = str(_steam_id_from_session())
    limit = max(1, min(100, int(request.args.get("limit", 10))))
    status_filter = str(request.args.get("status", "")).strip().upper()
    db = _SessionLocal()
    try:
        order_stats = db.execute(
            text(
                "SELECT COUNT(*) AS total_orders, "
                "SUM(CASE WHEN status = 'ENTREGUE' THEN 1 ELSE 0 END) AS delivered, "
                "SUM(CASE WHEN status = 'PENDENTE' THEN 1 ELSE 0 END) AS pending, "
                "SUM(CASE WHEN contested THEN 1 ELSE 0 END) AS contested "
                "FROM orders WHERE steam_id = :sid"
            ),
            {"sid": steam_id},
        ).fetchone()
        donation_stats = db.execute(
            text(
                "SELECT COUNT(*) AS donations_total, "
                "SUM(CASE WHEN credited THEN 1 ELSE 0 END) AS donations_credited "
                "FROM point_payments WHERE steam_id = :sid"
            ),
            {"sid": steam_id},
        ).fetchone()
        balance = _get_player_points(steam_id, db=db)
        try:
            from amber_ledger import player_amber_totals
            amber_totals = player_amber_totals(db, steam_id)
        except Exception as amber_exc:
            log.warning("myarea amber totals indisponíveis sid=%s: %s", steam_id, amber_exc)
            amber_totals = None
        summary = {
            "ok": True,
            "steam_id": steam_id,
            "points": balance if balance is not None else 0,
            "stats": {
                "total_orders": int(order_stats[0] or 0) if order_stats else 0,
                "delivered": int(order_stats[1] or 0) if order_stats else 0,
                "pending": int(order_stats[2] or 0) if order_stats else 0,
                "contested": int(order_stats[3] or 0) if order_stats else 0,
                "donations_total": int(donation_stats[0] or 0) if donation_stats else 0,
                "donations_credited": int(donation_stats[1] or 0) if donation_stats else 0,
            },
            "amber_totals": amber_totals,
        }

        hist_params: dict[str, Any] = {"sid": steam_id, "lim": limit, "off": 0}
        status_sql = ""
        if status_filter:
            status_sql = " AND status = :status"
            hist_params["status"] = status_filter
        hist_rows = db.execute(
            text(
                "SELECT order_id, steam_id, server_id, item_type, item_id, amount, status, "
                "retry_count, last_error, contested, created_at, updated_at, "
                "COUNT(*) OVER() AS _total "
                f"FROM orders WHERE steam_id = :sid{status_sql} "
                "ORDER BY created_at DESC LIMIT :lim OFFSET 0"
            ),
            hist_params,
        ).fetchall()
        don_rows = db.execute(
            text(
                "SELECT payment_id, package_id, amount_brl, points, status, credited, "
                "payment_method, created_at, updated_at, "
                "COUNT(*) OVER() AS _total "
                "FROM point_payments WHERE steam_id = :sid "
                "ORDER BY created_at DESC LIMIT :lim OFFSET 0"
            ),
            {"sid": steam_id, "lim": limit},
        ).fetchall()

        return jsonify({
            "ok": True,
            "summary": summary,
            "history": {
                "total": int(hist_rows[0]._total or 0) if hist_rows else 0,
                "items": [
                    {
                        "order_id": r.order_id,
                        "steam_id": r.steam_id,
                        "server_id": r.server_id,
                        "item_type": r.item_type,
                        "item_id": r.item_id,
                        "amount": r.amount,
                        "status": r.status,
                        "retry_count": r.retry_count,
                        "last_error": r.last_error,
                        "contested": r.contested,
                        "created_at": r.created_at.isoformat() if r.created_at else None,
                        "updated_at": r.updated_at.isoformat() if r.updated_at else None,
                    }
                    for r in hist_rows
                ],
            },
            "donations": {
                "total": int(don_rows[0]._total or 0) if don_rows else 0,
                "items": [
                    {
                        "payment_id": r.payment_id,
                        "package_id": r.package_id,
                        "package_label": _package_label(r.package_id),
                        "amount_brl": r.amount_brl,
                        "points": r.points,
                        "status": r.status,
                        "credited": r.credited,
                        "payment_method": str(getattr(r, "payment_method", "") or "pix").lower(),
                        "created_at": r.created_at.isoformat() if r.created_at else None,
                        "credited_at": r.updated_at.isoformat() if r.credited and r.updated_at else None,
                    }
                    for r in don_rows
                ],
            },
        })
    except Exception as exc:
        _log_error("player_myarea", steam_id=steam_id, error=str(exc))
        return jsonify({"ok": False, "error": str(exc)}), 500
    finally:
        _release_db_session(db)


@app.route("/api/player/structure-limits", methods=["GET"])
@login_required
@limiter.limit("30 per minute; 300 per hour", override_defaults=True)
def player_structure_limits():
    """Read-only Structure Limits view, strictly scoped to the authenticated player.

    The game plugin has not yet connected its outbox to this database. Missing
    tables therefore produce an explicit integration state instead of creating
    schema or returning fabricated/partial counts.
    """
    if (err := _require_db()) is not None:
        return err

    steam_id = str(_steam_id_from_session() or "").strip()
    if not steam_id:
        return jsonify({"ok": False, "error": "SteamID da sessão ausente."}), 401

    db = _SessionLocal()
    try:
        # Probe all required tables in one read-only statement. Do not run DDL
        # during a web request; deployment/migration remains an explicit step.
        db.execute(text(
            "SELECT 1 FROM structure_limits_instances i "
            "LEFT JOIN structure_limits_owners o ON o.instance_key = i.instance_key "
            "LEFT JOIN structure_limits_blueprints b ON b.instance_key = i.instance_key "
            "LEFT JOIN structure_limits_counters c ON c.instance_key = i.instance_key "
            "LEFT JOIN structure_limits_licenses l ON l.steam_id = :sid LIMIT 1"
        ), {"sid": steam_id}).fetchone()

        license_row = db.execute(text(
            "SELECT valid_until, source FROM structure_limits_licenses "
            "WHERE steam_id = :sid LIMIT 1"
        ), {"sid": steam_id}).fetchone()
        license_active = False
        license_until = None
        license_source = None
        if license_row:
            expiry = license_row[0]
            license_until = expiry.isoformat() if hasattr(expiry, "isoformat") else str(expiry)
            license_source = str(license_row[1] or "")
            license_active = bool(db.execute(text(
                "SELECT CASE WHEN :expiry > CURRENT_TIMESTAMP THEN 1 ELSE 0 END"
            ), {"expiry": expiry}).scalar())

        instances = db.execute(text(
            "SELECT instance_key, map_id, map_name, global_primary, extra_percentage, "
            "config_version, inventory_state, inventory_validated_at "
            "FROM structure_limits_instances ORDER BY map_name, map_id, canonical_instance_path"
        )).fetchall()
        maps = []
        for instance in instances:
            instance_key = instance[0]
            inventory_state = str(instance[6] or "unvalidated")
            valid = inventory_state == "validated"
            global_primary = int(instance[3] or 0)
            percentage = int(instance[4] or 0)
            global_extra = (global_primary * percentage + 99) // 100

            owner = db.execute(text(
                "SELECT owner_key, global_count FROM structure_limits_owners "
                "WHERE instance_key = :ikey AND owner_key = :owner_key "
                "AND owner_type = 'solo' AND steam_id = :sid LIMIT 1"
            ), {"ikey": instance_key, "owner_key": "solo:" + steam_id, "sid": steam_id}).fetchone()
            global_used = int(owner[1] or 0) if owner and valid else None

            specific_rows = db.execute(text(
                "SELECT b.blueprint, b.leg, COALESCE(c.structure_count, 0) "
                "FROM structure_limits_blueprints b "
                "LEFT JOIN structure_limits_counters c ON c.instance_key = b.instance_key "
                "AND c.owner_key = :owner_key AND c.blueprint = b.blueprint "
                "WHERE b.instance_key = :ikey AND b.enabled = 1 ORDER BY b.blueprint"
            ), {"ikey": instance_key, "owner_key": "solo:" + steam_id}).fetchall()
            specific = []
            for row in specific_rows:
                leg = int(row[1] or 0)
                used = int(row[2] or 0) if valid and owner else None
                extra = (leg * percentage + 99) // 100
                specific.append({
                    "blueprint": str(row[0]), "used": used, "leg": leg,
                    "lee": extra,
                    "remaining_primary": max(0, leg - used) if used is not None else None,
                })

            maps.append({
                "map_id": str(instance[1]), "map_name": str(instance[2]),
                "global_primary": global_primary,
                "lpe": global_extra,
                "global_max": global_primary + global_extra,
                "global_used": global_used,
                "global_remaining_primary": max(0, global_primary - global_used) if global_used is not None else None,
                "extra_percentage": percentage,
                "inventory_state": inventory_state,
                "inventory_validated_at": instance[7].isoformat() if hasattr(instance[7], "isoformat") else (str(instance[7]) if instance[7] else None),
                "config_version": int(instance[5] or 0),
                "specific": specific,
                "scope": "solo" if owner else "unavailable",
            })

        events = []
        # Only solo-owner history is safe to expose until current tribe membership
        # can be verified against a non-stale, instance-linked source.
        event_rows = db.execute(text(
            "SELECT e.occurred_at, e.event_type, e.blueprint, e.global_before, "
            "e.global_after, e.specific_before, e.specific_after, e.steam_id "
            "FROM structure_limits_events e "
            "JOIN structure_limits_owners o ON o.instance_key = e.instance_key "
            "AND o.owner_key = e.owner_key "
            "WHERE o.owner_type = 'solo' AND o.steam_id = :sid "
            "AND e.occurred_at >= CURRENT_TIMESTAMP - INTERVAL 30 DAY "
            "ORDER BY e.occurred_at DESC LIMIT 100"
        ), {"sid": steam_id}).fetchall()
        for row in event_rows:
            events.append({
                "occurred_at": row[0].isoformat() if hasattr(row[0], "isoformat") else str(row[0]),
                "event_type": str(row[1]), "blueprint": str(row[2] or ""),
                "global_before": row[3], "global_after": row[4],
                "specific_before": row[5], "specific_after": row[6],
                "actor_is_player": str(row[7] or "") == steam_id,
            })

        return jsonify({
            "ok": True,
            "integration": "ready",
            "steam_id": steam_id,
            "license": {"active": license_active, "valid_until": license_until, "source": license_source},
            "maps": maps,
            "events": events,
            "limitations": {
                "tribe_counts": "hidden_until_current_membership_is_authoritatively_verified",
                "solo_counts_only": True,
            },
        })
    except Exception as exc:
        db.rollback()
        err_text = str(exc).lower()
        if any(marker in err_text for marker in ("doesn't exist", "does not exist", "no such table", "unknown table")):
            return jsonify({
                "ok": True, "integration": "pending",
                "message": "A integração de dados dos servidores ainda não foi ativada. Nenhuma contagem foi inventada.",
                "license": None, "maps": [], "events": [],
            })
        _log_error("player_structure_limits", steam_id=steam_id, error=str(exc))
        return jsonify({"ok": False, "error": "Não foi possível carregar os limites agora."}), 503
    finally:
        _release_db_session(db)


@app.route("/api/player/history", methods=["GET"])
@login_required
def player_history():
    if (err := _require_db()) is not None:
        return err
    steam_id = str(_steam_id_from_session())
    limit = max(1, min(100, int(request.args.get("limit", 10))))
    offset = max(0, int(request.args.get("offset", 0)))
    status_filter = str(request.args.get("status", "")).strip().upper()
    db = _SessionLocal()
    try:
        params: dict[str, Any] = {
            "sid": steam_id,
            "lim": limit,
            "off": offset,
        }
        status_sql = ""
        if status_filter:
            status_sql = " AND status = :status"
            params["status"] = status_filter
        rows = db.execute(
            text(
                "SELECT order_id, steam_id, server_id, item_type, item_id, amount, status, "
                "retry_count, last_error, contested, created_at, updated_at, "
                "COUNT(*) OVER() AS _total "
                f"FROM orders WHERE steam_id = :sid{status_sql} "
                "ORDER BY created_at DESC LIMIT :lim OFFSET :off"
            ),
            params,
        ).fetchall()
        total = int(rows[0]._total or 0) if rows else 0
        return jsonify(
            {
                "ok": True,
                "total": total,
                "items": [
                    {
                        "order_id": r.order_id,
                        "steam_id": r.steam_id,
                        "server_id": r.server_id,
                        "item_type": r.item_type,
                        "item_id": r.item_id,
                        "amount": r.amount,
                        "status": r.status,
                        "retry_count": r.retry_count,
                        "last_error": r.last_error,
                        "contested": r.contested,
                        "created_at": _dt_iso(r.created_at),
                        "updated_at": _dt_iso(r.updated_at),
                    }
                    for r in rows
                ],
            }
        )
    except Exception as exc:
        _log_error("player_history", steam_id=steam_id, error=str(exc))
        return jsonify({"ok": False, "error": f"Erro ao consultar histórico: {exc}"}), 500
    finally:
        _release_db_session(db)


@app.route("/api/player/donations", methods=["GET"])
@login_required
def player_donations():
    """Histórico de Dpações do jogador (PIX ou cartão — recompensa em pontos)."""
    if (err := _require_db()) is not None:
        return err
    steam_id = str(_steam_id_from_session())
    limit = max(1, min(100, int(request.args.get("limit", 10))))
    offset = max(0, int(request.args.get("offset", 0)))
    db = _SessionLocal()
    try:
        rows = db.execute(
            text(
                "SELECT payment_id, package_id, amount_brl, points, status, credited, "
                "payment_method, created_at, updated_at, "
                "COUNT(*) OVER() AS _total "
                "FROM point_payments WHERE steam_id = :sid "
                "ORDER BY created_at DESC LIMIT :lim OFFSET :off"
            ),
            {"sid": steam_id, "lim": limit, "off": offset},
        ).fetchall()
        total = int(rows[0]._total or 0) if rows else 0
        return jsonify({
            "ok": True,
            "total": total,
            "items": [
                {
                    "payment_id": r.payment_id,
                    "package_id": r.package_id,
                    "package_label": _package_label(r.package_id),
                    "amount_brl": r.amount_brl,
                    "points": r.points,
                    "status": r.status,
                    "credited": r.credited,
                    "payment_method": str(getattr(r, "payment_method", "") or "pix").lower(),
                    "created_at": _dt_iso(r.created_at),
                    "credited_at": _dt_iso(r.updated_at) if r.credited else None,
                }
                for r in rows
            ],
        })
    except Exception as exc:
        _log_error("player_donations", steam_id=steam_id, error=str(exc))
        return jsonify({"ok": False, "error": f"Erro ao consultar Dpações: {exc}"}), 500
    finally:
        _release_db_session(db)


@app.route("/api/player/orders/<order_id>", methods=["GET"])
@login_required
def player_order_detail(order_id: str):
    if (err := _require_db()) is not None:
        return err
    steam_id = str(_steam_id_from_session())
    db = _SessionLocal()
    try:
        order = db.query(Order).filter(Order.order_id == order_id, Order.steam_id == steam_id).first()
        if not order:
            return jsonify({"ok": False, "error": "Pedido não encontrado"}), 404

        attempts = (
            db.query(OrderAttempt)
            .filter(OrderAttempt.order_id == order_id)
            .order_by(OrderAttempt.attempted_at.desc())
            .limit(20)
            .all()
        )
        disputes = (
            db.query(Dispute)
            .filter(Dispute.order_id == order_id)
            .order_by(Dispute.created_at.desc())
            .all()
        )
        return jsonify(
            {
                "ok": True,
                "order": {
                    "order_id": order.order_id,
                    "server_id": order.server_id,
                    "item_type": order.item_type,
                    "item_id": order.item_id,
                    "amount": order.amount,
                    "status": order.status,
                    "retry_count": order.retry_count,
                    "contested": order.contested,
                    "last_error": order.last_error,
                    "original_order_id": order.original_order_id,
                    "created_at": order.created_at.isoformat() if order.created_at else None,
                    "updated_at": order.updated_at.isoformat() if order.updated_at else None,
                },
                "attempts": [
                    {
                        "attempted_at": a.attempted_at.isoformat() if a.attempted_at else None,
                        "success": a.success,
                        "command": a.command,
                        "response": a.response,
                        "error": a.error,
                    }
                    for a in attempts
                ],
                "disputes": [
                    {
                        "reason": d.reason,
                        "status": d.status,
                        "created_at": d.created_at.isoformat() if d.created_at else None,
                    }
                    for d in disputes
                ],
            }
        )
    except Exception as exc:
        _log_error("player_order_detail", order_id=order_id, error=str(exc))
        return jsonify({"ok": False, "error": f"Erro ao carregar pedido: {exc}"}), 500
    finally:
        _release_db_session(db)


@app.route("/api/player/orders/<order_id>/contest", methods=["POST"])
@login_required
def player_contest(order_id: str):
    """Contesta pedido: motivo obrigatório + abre ticket vinculado (caminho para reembolso 100%)."""
    if (err := _require_db()) is not None:
        return err
    steam_id = str(_steam_id_from_session())
    if (dn_err := _guard_player_commerce(steam_id)) is not None:
        return dn_err
    body = request.get_json(force=True)
    reason = str(body.get("reason", "")).strip()
    if not reason:
        return jsonify({
            "ok": False,
            "error": "Motivo é obrigatório — explique o problema no ticket de contestação",
            "code": "reason_required",
        }), 400
    if len(reason) < _CONTEST_REASON_MIN_LEN:
        return jsonify({
            "ok": False,
            "error": (
                f"Explique o motivo com pelo menos {_CONTEST_REASON_MIN_LEN} caracteres. "
                "A contestação abre um ticket de suporte obrigatório."
            ),
            "code": "reason_too_short",
            "min_length": _CONTEST_REASON_MIN_LEN,
        }), 400

    db = _SessionLocal()
    try:
        order = db.query(Order).filter(Order.order_id == order_id, Order.steam_id == steam_id).first()
        if not order:
            return jsonify({"ok": False, "error": "Pedido não encontrado"}), 404
        if _is_order_season_pass(order):
            return _season_pass_cancel_blocked_response()

        status_before = order.status
        order.contested = True
        order.status = "CONTESTADO"
        order.updated_at = _now()
        db.add(Dispute(
            order_id=order.order_id,
            steam_id=steam_id,
            reason=reason,
            status="ABERTO",
            created_at=_now(),
        ))

        from ticket_service import create_ticket

        player_name = _resolve_player_display_name(steam_id) or steam_id
        short = order_id[:8]
        ticket_result = create_ticket(
            db,
            steam_id=steam_id,
            player_name=str(player_name),
            subject=f"Contestação do pedido {short}…",
            body=reason,
            category="resgate",
            priority="urgente",
            order_id=order_id,
        )
        if not ticket_result.get("ok"):
            db.rollback()
            return jsonify({
                "ok": False,
                "error": ticket_result.get("error") or "Falha ao abrir ticket de contestação",
                "code": "ticket_required",
            }), 400

        # create_ticket já fez commit (pedido contestado + ticket)
        final_status = "CONTESTADO"
        ticket_id = (ticket_result.get("ticket") or {}).get("id")
        _audit_event(
            "order_contested",
            actor_type="player",
            actor_steam_id=steam_id,
            target_steam_id=steam_id,
            order_id=order_id,
            item_type=order.item_type,
            item_id=order.item_id,
            status_before=status_before,
            status_after="CONTESTADO",
            message=f"Jogador contestou pedido {short}… (ticket #{ticket_id})",
            reason=reason,
            ticket_id=ticket_id,
        )
        return jsonify({
            "ok": True,
            "status": final_status,
            "ticket_id": ticket_id,
            "message": (
                "Contestação registrada. Foi aberto um ticket de suporte — "
                "acompanhe em Tickets. Reembolso integral só após análise da equipe."
            ),
        })
    except Exception as exc:
        db.rollback()
        _log_error("player_contest", order_id=order_id, steam_id=steam_id, error=str(exc))
        return jsonify({"ok": False, "error": f"Erro ao contestar pedido: {exc}"}), 500
    finally:
        _release_db_session(db)


@app.route("/api/player/orders/<order_id>/rebuy", methods=["POST"])
@login_required
def player_rebuy(order_id: str):
    """Desativado — reemissão apenas por admin."""
    return jsonify({
        "ok": False,
        "error": "Reemissão disponível apenas para administradores. Use Contestações (⚠️) ou contate um admin.",
    }), 403


# Ã¢â€â‚¬Ã¢â€â‚¬ Admin order routes Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬

_ADMIN_TERMINAL_STATUSES = frozenset({"CANCELADO", "REEMBOLSADO"})

# Desistência do jogador: licenças irrevogáveis; demais itens só após 24h.
# Pedidos PENDENTE (não licença) sem resgate ≥48h → cancelamento + reembolso automático (80%).
# Retenção 20% — destino ARKBANK quando o ledger existir (docs/ARKBANK_SPEC.md §6.1).
# Reembolso integral (100%) do catálogo: apenas via contestação + ticket + decisão admin.
_ORDER_CANCEL_COOLDOWN_HOURS = 24
_ORDER_AUTO_EXPIRE_HOURS = 48
_ORDER_DESIST_REFUND_FACTOR = 0.80
_CONTEST_REASON_MIN_LEN = 20


def _datetime_as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _is_order_license(order: Order) -> bool:
    """True para Type license / licenca_* / entrada de catálogo de licença."""
    item_id = str(order.item_id or "").strip()
    item_type = str(order.item_type or "shop")
    key = item_id.lower()
    if key.startswith("licenca_"):
        return True
    entry = _catalog_entry("kit" if item_type == "kit" else "shop", item_id)
    if isinstance(entry, dict) and entry and _is_catalog_license_item(entry, item_id):
        return True
    return False


def _season_pass_idem_from_original(original_order_id: str | None) -> str:
    """Extrai chave idempotente SeasonLand de original_order_id (com ou sem skip kit)."""
    raw = str(original_order_id or "").strip()
    if raw.startswith("__admin_skip_kit_limit__|"):
        raw = raw.split("|", 1)[1].strip()
    return raw


def _season_pass_original_order_clause():
    """Filtro SQLAlchemy: pedidos SeasonLand (sp:… ou skip-kit|sp:…)."""
    return or_(
        Order.original_order_id.like("sp:%"),
        Order.original_order_id.like("__admin_skip_kit_limit__|sp:%"),
    )


def _exclude_season_pass_orders_clause():
    """Exclui SeasonLand sem dropar pedidos com original_order_id NULL.

    Em SQL, ``NOT (NULL LIKE …)`` é NULL — por isso o ``IS NULL`` explícito.
    """
    return or_(
        Order.original_order_id.is_(None),
        and_(
            ~Order.original_order_id.like("sp:%"),
            ~Order.original_order_id.like("__admin_skip_kit_limit__|sp:%"),
        ),
    )


def _is_order_season_pass(order: Order) -> bool:
    """True para pedidos enfileirados por claim SeasonLand (recompensa, não compra).

    Marcador: original_order_id `sp:{season}:{track}:{level}:…` (kits usam
    prefixo `__admin_skip_kit_limit__|sp:…`).
    """
    return _season_pass_idem_from_original(
        getattr(order, "original_order_id", None)
    ).startswith("sp:")


def _format_duration_short(delta: timedelta) -> str:
    secs = max(0, int(delta.total_seconds()))
    hours, rem = divmod(secs, 3600)
    minutes = rem // 60
    if hours > 0:
        return f"{hours}h{minutes:02d}m" if minutes else f"{hours}h"
    if minutes > 0:
        return f"{minutes} min"
    return "menos de 1 min"


def _order_cancel_policy(order: Order, *, now: datetime | None = None) -> dict[str, Any]:
    """Regras de desistência/cancelamento para UI e API do jogador."""
    now_utc = _datetime_as_utc(now) or _now()
    created = _datetime_as_utc(order.created_at) or now_utc
    age = now_utc - created
    is_license = _is_order_license(order)
    is_season_pass = _is_order_season_pass(order)
    cooldown = timedelta(hours=_ORDER_CANCEL_COOLDOWN_HOURS)
    cancel_available_at = created + cooldown
    irrevocable = is_license or is_season_pass

    can_cancel = False
    reason_code: str | None = None
    reason: str | None = None

    if str(order.status or "") != "PENDENTE":
        reason_code = "not_pending"
        reason = (
            "Só é possível desistir de resgates ainda pendentes "
            "(aguardando entrada no servidor)"
        )
    elif is_license:
        reason_code = "license_irrevocable"
        reason = (
            "Licenças não podem ser canceladas nem reembolsadas — "
            "a activação é irrevogável."
        )
    elif is_season_pass:
        reason_code = "season_pass_irrevocable"
        reason = (
            "Recompensas do SeasonLand não podem ser canceladas nem "
            "reembolsadas em Ambar."
        )
    elif age < cooldown:
        reason_code = "cooldown_24h"
        remaining = cooldown - age
        reason = (
            f"Só é possível desistir após {_ORDER_CANCEL_COOLDOWN_HOURS}h da compra. "
            f"Aguarde mais {_format_duration_short(remaining)}."
        )
    else:
        can_cancel = True

    return {
        "is_license": is_license,
        "is_season_pass": is_season_pass,
        "can_cancel": can_cancel,
        "cancel_blocked_code": reason_code,
        "cancel_blocked_reason": reason,
        "cancel_available_at": cancel_available_at.isoformat() if not irrevocable else None,
        "cancel_cooldown_hours": _ORDER_CANCEL_COOLDOWN_HOURS,
        "auto_cancel_hours": _ORDER_AUTO_EXPIRE_HOURS,
        "desist_refund_factor": _ORDER_DESIST_REFUND_FACTOR,
        "order_age_seconds": max(0, int(age.total_seconds())),
    }


def _license_cancel_blocked_response():
    return jsonify({
        "ok": False,
        "error": (
            "Licenças não podem ser canceladas nem reembolsadas — "
            "a activação é irrevogável."
        ),
        "code": "license_irrevocable",
    }), 403


def _season_pass_cancel_blocked_response():
    return jsonify({
        "ok": False,
        "error": (
            "Recompensas do SeasonLand não podem ser canceladas nem "
            "reembolsadas em Ambar."
        ),
        "code": "season_pass_irrevocable",
    }), 403


def expire_stale_pending_orders(db: Any, *, batch_size: int = 50) -> dict[str, Any]:
    """Cancela + reembolsa pedidos PENDENTE (não licença) com idade ≥ 48h. Idempotente."""
    now = _now()
    cutoff = now - timedelta(hours=_ORDER_AUTO_EXPIRE_HOURS)
    candidates = (
        db.query(Order)
        .filter(Order.status == "PENDENTE", Order.created_at <= cutoff)
        .order_by(Order.created_at.asc())
        .limit(max(1, min(200, int(batch_size))))
        .all()
    )

    cancelled: list[dict[str, Any]] = []
    skipped_license = 0
    skipped_season_pass = 0

    for order in candidates:
        if _is_order_license(order):
            skipped_license += 1
            continue
        if _is_order_season_pass(order):
            skipped_season_pass += 1
            continue
        locked = (
            db.query(Order)
            .filter(Order.order_id == order.order_id, Order.status == "PENDENTE")
            .with_for_update()
            .first()
        )
        if not locked:
            continue
        if _is_order_license(locked):
            skipped_license += 1
            continue
        if _is_order_season_pass(locked):
            skipped_season_pass += 1
            continue
        created = _datetime_as_utc(locked.created_at)
        if created is not None and created > cutoff:
            continue

        steam_id = str(locked.steam_id)
        order_id = str(locked.order_id)
        item_type = str(locked.item_type or "shop")
        item_id = str(locked.item_id or "")
        refund = max(0, _order_desist_refund_amount(locked, db))
        paid_amount = max(0, _order_refund_amount(locked, db))
        try:
            new_balance = _credit_order_refund_tx(db, steam_id, refund)
            locked.status = "CANCELADO"
            locked.updated_at = now
            _revoke_entitlement_for_order(steam_id, order_id, db=db)
            db.commit()
        except Exception:
            db.rollback()
            raise

        if refund > 0:
            try:
                from amber_ledger import record_shop_refund

                record_shop_refund(
                    db,
                    order_id=order_id,
                    steam_id=steam_id,
                    refund=refund,
                    event_type="order_auto_cancelled",
                    commit=True,
                )
            except Exception as amber_exc:
                log.warning("Ambarômetro order_auto_cancel hook: %s", amber_exc)
            try:
                from arkbank_service import debit_catalog_refund_clawback

                debit_catalog_refund_clawback(
                    db,
                    order_id=order_id,
                    steam_id=steam_id,
                    refunded=refund,
                    event="auto_cancel",
                    commit=True,
                )
            except Exception as ark_exc:
                log.warning("ARKBANK catalog_refund auto_cancel hook: %s", ark_exc)

        _audit_event(
            "order_auto_cancelled",
            actor_type="system",
            target_steam_id=steam_id,
            order_id=order_id,
            item_type=item_type,
            item_id=item_id,
            status_before="PENDENTE",
            status_after="CANCELADO",
            message=(
                f"Auto-cancelamento após {_ORDER_AUTO_EXPIRE_HOURS}h sem resgate — "
                f"reembolso de {refund} Ambar (80% de {paid_amount}; retenção 20%)"
                if refund > 0
                else f"Auto-cancelamento após {_ORDER_AUTO_EXPIRE_HOURS}h sem resgate"
            ),
            price=refund,
            points_after=new_balance,
            auto_expire_hours=_ORDER_AUTO_EXPIRE_HOURS,
            paid_amount=paid_amount,
            refund_factor=_ORDER_DESIST_REFUND_FACTOR,
        )
        cancelled.append({
            "order_id": order_id,
            "steam_id": steam_id,
            "item_id": item_id,
            "refunded": refund,
            "paid_amount": paid_amount,
        })
        _log(
            "order_auto_cancelled",
            order_id=order_id,
            steam_id=steam_id,
            item_id=item_id,
            refunded=refund,
        )

    return {
        "processed": len(cancelled),
        "skipped_license": skipped_license,
        "skipped_season_pass": skipped_season_pass,
        "cancelled": cancelled,
    }


def _order_refund_amount(order: Order, db: Any | None = None) -> int:
    """Valor pago em Ambar (points_spent → catálogo → auditoria). Usado em reembolso admin 100%."""
    # SeasonLand: recompensa gratuita — nunca usar preço de catálogo como «pago».
    if _is_order_season_pass(order):
        return 0
    refund = int(order.points_spent or 0)
    if refund > 0:
        return refund
    item_type = str(order.item_type or "shop")
    entry = _catalog_entry(
        "kit" if item_type == "kit" else "shop",
        str(order.item_id or ""),
    )
    refund = _catalog_price(entry, int(order.amount or 1))
    if refund > 0:
        return refund
    if db is None:
        return 0
    rows = (
        db.query(AuditEvent)
        .filter(
            AuditEvent.order_id == order.order_id,
            AuditEvent.event_type.in_(("purchase_created", "purchase")),
        )
        .order_by(AuditEvent.created_at.desc())
        .limit(5)
        .all()
    )
    for row in rows:
        try:
            payload = json.loads(row.payload_json or "{}")
        except (TypeError, ValueError, json.JSONDecodeError):
            payload = {}
        price = int(payload.get("price") or 0)
        if price > 0:
            return price
    return 0


def _order_desist_refund_amount(order: Order, db: Any | None = None) -> int:
    """Reembolso de desistência/auto-cancel do catálogo: 80% do valor pago (retenção 20%)."""
    paid = max(0, _order_refund_amount(order, db))
    return int(round(paid * _ORDER_DESIST_REFUND_FACTOR))


def _credit_order_refund_tx(db: Any, steam_id: str, refund: int) -> int:
    """Credita reembolso e confirma que o saldo subiu na mesma transação."""
    if refund <= 0:
        return _player_points_tx(db, steam_id)
    before = _player_points_tx(db, steam_id)
    after = _add_player_points_tx(db, steam_id, refund)
    if after < before + refund:
        raise RuntimeError(
            f"Reembolso não creditado (saldo {before} → {after}, esperado +{refund})"
        )
    return after


def _close_order_disputes(db: Any, order_id: str) -> int:
    """Encerra disputas abertas do pedido."""
    rows = (
        db.query(Dispute)
        .filter(Dispute.order_id == order_id, Dispute.status == "ABERTO")
        .all()
    )
    for row in rows:
        row.status = "ENCERRADO"
    return len(rows)


def _build_admin_order_details(db: Any, order: Order) -> dict[str, Any]:
    order_id = order.order_id
    events = (
        db.query(AuditEvent)
        .filter(AuditEvent.order_id == order_id)
        .order_by(AuditEvent.created_at.asc())
        .all()
    )
    attempts = (
        db.query(OrderAttempt)
        .filter(OrderAttempt.order_id == order_id)
        .order_by(OrderAttempt.attempted_at.asc())
        .all()
    )
    disputes = db.query(Dispute).filter(Dispute.order_id == order_id).all()
    reissues = db.query(AdminReissue).filter(
        (AdminReissue.original_order_id == order_id) | (AdminReissue.new_order_id == order_id)
    ).all()
    return {
        "order": {
            "order_id": order.order_id,
            "steam_id": order.steam_id,
            "server_id": order.server_id,
            "item_type": order.item_type,
            "item_id": order.item_id,
            "amount": order.amount,
            "points_spent": int(order.points_spent or 0),
            "status": order.status,
            "contested": bool(order.contested),
            "retry_count": order.retry_count,
            "last_error": order.last_error,
            "original_order_id": order.original_order_id,
            "created_at": order.created_at.isoformat() if order.created_at else None,
            "updated_at": order.updated_at.isoformat() if order.updated_at else None,
        },
        "audit_events": [_audit_row_dict(e) for e in events],
        "attempts": [
            {
                "attempted_at": a.attempted_at.isoformat() if a.attempted_at else None,
                "success": a.success,
                "command": a.command,
                "response": a.response,
                "error": a.error,
            }
            for a in attempts
        ],
        "disputes": [
            {
                "reason": d.reason,
                "status": d.status,
                "created_at": d.created_at.isoformat() if d.created_at else None,
            }
            for d in disputes
        ],
        "reissues": [
            {
                "admin_steam_id": r.admin_steam_id,
                "player_steam_id": r.player_steam_id,
                "original_order_id": r.original_order_id,
                "new_order_id": r.new_order_id,
                "reason": r.reason,
                "force_reset": r.force_reset,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in reissues
        ],
    }


@app.route("/api/admin/orders/retry", methods=["POST"])
@admin_required
def admin_retry_pending():
    if (err := _require_db()) is not None:
        return err
    body = request.get_json(force=True, silent=True) or {}
    limit = max(1, min(100, int(body.get("limit", 20))))

    db = _SessionLocal()
    try:
        pending = (
            db.query(Order)
            .filter(Order.status == "PENDENTE")
            .order_by(Order.created_at.asc())
            .limit(limit)
            .all()
        )
        order_ids = [o.order_id for o in pending]
    except Exception as exc:
        _log_error("admin_retry_pending", error=str(exc))
        return jsonify({"ok": False, "error": f"Erro ao buscar pedidos pendentes: {exc}"}), 500
    finally:
        _release_db_session(db)

    _log("admin_retry", count=len(order_ids), admin=_steam_id_from_session())
    processed: list[dict[str, Any]] = []
    if order_ids:
        max_workers = min(4, len(order_ids))
        with ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="admin-retry") as pool:
            futs = [pool.submit(_process_order_delivery, oid) for oid in order_ids]
            for fut in as_completed(futs):
                try:
                    processed.append(fut.result())
                except Exception as exc:
                    processed.append({"ok": False, "error": str(exc)})
    return jsonify({"ok": True, "count": len(processed), "items": processed})


@app.route("/api/admin/orders", methods=["GET"])
@admin_required
def admin_list_orders():
    """Lista admin paginada — 1 página só (LIMIT), sem COUNT(*) no hot path.

    Causa raiz do «Carregando…» longo: ``query.count()`` + exclusão SeasonLand
    (``NOT LIKE 'sp:%'``) forçava full scan de *toda* a tabela ``orders`` (incl.
    milhares de claims SP) antes de devolver 25–50 linhas. O frontend já pedia
    ``limit``/``offset``, mas o COUNT tornava a 1.ª página O(N).

    Agora: ``load_only`` (sem ``payload_json``), ``LIMIT+1`` → ``has_more``,
    ``total`` só com ``include_total=1`` (ou SteamID completo, barato via índice);
    default ``limit=10``.
    """
    if (err := _require_db()) is not None:
        return err
    status = str(request.args.get("status", "")).strip().upper()
    q_text = str(request.args.get("q", "")).strip()
    sort = str(request.args.get("sort", "created_at")).strip().lower()
    order_dir = str(request.args.get("order", "desc")).strip().lower()
    date_from = str(request.args.get("date_from", "")).strip()
    date_to = str(request.args.get("date_to", "")).strip()
    # SeasonLand fica fora de Pedidos por omissão — ver /api/admin/season-pass/orders.
    include_sp = str(request.args.get("include_season_pass", "0")).strip().lower() in (
        "1", "true", "yes", "on",
    )
    season_only = str(request.args.get("season_pass_only", "0")).strip().lower() in (
        "1", "true", "yes", "on",
    )
    include_total_arg = str(request.args.get("include_total", "")).strip().lower()
    limit = max(1, min(100, int(request.args.get("limit", 10))))
    offset = max(0, int(request.args.get("offset", 0)))
    # SteamID completo → COUNT barato (ix steam_id); senão COUNT é opt-in.
    q_is_full_steam = bool(q_text.isdigit() and len(q_text) >= 17)
    if include_total_arg in ("1", "true", "yes", "on"):
        want_total = True
    elif include_total_arg in ("0", "false", "no", "off"):
        want_total = False
    else:
        want_total = q_is_full_steam
    db = _SessionLocal()
    try:
        query = db.query(Order).options(
            load_only(
                Order.order_id,
                Order.steam_id,
                Order.server_id,
                Order.item_type,
                Order.item_id,
                Order.amount,
                Order.points_spent,
                Order.status,
                Order.contested,
                Order.retry_count,
                Order.last_error,
                Order.original_order_id,
                Order.created_at,
                Order.updated_at,
            )
        )
        sp_clause = _season_pass_original_order_clause()
        if season_only:
            query = query.filter(sp_clause)
        elif not include_sp:
            query = query.filter(_exclude_season_pass_orders_clause())
        if status:
            query = query.filter(Order.status == status)
        if q_text:
            if q_text.isdigit() and len(q_text) >= 10:
                query = query.filter(Order.steam_id.like(f"{q_text}%"))
            elif len(q_text) >= 8:
                query = query.filter(
                    (Order.order_id.like(f"%{q_text}%")) | (Order.steam_id.like(f"{q_text}%"))
                )
            else:
                query = query.filter(Order.steam_id.like(f"{q_text}%"))
        if date_from:
            try:
                dt_from = datetime.fromisoformat(date_from.replace("Z", "+00:00"))
                if dt_from.tzinfo is not None:
                    dt_from = dt_from.replace(tzinfo=None)
                query = query.filter(Order.created_at >= dt_from)
            except ValueError:
                pass
        if date_to:
            try:
                dt_to = datetime.fromisoformat(date_to.replace("Z", "+00:00"))
                if dt_to.tzinfo is not None:
                    dt_to = dt_to.replace(tzinfo=None)
                if len(date_to) <= 10:
                    dt_to = dt_to.replace(hour=23, minute=59, second=59, microsecond=999999)
                query = query.filter(Order.created_at <= dt_to)
            except ValueError:
                pass
        sort_col = Order.created_at if sort == "created_at" else Order.created_at
        order_by = sort_col.asc() if order_dir == "asc" else sort_col.desc()
        # LIMIT+1 → has_more sem COUNT(*) (MySQL pode parar cedo no índice created_at).
        rows = query.order_by(order_by).offset(offset).limit(limit + 1).all()
        has_more = len(rows) > limit
        page_rows = rows[:limit]
        total: int | None = None
        if want_total:
            # ``query`` sem order/limit (cada .order_by/.limit devolve Query nova).
            total = int(query.count())
        return jsonify(
            {
                "ok": True,
                "total": total,
                "has_more": has_more,
                "limit": limit,
                "offset": offset,
                "include_season_pass": bool(include_sp or season_only),
                "season_pass_only": bool(season_only),
                "items": [
                    {
                        "order_id": o.order_id,
                        "steam_id": o.steam_id,
                        "server_id": o.server_id,
                        "item_type": o.item_type,
                        "item_id": o.item_id,
                        "amount": o.amount,
                        "status": o.status,
                        "points_spent": int(o.points_spent or 0),
                        "contested": bool(o.contested),
                        "retry_count": o.retry_count,
                        "last_error": o.last_error,
                        "original_order_id": o.original_order_id,
                        "is_license": _is_order_license(o),
                        "is_season_pass": _is_order_season_pass(o),
                        "created_at": o.created_at.isoformat() if o.created_at else None,
                        "updated_at": o.updated_at.isoformat() if o.updated_at else None,
                    }
                    for o in page_rows
                ],
            }
        )
    except Exception as exc:
        _log_error("admin_list_orders", error=str(exc))
        return jsonify({"ok": False, "error": f"Erro ao listar pedidos: {exc}"}), 500
    finally:
        _release_db_session(db)


@app.route("/api/admin/orders/<order_id>/refund", methods=["POST"])
@admin_required
def admin_refund_order(order_id: str):
    """Reembolsa Ambar ao jogador quando o resgate não foi entregue (ou contestado)."""
    if (err := _require_db()) is not None:
        return err
    admin_id = str(_steam_id_from_session())
    body = request.get_json(force=True, silent=True) or {}
    reason = str(body.get("reason", "")).strip() or None

    db = _SessionLocal()
    try:
        order = (
            db.query(Order)
            .filter(Order.order_id == order_id)
            .with_for_update()
            .first()
        )
        if not order:
            return jsonify({"ok": False, "error": "Pedido não encontrado"}), 404
        if _is_order_license(order):
            return _license_cancel_blocked_response()
        if _is_order_season_pass(order):
            return _season_pass_cancel_blocked_response()
        if order.status in _ADMIN_TERMINAL_STATUSES:
            return jsonify({
                "ok": False,
                "error": f"Pedido já está {order.status} — não é possível reembolsar novamente",
            }), 409

        status_before = order.status
        steam_id = str(order.steam_id)
        item_type = order.item_type
        item_id = order.item_id
        refund = _order_refund_amount(order, db)
        if refund <= 0:
            return jsonify({
                "ok": False,
                "error": (
                    "Valor do reembolso é zero — o pedido não tem Ambares registrados. "
                    "Use «Ajustar saldo» no jogador se precisar devolver manualmente."
                ),
            }), 400

        new_balance = _credit_order_refund_tx(db, steam_id, refund)

        _revoke_entitlement_for_order(steam_id, order_id, db=db)
        closed = _close_order_disputes(db, order_id)
        order.contested = False
        order.status = "REEMBOLSADO"
        order.updated_at = _now()
        db.commit()
        try:
            from amber_ledger import record_shop_refund

            record_shop_refund(
                db,
                order_id=order_id,
                steam_id=steam_id,
                refund=refund,
                event_type="admin_refund",
                commit=True,
            )
        except Exception as amber_exc:
            log.warning("Ambarômetro admin_refund hook: %s", amber_exc)
        try:
            from arkbank_service import debit_catalog_refund_clawback

            # Reembolso admin 100% → zera o efeito do catalog_spend no banco.
            debit_catalog_refund_clawback(
                db,
                order_id=order_id,
                steam_id=steam_id,
                refunded=refund,
                event="admin_refund",
                commit=True,
            )
        except Exception as ark_exc:
            log.warning("ARKBANK admin_refund clawback hook: %s", ark_exc)
    except Exception as exc:
        db.rollback()
        _log_error("admin_refund_order", order_id=order_id, admin=admin_id, error=str(exc))
        return jsonify({"ok": False, "error": f"Erro ao reembolsar: {exc}"}), 500
    finally:
        _release_db_session(db)

    _audit_event(
        "admin_refund",
        actor_type="admin",
        actor_steam_id=admin_id,
        target_steam_id=steam_id,
        order_id=order_id,
        item_type=item_type,
        item_id=item_id,
        status_before=status_before,
        status_after="REEMBOLSADO",
        message=f"Admin reembolsou {refund} Ambar — pedido {order_id[:8]}…",
        reason=reason,
        refunded=refund,
        disputes_closed=closed,
        points_after=new_balance,
    )
    return jsonify({
        "ok": True,
        "order_id": order_id,
        "status": "REEMBOLSADO",
        "refunded": refund,
        "new_balance": new_balance,
    })


@app.route("/api/admin/orders/<order_id>/resend", methods=["POST"])
@admin_required
def admin_resend_order(order_id: str):
    """Reabre o pedido como PENDENTE para resgate via /shop in-game (sem novo débito)."""
    if (err := _require_db()) is not None:
        return err
    admin_id = str(_steam_id_from_session())
    body = request.get_json(force=True, silent=True) or {}
    reason = str(body.get("reason", "")).strip() or None

    db = _SessionLocal()
    try:
        order = (
            db.query(Order)
            .filter(Order.order_id == order_id)
            .with_for_update()
            .first()
        )
        if not order:
            return jsonify({"ok": False, "error": "Pedido não encontrado"}), 404
        if order.status == "PENDENTE":
            return jsonify({
                "ok": False,
                "error": "Pedido já está pendente — aguardando resgate no jogo",
            }), 409
        if order.status == "REEMBOLSADO":
            return jsonify({
                "ok": False,
                "error": "Pedido reembolsado — use um novo resgate ou reembolso reverso manual",
            }), 409
        if order.status == "REEMITIDO":
            reissue = (
                db.query(AdminReissue)
                .filter(AdminReissue.original_order_id == order_id)
                .order_by(AdminReissue.created_at.desc())
                .first()
            )
            hint = ""
            if reissue:
                hint = f" Use o pedido substituto {reissue.new_order_id[:8]}…"
            return jsonify({
                "ok": False,
                "error": f"Pedido substituído por reemissão anterior.{hint}",
            }), 409

        status_before = order.status
        player_steam = str(order.steam_id)
        resend_server_id = order.server_id
        item_type = order.item_type
        item_id = order.item_id
        resend_amount = order.amount
        _close_order_disputes(db, order_id)
        order.status = "PENDENTE"
        order.contested = False
        order.last_error = None
        order.retry_count = 0
        order.updated_at = _now()
        db.commit()
        _invalidate_pending_delivery_cache(player_steam)
    except Exception as exc:
        db.rollback()
        _log_error("admin_resend_order", order_id=order_id, admin=admin_id, error=str(exc))
        return jsonify({"ok": False, "error": f"Erro ao reenviar: {exc}"}), 500
    finally:
        _release_db_session(db)

    _audit_event(
        "admin_resend",
        actor_type="admin",
        actor_steam_id=admin_id,
        target_steam_id=player_steam,
        order_id=order_id,
        server_id=resend_server_id,
        item_type=item_type,
        item_id=item_id,
        amount=resend_amount,
        status_before=status_before,
        status_after="PENDENTE",
        message=f"Admin reenviou pedido {order_id[:8]}… para fila /shop",
        reason=reason,
    )
    return jsonify({
        "ok": True,
        "order_id": order_id,
        "status": "PENDENTE",
        "queued": True,
        "delivery_mode": "plugin",
    })


@app.route("/api/admin/orders/<order_id>/cancel", methods=["POST"])
@admin_required
def admin_cancel_order(order_id: str):
    """Marca pedido como cancelado sem reembolsar Ambar."""
    if (err := _require_db()) is not None:
        return err
    admin_id = str(_steam_id_from_session())
    body = request.get_json(force=True, silent=True) or {}
    reason = str(body.get("reason", "")).strip() or None

    db = _SessionLocal()
    try:
        order = (
            db.query(Order)
            .filter(Order.order_id == order_id)
            .with_for_update()
            .first()
        )
        if not order:
            return jsonify({"ok": False, "error": "Pedido não encontrado"}), 404
        if _is_order_license(order):
            return _license_cancel_blocked_response()
        if order.status in _ADMIN_TERMINAL_STATUSES:
            return jsonify({
                "ok": False,
                "error": f"Pedido já está {order.status}",
            }), 409

        status_before = order.status
        steam_id = str(order.steam_id)
        item_type = order.item_type
        item_id = order.item_id
        _revoke_entitlement_for_order(steam_id, order_id, db=db)
        closed = _close_order_disputes(db, order_id)
        order.contested = False
        order.status = "CANCELADO"
        order.updated_at = _now()
        db.commit()
    except Exception as exc:
        db.rollback()
        _log_error("admin_cancel_order", order_id=order_id, admin=admin_id, error=str(exc))
        return jsonify({"ok": False, "error": f"Erro ao cancelar: {exc}"}), 500
    finally:
        _release_db_session(db)

    _audit_event(
        "admin_cancel",
        actor_type="admin",
        actor_steam_id=admin_id,
        target_steam_id=steam_id,
        order_id=order_id,
        item_type=item_type,
        item_id=item_id,
        status_before=status_before,
        status_after="CANCELADO",
        message=f"Admin cancelou pedido {order_id[:8]}… (sem reembolso)",
        reason=reason,
        disputes_closed=closed,
    )
    return jsonify({
        "ok": True,
        "order_id": order_id,
        "status": "CANCELADO",
        "refunded": 0,
    })


@app.route("/api/admin/orders/<order_id>/details", methods=["GET"])
@admin_required
def admin_order_details(order_id: str):
    """Detalhes completos do pedido — timeline, tentativas, disputas e reemissões."""
    if (err := _require_db()) is not None:
        return err
    db = _SessionLocal()
    try:
        order = db.query(Order).filter(Order.order_id == order_id).first()
        if not order:
            return jsonify({"ok": False, "error": "Pedido não encontrado"}), 404
        payload = _build_admin_order_details(db, order)
        return jsonify({"ok": True, **payload})
    except Exception as exc:
        _log_error("admin_order_details", order_id=order_id, error=str(exc))
        return jsonify({"ok": False, "error": str(exc)}), 500
    finally:
        _release_db_session(db)


@app.route("/api/admin/orders/<order_id>/repair-license", methods=["POST"])
@admin_required
def admin_repair_order_license(order_id: str):
    """Recria player_entitlements para pedido de licença já entregue sem grant no banco."""
    if (err := _require_db()) is not None:
        return err
    admin_id = str(_steam_id_from_session())
    db = _SessionLocal()
    repaired = False
    entitlements: list[dict[str, Any]] = []
    try:
        order = db.query(Order).filter(Order.order_id == order_id).first()
        if not order:
            return jsonify({"ok": False, "error": "Pedido não encontrado"}), 404
        repaired = _ensure_license_entitlement_for_order(order, reason="admin_repair")
        entitlements = _get_player_entitlements(str(order.steam_id))
        _audit_event(
            "admin_repair_license",
            actor_type="admin",
            actor_steam_id=admin_id,
            target_steam_id=str(order.steam_id),
            order_id=order_id,
            item_type=order.item_type,
            item_id=order.item_id,
            message="Licença reparada no banco" if repaired else "Nada a reparar ou item sem LicenseGrant",
            repaired=repaired,
        )
    finally:
        _release_db_session(db)

    perm_sync = _sync_player_entitlements_to_permission_db(
        str(order.steam_id), entitlements,
    )
    return jsonify({
        "ok": True,
        "repaired": repaired,
        "entitlements": entitlements,
        "permissions_sync": perm_sync,
        "timed_points_total": _compute_timed_points_total([e["group"] for e in entitlements]),
    })


@app.route("/api/admin/orders/<order_id>/reprocess", methods=["POST"])
@admin_required
def admin_reprocess_order(order_id: str):
    if (err := _require_db()) is not None:
        return err
    force_rcon = request.args.get("force_rcon", "").lower() in ("1", "true", "yes")
    force_reset = request.args.get("force_reset", "").lower() in ("1", "true", "yes")
    admin_id = str(_steam_id_from_session())
    db = _SessionLocal()
    status_before = ""
    player_steam = ""
    try:
        order = db.query(Order).filter(Order.order_id == order_id).first()
        if not order:
            return jsonify({"ok": False, "error": "Pedido não encontrado"}), 404
        status_before = order.status
        player_steam = order.steam_id
        if order.status == "ENTREGUE" and not force_reset:
            return jsonify({"ok": False, "error": "Pedido já entregue — use force_reset=1 para reabrir"}), 400
        order.status = "PENDENTE"
        order.last_error = None
        order.updated_at = _now()
        db.commit()
        _invalidate_pending_delivery_cache(str(player_steam))
    finally:
        _release_db_session(db)

    _audit_event(
        "admin_reprocess",
        actor_type="admin",
        actor_steam_id=admin_id,
        target_steam_id=player_steam or None,
        order_id=order_id,
        status_before=status_before,
        status_after="PENDENTE",
        message=f"Admin reprocessou pedido {order_id[:8]}…",
        force_rcon=force_rcon,
        force_reset=force_reset,
    )
    result = _process_order_delivery(order_id, force_rcon=force_rcon)
    return jsonify(result), 200 if result.get("ok") else 500


@app.route("/api/admin/orders/<order_id>/reissue", methods=["POST"])
@admin_required
def admin_reissue_order(order_id: str):
    """Reemissão admin — cria novo pedido PENDENTE sem debitar pontos."""
    if (err := _require_db()) is not None:
        return err
    admin_id = str(_steam_id_from_session())
    body = request.get_json(force=True, silent=True) or {}
    reason = str(body.get("reason", "")).strip()
    force_reset = bool(body.get("force_reset", True))
    if not reason:
        return jsonify({"ok": False, "error": "Motivo da reemissão é obrigatório"}), 400

    db = _SessionLocal()
    new_order_id: str | None = None
    try:
        original = db.query(Order).filter(Order.order_id == order_id).first()
        if not original:
            return jsonify({"ok": False, "error": "Pedido não encontrado"}), 404

        before = original.status
        new_order = Order(
            order_id=str(uuid.uuid4()),
            steam_id=original.steam_id,
            server_id=original.server_id,
            item_type=original.item_type,
            item_id=original.item_id,
            amount=original.amount,
            status="PENDENTE",
            original_order_id=original.order_id,
            created_at=_now(),
            updated_at=_now(),
        )
        db.add(new_order)
        db.add(AdminReissue(
            admin_steam_id=admin_id,
            player_steam_id=original.steam_id,
            original_order_id=original.order_id,
            new_order_id=new_order.order_id,
            reason=reason,
            force_reset=force_reset,
            created_at=_now(),
        ))
        if before != "REEMITIDO":
            original.status = "REEMITIDO"
            original.updated_at = _now()
        db.commit()
        db.refresh(new_order)
        new_order_id = new_order.order_id
        _invalidate_pending_delivery_cache(str(original.steam_id))

        _audit_event(
            "admin_reissue",
            actor_type="admin",
            actor_steam_id=admin_id,
            target_steam_id=original.steam_id,
            order_id=original.order_id,
            server_id=original.server_id,
            item_type=original.item_type,
            item_id=original.item_id,
            amount=original.amount,
            status_before=before,
            status_after="REEMITIDO",
            message=f"Admin reemitiu {original.item_id} para {original.steam_id}",
            reason=reason,
            new_order_id=new_order_id,
            force_reset=force_reset,
        )
    except Exception as exc:
        db.rollback()
        _log_error("admin_reissue", order_id=order_id, admin=admin_id, error=str(exc))
        return jsonify({"ok": False, "error": f"Erro ao reemitir: {exc}"}), 500
    finally:
        _release_db_session(db)

    if not new_order_id:
        return jsonify({"ok": False, "error": "Falha ao reemitir"}), 500

    result = _process_order_delivery(new_order_id)
    result["order_id"] = new_order_id
    result["new_order_id"] = new_order_id
    return jsonify(result), 200 if result.get("ok") else 500


# Ã¢â€â‚¬Ã¢â€â‚¬ Admin audit routes Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬

def _pix_payment_row_dict(row: PointPayment) -> dict[str, Any]:
    return {
        "payment_id": row.payment_id,
        "mp_payment_id": row.mp_payment_id,
        "steam_id": row.steam_id,
        "package_id": row.package_id,
        "package_label": _package_label(row.package_id),
        "amount_brl": float(row.amount_brl or 0),
        "points": int(row.points or 0),
        "status": row.status,
        "credited": bool(row.credited),
        "payer_email": row.payer_email,
        "payment_method": _resolve_payment_method(row),
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


_PIX_MP_EVENT_TYPES = (
    "mp_payment_checked", "mp_payment_fetch_failed", "mp_amount_mismatch",
    "mp_payment_apply_failed", "mp_payment_no_row", "mp_duplicate_approved",
    "pix_admin_reconcile",
)


def _pix_last_mp_events(db: Any, payment_ids: list[str]) -> dict[str, dict[str, Any]]:
    """Último evento MP (notificação/consulta/rejeição) por doação — para o log de suporte."""
    ids = [p for p in payment_ids if p]
    if not ids:
        return {}
    try:
        rows = (
            db.query(AuditEvent)
            .options(load_only(
                AuditEvent.id, AuditEvent.order_id, AuditEvent.event_type,
                AuditEvent.severity, AuditEvent.message, AuditEvent.source, AuditEvent.created_at,
            ))
            .filter(AuditEvent.order_id.in_(ids), AuditEvent.event_type.in_(_PIX_MP_EVENT_TYPES))
            .order_by(AuditEvent.id.desc())
            .limit(max(50, len(ids) * 10))
            .all()
        )
    except Exception as exc:
        _log_error("pix_last_mp_events", error=str(exc))
        return {}
    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        if r.order_id in out:
            continue
        out[r.order_id] = {
            "event_type": r.event_type,
            "severity": r.severity,
            "source": r.source,
            "message": (r.message or "")[:240],
            "at": r.created_at.isoformat() if r.created_at else None,
        }
    return out


@app.route("/api/admin/pix/webhook-diagnostics", methods=["GET"])
@admin_required
def admin_pix_webhook_diagnostics():
    """Config de notificações MP (sem segredos) + últimas chamadas recebidas do webhook."""
    if (err := _require_db()) is not None:
        return err
    diag = _mp_webhook_diagnostics()
    db = _SessionLocal()
    try:
        rows = (
            db.query(AuditEvent)
            .filter(AuditEvent.event_type.like("mp_webhook_%"))
            .order_by(AuditEvent.id.desc())
            .limit(10)
            .all()
        )
        recent = []
        for r in rows:
            try:
                pl = json.loads(r.payload_json) if r.payload_json else {}
            except Exception:
                pl = {}
            recent.append({
                "event_type": r.event_type,
                "severity": r.severity,
                "message": (r.message or "")[:200],
                "at": r.created_at.isoformat() if r.created_at else None,
                "topic": pl.get("topic"),
                "data_id": pl.get("data_id"),
                "signature_problem": pl.get("signature_problem"),
            })
        diag["recent_webhooks"] = recent
        diag["last_webhook_at"] = recent[0]["at"] if recent else None
        return jsonify({"ok": True, **diag})
    except Exception as exc:
        _log_error("admin_pix_webhook_diagnostics", error=str(exc))
        return jsonify({"ok": False, "error": str(exc)}), 500
    finally:
        _release_db_session(db)


@app.route("/api/admin/pix/<payment_id>/reconcile", methods=["POST"])
@admin_required
@limiter.limit("30 per hour", override_defaults=True)
def admin_pix_reconcile(payment_id: str):
    """Reconsulta o Mercado Pago (GET somente leitura) e aplica o fluxo idempotente.

    Credita âmbares SOMENTE se o MP retornar approved com valor >= pacote e a doação
    ainda não estiver creditada (trava FOR UPDATE + flag ``credited``). Exige ``confirm``.
    """
    if (err := _require_db()) is not None:
        return err
    body = request.get_json(force=True, silent=True) or {}
    if body.get("confirm") is not True:
        return jsonify({"ok": False, "error": "Confirmação obrigatória (confirm=true)"}), 400
    admin_id = str(_steam_id_from_session())
    pid = str(payment_id or "").strip()
    _audit_event(
        "pix_admin_reconcile", source="admin", actor_type="admin", actor_steam_id=admin_id,
        order_id=pid, message="Admin solicitou reconsulta da doação no Mercado Pago",
    )
    try:
        from payment_jobs import reconcile_payment

        res = reconcile_payment(
            pid, source="admin_reconcile", actor_steam_id=admin_id, attempts=2,
        )
    except Exception as exc:
        _log_error("admin_pix_reconcile", payment_id=pid, error=str(exc))
        return jsonify({"ok": False, "error": str(exc)}), 500
    result = str(res.get("result") or "")
    status_code = {"not_found": 404, "no_token": 503}.get(result, 200)
    return jsonify({"ok": result not in ("not_found", "no_token", "error"), **res}), status_code


@app.route("/api/admin/pix/audit", methods=["GET"])
@admin_required
def admin_pix_audit():
    """Log completo de Dpações (PIX e cartão) para suporte — tentativas, concluídas e canceladas."""
    if (err := _require_db()) is not None:
        return err
    status = str(request.args.get("status", "")).strip().upper()
    steam_id = str(request.args.get("steam_id", "")).strip()
    payment_id = str(request.args.get("payment_id", "")).strip()
    q = str(request.args.get("q", "")).strip().lower()
    # Hot path: 20–50; max 100. Sem pix_qr/copy_paste (TEXT grande).
    limit = max(1, min(100, int(request.args.get("limit", 25))))
    offset = max(0, int(request.args.get("offset", 0)))
    include_total_arg = str(request.args.get("include_total", "")).strip().lower()
    include_stats_arg = str(request.args.get("include_stats", "1")).strip().lower()
    want_total = include_total_arg not in ("0", "false", "no", "off")
    want_stats = include_stats_arg not in ("0", "false", "no", "off")

    db = _SessionLocal()
    try:
        query = db.query(PointPayment).options(
            load_only(
                PointPayment.payment_id,
                PointPayment.mp_payment_id,
                PointPayment.steam_id,
                PointPayment.package_id,
                PointPayment.amount_brl,
                PointPayment.points,
                PointPayment.status,
                PointPayment.credited,
                PointPayment.payer_email,
                PointPayment.payment_method,
                PointPayment.created_at,
                PointPayment.updated_at,
            )
        )
        if status:
            if status == "CONCLUIDA":
                query = query.filter(PointPayment.credited.is_(True))
            elif status == "CANCELADA":
                query = query.filter(PointPayment.status.in_((
                    "RECUSADO", "EXPIRADO", "ESTORNADO", "ABANDONADO",
                )))
            elif status == "TENTATIVA":
                query = query.filter(
                    PointPayment.credited.is_(False),
                    PointPayment.status.in_(("PENDENTE", "ABANDONADO")),
                )
            else:
                query = query.filter(PointPayment.status == status)
        if steam_id:
            query = query.filter(PointPayment.steam_id == steam_id)
        if payment_id:
            query = query.filter(
                (PointPayment.payment_id == payment_id)
                | (PointPayment.mp_payment_id == payment_id)
            )
        if q:
            query = query.filter(
                (PointPayment.steam_id.ilike(f"%{q}%"))
                | (PointPayment.payment_id.ilike(f"%{q}%"))
                | (PointPayment.mp_payment_id.ilike(f"%{q}%"))
                | (PointPayment.package_id.ilike(f"%{q}%"))
                | (PointPayment.payer_email.ilike(f"%{q}%"))
            )

        rows = (
            query.order_by(PointPayment.created_at.desc())
            .offset(offset)
            .limit(limit + 1)
            .all()
        )
        has_more = len(rows) > limit
        page_rows = rows[:limit]
        total: int | None = int(query.count()) if want_total else None
        last_mp = _pix_last_mp_events(db, [r.payment_id for r in page_rows])

        stats: dict[str, int] | None = None
        if want_stats:
            # 1 agregação em vez de 8 COUNT(*) separados.
            stats_row = db.execute(
                text(
                    "SELECT COUNT(*) AS total, "
                    "SUM(CASE WHEN credited THEN 1 ELSE 0 END) AS concluidas, "
                    "SUM(CASE WHEN status = 'PENDENTE' AND NOT credited THEN 1 ELSE 0 END) AS pendentes, "
                    "SUM(CASE WHEN status = 'ABANDONADO' THEN 1 ELSE 0 END) AS abandonadas, "
                    "SUM(CASE WHEN status = 'RECUSADO' THEN 1 ELSE 0 END) AS recusadas, "
                    "SUM(CASE WHEN status = 'EXPIRADO' THEN 1 ELSE 0 END) AS expiradas, "
                    "SUM(CASE WHEN status = 'ESTORNADO' THEN 1 ELSE 0 END) AS estornadas, "
                    "SUM(CASE WHEN status = 'APROVADO' AND NOT credited THEN 1 ELSE 0 END) "
                    "AS aprovadas_sem_credito "
                    "FROM point_payments"
                )
            ).fetchone()
            stats = {
                "total": int(stats_row[0] or 0) if stats_row else 0,
                "concluidas": int(stats_row[1] or 0) if stats_row else 0,
                "pendentes": int(stats_row[2] or 0) if stats_row else 0,
                "abandonadas": int(stats_row[3] or 0) if stats_row else 0,
                "recusadas": int(stats_row[4] or 0) if stats_row else 0,
                "expiradas": int(stats_row[5] or 0) if stats_row else 0,
                "estornadas": int(stats_row[6] or 0) if stats_row else 0,
                "aprovadas_sem_credito": int(stats_row[7] or 0) if stats_row else 0,
            }

        return jsonify({
            "ok": True,
            "total": total,
            "has_more": has_more,
            "limit": limit,
            "offset": offset,
            "stats": stats,
            "items": [
                {**_pix_payment_row_dict(r), "last_mp_event": last_mp.get(r.payment_id)}
                for r in page_rows
            ],
        })
    except Exception as exc:
        _log_error("admin_pix_audit", error=str(exc))
        return jsonify({"ok": False, "error": str(exc)}), 500
    finally:
        _release_db_session(db)


@app.route("/api/admin/audit", methods=["GET"])
@admin_required
def admin_list_audit():
    """Lista audit paginada — COUNT(*) só com ``include_total=1`` (padrão Pedidos).

    Default antigo (COUNT ligado) + ``audit_events`` grande → Waitress/proxy
    devolvia HTML/DOCTYPE e a UI rebentava com Unexpected token '<'.
    """
    if (err := _require_db()) is not None:
        return err
    event_type = str(request.args.get("event_type", "")).strip()
    severity = str(request.args.get("severity", "")).strip()
    steam_id = str(request.args.get("steam_id", "")).strip()
    order_id = str(request.args.get("order_id", "")).strip()
    admin_steam_id = str(request.args.get("admin_steam_id", "")).strip()
    q = str(request.args.get("q", "")).strip().lower()
    limit = max(1, min(100, int(request.args.get("limit", 25))))
    offset = max(0, int(request.args.get("offset", 0)))
    include_total_arg = str(request.args.get("include_total", "")).strip().lower()
    # Opt-in (igual admin_list_orders) — hot path sem COUNT(*) em audit_events.
    want_total = include_total_arg in ("1", "true", "yes", "on")

    db = _SessionLocal()
    try:
        query = db.query(AuditEvent).options(
            load_only(
                AuditEvent.id,
                AuditEvent.event_type,
                AuditEvent.severity,
                AuditEvent.source,
                AuditEvent.actor_type,
                AuditEvent.actor_steam_id,
                AuditEvent.target_steam_id,
                AuditEvent.order_id,
                AuditEvent.server_id,
                AuditEvent.item_type,
                AuditEvent.item_id,
                AuditEvent.amount,
                AuditEvent.status_before,
                AuditEvent.status_after,
                AuditEvent.message,
                AuditEvent.created_at,
            )
        )
        if event_type:
            if event_type == "pix":
                query = query.filter(AuditEvent.event_type.like("pix_%"))
            elif event_type == "season_pass":
                query = query.filter(AuditEvent.event_type.like("season_pass_%"))
            else:
                query = query.filter(AuditEvent.event_type == event_type)
        if severity:
            query = query.filter(AuditEvent.severity == severity)
        if steam_id:
            query = query.filter(
                (AuditEvent.target_steam_id == steam_id) | (AuditEvent.actor_steam_id == steam_id)
            )
        if order_id:
            query = query.filter(AuditEvent.order_id == order_id)
        if admin_steam_id:
            query = query.filter(AuditEvent.actor_steam_id == admin_steam_id)
        if q:
            query = query.filter(
                (AuditEvent.message.ilike(f"%{q}%"))
                | (AuditEvent.event_type.ilike(f"%{q}%"))
                | (AuditEvent.item_id.ilike(f"%{q}%"))
                | (AuditEvent.order_id.ilike(f"%{q}%"))
            )
        rows = query.order_by(AuditEvent.created_at.desc()).offset(offset).limit(limit + 1).all()
        has_more = len(rows) > limit
        page_rows = rows[:limit]
        total: int | None = int(query.count()) if want_total else None
        return jsonify({
            "ok": True,
            "total": total,
            "has_more": has_more,
            "limit": limit,
            "offset": offset,
            "items": [_audit_row_dict(r) for r in page_rows],
        })
    except Exception as exc:
        _log_error("admin_list_audit", error=str(exc))
        return jsonify({"ok": False, "error": f"Erro ao listar auditoria: {exc}"}), 500
    finally:
        _release_db_session(db)


@app.route("/api/admin/audit/<int:event_id>", methods=["GET"])
@admin_required
def admin_audit_detail(event_id: int):
    if (err := _require_db()) is not None:
        return err
    db = _SessionLocal()
    try:
        row = db.query(AuditEvent).filter(AuditEvent.id == event_id).first()
        if not row:
            return jsonify({"ok": False, "error": "Evento não encontrado"}), 404
        return jsonify({"ok": True, "event": _audit_row_dict(row)})
    finally:
        _release_db_session(db)


@app.route("/api/admin/orders/<order_id>/timeline", methods=["GET"])
@admin_required
def admin_order_timeline(order_id: str):
    """Alias legado — mesmos dados de /details."""
    if (err := _require_db()) is not None:
        return err
    db = _SessionLocal()
    try:
        order = db.query(Order).filter(Order.order_id == order_id).first()
        if not order:
            return jsonify({"ok": False, "error": "Pedido não encontrado"}), 404
        return jsonify({"ok": True, **_build_admin_order_details(db, order)})
    except Exception as exc:
        _log_error("admin_order_timeline", order_id=order_id, error=str(exc))
        return jsonify({"ok": False, "error": str(exc)}), 500
    finally:
        _release_db_session(db)


# Ã¢â€â‚¬Ã¢â€â‚¬ Admin: gestão de jogadores Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬

@app.route("/api/admin/license-catalog", methods=["GET"])
@admin_required
def admin_license_catalog():
    return jsonify({"ok": True, "items": _catalog_license_options()})


@app.route("/api/admin/players", methods=["GET"])
@admin_required
def admin_players_list():
    q = str(request.args.get("q") or request.args.get("search") or "").strip()
    sort = str(request.args.get("sort") or "last_login").strip()
    order = str(request.args.get("order") or "desc").strip()
    try:
        offset = int(request.args.get("offset", 0) or 0)
        limit = int(request.args.get("limit", 10) or 10)
    except (TypeError, ValueError):
        offset, limit = 0, 10
    result = _list_admin_players(q=q, sort=sort, order=order, offset=offset, limit=limit)
    status = 200 if result.get("ok") else 500
    return jsonify(result), status


@app.route("/api/admin/players/<steam_id>", methods=["GET"])
@admin_required
def admin_player_detail(steam_id: str):
    result = _get_admin_player_detail_budgeted(steam_id.strip())
    if not result.get("ok"):
        code = 404 if "inválido" in str(result.get("error", "")).lower() else 500
        return jsonify(result), code
    return jsonify(result)


@app.route("/api/admin/players/<steam_id>/heavy", methods=["GET"])
@admin_required
def admin_player_detail_heavy(steam_id: str):
    result = _get_admin_player_detail_heavy_budgeted(steam_id.strip())
    if not result.get("ok"):
        code = 404 if "inválido" in str(result.get("error", "")).lower() else 500
        return jsonify(result), code
    return jsonify(result)


@app.route("/api/admin/players/<steam_id>/points", methods=["POST"])
@admin_required
@limiter.limit("120 per hour")
def admin_player_points(steam_id: str):
    body = request.get_json(force=True, silent=True) or {}
    result = _admin_player_points_adjust(
        steam_id.strip(),
        mode=str(body.get("mode") or body.get("action") or "add"),
        amount=int(body.get("amount", 0) or 0),
        reason=str(body.get("reason") or "").strip(),
    )
    status = 200 if result.get("ok") else 400
    return jsonify(result), status


@app.route("/api/admin/players/<steam_id>/ban", methods=["POST"])
@admin_required
@limiter.limit("60 per hour")
def admin_player_ban(steam_id: str):
    body = request.get_json(force=True, silent=True) or {}
    blocked = body.get("blocked")
    if blocked is None:
        blocked = body.get("site_access_blocked", True)
    result = _admin_player_ban(
        steam_id.strip(),
        blocked=bool(blocked),
        reason=str(body.get("reason") or body.get("ban_reason") or "").strip(),
    )
    status = 200 if result.get("ok") else 400
    return jsonify(result), status


@app.route("/api/admin/staff-roles", methods=["GET"])
@admin_required
def admin_staff_roles_catalog():
    return jsonify({"ok": True, "items": _staff_role_catalog()})


@app.route("/api/admin/players/<steam_id>/staff-roles", methods=["POST"])
@admin_required
@limiter.limit("120 per hour")
def admin_player_staff_roles(steam_id: str):
    body = request.get_json(force=True, silent=True) or {}
    result = _admin_player_staff_role(
        steam_id.strip(),
        action=str(body.get("action") or "grant"),
        group=str(body.get("group") or body.get("role") or "").strip(),
        reason=str(body.get("reason") or "").strip(),
    )
    status = 200 if result.get("ok") else 400
    return jsonify(result), status


@app.route("/api/admin/players/<steam_id>/licenses", methods=["POST"])
@admin_required
@limiter.limit("120 per hour")
def admin_player_licenses(steam_id: str):
    body = request.get_json(force=True, silent=True) or {}
    group = str(body.get("group") or body.get("license_group") or "").strip()
    item_id = str(body.get("item_id") or "").strip()
    if not group and item_id:
        entry = _catalog_entry("shop", item_id)
        lic = _get_license_grant(entry, item_id) if entry else None
        if lic:
            group = str(lic.get("Group") or "")
        if not group:
            group = _catalog_license_group(entry or {}, item_id)
    group = _normalize_entitlement_group(group)
    days = int(body.get("days", 30) or 30)
    result = _admin_player_license(
        steam_id.strip(),
        action=str(body.get("action") or "grant"),
        group=group,
        days=days,
        reason=str(body.get("reason") or "").strip(),
    )
    status = 200 if result.get("ok") else 400
    return jsonify(result), status


_SYNC_ALL_PERM_LOCK = threading.Lock()
_SYNC_ALL_PERM_JOB: dict[str, Any] = {
    "running": False,
    "started_at": None,
    "finished_at": None,
    "result": None,
    "error": None,
}


def _sync_all_permissions_job_snapshot() -> dict[str, Any]:
    with _SYNC_ALL_PERM_LOCK:
        return {
            "ok": True,
            "running": bool(_SYNC_ALL_PERM_JOB.get("running")),
            "started_at": _SYNC_ALL_PERM_JOB.get("started_at"),
            "finished_at": _SYNC_ALL_PERM_JOB.get("finished_at"),
            "result": _SYNC_ALL_PERM_JOB.get("result"),
            "error": _SYNC_ALL_PERM_JOB.get("error"),
        }


def _start_sync_all_permissions_job(*, dry_run: bool = False) -> dict[str, Any]:
    """Reconciliação pesada em background — não segura o worker HTTP."""
    with _SYNC_ALL_PERM_LOCK:
        if _SYNC_ALL_PERM_JOB.get("running"):
            return {
                "ok": True,
                "accepted": False,
                "already_running": True,
                "status": "running",
                "running": True,
                "started_at": _SYNC_ALL_PERM_JOB.get("started_at"),
                "finished_at": _SYNC_ALL_PERM_JOB.get("finished_at"),
                "result": _SYNC_ALL_PERM_JOB.get("result"),
                "error": _SYNC_ALL_PERM_JOB.get("error"),
            }
        _SYNC_ALL_PERM_JOB["running"] = True
        _SYNC_ALL_PERM_JOB["started_at"] = datetime.now(UTC).isoformat()
        _SYNC_ALL_PERM_JOB["finished_at"] = None
        _SYNC_ALL_PERM_JOB["result"] = None
        _SYNC_ALL_PERM_JOB["error"] = None
        started_at = _SYNC_ALL_PERM_JOB["started_at"]

    _ttl_cache.sync_recent.invalidate()

    def _worker() -> None:
        try:
            result = _reconcile_all_entitlements_to_permission_db(dry_run=dry_run)
            with _SYNC_ALL_PERM_LOCK:
                _SYNC_ALL_PERM_JOB["result"] = result
                _SYNC_ALL_PERM_JOB["error"] = None if result.get("ok") else result.get("error")
        except Exception as exc:
            with _SYNC_ALL_PERM_LOCK:
                _SYNC_ALL_PERM_JOB["result"] = {"ok": False, "error": str(exc)}
                _SYNC_ALL_PERM_JOB["error"] = str(exc)
        finally:
            with _SYNC_ALL_PERM_LOCK:
                _SYNC_ALL_PERM_JOB["running"] = False
                _SYNC_ALL_PERM_JOB["finished_at"] = datetime.now(UTC).isoformat()

    _ADMIN_HEAVY_EXECUTOR.submit(_worker)
    return {
        "ok": True,
        "accepted": True,
        "status": "running",
        "dry_run": dry_run,
        "started_at": started_at,
    }


@app.route("/api/admin/metrics", methods=["GET"])
@admin_required
@limiter.limit("30 per minute", override_defaults=True)
def admin_metrics():
    """Observabilidade: pool DB, cache público, queries lentas (Prometheus-friendly JSON)."""
    from db_diagnostics import aggregate_stats, recent_slow_queries, top_slow_fingerprints

    agg = aggregate_stats()
    with _PUBLIC_CACHE_METRICS_LOCK:
        cache_m = dict(_PUBLIC_CACHE_METRICS)
    home_total = cache_m.get("home_hits", 0) + cache_m.get("home_misses", 0)
    cat_total = cache_m.get("catalog_hits", 0) + cache_m.get("catalog_misses", 0)
    pool_info: dict[str, Any] = {}
    try:
        if _ENGINE is not None:
            from db_diagnostics import _pool_stats

            pool_info = _pool_stats(_ENGINE)
    except Exception:
        pool_info = {}
    entitlements_cached = 0
    with _ENTITLEMENTS_CACHE_LOCK:
        entitlements_cached = len(_ENTITLEMENTS_CACHE)
    pending_empty_cached = 0
    pending_get_cached = 0
    with _PENDING_CACHE_LOCK:
        pending_empty_cached = len(_PENDING_EMPTY_CACHE)
        pending_get_cached = len(_PENDING_GET_CACHE)
    return jsonify({
        "ok": True,
        "cache": {
            **cache_m,
            "home_hit_ratio": round(cache_m.get("home_hits", 0) / home_total, 4) if home_total else None,
            "catalog_hit_ratio": round(cache_m.get("catalog_hits", 0) / cat_total, 4) if cat_total else None,
            "entitlements_entries": entitlements_cached,
            "entitlements_ttl_sec": _ENTITLEMENTS_CACHE_TTL_SEC,
            "pending_empty_entries": pending_empty_cached,
            "pending_empty_ttl_sec": _PENDING_EMPTY_CACHE_TTL_SEC,
            "pending_get_entries": pending_get_cached,
            "pending_get_ttl_sec": _PENDING_GET_CACHE_TTL_SEC,
            "short_ttl": _ttl_cache.short_cache_stats(),
        },
        "db": agg,
        "pool": pool_info,
        "slow_queries_recent": recent_slow_queries(10),
        "slow_fingerprints_top": top_slow_fingerprints(8),
        "idempotency_persist": _IDEMPOTENCY_PERSIST,
    })


@app.route("/api/admin/sync-all-permissions", methods=["POST"])
@admin_required
@limiter.limit("12 per hour")
def admin_sync_all_permissions():
    """Reconcilia player_entitlements com ark_permission (job em background)."""
    if (err := _require_db()) is not None:
        return err
    body = request.get_json(force=True, silent=True) or {}
    dry_run = bool(body.get("dry_run"))
    # sync=true mantém comportamento antigo (bloqueante) p/ scripts/testes.
    if bool(body.get("sync")):
        result = _reconcile_all_entitlements_to_permission_db(dry_run=dry_run)
        status = 200 if result.get("ok") else 500
        return jsonify(result), status
    payload = _start_sync_all_permissions_job(dry_run=dry_run)
    return jsonify(payload), 202 if payload.get("accepted") else 200


@app.route("/api/admin/sync-all-permissions/status", methods=["GET"])
@admin_required
@limiter.limit("60 per minute")
def admin_sync_all_permissions_status():
    """Resultado de sync recente — cache curto só quando o job NÃO está a correr."""
    snap = _sync_all_permissions_job_snapshot()
    if snap.get("running"):
        # Em curso: sem cache (progresso tempo-quase-real).
        return jsonify(snap)

    cache_key = f"sync_all:{snap.get('finished_at') or snap.get('started_at') or 'idle'}"
    cached = _ttl_cache.sync_recent.get(cache_key)
    if cached is not None:
        resp = jsonify(cached)
        resp.headers["X-Short-Cache"] = "HIT"
        return resp

    result = snap.get("result")
    if isinstance(result, dict) and not snap.get("running"):
        # Expõe campos do reconcile no topo p/ a UI de poll.
        out = {**snap, **{k: v for k, v in result.items() if k != "ok"}}
        out["ok"] = bool(result.get("ok", True)) and not snap.get("error")
        if snap.get("error") and not result.get("error"):
            out["error"] = snap["error"]
        _ttl_cache.sync_recent.set(cache_key, out)
        resp = jsonify(out)
        resp.headers["X-Short-Cache"] = "MISS"
        return resp
    _ttl_cache.sync_recent.set(cache_key, snap)
    resp = jsonify(snap)
    resp.headers["X-Short-Cache"] = "MISS"
    return resp


@app.route("/api/admin/players/<steam_id>/sync-permissions", methods=["POST"])
@admin_required
@limiter.limit("60 per hour")
def admin_player_sync_permissions(steam_id: str):
    """Reconstrói ark_permission.players a partir de player_entitlements (reparo)."""
    if (err := _require_db()) is not None:
        return err
    sid = str(steam_id or "").strip()
    if not _is_valid_steamid64(sid):
        return jsonify({"ok": False, "error": "SteamID64 inválido"}), 400
    entitlements = _get_player_entitlements(sid)
    perm_sync = _sync_player_entitlements_to_permission_db(sid, entitlements)
    mysql_ok = bool(perm_sync and perm_sync[0].get("ok"))
    return jsonify({
        "ok": mysql_ok,
        "steam_id": sid,
        "entitlements": entitlements,
        "permissions_sync": perm_sync,
        "timed_points_total": _compute_timed_points_total([e["group"] for e in entitlements]),
    }), 200 if mysql_ok else 500


@app.route("/api/admin/players/<steam_id>/kit-limits/<kit_id>/revoke", methods=["POST"])
@admin_required
@limiter.limit("120 per hour")
def admin_revoke_kit_limit(steam_id: str, kit_id: str):
    body = request.get_json(force=True, silent=True) or {}
    result = _admin_revoke_kit_limit(
        steam_id.strip(),
        kit_id.strip(),
        reason=str(body.get("reason") or "").strip(),
    )
    status = 200 if result.get("ok") else 400
    return jsonify(result), status


@app.route("/api/player/kit-limits", methods=["GET"])
@login_required
@limiter.limit("60 per minute")
def player_kit_limits():
    if (err := _require_db()) is not None:
        return err
    steam_id = str(_steam_id_from_session())
    t0 = time.perf_counter()
    _hot_path_indexes_ready_or_schedule("player_kit_limits")
    shop_config = _read_shop_config()
    db = _SessionLocal()
    try:
        limits = _build_player_kit_limits(db, steam_id, shop_config=shop_config)
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        _log(
            "player_kit_limits",
            elapsed_ms=elapsed_ms,
            steam_id=steam_id,
            kits=len(limits),
        )
        body: dict[str, Any] = {"ok": True, "kits": limits, "elapsed_ms": elapsed_ms}
        budget = _KIT_LIMITS_BUDGET_MS
        if budget > 0 and elapsed_ms > budget:
            body["partial"] = True
            body["partial_reason"] = "slow_query"
        return jsonify(body)
    except Exception as exc:
        try:
            db.rollback()
        except Exception:
            pass
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        _log_error(
            "player_kit_limits",
            steam_id=steam_id,
            error=str(exc),
            elapsed_ms=elapsed_ms,
        )
        return jsonify({
            "ok": False,
            "error": "Não foi possível carregar limites de kits. Tente novamente.",
            "kits": [],
            "partial": True,
            "partial_reason": "error",
            "elapsed_ms": elapsed_ms,
        }), 503
    finally:
        _release_db_session(db, force=True)


@app.route("/api/admin/players/<steam_id>/kits", methods=["POST"])
@admin_required
@limiter.limit("120 per hour")
def admin_player_kits(steam_id: str):
    body = request.get_json(force=True, silent=True) or {}
    result = _admin_player_kit(
        steam_id.strip(),
        mode=str(body.get("mode") or "deliver"),
        kit_id=str(body.get("kit_id") or body.get("item_id") or ""),
        amount=int(body.get("amount", 1) or 1),
        reason=str(body.get("reason") or "").strip(),
    )
    status = 200 if result.get("ok") else 400
    return jsonify(result), status


@app.route("/api/admin/players/<steam_id>/deliver", methods=["POST"])
@admin_required
@limiter.limit("120 per hour")
def admin_player_catalog_deliver(steam_id: str):
    """Entrega admin de qualquer SKU do catálogo (itens, dinos, dinos200, kits)."""
    body = request.get_json(force=True, silent=True) or {}
    result = _admin_player_catalog_deliver(
        steam_id.strip(),
        category=str(body.get("category") or body.get("catalog_tab") or "").strip(),
        item_id=str(body.get("item_id") or body.get("kit_id") or "").strip(),
        amount=int(body.get("amount", 1) or 1),
        reason=str(body.get("reason") or "").strip(),
    )
    status = 200 if result.get("ok") else 400
    return jsonify(result), status


# Ã¢â€â‚¬Ã¢â€â‚¬ Admin admins routes Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬

@app.route("/api/admin/admins", methods=["GET"])
@admin_required
def admin_list_admins():
    admins = sorted(_load_admin_steamids())
    return jsonify({"ok": True, "items": admins})


@app.route("/api/admin/admins", methods=["POST"])
@admin_required
def admin_add_admin():
    body = request.get_json(force=True)
    steam_id = str(body.get("steam_id", "")).strip()
    if not _is_valid_steamid64(steam_id):
        return jsonify({"ok": False, "error": "SteamID64 inválido"}), 400

    if _db_ready():
        db = _SessionLocal()
        try:
            db.merge(ShopAdmin(steam_id=steam_id))
            db.commit()
        finally:
            _release_db_session(db)
    else:
        ids = _load_admin_steamids()
        ids.add(steam_id)
        _ADMIN_FILE.parent.mkdir(parents=True, exist_ok=True)
        _ADMIN_FILE.write_text(json.dumps(sorted(ids), indent=2, ensure_ascii=False), encoding="utf-8")

    _log("admin_added", steam_id=steam_id, by=_steam_id_from_session())
    return jsonify({"ok": True})


@app.route("/api/admin/admins/<steam_id>", methods=["DELETE"])
@admin_required
def admin_remove_admin(steam_id: str):
    steam_id = steam_id.strip()
    if not _is_valid_steamid64(steam_id):
        return jsonify({"ok": False, "error": "SteamID64 inválido"}), 400

    if _db_ready():
        db = _SessionLocal()
        try:
            db.query(ShopAdmin).filter(ShopAdmin.steam_id == steam_id).delete()
            db.commit()
        finally:
            _release_db_session(db)
    else:
        ids = _load_admin_steamids()
        ids.discard(steam_id)
        _ADMIN_FILE.write_text(json.dumps(sorted(ids), indent=2, ensure_ascii=False), encoding="utf-8")

    _log("admin_removed", steam_id=steam_id, by=_steam_id_from_session())
    return jsonify({"ok": True})


# Ã¢â€â‚¬Ã¢â€â‚¬ Admin support staff routes Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬

@app.route("/api/admin/support-staff", methods=["GET"])
@admin_required
def admin_list_support_staff():
    items = sorted(_load_support_steamids())
    return jsonify({"ok": True, "items": items})


@app.route("/api/admin/support-staff", methods=["POST"])
@admin_required
def admin_add_support_staff():
    body = request.get_json(force=True)
    steam_id = str(body.get("steam_id", "")).strip()
    if not _is_valid_steamid64(steam_id):
        return jsonify({"ok": False, "error": "SteamID64 inválido"}), 400
    if _is_admin_steamid(steam_id):
        return jsonify({
            "ok": False,
            "error": "Este SteamID já é administrador — não precisa ser cadastrado como suporte.",
        }), 400

    if _db_ready():
        db = _SessionLocal()
        try:
            db.merge(ShopSupport(steam_id=steam_id))
            db.commit()
        finally:
            _release_db_session(db)
    else:
        ids = _load_support_steamids()
        ids.add(steam_id)
        _SUPPORT_FILE.parent.mkdir(parents=True, exist_ok=True)
        _SUPPORT_FILE.write_text(json.dumps(sorted(ids), indent=2, ensure_ascii=False), encoding="utf-8")

    _invalidate_support_steamids_cache()
    _log("support_staff_added", steam_id=steam_id, by=_steam_id_from_session())
    return jsonify({"ok": True})


@app.route("/api/admin/support-staff/<steam_id>", methods=["DELETE"])
@admin_required
def admin_remove_support_staff(steam_id: str):
    steam_id = steam_id.strip()
    if not _is_valid_steamid64(steam_id):
        return jsonify({"ok": False, "error": "SteamID64 inválido"}), 400

    if _db_ready():
        db = _SessionLocal()
        try:
            db.query(ShopSupport).filter(ShopSupport.steam_id == steam_id).delete()
            db.commit()
        finally:
            _release_db_session(db)
    else:
        ids = _load_support_steamids()
        ids.discard(steam_id)
        _SUPPORT_FILE.write_text(json.dumps(sorted(ids), indent=2, ensure_ascii=False), encoding="utf-8")

    _invalidate_support_steamids_cache()
    _log("support_staff_removed", steam_id=steam_id, by=_steam_id_from_session())
    return jsonify({"ok": True})


from market_routes import register_market_routes

register_market_routes(
    app,
    db_ready=_db_ready,
    session_factory=_db_session_factory,
    read_shop_config=_read_shop_config,
    load_settings=_load_settings,
    admin_required=admin_required,
    login_required=login_required,
    api_key_required=api_key_required,
    steam_id_from_session=_steam_id_from_session,
    audit_event=_audit_event,
    limiter=limiter,
)

from resource_vitrine_routes import register_resource_vitrine_routes

register_resource_vitrine_routes(
    app,
    db_ready=_db_ready,
    session_factory=_db_session_factory,
    admin_required=admin_required,
    login_required=login_required,
    api_key_required=api_key_required,
    steam_id_from_session=_steam_id_from_session,
    audit_event=_audit_event,
    limiter=limiter,
)

from ticket_routes import register_ticket_routes

_TICKET_UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
register_ticket_routes(
    app,
    db_ready=_db_ready,
    session_factory=_db_session_factory,
    login_required=login_required,
    admin_required=admin_required,
    ticket_staff_required=ticket_staff_required,
    steam_id_from_session=_steam_id_from_session,
    is_admin_steamid=_is_admin_steamid,
    can_manage_tickets=_can_manage_tickets,
    resolve_display_name=lambda sid: _resolve_player_display_name(sid),
    regulamento_guard=_guard_regulamento_accepted,
    uploads_dir=_TICKET_UPLOADS_DIR,
    limiter=limiter,
    api_key_required=api_key_required,
    load_settings=_load_settings,
    save_settings=_save_settings,
)

from player_monitoring_routes import register_player_monitoring_routes

register_player_monitoring_routes(
    app,
    db_ready=_db_ready,
    session_factory=_db_session_factory,
    api_key_required=api_key_required,
    ticket_staff_required=ticket_staff_required,
    limiter=limiter,
)

from system_status_center import register_system_status_routes

register_system_status_routes(
    app,
    db_ready=_db_ready,
    engine_getter=lambda: _ENGINE,
    admin_required=admin_required,
    api_key_required=api_key_required,
    actor_getter=lambda: _steam_id_from_session(),
    load_servers=lambda: _load_servers(decrypt_secrets=False),
    runtime_statuses=get_all_statuses,
    limiter=limiter,
)
app.config["ARKLAND_RELEASE"] = _get_project_release()

from regulamento_service import register_regulamento_routes

register_regulamento_routes(
    app,
    login_required=login_required,
    db_ready=_db_ready,
    session_factory=_db_session_factory,
    steam_id_from_session=_steam_id_from_session,
    store_user_model=StoreUser,
    audit_fn=_audit_event,
)

from notification_routes import register_notification_routes

register_notification_routes(
    app,
    db_ready=_db_ready,
    session_factory=_db_session_factory,
    login_required=login_required,
    steam_id_from_session=_steam_id_from_session,
    limiter=limiter,
)

from poll_routes import register_poll_routes
from notification_service import create_notification as _create_user_notification

register_poll_routes(
    app,
    db_ready=_db_ready,
    session_factory=_db_session_factory,
    login_required=login_required,
    admin_required=admin_required,
    steam_id_from_session=_steam_id_from_session,
    limiter=limiter,
    create_notification=_create_user_notification,
)

from suggestion_routes import register_suggestion_routes

register_suggestion_routes(
    app,
    db_ready=_db_ready,
    session_factory=_db_session_factory,
    login_required=login_required,
    admin_required=admin_required,
    steam_id_from_session=_steam_id_from_session,
    regulamento_guard=_guard_regulamento_accepted,
    limiter=limiter,
)

from season_pass_config import configure_season_pass
from season_pass_routes import register_season_pass_routes
from season_pass_service import configure_engine as configure_season_pass_engine


def _season_pass_queue_catalog_order(
    db: Any,
    *,
    steam_id: str,
    item_type: str,
    item_id: str,
    amount: int,
    original_order_id: str,
) -> str:
    """Cria pedido PENDENTE na mesma sessão (fila plugin CustomShop)."""
    idem = str(original_order_id or "").strip()
    if not idem:
        raise ValueError("original_order_id obrigatório")
    # Kits do Pass ignoram DefaultAmount (mesmo padrão lottery/admin).
    # Lookup cobre ambas as formas — evita duplicar se o prefixo mudar.
    skip_key = f"__admin_skip_kit_limit__|{idem}"
    existing = db.execute(
        text(
            "SELECT order_id FROM orders "
            "WHERE original_order_id = :a OR original_order_id = :b LIMIT 1"
        ),
        {"a": idem, "b": skip_key},
    ).fetchone()
    if existing:
        return str(existing[0])
    resolved = _resolve_catalog_item_id(item_type, item_id)
    # Bloqueia claim com SKU fantasma: toast OK + /shop GiveItem fail.
    entry = _catalog_entry(item_type or "shop", resolved)
    if not entry:
        kind = "kit" if item_type == "kit" else "item/dino"
        raise ValueError(
            f"sku_missing: {kind} «{item_id}» (resolvido «{resolved}») "
            "não existe no catálogo web — preenche o ID correcto no admin "
            "SeasonLand ou sincroniza o config.json."
        )
    order_id = str(uuid.uuid4())
    now = _now()
    server_id = str(_load_settings().get("server_id", "default"))
    original = skip_key if item_type == "kit" else idem
    order = Order(
        order_id=order_id,
        steam_id=str(steam_id),
        server_id=server_id,
        item_type=item_type or "shop",
        item_id=resolved,
        amount=max(1, int(amount)),
        points_spent=0,
        status="PENDENTE",
        original_order_id=original,
        created_at=now,
        updated_at=now,
    )
    db.add(order)
    db.flush()
    _invalidate_pending_delivery_cache(str(steam_id))
    return order_id


def _season_pass_reset_order_to_pending(db: Any, order_id: str) -> None:
    """Espelha admin_resend_order — reabre fila /shop sem novo débito."""
    order = (
        db.query(Order)
        .filter(Order.order_id == str(order_id))
        .with_for_update()
        .first()
    )
    if not order:
        raise ValueError(f"Pedido não encontrado: {order_id}")
    _close_order_disputes(db, str(order_id))
    order.status = "PENDENTE"
    order.contested = False
    order.last_error = None
    order.retry_count = 0
    order.updated_at = _now()
    _invalidate_pending_delivery_cache(str(order.steam_id))


def _season_pass_grant_license(
    db: Any,
    steam_id: str,
    group: str,
    days: int,
    *,
    source: str = "",
) -> dict[str, Any]:
    _apply_entitlement_grant_tx(
        db,
        str(steam_id),
        str(group),
        int(days),
        source=source or "season_pass",
        notes="season_pass_claim",
    )
    return _license_perm_sync_spec(str(steam_id), str(group), int(days))


def _season_pass_sync_license_permissions(steam_id: str, group: str, days: int) -> None:
    try:
        _sync_license_permissions_all_servers(
            str(steam_id), str(group), grant=True, days=int(days), rcon_async=True,
        )
    except Exception as exc:
        log.warning("Season Pass license permission sync: %s", exc)


def _season_pass_license_catalog_price(group: str) -> int:
    """Preço Â de catálogo da licença (30d) para opção fallback no claim."""
    for opt in _catalog_license_options():
        if str(opt.get("group") or "") == str(group):
            entry = _catalog_entry("shop", str(opt.get("item_id") or ""))
            if entry:
                return int(entry.get("Price", 0) or 0)
    # Fallback: procura licenca_{group}
    key = f"licenca_{str(group).lower()}"
    entry = _catalog_entry("shop", key)
    if entry:
        return int(entry.get("Price", 0) or 0)
    return 0


def _season_pass_credit_arkbank(
    db: Any,
    *,
    steam_id: str,
    amount: int,
    season_id: str,
    commit: bool = False,
) -> dict[str, Any]:
    from arkbank_service import credit_season_pass_premium, ensure_arkbank_schema

    ensure_arkbank_schema(db.get_bind())
    return credit_season_pass_premium(
        db,
        steam_id=steam_id,
        amount=amount,
        season_id=season_id,
        commit=commit,
    )


configure_season_pass(
    config_file=_SEASON_PASS_CONFIG_FILE,
    claims_file=_SEASON_PASS_CLAIMS_FILE,
)
configure_season_pass_engine(
    subtract_points_tx=_subtract_player_points_tx,
    add_points_tx=_add_player_points_tx,
    credit_arkbank_premium=_season_pass_credit_arkbank,
    queue_catalog_order=_season_pass_queue_catalog_order,
    reset_order_to_pending=_season_pass_reset_order_to_pending,
    grant_license=_season_pass_grant_license,
    sync_license_permissions=_season_pass_sync_license_permissions,
    get_entitlements=_get_player_entitlements,
    license_catalog_price=_season_pass_license_catalog_price,
    audit_event=_audit_event,
    catalog_entry_exists=lambda item_type, item_id: bool(
        _catalog_entry(str(item_type or "shop"), str(item_id or ""))
    ),
)
register_season_pass_routes(
    app,
    db_ready=_db_ready,
    login_required=login_required,
    admin_required=admin_required,
    steam_id_from_session=_steam_id_from_session,
    session_factory=_db_session_factory,
    release_session=_release_db_session,
    limiter=limiter,
)

from media_routes import register_media_routes

register_media_routes(
    app,
    db_ready=_db_ready,
    session_factory=_db_session_factory,
    admin_required=admin_required,
    steam_id_from_session=_steam_id_from_session,
    limiter=limiter,
)

from home_notice_routes import register_home_notice_routes
from home_notice_service import configure_home_cards

_HOME_CARD_UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
configure_home_cards(uploads_dir=_HOME_CARD_UPLOADS_DIR)

register_home_notice_routes(
    app,
    db_ready=_db_ready,
    session_factory=_db_session_factory,
    admin_required=admin_required,
    steam_id_from_session=_steam_id_from_session,
    limiter=limiter,
    invalidate_home_cache=_invalidate_public_home_cache,
)

from lottery_routes import register_lottery_routes
from lottery_service import configure_lottery


def _lottery_resolve_catalog_prize(kind: str, item_id: str) -> dict[str, Any] | None:
    kind = str(kind or "").strip().lower()
    item_id = str(item_id or "").strip()
    if not item_id:
        return None
    if kind == "kit":
        resolved = _resolve_catalog_item_id("kit", item_id)
        entry = _catalog_entry("kit", resolved)
        if not entry:
            return None
        return {
            "kind": "kit",
            "item_id": resolved,
            "label": str(entry.get("Description") or entry.get("Name") or resolved),
            "amber_price": max(0, int(entry.get("Price", 0) or 0)),
        }
    if kind == "license":
        resolved = _resolve_catalog_item_id("shop", item_id)
        entry = _catalog_entry("shop", resolved)
        if not entry or not _is_catalog_license_item(entry, resolved):
            return None
        lic = _get_license_grant(entry, resolved)
        if not lic:
            return None
        group = str(lic.get("group") or lic.get("Group") or "")
        amber_price = max(0, int(entry.get("Price", 0) or 0))
        if amber_price <= 0 and group:
            try:
                from season_pass_service import license_catalog_amber
                amber_price = license_catalog_amber(group)
            except Exception:
                amber_price = 0
        return {
            "kind": "license",
            "item_id": resolved,
            "label": str(entry.get("Description") or entry.get("Name") or resolved),
            "group": group,
            "days": int(lic.get("Days", 30) or 30),
            "amber_price": amber_price,
        }
    return None


def _lottery_prize_options() -> dict[str, Any]:
    """Lista kits e licenças do catálogo CustomShop para o admin do sorteio."""
    kits: list[dict[str, Any]] = []
    licenses: list[dict[str, Any]] = []
    errors: list[str] = []
    try:
        kits = [
            {"item_id": k["kit_id"], "label": k["label"], "kind": "kit"}
            for k in _catalog_kit_options()
        ]
    except Exception as exc:
        _log("lottery_prize_options_kits_failed", error=str(exc))
        errors.append(f"kits:{exc}")
    try:
        licenses = [
            {
                "item_id": x["item_id"],
                "label": x["label"],
                "kind": "license",
                "group": x.get("group"),
                "days": x.get("days"),
            }
            for x in _catalog_license_options()
        ]
    except Exception as exc:
        _log("lottery_prize_options_licenses_failed", error=str(exc))
        errors.append(f"licenses:{exc}")
    out: dict[str, Any] = {"kits": kits, "licenses": licenses}
    if errors:
        out["errors"] = errors
    return out


def _lottery_deliver_catalog_prize(
    db: Any,
    steam_id: str,
    prize: dict[str, Any],
    *,
    campaign_id: int,
    winning_number: int,
) -> dict[str, Any]:
    """Cria pedido PENDENTE (fila da loja) e activa entitlement de licença se aplicável."""
    kind = str(prize.get("kind") or "").strip().lower()
    item_id = str(prize.get("item_id") or "").strip()
    amount = max(1, int(prize.get("amount") or 1))
    if kind not in ("kit", "license") or not item_id:
        raise ValueError("invalid_catalog_prize")
    item_type = "kit" if kind == "kit" else "shop"
    resolved = _resolve_catalog_item_id(item_type, item_id)
    idem = f"lottery:catalog:{int(campaign_id)}:{int(winning_number)}:{resolved}"
    order_id = str(uuid.uuid4())
    now = _now()
    server_id = str(_load_settings().get("server_id", "default"))
    # Kits de prémio ignoram DefaultAmount (mesmo padrão que entrega admin)
    original = idem if kind == "license" else f"__admin_skip_kit_limit__|{idem}"
    existing = db.execute(
        text(
            "SELECT order_id FROM orders "
            "WHERE original_order_id = :a OR original_order_id = :b LIMIT 1"
        ),
        {"a": idem, "b": f"__admin_skip_kit_limit__|{idem}"},
    ).fetchone()
    if existing:
        return {
            "order_id": str(existing[0]),
            "item_id": resolved,
            "kind": kind,
            "skipped": True,
        }
    order = Order(
        order_id=order_id,
        steam_id=str(steam_id),
        server_id=server_id,
        item_type=item_type,
        item_id=resolved,
        amount=amount,
        points_spent=0,
        status="PENDENTE",
        original_order_id=original,
        created_at=now,
        updated_at=now,
    )
    db.add(order)
    db.flush()
    result: dict[str, Any] = {
        "order_id": order_id,
        "item_id": resolved,
        "kind": kind,
        "amount": amount,
    }
    if kind == "license":
        entry = _catalog_entry("shop", resolved)
        lic = _get_license_grant(entry, resolved) if entry else None
        if not lic:
            raise ValueError(f"license_grant_missing:{resolved}")
        days = int(lic.get("Days", 30) or 30)
        group = str(lic["Group"])
        _apply_entitlement_grant_tx(
            db,
            str(steam_id),
            group,
            days,
            source=order_id,
            notes=f"lottery:{resolved}",
        )
        result["license_group"] = group
        result["license_days"] = days
    _invalidate_pending_delivery_cache(str(steam_id))
    _log(
        "lottery_catalog_prize_queued",
        order_id=order_id,
        steam_id=str(steam_id),
        item_id=resolved,
        kind=kind,
        campaign_id=int(campaign_id),
        winning_number=int(winning_number),
    )
    return result


def _lottery_sync_license_permissions(steam_id: str, group: str, days: int) -> Any:
    return _sync_license_permissions_all_servers(
        str(steam_id), str(group), grant=True, days=int(days), rcon_async=True,
    )


@app.route("/api/admin/arkbank", methods=["GET"])
@admin_required
def admin_arkbank_summary():
    """Saldo, totais in/out e breakdown da tesouraria ARKBANK."""
    if (err := _require_db()) is not None:
        return err
    days = request.args.get("days", 7, type=int) or 7
    db = _SessionLocal()
    try:
        from arkbank_service import ensure_arkbank_schema, summary as arkbank_summary

        ensure_arkbank_schema(db.get_bind())
        data = arkbank_summary(db, days=days)
        return jsonify({"ok": True, **data})
    except Exception as exc:
        _log_error("admin_arkbank_summary", error=str(exc))
        return jsonify({"ok": False, "error": str(exc)}), 500
    finally:
        _release_db_session(db)


@app.route("/api/admin/arkbank/transactions", methods=["GET"])
@admin_required
def admin_arkbank_transactions():
    """Extrato recente do ARKBANK (filtros: steam_id, date_from, date_to, tx_type)."""
    if (err := _require_db()) is not None:
        return err
    limit = request.args.get("limit", 10, type=int) or 10
    offset = request.args.get("offset", 0, type=int) or 0
    tx_type = (request.args.get("tx_type") or "").strip() or None
    steam_id = (request.args.get("steam_id") or "").strip() or None
    date_from = (request.args.get("date_from") or "").strip() or None
    date_to = (request.args.get("date_to") or "").strip() or None
    db = _SessionLocal()
    try:
        from arkbank_service import ensure_arkbank_schema, get_balance, list_transactions

        ensure_arkbank_schema(db.get_bind())
        txs = list_transactions(
            db,
            limit=limit,
            offset=offset,
            tx_type=tx_type,
            steam_id=steam_id,
            date_from=date_from,
            date_to=date_to,
        )
        return jsonify({
            "ok": True,
            "balance": get_balance(db),
            "transactions": txs,
            "limit": limit,
            "offset": offset,
            "filters": {
                "steam_id": steam_id,
                "date_from": date_from,
                "date_to": date_to,
                "tx_type": tx_type,
            },
        })
    except Exception as exc:
        _log_error("admin_arkbank_transactions", error=str(exc))
        return jsonify({"ok": False, "error": str(exc)}), 500
    finally:
        _release_db_session(db)


@app.route("/api/admin/arkbank/adjust", methods=["POST"])
@admin_required
def admin_arkbank_adjust():
    """Top-up / correção manual com motivo obrigatório."""
    if (err := _require_db()) is not None:
        return err
    admin_id = str(_steam_id_from_session())
    body = request.get_json(force=True, silent=True) or {}
    try:
        amount = int(body.get("amount") or 0)
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "amount inválido"}), 400
    reason = str(body.get("reason") or "").strip()
    if not reason:
        return jsonify({"ok": False, "error": "Motivo obrigatório"}), 400
    if amount == 0:
        return jsonify({"ok": False, "error": "amount não pode ser zero"}), 400
    db = _SessionLocal()
    try:
        from arkbank_service import admin_adjust, ensure_arkbank_schema

        ensure_arkbank_schema(db.get_bind())
        result = admin_adjust(
            db,
            amount=amount,
            admin_steam_id=admin_id,
            reason=reason,
            commit=True,
        )
        _audit_event(
            "arkbank_admin_adjust",
            actor_type="admin",
            actor_steam_id=admin_id,
            amount=amount,
            message=reason[:200],
            balance_after=result.get("balance_after"),
        )
        return jsonify({"ok": True, **{k: v for k, v in result.items() if k != "metadata"}})
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    except Exception as exc:
        db.rollback()
        _log_error("admin_arkbank_adjust", error=str(exc))
        return jsonify({"ok": False, "error": str(exc)}), 500
    finally:
        _release_db_session(db)


configure_lottery(
    credit_fn=_add_player_points_tx,
    debit_fn=_subtract_player_points_tx,
    settings_fn=_load_settings,
    save_settings_fn=_save_settings,
    resolve_catalog_prize_fn=_lottery_resolve_catalog_prize,
    deliver_catalog_prize_fn=_lottery_deliver_catalog_prize,
    prize_options_fn=_lottery_prize_options,
    sync_license_permissions_fn=_lottery_sync_license_permissions,
)
register_lottery_routes(
    app,
    db_ready=_db_ready,
    session_factory=_db_session_factory,
    login_required=login_required,
    admin_required=admin_required,
    steam_id_from_session=_steam_id_from_session,
    limiter=limiter,
)

from custom_dino_routes import register_custom_dino_routes
from custom_dino_service import configure_custom_dino

configure_custom_dino(settings_fn=_load_settings)
register_custom_dino_routes(
    app,
    db_ready=_db_ready,
    session_factory=_db_session_factory,
    admin_required=admin_required,
    login_required=login_required,
    api_key_required=api_key_required,
    steam_id_from_session=_steam_id_from_session,
    load_settings=_load_settings,
    is_valid_steamid64=_is_valid_steamid64,
    audit_event=_audit_event,
    get_server_id=lambda: str(_load_settings().get("server_id", "default")),
    limiter=limiter,
)

from dino_order_routes import register_dino_order_routes
from dino_order_service import configure_dino_order
from dino_order_showcase_service import configure_dino_order_showcase
from dino_order_vitrine_service import configure_dino_order_vitrine

configure_dino_order_showcase(
    showcases_file=_ENCOMENDA_SHOWCASE_FILE,
    uploads_dir=_ENCOMENDA_SHOWCASE_UPLOADS_DIR,
)
configure_dino_order_vitrine(vitrine_file=_ENCOMENDA_VITRINE_FILE)
configure_dino_order(
    settings_fn=_load_settings,
    debit_fn=_subtract_player_points_tx,
    credit_fn=_add_player_points_tx,
    get_player_points_fn=_get_player_points,
)
register_dino_order_routes(
    app,
    db_ready=_db_ready,
    session_factory=_db_session_factory,
    login_required=login_required,
    admin_required=admin_required,
    steam_id_from_session=_steam_id_from_session,
    guard_player_commerce=_guard_player_commerce,
    audit_event=_audit_event,
    get_server_id=lambda: str(_load_settings().get("server_id", "default")),
    limiter=limiter,
)

from ticket_notify import configure_ticket_notify

configure_ticket_notify(load_settings=_load_settings)

# Ã¢â€â‚¬Ã¢â€â‚¬ ?rea de Tribo Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬
from tribe_routes import register_tribe_routes

register_tribe_routes(
    app,
    db_ready=_db_ready,
    session_factory=_db_session_factory,
    login_required=login_required,
    admin_required=admin_required,
    api_key_required=api_key_required,
    steam_id_from_session=_steam_id_from_session,
    is_admin_steamid=_is_admin_steamid,
    limiter=limiter,
    trigger_tribe_sync_rcon=_enqueue_tribe_sync_rcon,
    load_servers=_load_servers,
)

# Ã¢â€â‚¬Ã¢â€â‚¬ Modo Equipe (substitui Tribo na UI jogador; flag teams_enabled, default on) Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬
from chat_arkland_routes import register_chat_arkland_routes
from sqlalchemy import select


def _chat_discord_identity(db: Any, discord_user_id: str) -> dict[str, Any] | None:
    links = db.execute(select(SupportTicketDiscordLink.steam_id).where(
        SupportTicketDiscordLink.discord_user_id == discord_user_id).limit(2)).all()
    if len(links) != 1:
        return None  # Vínculo ausente ou ambíguo nunca concede uma identidade/cargo.
    steam = str(links[0][0])
    groups = ["Default"]
    try:
        from src.permission_entitlements_sync import read_active_player_groups
        groups = read_active_player_groups(_ACTIVE_DATABASE_URL or _DATABASE_URL, steam)
    except Exception as failure:
        log.warning("Grupos do Chat Arkland não confirmados (%s)", type(failure).__name__)
    user = db.get(StoreUser, steam)
    return {"steam_id": steam, "groups": groups, "steam_name": user.steam_persona if user else ""}


from structure_limits_control import register_structure_limits_control

def _structure_limits_reload(server, observed):
    settings = _load_settings()
    if server.get("rcon_enabled") is False:
        raise ValueError("RCON desativado neste servidor.")
    password = sanitize_rcon_password(str(server.get("rcon_password") or settings.get("rcon_password") or ""))
    port = int(server.get("rcon_port") or settings.get("rcon_port") or 27020)
    if not password or not 0 < port < 65536:
        raise ValueError("Configure o RCON deste servidor antes de recarregar.")
    host = None
    for candidate in _rcon_hosts_to_try(server, settings):
        try:
            before = json.loads(_rcon_command(candidate, port, password, "StructureLimits.Status", connect_retries=1))
            if before.get("run_id") != observed.get("run_id") or before.get("canonical_instance_path") != observed.get("canonical_instance_path"):
                raise ValueError("O destino RCON não corresponde ao inventário selecionado.")
            host = candidate
            break
        except ValueError:
            raise
        except Exception:
            continue
    if not host:
        raise ValueError("Não foi possível confirmar o plugin por RCON; nenhuma recarga foi enviada.")
    def send(command):
        return _rcon_command(host, port, password, command, connect_retries=1)
    if not before.get("capabilities", {}).get("configuration_reload"):
        raise ValueError("Esta versão do plugin ainda não oferece StructureLimits.Reload. Atualize a DLL uma vez antes de usar a recarga de configuração.")
    # Never retry a mutation after an uncertain transport outcome.
    try:
        accepted = json.loads(send("StructureLimits.Reload"))
        if not accepted.get("accepted"):
            return {"state": "failed", "error": str(accepted.get("error") or "Pedido recusado pelo plugin.")}
        for _ in range(32):
            time.sleep(0.25)
            after = json.loads(send("StructureLimits.Status"))
            if after.get("run_id") != before["run_id"]:
                raise RuntimeError("runtime_changed")
            result = after.get("configuration_reload", {})
            if result.get("request_id") != accepted.get("request_id"):
                raise RuntimeError("request_changed")
            if result.get("state") == "failed":
                return {"state": "failed", "error": str(result.get("error") or "Configuração rejeitada pelo plugin.")}
            if result.get("state") == "applied" and after.get("runtime_healthy") and after.get("journal_healthy"):
                return {**{k: after.get(k) for k in ("run_id", "plugin_version", "runtime_healthy", "journal_healthy", "complete_inventory", "enforcement", "configuration")}, "state": "applied"}
        raise RuntimeError("confirmation_timeout")
    except Exception:
        raise ValueError("A recarga foi iniciada, mas o resultado não foi confirmado. Não repita: confira o estado do plugin por RCON antes de outra tentativa.") from None

def _structure_limits_membership(server, steam_id):
    if not _db_ready():
        return None
    with _db_session_factory() as db:
        row = db.execute(text("""
            SELECT tribe_id, tribe_name, seen_at, source FROM (
              SELECT tribe_id, tribe_name, captured_at AS seen_at, 'presence' AS source
              FROM tribe_presences WHERE server_id=:server AND steam_id=:steam
              UNION ALL
              SELECT tribe_id, tribe_name, COALESCE(last_seen_at, updated_at) AS seen_at, 'member_sync' AS source
              FROM tribe_members WHERE server_id=:server AND steam_id=:steam
            ) memberships ORDER BY seen_at DESC LIMIT 1
        """), {"server": str(server["server_id"]), "steam": steam_id}).mappings().first()
        if not row:
            return None
        return {"tribe_id": str(int(row["tribe_id"])) if row["tribe_id"] and int(row["tribe_id"]) > 0 else "", "tribe_name": row["tribe_name"] or "", "seen_at": str(row["seen_at"]), "source": row["source"]}

register_structure_limits_control(
    app, state_path=lambda: _STATE_FILE.with_name("structure_limits_control.json"),
    load_servers=lambda: _resolve_rcon_reload_targets(_load_settings()),
    login_required=login_required, admin_required=admin_required,
    actor_getter=_steam_id_from_session, limiter=limiter,
    rcon_reload=_structure_limits_reload,
    membership_lookup=_structure_limits_membership,
)

def _chat_license_listing(db, steam_ids):
    from src.permission_entitlements_sync import read_active_player_license_listing
    return read_active_player_license_listing(_ACTIVE_DATABASE_URL or _DATABASE_URL, steam_ids)

register_chat_arkland_routes(
    app, db_ready=_db_ready, session_factory=_db_session_factory, engine_getter=lambda: _ENGINE,
    load_servers=_load_servers, admin_required=admin_required, api_key_required=api_key_required,
    actor_getter=_steam_id_from_session,
    license_provider=lambda db, ids: _get_player_entitlements_batch(db, ids, allow_ddl=False),
    license_listing_provider=_chat_license_listing,
    license_catalog=_catalog_license_options, discord_identity=_chat_discord_identity,
    load_settings=_load_settings, limiter=limiter, bootstrap_key=lambda: _ARKSHOP_API_KEY,
    public_url=_shop_public_base_url,
)

from team_routes import register_team_routes
from team_service import configure_team_service

configure_team_service(
    settings_fn=_load_settings,
    subtract_points_tx=_subtract_player_points_tx,
    add_points_tx=_add_player_points_tx,
    audit_event=_audit_event,
)
register_team_routes(
    app,
    db_ready=_db_ready,
    session_factory=_db_session_factory,
    login_required=login_required,
    admin_required=admin_required,
    api_key_required=api_key_required,
    steam_id_from_session=_steam_id_from_session,
    is_admin_steamid=_is_admin_steamid,
    limiter=limiter,
)

# Ã¢â€â‚¬Ã¢â€â‚¬ ArkEventHunt (Mode A MVP — caça de evento nas páginas Equipes) Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬
from event_hunt_routes import register_event_hunt_routes
from event_hunt_service import configure_event_hunt_service

configure_event_hunt_service(
    settings_fn=_load_settings,
    add_points_tx=_add_player_points_tx,
    audit_event=_audit_event,
)
register_event_hunt_routes(
    app,
    db_ready=_db_ready,
    session_factory=_db_session_factory,
    login_required=login_required,
    admin_required=admin_required,
    api_key_required=api_key_required,
    steam_id_from_session=_steam_id_from_session,
    is_admin_steamid=_is_admin_steamid,
    limiter=limiter,
)

from plugin_debug_routes import register_plugin_debug_routes

register_plugin_debug_routes(
    app,
    db_ready=_db_ready,
    session_factory=_db_session_factory,
    admin_required=admin_required,
    api_key_required=api_key_required,
)

from blueprint_index_routes import register_blueprint_index_routes

register_blueprint_index_routes(
    app,
    db_ready=_db_ready,
    session_factory=_db_session_factory,
    admin_required=admin_required,
)

from diagnostics_routes import register_diagnostics_routes

register_diagnostics_routes(
    app,
    api_key_required=api_key_required,
    admin_required=admin_required,
    limiter=limiter,
    data_dir=_DATA_DIR,
)

from client_error_routes import register_client_error_routes


def _client_error_plugin_versions() -> dict[str, Any]:
    """Return last reported plugin versions for the player's current ARK server."""
    steam_id = _steam_id_from_session()
    if not steam_id or not _db_ready():
        return {}
    db = _db_session_factory()
    try:
        farm_state = db.get(FarmPlayerState, steam_id)
        server_id = str(farm_state.server_id or "").strip() if farm_state else ""
        if not server_id:
            return {}

        versions: dict[str, Any] = {"server_id": server_id, "plugins": {}}
        if farm_state and farm_state.plugin_version:
            versions["plugins"]["FazendaRecursos"] = {
                "version": str(farm_state.plugin_version)[:32],
                "last_seen": farm_state.updated_at.isoformat() if farm_state.updated_at else None,
                "source": "farm_sync",
            }
        try:
            rows = db.execute(text(
                "SELECT plugin, plugin_version, created_at FROM arkland_plugin_debug "
                "WHERE server_id=:server_id AND plugin_version<>'' "
                "ORDER BY created_at DESC LIMIT 200"
            ), {"server_id": server_id}).mappings().all()
            for row in rows:
                plugin = str(row.get("plugin") or "").strip()[:32]
                version = str(row.get("plugin_version") or "").strip()[:32]
                if not plugin or not version or plugin in versions["plugins"]:
                    continue
                last_seen = row.get("created_at")
                versions["plugins"][plugin] = {
                    "version": version,
                    "last_seen": last_seen.isoformat() if hasattr(last_seen, "isoformat") else str(last_seen or ""),
                    "source": "plugin_debug",
                }
        except Exception:
            # This table is optional on older servers; keep any Farm version we have.
            log.debug("Could not read plugin version telemetry for client error", exc_info=True)
        return versions if versions["plugins"] else {}
    except Exception:
        log.debug("Could not resolve player server for client error plugin versions", exc_info=True)
        return {}
    finally:
        try:
            db.close()
        except Exception:
            pass

register_client_error_routes(
    app,
    admin_required=admin_required,
    limiter=limiter,
    data_dir=_DATA_DIR,
    get_plugin_versions=_client_error_plugin_versions,
)

from discord_engagement_routes import register_discord_engagement_routes

register_discord_engagement_routes(
    app,
    db_ready=_db_ready,
    session_factory=_db_session_factory,
    api_key_required=api_key_required,
    admin_required=admin_required,
    load_settings=_load_settings,
    add_points_tx=_add_player_points_tx,
    limiter=limiter,
)

from lumo_routes import register_lumo_routes


def _lumo_source_provider(source: str) -> dict[str, Any]:
    """Fontes internas oficiais para respostas do Gateway e modo de teste."""
    if source == 'game_audience':
        try:
            from functools import partial
            from chat_arkland_routes import get_chat_service
            from lumo_audience import game_audience_snapshot, query_game_server
            service = get_chat_service()
            if service is None or not _db_ready():
                return {'ok': False}
            targets = service.announcement_targets()
            # Resolve credentials afresh, using the same permanent server IDs.
            servers = {str(server.get('server_id') or ''): server for server in _load_servers() if isinstance(server, dict)}
            targets = [servers.get(str(server.get('server_id') or ''), server) for server in targets]
            query = partial(query_game_server, settings=_get_server_settings, hosts=_rcon_hosts_to_try,
                            sanitize=sanitize_rcon_password, execute=_rcon_command, parse=_parse_agent_list_players)
            return game_audience_snapshot(targets, query)
        except Exception as exc:
            log.warning('Lumo: verificação de presença indisponível (%s)', type(exc).__name__)
            return {'ok': False}
    if source == "season":
        try:
            if not _SEASON_PASS_CONFIG_FILE.is_file():
                return {"ok": True, "season": {"status": "inactive", "name": "SeasonLand"}}
            import season_pass_config
            from season_pass_service import season_public
            return {"ok": True, "season": season_public(season_pass_config.load_config())}
        except Exception as exc:
            log.warning("Lumo: consulta interna da SeasonLand falhou (%s)", type(exc).__name__)
            return {"ok": False}
    if source == "status":
        if not _db_ready() or _ENGINE is None:
            return {"ok": False}
        try:
            from system_status_center import lumo_status_snapshot

            return lumo_status_snapshot(
                _ENGINE,
                servers=_load_servers(decrypt_secrets=False),
                runtime_statuses=get_all_statuses(max_age_s=0),
            )
        except Exception as exc:
            log.warning("Lumo: consulta da central de status falhou (%s)", type(exc).__name__)
            return {"ok": False}
    if not _db_ready():
        return {"ok": False}
    if source == "betland":
        db = _db_session_factory()
        try:
            from lottery_service import get_public_current
            return get_public_current(db)
        except Exception as exc:
            db.rollback()
            log.warning("Lumo: consulta interna do Bet Land falhou (%s)", type(exc).__name__)
            return {"ok": False}
        finally:
            db.close()
    if source == "polls":
        db = _db_session_factory()
        try:
            from poll_service import list_polls_public
            polls = list_polls_public(db, include_closed=False, limit=50)
            return {"ok": True, "polls": [poll for poll in polls if poll.get("is_open")]}
        except Exception as exc:
            db.rollback()
            log.warning("Lumo: consulta interna de votações falhou (%s)", type(exc).__name__)
            return {"ok": False, "polls": []}
        finally:
            db.close()
    if source == "licenses":
        try:
            data = _read_shop_config()
            items = _catalog_item_map(data)
            output = []
            seen_groups: set[str] = set()
            for item_id, entry in items.items():
                if not isinstance(entry, dict) or not _is_catalog_license_item(entry, str(item_id)):
                    continue
                group = _catalog_license_group(entry, str(item_id))
                if not group or group in seen_groups:
                    continue
                seen_groups.add(group)
                output.append({
                    "item_id": str(item_id),
                    "group": group,
                    "label": str(entry.get("Description") or entry.get("Name") or group),
                    "aliases": [str(item_id), group, str(entry.get("Name") or "")],
                    "days": _catalog_license_days(entry, str(item_id)),
                    "price_amber": max(0, int(_catalog_price(entry, 1))),
                    "bonus_per_cycle": _timed_points_bonus_for_group(group),
                })
            output.sort(key=lambda item: str(item["label"]).casefold())
            return {"ok": True, "licenses": output}
        except Exception as exc:
            log.warning("Lumo: catálogo interno de licenças indisponível (%s)", type(exc).__name__)
            return {"ok": False, "licenses": []}
    return {"ok": False}

register_lumo_routes(
    app,
    admin_required=admin_required,
    limiter=limiter,
    load_settings=_load_settings,
    save_settings=_save_settings,
    get_fernet=_get_lumo_fernet,
    encrypt_value=_encrypt_value,
    audit_event=_audit_event,
    session_factory=_db_session_factory,
    audit_model=AuditEvent,
    idempotency_store=_idempotency_store,
    now=_now,
    get_admin_id=_steam_id_from_session,
    index_view=index,
    db_ready=_db_ready,
    source_provider=_lumo_source_provider,
    uploads_dir=_DATA_DIR / "lumo_uploads",
)

if os.environ.get("ARKSHOP_SKIP_DB_BOOT") != "1":
    # Guard de processo: import duplo (__main__ + app) no mesmo pid não re-dispara boot.
    _boot_env = f"ARKSHOP_DB_BOOT_KICKED_{os.getpid()}"
    if os.environ.get(_boot_env) != "1":
        os.environ[_boot_env] = "1"
        _kick_background_db_init()
        # P0: schedulers NÃO podem depender do 1.º request "real".
        # TEK health usa /api/auth/me (skip list) → chicken-egg sem isto:
        # ENTREGANDO stale / retry PIX / market claims nunca corriam.
        try:
            _start_runtime_workers_once()
        except Exception as _boot_workers_exc:
            log.warning("runtime_workers boot start failed: %s", _boot_workers_exc)

# Espelha o catalog.json configurado para WEBSTORE/config.json.
# Não usa ensure/resolve: esses copiavam a fonte mais rica por cima do mestre.
if os.environ.get("ARKSHOP_SKIP_DB_BOOT") != "1":
    try:
        _boot_settings = _load_settings()
        _boot_master = Path(str(_boot_settings.get("config_path") or _DEFAULT_CONFIG_PATH))
        if _boot_master.is_file():
            push_catalog_to_webstore(_boot_master)
    except Exception as _boot_cat_exc:
        log.warning("push_catalog_to_webstore no boot: %s", _boot_cat_exc)


def _log_boot_snapshot() -> None:
    """Uma linha no boot: config_path, contagens, pool, threads."""
    try:
        resolved, data, note = _resolve_shop_catalog(persist_healed_path=False)
        norm = _normalize_config_to_web(dict(data or {}))
        items_n, kits_n = _catalog_shop_counts(norm)
        pool_size = resolve_pool_settings()["pool_size"]
        http_cfg = _resolve_http_threads(pool_size=pool_size)
        from db_pool import max_safe_app_instances, pool_peak_connections

        peak = pool_peak_connections()
        safe_n = max_safe_app_instances()
        _log(
            "boot_snapshot",
            pid=os.getpid(),
            config_path=str(resolved),
            config_exists=resolved.is_file(),
            items_count=items_n,
            kits_count=kits_n,
            pool_size=pool_size,
            pool_peak=peak,
            max_safe_instances=safe_n,
            http_threads=http_cfg["threads"],
            http_threads_source=http_cfg["source"],
            log_level=_LOG_LEVEL,
            log_requests=os.environ.get("ARKSHOP_LOG_REQUESTS", "slow"),
            catalog_note=(note or "")[:200] or None,
        )
        if http_cfg.get("source") == "env" and int(http_cfg.get("threads_raw") or 0) > int(
            http_cfg["threads"]
        ):
            log.warning(
                "ARKSHOP_HTTP_THREADS=%s capado a %s (pool_size=%s headroom) — "
                "FORCE=1 esgota o pool com pool_timeout=5s",
                http_cfg.get("threads_raw"),
                http_cfg["threads"],
                pool_size,
            )
        if os.environ.get("ARKSHOP_HTTP_THREADS_CAP_TO_POOL") == "0":
            log.warning(
                "ARKSHOP_HTTP_THREADS_CAP_TO_POOL=0 — threads podem exceder o pool "
                "(QueuePool timeout em 5s sob carga)"
            )
        if os.environ.get("ARKSHOP_BG_INLINE", "").strip().lower() in ("1", "true", "yes"):
            log.warning(
                "ARKSHOP_BG_INLINE está definido — em production é ignorado; "
                "em dev bloqueia HTTP e mata interval workers"
            )
    except Exception as exc:
        log.warning("boot_snapshot indisponível: %s", exc)


try:
    _warn_missing_arkshop_api_key_on_boot()
except RuntimeError:
    raise
except Exception as _api_key_boot_exc:
    log.warning("boot api_key check failed: %s", _api_key_boot_exc)

try:
    _log_boot_snapshot()
except Exception:
    pass

log.info("arkshop_web module loaded pid=%s", os.getpid())

_INSTANCE_LOCK_PATH = _DATA_DIR / "webstore_instance.lock"


def _pid_is_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False
    except Exception:
        return False


def _acquire_webstore_instance_lock() -> bool:
    """Evita duas instâncias Web Store no mesmo host (dobra pools/migrate/workers)."""
    pid = os.getpid()
    try:
        _DATA_DIR.mkdir(parents=True, exist_ok=True)
    except Exception:
        return True
    try:
        if _INSTANCE_LOCK_PATH.is_file():
            raw = _INSTANCE_LOCK_PATH.read_text(encoding="utf-8").strip()
            old_pid = int(raw) if raw.isdigit() else 0
            if old_pid and old_pid != pid and _pid_is_alive(old_pid):
                log.error(
                    "Outra instância Web Store já está ativa (pid=%s). Encerrando pid=%s.",
                    old_pid,
                    pid,
                )
                return False
        _INSTANCE_LOCK_PATH.write_text(str(pid), encoding="utf-8")
        return True
    except Exception as exc:
        log.warning("instance lock indisponível (%s) — continua", exc)
        return True


def _release_webstore_instance_lock() -> None:
    try:
        if _INSTANCE_LOCK_PATH.is_file():
            raw = _INSTANCE_LOCK_PATH.read_text(encoding="utf-8").strip()
            if raw == str(os.getpid()):
                _INSTANCE_LOCK_PATH.unlink(missing_ok=True)
    except Exception:
        pass


if __name__ == "__main__":
    import atexit

    if not _acquire_webstore_instance_lock():
        raise SystemExit(1)
    atexit.register(_release_webstore_instance_lock)
    # O Gateway só inicia quando a administração o habilitou e configurou.
    # O lock de instância já foi obtido, evitando dois processos publicarem anúncios.
    try:
        from lumo_gateway import get_lumo_runtime
        _lumo_runtime = get_lumo_runtime()
        if _lumo_runtime is not None:
            _lumo_ok, _lumo_message = _lumo_runtime.reconfigure()
            log.info("Lumo Gateway boot: %s", _lumo_message)
        atexit.register(lambda: _lumo_runtime.stop() if _lumo_runtime is not None else None)
    except Exception as _lumo_boot_exc:
        log.warning("Lumo Gateway não iniciou no boot (%s)", type(_lumo_boot_exc).__name__)
    port = int(os.environ.get("PORT", "5177"))
    # Fase 5: threads = clamp((CPU×2)+1, 4–8), cap ao pool_size (Fase 1 = 20).
    # Override: ARKSHOP_HTTP_THREADS; FORCE=1 desliga cap; CAP_TO_POOL=0 legado.
    pool_size_cfg = resolve_pool_settings()["pool_size"]
    http_cfg = _resolve_http_threads(pool_size=pool_size_cfg)
    threads = int(http_cfg["threads"])
    channel_timeout = int(http_cfg["channel_timeout"])
    connection_limit = int(http_cfg["connection_limit"])
    log.info(
        "ArkShop Web Manager em http://127.0.0.1:%d "
        "(threads=%s source=%s workers_formula=%s cpus=%s "
        "pool_size=%s channel_timeout=%s connection_limit=%s)",
        port,
        threads,
        http_cfg["source"],
        http_cfg["workers_formula"],
        http_cfg["cpus"],
        pool_size_cfg,
        channel_timeout,
        connection_limit,
    )
    try:
        # Waitress: 1 processo + N threads (sem multi-worker). Werkzeug threaded
        # satura sob RCON/DB lentos e enfileira handlers até timeout no browser.
        try:
            from waitress import serve as _waitress_serve  # pyright: ignore[reportMissingModuleSource]

            log.info("WSGI: waitress (preferred)")
            _waitress_serve(
                app,
                host="0.0.0.0",
                port=port,
                threads=threads,
                channel_timeout=channel_timeout,
                connection_limit=connection_limit,
                backlog=int(http_cfg["backlog"]),
                ident="ARKLAND-WebStore",
            )
        except ImportError:
            log.warning(
                "waitress não instalado — fallback Flask threaded "
                "(pip install waitress recomendado)"
            )
            app.run(host="0.0.0.0", port=port, debug=False, threaded=True)
    except OSError as exc:
        # Porta ocupada: se já há loja a responder, não é crash fatal do TEK.
        err = str(exc).lower()
        if "address already in use" in err or "10048" in err or "apenas uma utilização" in err:
            log.error(
                "Porta %d ocupada — outra instância da Web Store pode já estar a correr. "
                "Pare o processo antigo ou mude a porta no TEK. Detalhe: %s",
                port,
                exc,
            )
        raise
