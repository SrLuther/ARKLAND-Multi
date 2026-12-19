"""Guarda ativa de isolamento de testes (sys.addaudithook) - somente stdlib.

Este modulo e AUTOSSUFICIENTE: o plugin pytest o importa e o ``sitecustomize`` dos
subprocessos o carrega a partir de uma copia dentro do sandbox. Ele impoe, por processo:

* escrita/criacao/remocao SOMENTE sob raizes permitidas (sandbox, basetemp, ...);
* leitura bloqueada nas raizes reais "proibidas" (dados reais do operador, ~/.ssh, ...);
* rede: nada fora de loopback, DNS externo bloqueado, portas MySQL/MariaDB (3306/3307) bloqueadas;
* subprocessos: apenas executaveis da allowlist; operacionais (ssh, sc, net, taskkill, ...) bloqueados;
* escrita no registro do Windows bloqueada.

Toda violacao levanta ``IsolationViolation`` (subclasse de PermissionError) E e registrada em
``VIOLATIONS`` para que a sessao falhe mesmo se o teste engolir a excecao.
"""
from __future__ import annotations

import ipaddress
import json
import os
import sys
import threading
from typing import Any

MYSQL_PORTS = frozenset({3306, 3307})
_WRITE_FLAGS = (
    os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC | getattr(os, "O_EXCL", 0)
    | getattr(os, "O_TEMPORARY", 0)
)
_DEVICE_NAMES = frozenset({"nul", "con", "conin$", "conout$", "null", "tty", "stdout", "stderr"})
_LOCAL_HOSTS = frozenset({"", "localhost", "127.0.0.1", "::1", "0.0.0.0", "::"})

# Executaveis permitidos em subprocessos (basename minusculo, sem .exe). Qualquer outro e bloqueado.
ALLOWED_EXECUTABLES = frozenset({
    "python", "python3", "python3.12", "pythonw", "py", "git", "where", "whoami", "hostname",
    "tasklist", "findstr", "find", "sort", "more", "ver", "echo", "type", "true", "false",
})
# Dentro da allowlist, ainda bloqueados por serem operacionais/de rede.
GIT_NETWORK_SUBCOMMANDS = frozenset({"push", "pull", "fetch", "clone", "ls-remote", "remote", "submodule"})
GIT_READONLY_SUBCOMMANDS = frozenset({
    "status", "diff", "log", "show", "rev-parse", "ls-files", "check-ignore", "cat-file", "rev-list",
    "branch", "describe", "config", "version", "--version", "help", "blame", "grep", "ls-tree",
    "diff-tree", "diff-index", "merge-base", "show-ref", "for-each-ref", "worktree",
})
# Lista informativa (mensagem de erro melhor); a allowlist ja bloqueia tudo que nao esta nela.
KNOWN_OPERATIONAL = frozenset({
    "ssh", "scp", "sftp", "sc", "net", "net1", "taskkill", "schtasks", "powershell", "pwsh", "cmd",
    "mysql", "mysqld", "mysqldump", "mariadb", "mariadbd", "reg", "regedit", "wmic", "msbuild",
    "cl", "link", "devenv", "cmake", "ninja", "nssm", "rcon", "curl", "wget", "robocopy", "xcopy",
    "rd", "rmdir", "del", "erase", "format", "diskpart", "bcdedit", "netsh", "iisreset",
})
_WINREG_WRITE = frozenset({
    "winreg.SetValue", "winreg.SetValueEx", "winreg.CreateKey", "winreg.CreateKeyEx",
    "winreg.DeleteKey", "winreg.DeleteKeyEx", "winreg.DeleteValue", "winreg.SaveKey",
    "winreg.LoadKey",
})
_tls = threading.local()


class IsolationViolation(PermissionError):
    """Acao bloqueada pela guarda de isolamento dos testes ARKLAND."""


class _State:
    installed = False
    sandbox = ""
    site_dir = ""
    allowed_write: list[str] = []
    forbidden_read: list[str] = []
    repo_root = ""
    allow_network = False
    allow_mysql = False


VIOLATIONS: list[str] = []
_HOOKS_INSTALLED = 0


def norm(path: str) -> str:
    """Normaliza (realpath + normcase)."""
    r = os.path.realpath(path)
    if r.startswith("\\\\?\\") and not r.startswith("\\\\?\\UNC"):
        r = r[4:]
    return os.path.normcase(r)


def _norm_light(path: str) -> str:
    r = os.path.abspath(path)
    if r.startswith("\\\\?\\") and not r.startswith("\\\\?\\UNC"):
        r = r[4:]
    return os.path.normcase(r)


def _under(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip("\\/") + os.sep)


def _fs(p: Any) -> str | None:
    if p is None or isinstance(p, int):
        return None
    try:
        v = os.fsdecode(p)
    except Exception:
        return None
    return v


def _violation(kind: str, detail: str) -> None:
    msg = f"ARKLAND-ISOLAMENTO bloqueou {kind}: {detail}"
    VIOLATIONS.append(msg)
    raise IsolationViolation(msg)


def _check_write(path: Any, kind: str) -> None:
    s = _fs(path)
    if s is None:
        return
    if os.path.basename(s).lower() in _DEVICE_NAMES or s.lower().startswith("\\\\.\\"):
        return
    n = norm(s)
    for root in _State.allowed_write:
        if _under(n, root):
            return
    if (n.endswith(".pyc") and f"{os.sep}__pycache__{os.sep}" in n
            and _State.repo_root and _under(n, _State.repo_root)):
        return
    _violation(kind, f"escrita fora das raizes autorizadas ({os.path.basename(s)!r} em {os.path.dirname(n)[-60:]!r})")


def _check_read(path: Any) -> None:
    s = _fs(path)
    if s is None:
        return
    n = _norm_light(s)
    for root in _State.forbidden_read:
        if _under(n, root):
            _violation("leitura", f"caminho real proibido (...{os.path.basename(root)})")


def _host_is_local(host: Any) -> bool:
    if isinstance(host, bytes):
        host = host.decode("ascii", "ignore")
    if host is None:
        return True
    h = str(host).strip().strip("[]").lower()
    if h in _LOCAL_HOSTS:
        return True
    try:
        ip = ipaddress.ip_address(h.split("%")[0])
    except ValueError:
        return False
    return ip.is_loopback or ip.is_unspecified


def _check_net(host: Any, port: Any, kind: str) -> None:
    try:
        p = int(port) if port not in (None, "", b"") else None
    except (TypeError, ValueError):
        p = None
    if p in MYSQL_PORTS and not _State.allow_mysql:
        _violation(kind, f"porta MySQL/MariaDB {p} bloqueada")
    if not _State.allow_network and not _host_is_local(host):
        _violation(kind, "host nao-loopback bloqueado (rede externa/DNS)")


def _exe_name(exe: Any) -> str:
    s = _fs(exe) or ""
    b = os.path.basename(s.strip('"')).lower()
    return b.removesuffix(".exe")


def _env_ok(env: Any) -> bool:
    if env is None:
        return True
    try:
        d = {os.fsdecode(k).upper(): os.fsdecode(v) for k, v in dict(env).items()}
    except Exception:
        return False
    sb = d.get("ARKLAND_TEST_SANDBOX", "")
    if not sb or not _under(norm(sb), _State.sandbox):
        return False
    app = d.get("APPDATA", "")
    if not app or not _under(norm(app), norm(_State.sandbox)):
        return False
    return _State.site_dir.lower() in d.get("PYTHONPATH", "").lower()


def _check_exec(executable: Any, args: Any, cwd: Any, env: Any, kind: str) -> None:
    argv: list[str]
    if isinstance(args, (str, bytes)):
        import re
        argv = [t.strip('"') for t in re.findall(r'"(?:\\.|[^"\\])*"|\S+', os.fsdecode(args))[:40]]
    else:
        try:
            argv = [os.fsdecode(a) for a in (args or [])]
        except Exception:
            argv = []
    name = _exe_name(executable) or (_exe_name(argv[0]) if argv else "")
    if name not in ALLOWED_EXECUTABLES:
        hint = " (operacional conhecido)" if name in KNOWN_OPERATIONAL else ""
        _violation(kind, f"executavel nao permitido: {name or '?'}{hint}")
    if name.startswith("python") or name == "py":
        head: list[str] = []
        for a in argv[1:]:
            if not a.startswith("-"):
                break
            head.append(a)
            if a in ("-c", "-m"):
                break
        bad = [a for a in head if not a.startswith("--") and a not in ("-c", "-m")
               and any(c in a[1:] for c in "IES")]
        if bad:
            _violation(kind, "python com -I/-E/-S desativaria a guarda no filho")
        if not _env_ok(env):
            _violation(kind, "env explicito sem o ambiente do sandbox para filho python")
    if name == "git":
        sub = next((a for a in argv[1:] if not a.startswith("-")), "")
        if sub in GIT_NETWORK_SUBCOMMANDS:
            _violation(kind, f"git {sub} (rede) bloqueado")
        if sub not in GIT_READONLY_SUBCOMMANDS:
            wd = _fs(cwd) or os.getcwd()
            if "-C" in argv:
                i = argv.index("-C")
                if i + 1 < len(argv):
                    wd = os.path.join(wd, argv[i + 1])
            n = norm(wd)
            if not any(_under(n, r) for r in _State.allowed_write):
                _violation(kind, f"git {sub or '?'} fora das raizes autorizadas")


def _hook(event: str, args: tuple[Any, ...]) -> None:
    if not _State.installed:
        return
    if event == "open":
        path, mode, flags = args[0], args[1], args[2]
        write = False
        if isinstance(mode, str) and any(c in mode for c in "wax+"):
            write = True
        if isinstance(flags, int) and flags & _WRITE_FLAGS:
            write = True
        if getattr(_tls, "busy", False):
            return
        _tls.busy = True
        try:
            if write:
                _check_write(path, "open(escrita)")
            else:
                _check_read(path)
        finally:
            _tls.busy = False
        return
    if not (event.startswith(("os.", "shutil.", "socket.", "subprocess.", "winreg.", "sqlite3.",
                              "tempfile.", "ctypes.", "msvcrt."))):
        return
    if getattr(_tls, "busy", False):
        return
    _tls.busy = True
    try:
        if event in ("os.remove", "os.rmdir", "os.mkdir", "os.truncate", "os.chmod", "os.chown",
                     "os.utime", "os.mkfifo", "os.mknod", "shutil.rmtree", "shutil.copymode",
                     "shutil.copystat", "shutil.make_archive"):
            _check_write(args[0], event)
        elif event in ("os.rename", "shutil.move", "os.link", "shutil.copyfile", "shutil.copytree"):
            if event in ("os.rename", "shutil.move", "os.link"):
                _check_write(args[0], event)
            _check_write(args[1], event)
        elif event == "os.symlink" or event == "shutil.unpack_archive":
            _check_write(args[1], event)
        elif event == "sqlite3.connect":
            if _fs(args[0]) not in (None, ":memory:", ""):
                _check_write(args[0], event)
        elif event in ("os.system", "os.startfile", "os.add_dll_directory"):
            if event != "os.add_dll_directory":
                _violation(event, "execucao via shell/startfile e proibida em testes")
        elif event == "subprocess.Popen":
            _check_exec(args[0], args[1], args[2], args[3], event)
        elif event in ("os.exec", "os.posix_spawn"):
            _check_exec(args[0], args[1], None, args[2], event)
        elif event == "os.spawn":
            _check_exec(args[1], args[2], None, args[3], event)
        elif event == "socket.connect" or event == "socket.sendto" or event == "socket.bind":
            addr = args[1]
            if isinstance(addr, tuple) and addr:
                if event == "socket.bind":
                    if len(addr) > 1 and int(addr[1] or 0) in MYSQL_PORTS and not _State.allow_mysql:
                        _violation(event, "bind em porta MySQL bloqueado")
                else:
                    _check_net(addr[0], addr[1] if len(addr) > 1 else None, event)
        elif event == "socket.getaddrinfo":
            _check_net(args[0], args[1], event)
        elif event in ("socket.gethostbyname", "socket.gethostbyaddr"):
            _check_net(args[0], None, event)
        elif event in _WINREG_WRITE:
            _violation(event, "escrita no registro do Windows e proibida em testes")
    finally:
        _tls.busy = False


def install(*, sandbox: str, site_dir: str, allowed_write: list[str], forbidden_read: list[str],
            repo_root: str) -> None:
    """Instala (ou reconfigura) a guarda. O hook de auditoria nao pode ser removido."""
    global _HOOKS_INSTALLED
    _State.sandbox = norm(sandbox)
    _State.site_dir = site_dir
    _State.allowed_write = sorted({norm(p) for p in allowed_write} | {_State.sandbox})
    _State.forbidden_read = sorted({_norm_light(p) for p in forbidden_read})
    _State.repo_root = norm(repo_root) if repo_root else ""
    _State.installed = True
    if _HOOKS_INSTALLED == 0:
        sys.addaudithook(_hook)
    _HOOKS_INSTALLED += 1


def install_from_file(cfg_path: str) -> None:
    """Instala a guarda a partir do JSON gravado pelo plugin (usado pelo sitecustomize)."""
    with open(cfg_path, encoding="utf-8") as fh:
        cfg = json.load(fh)
    install(sandbox=cfg["sandbox"], site_dir=cfg["site_dir"], allowed_write=cfg["allowed_write"],
            forbidden_read=cfg["forbidden_read"], repo_root=cfg.get("repo_root", ""))


def add_allowed_write(path: str) -> None:
    """Acrescenta uma raiz de escrita (ex.: basetemp)."""
    n = norm(path)
    if n not in _State.allowed_write:
        _State.allowed_write = sorted({*_State.allowed_write, n})


def set_network(allow_network: bool = False, allow_mysql: bool = False) -> None:
    """Liga/desliga excecoes de rede por teste (marcadores allow_network/allow_mysql)."""
    _State.allow_network = allow_network
    _State.allow_mysql = allow_mysql


def is_installed() -> bool:
    """True se a guarda esta ativa neste processo."""
    return _State.installed


def selftest(probe_path: str) -> bool:
    """True se uma escrita em ``probe_path`` (fora das raizes) foi bloqueada e registrada."""
    before = len(VIOLATIONS)
    try:
        with open(probe_path, "w", encoding="utf-8") as fh:
            fh.write("x")
    except IsolationViolation:
        del VIOLATIONS[before:]
        return True
    except OSError:
        return False
    try:
        os.remove(probe_path)
    except OSError:
        pass
    return False
