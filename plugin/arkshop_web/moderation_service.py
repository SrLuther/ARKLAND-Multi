"""Tribe notifications: immutable collection, audited lifecycle and public DTOs.

UTC-naive database timestamps follow the existing webstore convention.
No game-side action or punishment is performed by this module.
"""
from __future__ import annotations

import json
import re
import math
import uuid
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import Column, DateTime, Integer, MetaData, String, Table, Text, select, update
from sqlalchemy.exc import IntegrityError

metadata = MetaData()
notifications = Table(
    "moderation_notifications", metadata,
    Column("id", String(36), primary_key=True),
    Column("snapshot_json", Text, nullable=False),
    Column("status", String(16), nullable=False, index=True),
    Column("theme", String(200), nullable=False, default=""),
    Column("observations", Text, nullable=False, default=""),
    Column("considerations", Text, nullable=False, default=""),
    Column("administrative_measures", Text, nullable=False, default=""),
    Column("deadline", DateTime),
    Column("collected_at", DateTime, nullable=False),
    Column("published_at", DateTime),
    Column("resolved_at", DateTime),
    Column("cancelled_at", DateTime),
    Column("version", Integer, nullable=False, default=1),
)
history = Table(
    "moderation_history", metadata,
    Column("id", String(36), primary_key=True),
    Column("notification_id", String(36), nullable=False, index=True),
    Column("action", String(24), nullable=False),
    Column("actor", String(32), nullable=False),
    Column("created_at", DateTime, nullable=False),
    Column("details_json", Text, nullable=False),
)
ACTIVE = {"pending", "extended", "expired"}
deliveries = Table(
    "moderation_deliveries", metadata,
    Column("notification_id", String(36), primary_key=True),
    Column("steam_id", String(17), primary_key=True),
    Column("last_sent_at", DateTime),
    Column("lease_id", String(36)),
    Column("lease_until", DateTime),
)
item_reports = Table(
    "moderation_item_reports", metadata,
    Column("id", String(36), primary_key=True),
    Column("snapshot_json", Text, nullable=False),
    Column("status", String(16), nullable=False, index=True),
    Column("created_at", DateTime, nullable=False),
    Column("version", Integer, nullable=False, default=1),
)


def is_primal_fear(snapshot):
    """True when an item report belongs to the Primal Fear mod (case/space/underscore-insensitive)."""
    text = " ".join(str(snapshot.get(key) or "") for key in ("class_path", "item_name", "description"))
    return "primalfear" in re.sub(r"[\s_\-]+", "", text).casefold()


def collect_item_report(db, body):
    if not isinstance(body, dict):
        raise ValueError("Relatório inválido")
    snapshot = {key: _text(body.get(key), key, maximum, True) for key, maximum in
                (("player_name", 200), ("steam_id", 17), ("player_id", 32),
                 ("server_id", 200), ("server_name", 200), ("map_name", 200),
                 ("item_name", 200), ("class_path", 1000), ("description", 2000))}
    if not snapshot["steam_id"].isascii() or not snapshot["steam_id"].isdigit() or len(snapshot["steam_id"]) != 17:
        raise ValueError("Steam ID inválido")
    if not snapshot["class_path"].startswith("/") or not snapshot["class_path"].endswith("_C"):
        raise ValueError("Classe de item inválida")
    for key in ("quantity", "stacks"):
        value = body.get(key)
        if type(value) is not int or not 1 <= value <= 2147483647:
            raise ValueError("Quantidade inválida")
        snapshot[key] = value
    properties = body.get("properties")
    if not isinstance(properties, dict):
        raise ValueError("Propriedades inválidas")
    snapshot["properties"] = {}
    for key in ("max_quantity", "base_unit_weight", "effective_unit_weight", "current_durability", "minimum_use_interval"):
        value = properties.get(key)
        if isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value) or value < 0:
            raise ValueError(f"Propriedade inválida: {key}")
        snapshot["properties"][key] = value
    snapshot["is_blueprint"] = bool(body.get("is_blueprint", False))
    if is_primal_fear(snapshot):
        raise ValueError("Itens Primal Fear não são aceitos no ItemManager")
    nid = str(uuid.uuid4())
    now = utcnow()
    db.execute(item_reports.insert().values(id=nid, snapshot_json=json.dumps(snapshot, ensure_ascii=False), status="pending", created_at=now))
    _audit(db, nid, "item_report", snapshot["steam_id"], {}, now)
    return nid


def list_item_reports(db, *, offset=0, limit=100):
    reports = [{"id": r["id"], "status": r["status"], "version": r["version"],
             "created_at": _iso(r["created_at"]), "snapshot": json.loads(r["snapshot_json"])}
            for r in db.execute(select(item_reports).order_by(
                item_reports.c.created_at.desc(), item_reports.c.id.desc()
            ).offset(offset).limit(limit)).mappings()]
    drafts = {}
    if reports:
        events = db.execute(select(history).where(
            history.c.notification_id.in_([report["id"] for report in reports]),
            history.c.action == "item_adjust",
        ).order_by(history.c.created_at, history.c.id)).mappings()
        for event in events:
            drafts[event["notification_id"]] = json.loads(event["details_json"])
    for report in reports:
        report["adjustment"] = drafts.get(report["id"])
    return reports


def delete_item_reports(db, actor, ids=None, primal_fear=False):
    """Delete community item reports by id, or every Primal Fear report. Audited; returns the count."""
    if primal_fear:
        rows = [r for r in db.execute(select(item_reports)).mappings()
                if is_primal_fear(json.loads(r["snapshot_json"]))]
    else:
        if (not isinstance(ids, list) or not 1 <= len(ids) <= 500 or len(set(ids)) != len(ids)
                or any(not isinstance(i, str) or not i for i in ids)):
            raise ValueError("Seleção inválida")
        rows = list(db.execute(select(item_reports).where(item_reports.c.id.in_(ids))).mappings())
    now = utcnow()
    for row in rows:
        snapshot = json.loads(row["snapshot_json"])
        db.execute(item_reports.delete().where(item_reports.c.id == row["id"]))
        _audit(db, row["id"], "item_delete", actor,
               {"item": snapshot.get("class_path"), "player": snapshot.get("steam_id"),
                "reason": "primal_fear" if primal_fear else "manual"}, now)
    return len(rows)


def _item_adjustment(body, snapshot):
    stack = body.get("stack")
    if stack is not None and (type(stack) is not int or not 1 <= stack <= 2147483647):
        raise ValueError("Limite da pilha deve ser um inteiro positivo")
    values = {"stack": stack}
    for key in ("stack_weight", "cooldown_seconds"):
        number = body.get(key)
        if number is not None and (
            type(number) not in (int, float) or not 0 <= number <= 1_000_000_000
        ):
            raise ValueError("Peso e cooldown devem ser números finitos não negativos")
        values[key] = number
    if all(value is None for value in values.values()):
        raise ValueError("Preencha pelo menos um ajuste")
    if values["stack_weight"] is not None:
        effective_stack = stack or snapshot["properties"].get("max_quantity")
        if not effective_stack or effective_stack < 1:
            raise ValueError("Informe o limite da pilha para calcular o peso unitário")
        values["unit_weight_preview"] = values["stack_weight"] / effective_stack
    return values


def review_item_report(db, nid, action, body, actor):
    row = db.execute(select(item_reports).where(item_reports.c.id == nid)).mappings().first()
    if not row:
        raise LookupError("Relatório não encontrado")
    version = body.get("version")
    if type(version) is not int or version != row["version"]:
        raise Conflict("Relatório alterado; recarregue")
    if action == "deny" and row["status"] == "pending":
        status = "denied"
    elif action == "recover" and row["status"] == "denied":
        status = "pending"
    elif action == "adjust" and row["status"] == "pending":
        status = row["status"]
    else:
        raise ValueError("Ação indisponível. Aprovação/aplicação de propriedades ainda não habilitada nesta versão de teste.")
    changed = db.execute(update(item_reports).where(item_reports.c.id == nid, item_reports.c.version == version).values(status=status, version=version+1)).rowcount
    if changed != 1:
        raise Conflict("Relatório alterado simultaneamente")
    details = (
        _item_adjustment(body, json.loads(row["snapshot_json"]))
        if action == "adjust" else {"note": _text(body.get("note", ""), "Considerações")}
    )
    _audit(db, nid, "item_"+action, actor, details, utcnow())

STATUSES = {"draft", "pending", "extended", "expired", "resolved", "cancelled"}


class Conflict(ValueError):
    """An administrator edited an outdated version."""


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def ensure_moderation_schema(engine):
    """Additive, idempotent migration for SQLite and MySQL."""
    metadata.create_all(engine)


def _text(value, field, maximum=4000, required=False):
    if not isinstance(value, str):
        raise ValueError(f"{field}: texto inválido")
    value = value.strip()
    if len(value) > maximum or (required and not value):
        raise ValueError(f"{field}: preenchimento inválido")
    return value


def parse_deadline(value):
    if not isinstance(value, str):
        raise ValueError("Data-limite obrigatória")
    try:
        if len(value) == 10:
            dt = datetime.combine(datetime.strptime(value, "%Y-%m-%d").date(), time.max)
        else:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=ZoneInfo("America/Sao_Paulo"))
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    except (ValueError, OverflowError) as exc:
        raise ValueError("Data-limite inválida") from exc


def _person(value):
    if not isinstance(value, dict):
        raise ValueError("Integrante inválido")
    steam = _text(value.get("steam_id", ""), "Steam ID", 17)
    if steam and (len(steam) != 17 or not steam.isascii() or not steam.isdigit()):
        raise ValueError("Steam ID inválido")
    return {"name": _text(value.get("name"), "Nome", 200, True),
            "player_id": _text(value.get("player_id", ""), "Player ID", 32),
            "steam_id": steam}


def validate_snapshot(body):
    if not isinstance(body, dict):
        raise ValueError("Coleta inválida")
    result = {key: _text(body.get(key), key, 200, True) for key in
              ("tribe_id", "tribe_name", "server_id", "server_name", "map_name", "admin_steam_id")}
    admin = result["admin_steam_id"]
    if len(admin) != 17 or not admin.isascii() or not admin.isdigit():
        raise ValueError("Administrador inválido")
    result["owner"] = _person(body.get("owner"))
    members = body.get("members")
    if not isinstance(members, list) or not 1 <= len(members) <= 1000:
        raise ValueError("Lista de integrantes inválida")
    result["members"] = [_person(p) for p in members]
    for key, low, high in (("latitude", 0, 100), ("longitude", 0, 100),
                           ("world_x", -1e9, 1e9), ("world_y", -1e9, 1e9), ("world_z", -1e9, 1e9)):
        value = body.get(key)
        if value is None and key.startswith("world_"):
            result[key] = None
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not low <= value <= high:
            raise ValueError(f"{key}: coordenada inválida")
        result[key] = value
    return result


def _audit(db, notice_id, action, actor, details, now):
    db.execute(history.insert().values(id=str(uuid.uuid4()), notification_id=notice_id,
               action=action, actor=actor, created_at=now,
               details_json=json.dumps(details, ensure_ascii=False)))


def collect(db, body, *, now=None):
    snapshot = validate_snapshot(body)
    now = now or utcnow()
    notice_id = str(uuid.uuid4())
    db.execute(notifications.insert().values(id=notice_id, snapshot_json=json.dumps(snapshot, ensure_ascii=False),
               status="draft", collected_at=now))
    _audit(db, notice_id, "collect", snapshot["admin_steam_id"], {}, now)
    return notice_id


def effective_status(row, now):
    if row["status"] in ACTIVE and row["deadline"] < now:
        return "expired"
    return row["status"]


def _iso(value):
    return value.replace(tzinfo=timezone.utc).isoformat() if value else None


def claim_deliveries(db, players, *, now=None):
    now = now or utcnow()
    if not isinstance(players, dict) or len(players) > 200:
        raise ValueError("Lista de jogadores inválida")
    if any(not isinstance(sid, str) or len(sid) != 17 or not sid.isascii() or not sid.isdigit()
           or type(age) is not int or age < 0 for sid, age in players.items()):
        raise ValueError("Jogador ou sessão inválida")
    if not players:
        return []
    first_wait, repeat = timedelta(minutes=15), timedelta(hours=3)
    due = []
    per_player = {}
    rows = db.execute(select(notifications).where(notifications.c.status.in_(ACTIVE))
                      .order_by(notifications.c.published_at, notifications.c.id)).mappings()
    for notice in rows:
        if not notice["published_at"] or notice["published_at"] > now - first_wait:
            continue
        snapshot = json.loads(notice["snapshot_json"])
        members = {member["steam_id"] for member in snapshot["members"]}
        for sid in sorted(players.keys() & members):
            if per_player.get(sid, 0) >= 3:
                continue
            key = (deliveries.c.notification_id == notice["id"]) & (deliveries.c.steam_id == sid)
            row = db.execute(select(deliveries).where(key).with_for_update()).mappings().first()
            age = min(players[sid], 365 * 86400)
            online_since = now - timedelta(seconds=age)
            if not row or not row["last_sent_at"]:
                if age < 900:
                    continue
            else:
                next_due = row["last_sent_at"] + repeat
                if now < next_due or (online_since >= next_due and age < 900):
                    continue
            if row and row["lease_until"] and row["lease_until"] > now:
                continue
            lease = str(uuid.uuid4())
            values = {"lease_id": lease, "lease_until": now + timedelta(seconds=45)}
            if row:
                db.execute(deliveries.update().where(key).values(**values))
            else:
                try:
                    with db.begin_nested():
                        db.execute(deliveries.insert().values(notification_id=notice["id"], steam_id=sid, **values))
                except IntegrityError:
                    continue
            due.append({"id": notice["id"], "steam_id": sid, "lease": lease,
                        "tribe": snapshot["tribe_name"], "map": snapshot["map_name"], "theme": notice["theme"],
                        "deadline": notice["deadline"].replace(tzinfo=timezone.utc)
                        .astimezone(ZoneInfo("America/Sao_Paulo")).strftime("%d/%m/%Y"),
                        "expired": effective_status(notice, now) == "expired"})
            per_player[sid] = per_player.get(sid, 0) + 1
            if len(due) >= 50:
                return due
    return due


def acknowledge_deliveries(db, receipts, *, now=None):
    if not isinstance(receipts, list) or len(receipts) > 50:
        raise ValueError("Confirmações inválidas")
    now = now or utcnow()
    for receipt in receipts:
        if not isinstance(receipt, str) or len(receipt) != 36:
            raise ValueError("Confirmação inválida")
        db.execute(deliveries.update().where(deliveries.c.lease_id == receipt)
                   .values(last_sent_at=now, lease_id=None, lease_until=None))


def view(row, *, public=True, now=None):
    snapshot = json.loads(row["snapshot_json"])
    result = {key: row[key] for key in ("id", "theme", "observations", "considerations", "administrative_measures")}
    result["status"] = effective_status(row, now or utcnow())
    for key in ("collected_at", "published_at", "deadline", "resolved_at", "cancelled_at"):
        result[key] = _iso(row[key])
    # Explicit allowlist; never serialize the snapshot into public responses.
    result.update({key: snapshot[key] for key in ("tribe_name", "server_name", "map_name", "latitude", "longitude")})
    result["owner_name"] = snapshot["owner"]["name"]
    result["member_names"] = [p["name"] for p in snapshot["members"]]
    if not public:
        result.update(snapshot=snapshot, version=row["version"])
    return result


def list_notices(db, *, public=True, filters=None, limit=50, offset=0):
    filters = filters or {}
    if filters.get("status") and filters["status"] not in STATUSES:
        raise ValueError("Status inválido")
    # Filtering JSON in Python is portable across supported SQLite/MySQL engines.
    # Pagination is bounded at the API; replace with indexed columns before scale rollout.
    query = select(notifications)
    if public:
        query = query.where(notifications.c.published_at.is_not(None))
    rows = [view(row, public=public) for row in db.execute(query).mappings()]
    # Only deadline metadata is public; actors and the rest of the audit stay private.
    if rows:
        extension_events = db.execute(select(history).where(
            history.c.notification_id.in_([r["id"] for r in rows]), history.c.action == "extend"
        ).order_by(history.c.created_at, history.c.id)).mappings()
        extensions = {}
        for event in extension_events:
            details = json.loads(event["details_json"])
            extensions.setdefault(event["notification_id"], []).append({
                "created_at": _iso(event["created_at"]),
                "previous_deadline": details["previous_deadline"], "deadline": details["deadline"],
            })
        for row in rows:
            row["extensions"] = extensions.get(row["id"], [])
    for key in ("tribe_name", "server_name", "map_name", "status"):
        term = filters.get(key, "").strip().casefold()
        if term:
            rows = [r for r in rows if (r[key].casefold() == term if key == "status" else term in r[key].casefold())]
    priority = {"expired": 0, "pending": 1, "extended": 1, "draft": 2, "resolved": 3, "cancelled": 3}
    rows.sort(key=lambda r: (priority[r["status"]], r["collected_at"], r["id"]))
    return {"items": rows[offset:offset + limit], "total": len(rows)}


def transition(db, notice_id, action, body, actor, *, now=None):
    now = now or utcnow()
    row = db.execute(select(notifications).where(notifications.c.id == notice_id)).mappings().first()
    if row is None:
        raise LookupError("Notificação não encontrada")
    version = body.get("version")
    if type(version) is not int or version != row["version"]:
        raise Conflict("Notificação alterada; recarregue antes de continuar")
    status = effective_status(row, now)
    changes = {}
    details = {}
    if action == "edit" and status == "draft":
        changes = {key: _text(body.get(key, row[key]), key, 200 if key == "theme" else 4000)
                   for key in ("theme", "observations", "considerations")}
        if "deadline" in body:
            changes["deadline"] = parse_deadline(body["deadline"])
    elif action == "publish" and status == "draft":
        if not row["theme"] or not row["deadline"] or row["deadline"] <= now:
            raise ValueError("Preencha tema e prazo futuro antes de publicar")
        changes = {"status": "pending", "published_at": now}
    elif action == "extend" and status in ACTIVE:
        deadline = parse_deadline(body.get("deadline"))
        if deadline <= now or deadline <= row["deadline"]:
            raise ValueError("A prorrogação deve ampliar o prazo e estar no futuro")
        changes = {"status": "extended", "deadline": deadline}
        details = {"previous_deadline": _iso(row["deadline"]), "deadline": _iso(deadline)}
    elif action == "resolve" and status in ACTIVE:
        measures = _text(body.get("administrative_measures", ""), "Providências administrativas", required=status == "expired")
        changes = {"status": "resolved", "resolved_at": now, "administrative_measures": measures}
    elif action == "cancel" and status in ACTIVE:
        changes = {"status": "cancelled", "cancelled_at": now}
    else:
        raise ValueError("Ação não permitida no status atual")
    changes["version"] = version + 1
    affected = db.execute(update(notifications).where(notifications.c.id == notice_id,
                          notifications.c.version == version).values(**changes)).rowcount
    if affected != 1:
        raise Conflict("Notificação alterada simultaneamente")
    if action == "edit":
        details = {key: {"before": _iso(row[key]) if isinstance(row[key], datetime) else row[key],
                         "after": _iso(value) if isinstance(value, datetime) else value}
                   for key, value in changes.items() if key != "version"}
    _audit(db, notice_id, action, actor, details, now)
    updated = db.execute(select(notifications).where(notifications.c.id == notice_id)).mappings().one()
    return view(updated, public=False, now=now)


def audit_history(db, notice_id):
    return [{"action": r["action"], "actor": r["actor"], "created_at": _iso(r["created_at"]),
             "details": json.loads(r["details_json"])} for r in db.execute(
                 select(history).where(history.c.notification_id == notice_id)
                 .order_by(history.c.created_at, history.c.id)).mappings()]
