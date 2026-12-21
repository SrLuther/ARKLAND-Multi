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


def _real_forbidden() -> list[str]:
    """Caminhos REAIS proibidos, resolvidos antes de redefinir o env."""
    out: list[str] = []
    home = os.path.expanduser("~")
    for var in ("APPDATA", "LOCALAPPDATA", "PROGRAMDATA"):
        base = os.environ.get(var)
        if base:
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


def _apply_env(sb: Path, site: Path, cfg_path: Path, token: str, real_user_base: str) -> None:
    for k in list(os.environ):
        if _SCRUB.search(k):
            del os.environ[k]
    roam, local = sb / "AppData" / "Roaming", sb / "AppData" / "Local"
    home, tmp, pdata = sb / "home", sb / "tmp", sb / "ProgramData"
    for d in (roam, local, home, tmp, pdata, sb / "xdg" / "config", sb / "xdg" / "data",
              sb / "xdg" / "cache"):
        d.mkdir(parents=True, exist_ok=True)
    os.environ.update({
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
    })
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


def _activate(config: pytest.Config) -> None:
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
    _STATE.update(sandbox=sb, owner=owner, forbidden=forbidden)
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
    if bt:
        guard.add_allowed_write(str(bt))


def pytest_report_header(config: pytest.Config) -> str:
    return f"ark-isolation: ATIVO sandbox={_STATE.get('sandbox')}"


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item: pytest.Item) -> None:
    guard.CURRENT_TEST = item.nodeid
    guard.set_network(allow_network=item.get_closest_marker("allow_network") is not None,
                      allow_mysql=item.get_closest_marker("allow_mysql") is not None)


@pytest.hookimpl(trylast=True)
def pytest_runtest_teardown(item: pytest.Item) -> None:
    guard.set_network(False, False)
    guard.CURRENT_TEST = ""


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
    if _all_violations() and int(exitstatus) == 0:
        session.exitstatus = pytest.ExitCode.TESTS_FAILED
