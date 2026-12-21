"""HTTP integration using the webstore's existing auth and session factories."""
from functools import wraps

from flask import jsonify, request
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy import select

import json

from moderation_cooldown import (
    delete_rules, public_maps, reload_maps, rules_for, save_report, save_report_all_maps, synchronize,
)
from moderation_service import Conflict, _audit, audit_history, collect, item_reports, list_notices, transition, utcnow
from moderation_service import delete_item_reports, collect_item_report, list_item_reports, review_item_report
from moderation_service import acknowledge_deliveries, claim_deliveries


def register_moderation_routes(app, *, db_ready, session_factory, admin_required,
                               api_key_required, steam_id_from_session, is_admin_steamid,
                               load_servers=None):
    if load_servers is not None:
        from moderation_cooldown import configure_server_catalog
        configure_server_catalog(load_servers)
    def database(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            if not db_ready():
                return jsonify(ok=False, error="Banco indisponível"), 503
            db = session_factory()
            try:
                result = fn(db, *args, **kwargs)
                db.commit()
                return result
            except Conflict as exc:
                db.rollback()
                return jsonify(ok=False, error=str(exc)), 409
            except LookupError as exc:
                db.rollback()
                return jsonify(ok=False, error=str(exc)), 404
            except (ValueError, TypeError) as exc:
                db.rollback()
                return jsonify(ok=False, error=str(exc)), 400
            except SQLAlchemyError:
                db.rollback()
                app.logger.exception("Moderation: database operation failed")
                return jsonify(ok=False, error="Falha ao acessar notificações"), 503
            finally:
                db.close()
        return wrapped

    def body():
        value = request.get_json(silent=True)
        if not isinstance(value, dict):
            raise ValueError("Envie um objeto JSON")
        return value

    def listing(db, public):
        limit = max(1, min(100, int(request.args.get("limit", 50))))
        offset = max(0, int(request.args.get("offset", 0)))
        filters = {key: request.args.get(key, "") for key in
                   ("tribe_name", "server_name", "map_name", "status")}
        return jsonify(ok=True, **list_notices(db, public=public, filters=filters, limit=limit, offset=offset))

    @app.get("/api/public/moderation/notifications")
    @database
    def moderation_public(db):
        return listing(db, True)

    @app.post("/api/plugin/moderation/item-reports")
    @api_key_required()
    @database
    def moderation_item_collect(db):
        return jsonify(ok=True, id=collect_item_report(db, body())), 201

    @app.get("/api/admin/moderation/item-reports")
    @admin_required
    @database
    def moderation_items(db):
        offset = max(0, int(request.args.get("offset", 0)))
        items = list_item_reports(db, offset=offset, limit=101)
        return jsonify(ok=True, items=items[:100], has_more=len(items) > 100, maps=public_maps())

    @app.get("/api/admin/moderation/item-maps/<server_id>/rules")
    @admin_required
    def moderation_map_rules(server_id):
        try:
            return jsonify(ok=True, rules=rules_for(server_id))
        except ValueError as exc:
            return jsonify(ok=False, error=str(exc)), 400
        except OSError:
            return jsonify(ok=False, error="Arquivos do mapa indisponíveis"), 503

    @app.post("/api/admin/moderation/item-maps/<action>")
    @admin_required
    def moderation_map_action(action):
        actor = steam_id_from_session()
        if not actor or not is_admin_steamid(actor):
            return jsonify(ok=False, error="Administrador não autorizado"), 403
        if request.headers.get("Origin") != "https://arkland.com.br":
            return jsonify(ok=False, error="Origem inválida"), 403
        try:
            payload = body()
            if action == "sync":
                results = synchronize(payload.get("source"), payload.get("items"), payload.get("targets"))
            elif action == "delete":
                results = delete_rules(payload.get("items"), payload.get("targets"))
            elif action == "reload":
                results = reload_maps(payload.get("targets"))
            else:
                return jsonify(ok=False, error="Operação desconhecida"), 404
            app.logger.info("ItemManager: %s by %s: %s", action, actor, results)
            return jsonify(ok=True, results=results)
        except ValueError as exc:
            return jsonify(ok=False, error=str(exc)), 400
        except OSError:
            return jsonify(ok=False, error="Arquivos do mapa indisponíveis"), 503

    @app.post("/api/admin/moderation/item-reports-delete")
    @admin_required
    @database
    def moderation_item_delete(db):
        actor = steam_id_from_session()
        if not actor or not is_admin_steamid(actor):
            return jsonify(ok=False, error="Administrador não autorizado"), 403
        if request.headers.get("Origin") != "https://arkland.com.br":
            return jsonify(ok=False, error="Origem inválida"), 403
        payload = body()
        count = delete_item_reports(db, actor, ids=payload.get("ids"), primal_fear=payload.get("primal_fear") is True)
        app.logger.info("ItemManager: %s deleted %s report(s)", actor, count)
        return jsonify(ok=True, deleted=count)

    @app.post("/api/admin/moderation/item-reports/<notice_id>/<action>")
    @admin_required
    @database
    def moderation_item_review(db, notice_id, action):
        actor = steam_id_from_session()
        if not actor or not is_admin_steamid(actor):
            return jsonify(ok=False, error="Administrador não autorizado"), 403
        payload = body()
        if action in ("save-map-rule", "save-all-maps-rule"):
            if request.headers.get("Origin") != "https://arkland.com.br":
                return jsonify(ok=False, error="Origem inválida para publicação"), 403
            row = db.execute(select(item_reports).where(item_reports.c.id == notice_id)).mappings().first()
            if not row:
                raise LookupError("Relatório não encontrado")
            if row["version"] != payload.get("version") or row["status"] != "pending":
                raise Conflict("Relatório alterado; recarregue")
            events = audit_history(db, notice_id)
            draft = next((event["details"] for event in reversed(events) if event["action"] == "item_adjust"), None)
            if not draft:
                raise ValueError("Salve um rascunho primeiro")
            try:
                snapshot = json.loads(row["snapshot_json"])
                if action == "save-all-maps-rule":
                    results = save_report_all_maps(snapshot, draft)
                else:
                    save_report(snapshot, draft)
            except OSError:
                app.logger.exception("ItemManager: falha ao salvar regra no mapa")
                return jsonify(ok=False, error="Arquivos do mapa indisponíveis"), 503
            _audit(db, notice_id, "item_" + action.replace("-", "_"), actor,
                   {"server_id": snapshot["server_id"], "adjustment": draft}, utcnow())
            if action == "save-all-maps-rule":
                return jsonify(ok=True, results=results)
        else:
            review_item_report(db, notice_id, action, payload, actor)
        return jsonify(ok=True)

    @app.get("/api/admin/moderation/notifications")
    @admin_required
    @database
    def moderation_admin(db):
        return listing(db, False)

    @app.post("/api/plugin/moderation/collections")
    @api_key_required()
    @database
    def moderation_collect(db):
        payload = body()
        # The shared plugin key alone does not authorize an ordinary player.
        if not is_admin_steamid(str(payload.get("admin_steam_id", ""))):
            return jsonify(ok=False, error="Administrador não autorizado"), 403
        return jsonify(ok=True, id=collect(db, payload)), 201

    @app.post("/api/plugin/moderation/deliveries")
    @api_key_required()
    @database
    def moderation_deliveries(db):
        return jsonify(ok=True, items=claim_deliveries(db, body().get("players")))

    @app.post("/api/plugin/moderation/deliveries/ack")
    @api_key_required()
    @database
    def moderation_deliveries_ack(db):
        acknowledge_deliveries(db, body().get("receipts"))
        return jsonify(ok=True)

    @app.post("/api/admin/moderation/notifications/<notice_id>/<action>")
    @admin_required
    @database
    def moderation_action(db, notice_id, action):
        actor = steam_id_from_session()
        if not actor or not is_admin_steamid(actor):
            return jsonify(ok=False, error="Administrador não autorizado"), 403
        return jsonify(ok=True, notification=transition(db, notice_id, action, body(), actor))

    @app.get("/api/admin/moderation/notifications/<notice_id>/history")
    @admin_required
    @database
    def moderation_audit(db, notice_id):
        return jsonify(ok=True, items=audit_history(db, notice_id))
