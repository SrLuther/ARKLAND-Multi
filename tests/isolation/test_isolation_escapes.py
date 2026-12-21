"""Vias de escape da guarda (revisao adversarial da Fase 1). Somente dados ficticios.

Cada teste tenta contornar a guarda por um caminho que NAO passa pelo ``open()`` de alto nivel
(ctypes/Win32, ``_winapi``, CopyFile2, junction, 8.3, ATTACH do sqlite, asyncio/Proactor, git, kill) e exige
que o bloqueio ocorra E seja registrado em ``guard.VIOLATIONS`` (fixture ``blocked``).
Limitacoes conhecidas (NAO cobertas, documentadas em CREDENTIAL_PROTECTION.md): codigo nativo que chama
syscalls sem passar por ``ctypes.dlsym`` nomeado (ex.: ponteiros obtidos por ordinal), extensoes C de
terceiros (psutil.kill), ``--noconftest -o addopts=``.
"""
from __future__ import annotations

import ctypes
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from _iso_helpers import PY, REPO_ROOT

from ark_test_isolation import guard

FAKE = "FAKE-NOT-A-SECRET-0001"
WIN = os.name == "nt"
win_only = pytest.mark.skipif(not WIN, reason="via de escape especifica do Windows")


def _outside(name: str) -> Path:
    """Caminho FORA do sandbox (raiz do repo) que nunca deve ser criado."""
    return REPO_ROOT / name


@win_only
@pytest.mark.parametrize("func", ["CreateFileW", "CopyFileW", "MoveFileExW", "DeleteFileW", "CreateProcessW",
                                  "ShellExecuteW", "TerminateProcess"])
def test_ctypes_dangerous_win32_symbols_blocked(func: str, blocked) -> None:
    with blocked():
        getattr(ctypes.windll.kernel32 if func != "ShellExecuteW" else ctypes.windll.shell32, func)


@win_only
def test_ctypes_benign_symbol_still_resolves() -> None:
    assert ctypes.windll.kernel32.GetTickCount  # nao pode ser bloqueado (uso legitimo de UI/diagnostico)


@win_only
def test_ctypes_cannot_create_file_outside(blocked) -> None:
    target = _outside("ark_ct_FAKE.txt")
    with blocked():
        ctypes.windll.kernel32.CreateFileW(str(target), 0x40000000, 0, None, 2, 0x80, None)
    assert not target.exists()


@win_only
def test_copy2_copyfile2_outside_blocked_inside_allowed(tmp_path: Path, blocked) -> None:
    src = tmp_path / "s.txt"
    src.write_text(FAKE, encoding="utf-8")
    target = _outside("ark_copy2_FAKE.txt")
    with blocked():
        shutil.copy2(src, target)  # Python 3.12/Windows: so emite _winapi.CopyFile2
    assert not target.exists()
    shutil.copy2(src, tmp_path / "ok.txt")
    assert (tmp_path / "ok.txt").read_text(encoding="utf-8") == FAKE


@win_only
def test_winapi_createfile_outside_blocked(blocked) -> None:
    import _winapi

    target = _outside("ark_winapi_FAKE.txt")
    with blocked():
        _winapi.CreateFile(str(target), 0x40000000, 0, 0, 2, 0x80, 0)
    assert not target.exists()


@win_only
def test_junction_to_outside_blocked_and_inside_allowed(tmp_path: Path, blocked) -> None:
    import _winapi

    (tmp_path / "real").mkdir()
    _winapi.CreateJunction(str(tmp_path / "real"), str(tmp_path / "jin"))  # dentro -> dentro: ok
    with blocked():
        _winapi.CreateJunction(str(REPO_ROOT), str(tmp_path / "jout"))  # alvo FORA do sandbox
    assert not (tmp_path / "jout").exists()


@win_only
def test_forbidden_read_via_junction_and_8dot3(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, blocked) -> None:
    import _winapi

    forbidden = tmp_path / "ARKLAND-Simulated-Real-Data"
    forbidden.mkdir()
    (forbidden / "cloud_credentials.json").write_text(f'{{"k": "{FAKE}"}}', encoding="utf-8")
    monkeypatch.setattr(guard._State, "forbidden_read", [guard._norm_light(str(forbidden))])
    with blocked():
        open(forbidden / "cloud_credentials.json", "rb")  # textual
    _winapi.CreateJunction(str(forbidden), str(tmp_path / "alias"))
    with blocked():
        open(tmp_path / "alias" / "cloud_credentials.json", "rb")  # via junction (realpath)
    buf = ctypes.create_unicode_buffer(520)
    n = ctypes.windll.kernel32.GetShortPathNameW(str(forbidden), buf, 520)
    if n and buf.value.lower() != str(forbidden).lower():
        with blocked():
            open(Path(buf.value) / "cloud_credentials.json", "rb")  # via nome 8.3
    else:
        pytest.skip("volume sem nomes 8.3 (a via 8.3 nao existe neste volume)")


@pytest.mark.parametrize("variant", ["extended_prefix", "dotdot", "trailing_dot", "ads", "forward_slash",
                                     "upper_case_drive"])
def test_path_syntax_variants_cannot_escape(variant: str, blocked) -> None:
    base = str(_outside(f"ark_{variant}_FAKE.txt"))
    if not WIN and variant in ("extended_prefix", "trailing_dot", "ads", "upper_case_drive"):
        pytest.skip("variante so existe no Windows")
    p = {
        "extended_prefix": "\\\\?\\" + base,
        "dotdot": os.path.join(os.environ["TEMP"], "..", "..", "..", "..", "..", "..", base.split(":", 1)[-1].lstrip("\\")),
        "trailing_dot": base + ". ",
        "ads": base + ":stream",
        "forward_slash": base.replace("\\", "/"),
        "upper_case_drive": base[0].swapcase() + base[1:],
    }[variant]
    with blocked():
        open(p, "w").close()
    assert not Path(base).exists()


@win_only
def test_unc_admin_share_variant_blocked(blocked) -> None:
    base = str(_outside("ark_unc_FAKE.txt"))
    unc = "\\\\localhost\\" + base[0] + "$" + base[2:]
    with blocked():
        open(unc, "w").close()


def test_sqlite_attach_outside_denied_inside_allowed(tmp_path: Path) -> None:
    target = _outside("ark_attach_FAKE.db")
    before = len(guard.VIOLATIONS)
    con = sqlite3.connect(":memory:")
    with pytest.raises(sqlite3.DatabaseError):
        con.execute(f"ATTACH DATABASE '{target.as_posix()}' AS x")
    assert len(guard.VIOLATIONS) == before + 1 and "sqlite3.attach" in guard.VIOLATIONS[-1]
    del guard.VIOLATIONS[before:]
    assert not target.exists()
    con.execute(f"ATTACH DATABASE '{(tmp_path / 'in.db').as_posix()}' AS y")
    con.execute("CREATE TABLE y.t(a)")
    con.close()


def test_sqlalchemy_style_dbapi2_connect_is_also_guarded(tmp_path: Path) -> None:
    from sqlite3 import dbapi2

    before = len(guard.VIOLATIONS)
    con = dbapi2.connect(":memory:")
    with pytest.raises(sqlite3.DatabaseError):
        con.execute(f"ATTACH DATABASE '{_outside('ark_attach2_FAKE.db').as_posix()}' AS x")
    del guard.VIOLATIONS[before:]
    con.close()


@win_only
def test_asyncio_proactor_cannot_reach_external_hosts() -> None:
    """O loop Proactor usa ConnectEx (sem evento socket.connect): precisa de patch proprio."""
    import asyncio

    async def go() -> None:
        await asyncio.wait_for(asyncio.open_connection("192.0.2.1", 80), 3)  # TEST-NET-1: nunca roteado

    before = len(guard.VIOLATIONS)
    with pytest.raises(guard.IsolationViolation):
        asyncio.run(go())
    assert len(guard.VIOLATIONS) > before
    del guard.VIOLATIONS[before:]


def test_asyncio_loopback_still_works() -> None:
    import asyncio

    async def go() -> bytes:
        async def handle(r: asyncio.StreamReader, w: asyncio.StreamWriter) -> None:
            w.write(await r.read(4))
            await w.drain()
            w.close()

        srv = await asyncio.start_server(handle, "127.0.0.1", 0)
        port = srv.sockets[0].getsockname()[1]
        r, w = await asyncio.open_connection("127.0.0.1", port)
        w.write(b"ping")
        await w.drain()
        data = await r.read(4)
        w.close()
        srv.close()
        await srv.wait_closed()
        return data

    assert asyncio.run(go()) == b"ping"


def test_udp_urllib_connect_ex_external_blocked(blocked) -> None:
    import socket
    import urllib.request

    with blocked():
        socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(b"x", ("192.0.2.1", 53))
    with blocked():
        s = socket.socket()
        s.settimeout(0.2)
        s.connect_ex(("192.0.2.1", 80))
    before = len(guard.VIOLATIONS)
    with pytest.raises(Exception):
        urllib.request.urlopen("http://192.0.2.1/", timeout=0.3)
    assert len(guard.VIOLATIONS) > before
    del guard.VIOLATIONS[before:]
    for host in ("2001:db8::1", "::ffff:192.0.2.1"):
        with blocked():
            socket.create_connection((host, 80), timeout=0.2)


# --- processos ---------------------------------------------------------------------------------
def test_kill_non_descendant_blocked_descendant_allowed(child_env: dict[str, str]) -> None:
    before = len(guard.VIOLATIONS)
    with pytest.raises(guard.IsolationViolation):  # via hook: nunca chamar os.kill de verdade no ppid
        guard._hook("os.kill", (os.getppid(), 9))
    assert len(guard.VIOLATIONS) == before + 1
    del guard.VIOLATIONS[before:]
    p = subprocess.Popen([PY, "-c", "import time; time.sleep(30)"], env=child_env)
    try:
        p.kill()  # descendente: permitido (Popen.kill/terminate usam TerminateProcess/os.kill)
        p.wait(timeout=10)
    finally:
        if p.poll() is None:
            p.kill()
    assert len(guard.VIOLATIONS) == before


@pytest.mark.parametrize("argv", [
    ["git", "branch", "ark_zz_branch"], ["git", "branch", "-D", "x"], ["git", "config", "a.b", "c"],
    ["git", "config", "--file", "x.txt", "a.b", "c"], ["git", "worktree", "add", "x"],
    ["git", "diff", "--output=x.txt"], ["git", "-c", "core.fsmonitor=echo", "status"],
    ["git", "--git-dir=x", "status"], ["git", "push"], ["git", "commit", "-m", "x"],
])
def test_git_mutating_or_executing_forms_blocked(argv: list[str], blocked) -> None:
    with blocked():
        guard._hook("subprocess.Popen", ("git", argv, str(REPO_ROOT), None))


@pytest.mark.parametrize("argv", [
    ["git", "status"], ["git", "-C", str(REPO_ROOT), "status"], ["git", "branch", "--list"],
    ["git", "branch", "--show-current"], ["git", "branch"], ["git", "config", "--get", "user.name"],
    ["git", "worktree", "list"], ["git", "diff", "--stat"], ["git", "log", "-1"],
])
def test_git_readonly_forms_allowed(argv: list[str]) -> None:
    guard._hook("subprocess.Popen", ("git", argv, str(REPO_ROOT), None))


def test_git_mutations_inside_sandbox_repo_are_allowed(tmp_path: Path) -> None:
    for argv in (["git", "config", "core.hooksPath", "x"], ["git", "branch", "topic"],
                 ["git", "worktree", "add", "wt"], ["git", "-c", "user.name=x", "commit", "-m", "m"]):
        guard._hook("subprocess.Popen", ("git", argv, str(tmp_path), None))


def test_node_only_syntax_check_and_pycache_mkdir(blocked) -> None:
    guard._hook("subprocess.Popen", ("node", ["node", "--check", "x.js"], None, None))
    with blocked():
        guard._hook("subprocess.Popen", ("node", ["node", "-e", "require('fs').writeFileSync('x','y')"], None, None))
    guard._hook("os.mkdir", (str(REPO_ROOT / "plugin" / "__pycache__"), 0o777, -1))  # cache de bytecode: ok
    with blocked():
        guard._hook("os.mkdir", (str(REPO_ROOT / "plugin" / "not_pycache"), 0o777, -1))


def test_sort_with_output_flag_blocked(blocked) -> None:
    with blocked():
        guard._hook("subprocess.Popen", ("sort", ["sort", "/O", "x.txt", "y.txt"], None, None))


@win_only
def test_embedded_python_with_pth_blocked(tmp_path: Path, blocked) -> None:
    fake = tmp_path / "embpy"
    fake.mkdir()
    (fake / "python312._pth").write_text("python312.zip\n.\n", encoding="utf-8")
    exe = fake / "python.exe"
    exe.write_bytes(b"")
    with blocked():
        guard._hook("subprocess.Popen", (str(exe), [str(exe), "-c", "pass"], None, None))


@win_only
def test_multiprocessing_spawn_child_is_guarded(tmp_path: Path, child_env: dict[str, str]) -> None:
    """multiprocessing spawn no Windows usa _winapi.CreateProcess direto: o filho tambem tem guarda."""
    target = _outside("ark_mp_FAKE.txt")
    code = (
        "import multiprocessing as mp, sys\n"
        "def w(p):\n"
        "    try:\n"
        "        open(p, 'w').write('x')\n"
        "    except PermissionError:\n"
        "        sys.exit(7)\n"
        "if __name__ == '__main__':\n"
        "    pr = mp.get_context('spawn').Process(target=w, args=(sys.argv[1],))\n"
        "    pr.start(); pr.join(60); sys.exit(pr.exitcode)\n"
    )
    script = tmp_path / "mp_child.py"
    script.write_text(code, encoding="utf-8")
    r = subprocess.run([PY, str(script), str(target)], env=child_env, capture_output=True, text=True, timeout=120)
    assert r.returncode == 7, (r.stdout + r.stderr)[-600:]
    assert not target.exists()


def test_guard_module_has_no_third_party_imports() -> None:
    """A guarda precisa funcionar no sitecustomize do filho (stdlib apenas)."""
    assert guard.__file__ is not None
    src = Path(guard.__file__).read_text(encoding="utf-8")
    assert "import psutil" not in src and "import pytest" not in src
    assert sys.version_info >= (3, 8)
