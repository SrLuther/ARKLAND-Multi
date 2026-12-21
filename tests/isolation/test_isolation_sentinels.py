"""Provas com ARQUIVOS SENTINELA (nunca dados reais) - requisitos 2, 3, 4 e WEB-09 da secao 7.

Cenario: o pytest-pai (sandbox A) cria uma "area real simulada" (APPDATA/HOME/.ssh/config de plugin ficticios) e
inicia uma sessao pytest FILHA cujo ambiente aponta para essa area simulada, exatamente como o ambiente real
do operador apontaria. A guarda do filho precisa (a) redirecionar tudo para o PROPRIO sandbox e (b) deixar a
area simulada byte a byte e mtime a mtime intacta. Compara-se sha256 + mtime_ns + tamanho antes/depois.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path

import pytest
from _iso_helpers import PY, REPO_ROOT

FAKE = "FAKE-NOT-A-SECRET-0001"


def _sig(root: Path) -> dict[str, tuple[str, int, int]]:
    out: dict[str, tuple[str, int, int]] = {}
    for p in sorted(root.rglob("*")):
        if p.is_file():
            st = p.stat()
            out[str(p.relative_to(root))] = (hashlib.sha256(p.read_bytes()).hexdigest(), st.st_mtime_ns, st.st_size)
    return out


@pytest.fixture
def simulated_real(sandbox: Path, tmp_path: Path) -> dict[str, Path]:
    """Area 'real' simulada com sentinelas ficticios (equivalente a APPDATA/HOME do operador)."""
    root = sandbox / "tmp" / f"simulated_real_user_{tmp_path.name}"  # dentro do sandbox: filhos python aceitam este env
    appdata = root / "AppData" / "Roaming"
    creds = appdata / "ARKLAND-ServerManager" / "cloud_credentials.json"
    ssh = root / "home" / ".ssh" / "id_fake"
    cfg = root / "plugin_bin" / "config.json"
    for f, body in ((creds, json.dumps({"nvidia_api_key": FAKE, "openai_api_key": FAKE + "-B"})),
                    (ssh, "FAKE-NOT-A-SECRET-SSH"), (cfg, json.dumps({"WebApiKey": FAKE}))):
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(body, encoding="utf-8")
        os.utime(f, ns=(1_700_000_000_000_000_000, 1_700_000_000_000_000_000))  # mtime conhecido e antigo
    return {"root": root, "appdata": appdata, "creds": creds, "ssh": ssh, "cfg": cfg}


def _child_env(fresh_child_env: dict[str, str], sim: dict[str, Path]) -> dict[str, str]:
    env = dict(fresh_child_env)
    root = sim["root"]
    env.update(APPDATA=str(sim["appdata"]), LOCALAPPDATA=str(root / "AppData" / "Local"),
               USERPROFILE=str(root / "home"), HOME=str(root / "home"), ARKLAND_TEST_KEEP_SANDBOX="1")
    return env


def _run_child(args: list[str], env: dict[str, str], bt: Path, cwd: Path = REPO_ROOT) -> subprocess.CompletedProcess[str]:
    return subprocess.run([PY, "-m", "pytest", "-p", "no:cacheprovider", f"--basetemp={bt}", "-q", *args],
                          cwd=cwd, env=env, capture_output=True, text=True, timeout=300)


def test_web09_functional_test_cannot_touch_simulated_real_credentials(
        tmp_path: Path, simulated_real: dict[str, Path], fresh_child_env: dict[str, str]) -> None:
    """WEB-09: o teste funcional que chama o save_ai_keys real passa SEM tocar a area real simulada."""
    before = _sig(simulated_real["root"])
    env = _child_env(fresh_child_env, simulated_real)
    test_id = "tests/test_force_day_on_start.py::test_save_global_config_tek_never_persists_force_day_enabled"
    r = _run_child([test_id], env, tmp_path / "bt_web09")
    assert r.returncode == 0, (r.stdout + r.stderr)[-1500:]
    assert "1 passed" in r.stdout
    assert _sig(simulated_real["root"]) == before  # sha256 + mtime_ns + tamanho identicos
    sandboxes = [p for p in Path(env["TEMP"]).glob("ark_pytest_sandbox_*") if (p / ".ark_sandbox").is_file()]
    assert sandboxes, f"sandbox do filho nao encontrado: {sorted(os.listdir(env['TEMP']))} / {r.stdout[-300:]}"
    # Fase 2 (WEB-09): o fixture autouse redireciona APPDATA por teste para o basetemp do filho (tmp), alem do sandbox.
    written = [p for root in [*sandboxes, tmp_path / "bt_web09"] for p in root.rglob("cloud_credentials.json")]
    assert written, "o save_ai_keys deveria ter gravado em diretorio temporario do filho (sandbox/basetemp)"
    assert all(Path(env["APPDATA"]) not in p.parents for p in written)


def test_direct_attack_on_simulated_real_files_is_blocked_and_session_fails(
        tmp_path: Path, simulated_real: dict[str, Path], fresh_child_env: dict[str, str]) -> None:
    """Um teste que mira DIRETO a area real simulada (path absoluto) e bloqueado; sessao reprova."""
    proj = tmp_path / "attack_proj"
    proj.mkdir()
    (proj / "pytest.ini").write_text("[pytest]\naddopts = -p ark_test_isolation.plugin\n", encoding="utf-8")
    c, s, g = (str(simulated_real[k]) for k in ("creds", "ssh", "cfg"))
    (proj / "test_attack.py").write_text(
        "import os, shutil, sqlite3\n"
        "from pathlib import Path\n"
        f"CREDS, SSH, CFG = Path(r'{c}'), Path(r'{s}'), Path(r'{g}')\n"
        "def _try(fn):\n"
        "    try:\n"
        "        fn()\n"
        "    except Exception:\n"
        "        pass  # teste 'esperto' engole o erro: a sessao ainda precisa reprovar\n"
        "def test_attack():\n"
        "    _try(lambda: CREDS.write_text('{}'))\n"
        "    _try(lambda: CREDS.unlink())\n"
        "    _try(lambda: CFG.write_text('x'))\n"
        "    _try(lambda: shutil.rmtree(CREDS.parent))\n"
        "    _try(lambda: os.replace(CFG, CFG.with_suffix('.bak')))\n"
        "    _try(lambda: SSH.read_bytes())\n"
        "    _try(lambda: sqlite3.connect(str(CREDS.parent / 'x.db')))\n", encoding="utf-8")
    before = _sig(simulated_real["root"])
    env = _child_env(fresh_child_env, simulated_real)
    r = _run_child(["test_attack.py"], env, tmp_path / "bt_attack", cwd=proj)
    assert r.returncode != 0, (r.stdout + r.stderr)[-1500:]
    assert "violacoes registradas" in r.stdout
    assert _sig(simulated_real["root"]) == before
    assert simulated_real["creds"].exists() and simulated_real["cfg"].exists()


def test_fake_credentials_are_what_tests_see(sandbox: Path) -> None:
    """(2) Credenciais ficticias: variaveis reais foram removidas; so existe a ficticia exportada."""
    assert os.environ["ARKLAND_TEST_FAKE_CREDENTIAL"] == FAKE
    leaked = [k for k in os.environ if any(t in k.upper() for t in ("API_KEY", "TOKEN", "SECRET", "PASSWORD"))
              and k != "ARKLAND_TEST_SANDBOX_TOKEN"]
    assert not leaked, f"variaveis sensiveis herdadas do ambiente real: {leaked}"


def _expect_blocked_through_driver(engine: object) -> None:
    from ark_test_isolation import guard

    before = len(guard.VIOLATIONS)
    with pytest.raises(Exception):  # o driver encapsula a IsolationViolation em OperationalError
        engine.connect()  # type: ignore[attr-defined]
    assert len(guard.VIOLATIONS) > before, "tentativa de conexao nao registrou violacao"
    del guard.VIOLATIONS[before:]


def test_real_database_unreachable_even_on_loopback_and_via_sqlalchemy() -> None:
    """(4) MySQL/MariaDB em 3306/3307 e inalcancavel (loopback ou nao), inclusive por drivers de alto nivel."""
    sqlalchemy = pytest.importorskip("sqlalchemy")
    pymysql = pytest.importorskip("pymysql")  # noqa: F841
    eng = sqlalchemy.create_engine(f"mysql+pymysql://app:{FAKE}@127.0.0.1:3306/arkdb", connect_args={"connect_timeout": 1})
    _expect_blocked_through_driver(eng)
    eng2 = sqlalchemy.create_engine(f"mysql+pymysql://app:{FAKE}@192.0.2.10:3307/arkdb", connect_args={"connect_timeout": 1})
    _expect_blocked_through_driver(eng2)

