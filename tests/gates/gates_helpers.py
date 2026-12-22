"""Utilitários dos testes de gates: repositórios git DESCARTÁVEIS (somente em tmp_path)."""
from __future__ import annotations

import hashlib
import json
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


GUARD_FILES = ("ark_test_isolation/__init__.py", "ark_test_isolation/guard.py", "ark_test_isolation/plugin.py",
               "ark_test_isolation/_sitecustomize.py", "ark_test_isolation/selftest.py", "pytest.ini",
               "scripts/run_tests_isolated.py")


def canon_sha(data: dict[str, object]) -> str:
    blob = json.dumps({k: v for k, v in data.items() if k not in ("evidence_sha256", "binding")}, sort_keys=True,
                      ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def make_executor_evidence(repo: Path, out_dir: Path, log_name: str = "suite.junit.xml", *, resign: bool = True,
                           **over: object) -> Path:
    """Evidência no formato REAL do executor (digest, junit, hashes da guarda) para o repo descartável ``repo``.

    ``over`` altera campos; ``resign=False`` mantém o digest original (simula adulteração manual)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    junit = b"<testsuite tests='11' failures='0' errors='0' skipped='1'/>"
    (out_dir / log_name).write_bytes(junit)
    guard: dict[str, str] = {}
    for rel in GUARD_FILES:
        f = repo / rel
        if not f.is_file():
            write(repo, rel, f"# guarda ficticia {rel}\n")
        guard[rel] = hashlib.sha256(f.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    data: dict[str, object] = {
        "schema_version": 1, "tool": "run_tests_isolated", "exit_code": 0, "pytest_exit_code": 0, "invalid_reasons": [],
        "passed": 10, "failed": 0, "errors": 0, "skipped": 1, "tests_total": 11, "isolated": True,
        "isolation_valid": True, "nested": False, "dirty": False, "provenance_complete": True,
        "selection_narrowed": False, "suite": "all", "selftest": {"passed": True},
        "handshake_end": {"violations": 0, "guard_blocks_at_end": True, "guard_tampered": False},
        "guard_files_sha256": guard, "commit": git(repo, "rev-parse", "HEAD"),
        "tree": git(repo, "rev-parse", "HEAD^{tree}"), "log": log_name,
        "log_sha256": hashlib.sha256(junit).hexdigest(), "junit_sha256": hashlib.sha256(junit).hexdigest()}
    data.update(over)
    if resign:
        data["evidence_sha256"] = canon_sha(data)
    else:
        data.setdefault("evidence_sha256", "0" * 64)
    path = out_dir / "run.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path
