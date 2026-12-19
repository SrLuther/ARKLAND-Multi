"""Sessoes pytest em subprocesso: isolamento antes dos imports, falhas reais preservadas,
fail-closed. Tudo em diretorios temporarios do sandbox; credenciais so FICTICIAS."""
from __future__ import annotations

import os
import subprocess
import textwrap
from pathlib import Path

from _iso_helpers import PY, REPO_ROOT

from ark_test_isolation import guard

_INI = "[pytest]\naddopts = -p ark_test_isolation.plugin\n"


def _project(root: Path, files: dict[str, str], ini: str = _INI) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "pytest.ini").write_text(ini, encoding="utf-8")
    for name, body in files.items():
        (root / name).write_text(textwrap.dedent(body), encoding="utf-8")
    return root


def _run(proj: Path, env: dict[str, str], *extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([PY, "-m", "pytest", "-p", "no:cacheprovider", f"--basetemp={proj / 'bt'}",
                           "-q", *extra], cwd=proj, env=env, capture_output=True, text=True, timeout=180)


# (8) isolamento estabelecido ANTES dos imports criticos --------------------------------------
def test_isolation_established_before_project_imports(tmp_path: Path, fresh_child_env: dict[str, str]) -> None:
    proj = _project(tmp_path / "p8", {
        "early_mod.py": "import os\nAPPDATA_AT_IMPORT = os.environ['APPDATA']\n",
        "conftest.py": """
            import os
            import early_mod                      # import no TOPO do conftest
            import src.crash_ai as c              # modulo real do projeto
            SB = os.environ['ARKLAND_TEST_SANDBOX']
            assert os.path.normcase(SB) != os.path.normcase(os.environ['PARENT_SB'])  # sandbox PROPRIO
            assert os.path.normcase(early_mod.APPDATA_AT_IMPORT).startswith(os.path.normcase(SB))
            assert os.path.normcase(str(c._creds_path())).startswith(os.path.normcase(SB))
            """,
        "test_a.py": """
            import os
            def test_sb():
                assert 'ark_pytest_sandbox_' in os.environ['APPDATA']
            """,
    })
    env = dict(fresh_child_env, PARENT_SB=os.environ["ARKLAND_TEST_SANDBOX"])
    r = _run(proj, env)
    assert r.returncode == 0, (r.stdout + r.stderr)[-1500:]


# (6) falhas funcionais legitimas continuam sendo detectadas --------------------------------------
def test_isolation_does_not_mask_real_failures(tmp_path: Path, fresh_child_env: dict[str, str]) -> None:
    proj = _project(tmp_path / "p6", {
        "test_pass.py": "def test_ok():\n    assert 1 + 1 == 2\n",
        "test_fail.py": "def test_bad():\n    assert 1 + 1 == 3\n",
    })
    r = _run(proj, fresh_child_env)
    assert r.returncode == 1, (r.stdout + r.stderr)[-1500:]
    assert "1 failed, 1 passed" in r.stdout
    only_ok = _run(proj, fresh_child_env, "test_pass.py")
    assert only_ok.returncode == 0


def test_swallowed_violation_still_fails_session(tmp_path: Path, fresh_child_env: dict[str, str]) -> None:
    proj = _project(tmp_path / "p6b", {
        "test_swallow.py": f"""
            from pathlib import Path
            def test_swallows():
                try:
                    Path(r"{REPO_ROOT}") .joinpath("ark_swallow_FAKE.txt").write_text("x")
                except Exception:
                    pass
            """,
    })
    r = _run(proj, fresh_child_env)
    assert r.returncode != 0, (r.stdout + r.stderr)[-1500:]
    assert "violacoes registradas" in r.stdout
    assert not (REPO_ROOT / "ark_swallow_FAKE.txt").exists()


# (10) falha no isolamento aborta a sessao (fail-closed) ----------------------------------------
def test_plugin_removed_aborts_session(tmp_path: Path, fresh_child_env: dict[str, str]) -> None:
    proj = _project(tmp_path / "p10a", {
        "conftest.py": "from ark_test_isolation import require_active\nrequire_active()\n",
        "test_a.py": "def test_a():\n    assert True\n",
    }, ini="[pytest]\n")
    r = _run(proj, fresh_child_env)
    assert r.returncode != 0
    assert "ISOLAMENTO" in (r.stdout + r.stderr)
    assert "1 passed" not in r.stdout


def test_repo_conftest_aborts_when_addopts_overridden(child_env: dict[str, str]) -> None:
    r = subprocess.run([PY, "-m", "pytest", "-o", "addopts=", "-p", "no:cacheprovider", "--co", "-q",
                        "tests/isolation/test_check_secrets.py"], cwd=REPO_ROOT, env=child_env,
                       capture_output=True, text=True, timeout=180)
    assert r.returncode != 0
    assert "ISOLAMENTO" in (r.stdout + r.stderr)


def test_invalid_inherited_sandbox_aborts(tmp_path: Path, sandbox: Path, child_env: dict[str, str]) -> None:
    fake_sb = sandbox / "fake_sb_without_marker"
    fake_sb.mkdir()
    env = dict(child_env)
    env["ARKLAND_TEST_SANDBOX"] = str(fake_sb)
    proj = _project(tmp_path / "p10c", {"test_a.py": "def test_a():\n    assert True\n"})
    r = _run(proj, env)
    assert r.returncode != 0
    assert "ISOLAMENTO" in (r.stdout + r.stderr)
    assert "1 passed" not in r.stdout


def test_guard_state_is_active_in_parent() -> None:
    assert guard.is_installed()
