"""Loopback-only test console for the real Moderation APIs.

Never expose this console through a proxy or bind it to a public address.
The installed site continues to own public auth and routing in production.
"""
import argparse
import functools
import json
import secrets
import sys
from datetime import timedelta
from pathlib import Path

from flask import Flask, jsonify, request, session
from sqlalchemy import create_engine
from sqlalchemy.engine import URL
from sqlalchemy.orm import sessionmaker

from moderation_routes import register_moderation_routes
from moderation_service import collect, ensure_moderation_schema, notifications, transition, utcnow


def create_preview(data_dir, *, plugin_config=None, shop_config=None, static_dir=None):
    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    static_dir = Path(static_dir or Path(__file__).parent / 'static')
    app = Flask(__name__, static_folder=str(static_dir), static_url_path='')
    app.secret_key = secrets.token_hex(32)
    app.config['MAX_CONTENT_LENGTH'] = 256 * 1024
    admin = '76561198000000001'
    key = secrets.token_urlsafe(32)
    url = f'sqlite:///{(data_dir / "moderation-preview.sqlite").as_posix()}'
    if plugin_config:
        cfg = json.loads(Path(plugin_config).read_text(encoding='utf-8-sig'))
        key = cfg['ApiKey']
        admins = cfg.get('AdminSteamIds', [])
        if not admins:
            raise ValueError('Configure pelo menos um administrador')
        admin = admins[0]
    if shop_config:
        db = json.loads(Path(shop_config).read_text(encoding='utf-8-sig'))['Database']
        url = URL.create('mysql+pymysql', username=db.get('Username', db.get('User', 'root')),
                         password=db['Password'], host=db.get('Host', '127.0.0.1'),
                         port=int(db.get('Port', 3306)), database=db.get('Database', db.get('DatabaseName')))
    engine = create_engine(url, pool_pre_ping=True)
    ensure_moderation_schema(engine)
    factory = sessionmaker(engine)

    @app.before_request
    def loopback_guard():
        if request.remote_addr not in {'127.0.0.1', '::1'}:
            return jsonify(ok=False, error='Somente console local'), 403
        # Prevent DNS rebinding and cross-site mutations; plugin POSTs use API key.
        if request.host.split(':')[0] not in {'127.0.0.1', 'localhost'}:
            return jsonify(ok=False, error='Host inválido'), 403
        origin = request.headers.get('Origin')
        if origin and origin != request.host_url.rstrip('/'):
            return jsonify(ok=False, error='Origem inválida'), 403

    def require_admin(fn):
        @functools.wraps(fn)
        def wrapped(*args, **kwargs):
            if session.get('preview_admin') != admin:
                return jsonify(ok=False, error='Abra o console administrativo local'), 401
            return fn(*args, **kwargs)
        return wrapped

    def api_key_required():
        def decorate(fn):
            @functools.wraps(fn)
            def wrapped(*args, **kwargs):
                if not secrets.compare_digest(request.headers.get('X-API-Key', ''), key):
                    return jsonify(ok=False, error='Chave inválida'), 401
                return fn(*args, **kwargs)
            return wrapped
        return decorate

    register_moderation_routes(app, db_ready=lambda: True, session_factory=factory,
                               admin_required=require_admin, api_key_required=api_key_required,
                               steam_id_from_session=lambda: session.get('preview_admin'),
                               is_admin_steamid=lambda sid: sid in (cfg['AdminSteamIds'] if plugin_config else [admin]))

    @app.get('/')
    def home():
        session['preview_admin'] = admin
        return '''<!doctype html><html lang="pt-BR"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Moderation • Console local de testes</title><link rel="stylesheet" href="/moderation.css">
<style>body{background:#0b131e;color:#edf5fc;font:15px system-ui;margin:0;padding:28px}nav{display:flex;gap:12px;margin:20px 0;flex-wrap:wrap}button{padding:10px 18px;border:1px solid #365269;background:#17283b;color:#edf5fc;border-radius:8px}.page{display:none}.page.active{display:block}.test-banner{background:#302917;padding:14px;color:#f3d990;border-radius:8px}</style>
<div class="test-banner">Console de homologação local — dados reais desta instalação. Não é a página pública de produção. Nunca expor esta porta na internet.</div>
<nav><button onclick="moderationOpen(true)">Notificações • Administração</button><button onclick="moderationOpen(false)">Consulta pública</button><button onclick="moderationItemsOpen()">ItemManager • Relatórios</button></nav>
<div id="page-moderation-admin" class="page"><div id="moderation-admin-root"></div></div><div id="page-moderation" class="page"><div id="moderation-public-root"></div></div><div id="page-moderation-items" class="page"><div id="moderation-items-root"></div></div>
<script src="/moderation.js"></script><script>moderationOpen(true);</script></html>'''

    if not plugin_config:
        with factory.begin() as db:
            if db.execute(notifications.select().limit(1)).first() is None:
                now = utcnow()
                person = {'name': 'Jogador de exemplo', 'steam_id': admin, 'player_id': '123'}
                snapshot = dict(tribe_id='123456', tribe_name='Guardiões da Ilha [TESTE]', server_id='test-05',
                                server_name='ARKLAND 05 • Homologação', map_name='TheIsland',
                                admin_steam_id=admin, owner=person, members=[person], latitude=42.5, longitude=68.2)
                collect(db, snapshot)
                snapshot['tribe_name'] = 'Exploradores [TESTE]'
                nid = collect(db, snapshot)
                deadline = (now + timedelta(days=3)).date().isoformat()
                transition(db, nid, 'edit', dict(version=1, theme='Bloqueio de passagem',
                           deadline=deadline, observations='Remover a obstrução da trilha pública.',
                           considerations='Mantenha uma passagem livre para os demais jogadores.'), admin)
                transition(db, nid, 'publish', dict(version=2), admin)
    return app


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--data-dir', default='.local/moderation-preview')
    parser.add_argument('--port', type=int, default=27205)
    parser.add_argument('--plugin-config')
    parser.add_argument('--shop-config')
    args = parser.parse_args()
    static = Path(getattr(sys, '_MEIPASS', Path(__file__).parent)) / 'static'
    app = create_preview(args.data_dir, plugin_config=args.plugin_config, shop_config=args.shop_config, static_dir=static)
    from waitress import serve
    serve(app, host='127.0.0.1', port=args.port, threads=4)
