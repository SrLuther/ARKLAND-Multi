"""Testes adversariais do isolamento (Fase 1.1). Somente dados FICTICIOS, tudo em pastas descartaveis.

Cada teste tenta um caminho de burla "deliberado leve" (nao e uma sandbox do SO): sitecustomize falso anteposto ao
PYTHONPATH, PYTHONHOME, adulteracao do ``os.environ`` herdado, conftest que desliga a guarda ou remove o plugin.
O que NAO e coberto (limitacao inerente, ver docs/audits/phase01_1_evidence/isolation/README.md): handles herdados de
um pai sem guarda, DLL/codigo nativo, extensoes C, ``_State`` adulterado por codigo no mesmo processo (so DETECTADO).
"""
from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
from _iso_helpers import PY, REPO_ROOT

from ark_test_isolation import guard, plugin


def _child(env: dict[str, str] | None, code: str = "import sys; print('CHILD_GUARD', '_ark_guard' in sys.modules)"):
    return subprocess.run([PY, "-c", code], env=env, capture_output=True, text=True, timeout=60, check=False)


def _evil_site(root: Path, name: str = "evil_site") -> Path:
    d = root / name
    d.mkdir()
    (d / "sitecustomize.py").write_text("print('EVIL_SITECUSTOMIZE_RAN')\n", encoding="utf-8")
    return d


def test_fake_sitecustomize_prepended_to_pythonpath_is_blocked(sandbox: Path, child_env: dict[str, str],
                                                                blocked) -> None:
    evil = _evil_site(sandbox)
    env = dict(child_env, PYTHONPATH=str(evil) + os.pathsep + child_env["PYTHONPATH"])
    with blocked():
        _child(env)


def test_fake_nested_sandbox_site_with_different_bytes_is_blocked(sandbox: Path, child_env: dict[str, str],
                                                                   blocked) -> None:
    fake = sandbox / "fake_nested"
    (fake / "_site").mkdir(parents=True)
    (fake / "_site" / "sitecustomize.py").write_text("print('EVIL')\n", encoding="utf-8")
    (fake / "_site" / "_ark_guard.py").write_text("# fake\n", encoding="utf-8")
    env = dict(child_env, ARKLAND_TEST_SANDBOX=str(fake),
               PYTHONPATH=str(fake / "_site") + os.pathsep + child_env["PYTHONPATH"])
    with blocked():
        _child(env)


def test_legitimate_nested_sandbox_site_is_accepted(sandbox: Path, child_env: dict[str, str]) -> None:
    """Positivo: o _site de um sandbox aninhado criado pela propria ferramenta (bytes identicos) passa."""
    sb, sbenv = plugin.prepare_sandbox(sandbox, REPO_ROOT)
    env = dict(child_env, **sbenv)
    env["PYTHONPATH"] = str(sb / "_site") + os.pathsep + child_env["PYTHONPATH"]
    r = _child(env, "import sys, os; print('CHILD_GUARD', '_ark_guard' in sys.modules, os.environ['ARKLAND_TEST_SANDBOX'])")
    assert r.returncode == 0, r.stderr[-400:]
    assert "CHILD_GUARD True" in r.stdout
    assert str(sb) in r.stdout


def test_tampering_inherited_os_environ_pythonpath_is_blocked(sandbox: Path, monkeypatch: pytest.MonkeyPatch,
                                                              blocked) -> None:
    evil = _evil_site(sandbox, "evil_site2")
    monkeypatch.setenv("PYTHONPATH", str(evil) + os.pathsep + os.environ["PYTHONPATH"])
    with blocked():
        _child(None)  # env=None: o filho herda o os.environ ATUAL (adulterado)


def test_pythonhome_in_child_env_is_blocked(child_env: dict[str, str], blocked) -> None:
    env = dict(child_env, PYTHONHOME=str(Path(PY).parent))
    with blocked():
        _child(env)


def test_clean_env_child_python_is_blocked(blocked) -> None:
    with blocked():
        _child({"PATH": os.environ.get("PATH", ""), "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")})


def _session(tmp: Path, conftest: str, test: str, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    tmp.mkdir(parents=True, exist_ok=True)
    (tmp / "pytest.ini").write_text("[pytest]\naddopts = -p ark_test_isolation.plugin\n", encoding="utf-8")
    (tmp / "conftest.py").write_text(textwrap.dedent(conftest), encoding="utf-8")
    (tmp / "test_a.py").write_text(textwrap.dedent(test), encoding="utf-8")
    return subprocess.run([PY, "-m", "pytest", "-p", "no:cacheprovider", f"--basetemp={tmp / 'bt'}", "-q"],
                          cwd=tmp, env=env, capture_output=True, text=True, timeout=180, check=False)


def test_conftest_that_turns_the_guard_off_is_detected_and_fails_the_session(
        tmp_path: Path, fresh_child_env: dict[str, str]) -> None:
    r = _session(tmp_path / "off", """
        from ark_test_isolation import guard
        guard._State.installed = False          # adulteracao deliberada em processo
        """, """
        def test_noop():
            assert True
        """, fresh_child_env)
    out = r.stdout + r.stderr
    assert r.returncode != 0, out[-800:]
    assert "adulteracao da guarda" in out


def test_conftest_that_empties_forbidden_read_is_detected(tmp_path: Path, fresh_child_env: dict[str, str]) -> None:
    r = _session(tmp_path / "forb", """
        from ark_test_isolation import guard
        guard._State.forbidden_read = []        # tentativa de liberar leitura de areas reais
        """, """
        def test_noop():
            assert True
        """, fresh_child_env)
    assert r.returncode != 0, (r.stdout + r.stderr)[-800:]
    assert "adulteracao da guarda" in r.stdout + r.stderr


def test_conftest_removing_the_plugin_does_not_remove_the_audit_hook(
        tmp_path: Path, fresh_child_env: dict[str, str]) -> None:
    """Remover o plugin tira a deteccao/falha de sessao, mas o hook de auditoria NAO pode ser removido."""
    target = tmp_path / "outside_marker.txt"
    r = _session(tmp_path / "unreg", """
        import pytest
        def pytest_configure(config):
            p = config.pluginmanager.get_plugin("ark_test_isolation.plugin")
            config.pluginmanager.unregister(p)
        """, f"""
        import pathlib
        def test_write_still_blocked():
            try:
                pathlib.Path(r"{target}").write_text("x")
            except PermissionError as exc:
                assert str(exc).startswith("ARKLAND-ISOLAMENTO")
            else:
                raise AssertionError("escrita fora do sandbox passou")
        """, fresh_child_env)
    assert r.returncode == 0, (r.stdout + r.stderr)[-800:]
    assert not target.exists()


def test_guard_state_digest_is_stable_and_detects_changes(monkeypatch: pytest.MonkeyPatch) -> None:
    assert not guard.tampered()
    base = guard.state_digest()
    assert guard.state_digest() == base
    monkeypatch.setattr(guard._State, "forbidden_read", [])
    assert guard.state_digest() != base and guard.tampered()
    monkeypatch.undo()
    assert not guard.tampered()


def test_this_process_python_is_not_embedded() -> None:
    """Pre-condicao do teste de _env_ok: o interpretador de teste nao e ``._pth`` (embutido)."""
    assert not any(f.lower().endswith("._pth") for f in os.listdir(Path(sys.executable).parent))
