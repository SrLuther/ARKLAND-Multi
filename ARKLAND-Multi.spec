# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

# Coleta completa dos pacotes que carregam dados em runtime
ctk_datas, ctk_binaries, ctk_hiddenimports = collect_all('customtkinter')
pil_datas,  pil_binaries,  pil_hiddenimports  = collect_all('PIL')
tray_datas, tray_binaries, tray_hiddenimports = collect_all('pystray')
# Bot Discord oBobonic EMBUTIDO (src/discord_bot): discord.py + aiohttp e deps.
# Os cogs são carregados via load_extension (import dinâmico), por isso collect_all.
dpy_datas, dpy_binaries, dpy_hiddenimports = collect_all('discord')
aio_datas, aio_binaries, aio_hiddenimports = collect_all('aiohttp')
ssh_datas, ssh_binaries, ssh_hiddenimports = collect_all('paramiko')
pyte_datas, pyte_binaries, pyte_hiddenimports = collect_all('pyte')

# Coleta todos os submódulos do pacote src automaticamente
src_hiddenimports = collect_submodules('src')

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[] + ctk_binaries + pil_binaries + tray_binaries + dpy_binaries + aio_binaries + ssh_binaries + pyte_binaries,
    datas=[
        ('ig', 'ig'),
        ('setup_db.sql', '.'),
        ('plugin/CustomShop/bin/CustomShop.dll',      'plugins'),
        ('plugin/CustomShop/bin/libmariadb.dll',       'plugins'),
        ('plugin/CustomShop/bin/z.dll',                'plugins'),
        ('plugin/CustomShop/bin/PluginInfo.json',      'plugins/customshop'),
        ('plugin/CustomDinoDeliver/bin/CustomDinoDeliver.dll', 'plugins'),
        ('plugin/CustomDinoDeliver/bin/PluginInfo.json', 'plugins/customdino'),
        ('plugin/CustomDinoDeliver/configs/config.json', 'plugins/customdino'),
        ('plugin/ArkPlayer/bin/ArkPlayer.dll',         'plugins'),
        ('plugin/ArkPlayer/bin/PluginInfo.json',       'plugins/arkplayer'),
        ('plugin/ArkPlayer/configs/config.json',       'plugins/arkplayer'),
        ('plugin/ArkEventHunt/bin/ArkEventHunt.dll',   'plugins'),
        ('plugin/ArkEventHunt/bin/PluginInfo.json',    'plugins/arkeventhunt'),
        ('plugin/ArkEventHunt/configs/config.json',    'plugins/arkeventhunt'),
        ('plugin/EngramLevel/bin/EngramLevel.dll',     'plugins'),
        ('plugin/EngramLevel/bin/PluginInfo.json',     'plugins/engramlevel'),
        ('plugin/EngramLevel/configs/config.json',     'plugins/engramlevel'),
        ('plugin/FazendaRecursos/bin/FazendaRecursos.dll', 'plugins/fazenda'),
        ('plugin/FazendaRecursos/bin/libmysql.dll',     'plugins/fazenda'),
        ('plugin/FazendaRecursos/bin/z.dll',            'plugins/fazenda'),
        ('plugin/FazendaRecursos/bin/PluginInfo.json',  'plugins/fazenda'),
        ('plugin/FazendaRecursos/configs/config.json',  'plugins/fazenda'),
        ('plugin/Moderation/bin/Moderation.dll',       'plugins/moderation'),
        ('plugin/Moderation/bin/PluginInfo.json',      'plugins/moderation'),
        ('plugin/Moderation/configs/config.json',      'plugins/moderation'),
        ('plugin/ChatArkland/bin/ChatArkland.dll',     'plugins/chatarkland'),
        ('plugin/ChatArkland/bin/PluginInfo.json',     'plugins/chatarkland'),
        ('plugin/ChatArkland/configs/config.json',     'plugins/chatarkland'),
        # StructureLimits package is produced by its serial plugin build. Keep
        # the helper and metadata beside the installer assets so an installed
        # manager can deploy the plugin without relying on the source checkout.
        ('plugin/StructureLimits/bin/StructureLimits.dll', 'plugins/structurelimits'),
        ('plugin/StructureLimits/bin/ARKLAND-OwnerIndexer.exe', 'plugins/structurelimits'),
        ('plugin/StructureLimits/configs/PluginInfo.json', 'plugins/structurelimits'),
        ('plugin/StructureLimits/configs/config.json.example', 'plugins/structurelimits'),
        ('plugin/Permissions/configs/config.json',   'Permissions/configs'),
        ('config/mapas_cross_chat_ids.json',         'config'),
        ('src/data/nivel200.txt',                    'src/data'),
        ('src/data/ark_ase_server_ini_catalog.json', 'src/data'),
        ('src/data/ark_ase_server_cli_catalog.json', 'src/data'),
    ] + ctk_datas + pil_datas + tray_datas + dpy_datas + aio_datas + ssh_datas + pyte_datas,
    hiddenimports=[
        # customtkinter
        'customtkinter',
        'customtkinter.windows',
        'customtkinter.windows.widgets',
        'customtkinter.windows.widgets.core_widget_classes',
        'customtkinter.windows.ctk_tk',
        'customtkinter.windows.ctk_toplevel',
        # PIL / Pillow
        'PIL',
        'PIL.Image',
        'PIL.ImageTk',
        'PIL.PngImagePlugin',
        'PIL.IcoImagePlugin',
        # stdlib / tkinter
        'tkinter',
        'tkinter.ttk',
        'tkinter.filedialog',
        'tkinter.messagebox',
        # bandeja
        'pystray',
        'pystray._win32',
        # monitoramento de desempenho
        'psutil',
        'psutil._pswindows',
        'psutil._common',
        # bot Discord embutido (cogs carregados dinamicamente)
        'discord',
        'discord.ext.commands',
        'aiohttp',
        'certifi',
        'src.discord_bot',
        'src.discord_bot.bot',
        'src.discord_bot.admin',
        'src.discord_bot.activity_rewards',
        'src.discord_bot.moderation',
        'src.discord_bot.nickname_sync',
        'src.discord_bot.voice_manager',
        # Importado dinamicamente por init_discord_notifier; mantê-lo explícito
        # evita que a análise do PyInstaller o omita do executável de produção.
        'src.discord_status_board',
    ] + ctk_hiddenimports + pil_hiddenimports + tray_hiddenimports + dpy_hiddenimports + aio_hiddenimports + ssh_hiddenimports + pyte_hiddenimports + src_hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['matplotlib', 'numpy', 'scipy', 'pandas', 'PyQt5', 'PyQt6'],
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
    name='ARKLAND-ServerManager',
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
    uac_admin=True,
)
