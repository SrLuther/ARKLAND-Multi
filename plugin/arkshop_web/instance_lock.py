"""Lock exclusivo de arquivo entre processos (WEB-05).

Diferente do arquivo de PID, o lock do sistema operacional é liberado pelo
próprio SO quando o processo morre e nunca "falha aberto" por PID reutilizado.
Usado para que apenas UM processo mantenha o Gateway Discord do Lumo.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import IO


class ExclusiveFileLock:
    """Lock não bloqueante e exclusivo sobre o primeiro byte de um arquivo."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._stream: IO[bytes] | None = None

    @property
    def held(self) -> bool:
        return self._stream is not None

    def acquire(self) -> bool:
        """Tenta obter o lock; ``False`` se outro processo o detém ou se não for possível."""
        if self._stream is not None:
            return True
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            stream = open(self.path, "a+b")
        except OSError:
            return False
        try:
            stream.seek(0)
            if sys.platform == "win32":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            stream.close()
            return False
        self._stream = stream
        try:
            stream.truncate(0)
            stream.write(str(os.getpid()).encode("ascii"))
            stream.flush()
        except OSError:
            pass  # o PID é só informativo; o lock já está retido
        return True

    def release(self) -> None:
        """Libera o lock (idempotente)."""
        stream, self._stream = self._stream, None
        if stream is None:
            return
        try:
            stream.seek(0)
            if sys.platform == "win32":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        finally:
            stream.close()
