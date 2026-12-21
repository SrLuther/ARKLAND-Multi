"""WEB-09: nenhum teste grava/le credenciais REAIS (cloud_credentials.json); APPDATA/HOME sao por teste em tmp."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

from ark_test_isolation import plugin as iso

ROOT = Path(__file__).resolve().parents[1]


def _real_creds_stat() -> tuple[bool, int, int]:
    """(existe, tamanho, mtime_ns) do arquivo REAL via Known Folders; nunca le o conteudo."""
    roaming = iso._known_folders().get("roaming")
    if not roaming:
        return (False, 0, 0)
    f = Path(roaming) / "ARKLAND-ServerManager" / "cloud_credentials.json"
    try:
        st = f.stat()
    except OSError:
        return (False, 0, 0)
    return (True, st.st_size, st.st_mtime_ns)


def test_user_dir_variables_point_inside_tmp_path(tmp_path_factory: pytest.TempPathFactory) -> None:
    base = Path(tmp_path_factory.getbasetemp()).resolve()
    for var in ("APPDATA", "LOCALAPPDATA", "USERPROFILE", "HOME"):
        value = Path(os.environ[var]).resolve()
        assert base in value.parents, f"{var} nao aponta para o tmp do pytest"
    real_profile = iso._known_folders().get("profile")
    if real_profile:
        assert Path(os.environ["USERPROFILE"]).resolve() != Path(real_profile).resolve()


def test_save_ai_keys_with_sentinel_never_touches_real_credentials() -> None:
    sys.path.insert(0, str(ROOT / "src"))
    sys.path.insert(0, str(ROOT))
    from src import crash_ai

    before = _real_creds_stat()
    sentinel = "SENTINELA-FICTICIA-NAO-E-CREDENCIAL"
    crash_ai.save_ai_keys(nvidia_api_key=sentinel, openai_api_key="")
    written = Path(os.environ["APPDATA"]) / "ARKLAND-ServerManager" / "cloud_credentials.json"
    assert written.is_file() and json.loads(written.read_text(encoding="utf-8"))["nvidia_api_key"] == sentinel
    assert _real_creds_stat() == before  # arquivo real intocado (existencia, tamanho e mtime iguais)
