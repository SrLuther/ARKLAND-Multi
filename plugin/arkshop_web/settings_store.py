"""Escrita atômica e leitura segura do ``settings.json`` do WebStore (WEB-03).

* escrita em arquivo temporário + ``os.replace`` sob lock de processo, mantendo
  ``<arquivo>.bak`` com a última versão válida;
* leitura corrompida nunca vira "defaults" em silêncio: tenta o ``.bak`` e,
  antes de qualquer nova gravação sobre um arquivo ilegível, o original é
  preservado em ``<arquivo>.corrupt-<timestamp>``.
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import threading
import time
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Any

log = logging.getLogger("arkshop.settings_store")
_WRITE_LOCK = threading.RLock()


def settings_transaction() -> AbstractContextManager[bool]:
    """Lock (reentrante) para ler-modificar-gravar o settings sem perder alterações.

    Uso: ``with settings_transaction(): s = load(); s[k] = v; save(s)``. É o mesmo lock da
    gravação atômica; vale para threads do mesmo processo (o WebStore é um processo só).
    """
    return _WRITE_LOCK


def _is_valid_json_object(path: Path) -> bool:
    try:
        return isinstance(json.loads(path.read_text(encoding="utf-8")), dict)
    except (OSError, ValueError):
        return False


def write_text_atomic(path: Path, text: str) -> None:
    """Grava ``text`` em ``path`` de forma atômica; preserva a versão anterior em ``.bak``."""
    path = Path(path)
    with _WRITE_LOCK:
        if path.exists():
            if _is_valid_json_object(path):
                shutil.copy2(path, path.with_name(path.name + ".bak"))
            else:
                stamp = time.strftime("%Y%m%d-%H%M%S")
                keep = path.with_name(f"{path.name}.corrupt-{stamp}")
                shutil.copy2(path, keep)
                log.error("settings ilegível preservado em %s antes de nova gravação", keep.name)
        tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        try:
            with tmp.open("w", encoding="utf-8", newline="") as stream:
                stream.write(text)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(tmp, path)
        finally:
            if tmp.exists():
                tmp.unlink(missing_ok=True)


def read_json_object(path: Path) -> dict[str, Any]:
    """Lê o JSON (objeto) de ``path``; se ilegível usa ``.bak``; senão levanta ``ValueError``."""
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
        raise ValueError("settings.json não é um objeto JSON")
    except (OSError, ValueError) as primary:
        backup = path.with_name(path.name + ".bak")
        log.error("settings ilegível (%s); tentando o backup %s", type(primary).__name__, backup.name)
        if backup.is_file():
            try:
                data = json.loads(backup.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return data
            except (OSError, ValueError):
                pass
        raise ValueError("settings.json corrompido e sem backup válido") from primary
