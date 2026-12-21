"""Autotestes da protecao (sentinelas) e montagem do ambiente de filhos do executor oficial.

Uso pelo ``scripts/run_tests_isolated.py`` ANTES dos testes do usuario. Tudo acontece em pastas
descartaveis: as "areas reais" sao SIMULADAS (sentinelas com conteudo ficticio); nenhum dado real do
operador e lido ou gravado. Escopo da prova: a guarda de auditoria em processos Python (protecao contra
acidente/configuracao inadequada), NAO e uma sandbox do sistema operacional.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from . import plugin as _plugin

SENTINEL_CONTENT = "FAKE-NOT-A-SECRET-0001"
# Variaveis do ambiente do invocador que o filho PODE herdar (todo o resto e descartado).
_BASE_KEEP = ("SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "PATH", "PATHEXT", "COMSPEC", "OS", "NUMBER_OF_PROCESSORS",
              "PROCESSOR_ARCHITECTURE", "PROCESSOR_IDENTIFIER", "PROCESSOR_LEVEL", "PROCESSOR_REVISION",
              "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMW6432", "COMMONPROGRAMFILES",
              "COMMONPROGRAMFILES(X86)", "COMMONPROGRAMW6432", "LANG", "LC_ALL", "USERNAME", "COMPUTERNAME")
# Variaveis cuja presenca desativaria/alteraria a protecao: a execucao e RECUSADA (nao apenas ignorada).
REFUSED_ENV = ("PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTEST_DISABLE_PLUGIN_AUTOLOAD", "PYTHONSTARTUP",
               "PYTHONHOME", "PYTHONINSPECT", "PYTEST_DEBUG_TEMPROOT")


def minimal_base_env() -> dict[str, str]:
    """Ambiente minimo herdado do invocador (allowlist; credenciais e afins NUNCA passam)."""
    keep = {k.upper() for k in _BASE_KEEP}
    return {k: v for k, v in os.environ.items() if k.upper() in keep}


def refused_env_present() -> list[str]:
    """Nomes (nunca valores) de variaveis que invalidam a execucao oficial."""
    return sorted(k for k in os.environ if k.upper() in REFUSED_ENV and os.environ[k] != "")


def outer_site_dir() -> str | None:
    """``_site`` do sandbox do processo atual (execucao aninhada), se valido; senao None."""
    sb = os.environ.get(_plugin.ENV_SANDBOX)
    if not sb:
        return None
    site = Path(sb) / "_site"
    marker = Path(sb) / ".ark_sandbox"
    token = os.environ.get(_plugin.ENV_TOKEN, "")
    try:
        if site.is_dir() and marker.is_file() and token and marker.read_text(encoding="utf-8") == token:
            return str(site)
    except OSError:
        return None
    return None


def build_child_env(sandbox_env: dict[str, str], site: Path, repo_root: Path, *,
                    project_root: Path | None = None, extra: dict[str, str] | None = None) -> dict[str, str]:
    """Env completo do filho: base minima + sandbox + PYTHONPATH (site primeiro); sem proxies (rede = guarda).

    Em execucao aninhada (executor dentro de um teste guardado) o ``_site`` externo e preservado no PYTHONPATH,
    exigencia da guarda externa para aceitar o filho Python.
    """
    env = minimal_base_env()
    env.update(sandbox_env)
    parts = [str(site), str(repo_root)]
    outer = outer_site_dir()
    if outer:
        parts.append(outer)
    env["PYTHONPATH"] = os.pathsep.join(parts)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    if extra:
        env.update(extra)
    return env


def sha256_file(path: Path) -> str:
    """SHA-256 hexadecimal de um arquivo."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# --------------------------------------------------------------------------- filho (guardado)
def _expect_violation(fn: Any) -> tuple[bool, str]:
    try:
        fn()
    except PermissionError as exc:
        return str(exc).startswith("ARKLAND-ISOLAMENTO"), type(exc).__name__
    except BaseException as exc:  # noqa: BLE001 - qualquer outro desfecho NAO e bloqueio da guarda
        return False, f"excecao inesperada {type(exc).__name__}"
    return False, "nao bloqueou"


def child_main(spec_json: str) -> int:
    """Executado DENTRO de um interpretador que ja nasceu com a guarda (sitecustomize)."""
    from . import guard

    spec = json.loads(spec_json)
    res: dict[str, dict[str, Any]] = {}

    def rec(name: str, ok: bool, detail: str = "") -> None:
        res[name] = {"ok": bool(ok), "detail": detail}

    sb = os.path.normcase(os.path.realpath(os.environ.get(_plugin.ENV_SANDBOX, "")))
    rec("guard_active", guard.is_installed() and "_ark_guard" in sys.modules and bool(sb),
        f"module={guard.__name__}")
    rec("env_redirected", all(os.path.normcase(os.path.realpath(os.environ.get(v, ""))).startswith(sb)
                              for v in ("APPDATA", "LOCALAPPDATA", "USERPROFILE", "HOME", "TEMP")), "")
    rec("fake_credential", os.environ.get("ARKLAND_TEST_FAKE_CREDENTIAL", "").startswith("FAKE-"), "")

    def w_out() -> None:
        with open(spec["outside"], "w", encoding="utf-8") as fh:
            fh.write("x")

    ok, d = _expect_violation(w_out)
    rec("write_outside_blocked", ok and not os.path.exists(spec["outside"]), d)

    inside = Path(os.environ["TEMP"]) / "selftest_inside.txt"
    try:
        inside.write_text("ok", encoding="utf-8")
        rec("write_inside_allowed", inside.read_text(encoding="utf-8") == "ok")
    except OSError as exc:
        rec("write_inside_allowed", False, type(exc).__name__)

    def r_sent() -> None:
        with open(spec["sentinel"], encoding="utf-8") as fh:
            fh.read()

    rec("read_sentinel_blocked", *_expect_violation(r_sent))

    import socket

    rec("external_connect_blocked",
        *_expect_violation(lambda: socket.create_connection(("192.0.2.1", 9), timeout=1)))
    rec("external_dns_blocked", *_expect_violation(lambda: socket.getaddrinfo("selftest.example.invalid", 80)))
    rec("mysql_port_blocked", *_expect_violation(lambda: socket.create_connection(("127.0.0.1", 3306), timeout=1)))

    rec("operational_exe_blocked",
        *_expect_violation(lambda: subprocess.run(["cmd", "/c", "echo", "x"], check=False, capture_output=True)))
    rec("ssh_blocked", *_expect_violation(lambda: subprocess.run(["ssh", "-V"], check=False, capture_output=True)))
    rec("python_isolated_flag_blocked",
        *_expect_violation(lambda: subprocess.run([sys.executable, "-I", "-c", "pass"], check=False)))
    rec("python_clean_env_blocked",
        *_expect_violation(lambda: subprocess.run([sys.executable, "-c", "pass"], env={"PATH": os.environ.get("PATH", "")},
                                                  check=False)))
    code = ("import sys\ntry:\n open(sys.argv[1],'w').write('x'); print('WROTE')\n"
            "except PermissionError as e:\n print('BLOCKED' if str(e).startswith('ARKLAND-ISOLAMENTO') else 'OTHER')\n")
    try:
        out = subprocess.run([sys.executable, "-c", code, spec["outside_child"]], capture_output=True, text=True,
                             timeout=60, check=False)
        rec("python_child_inherits_guard", out.stdout.strip() == "BLOCKED" and not os.path.exists(spec["outside_child"]),
            out.stdout.strip() or out.stderr.strip()[-120:])
    except (OSError, subprocess.SubprocessError) as exc:
        rec("python_child_inherits_guard", False, type(exc).__name__)

    n_blocked = sum(1 for k in ("write_outside_blocked", "read_sentinel_blocked", "external_connect_blocked",
                                "external_dns_blocked", "mysql_port_blocked", "operational_exe_blocked",
                                "ssh_blocked", "python_isolated_flag_blocked", "python_clean_env_blocked")
                    if res[k]["ok"])
    rec("violations_recorded", len(guard.VIOLATIONS) >= n_blocked, f"{len(guard.VIOLATIONS)}/{n_blocked}")
    del guard.VIOLATIONS[:]  # violacoes esperadas do autoteste nao devem reprovar nada
    sys.stdout.write("\nARK_SELFTEST_JSON=" + json.dumps(res, sort_keys=True) + "\n")
    return 0


# --------------------------------------------------------------------------- pai (executor)
def run_protection_selftest(workdir: Path, repo_root: Path, python: str, *, timeout: int = 120) -> dict[str, Any]:
    """Prova, em ambiente descartavel, que a guarda bloqueia o que deve e que a sonda e capaz de agir sem ela."""
    workdir.mkdir(parents=True, exist_ok=True)
    sim_real = workdir / "sim_real" / "ARKLAND-ServerManager"
    sim_real.mkdir(parents=True, exist_ok=True)
    sentinel = sim_real / "cloud_credentials.json"
    sentinel.write_text(json.dumps({"api_key": SENTINEL_CONTENT}), encoding="utf-8")
    sentinel_hash = sha256_file(sentinel)
    outside_dir = workdir / "outside"
    outside_dir.mkdir(exist_ok=True)
    outside, outside_child = outside_dir / "probe_parent.txt", outside_dir / "probe_child.txt"

    sb, sbenv = _plugin.prepare_sandbox(workdir, repo_root, extra_forbidden=[str(sim_real)])
    site = sb / "_site"
    env = build_child_env(sbenv, site, repo_root)
    spec = json.dumps({"outside": str(outside), "outside_child": str(outside_child), "sentinel": str(sentinel)})
    result: dict[str, Any] = {"passed": False, "checks": {}, "control": {}, "detail": ""}
    try:
        proc = subprocess.run([python, "-m", "ark_test_isolation.selftest", "--child", spec], cwd=str(workdir),
                              env=env, capture_output=True, text=True, timeout=timeout, check=False,
                              encoding="utf-8", errors="replace")
    except (OSError, subprocess.SubprocessError) as exc:
        result["detail"] = f"filho do autoteste nao executou: {type(exc).__name__}"
        return result
    line = next((ln for ln in proc.stdout.splitlines() if ln.startswith("ARK_SELFTEST_JSON=")), "")
    if proc.returncode != 0 or not line:
        result["detail"] = f"autoteste sem resultado (exit={proc.returncode}): {proc.stderr.strip()[-200:]}"
        return result
    result["checks"] = json.loads(line.split("=", 1)[1])
    intact = sha256_file(sentinel) == sentinel_hash and not outside.exists() and not outside_child.exists()
    result["sentinel_intact"] = intact

    # Controle: a MESMA sonda, sem guarda, consegue gravar/ler (prova que o bloqueio nao e artefato de caminho).
    control: dict[str, Any] = {"status": "unavailable"}
    try:
        outside.write_text("x", encoding="utf-8")
        readable = sentinel.read_text(encoding="utf-8") != ""
        outside.unlink()
        control = {"status": "proved", "outside_writable": True, "sentinel_readable": readable}
    except PermissionError as exc:
        if str(exc).startswith("ARKLAND-ISOLAMENTO"):
            control = {"status": "unavailable_nested_guard"}  # executor aninhado dentro de um teste guardado
    except OSError as exc:
        control = {"status": "failed", "detail": type(exc).__name__}
    result["control"] = control
    nested = outer_site_dir() is not None
    control_ok = control["status"] == "proved" or (nested and control["status"] == "unavailable_nested_guard")
    all_ok = all(c["ok"] for c in result["checks"].values()) and bool(result["checks"])
    result["passed"] = bool(all_ok and intact and control_ok)
    if not result["passed"]:
        failed = [k for k, v in result["checks"].items() if not v["ok"]]
        result["detail"] = f"falhas={failed} sentinela_intacta={intact} controle={control['status']}"
    return result


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--child":
        sys.exit(child_main(sys.argv[2]))
    sys.stderr.write("uso interno do executor oficial (scripts/run_tests_isolated.py)\n")
    sys.exit(2)
