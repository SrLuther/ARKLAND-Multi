"""Fixtures dos testes de integridade dos validadores: repositórios git DESCARTÁVEIS (somente em tmp_path).

Nada aqui acessa o repositório real, a rede, credenciais ou o HOME do operador.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Callable

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
COPY = ("check_release_gates.py", "check_release_continuity.py", "check_secrets.py", "check_test_integrity.py",
        "check_changelog_evidence.py", "static_analysis_baseline.py", "release_manifest.py",
        "agent_task_registry.py", "validator_integrity.py", "run_tests_isolated.py", "install_git_hooks.ps1")
ANCHOR_ID = "test-anchor"
ANCHOR_REF = f"refs/trust/validators/{ANCHOR_ID}"


@pytest.fixture(autouse=True)
def _isolated_git_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    for var in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME"):
        monkeypatch.setenv(var, str(home))
    empty = home / "empty.gitconfig"
    empty.write_text("", encoding="utf-8")
    for k, v in {"GIT_CONFIG_GLOBAL": str(empty), "GIT_CONFIG_SYSTEM": str(empty), "GIT_CONFIG_NOSYSTEM": "1",
                 "GIT_TERMINAL_PROMPT": "0", "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                 "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}.items():
        monkeypatch.setenv(k, v)
    try:  # remotos usados aqui são pastas locais (bare); a guarda de sockets continua ativa
        from ark_test_isolation import guard
        monkeypatch.setattr(guard, "GIT_NETWORK_SUBCOMMANDS", frozenset())
    except ImportError:
        pass


def git(repo: Path, *args: str) -> str:
    p = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, encoding="utf-8", check=False)
    assert p.returncode == 0, f"git {args}: {p.stderr}"
    return p.stdout.strip()


def commit(repo: Path, msg: str) -> str:
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", msg)
    return git(repo, "rev-parse", "HEAD")


def vi(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Roda o validator_integrity DO REPOSITÓRIO DESCARTÁVEL."""
    return subprocess.run([sys.executable, str(repo / "scripts/validator_integrity.py"), "--root", str(repo), *args],
                          cwd=repo, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)


def verify(repo: Path, *extra: str, anchor: bool = True, canary: bool = False, strict: bool = False
           ) -> subprocess.CompletedProcess[str]:
    args = ["verify"]
    if anchor:
        args += ["--anchor-ref", ANCHOR_REF, "--require-anchor"]
    if canary:
        args.append("--canary")
    if strict:
        args.append("--strict")
    return vi(repo, *args, *extra)


def reanchor(repo: Path) -> None:
    """O ATACANTE/OPERADOR com acesso total regenera manifesto e âncora (usado só para simular/legitimar)."""
    assert vi(repo, "generate", "--update").returncode == 0
    assert vi(repo, "anchor-create", "--id", ANCHOR_ID, "--update").returncode == 0


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    r = tmp_path / "repo"
    (r / "scripts").mkdir(parents=True)
    for name in COPY:
        src = SCRIPTS / name
        if src.is_file():
            (r / "scripts" / name).write_bytes(src.read_bytes())
    (r / ".githooks").mkdir()
    for f in (ROOT / ".githooks").iterdir():
        (r / ".githooks" / f.name).write_bytes(f.read_bytes())
    (r / "pytest.ini").write_text("[pytest]\naddopts = -p no:doctest\n", encoding="utf-8")
    (r / "docs/audits/static_baseline/config").mkdir(parents=True)
    for f in (ROOT / "docs/audits/static_baseline/config").iterdir():
        (r / "docs/audits/static_baseline/config" / f.name).write_bytes(f.read_bytes())
    (r / "docs/audits/protection_change_register.json").write_text(json.dumps({"schema": 1, "entries": []}), encoding="utf-8")
    (r / "ark_test_isolation").mkdir()
    for n in ("__init__", "guard", "plugin", "_sitecustomize", "selftest"):
        (r / "ark_test_isolation" / f"{n}.py").write_text(f"# stub de teste {n}\n", encoding="utf-8")
    (r / ".gitignore").write_text(".local/\n", encoding="utf-8")
    (r / "app.py").write_text("X = 1\n", encoding="utf-8")
    (r / "CHANGELOG.md").write_text("# c\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=r, check=True)
    git(r, "config", "core.autocrlf", "false")
    commit(r, "base")
    assert vi(r, "generate").returncode == 0
    assert vi(r, "anchor-create", "--id", ANCHOR_ID).returncode == 0
    commit(r, "manifesto")
    return r


@pytest.fixture()
def make_evidence() -> Callable[..., Path]:
    def _make(repo: Path, **over: object) -> Path:
        d = repo / ".local/evidence"
        d.mkdir(parents=True, exist_ok=True)
        log = d / "suite.log"
        log.write_text("..\n=== 5 passed, 1 skipped in 0.50s ===\n", encoding="utf-8")
        import hashlib
        data: dict[str, object] = {"exit_code": 0, "passed": 5, "failed": 0, "errors": 0, "skipped": 1, "isolated": True,
                                   "commit": git(repo, "rev-parse", "HEAD"), "log": "suite.log",
                                   "log_sha256": hashlib.sha256(log.read_bytes()).hexdigest()}
        data.update(over)
        path = d / "full_suite_result.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return path
    return _make



def load_vi_module(repo: Path, name: str = "vi_mod"):  # type: ignore[no-untyped-def]  # modulo carregado dinamicamente do repo descartavel
    """Importa o validator_integrity DO repositorio descartavel (com verificacao explicita de None)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, repo / "scripts/validator_integrity.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod
