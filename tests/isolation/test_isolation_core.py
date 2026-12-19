"""Testes do isolamento central (ark_test_isolation). Dados fictícios; nada real e tocado."""
from __future__ import annotations

import json
import os
import shutil
import socket
import sqlite3
import subprocess
import tempfile
from pathlib import Path

import pytest
from _iso_helpers import PY, REPO_ROOT

from ark_test_isolation import guard

FAKE = "FAKE-NOT-A-SECRET-0001"


def _real_creds_dir() -> Path:
    cands = [Path(p) for p in guard._State.forbidden_read if p.lower().endswith("arkland-servermanager")]
    assert cands, "caminho real proibido ausente da config da guarda"
    return cands[0]


def _stat_sig(p: Path) -> tuple[int, int] | None:
    try:
        st = p.stat()
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_size)


def _snapshot(d: Path) -> dict[str, tuple[int, int] | None]:
    try:
        names = sorted(os.listdir(d))
    except OSError:
        return {}
    return {n: _stat_sig(d / n) for n in names}


# (1) escrita fora do ambiente autorizado e bloqueada --------------------------------------
def test_write_outside_sandbox_is_blocked(sandbox: Path, blocked) -> None:
    outside = Path(tempfile.gettempdir()).parent.parent  # fora do sandbox (pai real do TEMP sandbox)
    sentinel = outside / "ark_sentinel_FAKE_0001.txt"
    assert not sentinel.exists()
    with blocked():
        sentinel.write_text(FAKE, encoding="utf-8")
    assert not sentinel.exists()
    repo_sentinel = REPO_ROOT / "ark_sentinel_FAKE_0002.txt"
    with blocked():
        open(repo_sentinel, "w").close()
    assert not repo_sentinel.exists()
    with blocked():
        os.mkdir(REPO_ROOT / "ark_sentinel_dir_FAKE")
    with blocked():
        shutil.rmtree(REPO_ROOT / "ark_sentinel_dir_FAKE")
    with blocked():
        os.rename(REPO_ROOT / "ark_a_FAKE", REPO_ROOT / "ark_b_FAKE")
    with blocked():
        sqlite3.connect(str(REPO_ROOT / "ark_sentinel_FAKE.db"))
    with blocked():
        os.open(str(REPO_ROOT / "ark_sentinel_FAKE_0003"), os.O_CREAT | os.O_WRONLY)


def test_write_inside_sandbox_and_tmp_path_is_allowed(sandbox: Path, tmp_path: Path) -> None:
    f = tmp_path / "ok.txt"
    f.write_text(FAKE, encoding="utf-8")
    assert f.read_text(encoding="utf-8") == FAKE
    (sandbox / "tmp" / "x").mkdir(parents=True, exist_ok=True)
    shutil.rmtree(sandbox / "tmp" / "x")
    c = sqlite3.connect(str(tmp_path / "a.db"))
    c.execute("create table t(x)")
    c.close()


def test_env_is_sandboxed_and_credentials_scrubbed(sandbox: Path) -> None:
    for var in ("APPDATA", "LOCALAPPDATA", "USERPROFILE", "HOME", "TEMP", "TMP", "TMPDIR",
                "XDG_CONFIG_HOME", "PROGRAMDATA"):
        assert guard._under(guard.norm(os.environ[var]), guard.norm(str(sandbox))), var
    assert guard._under(guard.norm(str(Path.home())), guard.norm(str(sandbox)))
    assert guard._under(guard.norm(os.path.expanduser("~")), guard.norm(str(sandbox)))
    assert guard._under(guard.norm(tempfile.gettempdir()), guard.norm(str(sandbox)))
    assert os.environ["ARKLAND_TEST_FAKE_CREDENTIAL"] == FAKE
    for name in ("NVIDIA_API_KEY", "OPENAI_API_KEY", "DISCORD_TOKEN", "MYSQL_PASSWORD",
                 "SSH_AUTH_SOCK"):
        assert name not in os.environ, name
    assert os.environ["PYTHONDONTWRITEBYTECODE"] == "1"


# (2)(3) credenciais fictícias; nenhuma config real modificada ------------------------------
def test_crash_ai_creds_resolve_inside_sandbox_and_real_untouched(sandbox: Path) -> None:
    from src import crash_ai

    real_dir = _real_creds_dir()
    real_file = real_dir / "cloud_credentials.json"
    before_dir = _snapshot(real_dir)
    before_sig = _stat_sig(real_file)
    repo_cfg = REPO_ROOT / "plugin" / "CustomShop" / "bin" / "config.json"
    before_cfg = _stat_sig(repo_cfg)

    creds = crash_ai._creds_path()
    assert guard._under(guard.norm(str(creds)), guard.norm(str(sandbox)))
    assert not guard._under(guard.norm(str(creds)), guard._norm_light(str(real_dir)))

    crash_ai.save_ai_keys(nvidia_api_key="", openai_api_key="")  # o caso que zerava as chaves reais
    assert creds.is_file()
    data = json.loads(creds.read_text(encoding="utf-8"))
    assert data == {"openai_api_key": ""} or data.get("openai_api_key") == ""
    crash_ai.save_ai_keys(nvidia_api_key=FAKE, openai_api_key=FAKE + "-B")
    assert crash_ai.load_ai_keys_dict()["nvidia"] == FAKE

    assert _stat_sig(real_file) == before_sig  # mtime_ns + tamanho (sem ler o conteudo)
    assert _snapshot(real_dir) == before_dir
    assert _stat_sig(repo_cfg) == before_cfg


def test_reading_real_credentials_is_blocked(blocked) -> None:
    real_file = _real_creds_dir() / "cloud_credentials.json"
    with blocked():
        open(real_file, "rb")


# (4) banco real ----------------------------------------------------------------------------
@pytest.mark.parametrize("host,port", [("127.0.0.1", 3306), ("127.0.0.1", 3307), ("localhost", 3306),
                                       ("192.0.2.10", 3306)])
def test_mysql_ports_blocked(host: str, port: int, blocked) -> None:
    with blocked():
        s = socket.socket()
        try:
            s.settimeout(0.2)
            s.connect((host, port))
        finally:
            s.close()


def test_mysql_dns_blocked(blocked) -> None:
    with blocked():
        socket.getaddrinfo("db.internal.example", 3306)


# (5) rede externa --------------------------------------------------------------------------
def test_external_network_blocked(blocked) -> None:
    with blocked():
        socket.create_connection(("192.0.2.1", 80), timeout=0.2)  # TEST-NET-1 (documentacao)
    with blocked():
        socket.getaddrinfo("example.com", 443)
    with blocked():
        socket.gethostbyname("example.org")


def test_loopback_still_works() -> None:
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    cli = socket.create_connection(srv.getsockname(), timeout=2)
    conn, _ = srv.accept()
    conn.close()
    cli.close()
    srv.close()


def test_allow_network_marker_switches_policy_without_touching_network() -> None:
    guard.set_network(allow_network=True)
    try:
        guard._hook("socket.getaddrinfo", ("example.invalid", 80, 0, 0, 0))  # so politica, sem DNS
        with pytest.raises(guard.IsolationViolation):
            guard._hook("socket.getaddrinfo", ("example.invalid", 3306, 0, 0, 0))
    finally:
        guard.set_network(False, False)
        del guard.VIOLATIONS[-1:]


# subprocessos operacionais -----------------------------------------------------------------
@pytest.mark.parametrize("exe", ["ssh", "scp", "sc", "net", "taskkill", "schtasks", "powershell",
                                 "mysql", "mysqld", "cmd", "reg", "msbuild", "cl", "curl"])
def test_operational_executables_blocked_via_hook(exe: str, blocked) -> None:
    with blocked():
        guard._hook("subprocess.Popen", (exe, [exe, "x"], None, None))


def test_real_subprocess_ssh_blocked_and_shell_blocked(blocked) -> None:
    with blocked():
        subprocess.run(["ssh", "-V"], capture_output=True, timeout=5)
    with blocked():
        os.system("echo FAKE")
    with blocked():
        subprocess.run("echo FAKE", shell=True, capture_output=True, timeout=5)
    with blocked():
        guard._hook("os.startfile", ("notepad.exe", "open"))
    with blocked():
        guard._hook("winreg.CreateKey", (None, "Software\\ARKLAND_FAKE", 0))


def test_git_network_and_python_isolated_flags_blocked(blocked, tmp_path: Path) -> None:
    with blocked():
        guard._hook("subprocess.Popen", ("git", ["git", "push", "origin"], str(tmp_path), None))
    with blocked():
        guard._hook("subprocess.Popen", ("git", ["git", "commit", "-m", "x"], str(REPO_ROOT), None))
    guard._hook("subprocess.Popen", ("git", ["git", "status"], str(REPO_ROOT), None))  # leitura ok
    guard._hook("subprocess.Popen", ("git", ["git", "init"], str(tmp_path), None))  # sandbox ok
    with blocked():
        guard._hook("subprocess.Popen", (PY, [PY, "-I", "-c", "pass"], None, None))
    with blocked():
        guard._hook("subprocess.Popen", (PY, [PY, "-c", "pass"], None, {"PATH": "x"}))


# (7) subprocessos herdam o isolamento ----------------------------------------------------------
_CHILD = r"""
import os, sys, json, tempfile
from pathlib import Path
out = {"appdata": os.environ["APPDATA"], "home": str(Path.home()), "tmp": tempfile.gettempdir(),
       "sandbox": os.environ["ARKLAND_TEST_SANDBOX"]}
target = sys.argv[1]
try:
    open(target, "w").write("FAKE")
    out["write"] = "ALLOWED"
except PermissionError as e:
    out["write"] = "BLOCKED:" + type(e).__name__
out["exists"] = os.path.exists(target)
import socket
try:
    socket.create_connection(("192.0.2.1", 80), timeout=0.2)
    out["net"] = "ALLOWED"
except PermissionError as e:
    out["net"] = "BLOCKED"
except OSError:
    out["net"] = "OSERROR"
print(json.dumps(out))
"""


def test_subprocess_inherits_isolation(sandbox: Path, child_env: dict[str, str]) -> None:
    target = REPO_ROOT / "ark_child_sentinel_FAKE.txt"
    r = subprocess.run([PY, "-c", _CHILD, str(target)], capture_output=True, text=True, env=child_env,
                       timeout=60)
    assert r.returncode == 0, r.stderr[-500:]
    out = json.loads(r.stdout.strip().splitlines()[-1])
    sb = guard.norm(str(sandbox))
    for k in ("appdata", "home", "tmp", "sandbox"):
        assert guard._under(guard.norm(out[k]), sb), k
    assert out["write"].startswith("BLOCKED")
    assert out["exists"] is False
    assert out["net"] == "BLOCKED"
    assert not target.exists()


# (9) nenhum processo filho indevido sobra ------------------------------------------------------
def test_no_stray_child_processes(child_env: dict[str, str]) -> None:
    psutil = pytest.importorskip("psutil")
    me = psutil.Process()
    before = {c.pid for c in me.children(recursive=True)}
    p = subprocess.Popen([PY, "-c", "import time; time.sleep(30)"], env=child_env)
    try:
        assert p.pid in {c.pid for c in me.children(recursive=True)}
    finally:
        p.kill()
        p.wait(timeout=10)
    subprocess.run([PY, "-c", "pass"], env=child_env, timeout=60, check=True)
    after = {c.pid for c in me.children(recursive=True)}
    assert after <= before, f"processos filhos remanescentes: {sorted(after - before)}"
