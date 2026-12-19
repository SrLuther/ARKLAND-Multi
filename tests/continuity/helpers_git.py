"""Helpers git para testes de continuidade (modulo nao-conftest para evitar colisao com tests/conftest.py)."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

FAKE_NAME = "Fake Tester"
FAKE_EMAIL = "fake-tester@example.invalid"


def git(cwd: Path, *args: str) -> str:
    """Executa git num repo descartavel (com check)."""
    p = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, encoding="utf-8", check=False)
    if p.returncode != 0:
        raise AssertionError(f"git {args} falhou: {p.stderr}")
    return p.stdout.strip()


def write_version(repo: Path, ver: str) -> None:
    (repo / "src").mkdir(exist_ok=True)
    (repo / "src" / "version.py").write_text(f'APP_VERSION: str = "{ver}"\n', encoding="utf-8")
    (repo / "version.json").write_text(json.dumps({"version": ver}), encoding="utf-8")
    (repo / "setup.iss").write_text(f'#define ReleaseVersion "{ver}"\n', encoding="utf-8")


def commit(repo: Path, msg: str, **files: str) -> str:
    for rel, content in files.items():
        p = repo / rel.replace("__", "/")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", msg)
    return git(repo, "rev-parse", "HEAD")


class Env:
    """Par (remoto bare, clone de trabalho)."""

    def __init__(self, base: Path) -> None:
        self.base = base
        self.bare = base / "remote.git"
        self.work = base / "work"
        self.bare.mkdir(parents=True)
        self.work.mkdir(parents=True)
        git(self.bare, "init", "-q", "--bare", "-b", "main")
        git(self.work, "init", "-q", "-b", "main")
        git(self.work, "remote", "add", "origin", str(self.bare))
        (self.work / ".gitignore").write_text("bin/\nobj/\n__pycache__/\nignored.log\n", encoding="utf-8")
        write_version(self.work, "1.0.0")
        commit(self.work, "initial", **{"CHANGELOG.md": "# Changelog\n\n## [1.0.0] - 2026-01-01\n\n- inicial\n"})
        git(self.work, "tag", "v1.0.0")
        git(self.work, "push", "-q", "origin", "main", "--tags")
        git(self.work, "fetch", "-q", "origin")  # grava FETCH_HEAD e refs/remotes
        # worktree auxiliar para simular "outra maquina"
        self.other = base / "other"
        git(base, "clone", "-q", str(self.bare), str(self.other))

    def release_commit(self, ver: str) -> str:
        """Prepara um commit de release `ver` em work (versao + CHANGELOG)."""
        write_version(self.work, ver)
        cl = (self.work / "CHANGELOG.md").read_text(encoding="utf-8")
        (self.work / "CHANGELOG.md").write_text(cl.replace("# Changelog\n", f"# Changelog\n\n## [{ver}] - 2026-02-01\n\n- novo\n", 1), encoding="utf-8")
        git(self.work, "add", "-A")
        git(self.work, "commit", "-q", "-m", f"release: v{ver}")
        return git(self.work, "rev-parse", "HEAD")


def codes(report: dict) -> set[str]:
    return {f["code"] for f in report["findings"] if f["severity"] == "block"}
