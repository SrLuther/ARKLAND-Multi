"""Cenário §17 11 (novo erro de análise estática) e 15; um teste end-to-end com ferramentas reais."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

from .gates_helpers import ROOT, SCRIPTS, commit, init_repo, run_script, write

SCRIPT = SCRIPTS / "static_analysis_baseline.py"
CONFIG_SRC = ROOT / "docs/audits/static_baseline/config"

FAKE = r'''
import json, sys
from pathlib import Path
tool = sys.argv[1]
args = sys.argv[2:]
if "--version" in args:
    print(tool + " fake 0.0"); sys.exit(0)
def diags(path):
    p = Path(path)
    text = p.read_text(encoding="utf-8") if p.is_file() else ""
    return [(path, i + 1) for i, line in enumerate(text.splitlines()) if "BAD" in line]
if tool == "ruff":
    files = [a for a in args if a.endswith(".py")]
    out = [{"filename": str(Path(f).resolve()), "code": "F401", "message": "bad", "location": {"row": n, "column": 1}}
           for f in files for _, n in diags(f)]
    print(json.dumps(out)); sys.exit(1 if out else 0)
if tool == "mypy":
    arg = [a for a in args if a.startswith("@")][0][1:]
    files = Path(arg).read_text(encoding="utf-8").split()
    lines = [f"{f}:{n}: error: bad thing  [assignment]" for f in files for _, n in diags(f)]
    print("\n".join(lines)); sys.exit(1 if lines else 0)
if tool == "pyright":
    files = [a for a in args if a.endswith(".py")]
    out = {"generalDiagnostics": [{"file": str(Path(f).resolve()), "severity": "error", "message": "bad",
           "rule": "reportAssignmentType", "range": {"start": {"line": n - 1, "character": 0}}} for f in files for _, n in diags(f)]}
    print(json.dumps(out)); sys.exit(1 if out["generalDiagnostics"] else 0)
'''


def _copy_config(repo: Path) -> None:
    """Copia as configs versionadas por leitura/escrita (sem copystat na árvore de origem)."""
    for cfg in CONFIG_SRC.iterdir():
        write(repo, f"docs/audits/static_baseline/config/{cfg.name}", cfg.read_bytes())


def _fake_env(tmp_path: Path) -> dict[str, str]:
    fake = tmp_path / "fake_tool.py"
    fake.write_text(FAKE, encoding="utf-8")
    return {f"ARKLAND_STATIC_TOOL_{t.upper()}": json.dumps([sys.executable, str(fake), t]) for t in ("ruff", "mypy", "pyright")}


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    r = init_repo(tmp_path / "repo")
    _copy_config(r)
    write(r, "src/a.py", "x = 1  # BAD\ny = 2\n")
    write(r, "scripts/b.py", "ok = 1\n")
    commit(r, "base")
    return r


def _run(repo: Path, env: dict[str, str], *args: str):
    return run_script(SCRIPT, "--root", str(repo), *args, env=env)


def test_update_check_and_scenario11_new_error_blocks(repo: Path, tmp_path: Path) -> None:
    env = _fake_env(tmp_path)
    assert _run(repo, env, "check").returncode == 2  # baseline ausente => fail-closed (cenário 15)
    proc = _run(repo, env, "update", "--initial")
    assert proc.returncode == 0, proc.stderr
    base = json.loads((repo / "docs/audits/static_baseline/baseline.json").read_text(encoding="utf-8"))
    assert base["totals"] == {"ruff": 1, "mypy": 1, "pyright": 1}
    assert "NAO aprova" in base["note"] or "Nao aprova" in base["note"]
    assert _run(repo, env, "check").returncode == 0
    write(repo, "scripts/b.py", "ok = 1\nnovo = 2  # BAD\n")
    proc = _run(repo, env, "check")
    assert proc.returncode == 1
    assert "ruff/scripts: 0 -> 1" in proc.stdout and "mypy/scripts/assignment: 0 -> 1" in proc.stdout
    assert "scripts/b.py:2" in proc.stdout  # imprime os novos diagnósticos
    # --touched compara por arquivo
    assert _run(repo, env, "check", "--touched").returncode == 1


def test_fixing_errors_is_allowed_but_update_cannot_increase(repo: Path, tmp_path: Path) -> None:
    env = _fake_env(tmp_path)
    assert _run(repo, env, "update", "--initial").returncode == 0
    write(repo, "src/c.py", "z = 1  # BAD\n")
    proc = _run(repo, env, "update")
    assert proc.returncode == 1 and "não pode aumentar" in proc.stdout
    assert _run(repo, env, "update", "--allow-increase").returncode == 1  # sem justificativa
    assert _run(repo, env, "update", "--allow-increase", "--justification", "novo modulo legado importado").returncode == 0
    base = json.loads((repo / "docs/audits/static_baseline/baseline.json").read_text(encoding="utf-8"))
    assert base["totals"]["ruff"] == 2 and base["history"][-1]["justification"].startswith("novo modulo")
    write(repo, "src/a.py", "x = 1\n")  # correção reduz
    assert _run(repo, env, "update").returncode == 0
    assert json.loads((repo / "docs/audits/static_baseline/baseline.json").read_text(encoding="utf-8"))["totals"]["ruff"] == 1


def test_strict_zero_fails_while_any_diagnostic_exists(repo: Path, tmp_path: Path) -> None:
    env = _fake_env(tmp_path)
    proc = _run(repo, env, "strict-zero")
    assert proc.returncode == 1 and "release oficial permanece bloqueada" in proc.stdout
    write(repo, "src/a.py", "x = 1\n")
    assert _run(repo, env, "strict-zero").returncode == 0


def test_scenario15_unreadable_baseline_or_missing_tool_fails_closed(repo: Path, tmp_path: Path) -> None:
    env = _fake_env(tmp_path)
    assert _run(repo, env, "update", "--initial").returncode == 0
    (repo / "docs/audits/static_baseline/baseline.json").write_text("{corrompido", encoding="utf-8")
    assert _run(repo, env, "check").returncode == 2
    broken = {**env, "ARKLAND_STATIC_TOOL_RUFF": json.dumps([str(tmp_path / "nao_existe.exe")])}
    assert _run(repo, broken, "strict-zero").returncode == 2


@pytest.mark.parametrize("name, text", [
    ("ruff.toml", 'exclude = ["src"]\n'),
    ("ruff.toml", '[lint.per-file-ignores]\nper-file-ignores = {"src/*" = ["F"]}\n'),
    ("mypy.ini", "[mypy-src.*]\nignore_errors = True\n"),
    ("mypy.ini", "exclude = src/\n"),
])
def test_artificial_exclusions_in_config_are_rejected(repo: Path, tmp_path: Path, name: str, text: str) -> None:
    path = repo / "docs/audits/static_baseline/config" / name
    path.write_text(path.read_text(encoding="utf-8") + "\n" + text, encoding="utf-8")
    proc = _run(repo, _fake_env(tmp_path), "update", "--initial")
    assert proc.returncode == 2 and "proibid" in proc.stderr


def test_pyright_config_with_exclude_is_rejected(repo: Path, tmp_path: Path) -> None:
    path = repo / "docs/audits/static_baseline/config/pyrightconfig.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["exclude"] = ["src"]
    path.write_text(json.dumps(data), encoding="utf-8")
    assert _run(repo, _fake_env(tmp_path), "update", "--initial").returncode == 2


def test_config_change_without_baseline_update_blocks(repo: Path, tmp_path: Path) -> None:
    env = _fake_env(tmp_path)
    assert _run(repo, env, "update", "--initial").returncode == 0
    path = repo / "docs/audits/static_baseline/config/mypy.ini"
    path.write_text(path.read_text(encoding="utf-8") + "\n; mudou\n", encoding="utf-8")
    assert _run(repo, env, "check").returncode == 2


@pytest.mark.skipif(not os.environ.get("STATICBL_TOOLS_DIR"),
                    reason="defina STATICBL_TOOLS_DIR (pasta Scripts da venv com mypy) para o teste real")
def test_end_to_end_with_real_mypy(tmp_path: Path) -> None:
    """Ferramenta REAL (mypy). O ruff real é bloqueado pela guarda de subprocessos do isolamento
    (executável fora da allowlist); ele é verificado fora do pytest (ver relatório)."""
    r = init_repo(tmp_path / "real")
    _copy_config(r)
    write(r, "src/ok.py", "def f(x: int) -> int:\n    return x\n")
    write(r, "src/bad.py", "value: int = 'texto'\n")
    commit(r, "base")
    env = {"STATICBL_TOOLS_DIR": os.environ["STATICBL_TOOLS_DIR"]}
    base_args = ("--root", str(r), "--tools", "mypy")
    proc = run_script(SCRIPT, *base_args, "update", "--initial", env=env)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    base = json.loads((r / "docs/audits/static_baseline/baseline.json").read_text(encoding="utf-8"))
    assert base["totals"] == {"mypy": 1}
    assert base["by_rule"]["mypy"]["src"] == {"assignment": 1}
    assert "mypy" in base["tool_versions"]["mypy"].lower()
    assert run_script(SCRIPT, *base_args, "check", env=env).returncode == 0
    write(r, "src/ok.py", "def f(x: int) -> int:\n    return 'nao'\n")  # novo erro real
    proc = run_script(SCRIPT, *base_args, "check", env=env)
    assert proc.returncode == 1 and "mypy/src: 1 -> 2" in proc.stdout and "src/ok.py:2" in proc.stdout
    assert run_script(SCRIPT, *base_args, "strict-zero", env=env).returncode == 1
