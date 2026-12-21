#!/usr/bin/env python3
"""Executor OFICIAL e fail-closed dos testes ARKLAND (Fase 1.1).

Uso::

    python scripts/run_tests_isolated.py [--suite tests|arkshop|all|project] [--evidence-out PATH]
                                         [--timeout SEG] [-- <argumentos pytest permitidos>]
    python scripts/run_tests_isolated.py --self-test [--evidence-out PATH]

O que faz (e o que NAO faz): ver ``docs/audits/phase01_1_evidence/isolation/README.md``.
Resumo: monta a linha de comando do pytest ELE MESMO (allowlist de argumentos), cria um sandbox exclusivo,
inicia o filho com o interpretador ja guardado (``sitecustomize`` -> ``_ark_guard``), roda autotestes da protecao com
sentinelas ANTES dos testes, exige um handshake provado do plugin (``ARKLAND_EXEC_NONCE``), registra evidencia JSON
(commit, arvore, hashes da guarda, versoes, codigos de saida) e invalida a evidencia em caso de violacao.

Codigos de saida do executor (alem dos codigos do pytest 0-5, repassados SOMENTE com isolamento comprovado):
  70 argumento/variavel de ambiente recusado     71 guarda NAO comprovada (handshake ausente/invalido)
  72 autoteste da protecao falhou                73 violacao do isolamento (evidencia invalidada)
  74 pre-condicao nao atendida (config/ferramentas)   75 tempo esgotado   76 erro interno / interrompido

LIMITES (honestidade): a guarda e um hook de auditoria Python + redirecionamento de ambiente. Protege contra
ACIDENTE e CONFIGURACAO inadequada e dificulta manipulacao; NAO e sandbox do sistema operacional: codigo
deliberadamente malicioso no proprio processo (ou codigo nativo) pode contorna-la. O handshake e prova de
configuracao, nao de inviolabilidade. Rede: bloqueio a nivel de Python, nao firewall.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import importlib.util
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

SCHEMA_VERSION = 1
TOOL = "run_tests_isolated"
EXIT_OK = 0
EXIT_REFUSED = 70
EXIT_GUARD_NOT_PROVEN = 71
EXIT_SELFTEST_FAILED = 72
EXIT_ISOLATION_VIOLATED = 73
EXIT_PRECONDITION = 74
EXIT_TIMEOUT = 75
EXIT_INTERNAL = 76
EXIT_CODE_MAP = {"refused": 70, "guard_not_proven": 71, "selftest_failed": 72, "isolation_violated": 73,
                 "precondition": 74, "timeout": 75, "internal": 76}
SUITES = {"tests": ["tests"], "arkshop": ["plugin/arkshop_web/tests"],
          "all": ["tests", "plugin/arkshop_web/tests"],
          "project": []}  # "project": sem caminhos explicitos (testpaths do pytest.ini do --project-root); p/ projetos de teste
GUARD_FILES = ("ark_test_isolation/__init__.py", "ark_test_isolation/guard.py", "ark_test_isolation/plugin.py",
               "ark_test_isolation/_sitecustomize.py", "ark_test_isolation/selftest.py", "pytest.ini",
               "scripts/run_tests_isolated.py")
LIMITATIONS = [
    "Protecao contra acidente/configuracao inadequada; NAO e sandbox do sistema operacional.",
    "Codigo deliberadamente malicioso no processo de teste (ou codigo nativo) pode contornar a guarda de auditoria.",
    "Rede bloqueada por hook de auditoria Python, nao por firewall; extensoes C podem abrir sockets sem evento.",
    "Execucao via 'pytest' direto continua carregando o plugin (pytest.ini) mas NAO gera evidencia oficial.",
    "O handshake prova a configuracao observada pelo plugin; um conftest malicioso poderia forja-lo.",
]

# --------------------------------------------------------------------------- argumentos
# Recusados por desativarem/alterarem a protecao (nome -> motivo).
CRITICAL_LONG = {
    "--noconftest": "desativa conftest (segunda barreira)", "--confcutdir": "altera descoberta de conftest",
    "--rootdir": "o executor fixa o rootdir", "--override-ini": "sobrescreve configuracao (addopts)",
    "--config-file": "o executor fixa o arquivo de configuracao", "--basetemp": "o executor fixa o basetemp",
    "--import-mode": "altera importacao", "--pyargs": "resolve pacotes fora do alvo validado",
    "--ignore": "reduz o escopo da suite", "--ignore-glob": "reduz o escopo da suite",
    "--deselect": "reduz o escopo da suite", "--plugins": "carrega plugins arbitrarios",
    "--cache-clear": "nao permitido", "--lf": "usa cache (desativado)", "--ff": "usa cache (desativado)",
    "--nf": "usa cache (desativado)", "--sw": "usa cache (desativado)", "--last-failed": "usa cache",
    "--failed-first": "usa cache", "--new-first": "usa cache", "--stepwise": "usa cache",
    "--junitxml": "grava fora do ambiente autorizado", "--junit-xml": "grava fora do ambiente autorizado",
    "--resultlog": "grava fora do ambiente autorizado", "--debug": "grava fora do ambiente autorizado",
    "--pdb": "interativo", "--trace": "interativo", "--pastebin": "rede externa",
    "--co-plugins": "nao permitido", "--trace-config": "nao permitido (revela ambiente)",
}
SIMPLE_LONG = {"--exitfirst", "--collect-only", "--co", "--showlocals", "--no-header", "--disable-warnings",
               "--strict-markers", "--strict-config", "--verbose", "--quiet", "--no-summary", "--fixtures-per-test"}
VALUED_LONG = {"--tb": r"(auto|long|short|line|native|no)", "--maxfail": r"\d{1,6}",
               "--durations": r"\d{1,6}", "--durations-min": r"\d{1,3}(\.\d+)?",
               "--color": r"(yes|no|auto)", "--capture": r"(fd|sys|no|tee-sys)",
               "--show-capture": r"(no|stdout|stderr|log|all)"}
_SHORT_PLAIN = set("qvxsl")
_SHORT_CRITICAL = {"p": "desativa/carrega plugins", "c": "o executor fixa o arquivo de configuracao",
                   "o": "sobrescreve configuracao (addopts)"}
_SHORT_VALUED = set("kmrW")
_WSAFE = re.compile(r"^[\w:.*=\- ]{1,120}$")
_KSAFE = re.compile(r"^[\w \-()\[\].,:*=!+]{1,200}$")


def validate_pytest_args(args: list[str], project_root: Path) -> tuple[list[str], list[dict[str, str]], bool]:
    """Valida ``args`` contra a ALLOWLIST. Retorna ``(efetivos, recusados, reduz_escopo)``."""
    eff: list[str] = []
    refused: list[dict[str, str]] = []
    narrowed = False

    def refuse(tok: str, why: str) -> None:
        refused.append({"arg": tok, "reason": why})

    i = 0
    while i < len(args):
        t = args[i]
        i += 1
        if t == "--":
            refuse(t, "separador duplicado")
            continue
        if t.startswith("--"):
            name, eq, val = t.partition("=")
            if name in CRITICAL_LONG:
                refuse(t, CRITICAL_LONG[name])
            elif name in SIMPLE_LONG and not eq:
                eff.append(t)
            elif name in VALUED_LONG:
                if not eq:
                    val = args[i] if i < len(args) else ""
                    i += 1 if i < len(args) else 0
                if re.fullmatch(VALUED_LONG[name], val):
                    eff.append(f"{name}={val}")
                else:
                    refuse(t, f"valor invalido para {name}")
            else:
                refuse(t, "fora da allowlist")
            continue
        if t.startswith("-") and len(t) > 1:
            cluster, flags, pair, j, bad = t[1:], "", [], 0, False
            while j < len(cluster):
                ch = cluster[j]
                if ch in _SHORT_CRITICAL:
                    refuse(t, _SHORT_CRITICAL[ch])
                    bad = True
                    break
                if ch in _SHORT_PLAIN:
                    flags += ch
                    j += 1
                    continue
                if ch in _SHORT_VALUED:
                    rest = cluster[j + 1:]
                    if not rest:
                        rest = args[i] if i < len(args) else ""
                        i += 1 if i < len(args) else 0
                    ok = (re.fullmatch(r"[a-zA-Z]{1,12}", rest) if ch == "r"
                          else _WSAFE.match(rest) if ch == "W" else _KSAFE.match(rest))
                    if not ok or rest.startswith("-"):
                        refuse(t, f"valor invalido para -{ch}")
                        bad = True
                    else:
                        narrowed = narrowed or ch in "km"
                        pair = [f"-{ch}", rest]
                    break
                refuse(t, "fora da allowlist")
                bad = True
                break
            if not bad:
                if flags:
                    eff.append("-" + flags)
                eff.extend(pair)
            continue
        # posicional: caminho de teste (ou node id) confinado ao projeto
        path_part = t.split("::", 1)[0]
        try:
            cand = (project_root / path_part).resolve()
            inside = cand == project_root or project_root in cand.parents
        except (OSError, ValueError):
            inside = False
        if inside and cand.exists():
            eff.append(t)
            narrowed = True
        else:
            refuse(t, "caminho inexistente ou fora do projeto")
    return [a for a in eff if a], refused, narrowed


# --------------------------------------------------------------------------- git / hashes
def _git(root: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update({"GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0"})
    return subprocess.run(["git", *args], cwd=root, capture_output=True, check=False, env=env, timeout=120)


def git_provenance(root: Path) -> dict[str, Any]:
    """Commit, arvore e indicador de sujeira (somente leitura; nenhum objeto git e criado)."""
    out: dict[str, Any] = {"commit": None, "tree": None, "dirty": None, "dirty_digest": None,
                           "provenance_complete": False}
    try:
        head = _git(root, "rev-parse", "HEAD")
        tree = _git(root, "rev-parse", "HEAD^{tree}")
        if head.returncode != 0 or tree.returncode != 0:
            out["error"] = "git rev-parse falhou (nao e repositorio ou sem commits)"
            return out
        out["commit"], out["tree"] = head.stdout.decode().strip(), tree.stdout.decode().strip()
        st = _git(root, "status", "--porcelain=v1", "-z", "--untracked-files=normal")
        out["dirty"] = bool(st.stdout)
        h = hashlib.sha256()
        if out["dirty"]:
            h.update(_git(root, "diff", "HEAD", "--binary").stdout)
            for entry in sorted(e for e in st.stdout.decode("utf-8", "replace").split("\0") if e.startswith("??")):
                rel = entry[3:]
                h.update(rel.encode())
                f = root / rel
                try:
                    if f.is_file() and f.stat().st_size <= 5_000_000:
                        h.update(hashlib.sha256(f.read_bytes()).digest())
                except OSError:
                    pass
        out["dirty_digest"] = h.hexdigest() if out["dirty"] else None
        out["provenance_complete"] = True
    except (OSError, subprocess.SubprocessError) as exc:
        out["error"] = f"git indisponivel: {type(exc).__name__}"
    return out


def sha256_file(p: Path) -> str | None:
    """SHA-256 do arquivo ou None se ausente."""
    try:
        return hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()  # normaliza CRLF/LF
    except OSError:
        return None


def guard_hashes(root_exec: Path, project_root: Path) -> dict[str, str | None]:
    """Hash dos arquivos que compoem a guarda/executor (do executor) e do pytest.ini do projeto."""
    d = {rel: sha256_file(root_exec / rel) for rel in GUARD_FILES if rel != "pytest.ini"}
    d["pytest.ini"] = sha256_file(project_root / "pytest.ini")
    return d


# --------------------------------------------------------------------------- Job Object (Windows)
class ProcessJob:
    """Agrupa o filho e seus descendentes (Job Object com KILL_ON_JOB_CLOSE). Encerra SOMENTE o que iniciou."""

    def __init__(self) -> None:
        self.handle: Any = None
        self.ok = False
        if os.name == "nt":
            try:
                self._create()
            except Exception:  # noqa: BLE001 - sem job: usa fallback por arvore de processos
                self.handle, self.ok = None, False

    def _create(self) -> None:
        import ctypes
        from ctypes import wintypes

        class BASIC(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                        ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                        ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                        ("SchedulingClass", wintypes.DWORD)]

        class IOC(ctypes.Structure):
            _fields_ = [(n, ctypes.c_uint64) for n in ("a", "b", "c", "d", "e", "f")]

        class EXT(ctypes.Structure):
            _fields_ = [("Basic", BASIC), ("Io", IOC), ("ProcessMemoryLimit", ctypes.c_size_t),
                        ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                        ("PeakJobMemoryUsed", ctypes.c_size_t)]

        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateJobObjectW.restype = ctypes.c_void_p
        k.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        k.SetInformationJobObject.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        k.OpenProcess.restype = ctypes.c_void_p
        k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        k.CloseHandle.argtypes = [ctypes.c_void_p]
        job = k.CreateJobObjectW(None, None)
        if not job:
            raise OSError("CreateJobObjectW falhou")
        info = EXT()
        info.Basic.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not k.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)):
            k.CloseHandle(job)
            raise OSError("SetInformationJobObject falhou")
        self._k, self._wintypes, self._ctypes, self._EXT = k, wintypes, ctypes, EXT
        self.handle = job

    def assign(self, pid: int) -> None:
        """Associa o processo filho (iniciado por este executor) ao job."""
        if self.handle is None:
            return
        k = self._k
        ph = k.OpenProcess(0x0100 | 0x0001, False, pid)  # PROCESS_SET_QUOTA | PROCESS_TERMINATE
        if ph and k.AssignProcessToJobObject(self.handle, ph):
            self.ok = True
        if ph:
            k.CloseHandle(ph)

    def active_processes(self) -> int | None:
        """Processos ainda vivos no job (None se desconhecido)."""
        if not self.ok:
            return None
        import ctypes
        from ctypes import wintypes

        class ACC(ctypes.Structure):
            _fields_ = [("a", ctypes.c_int64), ("b", ctypes.c_int64), ("c", ctypes.c_int64), ("d", ctypes.c_int64),
                        ("faults", wintypes.DWORD), ("total", wintypes.DWORD), ("active", wintypes.DWORD),
                        ("terminated", wintypes.DWORD)]

        self._k.QueryInformationJobObject.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p,
                                                      wintypes.DWORD, ctypes.c_void_p]
        acc = ACC()
        if not self._k.QueryInformationJobObject(self.handle, 1, ctypes.byref(acc), ctypes.sizeof(acc), None):
            return None
        return int(acc.active)

    def close(self) -> None:
        """Fecha o job: o Windows encerra todos os processos remanescentes dele."""
        if self.handle is not None:
            self._k.CloseHandle(self.handle)
            self.handle, self.ok = None, False


def _kill_tree_fallback(proc: subprocess.Popen[bytes]) -> None:
    """Sem job: encerra o filho e seus descendentes (somente por PID; psutil se disponivel)."""
    try:
        import psutil

        parent = psutil.Process(proc.pid)
        for ch in parent.children(recursive=True):
            try:
                ch.kill()
            except psutil.Error:
                pass
    except Exception:  # noqa: BLE001 - psutil ausente/processo ja encerrado
        pass
    try:
        proc.kill()
    except OSError:
        pass


# --------------------------------------------------------------------------- nucleo
def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _canon_sha(d: dict[str, Any]) -> str:
    blob = json.dumps({k: v for k, v in d.items() if k != "evidence_sha256"}, sort_keys=True,
                      ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _read_json(p: Path) -> dict[str, Any] | None:
    try:
        v = json.loads(p.read_text(encoding="utf-8"))
        return v if isinstance(v, dict) else None
    except (OSError, ValueError):
        return None


def _norm(p: str) -> str:
    return os.path.normcase(os.path.realpath(p))


def verify_handshake(start: dict[str, Any] | None, *, nonce: str, sandbox: Path, ini: Path, root: Path,
                     exec_repo: Path, child_pid: int) -> list[str]:
    """Lista de motivos pelos quais o handshake NAO prova a guarda ativa (vazia = comprovada)."""
    if start is None:
        return ["handshake de inicio ausente (plugin nao confirmou a guarda)"]
    why: list[str] = []
    if start.get("nonce") != nonce:
        why.append("nonce divergente")
    if start.get("pid") != child_pid and start.get("ppid") != child_pid:
        why.append("pid do handshake nao pertence ao filho iniciado")
    for key, label in (("guard_installed", "guarda nao instalada"), ("selftest_blocked", "autoteste do plugin falhou"),
                       ("guard_from_startup", "guarda nao nasceu com o interpretador"),
                       ("plugin_registered", "plugin nao registrado")):
        if start.get(key) is not True:
            why.append(label)
    if start.get("guard_tampered"):
        why.append("guarda adulterada")
    if start.get("noconftest") or start.get("override_ini") or start.get("addopts_env"):
        why.append("configuracao que desativa a protecao presente")
    if _norm(str(start.get("sandbox", ""))) != _norm(str(sandbox)):
        why.append("sandbox divergente")
    if _norm(str(start.get("inifile", ""))) != _norm(str(ini)):
        why.append("pytest.ini divergente")
    if _norm(str(start.get("rootdir", ""))) != _norm(str(root)):
        why.append("rootdir divergente")
    for key, rel in (("plugin_sha256", "ark_test_isolation/plugin.py"), ("guard_sha256", "ark_test_isolation/guard.py")):
        if start.get(key) != sha256_file(exec_repo / rel):
            why.append(f"hash de {rel} diverge do esperado")
    return why


def _fail(ev: dict[str, Any], code_name: str, reason: str | list[str], *, invalid: bool = True) -> int:
    ev["exit_code"] = EXIT_CODE_MAP[code_name]
    ev["exit_reason"] = code_name
    ev.setdefault("invalid_reasons", [])
    ev["invalid_reasons"].extend([reason] if isinstance(reason, str) else reason)
    if invalid:
        ev["isolation_valid"] = False
    return int(ev["exit_code"])


def run(argv: list[str]) -> tuple[int, dict[str, Any]]:
    """Executa o fluxo completo e devolve ``(codigo_de_saida, evidencia)``."""
    own, _, pyargs = (argv[: argv.index("--")], "--", argv[argv.index("--") + 1:]) if "--" in argv else (argv, "", [])
    ap = argparse.ArgumentParser(prog="run_tests_isolated.py", add_help=True, allow_abbrev=False,
                                 description="Executor oficial e isolado dos testes ARKLAND (fail-closed).")
    ap.add_argument("--suite", choices=sorted(SUITES), default="all")
    ap.add_argument("--evidence-out", default=None)
    ap.add_argument("--self-test", action="store_true", help="roda apenas os autotestes da protecao")
    ap.add_argument("--timeout", type=int, default=7200)
    ap.add_argument("--project-root", default=str(REPO), help="raiz do projeto avaliado (padrao: este repositorio)")
    ap.add_argument("--keep-run-dir", action="store_true", help="depuracao: nao apaga a pasta temporaria")
    started = _now()
    t0 = time.monotonic()
    ev: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION, "tool": TOOL, "started": started, "finished": None,
        "isolation_valid": False, "exit_code": EXIT_INTERNAL, "pytest_exit_code": None, "invalid_reasons": [],
        "args_user": list(argv), "args_effective": None, "args_refused": [], "env_refused": [],
        "selection_narrowed": None, "suite": None, "nested": False, "limitations": LIMITATIONS,
        "exit_code_map": EXIT_CODE_MAP,
    }
    try:
        try:
            ns = ap.parse_args(own)
        except SystemExit as exc:
            if exc.code in (0, None):
                return 0, {}
            ev["finished"] = _now()
            return _fail(ev, "refused", "argumentos do executor invalidos"), ev
        project_root = Path(ns.project_root).resolve()
        ev["suite"] = "self-test" if ns.self_test else ns.suite
        ev["project_root_name"] = project_root.name
        ev["tool_sha256"] = sha256_file(Path(__file__).resolve())
        ev.update({k: v for k, v in git_provenance(project_root).items()})
        ev["guard_files_sha256"] = guard_hashes(REPO, project_root)

        from ark_test_isolation import plugin as isoplugin
        from ark_test_isolation import selftest as iso_selftest

        # 1. recusa de ambiente/parametros (fail-closed ANTES de criar qualquer coisa)
        ev["env_refused"] = iso_selftest.refused_env_present()
        eff, refused, narrowed = validate_pytest_args(pyargs, project_root)
        ev["args_refused"], ev["selection_narrowed"] = refused, narrowed
        if ev["env_refused"] or refused:
            return _fail(ev, "refused", [f"env recusada: {n}" for n in ev["env_refused"]]
                         + [f"arg recusado: {r['arg']} ({r['reason']})" for r in refused]), ev
        if ns.self_test and pyargs:
            return _fail(ev, "refused", "--self-test nao aceita argumentos pytest"), ev

        # 2. pre-condicoes
        ini = project_root / "pytest.ini"
        problems: list[str] = []
        if sys.version_info < (3, 10):
            problems.append("python < 3.10")
        if importlib.util.find_spec("pytest") is None:
            problems.append("pytest nao instalado")
        ini_text = ini.read_text(encoding="utf-8", errors="replace") if ini.is_file() else ""
        if not ini.is_file():
            problems.append("pytest.ini ausente")
        elif not re.search(r"^\s*addopts\s*=.*-p\s*ark_test_isolation\.plugin", ini_text, re.M) or re.search(
                r"no:\s*ark_test_isolation", ini_text):
            problems.append("pytest.ini nao carrega ark_test_isolation.plugin (guarda ausente/desativada)")
        for rel in GUARD_FILES[:5]:
            if not (REPO / rel).is_file():
                problems.append(f"arquivo da guarda ausente: {rel}")
        suite_paths = [] if ns.self_test else [p for p in SUITES[ns.suite]]
        # caminhos posicionais do usuario substituem a suite (e marcam reducao de escopo)
        user_paths = _positional(eff)
        if user_paths:
            suite_paths = []
        for sp in suite_paths:
            if not (project_root / sp).exists():
                problems.append(f"suite inexistente no projeto: {sp}")
        if problems:
            return _fail(ev, "precondition", problems), ev
        ev["nested"] = iso_selftest.outer_site_dir() is not None

        runroot = Path(tempfile.mkdtemp(prefix="ark_isorun_")).resolve()
        job = ProcessJob()
        try:
            return _execute(ev, ns, project_root, eff, suite_paths, runroot, job, isoplugin, iso_selftest, t0), ev
        finally:
            job.close()
            if not ns.keep_run_dir:
                shutil.rmtree(runroot, ignore_errors=True)
    except KeyboardInterrupt:
        return _fail(ev, "internal", "interrompido pelo operador (evidencia invalidada)"), ev
    except Exception as exc:  # noqa: BLE001 - fail-closed: qualquer erro interno invalida a execucao
        return _fail(ev, "internal", f"erro interno {type(exc).__name__}: {str(exc)[:160]}"), ev
    finally:
        ev["finished"] = _now()
        ev["duration_s"] = round(time.monotonic() - t0, 2)


def _positional(eff: list[str]) -> list[str]:
    out, skip = [], False
    for a in eff:
        if skip:
            skip = False
            continue
        if a in ("-k", "-m", "-r", "-W"):
            skip = True
            continue
        if not a.startswith("-"):
            out.append(a)
    return out


def _forbidden_summary(sandbox: Path) -> dict[str, Any]:
    """Raizes reais proibidas em uso (somente caminhos-padrao, sem conteudo); perfil do usuario mascarado."""
    cfg = _read_json(sandbox / "_site" / "guard_cfg.json") or {}
    roots = [str(r) for r in cfg.get("forbidden_read", [])]
    prof = os.path.expanduser("~")
    shown = sorted({r.replace(prof, "<PROFILE>") if prof and r.lower().startswith(prof.lower()) else r
                    for r in roots})
    return {"count": len(roots), "sha256": hashlib.sha256("\n".join(sorted(roots)).encode("utf-8")).hexdigest(),
            "roots": shown}


def _execute(ev: dict[str, Any], ns: argparse.Namespace, project_root: Path, eff: list[str],
             suite_paths: list[str], runroot: Path, job: ProcessJob, isoplugin: Any, iso_selftest: Any,
             t0: float) -> int:
    py = sys.executable
    ev["python"] = {"version": sys.version.split()[0], "implementation": platform.python_implementation(),
                    "platform": platform.platform(terse=True), "executable_name": Path(py).name}
    try:
        import pytest as _pytest

        ev["pytest_version"] = _pytest.__version__
    except ImportError:
        ev["pytest_version"] = None
    ev["env_dropped_count"] = len([k for k in os.environ if k.upper() not in
                                   {n.upper() for n in iso_selftest._BASE_KEEP}])

    # 3. autotestes da protecao (sentinelas) ANTES dos testes do usuario
    st = iso_selftest.run_protection_selftest(runroot / "selftest", REPO, py)
    ev["selftest"] = st
    if not st.get("passed"):
        return _fail(ev, "selftest_failed", f"autotestes da protecao falharam: {st.get('detail', '')}")
    if ns.self_test:
        ev["isolation_valid"], ev["exit_code"], ev["exit_reason"] = True, EXIT_OK, "ok"
        return EXIT_OK

    # 4. sandbox exclusivo + ambiente do filho
    sb, sbenv = isoplugin.prepare_sandbox(runroot, project_root)
    ev["forbidden_read_roots"] = _forbidden_summary(sb)
    nonce = hashlib.sha256(os.urandom(32)).hexdigest()
    hs_dir = sb / "_exec"
    hs_dir.mkdir()
    hs = hs_dir / "handshake.json"
    ini = project_root / "pytest.ini"
    env = iso_selftest.build_child_env(sbenv, sb / "_site", REPO, extra={
        isoplugin.ENV_EXEC_NONCE: nonce, isoplugin.ENV_EXEC_HANDSHAKE: str(hs),
        isoplugin.ENV_EXEC_INI: str(ini), isoplugin.ENV_EXEC_ROOT: str(project_root)})
    basetemp = sb / "bt"
    junit = hs_dir / "junit.xml"
    cmd = [py, "-m", "pytest", "-c", str(ini), "--rootdir", str(project_root), "-p", "ark_test_isolation.plugin",
           "-p", "no:cacheprovider", f"--basetemp={basetemp}", f"--junitxml={junit}", *eff, *suite_paths]
    ev["args_effective"] = [str(a).replace(str(runroot), "<RUNROOT>").replace(str(project_root), "<PROJECT>")
                            for a in cmd[1:]]
    before = ev["guard_files_sha256"]

    # 5. execucao controlada (apenas o que este executor iniciou, por Job Object/PID)
    proc = subprocess.Popen(cmd, cwd=str(project_root), env=env)  # noqa: S603 - argv montado pelo executor
    job.assign(proc.pid)
    ev["job_object"] = job.ok
    timed_out = False
    try:
        rc = proc.wait(timeout=ns.timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        job.close()
        _kill_tree_fallback(proc)
        rc = proc.wait()
    ev["pytest_exit_code"] = rc
    active = job.active_processes()
    ev["orphans_terminated"] = active
    if active:
        job.close()  # encerra remanescentes do PROPRIO job
    elif not job.ok:
        _kill_tree_fallback(proc)

    # 6. verificacao do handshake e da integridade da guarda
    start = _read_json(Path(str(hs) + ".start"))
    end = _read_json(Path(str(hs) + ".end"))
    ev["handshake_start"] = start
    ev["handshake_end"] = end
    if timed_out:
        return _fail(ev, "timeout", f"tempo esgotado ({ns.timeout}s); processos do executor encerrados")
    why = verify_handshake(start, nonce=nonce, sandbox=sb, ini=ini, root=project_root, exec_repo=REPO,
                           child_pid=proc.pid)
    if why:
        return _fail(ev, "guard_not_proven", why)
    after = guard_hashes(REPO, project_root)
    if after != before:
        return _fail(ev, "isolation_violated", "arquivos da guarda/executor/pytest.ini mudaram durante a execucao")
    if end is None:
        return _fail(ev, "isolation_violated", "registro final do plugin ausente (sessao encerrada abruptamente)")
    bad: list[str] = []
    if end.get("violations"):
        bad.append(f"{end['violations']} violacao(oes) do isolamento registrada(s)")
    if end.get("guard_tampered") or not end.get("guard_installed") or not end.get("guard_blocks_at_end"):
        bad.append("guarda adulterada/desligada ou nao bloqueou no final")
    if bad:
        return _fail(ev, "isolation_violated", bad)
    counts = _junit_counts(junit)
    if counts is None:
        return _fail(ev, "isolation_violated", "relatorio junit do pytest ausente ou ilegivel (contagens nao comprovadas)")
    ev.update(counts)
    ev["isolated"] = True
    ev["isolation_valid"] = True
    ev["exit_code"] = int(rc)
    ev["exit_reason"] = "pytest" if rc else "ok"
    return int(rc)


_JUNIT_BYTES: dict[str, bytes] = {}


def _junit_counts(junit: Path) -> dict[str, Any] | None:
    """Contagens a partir do junitxml gerado pelo proprio executor (sem interpretar texto de terminal)."""
    import xml.etree.ElementTree as ET  # noqa: S405 - arquivo gerado localmente pelo pytest do executor

    try:
        raw = junit.read_bytes()
        root = ET.fromstring(raw)  # noqa: S314
    except (OSError, ET.ParseError):
        return None
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    if not suites:
        return None
    tests = sum(int(s.get("tests", 0)) for s in suites)
    failed = sum(int(s.get("failures", 0)) for s in suites)
    errors = sum(int(s.get("errors", 0)) for s in suites)
    skipped = sum(int(s.get("skipped", 0)) for s in suites)
    _JUNIT_BYTES["junit"] = raw
    return {"passed": tests - failed - errors - skipped, "failed": failed, "errors": errors, "skipped": skipped,
            "tests_total": tests, "junit_sha256": hashlib.sha256(raw).hexdigest()}


def write_evidence(ev: dict[str, Any], out: Path) -> None:
    """Grava a evidencia (JSON UTF-8, atomica) com o digest canonico do proprio conteudo."""
    ev["evidence_sha256"] = _canon_sha(ev)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".tmp")
    tmp.write_text(json.dumps(ev, indent=2, sort_keys=True, ensure_ascii=True), encoding="utf-8")
    os.replace(tmp, out)


def main(argv: list[str] | None = None) -> int:
    """Ponto de entrada."""
    argv = list(sys.argv[1:] if argv is None else argv)
    code, ev = run(argv)
    if not ev:  # --help
        return code
    own = argv[: argv.index("--")] if "--" in argv else argv
    out = None
    for i, a in enumerate(own):
        if a == "--evidence-out" and i + 1 < len(own):
            out = Path(own[i + 1])
        elif a.startswith("--evidence-out="):
            out = Path(a.split("=", 1)[1])
    if out is None:
        stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S")
        out = REPO / "artifacts" / "isolated_runs" / f"run_{stamp}_{os.getpid()}.json"
    out = out.resolve()
    junit_raw = _JUNIT_BYTES.get("junit")
    if junit_raw is not None and ev.get("isolation_valid"):
        ev["log"] = f"{out.stem}.junit.xml"
        ev["log_sha256"] = hashlib.sha256(junit_raw).hexdigest()
    try:
        if junit_raw is not None and ev.get("isolation_valid"):
            out.parent.mkdir(parents=True, exist_ok=True)
            (out.parent / str(ev["log"])).write_bytes(junit_raw)
        write_evidence(ev, out)
    except OSError as exc:
        sys.stderr.write(f"ARKLAND-EXECUTOR: nao foi possivel gravar a evidencia ({type(exc).__name__}); falha.\n")
        return EXIT_INTERNAL
    state = "VALIDA" if ev.get("isolation_valid") else "INVALIDA"
    sys.stderr.write(f"ARKLAND-EXECUTOR: isolation_valid={ev.get('isolation_valid')} exit={ev.get('exit_code')} "
                     f"evidencia {state}: {out}\n")
    for r in ev.get("invalid_reasons", []):
        sys.stderr.write(f"ARKLAND-EXECUTOR: motivo: {r}\n")
    return int(ev["exit_code"])


if __name__ == "__main__":
    sys.exit(main())
