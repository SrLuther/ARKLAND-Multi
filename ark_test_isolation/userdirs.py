"""Redirecionamento por teste das pastas de usuario (APPDATA/LOCALAPPDATA/USERPROFILE/HOME) para diretorios temporarios.

Segunda barreira (WEB-09): alem do sandbox da sessao, cada teste recebe pastas proprias, de modo que nenhum teste
leia/grave ``cloud_credentials.json`` (ou qualquer arquivo de ``ARKLAND-ServerManager``) do operador, nem herde
estado de outro teste, mesmo se o plugin de isolamento nao estiver ativo.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

USER_DIR_VARS = ("APPDATA", "LOCALAPPDATA", "USERPROFILE", "HOME")


def redirect_user_dirs(monkeypatch: pytest.MonkeyPatch, base: Path) -> dict[str, Path]:
    """Aponta as variaveis de pasta de usuario para subpastas de ``base`` (que deve ser temporaria)."""
    dirs = {"APPDATA": base / "AppData" / "Roaming", "LOCALAPPDATA": base / "AppData" / "Local",
            "USERPROFILE": base / "home", "HOME": base / "home"}
    for d in set(dirs.values()):
        d.mkdir(parents=True, exist_ok=True)
    for var, path in dirs.items():
        monkeypatch.setenv(var, str(path))
    if os.name == "nt":
        monkeypatch.setenv("HOMEDRIVE", os.path.splitdrive(str(dirs["HOME"]))[0])
        monkeypatch.setenv("HOMEPATH", os.path.splitdrive(str(dirs["HOME"]))[1])
    return dirs
