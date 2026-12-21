"""Plugin pytest: sandbox exclusivo + guarda ativa, fail-closed.

Estabelecido em ``pytest_load_initial_conftests`` (tryfirst), isto e, antes de qualquer
conftest.py ou modulo do projeto ser importado. Ver docs/audits/CREDENTIAL_PROTECTION.md.
"""
from __future__ import annotations

import atexit
import glob
import json
import os
import re
import secrets
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

import pytest

from . import guard

ENV_SANDBOX = "ARKLAND_TEST_SANDBOX"
ENV_TOKEN = "ARKLAND_TEST_SANDBOX_TOKEN"
ENV_OWNER = "ARKLAND_TEST_SANDBOX_OWNER"
ENV_CFG = "ARKLAND_TEST_GUARD_CFG"
ENV_EXEC_NONCE = "ARKLAND_EXEC_NONCE"          # presente => execucao OFICIAL (modo estrito)
ENV_EXEC_HANDSHAKE = "ARKLAND_EXEC_HANDSHAKE"  # arquivo (dentro do sandbox) onde o plugin prova a guarda ativa
ENV_EXEC_INI = "ARKLAND_EXEC_INI"              # pytest.ini esperado (o executor passa -c)
ENV_EXEC_ROOT = "ARKLAND_EXEC_ROOT"            # rootdir esperado
FAKE_CREDENTIAL = "FAKE-NOT-A-SECRET-0001"
_MARKER = ".ark_sandbox"
_PKG_DIR = Path(__file__).resolve().parent

_SCRUB = re.compile(
    r"^(ARK|NVIDIA|OPENAI|ANTHROPIC|DISCORD|MYSQL|MARIADB|DB_|DATABASE|AWS_|AZURE|GOOGLE|GEMINI|"
    r"GITHUB|GH_|GIT_|SSH_|SMTP|REDIS|MONGO|POSTGRES|PG[A-Z]|STEAM|RCON|SENTRY|SLACK|TELEGRAM|"
    r"TWILIO|STRIPE|NPM_|PYPI|TWINE|HF_|HUGGING|OLLAMA|ONEDRIVE|XDG_)"
    r"|(TOKEN|SECRET|PASSWORD|PASSWD|API_?KEY|CREDENTIAL|PRIVATE_KEY)",
    re.IGNORECASE,
)
_PATH_VARS = ("APPDATA", "LOCALAPPDATA", "USERPROFILE", "HOME", "TEMP", "TMP", "TMPDIR",
              "PROGRAMDATA", "ALLUSERSPROFILE", "HOMEPATH", "HOMEDRIVE")

_STATE: dict[str, Any] = {}


def _abort(msg: str) -> pytest.UsageError:
    return pytest.UsageError(f"ARKLAND-ISOLAMENTO (fail-closed): {msg}")


def _known_folders() -> dict[str, str]:
    """Pastas reais do perfil via Known Folders (Windows) ou ``pwd`` (POSIX), independentes do ambiente atual.

    O executor redireciona APPDATA/USERPROFILE/etc. para o sandbox; derivar as raizes proibidas so dessas
    variaveis tornaria a lista vazia/errada se o processo ja nascesse redirecionado.
    """
    out: dict[str, str] = {}
    if sys.platform == "win32":
        import ctypes
        import uuid
        from ctypes import wintypes

        ids = {"profile": "5E6C858F-0E22-4760-9AFE-EA3317B67173",
               "roaming": "3EB685DB-65F9-4CF6-A03A-E3EF65729F3D",
               "local": "F1B32785-6FBA-4FCF-9D55-7B8E7F157091",
               "programdata": "62AB5D82-FDC1-4DC3-A9DD-070D1D495D97"}

        class _GUID(ctypes.Structure):
            _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD), ("d", ctypes.c_ubyte * 8)]

        try:
            fn = ctypes.windll.shell32.SHGetKnownFolderPath  # type: ignore[attr-defined]  # so existe no Windows
            fn.argtypes = [ctypes.POINTER(_GUID), wintypes.DWORD, wintypes.HANDLE, ctypes.POINTER(ctypes.c_wchar_p)]
            for name, gid in ids.items():
                u = uuid.UUID(gid)
                g = _GUID(u.time_low, u.time_mid, u.time_hi_version, (ctypes.c_ubyte * 8)(*u.bytes[8:]))
                ptr = ctypes.c_wchar_p()
                if fn(ctypes.byref(g), 0, None, ctypes.byref(ptr)) == 0 and ptr.value:
                    out[name] = ptr.value
                ctypes.windll.ole32.CoTaskMemFree(ptr)  # type: ignore[attr-defined]  # so existe no Windows
        except (OSError, AttributeError):
            out.clear()
    else:
        try:
            import pwd

            out["profile"] = pwd.getpwuid(os.getuid()).pw_dir  # type: ignore[attr-defined]  # so existe em POSIX
        except (ImportError, KeyError):
            pass
    return out


def _real_forbidden() -> list[str]:
    """Caminhos REAIS proibidos (padroes do perfil real + variaveis atuais), resolvidos antes de redefinir o env."""
    out: list[str] = []
    kf = _known_folders()
    home = kf.get("profile") or os.path.expanduser("~")
    bases = [os.environ.get(v) for v in ("APPDATA", "LOCALAPPDATA", "PROGRAMDATA")]
    bases += [kf.get("roaming"), kf.get("local"), kf.get("programdata")]
    if kf.get("profile"):
        bases += [os.path.join(home, "AppData", "Roaming"), os.path.join(home, "AppData", "Local")]
    for base in {b for b in bases if b}:
        out.append(os.path.join(base, "ARKLAND-ServerManager"))
        out.extend(glob.glob(os.path.join(glob.escape(base), "ARKLAND*")))
        out.extend(glob.glob(os.path.join(glob.escape(base), "arkland*")))
    for d in (".ssh", ".aws", ".azure", ".kube", ".gnupg", ".git-credentials", ".netrc",
              os.path.join(".config", "gh")):
        out.append(os.path.join(home, d))
    for drive in {"C:\\", "D:\\", os.path.splitdrive(os.getcwd())[0] + "\\"}:
        out.append(os.path.join(drive, "ARKLAND"))
        out.extend(glob.glob(os.path.join(drive, "ARKLAND*")))
    return sorted(set(out))


def _write_site(site: Path, cfg: dict[str, Any]) -> None:
    site.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(_PKG_DIR / "guard.py", site / "_ark_guard.py")
    shutil.copyfile(_PKG_DIR / "_sitecustomize.py", site / "sitecustomize.py")
    (site / "guard_cfg.json").write_text(json.dumps(cfg), encoding="utf-8")


def sandbox_env_vars(sb: Path, site: Path, cfg_path: Path, token: str, real_user_base: str) -> dict[str, str]:
    """Variaveis que redirecionam TODOS os caminhos sensiveis para dentro do sandbox (e cria os diretorios)."""
    roam, local = sb / "AppData" / "Roaming", sb / "AppData" / "Local"
    home, tmp, pdata = sb / "home", sb / "tmp", sb / "ProgramData"
    for d in (roam, local, home, tmp, pdata, sb / "xdg" / "config", sb / "xdg" / "data",
              sb / "xdg" / "cache"):
        d.mkdir(parents=True, exist_ok=True)
    return {
        "APPDATA": str(roam), "LOCALAPPDATA": str(local), "USERPROFILE": str(home),
        "HOME": str(home), "HOMEDRIVE": os.path.splitdrive(str(home))[0],
        "HOMEPATH": os.path.splitdrive(str(home))[1], "TEMP": str(tmp), "TMP": str(tmp),
        "TMPDIR": str(tmp), "PROGRAMDATA": str(pdata), "ALLUSERSPROFILE": str(pdata),
        "XDG_CONFIG_HOME": str(sb / "xdg" / "config"), "XDG_DATA_HOME": str(sb / "xdg" / "data"),
        "XDG_CACHE_HOME": str(sb / "xdg" / "cache"),
        # Raiz de backups do ARKLAND: sem isto o código cai em D:\Backups (disco real).
        "ARKLAND_BACKUP_ROOT": str(sb / "Backups"),
        "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0",
        "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUSERBASE": real_user_base,
        ENV_SANDBOX: str(sb), ENV_TOKEN: token, ENV_CFG: str(cfg_path),
        "ARKLAND_TEST_FAKE_CREDENTIAL": FAKE_CREDENTIAL,
    }


def prepare_sandbox(parent: Path, repo_root: Path, *, extra_forbidden: list[str] | None = None,
                    real_forbidden: list[str] | None = None) -> tuple[Path, dict[str, str]]:
    """Cria um sandbox exclusivo (marcador+token+``_site``) e devolve ``(sandbox, env_vars)``.

    Uso pelo executor oficial: o processo filho ja nasce com a guarda via ``sitecustomize`` (PYTHONPATH),
    e o plugin entra em modo "reuse" validando marcador/token. ``real_forbidden`` deve ser calculado ANTES
    de redirecionar o ambiente (padrao: ``_real_forbidden()`` com o ambiente atual).
    """
    forbidden = sorted(set((real_forbidden if real_forbidden is not None else _real_forbidden())
                           + list(extra_forbidden or [])))
    sb = Path(tempfile.mkdtemp(prefix="ark_pytest_sandbox_", dir=str(parent))).resolve()
    token = secrets.token_hex(16)
    (sb / _MARKER).write_text(token, encoding="utf-8")
    site = sb / "_site"
    cfg = {"sandbox": str(sb), "site_dir": str(site), "allowed_write": [str(sb)],
           "forbidden_read": forbidden, "repo_root": str(Path(repo_root).resolve())}
    _write_site(site, cfg)
    try:
        import site as _site
        real_user_base = _site.getuserbase()
    except Exception:  # noqa: BLE001 - sem user base: nada a preservar
        real_user_base = ""
    env = sandbox_env_vars(sb, site, site / "guard_cfg.json", token, real_user_base)
    return sb, env


def _apply_env(sb: Path, site: Path, cfg_path: Path, token: str, real_user_base: str) -> None:
    for k in list(os.environ):
        if _SCRUB.search(k):
            del os.environ[k]
    os.environ.update(sandbox_env_vars(sb, site, cfg_path, token, real_user_base))
    pp = os.environ.get("PYTHONPATH", "")
    if str(site) not in pp.split(os.pathsep):
        os.environ["PYTHONPATH"] = str(site) + (os.pathsep + pp if pp else "")


def _verify_env(sb: Path) -> None:
    sbn = guard.norm(str(sb))
    checks = {
        "APPDATA": os.environ.get("APPDATA", ""), "LOCALAPPDATA": os.environ.get("LOCALAPPDATA", ""),
        "USERPROFILE": os.environ.get("USERPROFILE", ""), "HOME": os.environ.get("HOME", ""),
        "TEMP": os.environ.get("TEMP", ""), "Path.home()": str(Path.home()),
        "expanduser": os.path.expanduser("~"), "gettempdir": tempfile.gettempdir(),
    }
    for name, val in checks.items():
        if not val or not guard._under(guard.norm(val), sbn):
            raise _abort(f"{name} nao resolve dentro do sandbox")


_STRICT_ALLOWED_BLOCKS = frozenset({"cacheprovider", "doctest"})


def _strict_mode_checks(config: pytest.Config, execenv: dict[str, str]) -> None:
    """Execucao OFICIAL (executor): recusa qualquer configuracao que possa desligar a protecao."""
    ns = getattr(config, "known_args_namespace", None)
    inv = [str(a) for a in getattr(getattr(config, "invocation_params", None), "args", ())]
    for var in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTEST_DISABLE_PLUGIN_AUTOLOAD"):
        if os.environ.get(var):
            raise _abort(f"modo oficial: variavel {var} nao e permitida")
    if getattr(ns, "noconftest", False):
        raise _abort("modo oficial: --noconftest nao e permitido")
    if getattr(ns, "override_ini", None):
        raise _abort("modo oficial: -o/--override-ini nao e permitido")
    vals = [a[2:] for a in inv if a.startswith("-p") and len(a) > 2] + [
        inv[i + 1] for i, a in enumerate(inv) if a == "-p" and i + 1 < len(inv)]
    for v in vals:
        v = v.lstrip("=")
        if v.startswith("no:") and v[3:] not in _STRICT_ALLOWED_BLOCKS:
            raise _abort(f"modo oficial: desativar o plugin {v[3:]} nao e permitido")
    exp_ini, exp_root = execenv.get(ENV_EXEC_INI, ""), execenv.get(ENV_EXEC_ROOT, "")
    got_ini = str(getattr(config, "inipath", "") or "")
    if not exp_ini or os.path.normcase(os.path.realpath(got_ini)) != os.path.normcase(os.path.realpath(exp_ini)):
        raise _abort("modo oficial: arquivo de configuracao do pytest diferente do esperado")
    if not exp_root or os.path.normcase(os.path.realpath(str(config.rootpath))) != os.path.normcase(
            os.path.realpath(exp_root)):
        raise _abort("modo oficial: rootdir diferente do esperado")


def _activate(config: pytest.Config) -> None:
    # Variaveis do executor sao CONSUMIDAS aqui (nao vazam para sessoes/filhos aninhados).
    execenv = {k: os.environ.pop(k) for k in (ENV_EXEC_NONCE, ENV_EXEC_HANDSHAKE, ENV_EXEC_INI, ENV_EXEC_ROOT)
               if k in os.environ}
    _STATE["exec"] = execenv
    if execenv.get(ENV_EXEC_NONCE):
        _strict_mode_checks(config, execenv)
    root = Path(str(config.rootpath)).resolve()
    env_sb = os.environ.get(ENV_SANDBOX)
    reuse: Path | None = None
    if env_sb and Path(env_sb).exists():
        p = Path(env_sb)
        marker = p / _MARKER
        token = os.environ.get(ENV_TOKEN, "")
        if not (marker.is_file() and token and marker.read_text(encoding="utf-8") == token
                and (p / "_site" / "guard_cfg.json").is_file()):
            raise _abort("variavel de sandbox herdada invalida (marcador/token ausente)")
        reuse = p

    ns = getattr(config, "known_args_namespace", None)
    basetemp = getattr(ns, "basetemp", None)

    if reuse is not None:
        cfg = json.loads((reuse / "_site" / "guard_cfg.json").read_text(encoding="utf-8"))
        sb, site, token = reuse, reuse / "_site", os.environ[ENV_TOKEN]
        forbidden = cfg["forbidden_read"]
        allowed = list(cfg["allowed_write"])
        owner = os.environ.get(ENV_OWNER) == str(os.getpid())
        os.environ[ENV_CFG] = str(site / "guard_cfg.json")
        pp = os.environ.get("PYTHONPATH", "")
        if str(site) not in pp.split(os.pathsep):
            os.environ["PYTHONPATH"] = str(site) + (os.pathsep + pp if pp else "")
    else:
        try:
            import site as _site
            real_user_base = _site.getuserbase()
        except Exception:
            real_user_base = ""
        forbidden = _real_forbidden()
        keep_sandbox = os.environ.get("ARKLAND_TEST_KEEP_SANDBOX") == "1"  # lido ANTES do scrub (^ARK)
        try:
            sb = Path(tempfile.mkdtemp(prefix="ark_pytest_sandbox_")).resolve()
        except OSError as exc:
            raise _abort(f"nao foi possivel criar o sandbox ({type(exc).__name__})") from exc
        token = secrets.token_hex(16)
        (sb / _MARKER).write_text(token, encoding="utf-8")
        site = sb / "_site"
        allowed = [str(sb)]
        if basetemp:
            allowed.append(str(Path(str(basetemp)).resolve()))
        cfg = {"sandbox": str(sb), "site_dir": str(site), "allowed_write": allowed,
               "forbidden_read": forbidden, "repo_root": str(root)}
        _write_site(site, cfg)
        _apply_env(sb, site, site / "guard_cfg.json", token, real_user_base)
        os.environ[ENV_OWNER] = str(os.getpid())
        owner = True
        if not keep_sandbox:
            atexit.register(shutil.rmtree, str(sb), True)

    tempfile.tempdir = None  # descarta cache de gettempdir()
    sys.dont_write_bytecode = True
    _verify_env(sb)
    sbn = guard.norm(str(sb))
    for f in forbidden:
        if guard._under(sbn, guard._norm_light(f)) or (
                basetemp and guard._under(guard.norm(str(basetemp)), guard._norm_light(f))):
            raise _abort("sandbox/basetemp dentro de caminho real proibido")
    if basetemp and str(Path(str(basetemp)).resolve()) not in allowed:
        allowed.append(str(Path(str(basetemp)).resolve()))

    guard.install(sandbox=str(sb), site_dir=str(site), allowed_write=allowed,
                  forbidden_read=forbidden, repo_root=str(root))
    probe = root / f".ark_isolation_probe_{os.getpid()}"
    if not guard.selftest(str(probe)):
        raise _abort("auto-teste da guarda de escrita falhou (hook nao bloqueou)")
    guard.seal()  # referencia ANTES de qualquer conftest: adulteracao posterior em processo e detectada
    _STATE.update(sandbox=sb, owner=owner, forbidden=forbidden, reuse=reuse is not None, probe_dir=str(root))
    config._ark_isolation_active = True  # type: ignore[attr-defined]  # atributo dinamico do plugin


@pytest.hookimpl(tryfirst=True)
def pytest_load_initial_conftests(early_config: pytest.Config, parser: Any, args: Any) -> None:
    """Estabelece o isolamento antes de qualquer conftest/import do projeto."""
    _activate(early_config)


def pytest_configure(config: pytest.Config) -> None:
    if not getattr(config, "_ark_isolation_active", False):
        raise pytest.UsageError("ARKLAND-ISOLAMENTO (fail-closed): plugin nao ativado.")
    config.addinivalue_line("markers", "allow_network: libera rede nao-loopback/DNS para o teste (proibido por padrao)")
    config.addinivalue_line("markers", "allow_mysql: libera portas 3306/3307 para o teste (proibido por padrao)")
    bt = getattr(config.option, "basetemp", None)
    was_tampered = guard.tampered()
    if bt:
        guard.add_allowed_write(str(bt))
    if not was_tampered:
        guard.seal()  # re-sela (basetemp); se ja adulterada, mantem a referencia original


def pytest_report_header(config: pytest.Config) -> str:
    return f"ark-isolation: ATIVO sandbox={_STATE.get('sandbox')}"


def _sha256_file(path: Path) -> str:
    import hashlib

    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _write_handshake(phase: str, extra: dict[str, Any]) -> None:
    """Prova de guarda ativa para o executor oficial: so grava quando ARKLAND_EXEC_NONCE existe."""
    execenv = _STATE.get("exec") or {}
    nonce, target = execenv.get(ENV_EXEC_NONCE), execenv.get(ENV_EXEC_HANDSHAKE)
    if not nonce or not target:
        return
    rec = {"schema_version": 1, "phase": phase, "nonce": nonce, "pid": os.getpid(), "ppid": os.getppid(),
           "guard_module": guard.__name__, "guard_installed": guard.is_installed(),
           "guard_tampered": guard.tampered(), "guard_from_startup": "_ark_guard" in sys.modules,
           "python": sys.version.split()[0], "pytest": pytest.__version__,
           "plugin_sha256": _sha256_file(_PKG_DIR / "plugin.py"),
           "guard_sha256": _sha256_file(_PKG_DIR / "guard.py"), **extra}
    Path(target + f".{phase}").write_text(json.dumps(rec, sort_keys=True), encoding="utf-8")


def pytest_sessionstart(session: pytest.Session) -> None:
    config = session.config
    ns = getattr(config, "known_args_namespace", None)
    plugins = sorted({f"{d.project_name}=={d.version}" for _p, d in config.pluginmanager.list_plugin_distinfo()})
    probe = Path(_STATE.get("probe_dir", ".")) / f".ark_isolation_probe_{os.getpid()}"
    _write_handshake("start", {
        "selftest_blocked": guard.selftest(str(probe)), "sandbox": str(_STATE.get("sandbox")),
        "inifile": str(getattr(config, "inipath", "") or ""), "rootdir": str(config.rootpath),
        "noconftest": bool(getattr(ns, "noconftest", False)),
        "override_ini": list(getattr(ns, "override_ini", None) or []),
        "addopts_env": bool(os.environ.get("PYTEST_ADDOPTS")),
        "plugin_registered": config.pluginmanager.has_plugin("ark_test_isolation.plugin"),
        "dist_plugins": plugins})


def _tamper_check(where: str) -> None:
    if guard.tampered():
        msg = f"ARKLAND-ISOLAMENTO adulteracao da guarda detectada ({where}) [teste={guard.CURRENT_TEST}]"
        if msg not in guard.VIOLATIONS:
            guard.VIOLATIONS.append(msg)
        pytest.fail(msg, pytrace=False)


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item: pytest.Item) -> None:
    _tamper_check("setup")
    guard.CURRENT_TEST = item.nodeid
    _STATE["child_log_mark"] = len(_child_log_lines())
    guard.set_network(allow_network=item.get_closest_marker("allow_network") is not None,
                      allow_mysql=item.get_closest_marker("allow_mysql") is not None)


@pytest.hookimpl(trylast=True)
def pytest_runtest_teardown(item: pytest.Item) -> None:
    guard.set_network(False, False)
    try:
        _collect_child_violations(item)
        _tamper_check("teardown")
    finally:
        guard.CURRENT_TEST = ""


# Violacoes de FILHOS que invalidam a evidencia (escrita/leitura/rede externa/MySQL/registro/git fora das raizes).
# As demais (politica de execucao, ex.: `git remote` recusado e tratado pelo filho) sao registradas na evidencia.
_CHILD_BLOCKING = ("escrita", "leitura", "rede externa", "MySQL", "registro", "fora das raizes")
_SELFTEST_DIRS = ("tests/isolation/", "tests/executor/")  # provocam violacoes DE PROPOSITO (testam a propria guarda)


def _child_log_lines() -> list[str]:
    """Linhas de ``<sandbox>/_exec/violations.log`` (escritas pela guarda em QUALQUER processo do sandbox)."""
    sb = _STATE.get("sandbox")
    if sb is None:
        return []
    try:
        return (Path(sb) / "_exec" / "violations.log").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []


def _collect_child_violations(item: pytest.Item) -> None:
    """R-08: violacoes de processos FILHOS (nao o pytest) durante o teste tornam-se violacoes da sessao."""
    new = _child_log_lines()[int(_STATE.get("child_log_mark", 0)):]
    if item.nodeid.replace("\\", "/").startswith(_SELFTEST_DIRS):
        return
    me = f"[pid={os.getpid()}] "
    for ln in new:
        if ln.startswith(me) or ".ark_isolation_probe_" in ln:
            continue  # do proprio pytest: ja esta em guard.VIOLATIONS
        if any(m in ln for m in _CHILD_BLOCKING):
            guard.VIOLATIONS.append(f"(processo filho) {ln[:300]}")  # protecao de dados: invalida a evidencia
        else:
            info = _STATE.setdefault("child_info", [])
            msg = re.sub(r"^\[pid=\d+\] ", "", ln)[:200]
            if msg not in info and len(info) < 20:
                info.append(msg)  # politica de processos/rede local do filho (ex.: git remote): so informativo


def _all_violations() -> list[str]:
    out = list(guard.VIOLATIONS)
    other = sys.modules.get("_ark_guard")
    if other is not None:
        out.extend(other.VIOLATIONS)
    return out


def pytest_terminal_summary(terminalreporter: Any) -> None:
    v = _all_violations()
    if v:
        terminalreporter.section("ARKLAND-ISOLAMENTO: violacoes registradas", sep="!")
        for line in v:
            terminalreporter.write_line(line)


@pytest.hookimpl(trylast=True)
def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    tampered = guard.tampered()
    if tampered and "ARKLAND-ISOLAMENTO adulteracao da guarda detectada (fim)" not in guard.VIOLATIONS:
        guard.VIOLATIONS.append("ARKLAND-ISOLAMENTO adulteracao da guarda detectada (fim)")
    probe = Path(_STATE.get("probe_dir", ".")) / f".ark_isolation_probe_{os.getpid()}"
    still_blocks = (not tampered) and guard.selftest(str(probe))
    viol = _all_violations()
    if viol and int(exitstatus) == 0:
        session.exitstatus = pytest.ExitCode.TESTS_FAILED
    _write_handshake("end", {"violations": len(viol), "violation_messages": viol[:50],
                             "child_policy_blocks": list(_STATE.get("child_info", [])),
                             "guard_blocks_at_end": still_blocks, "pytest_exitstatus": int(session.exitstatus)})
