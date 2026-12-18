"""Atualização de plugin ARKLAND sem reiniciar o servidor.

Usa os comandos do ArkApi ``plugins.unload <nome>`` e ``plugins.load <nome>`` via
RCON. Entre a descarga e a carga a DLL deixa de estar bloqueada pelo processo e é
substituída. Antes de qualquer alteração é feita uma cópia nova e datada da pasta
do plugin (sem ``config.json`` ser tocado) com SHA-256 de cada arquivo. Se a carga
da versão nova não for confirmada, os arquivos anteriores são restaurados e o
plugin anterior é carregado de novo.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Mapping

from .plugin_versions import OFFICIAL_PLUGINS, server_plugin_dir

RconCommand = Callable[[str], str]
"""Executa um comando RCON e devolve a resposta; deve levantar exceção se falhar."""

_WIN64 = Path("ShooterGame") / "Binaries" / "Win64"
_PLUGINS = _WIN64 / "ArkApi" / "Plugins"

HOT_RELOAD_BLOCKED: dict[str, str] = {
    "EngramLevel": "deve ser instalado somente com o mapa parado",
    "StructureLimits": "trocar a DLL descarta a certificação do inventário e suspende a fiscalização",
    "ArkEventHunt": "tem falha conhecida na inicialização que já derrubou mapas ao carregar",
}
"""Plugins que nunca devem ser recarregados com o servidor em execução."""


class HotReloadError(RuntimeError):
    """Falha que impediu a atualização; quando levantada antes da descarga, nada mudou."""


@dataclass
class HotReloadResult:
    """Resultado de uma atualização sem reinício em um servidor."""

    ok: bool
    rolled_back: bool = False
    backup_dir: str = ""
    message: str = ""
    log_errors: list[str] = field(default_factory=list)


def _dependents(install_dir: str, plugin_name: str) -> list[str]:
    root = Path(install_dir) / _PLUGINS
    names: list[str] = []
    if not root.is_dir():
        return names
    for info in sorted(root.glob("*/PluginInfo.json")):
        if info.parent.name.casefold() == plugin_name.casefold():
            continue
        try:
            deps = json.loads(info.read_text(encoding="utf-8-sig")).get("Dependencies") or []
        except (OSError, ValueError, AttributeError):
            continue
        if any(isinstance(dep, str) and dep.casefold() == plugin_name.casefold() for dep in deps):
            names.append(info.parent.name)
    return names


def hot_reload_block_reason(install_dir: str, plugin_name: str) -> str | None:
    """Motivo pelo qual o plugin não pode ser trocado com o servidor ligado, ou None."""
    if plugin_name in HOT_RELOAD_BLOCKED:
        return f"{plugin_name} {HOT_RELOAD_BLOCKED[plugin_name]}."
    if plugin_name not in OFFICIAL_PLUGINS:
        return f"{plugin_name} não é um plugin ARKLAND gerenciado pelo app."
    dependents = _dependents(install_dir, plugin_name)
    if dependents:
        return (f"{plugin_name} é dependência de {', '.join(dependents)}; "
                "descarregá-lo com o servidor ligado pode derrubar esses plugins.")
    return None


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _backup(plugin_dir: Path, names: list[str], backup_root: Path, plugin_name: str) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    target = backup_root / f"{plugin_name}-{stamp}"
    target.mkdir(parents=True, exist_ok=False)  # nunca sobrescreve um backup existente
    files = []
    for name in names:
        source = plugin_dir / name
        if not source.is_file():
            continue
        copy = target / name
        shutil.copy2(source, copy)
        source_hash, copy_hash = _sha256(source), _sha256(copy)
        if source_hash != copy_hash:
            raise HotReloadError(f"Backup inconsistente para {name}; nada foi alterado.")
        files.append({"name": name, "size": copy.stat().st_size, "sha256": copy_hash,
                      "source": str(source)})
    (target / "MANIFEST.json").write_text(
        json.dumps({"plugin": plugin_name, "created": stamp, "files": files}, indent=2),
        encoding="utf-8",
    )
    return target


def _latest_log(install_dir: str) -> Path | None:
    logs = list((Path(install_dir) / _WIN64 / "logs").glob("ArkApi_*.log"))
    return max(logs, key=lambda entry: entry.stat().st_mtime_ns) if logs else None


def _read_from(path: Path | None, offset: int) -> str:
    if path is None or not path.is_file():
        return ""
    with path.open("rb") as stream:
        stream.seek(offset)
        return stream.read().decode("utf-8", errors="replace")


def _copy_payload(plugin_dir: Path, payload: Mapping[str, Path], dll_name: str,
                  plugin_info: Path | None) -> None:
    # DLL principal por último, como no instalador do app.
    ordered = [(n, p) for n, p in payload.items() if n != dll_name] + [(dll_name, payload[dll_name])]
    for name, source in ordered:
        shutil.copy2(source, plugin_dir / name)
    if plugin_info is not None:
        shutil.copy2(plugin_info, plugin_dir / "PluginInfo.json")


def hot_reload_plugin(
    install_dir: str,
    plugin_name: str,
    rcon: RconCommand,
    *,
    payload: Mapping[str, Path],
    plugin_info: Path | None,
    backup_root: Path,
    settle_seconds: float = 20.0,
    sleep: Callable[[float], None] = time.sleep,
) -> HotReloadResult:
    """Troca a DLL de um plugin ARKLAND com o servidor ligado.

    Levanta :class:`HotReloadError` quando a operação é recusada antes da descarga
    (nada foi alterado) ou quando a descarga não é confirmada. Depois da descarga,
    falhas de carga resultam em restauração e são informadas no resultado.
    """
    reason = hot_reload_block_reason(install_dir, plugin_name)
    if reason:
        raise HotReloadError(reason)
    dll_name = OFFICIAL_PLUGINS[plugin_name]["dll"]
    plugin_dir = server_plugin_dir(install_dir, plugin_name)
    if not (plugin_dir / dll_name).is_file():
        raise HotReloadError(f"{plugin_name} não está instalado neste servidor; use Instalar.")
    if dll_name not in payload or not Path(payload[dll_name]).is_file():
        raise HotReloadError(f"{dll_name} não foi encontrado no pacote do app.")
    if any(not Path(source).is_file() for source in payload.values()):
        raise HotReloadError("Pacote do plugin incompleto no app.")

    try:
        rcon("ListPlayers")
    except Exception as exc:
        raise HotReloadError(
            f"RCON não respondeu ({exc}). O servidor precisa estar ligado e pronto."
        ) from exc

    names = sorted({*payload.keys(), "PluginInfo.json"})
    backup = _backup(plugin_dir, names, backup_root, plugin_name)
    log = _latest_log(install_dir)
    offset = log.stat().st_size if log else 0

    unload = rcon(f"plugins.unload {plugin_name}")
    if "Successfully unloaded" not in unload:
        raise HotReloadError(f"O servidor não confirmou a descarga: {unload.strip()}")

    try:
        _copy_payload(plugin_dir, payload, dll_name, plugin_info)
        load = rcon(f"plugins.load {plugin_name}")
        loaded = "Successfully loaded" in load
        failure = "" if loaded else load.strip()
    except Exception as exc:  # cópia ou RCON falhou depois da descarga
        loaded, failure = False, str(exc)

    if not loaded:
        restored = ""
        try:
            for name in names:
                saved = backup / name
                if saved.is_file():
                    shutil.copy2(saved, plugin_dir / name)
            restored = rcon(f"plugins.load {plugin_name}")
        except Exception as exc:
            restored = f"falhou: {exc}"
        ok_restore = "Successfully loaded" in restored
        return HotReloadResult(
            ok=False, rolled_back=True, backup_dir=str(backup),
            message=(f"A versão nova não carregou ({failure}). Arquivos anteriores restaurados; "
                     + ("plugin anterior carregado novamente." if ok_restore
                        else f"ATENÇÃO: o plugin anterior também não carregou ({restored.strip()}).")),
        )

    sleep(settle_seconds)
    marker = f"[{plugin_name}]"
    errors = [
        line.strip() for line in _read_from(log, offset).splitlines()
        if marker in line and ("][error]" in line or "][critical]" in line)
    ]
    return HotReloadResult(ok=True, backup_dir=str(backup), log_errors=errors,
                           message=f"{plugin_name} atualizado sem reiniciar.")
