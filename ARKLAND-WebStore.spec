# -*- mode: python ; coding: utf-8 -*-
import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

_project_root = Path(SPEC).parent.resolve()

# Artefactos de pipeline de icones — nao servidos em producao (runtime usa .webp).
# raw/ ~344 MB, demo/ ~20 MB, preview/ ~2 MB — origem da inchacao ~500 MB do installer.
_STATIC_EXCLUDE_PREFIXES = (
    'species/icons/generated/raw/',
    'species/icons/generated/preview/',
    'species/icons/demo/',
)


def _collect_webstore_static_datas() -> list[tuple[str, str]]:
    static_root = _project_root / 'plugin' / 'arkshop_web' / 'static'
    datas: list[tuple[str, str]] = []
    for path in static_root.rglob('*'):
        if not path.is_file():
            continue
        rel = path.relative_to(static_root).as_posix()
        if any(rel.startswith(prefix) for prefix in _STATIC_EXCLUDE_PREFIXES):
            continue
        dest_dir = Path('static') / path.relative_to(static_root).parent
        datas.append((str(path), str(dest_dir)))
    return datas


# O catálogo mestre é dado persistente/privado e pode não existir no checkout
# usado para compilar. O TEK fornece ARKSHOP_CONFIG_PATH ao iniciar a loja; não
# faça o build depender de copiar uma configuração real para dentro do EXE.
_catalog_config = _project_root / 'plugin' / 'CustomShop' / 'configs' / 'config.json'
_catalog_datas = (
    [(str(_catalog_config), 'CustomShop/configs')]
    if _catalog_config.is_file()
    else []
)


flask_datas, flask_binaries, flask_hiddenimports = collect_all('flask')
cors_datas, cors_binaries, cors_hiddenimports = collect_all('flask_cors')
limiter_datas, limiter_binaries, limiter_hiddenimports = collect_all('flask_limiter')
dotenv_datas, dotenv_binaries, dotenv_hiddenimports = collect_all('dotenv')
crypto_datas, crypto_binaries, crypto_hiddenimports = collect_all('cryptography')
discord_datas, discord_binaries, discord_hiddenimports = collect_all('discord')
pil_datas, pil_binaries, pil_hiddenimports = collect_all('PIL')

a = Analysis(
    ['plugin/arkshop_web/app.py'],
    pathex=[str(_project_root), str(_project_root / 'plugin' / 'arkshop_web' / 'vendor')],
    binaries=[] + flask_binaries + cors_binaries + limiter_binaries + dotenv_binaries + crypto_binaries + discord_binaries + pil_binaries,
    datas=[
        *_collect_webstore_static_datas(),
        ('plugin/arkshop_web/data', 'data'),
        *_catalog_datas,
        ('version.json', '.'),
        *collect_data_files('tzdata'),
        ('plugin/arkshop_web/vendor/arkparser.LICENSE', 'licenses'),
        ('plugin/arkshop_web/vendor/arkparser.SOURCE', 'licenses'),
    ] + flask_datas + cors_datas + limiter_datas + dotenv_datas + crypto_datas + discord_datas + pil_datas,
    hiddenimports=[
        'flask',
        'flask_cors',
        'flask_limiter',
        'flask_limiter.util',
        'limits',
        'limits.storage',
        'limits.storage.memory',
        'ordered_set',
        'sqlalchemy',
        'sqlalchemy.dialects.mysql',
        'sqlalchemy.dialects.mysql.pymysql',
        'pymysql',
        'rcon_bridge',
        'src.rcon_client',
        'src.shop_integration',
        'src.arkland_environment',
        'cryptography',
        'cryptography.fernet',
        'dotenv',
        'werkzeug',
        'waitress',
        'waitress.server',
        'jinja2',
        'chat_arkland_config',
        'chat_arkland_service',
        'chat_arkland_routes',
        'structure_limits_control',
        'chat_arkland_discord',
        'chat_arkland_mirrors',
        'chat_arkland_emojis',
        'chat_arkland_online',
        'chat_arkland_online_metrics',
        # Imported lazily inside functions by app.py/routes; listed explicitly
        # so the frozen WebStore never depends on static import discovery.
        'lumo_assets',
        'lumo_assistant',
        'lumo_audience',
        'lumo_gateway',
        'lumo_routes',
        'system_status_center',
        'moderation_cooldown',
        'moderation_preview',
        'moderation_routes',
        'moderation_service',
        'structure_limits_licenses',
        'src.permission_entitlements_sync',
        'discord',
        'discord.ext.commands',
        'audioop',
    ] + collect_submodules('sqlalchemy')
      + collect_submodules('discord')
      + pil_hiddenimports
      + flask_hiddenimports + cors_hiddenimports + limiter_hiddenimports
      + dotenv_hiddenimports + crypto_hiddenimports + discord_hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['matplotlib', 'numpy', 'scipy', 'pandas', 'PyQt5', 'PyQt6',
              'customtkinter', 'pystray', 'pytest', 'stanza', 'spacy',
              'thinc', 'onnxruntime', 'tensorflow', 'torch', 'functorch',
              'torchgen', 'argostranslate', 'ctranslate2', 'sentencepiece',
              'langdetect'],
    noarchive=False,
    optimize=1,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='ARKLAND-WebStore',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['ig\\ArkLandBR.ico'],
    version_file=None,
)
