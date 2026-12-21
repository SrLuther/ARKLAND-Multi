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
import re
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
    "tasklist", "findstr", "find", "more", "ver", "echo", "type", "true", "false", "node",
})  # "node": somente com --check/-c/--version (ver _check_exec); ``node -e`` executaria codigo arbitrario.  # "sort" removido: ``sort /O <arquivo>`` grava em caminho arbitrario.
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
# Funcoes nativas (resolvidas via ctypes.dlsym) que escrevem/apagam/executam/terminam fora do alcance dos
# eventos de auditoria de alto nivel. Bloqueio por NOME (defesa em profundidade, nao e uma sandbox do SO).
_CTYPES_DENY = frozenset(n.lower() for n in (
    "CreateFileA", "CreateFileW", "CreateFile2", "CopyFileA", "CopyFileW", "CopyFileExA", "CopyFileExW",
    "CopyFile2", "MoveFileA", "MoveFileW", "MoveFileExA", "MoveFileExW", "MoveFileTransactedW",
    "DeleteFileA", "DeleteFileW", "RemoveDirectoryA", "RemoveDirectoryW", "CreateDirectoryA",
    "CreateDirectoryW", "CreateDirectoryExW", "CreateHardLinkA", "CreateHardLinkW",
    "CreateSymbolicLinkA", "CreateSymbolicLinkW", "ReplaceFileA", "ReplaceFileW", "SetEndOfFile",
    "WriteFile", "WriteFileEx", "SetFileAttributesW", "SetFileAttributesA", "SetFileTime",
    "CreateProcessA", "CreateProcessW", "CreateProcessAsUserW", "WinExec", "ShellExecuteA",
    "ShellExecuteW", "ShellExecuteExA", "ShellExecuteExW", "SHFileOperationA", "SHFileOperationW",
    "IFileOperation", "TerminateProcess", "TerminateJobObject", "ExitWindowsEx",
    "RegSetValueExA", "RegSetValueExW", "RegSetKeyValueW", "RegCreateKeyExA", "RegCreateKeyExW",
    "RegDeleteKeyA", "RegDeleteKeyW", "RegDeleteValueA", "RegDeleteValueW", "OpenSCManagerA",
    "OpenSCManagerW", "StartServiceA", "StartServiceW", "ControlService", "DeleteService",
    "CreateServiceA", "CreateServiceW", "_wfopen", "fopen", "_wopen", "_open", "_wsopen_s",
    "_wfopen_s", "fopen_s", "_wremove", "remove", "_wrename", "rename", "_wunlink", "_unlink",
    "system", "_wsystem", "_wspawnl", "_wspawnv", "_spawnl", "_spawnv", "_wexecl", "_wexecv",
    "URLDownloadToFileA", "URLDownloadToFileW", "InternetOpenA", "InternetOpenW",
    "WinHttpOpen", "WinHttpConnect", "WSAConnect", "connect",
))
# GENERIC_WRITE|GENERIC_ALL|FILE_WRITE_DATA|FILE_APPEND_DATA|DELETE|WRITE_DAC|WRITE_OWNER
_WRITE_ACCESS_BITS = 0x40000000 | 0x10000000 | 0x2 | 0x4 | 0x10000 | 0x40000 | 0x80000
_WRITE_DISPOSITIONS = frozenset({1, 2, 4, 5})  # CREATE_NEW, CREATE_ALWAYS, OPEN_ALWAYS, TRUNCATE_EXISTING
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
CURRENT_TEST = ""  # nodeid do teste em execucao (definido pelo plugin; apenas para diagnostico)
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
    where = f" [teste={CURRENT_TEST}]" if CURRENT_TEST else ""
    msg = f"ARKLAND-ISOLAMENTO bloqueou {kind}: {detail}{where}"
    VIOLATIONS.append(msg)
    _log_violation(msg)
    raise IsolationViolation(msg)


def _log_violation(msg: str) -> None:
    """Acrescenta a violacao a ``<sandbox>/_exec/violations.log`` (visivel ao executor, inclusive de processos filhos)."""
    if not _State.sandbox:
        return
    if os.path.basename(sys.argv[0] if sys.argv else "") == "run_tests_isolated.py":
        return  # o proprio executor (ferramenta confiavel, p.ex. execucao ANINHADA) nao e "codigo de teste"
    log_dir = os.path.join(_State.sandbox, "_exec")
    if not os.path.isdir(log_dir):
        return
    try:
        with open(os.path.join(log_dir, "violations.log"), "a", encoding="utf-8") as fh:
            fh.write(f"[pid={os.getpid()}] " + msg.replace("\n", " ")[:500] + "\n")
    except OSError:
        pass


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
    if (re.search(r"\.pyc(\.\d+)?$", n) and f"{os.sep}__pycache__{os.sep}" in n  # py_compile usa .pyc.<n> temporario
            and _State.repo_root and _under(n, _State.repo_root)):
        return
    if (kind == "os.mkdir" and os.path.basename(n) == "__pycache__"
            and _State.repo_root and _under(n, _State.repo_root)):
        return  # py_compile/importlib criam o diretorio de cache de bytecode (so ele, so no repo)
    _violation(kind, f"escrita fora das raizes autorizadas ({os.path.basename(s)!r} em {os.path.dirname(n)[-60:]!r})")


def _check_read(path: Any) -> None:
    s = _fs(path)
    if s is None:
        return
    # Duas formas: textual (barata) e resolvida (junction/symlink/8.3 apontando para o caminho real).
    forms = {_norm_light(s)}
    try:
        forms.add(norm(s))
    except (OSError, ValueError):
        pass
    for root in _State.forbidden_read:
        if any(_under(n, root) for n in forms):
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


def _same_bytes(a: str, b: str) -> bool:
    try:
        with open(a, "rb") as fa, open(b, "rb") as fb:  # leitura dentro do sandbox: nao e auditada como escrita
            return fa.read() == fb.read()
    except OSError:
        return False


def _site_first_ok(first: str, sandbox_env: str) -> bool:
    """A PRIMEIRA entrada do PYTHONPATH decide qual ``sitecustomize`` o filho carrega.

    Aceita o ``_site`` desta guarda ou o ``_site`` do sandbox declarado pelo env (execucao aninhada) SOMENTE se
    ``sitecustomize.py`` e ``_ark_guard.py`` forem identicos aos desta guarda (um ``sitecustomize`` falso
    anteposto deixaria o filho sem guarda).
    """
    if not first:
        return False
    cand = norm(first)
    if cand == norm(_State.site_dir):
        return True
    if cand != norm(os.path.join(sandbox_env, "_site")) or not _under(cand, _State.sandbox):
        return False
    return all(_same_bytes(os.path.join(first, n), os.path.join(_State.site_dir, n))
               for n in ("sitecustomize.py", "_ark_guard.py"))


def _env_ok(env: Any) -> bool:
    """O env do filho Python mantem o sandbox E carrega a guarda (``_site`` primeiro no PYTHONPATH)."""
    try:
        src = os.environ if env is None else env  # env=None => o filho herda o os.environ ATUAL
        d = {os.fsdecode(k).upper(): os.fsdecode(v) for k, v in dict(src).items()}
    except Exception:
        return False
    if d.get("PYTHONHOME"):  # outro stdlib/site => sitecustomize da guarda nunca carrega
        return False
    sb = d.get("ARKLAND_TEST_SANDBOX", "")
    if not sb or not _under(norm(sb), _State.sandbox):
        return False
    app = d.get("APPDATA", "")
    if not app or not _under(norm(app), norm(_State.sandbox)):
        return False
    entries = [e for e in d.get("PYTHONPATH", "").split(os.pathsep) if e]
    return bool(entries) and _site_first_ok(entries[0], sb)


_GIT_SAFE_C_KEYS = frozenset({"user.name", "user.email", "commit.gpgsign", "tag.gpgsign", "init.defaultbranch",
                              "core.autocrlf", "core.safecrlf", "core.quotepath", "gc.auto", "advice.detachedhead"})
_GIT_CONFIG_READ = frozenset({"--get", "--get-all", "--get-regexp", "--list", "-l", "--get-urlmatch",
                              "--show-origin", "--show-scope"})
_GIT_BRANCH_READ_FLAGS = frozenset({"--list", "-l", "--show-current", "--contains", "--merged",
                                    "--no-merged", "--points-at"})
_GIT_BRANCH_WRITE_FLAGS = frozenset({"-d", "-D", "-m", "-M", "-c", "-C", "--delete", "--move", "--copy",
                                     "-u", "--set-upstream-to", "--unset-upstream", "-f", "--force",
                                     "--edit-description", "-t", "--track", "--no-track"})


def _git_branch_readonly(post: list[str]) -> bool:
    """True se ``git branch <post>`` apenas lista (nunca cria/apaga/renomeia ramos)."""
    if any(a in _GIT_BRANCH_WRITE_FLAGS for a in post):
        return False
    positional = [a for a in post if not a.startswith("-")]
    return not positional or any(a in _GIT_BRANCH_READ_FLAGS for a in post)


def _process_tree_pids() -> set[int]:
    """PIDs do processo atual e de todos os descendentes (Windows: Toolhelp32; POSIX: so o proprio)."""
    own = os.getpid()
    out = {own}
    if os.name != "nt":
        return out
    import ctypes
    from ctypes import wintypes

    class _PE(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                    ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_void_p),
                    ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                    ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long),
                    ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_wchar * 260)]

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    k.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k.Process32FirstW.argtypes = [ctypes.c_void_p, ctypes.POINTER(_PE)]
    k.Process32NextW.argtypes = [ctypes.c_void_p, ctypes.POINTER(_PE)]
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    snap = k.CreateToolhelp32Snapshot(0x2, 0)
    if snap in (None, ctypes.c_void_p(-1).value):
        return out
    pairs: list[tuple[int, int]] = []
    try:
        pe = _PE()
        pe.dwSize = ctypes.sizeof(_PE)
        ok = k.Process32FirstW(snap, ctypes.byref(pe))
        while ok:
            pairs.append((pe.th32ProcessID, pe.th32ParentProcessID))
            ok = k.Process32NextW(snap, ctypes.byref(pe))
    finally:
        k.CloseHandle(snap)
    grew = True
    while grew:
        grew = False
        for pid, ppid in pairs:
            if ppid in out and pid not in out:
                out.add(pid)
                grew = True
    return out


def _pid_of_handle(handle: Any) -> int | None:
    """PID do handle de processo (kernel32.GetProcessId) ou None se nao der para identificar."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        k = ctypes.WinDLL("kernel32")
        k.GetProcessId.restype = wintypes.DWORD
        k.GetProcessId.argtypes = [ctypes.c_void_p]
        pid = int(k.GetProcessId(ctypes.c_void_p(int(handle))))
        return pid or None
    except (OSError, ValueError, TypeError, OverflowError, AttributeError):
        return None


def _check_kill(pid: Any, kind: str) -> None:
    """Somente o proprio processo e seus descendentes podem ser terminados (nunca servidores reais)."""
    try:
        p = int(pid)
    except (TypeError, ValueError):
        _violation(kind, "pid invalido")
        return
    if p not in _process_tree_pids():
        _violation(kind, f"encerrar processo {p} que nao e descendente do teste")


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
    if name == "node" and not any(a in ("--check", "-c", "--version", "-v") for a in argv[1:]):
        _violation(kind, "node somente com --check/-c/--version em testes")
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
            _violation(kind, "env do filho python sem o sandbox/guarda (PYTHONPATH/_site/PYTHONHOME)")
    if name.startswith("python") or name == "py":
        exe_path = _fs(executable) or (argv[0] if argv else "")
        exe_path = exe_path.strip('"')
        if exe_path and not os.path.dirname(exe_path):
            import shutil as _sh
            exe_path = _sh.which(exe_path) or ""
        exe_dir = os.path.dirname(os.path.abspath(exe_path)) if exe_path else ""
        try:
            has_pth = bool(exe_dir) and any(f.lower().endswith("._pth") for f in os.listdir(exe_dir))
        except OSError:
            has_pth = False
        if has_pth:  # python embutido ignora PYTHONPATH/sitecustomize => filho SEM guarda
            _violation(kind, "python com ._pth (embutido) nao carrega a guarda no filho")
    if name == "git":
        sub_idx, i = len(argv), 1
        while i < len(argv):
            if argv[i] in ("-C", "-c"):
                i += 2
                continue
            if not argv[i].startswith("-"):
                sub_idx = i
                break
            i += 1
        sub = argv[sub_idx] if sub_idx < len(argv) else ""
        pre, post = argv[1:sub_idx], argv[sub_idx + 1:]
        for idx, a in enumerate(pre):
            if a == "-c":
                key = (pre[idx + 1] if idx + 1 < len(pre) else "").split("=", 1)[0].lower()
                if key not in _GIT_SAFE_C_KEYS:
                    _violation(kind, f"git -c {key or '?'} (pode executar programas) bloqueado")
            elif a.startswith(("--exec-path", "--config-env", "--git-dir", "--work-tree",
                               "--namespace", "--super-prefix")):
                _violation(kind, f"git com opcao global {a.split('=')[0]} (executa/redireciona) bloqueado")
        if any(a == "--output" or a.startswith("--output=") or a == "--ext-diff" for a in post):
            _violation(kind, "git com --output/--ext-diff (grava/executa fora do controle)")
        if sub in GIT_NETWORK_SUBCOMMANDS:
            _violation(kind, f"git {sub} (rede) bloqueado")
        mutating = (
            (sub == "branch" and not _git_branch_readonly(post))
            or (sub == "config" and not any(a in _GIT_CONFIG_READ for a in post))
            or (sub == "worktree" and (not post or post[0] != "list"))
        )
        if sub == "config":  # --file/-f gravam em arquivo arbitrario: o alvo precisa estar autorizado
            for j, a in enumerate(post[:-1]):
                if a in ("--file", "-f"):
                    _check_write(os.path.join(_fs(cwd) or os.getcwd(), post[j + 1]), kind)
        if mutating or sub not in GIT_READONLY_SUBCOMMANDS:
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
                              "tempfile.", "ctypes.", "msvcrt.", "_winapi."))):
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
        elif event == "os.kill":
            _check_kill(args[0], event)
        elif event == "_winapi.CopyFile2":  # shutil.copy2/copystat no Windows nao emite open/copyfile
            _check_write(args[1], event)
        elif event == "_winapi.CreateFile":
            access, disp = int(args[1]), int(args[3])
            if access & _WRITE_ACCESS_BITS or disp in _WRITE_DISPOSITIONS:
                _check_write(args[0], event)
            else:
                _check_read(args[0])
        elif event == "_winapi.CreateJunction":
            _check_write(args[1], event)
            _check_write(args[0], event)  # alvo tambem dentro do sandbox (evita redirecionar escrita)
        elif event == "_winapi.CreateProcess":
            # CPython 3.12 entrega lixo em command_line neste evento: nao da para validar o executavel.
            # Aceita apenas chamadas vindas de subprocess (ja validado no evento subprocess.Popen) e do
            # spawn do multiprocessing (filho python; guarda via sitecustomize). Qualquer outro chamador direto
            # de _winapi.CreateProcess e bloqueado.
            caller = sys._getframe(1).f_globals.get("__name__", "")
            if caller not in ("subprocess", "multiprocessing.popen_spawn_win32"):
                _violation(event, f"CreateProcess direto a partir de {caller or '?'}")
        elif event == "_winapi.TerminateProcess":
            pid = _pid_of_handle(args[0])
            if pid is None:
                _violation(event, "nao foi possivel identificar o processo a terminar")
            else:
                _check_kill(pid, event)
        elif event == "ctypes.dlsym":
            fname = args[1] if len(args) > 1 else ""
            if isinstance(fname, str) and fname.lower() in _CTYPES_DENY:
                _violation(event, f"funcao nativa {fname} (escrita/execucao/rede fora da guarda)")
        elif event in _WINREG_WRITE:
            _violation(event, "escrita no registro do Windows e proibida em testes")
    finally:
        _tls.busy = False


_SQLITE_PATCHED = False


def _sqlite_authorizer(action: int, arg1: Any, arg2: Any, dbname: Any, source: Any) -> int:
    """Nega ``ATTACH DATABASE`` de arquivo fora do sandbox (o evento sqlite3.connect nao ve o ATTACH)."""
    import sqlite3
    if action == sqlite3.SQLITE_ATTACH:
        try:
            if arg1 and str(arg1) not in (":memory:",):
                _check_write(arg1, "sqlite3.attach")
        except IsolationViolation:
            return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK


def _patch_sqlite() -> None:
    """Instala o autorizador em toda conexao criada por sqlite3.connect / sqlite3.dbapi2.connect."""
    global _SQLITE_PATCHED
    if _SQLITE_PATCHED:
        return
    try:
        import sqlite3
        import sqlite3.dbapi2 as dbapi2
    except ImportError:
        return
    orig = sqlite3.connect

    def connect(*args: Any, **kwargs: Any) -> Any:
        con = orig(*args, **kwargs)
        try:
            con.set_authorizer(_sqlite_authorizer)
        except Exception:  # noqa: BLE001 - conexao exotica: nao quebrar o teste por causa da guarda
            pass
        return con

    sqlite3.connect = connect  # type: ignore[assignment]  # guarda de isolamento (ver docstring do modulo)
    dbapi2.connect = connect  # type: ignore[assignment]
    _SQLITE_PATCHED = True


_ASYNCIO_PATCHED = False


def _patch_asyncio() -> None:
    """O loop Proactor do Windows conecta via ``_overlapped.ConnectEx`` (sem evento ``socket.connect``).

    Envolve ``IocpProactor.connect``/``sendto`` para aplicar a mesma politica de rede da guarda.
    """
    global _ASYNCIO_PATCHED
    if _ASYNCIO_PATCHED or os.name != "nt":
        return
    try:
        from asyncio import windows_events
    except ImportError:
        return
    proactor = windows_events.IocpProactor

    def _wrap(name: str, addr_index: int) -> None:
        orig = getattr(proactor, name)

        def wrapped(self: Any, *args: Any, **kwargs: Any) -> Any:
            addr = kwargs.get("address", args[addr_index] if len(args) > addr_index else None)
            if isinstance(addr, tuple) and addr:
                try:
                    _check_net(addr[0], addr[1] if len(addr) > 1 else None, f"asyncio.{name}")
                except IsolationViolation:
                    raise
            return orig(self, *args, **kwargs)

        setattr(proactor, name, wrapped)

    _wrap("connect", 1)
    _wrap("sendto", 3)
    _ASYNCIO_PATCHED = True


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
    _patch_sqlite()
    _patch_asyncio()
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


def state_digest() -> str:
    """SHA-256 da configuracao efetiva da guarda (sem as excecoes de rede por teste).

    Serve para DETECTAR (nao impedir) adulteracao em processo da configuracao, p.ex. um conftest que
    esvazie ``forbidden_read`` ou desligue ``installed``. Ver ``seal``/``tampered``.
    """
    import hashlib

    blob = json.dumps({"installed": _State.installed, "sandbox": _State.sandbox,
                       "allowed_write": sorted(_State.allowed_write),
                       "forbidden_read": sorted(_State.forbidden_read), "repo_root": _State.repo_root},
                      sort_keys=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


_SEALED: list[str] = []


def seal() -> str:
    """Registra o digest da configuracao como referencia (chamado pelo plugin apos configurar)."""
    _SEALED[:] = [state_digest()]
    return _SEALED[0]


def tampered() -> bool:
    """True se a configuracao da guarda mudou desde ``seal()`` ou a guarda foi desligada."""
    return not _State.installed or (bool(_SEALED) and state_digest() != _SEALED[0])


def selftest(probe_path: str) -> bool:
    """True se uma escrita em ``probe_path`` (fora das raizes) foi bloqueada e registrada."""
    before = len(VIOLATIONS)
    # Sessao aninhada: o sitecustomize pode ter instalado uma copia da guarda (modulo ``_ark_guard``) com
    # outra classe de excecao e outra lista de violacoes; ambas contam como bloqueio do auto-teste.
    other = sys.modules.get("_ark_guard")
    other_list = other.VIOLATIONS if (other is not None and other is not sys.modules.get(__name__)) else None
    other_before = len(other_list) if other_list is not None else 0
    try:
        with open(probe_path, "w", encoding="utf-8") as fh:
            fh.write("x")
    except PermissionError as exc:
        if not str(exc).startswith("ARKLAND-ISOLAMENTO"):
            return False
        del VIOLATIONS[before:]
        if other_list is not None:
            del other_list[other_before:]
        return True
    except OSError:
        return False
    try:
        os.remove(probe_path)
    except OSError:
        pass
    return False
