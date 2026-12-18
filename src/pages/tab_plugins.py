from __future__ import annotations

import shutil
import threading
import webbrowser
import zipfile
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import TYPE_CHECKING

import customtkinter as ctk  # type: ignore[reportMissingImports]

from ..plugin_versions import (
    expected_plugin_version,
    get_installed_plugin_version,
)
from ..shop_integration import (
    install_arkeventhunt_to_server,
    install_arkplayer_to_server,
    install_customdino_to_server,
    install_customshop_to_server,
    install_engramlevel_to_server,
    install_fazendarecursos_to_server,
    install_moderation_to_server,
    install_chatarkland_to_server,
    install_structurelimits_to_server,
)
from ..ui_constants import (
    _CARD_BG,
    _GREEN_DARK, _GREEN_HOVER,
    _BLUE, _BLUE_HOVER,
)

if TYPE_CHECKING:
    from ..app import ARKServerManagerApp
    from ..server_config import ServerConfig

# ── Caminhos relativos à raiz de instalação do servidor ──────────────────────
_WIN64   = Path("ShooterGame") / "Binaries" / "Win64"
_ARKAPI  = _WIN64 / "ArkApi"
_PLUGINS = _ARKAPI / "Plugins"

# Plugins ARKLAND com versão sincronizada ao app (instalação embutida)
_ARKLAND_PLUGINS = frozenset({
    "CustomShop", "CustomDinoDeliver", "ArkPlayer", "ArkEventHunt", "EngramLevel", "FazendaRecursos", "Moderation", "ChatArkland", "StructureLimits",
})

# ── Definição dos plugins oficiais ───────────────────────────────────────────
_OFFICIAL_PLUGINS = [
    {
        "name":       "ASE: Server API",
        "version":    "3.56",
        "author":     "Pelayori",
        "tag":        "Base — obrigatório",
        "tag_color":  "#7a5c10",
        "desc":       "API Framework para ARK: Survival Evolved.\n"
                      "Obrigatório para carregar qualquer plugin ArkApi.",
        "url":        "https://ark-server-api.com/resources/ase-server-api.32/",
        "detect":     lambda d: (d / _ARKAPI).is_dir(),
        "install_to": lambda d: d / _WIN64,
    },
    {
        "name":       "ASE Permissions",
        "version":    "2.1",
        "author":     "Pelayori",
        "tag":        "Obrigatório com grupos / CustomShop",
        "tag_color":  "#1a3a6a",
        "desc":       "Gerencia grupos e permissões no ArkApi.\n"
                      "O CustomShop valida grupos via Permissions.dll (kits VIP, pontos por grupo).\n"
                      "Requer banco MySQL dedicado ark_permission (provisionado pelo DB Manager).",
        "url":        "https://ark-server-api.com/resources/ase-permissions.35/",
        "detect":     lambda d: (d / _PLUGINS / "Permissions" / "Permissions.dll").is_file(),
        "install_to": lambda d: d / _PLUGINS,
    },
    {
        "name":       "ASE ArkShop",
        "version":    "3.04",
        "author":     "Pelayori",
        "tag":        "Plugin",
        "tag_color":  "#2d5a2d",
        "desc":       "Loja de itens, sistema de moeda e kits para servidores ARK.\n"
                      "Requer MySQL ≤ 8.0.27 ou MariaDB (MySQL 8.0.28+ não é suportado).",
        "url":        "https://ark-server-api.com/resources/ase-arkshop.36/",
        "detect":     lambda d: (d / _PLUGINS / "ArkShop" / "ArkShop.dll").is_file(),
        "install_to": lambda d: d / _PLUGINS,
    },
    {
        "name":       "CustomShop",
        "version":    expected_plugin_version("CustomShop"),
        "author":     "ARKLAND",
        "tag":        "Plugin",
        "tag_color":  "#2d5a2d",
        "desc":       "Loja web + entrega in-game (substitui ArkShop/ArkShopUI).\n"
                      "Não requer mod MX-E (2693727499).",
        "url":        "",
        "detect":     lambda d: (d / _PLUGINS / "CustomShop" / "CustomShop.dll").is_file(),
        "install_to": lambda d: d / _PLUGINS,
    },
    {
        "name":       "CustomDinoDeliver",
        "version":    expected_plugin_version("CustomDinoDeliver"),
        "author":     "ARKLAND",
        "tag":        "Plugin — Dino Lab",
        "tag_color":  "#2d5a4a",
        "desc":       "Entrega administrativa de dinos customizados (cores, nível, cryopod).\n"
                      "Requer Dino Lab habilitado na Web Store.",
        "url":        "",
        "detect":     lambda d: (d / _PLUGINS / "CustomDinoDeliver" / "CustomDinoDeliver.dll").is_file(),
        "install_to": lambda d: d / _PLUGINS,
    },
    {
        "name":       "ArkPlayer",
        "version":    expected_plugin_version("ArkPlayer"),
        "author":     "ARKLAND",
        "tag":        "Plugin — comandos jogador",
        "tag_color":  "#3a2d5a",
        "desc":       "Comandos de jogador: /mindwipe, /missao, /loot, /nome, /kill.\n"
                      "Substitui PlayerUtilities (MVP). Requer Permissions.dll.",
        "url":        "",
        "detect":     lambda d: (d / _PLUGINS / "ArkPlayer" / "ArkPlayer.dll").is_file(),
        "install_to": lambda d: d / _PLUGINS,
    },
    {
        "name":       "ArkEventHunt",
        "version":    expected_plugin_version("ArkEventHunt"),
        "author":     "ARKLAND",
        "tag":        "Plugin — caça de evento",
        "tag_color":  "#5a3a1a",
        "desc":       "Caça de dinos de evento (PvE): /eve, /eveadm, spike /evespike.\n"
                      "Pontuação para Equipes web. Plugin independente (spike ASE).",
        "url":        "",
        "detect":     lambda d: (d / _PLUGINS / "ArkEventHunt" / "ArkEventHunt.dll").is_file(),
        "install_to": lambda d: d / _PLUGINS,
    },
    {
        "name":       "EngramLevel",
        "version":    expected_plugin_version("EngramLevel"),
        "author":     "ARKLAND",
        "tag":        "Plugin — engramas por nível",
        "tag_color":  "#1a3a4a",
        "desc":       "No level up libera só os engramas daquele nível.\n"
                      "Automático começa desligado; /autoengram liga por jogador.\n"
                      "Instale só com o mapa parado. Tire bAutoUnlockAllEngrams do Game.ini.",
        "url":        "",
        "detect":     lambda d: (d / _PLUGINS / "EngramLevel" / "EngramLevel.dll").is_file(),
        "install_to": lambda d: d / _PLUGINS,
    },

    {
        "name":       "FazendaRecursos",
        "version":    expected_plugin_version("FazendaRecursos"),
        "author":     "ARKLAND",
        "tag":        "Plugin - fazenda de recursos",
        "tag_color":  "#246b4b",
        "desc":       "Producao de recursos configurados e resgate pela Minha Area.",
        "url":        "",
        "detect":     lambda d: (d / _PLUGINS / "FazendaRecursos" / "FazendaRecursos.dll").is_file(),
        "install_to": lambda d: d / _PLUGINS,
    },
    {
        "name":       "Moderation",
        "version":    expected_plugin_version("Moderation"),
        "author":     "ARKLAND",
        "tag":        "Plugin — moderação",
        "tag_color":  "#7a3b54",
        "desc":       "Notificações administrativas, relatório de itens e regras por mapa.\n"
                      "Inclui o ItemManager da Web Store.",
        "url":        "",
        "detect":     lambda d: (d / _PLUGINS / "Moderation" / "Moderation.dll").is_file(),
        "install_to": lambda d: d / _PLUGINS,
    },
    {
        "name":       "ChatArkland",
        "version":    expected_plugin_version("ChatArkland"),
        "author":     "ARKLAND",
        "tag":        "Plugin — chat e ponte Discord",
        "tag_color":  "#345b82",
        "desc":       "Chat observacional entre o jogo, o site e o Gateway Discord.\n"
                      "Preserva config.json e não executa migrações automaticamente.",
        "url":        "",
        "detect":     lambda d: (d / _PLUGINS / "ChatArkland" / "ChatArkland.dll").is_file(),
        "install_to": lambda d: d / _PLUGINS,
    },
    {
        "name":       "StructureLimits",
        "version":    expected_plugin_version("StructureLimits"),
        "author":     "ARKLAND",
        "tag":        "Plugin — observação e limites",
        "tag_color":  "#1a3a4a",
        "desc":       "Registra /limites e observa o inventário do mapa. Novas instalações "
                      "começam sem fiscalização, pilotos ou licenças; configure os limites "
                      "depois da instalação e valide o inventário antes de ativar qualquer bloqueio.",
        "url":        "",
        "detect":     lambda d: (d / _PLUGINS / "StructureLimits" / "StructureLimits.dll").is_file(),
        "install_to": lambda d: d / _PLUGINS,
    },
]


def _is_installed(plugin: dict, install_dir: str) -> bool | None:
    """Retorna True/False/None (None = não detectável ou diretório inválido)."""
    if not install_dir or plugin["detect"] is None:
        return None
    try:
        return plugin["detect"](Path(install_dir))
    except Exception:
        return None


def _extract_zip(zip_path: str, target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "r") as zf:
        zf.extractall(target)


def build_tab_plugins(app: "ARKServerManagerApp", parent, srv: "ServerConfig") -> None:
    parent.grid_columnconfigure(0, weight=1)
    parent.grid_rowconfigure(1, weight=1)

    # ── Cabeçalho ─────────────────────────────────────────────────────────────
    hdr = ctk.CTkFrame(parent, fg_color="transparent")
    hdr.grid(row=0, column=0, padx=14, pady=(14, 6), sticky="ew")
    hdr.grid_columnconfigure(0, weight=1)

    ctk.CTkLabel(
        hdr,
        text="🔌  Plugins Oficiais — ASE (ArkApi)",
        font=ctk.CTkFont(size=14, weight="bold"),
        anchor="w",
    ).grid(row=0, column=0, sticky="w")

    ctk.CTkLabel(
        hdr,
        text="Baixe no site oficial e instale via ZIP ou DLL.",
        font=ctk.CTkFont(size=11),
        text_color="gray50",
        anchor="w",
    ).grid(row=1, column=0, sticky="w", pady=(2, 0))

    # ── Banner de compatibilidade (branch / mapa) ─────────────────────────────
    _map    = getattr(srv, "map",         None) or ""
    _branch = getattr(srv, "branch_name", None) or ""

    if _map == "Aquatica":
        _banner_bg   = "#5a2a00"
        _banner_fg   = "#ffbb66"
        _banner_text = (
            "⚠️  Os plugins ArkApi não são compilados para o mapa Aquatic (Aquatica).\n"
            "    Plugins instalados neste servidor não terão efeito."
        )
    elif _branch == "preaquatica":
        _banner_bg   = "#1a3d1a"
        _banner_fg   = "#66cc77"
        _banner_text = (
            "✅  Branch preaquatica detectado — versão 358, última com suporte a ArkApi.\n"
            "    Plugins devem funcionar normalmente neste servidor."
        )
    else:
        _banner_bg   = "#5a3300"
        _banner_fg   = "#ffcc55"
        _banner_text = (
            "⚠️  A atualização recente da Snail (v359+) quebrou os plugins ArkApi.\n"
            "    Para usar plugins, vá em  Geral  e configure o Branch como  preaquatica .\n"
            "    Última versão com suporte: 358."
        )

    _banner_frame = ctk.CTkFrame(hdr, fg_color=_banner_bg, corner_radius=8)
    _banner_frame.grid(row=2, column=0, columnspan=2, pady=(10, 0), sticky="ew")
    ctk.CTkLabel(
        _banner_frame,
        text=_banner_text,
        font=ctk.CTkFont(size=11),
        text_color=_banner_fg,
        anchor="w",
        justify="left",
    ).grid(row=0, column=0, padx=14, pady=8, sticky="w")

    refresh_btn = ctk.CTkButton(
        hdr, text="🔄", width=36, height=32,
        fg_color=_CARD_BG, hover_color="#2a2a42",
        command=lambda: _refresh_all(),
    )
    refresh_btn.grid(row=0, column=1, rowspan=2, padx=(8, 0))

    # ── Área de scroll com os cards ───────────────────────────────────────────
    scroll = ctk.CTkScrollableFrame(parent, fg_color="transparent")
    scroll.grid(row=1, column=0, padx=10, pady=(0, 10), sticky="nsew")
    scroll.grid_columnconfigure(0, weight=1)

    # Mapeia nome do plugin → CTkLabel de status
    _status_labels: dict[str, ctk.CTkLabel] = {}

    def _refresh_all() -> None:
        for plug in _OFFICIAL_PLUGINS:
            lbl = _status_labels.get(plug["name"])
            if lbl is None:
                continue
            status = _is_installed(plug, srv.install_dir)
            if status is True:
                if plug["name"] in _ARKLAND_PLUGINS:
                    installed_ver = get_installed_plugin_version(srv.install_dir, plug["name"])
                    expected_ver = plug["version"]
                    if installed_ver and installed_ver == expected_ver:
                        lbl.configure(
                            text=f"✅  Instalado · v{installed_ver}",
                            text_color="#55cc77",
                        )
                    elif installed_ver:
                        lbl.configure(
                            text=f"⚠️  v{installed_ver} (esperado v{expected_ver})",
                            text_color="#ccaa55",
                        )
                    else:
                        lbl.configure(
                            text=f"⚠️  Instalado · sem PluginInfo (esperado v{expected_ver})",
                            text_color="#ccaa55",
                        )
                else:
                    lbl.configure(text="✅  Instalado", text_color="#55cc77")
            elif status is False:
                if plug["name"] in _ARKLAND_PLUGINS:
                    lbl.configure(
                        text=f"❌  Não instalado (app v{plug['version']})",
                        text_color="#cc5555",
                    )
                else:
                    lbl.configure(text="❌  Não instalado", text_color="#cc5555")
            else:
                lbl.configure(text="⚪  Desconhecido", text_color="gray50")

    def _do_hot_reload(plug: dict) -> None:
        from ..plugin_hot_reload import hot_reload_block_reason

        name = plug["name"]
        reason = hot_reload_block_reason(srv.install_dir or "", name)
        if reason:
            messagebox.showwarning("Atualização sem reiniciar indisponível", reason, parent=app)
            return
        all_servers = list(getattr(getattr(app, "config_manager", None), "servers", None) or [srv])
        others = [s for s in all_servers if s is not srv and s.install_dir
                  and _is_installed(plug, s.install_dir)]
        choice: bool | None = False
        if others:
            choice = messagebox.askyesnocancel(
                f"Atualizar {name} sem reiniciar",
                f"Trocar {name} pela versão do app (v{plug['version']}) sem reiniciar o servidor?\n\n"
                f"Sim = todos os mapas com {name} instalado ({len(others) + 1})\n"
                f"Não = somente este mapa ({srv.name})\n\n"
                "O plugin é descarregado e carregado de novo por RCON, um mapa por vez, "
                "com backup da DLL atual. Mapas desligados ou ainda iniciando são pulados. "
                "config.json não é alterado.",
                parent=app,
            )
            if choice is None:
                return
        elif not messagebox.askyesno(
            f"Atualizar {name} sem reiniciar",
            f"Trocar {name} pela versão do app (v{plug['version']}) em {srv.name} sem reiniciar?\n\n"
            "O plugin é descarregado e carregado de novo por RCON, com backup da DLL atual. "
            "config.json não é alterado.",
            parent=app,
        ):
            return
        targets = [srv, *others] if choice else [srv]
        threading.Thread(target=_run_hot_reload, args=(plug, targets), daemon=True).start()

    def _run_hot_reload(plug: dict, targets: list) -> None:
        from ..plugin_auto_update import _bundled_files_by_plugin
        from ..plugin_hot_reload import HotReloadError, hot_reload_plugin
        from ..plugin_versions import bundled_plugin_info_path
        from ..rcon_client import RconClient

        name = plug["name"]
        lines: list[str] = []
        try:
            payload = _bundled_files_by_plugin()[name]()
            info = bundled_plugin_info_path(name)
        except Exception as exc:
            payload, info = {}, None
            lines.append(f"Pacote do app indisponível: {exc}")
        for target in targets if payload else []:
            label = getattr(target, "name", "") or target.install_dir
            client = None
            try:
                if not (target.rcon_enabled and target.admin_password):
                    raise HotReloadError("RCON desativado ou sem senha de admin neste servidor.")
                client = RconClient(target.server_ip or "127.0.0.1", int(target.rcon_port),
                                    target.admin_password)
                result = hot_reload_plugin(
                    target.install_dir, name, client.send_command,
                    payload=payload, plugin_info=info,
                    backup_root=Path(target.install_dir) / "ShooterGame" / "Saved" / "ARKLAND_PluginBackups",
                )
                line = f"{'✅' if result.ok else '❌'} {label}: {result.message}"
                if result.log_errors:
                    line += "\n     Erros no log após carregar:\n     " + "\n     ".join(result.log_errors[:3])
                lines.append(line)
            except Exception as exc:
                lines.append(f"⏭️ {label}: {exc}")
            finally:
                if client is not None:
                    try:
                        client.disconnect()
                    except Exception:
                        pass
        summary = "\n".join(lines) or "Nenhum servidor processado."
        failed = any(not line.startswith("✅") for line in lines)
        app.after(0, lambda: (
            (messagebox.showwarning if failed else messagebox.showinfo)(
                f"{name} — atualização sem reiniciar", summary, parent=app),
            _refresh_all(),
        ))

    def _do_install(plug: dict) -> None:
        if not srv.install_dir:
            messagebox.showerror(
                "Sem diretório",
                "Configure o diretório de instalação do servidor antes de instalar plugins.",
                parent=app,
            )
            return

        # Plugins ARKLAND: instalação embutida (DLL do app) — sem ZIP externo
        if plug["name"] in _ARKLAND_PLUGINS:
            name = plug["name"]
            if not messagebox.askyesno(
                f"Instalar {name}",
                f"Copiar {name} (DLL + PluginInfo + config padrão se ausente)\n"
                f"para este servidor?\n\n"
                f"{srv.install_dir}\n\n"
                "config.json existente não será sobrescrito.",
                parent=app,
            ):
                return

            def _run_bundled() -> None:
                try:
                    if name == "CustomShop":
                        shop = getattr(
                            getattr(app, "config_manager", None), "config", None
                        )
                        shop_cfg = getattr(shop, "shop", None) if shop else None
                        copied, notes = install_customshop_to_server(
                            srv.install_dir, overwrite_dlls=True, shop=shop_cfg,
                        )
                    elif name == "CustomDinoDeliver":
                        copied, notes = install_customdino_to_server(
                            srv.install_dir, overwrite_dlls=True,
                        )
                    elif name == "ArkEventHunt":
                        copied, notes = install_arkeventhunt_to_server(
                            srv.install_dir, overwrite_dlls=True,
                        )
                    elif name == "EngramLevel":
                        copied, notes = install_engramlevel_to_server(
                            srv.install_dir, overwrite_dlls=True,
                        )
                    elif name == "FazendaRecursos":
                        copied, notes = install_fazendarecursos_to_server(
                            srv.install_dir, overwrite_dlls=True,
                            server_id=str(getattr(srv, "id", "default") or "default"),
                        )
                    elif name == "Moderation":
                        copied, notes = install_moderation_to_server(
                            srv.install_dir, overwrite_dlls=True,
                        )
                    elif name == "ChatArkland":
                        asm_cm = getattr(app, "asm_config_manager", None)
                        kind = "tek" if asm_cm and any(s.id == srv.id for s in asm_cm.servers) else "classic"
                        copied, notes = install_chatarkland_to_server(
                            srv.install_dir,
                            overwrite_dlls=True,
                            server_key=f"{kind}:{srv.id}",
                            shop=app.config_manager.config.shop,
                        )
                    elif name == "StructureLimits":
                        copied, notes = install_structurelimits_to_server(
                            srv.install_dir,
                            overwrite_dlls=True,
                            map_name=str(getattr(srv, "map", "") or getattr(srv, "name", "") or ""),
                        )
                    else:
                        copied, notes = install_arkplayer_to_server(
                            srv.install_dir, overwrite_dlls=True,
                        )
                    if not copied and notes:
                        raise RuntimeError("; ".join(notes))
                    detail = ", ".join(copied[:6])
                    if notes:
                        detail += "\n\nAvisos:\n" + "\n".join(notes[:4])
                    app.after(0, lambda: (
                        messagebox.showinfo(
                            "Instalação concluída",
                            f"{name} instalado.\n\n{detail}",
                            parent=app,
                        ),
                        _refresh_all(),
                    ))
                except Exception as exc:
                    app.after(0, lambda e=exc: messagebox.showerror(
                        "Erro na instalação",
                        f"Não foi possível instalar {name}:\n{e}",
                        parent=app,
                    ))

            threading.Thread(target=_run_bundled, daemon=True).start()
            return

        path = filedialog.askopenfilename(
            title=f"Selecionar arquivo — {plug['name']}",
            filetypes=[
                ("ZIP / DLL", "*.zip *.dll"),
                ("Todos os arquivos", "*.*"),
            ],
            parent=app,
        )
        if not path:
            return

        target: Path = plug["install_to"](Path(srv.install_dir))

        def _run() -> None:
            try:
                if path.lower().endswith(".zip"):
                    _extract_zip(path, target)
                else:
                    # DLL avulsa → subdiretório com o nome-base do arquivo
                    subdir = target / Path(path).stem
                    subdir.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(path, subdir / Path(path).name)

                app.after(0, lambda: (
                    messagebox.showinfo(
                        "Instalação concluída",
                        f"{plug['name']} instalado em:\n{target}",
                        parent=app,
                    ),
                    _refresh_all(),
                ))
            except Exception as exc:
                app.after(0, lambda e=exc: messagebox.showerror(
                    "Erro na instalação",
                    f"Não foi possível instalar {plug['name']}:\n{e}",
                    parent=app,
                ))

        threading.Thread(target=_run, daemon=True).start()

    # ── Cards ─────────────────────────────────────────────────────────────────
    for i, plug in enumerate(_OFFICIAL_PLUGINS):
        card = ctk.CTkFrame(scroll, corner_radius=10, fg_color=_CARD_BG)
        card.grid(row=i, column=0, padx=4, pady=(0, 8), sticky="ew")
        card.grid_columnconfigure(0, weight=1)

        # Linha 0: nome + versão + tag + autor
        top = ctk.CTkFrame(card, fg_color="transparent")
        top.grid(row=0, column=0, padx=16, pady=(12, 4), sticky="ew")
        top.grid_columnconfigure(3, weight=1)

        ctk.CTkLabel(
            top,
            text=plug["name"],
            font=ctk.CTkFont(size=13, weight="bold"),
            anchor="w",
        ).grid(row=0, column=0, sticky="w")

        ctk.CTkLabel(
            top,
            text=f"v{plug['version']}",
            font=ctk.CTkFont(size=11),
            text_color="gray55",
        ).grid(row=0, column=1, padx=(8, 0), sticky="w")

        ctk.CTkLabel(
            top,
            text=f"  {plug['tag']}  ",
            font=ctk.CTkFont(size=10),
            fg_color=plug["tag_color"],
            corner_radius=4,
            text_color="#dddddd",
        ).grid(row=0, column=2, padx=(10, 0), sticky="w")

        ctk.CTkLabel(
            top,
            text=f"por {plug['author']}",
            font=ctk.CTkFont(size=10),
            text_color="gray45",
            anchor="e",
        ).grid(row=0, column=3, sticky="e")

        # Linha 1: descrição
        ctk.CTkLabel(
            card,
            text=plug["desc"],
            font=ctk.CTkFont(size=11),
            text_color="gray60",
            anchor="w",
            justify="left",
        ).grid(row=1, column=0, padx=16, pady=(0, 8), sticky="w")

        # Linha 2: status + botões
        bot = ctk.CTkFrame(card, fg_color="transparent")
        bot.grid(row=2, column=0, padx=12, pady=(0, 12), sticky="ew")

        status_lbl = ctk.CTkLabel(
            bot,
            text="⚪  Verificando...",
            font=ctk.CTkFont(size=11),
            text_color="gray50",
            anchor="w",
        )
        status_lbl.pack(side="left", padx=(4, 0))
        _status_labels[plug["name"]] = status_lbl

        ctk.CTkButton(
            bot,
            text="📥 Instalar",
            width=100, height=28,
            fg_color=_GREEN_DARK, hover_color=_GREEN_HOVER,
            command=lambda p=plug: _do_install(p),
        ).pack(side="right", padx=(4, 4))

        if plug["name"] in _ARKLAND_PLUGINS:
            ctk.CTkButton(
                bot,
                text="♻ Sem reiniciar",
                width=120, height=28,
                fg_color=_BLUE, hover_color=_BLUE_HOVER,
                command=lambda p=plug: _do_hot_reload(p),
            ).pack(side="right", padx=(4, 0))

        if plug["url"]:
            ctk.CTkButton(
                bot,
                text="🌐 Download",
                width=100, height=28,
                fg_color=_BLUE, hover_color=_BLUE_HOVER,
                command=lambda url=plug["url"]: webbrowser.open(url),
            ).pack(side="right", padx=(0, 0))
        elif plug["name"] in _ARKLAND_PLUGINS:
            ctk.CTkLabel(
                bot,
                text="Embutido no app",
                font=ctk.CTkFont(size=10),
                text_color="gray45",
            ).pack(side="right", padx=(0, 8))

    # Atualiza status logo após construção
    app.after(150, _refresh_all)
