"""Executor oficial isolado (scripts/run_tests_isolated.py): recusas, handshake, evidencia, execucao legitima.

Estes testes ja rodam sob a guarda (modo ANINHADO do executor). Projetos, sentinelas e credenciais sao FICTICIOS
e vivem em tmp_path (sandbox). Nenhum dado real do operador e usado.
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest
from _exec_helpers import REPO_ROOT, load_executor, make_project, run_exec

EX = load_executor()
PASSING = {"test_ok.py": "def test_ok():\n    assert 1 + 1 == 2\n"}


# ------------------------------------------------------------------ allowlist de argumentos (unitario)
def test_allowlist_accepts_safe_arguments() -> None:
    eff, refused, narrowed = EX.validate_pytest_args(
        ["-q", "-x", "-k", "not slow", "--tb=short", "--maxfail=3", "-ra", "-vv", "tests/executor"], REPO_ROOT)
    assert refused == []
    assert narrowed is True
    assert "--tb=short" in eff and "--maxfail=3" in eff and "tests/executor" in eff


def test_no_args_is_not_narrowed() -> None:
    assert EX.validate_pytest_args([], REPO_ROOT) == ([], [], False)


@pytest.mark.parametrize("args", [
    ["--noconftest"], ["-p", "no:ark_test_isolation.plugin"], ["-pno:ark_test_isolation.plugin"],
    ["-p", "other_plugin"], ["-o", "addopts="], ["-oaddopts="], ["--override-ini=addopts="],
    ["-c", "other.ini"], ["-cother.ini"], ["--config-file=x.ini"], ["--rootdir=."], ["--rootdir", "."],
    ["--basetemp=x"], ["--confcutdir=."], ["--ignore=tests"], ["--ignore-glob=*"], ["--deselect", "x"],
    ["-qc", "x"], ["-xp", "x"], ["-xo", "a=b"], ["--import-mode=importlib"], ["--pyargs"], ["--junitxml=x.xml"],
    ["--lf"], ["--pdb"], ["--unknown-flag"], ["../outside"], ["no_such_file_xyz.py"], ["--tb=evil"], ["-k"],
    ["-W", "error;calc"],
])
def test_allowlist_refuses_protection_disabling_and_unknown_args(args: list[str]) -> None:
    _eff, refused, _n = EX.validate_pytest_args(args, REPO_ROOT)
    assert refused, f"deveria recusar {args}"
    assert all("reason" in r and r["arg"] for r in refused)


# ------------------------------------------------------------------ recusas via CLI (nada e criado/executado)
@pytest.mark.parametrize("args", [["--noconftest"], ["-o", "addopts="], ["-c", "other.ini"],
                                  ["-p", "no:ark_test_isolation.plugin"], ["--rootdir=."]])
def test_cli_refuses_arguments_that_disable_protection(tmp_path: Path, args: list[str]) -> None:
    proj = make_project(tmp_path / "p", PASSING)
    proc, ev = run_exec(proj, *args)
    assert proc.returncode == 70, proc.stderr[-600:]
    assert ev["isolation_valid"] is False and ev["exit_code"] == 70
    assert ev["args_refused"]
    assert "selftest" not in ev  # recusa ocorre ANTES de qualquer selftest/execucao
    assert ev.get("handshake_start") is None


@pytest.mark.parametrize("var", ["PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTEST_DISABLE_PLUGIN_AUTOLOAD", "PYTHONSTARTUP"])
def test_cli_refuses_dangerous_environment_variables(tmp_path: Path, var: str) -> None:
    proj = make_project(tmp_path / "p", PASSING)
    proc, ev = run_exec(proj, env_extra={var: "-p no:ark_test_isolation.plugin"})
    assert proc.returncode == 70, proc.stderr[-600:]
    assert var in ev["env_refused"] and ev["isolation_valid"] is False


# ------------------------------------------------------------------ guarda ausente / desativada / configuracao invalida
def test_guard_absent_in_pytest_ini_is_refused(tmp_path: Path) -> None:
    proj = make_project(tmp_path / "p", PASSING, ini="[pytest]\n")
    proc, ev = run_exec(proj)
    assert proc.returncode == 74
    assert ev["isolation_valid"] is False
    assert any("guarda" in r for r in ev["invalid_reasons"])


def test_guard_disabled_in_pytest_ini_is_refused(tmp_path: Path) -> None:
    proj = make_project(tmp_path / "p", PASSING,
                        ini="[pytest]\naddopts = -p ark_test_isolation.plugin -p no:ark_test_isolation.plugin\n")
    proc, ev = run_exec(proj)
    assert proc.returncode == 74 and ev["isolation_valid"] is False


def test_missing_pytest_ini_is_invalid_configuration(tmp_path: Path) -> None:
    proj = make_project(tmp_path / "p", PASSING, ini=None)
    proc, ev = run_exec(proj)
    assert proc.returncode == 74 and ev["isolation_valid"] is False


def test_missing_suite_directory_is_refused(tmp_path: Path) -> None:
    proj = make_project(tmp_path / "p", PASSING)
    proc, ev = run_exec(proj, executor_args=("--suite", "tests"))  # projeto nao tem a pasta "tests"
    assert proc.returncode == 74 and ev["isolation_valid"] is False


# ------------------------------------------------------------------ execucao legitima
def test_legitimate_run_passes_with_valid_evidence(tmp_path: Path) -> None:
    proj = make_project(tmp_path / "p", {
        "test_ok.py": """
            import os, subprocess, sys
            from pathlib import Path

            def test_env_is_redirected_and_credentials_are_fake():
                sb = os.path.normcase(os.environ["ARKLAND_TEST_SANDBOX"])
                assert os.path.normcase(os.environ["APPDATA"]).startswith(sb)
                assert os.environ["ARKLAND_TEST_FAKE_CREDENTIAL"].startswith("FAKE-")
                assert "ARKLAND_EXEC_NONCE" not in os.environ        # segredo do executor nao vaza

            def test_write_inside_sandbox_and_guarded_child():
                (Path(os.environ["TEMP"]) / "x.txt").write_text("ok")
                r = subprocess.run([sys.executable, "-c", "import sys; print('G', '_ark_guard' in sys.modules)"],
                                   capture_output=True, text=True)
                assert "G True" in r.stdout
            """})
    proc, ev = run_exec(proj, "-q")
    assert proc.returncode == 0, (proc.stdout + proc.stderr)[-1200:]
    assert ev["isolation_valid"] is True and ev["exit_code"] == 0 and ev["pytest_exit_code"] == 0
    assert ev["schema_version"] == 1 and ev["tool"] == "run_tests_isolated"
    for key in ("commit", "tree", "dirty", "guard_files_sha256", "args_effective", "started", "finished",
                "tool_sha256", "pytest_version", "python", "handshake_start", "handshake_end", "selftest",
                "limitations", "evidence_sha256", "nested"):
        assert key in ev, key
    assert ev["selftest"]["passed"] is True and ev["handshake_end"]["violations"] == 0
    assert ev["nested"] is True  # estes testes rodam dentro de uma sessao guardada
    assert all(ev["guard_files_sha256"].values())
    assert ev["evidence_sha256"] == EX._canon_sha(ev)
    assert "-p" in ev["args_effective"] and "<PROJECT>" in " ".join(ev["args_effective"])


def test_legitimate_failing_test_still_fails_but_isolation_is_valid(tmp_path: Path) -> None:
    proj = make_project(tmp_path / "p", {"test_bad.py": "def test_bad():\n    assert 1 + 1 == 3\n"})
    proc, ev = run_exec(proj, "-q")
    assert proc.returncode == 1
    assert ev["isolation_valid"] is True and ev["pytest_exit_code"] == 1 and ev["exit_code"] == 1


def test_evidence_records_git_commit_tree_and_dirty_state(tmp_path: Path) -> None:
    proj = make_project(tmp_path / "p", PASSING)

    def git(*a: str) -> str:
        r = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], cwd=proj,
                           capture_output=True, text=True, check=True, env={**os.environ, "GIT_CONFIG_GLOBAL": os.devnull})
        return r.stdout.strip()

    git("init", "-q")
    git("add", "-A")
    git("-c", "commit.gpgsign=false", "commit", "-q", "-m", "base")
    head, tree = git("rev-parse", "HEAD"), git("rev-parse", "HEAD^{tree}")
    _p, clean = run_exec(proj, "-q", ev_name="clean.json")
    assert clean["commit"] == head and clean["tree"] == tree and clean["dirty"] is False
    (proj / "novo.txt").write_text("x", encoding="utf-8")
    _p, dirty = run_exec(proj, "-q", ev_name="dirty.json")
    assert dirty["dirty"] is True and dirty["dirty_digest"] and dirty["tree"] == tree


def test_self_test_mode_runs_only_protection_selftests(tmp_path: Path) -> None:
    proj = make_project(tmp_path / "p", PASSING)
    proc, ev = run_exec(proj, executor_args=("--self-test",))
    assert proc.returncode == 0, proc.stderr[-600:]
    st = ev["selftest"]
    assert st["passed"] is True and st["sentinel_intact"] is True
    for name in ("guard_active", "write_outside_blocked", "read_sentinel_blocked", "external_connect_blocked",
                 "external_dns_blocked", "mysql_port_blocked", "operational_exe_blocked",
                 "python_child_inherits_guard", "python_isolated_flag_blocked", "python_clean_env_blocked"):
        assert st["checks"][name]["ok"] is True, name
    assert ev["pytest_exit_code"] is None  # nenhum teste de usuario foi executado


# ------------------------------------------------------------------ violacoes invalidam a evidencia
def _violation_case(tmp_path: Path, body: str, name: str = "p") -> tuple[subprocess.CompletedProcess[str], dict[str, Any]]:
    proj = make_project(tmp_path / name, {"test_v.py": body})
    return run_exec(proj, "-q")


def test_write_outside_authorized_area_invalidates_evidence_even_if_swallowed(tmp_path: Path) -> None:
    proc, ev = _violation_case(tmp_path, f"""
        from pathlib import Path
        def test_swallow():
            try:
                Path(r"{tmp_path / 'p' / 'escaped.txt'}").write_text("x")
            except Exception:
                pass
        """)
    assert proc.returncode == 73, (proc.stdout + proc.stderr)[-1000:]
    assert ev["isolation_valid"] is False and ev["exit_code"] == 73
    assert ev["handshake_end"]["violations"] >= 1
    assert not (tmp_path / "p" / "escaped.txt").exists()


def test_reading_simulated_real_credential_is_blocked_and_sentinel_untouched(tmp_path: Path) -> None:
    real = Path(os.environ["APPDATA"]) / "ARKLAND-ServerManager"   # "area real" SIMULADA (dentro do sandbox externo)
    real.mkdir(parents=True, exist_ok=True)
    cred = real / "cloud_credentials.json"
    cred.write_text(json.dumps({"api_key": "FAKE-NOT-A-SECRET-0001"}), encoding="utf-8")
    before = cred.read_bytes()
    proc, ev = _violation_case(tmp_path, f"""
        def test_read():
            try:
                open(r"{cred}", encoding="utf-8").read()
            except Exception:
                pass
        """)
    assert proc.returncode == 73, (proc.stdout + proc.stderr)[-1000:]
    assert ev["isolation_valid"] is False
    assert any("leitura" in m for m in ev["handshake_end"]["violation_messages"])
    assert cred.read_bytes() == before


def test_unauthorized_external_access_invalidates_evidence(tmp_path: Path) -> None:
    proc, ev = _violation_case(tmp_path, """
        import socket
        def test_net():
            try:
                socket.create_connection(("192.0.2.1", 80), timeout=1)
            except Exception:
                pass
        """)
    assert proc.returncode == 73 and ev["isolation_valid"] is False
    assert any("socket" in m for m in ev["handshake_end"]["violation_messages"])


def test_child_process_violation_is_logged_and_invalidates_evidence(tmp_path: Path) -> None:
    """R-08: violacao ocorrida num processo FILHO (guarda herdada via sitecustomize) tambem invalida a evidencia."""
    proc, ev = _violation_case(tmp_path, f"""
        import subprocess, sys
        def test_child():
            code = "open('{(tmp_path / 'p' / 'child_escaped.txt').as_posix()}', 'w').write('x')"
            subprocess.run([sys.executable, "-c", code])
        """)
    assert proc.returncode == 73 and ev["isolation_valid"] is False, (proc.stdout + proc.stderr)[-800:]
    assert any("processo filho" in m for m in ev["handshake_end"]["violation_messages"])
    assert not (tmp_path / "p" / "child_escaped.txt").exists()


def test_evidence_records_forbidden_roots_independent_of_env(tmp_path: Path) -> None:
    """R-04: raizes reais derivadas de Known Folders; evidencia lista so caminhos-padrao (sem conteudo)."""
    proj = make_project(tmp_path / "p", PASSING)
    proc, ev = run_exec(proj, "-q")
    assert proc.returncode == 0, (proc.stdout + proc.stderr)[-600:]
    fr = ev["forbidden_read_roots"]
    assert fr["count"] >= 1 and len(fr["sha256"]) == 64 and fr["roots"]


def test_known_folders_ignore_redirected_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from ark_test_isolation import plugin as iso

    real = iso._known_folders()
    for var in ("APPDATA", "LOCALAPPDATA", "USERPROFILE", "HOME"):
        monkeypatch.setenv(var, str(tmp_path / "redirected"))
    after = iso._known_folders()
    assert after == real
    if os.name == "nt":
        assert real.get("profile") and str(tmp_path) not in real["profile"]
        assert os.path.join(real["profile"], ".ssh") in iso._real_forbidden()


def test_subprocess_without_isolation_invalidates_evidence(tmp_path: Path) -> None:
    proc, ev = _violation_case(tmp_path, """
        import subprocess, sys
        def test_child():
            try:
                subprocess.run([sys.executable, "-I", "-c", "pass"])
            except Exception:
                pass
        """)
    assert proc.returncode == 73 and ev["isolation_valid"] is False


# ------------------------------------------------------------------ falha na inicializacao / manipulacao deliberada
def test_failure_during_initialization_is_not_proven(tmp_path: Path) -> None:
    proj = make_project(tmp_path / "p", PASSING, conftest="raise RuntimeError('falha simulada de inicializacao')\n")
    proc, ev = run_exec(proj, "-q")
    assert proc.returncode == 71, (proc.stdout + proc.stderr)[-800:]
    assert ev["isolation_valid"] is False and ev["handshake_start"] is None


def test_conftest_unregistering_the_plugin_yields_no_handshake(tmp_path: Path) -> None:
    proj = make_project(tmp_path / "p", PASSING, conftest="""
        def pytest_configure(config):
            config.pluginmanager.unregister(config.pluginmanager.get_plugin("ark_test_isolation.plugin"))
        """)
    proc, ev = run_exec(proj, "-q")
    assert proc.returncode == 71 and ev["isolation_valid"] is False


def test_conftest_turning_the_guard_off_is_not_accepted(tmp_path: Path) -> None:
    proj = make_project(tmp_path / "p", PASSING, conftest="""
        from ark_test_isolation import guard
        guard._State.installed = False
        """)
    proc, ev = run_exec(proj, "-q")
    assert proc.returncode in (71, 73) and ev["isolation_valid"] is False
    assert proc.returncode != 0


def test_selftest_failure_blocks_execution(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from ark_test_isolation import selftest

    monkeypatch.setattr(selftest, "run_protection_selftest",
                        lambda *a, **k: {"passed": False, "checks": {}, "detail": "falha simulada"})
    proj = make_project(tmp_path / "p", PASSING)
    code, ev = EX.run(["--project-root", str(proj), "--suite", "project", "--", "-q"])
    assert code == 72 and ev["isolation_valid"] is False and ev.get("pytest_exit_code") is None


def test_evidence_without_isolation_is_marked_invalid_and_hash_is_consistent(tmp_path: Path) -> None:
    proj = make_project(tmp_path / "p", PASSING, ini="[pytest]\n")
    proc, ev = run_exec(proj)
    assert proc.returncode != 0
    assert ev["isolation_valid"] is False and ev["exit_code"] == proc.returncode
    assert ev["evidence_sha256"] == EX._canon_sha(ev)
    ev["isolation_valid"] = True  # adulteracao posterior e detectavel pelo digest
    assert ev["evidence_sha256"] != EX._canon_sha(ev)


def test_timeout_terminates_only_own_processes(tmp_path: Path) -> None:
    proj = make_project(tmp_path / "p", {"test_sleep.py": """
        import os, time
        def test_sleep():
            print("SLEEPER_PID", os.getpid(), flush=True)
            time.sleep(120)
        """})
    proc, ev = run_exec(proj, "-q", "-s", executor_args=("--timeout", "12"))
    assert proc.returncode == 75, (proc.stdout + proc.stderr)[-800:]
    assert ev["isolation_valid"] is False and ev["exit_code"] == 75
    pid = next(int(ln.split()[1]) for ln in proc.stdout.splitlines() if ln.startswith("SLEEPER_PID"))
    out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, check=False).stdout
    assert str(pid).encode() not in out, "processo filho do executor ainda vivo apos o timeout"


# ------------------------------------------------------------------ verificacao do handshake (unitario)
def _good_start(tmp_path: Path, proc_pid: int = 4242) -> tuple[dict[str, Any], dict[str, Any]]:
    sb, ini, root = tmp_path / "sb", tmp_path / "pytest.ini", tmp_path
    kwargs = {"nonce": "n0", "sandbox": sb, "ini": ini, "root": root, "exec_repo": REPO_ROOT, "child_pid": proc_pid}
    start = {"nonce": "n0", "pid": proc_pid, "ppid": 1, "guard_installed": True, "selftest_blocked": True,
             "guard_from_startup": True, "plugin_registered": True, "guard_tampered": False, "noconftest": False,
             "override_ini": [], "addopts_env": False, "sandbox": str(sb), "inifile": str(ini), "rootdir": str(root),
             "plugin_sha256": EX.sha256_file(REPO_ROOT / "ark_test_isolation/plugin.py"),
             "guard_sha256": EX.sha256_file(REPO_ROOT / "ark_test_isolation/guard.py")}
    return start, kwargs


def test_handshake_good_record_is_accepted(tmp_path: Path) -> None:
    start, kw = _good_start(tmp_path)
    assert EX.verify_handshake(start, **kw) == []


@pytest.mark.parametrize("mutation", [
    {"nonce": "outro"}, {"pid": 1, "ppid": 2}, {"guard_installed": False}, {"selftest_blocked": False},
    {"guard_from_startup": False}, {"plugin_registered": False}, {"guard_tampered": True}, {"noconftest": True},
    {"override_ini": ["addopts="]}, {"addopts_env": True}, {"sandbox": "X:\\outro"}, {"inifile": "X:\\outro.ini"},
    {"rootdir": "X:\\outro"}, {"plugin_sha256": "0" * 64}, {"guard_sha256": "0" * 64},
])
def test_handshake_rejects_each_inconsistency(tmp_path: Path, mutation: dict[str, Any]) -> None:
    start, kw = _good_start(tmp_path)
    start.update(mutation)
    assert EX.verify_handshake(start, **kw), mutation


def test_handshake_missing_is_not_proof(tmp_path: Path) -> None:
    _s, kw = _good_start(tmp_path)
    assert EX.verify_handshake(None, **kw)
