"""Utilitários dos testes de gates: repositórios git DESCARTÁVEIS (somente em tmp_path)."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
PLUGIN_NAMES = ("CustomShop", "CustomDinoDeliver", "ArkPlayer", "ArkEventHunt", "EngramLevel",
                "FazendaRecursos", "ChatArkland", "StructureLimits", "Moderation")

_GIT_ENV = {
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
}


def git(repo: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, encoding="utf-8",
                          env={**os.environ, **_GIT_ENV}, check=False)
    assert proc.returncode == 0, f"git {args} falhou: {proc.stderr}"
    return proc.stdout.strip()


def init_repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    git(path, "init", "-q", "-b", "main")
    git(path, "config", "core.autocrlf", "false")
    return path


def write(repo: Path, rel: str, text: str | bytes) -> None:
    target = repo / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(text, bytes):
        target.write_bytes(text)
    else:
        target.write_text(text, encoding="utf-8", newline="\n")


def commit(repo: Path, message: str) -> str:
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message)
    return git(repo, "rev-parse", "HEAD")


def run_script(script: Path, *args: str, cwd: Path | None = None,
               env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(script), *args], cwd=cwd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env={**os.environ, **(env or {})}, check=False)


def version_py(app: str, entries: list[tuple[str, list[str]]]) -> str:
    body = ""
    for version, changes in entries:
        items = "".join(f"            {c!r},\n" for c in changes)
        body += f'    {{"version": "{version}", "date": "2026-01-01", "changes": [\n{items}        ]}},\n'
    return f'APP_VERSION: str = "{app}"\nBUILD_DATE: str = "2026-01-01"\nCHANGELOG: list[dict] = [\n{body}]\n'
