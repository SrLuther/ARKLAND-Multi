"""Persistent structure licenses. Money and entitlement commit in one transaction.

Schema installation is explicit (see migrations); importing this module never
creates tables. Native exports are derived, retryable projections of this DB.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from datetime import datetime, timezone

from sqlalchemy import BigInteger, Column, Integer, MetaData, String, Table, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

metadata = MetaData()
licenses = Table("structure_limit_licenses", metadata,
    Column("steam_id", String(17), primary_key=True),
    Column("expires_at", BigInteger, nullable=False),
    Column("revision", BigInteger, nullable=False))
receipts = Table("structure_limit_license_receipts", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("request_key", String(96), nullable=False, unique=True),
    Column("steam_id", String(17), nullable=False),
    Column("actor_steam_id", String(17), nullable=False),
    Column("action", String(12), nullable=False),
    Column("price", BigInteger, nullable=False),
    Column("expires_at", BigInteger, nullable=False),
    Column("created_at", BigInteger, nullable=False))


def identity(steam_id):
    if not isinstance(steam_id, str) or not re.fullmatch(r"[0-9]{17}", steam_id):
        raise ValueError("SteamID da sessão inválido.")
    return steam_id


class LicenseStore:
    def __init__(self, engine_getter):
        self.engine_getter = engine_getter

    def engine(self):
        engine = self.engine_getter()
        if engine is None:
            raise RuntimeError("Banco de licenças indisponível.")
        return engine

    def available(self):
        try:
            with self.engine().connect() as db:
                db.execute(select(licenses.c.steam_id).limit(1))
                db.execute(select(receipts.c.id).limit(1))
                db.execute(text("SELECT points FROM players LIMIT 1"))
                db.execute(text("SELECT id FROM amber_ledger LIMIT 1"))
                db.execute(text("SELECT stat_key FROM amber_stats_cache LIMIT 1"))
                if db.dialect.name in ("mysql", "mariadb"):
                    engines = db.execute(text("SELECT TABLE_NAME, ENGINE FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME IN ('players','amber_ledger','amber_stats_cache','structure_limit_licenses','structure_limit_license_receipts')")).all()
                    if len(engines) != 5 or any(str(row[1]).upper() != "INNODB" for row in engines):
                        return False
            return True
        except Exception:
            return False

    def get(self, steam_id, *, now=None):
        identity(steam_id)
        now = int(time.time()) if now is None else now
        with self.engine().connect() as db:
            row = db.execute(select(licenses).where(licenses.c.steam_id == steam_id)).mappings().first()
        expiry = row["expires_at"] if row else 0
        return {"active": expiry > now, "expires_at_unix": expiry,
                "valid_until": datetime.fromtimestamp(expiry, timezone.utc).isoformat() if expiry else None,
                "revision": row["revision"] if row else 0, "persistent": True}

    def purchase(self, steam_id, request_id, price, *, now=None):
        identity(steam_id)
        if not isinstance(request_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{16,64}", request_id):
            raise ValueError("Identificador da contratação inválido.")
        if type(price) is not int or not 0 < price <= 2_000_000_000:
            raise ValueError("Preço inválido.")
        now = int(time.time()) if now is None else now
        key = steam_id + ":" + request_id
        try:
            with Session(self.engine()) as db, db.begin():
                # Acquire the player's DB row before any snapshot read. This also
                # serializes SQLite writers and makes concurrent retries replay
                # even when the first request spent the remaining balance.
                db.execute(text("UPDATE players SET points=points WHERE steam_id=:sid"), {"sid": steam_id})
                old = db.execute(select(receipts).where(receipts.c.request_key == key)).mappings().first()
                if old:
                    return self._receipt(old, True)
                # The conditional debit also serializes purchases for this player.
                result = db.execute(text("UPDATE players SET points=points-:price WHERE steam_id=:sid AND points>=:price"),
                                    {"sid": steam_id, "price": price})
                if result.rowcount != 1:
                    raise ValueError("Saldo insuficiente para contratar a licença.")
                old = db.execute(select(licenses).where(licenses.c.steam_id == steam_id)).mappings().first()
                expiry = max(now, old["expires_at"] if old else 0) + 30 * 86400
                if expiry > 253402300799:
                    raise ValueError("A validade acumulada excede o limite suportado.")
                result = db.execute(receipts.insert().values(request_key=key, steam_id=steam_id, actor_steam_id=steam_id,
                    action="purchase", price=price, expires_at=expiry, created_at=now))
                revision = result.inserted_primary_key[0]
                values = {"expires_at": expiry, "revision": revision}
                if old:
                    db.execute(licenses.update().where(licenses.c.steam_id == steam_id).values(**values))
                else:
                    db.execute(licenses.insert().values(steam_id=steam_id, **values))
                # The unified money ledger belongs to this same transaction.
                from amber_ledger import record_movement
                recorded = record_movement(db, channel="web", event_type="structure_license_purchase",
                    signed_delta=-price, steam_id=steam_id,
                    source_table="structure_limit_license_receipts", source_id=str(revision),
                    idempotency_key="structure-license:" + str(revision), commit=False)
                if not recorded:
                    raise RuntimeError("Registro financeiro indisponível; contratação cancelada sem débito.")
                return {"receipt_id": revision, "expires_at_unix": expiry, "points_spent": price, "replayed": False}
        except IntegrityError:
            # A duplicate concurrent request rolls its debit back before replay.
            with self.engine().connect() as db:
                old = db.execute(select(receipts).where(receipts.c.request_key == key)).mappings().first()
                if old:
                    return self._receipt(old, True)
            raise

    def receipt(self, steam_id, request_id):
        identity(steam_id)
        if not isinstance(request_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{16,64}", request_id):
            raise ValueError("Identificador da contratação inválido.")
        with self.engine().connect() as db:
            row = db.execute(select(receipts).where(receipts.c.request_key == steam_id + ":" + request_id)).mappings().first()
        return self._receipt(row, True) if row else None

    @staticmethod
    def _receipt(row, replayed):
        return {"receipt_id": row["id"], "expires_at_unix": row["expires_at"],
                "points_spent": row["price"], "replayed": replayed}

    def snapshot(self, instance_path):
        # Both queries share one snapshot, including on MySQL's default RR.
        with self.engine().begin() as db:
            rows = db.execute(select(licenses).order_by(licenses.c.steam_id)).mappings().all()
            # Derived from the exact license rows, not an independently newer receipt.
            revision = max((r["revision"] for r in rows), default=0)
        payload = {"format": "arkland-structure-licenses-v1", "canonical_instance_path": str(instance_path),
                   "revision": revision, "licenses": {r["steam_id"]: r["expires_at"] for r in rows}}
        payload["digest"] = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        return payload

    def revoke(self, steam_id, request_id, *, actor_steam_id=None, now=None):
        identity(steam_id)
        actor_steam_id = identity(actor_steam_id or steam_id)
        if not isinstance(request_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{16,64}", request_id):
            raise ValueError("Identificador da revogação inválido.")
        key = steam_id + ":revoke:" + request_id
        now = int(time.time()) if now is None else now
        with Session(self.engine()) as db, db.begin():
            db.execute(text("UPDATE players SET points=points WHERE steam_id=:sid"), {"sid": steam_id})
            previous = db.execute(select(receipts).where(receipts.c.request_key == key)).mappings().first()
            if previous:
                return self._receipt(previous, True)
            license_row = db.execute(select(licenses).where(licenses.c.steam_id == steam_id)).mappings().first()
            if license_row is None:
                raise ValueError("Nenhuma licença persistente encontrada para este jogador.")
            result = db.execute(receipts.insert().values(request_key=key, steam_id=steam_id, actor_steam_id=actor_steam_id,
                action="revoke", price=0, expires_at=0, created_at=now))
            revision = result.inserted_primary_key[0]
            db.execute(licenses.update().where(licenses.c.steam_id == steam_id).values(expires_at=0, revision=revision))
            return {"receipt_id": revision, "expires_at_unix": 0, "points_spent": 0, "replayed": False}
