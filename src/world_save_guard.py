"""Plan ASE launches from the active world header without converting save data.

ASE stores its save version as a little-endian int16 at offset zero. A launch
preference is not evidence of the format already present on disk.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path


@dataclass(frozen=True)
class WorldLaunchPlan:
    """Effective launch mode and whether the requested write format is pending."""

    allowed: bool
    launch_mode: str
    detected_version: int | None
    migration_pending: bool
    reason: str
    # Preenchido com defer_audit=True: grava a auditoria (hash SHA-256 do mundo) e devolve
    # um aviso (vazio se ok). Deve rodar numa thread de trabalho ANTES de iniciar o processo.
    audit: Callable[[], str] | None = field(default=None, compare=False, repr=False)


def without_save_format_flags(extra_args: str) -> str:
    """Remove manually supplied save flags before adding the verified mode."""
    return re.sub(
        r"(?i)(?<!\S)-(?:old|new)saveformat(?!\S)", "", extra_args,
    ).strip()


def launch_flag_for_mode(launch_mode: str) -> str:
    """Single save-format flag for the verified mode (empty for the default mode)."""
    return {"old": "-oldsaveformat", "new": "-newsaveformat"}.get(launch_mode, "")


def _audit_decision(
    saved: Path, server_id: str, world: Path, version: int,
    desired: str, effective: str,
) -> None:
    """Persist a format decision with a hash of the world left untouched."""
    digest = hashlib.sha256()
    with world.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    stat = world.stat()
    audit = saved / "Config" / "ARKLAND" / "world_save_guard"
    audit.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    record = {
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "server_id": server_id,
        "world": str(world),
        "save_version": version,
        "desired_format": desired,
        "effective_format": effective,
        "migration_pending": desired != effective,
        "world_size": stat.st_size,
        "world_mtime_utc": datetime.fromtimestamp(stat.st_mtime, UTC).isoformat(),
        "world_sha256": digest.hexdigest(),
    }
    (audit / f"{stamp}.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8",
    )


def plan_world_launch(
    install_dir: str, save_directory: str, map_name: str,
    use_old_save_format: bool, server_id: str,
    use_new_save_format: bool = False,
    defer_audit: bool = False,
) -> WorldLaunchPlan:
    """Choose a loader compatible with the on-disk world, keeping migration pending.

    Versions 8, 9 and 11 are the ASE versions recognized here. A version 11
    world uses `-newsaveformat`; version 8 uses `-oldsaveformat`. Version 9 uses
    the default mode. This function never converts or replaces a world.
    `use_new_save_format` wins over `use_old_save_format`, as in the flag builders;
    callers must then emit only the flag of `launch_mode` (see `launch_flag_for_mode`).

    O SHA-256 do mundo (leitura integral, centenas de MB) vai na auditoria, não na decisão,
    que depende só do cabeçalho. `defer_audit=True` devolve a auditoria em `plan.audit` para
    o chamador executá-la na thread de trabalho antes de abrir o processo; a verificação
    não é removida nem adiada para depois do início do servidor.
    """
    prefer_old = use_old_save_format and not use_new_save_format
    desired = "legacy" if prefer_old else "modern"
    saved = Path(install_dir) / "ShooterGame" / "Saved"
    directory = (save_directory or "").strip() or "savegame"
    if Path(directory).name != directory or directory in {".", ".."}:
        return WorldLaunchPlan(False, "blocked", None, False, "Diretório de save inválido.")
    if Path(map_name).name != map_name or not map_name:
        return WorldLaunchPlan(False, "blocked", None, False, "Mapa inválido.")
    world_dir = saved / directory
    world = world_dir / f"{map_name}.ark"
    try:
        if not world.is_file():
            other_data = []
            for candidate in (world_dir, saved / "SavedArks", saved / "SavedArksLocal"):
                if candidate.is_dir():
                    other_data.extend(
                        path for pattern in ("*.ark", "*.arkprofile", "*.arktribe")
                        for path in candidate.glob(pattern) if path.is_file()
                    )
            if other_data:
                return WorldLaunchPlan(
                    False, "blocked", None, False,
                    f"Mundo {world.name} ausente, mas há dados ARK em {saved}; "
                    "inicialização bloqueada para evitar mundo vazio.",
                )
            mode = "old" if prefer_old else "new"
            return WorldLaunchPlan(True, mode, None, False, "Mundo novo; usando preferência administrativa.")
        with world.open("rb") as stream:
            header = stream.read(2)
        if len(header) != 2:
            return WorldLaunchPlan(False, "blocked", None, False, "Cabeçalho do mundo incompleto.")
        version = int.from_bytes(header, "little")
        if version not in {8, 9, 11}:
            return WorldLaunchPlan(
                False, "blocked", version, False,
                f"Versão {version} do mundo não reconhecida; arquivos preservados.",
            )
        mode = {8: "old", 9: "default", 11: "new"}[version]
        effective = "legacy" if mode == "old" else "modern"
        def run_audit() -> str:
            try:
                _audit_decision(saved, server_id, world, version, desired, effective)
            except OSError as exc:
                # The decision rests on the header alone; a full disk or denied write in
                # Saved/Config must not keep a healthy world from starting (PLG-07).
                return f" Auditoria não gravada ({exc})."
            return ""

        audit_note = "" if defer_audit else run_audit()
        pending = desired != effective
        reason = (
            f"Mundo {world.name} versão {version}; carregamento com {mode}. "
            + ("Mudança de formato pendente de conversão validada; save atual preservado."
               if pending else "Preferência aplicada à inicialização.")
            + audit_note
        )
        return WorldLaunchPlan(True, mode, version, pending, reason, run_audit if defer_audit else None)
    except OSError as exc:
        return WorldLaunchPlan(
            False, "blocked", None, False,
            f"Não foi possível verificar o mundo sem risco de sobrescrita: {exc}",
        )


def run_deferred_audit(plan: WorldLaunchPlan) -> str:
    """Executa a auditoria adiada de `plan` (se houver); devolve aviso ou vazio. Nunca levanta."""
    if plan.audit is None:
        return ""
    try:
        return plan.audit()
    except Exception as exc:  # noqa: BLE001 - a auditoria nunca impede o início
        return f" Auditoria não gravada ({exc})."
