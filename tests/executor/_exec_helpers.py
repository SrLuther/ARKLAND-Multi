"""Auxiliares dos testes do executor oficial: projetos DESCARTAVEIS em tmp_path; dados somente FICTICIOS."""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path
from types import ModuleType
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "scripts" / "run_tests_isolated.py"
PY = sys.executable
INI_OK = "[pytest]\naddopts = -p ark_test_isolation.plugin\n"


def load_executor() -> ModuleType:
    """Importa scripts/run_tests_isolated.py como modulo (para testes unitarios)."""
    spec = importlib.util.spec_from_file_location("run_tests_isolated_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def make_project(root: Path, tests: dict[str, str], *, conftest: str | None = None, ini: str | None = INI_OK) -> Path:
    """Projeto minimo com pytest.ini que carrega o plugin de isolamento."""
    root.mkdir(parents=True, exist_ok=True)
    if ini is not None:
        (root / "pytest.ini").write_text(ini, encoding="utf-8")
    if conftest is not None:
        (root / "conftest.py").write_text(textwrap.dedent(conftest), encoding="utf-8")
    for name, body in tests.items():
        (root / name).write_text(textwrap.dedent(body), encoding="utf-8")
    return root


def run_exec(project: Path, *args: str, ev_name: str = "evidence.json", env_extra: dict[str, str] | None = None,
             timeout: int = 240, executor_args: tuple[str, ...] = ()) -> tuple[subprocess.CompletedProcess[str], dict[str, Any]]:
    """Roda o executor como subprocesso (modo aninhado: o teste ja esta guardado) e devolve (processo, evidencia)."""
    ev_path = project.parent / f"{project.name}_{ev_name}"
    env = dict(os.environ)
    env.update(env_extra or {})
    cmd = [PY, str(SCRIPT), "--project-root", str(project), "--evidence-out", str(ev_path)]
    if "--suite" not in executor_args:
        cmd += ["--suite", "project"]
    cmd += list(executor_args)
    if args:
        cmd += ["--", *args]
    proc = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=timeout, check=False,
                          encoding="utf-8", errors="replace")
    ev = json.loads(ev_path.read_text(encoding="utf-8")) if ev_path.is_file() else {}
    return proc, ev
