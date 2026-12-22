"""
Gerenciador de processos de servidores ARK: Survival Evolved.
Controla start/stop/restart, monitoramento e logs de cada instância.
"""
from __future__ import annotations

import os
import json
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime, date
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

try:
    import psutil as _psutil  # type: ignore[import-untyped]
    _PSUTIL_OK = True
except ImportError:
    _psutil = None  # type: ignore[assignment]
    _PSUTIL_OK = False

from .server_config import (
    ServerConfig,
    SERVER_STATUS_STOPPED,
    SERVER_STATUS_STARTING,
    SERVER_STATUS_RUNNING,
    SERVER_STATUS_STOPPING,
    SERVER_STATUS_CRASHED,
)
from .battlemetrics_client import BattleMetricsPoller, BattleMetricsData
from .mod_manager import ModManager
from .monitoring.unified_health_monitor import HealthSnapshot, UnifiedHealthMonitor


# ── Circuit Breaker ────────────────────────────────────────────────────────────
class RecoveryCircuitBreaker:
    """Proteção persistente contra ciclos de reinicialização."""
    
    def __init__(self, max_restarts: int = 3, window_seconds: int = 3600, cooldown_seconds: int = 900):
        self.max_restarts = max_restarts
        self.window_seconds = window_seconds
        self.cooldown_seconds = cooldown_seconds
        self._restarts: List[Tuple[float, str, str]] = []  # (timestamp, server_id, reason)
        self._lock = threading.Lock()
    
    def can_restart(self, server_id: str) -> Tuple[bool, str]:
        now = time.time()
        with self._lock:
            # Limpa histórico antigo
            self._restarts = [r for r in self._restarts if now - r[0] < self.window_seconds]
            
            server_restarts = [r for r in self._restarts if r[1] == server_id]
            if len(server_restarts) >= self.max_restarts:
                last = max(r[0] for r in server_restarts)
                if now - last < self.cooldown_seconds:
                    remaining = int(self.cooldown_seconds - (now - last))
                    return False, f"Circuit breaker: {len(server_restarts)} restarts in {self.window_seconds//60}min. Cooldown {remaining}s remaining."
        
        return True, "OK"
    
    def record(self, server_id: str, reason: str):
        with self._lock:
            self._restarts.append((time.time(), server_id, reason))
    
    def get_state(self, server_id: str) -> dict:
        with self._lock:
            now = time.time()
            recent = [r for r in self._restarts if r[1] == server_id and now - r[0] < self.window_seconds]
            return {
                "recent_restarts": len(recent),
                "max_allowed": self.max_restarts,
                "window_seconds": self.window_seconds,
                "cooldown_seconds": self.cooldown_seconds,
                "blocked": len(recent) >= self.max_restarts,
            }

# ── Audit Logger ───────────────────────────────────────────────────────────────
class RecoveryAuditLogger:
    """Registro de auditoria obrigatório antes de ações destrutivas."""
    
    def __init__(self, audit_dir: Path):
        self.audit_dir = audit_dir  # criada no primeiro uso, não na construção
    
    def log_pre_action(self, server_id: str, action: str, server_name: str, 
                       pid: Optional[int], process_start: Optional[float],
                       state: str, health: str, routine: str, reason: str,
                       indicators: dict, config_snapshot: dict,
                       evidence: dict) -> Path:
        """Registra auditoria ANTES da ação destrutiva."""
        self.audit_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        path = self.audit_dir / f"{stamp}-{server_id}-{action}.json"
        
        record = {
            "timestamp": datetime.now().isoformat(),
            "action": action,
            "server_id": server_id,
            "server_name": server_name,
            "pid": pid,
            "process_start": process_start.isoformat() if process_start else None,
            "process_uptime_seconds": time.time() - process_start if process_start else None,
            "state": state,
            "health": health,
            "routine": routine,
            "reason": reason,
            "indicators": indicators,
            "config": config_snapshot,
            "evidence": evidence,
        }
        
        path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        return path
    
    def log_post_action(self, audit_path: Path, result: dict):
        """Registra resultado APÓS a ação."""
        if not audit_path.exists():
            return
        try:
            record = json.loads(audit_path.read_text(encoding="utf-8"))
            record["post_action"] = result
            audit_path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass


# ── Wrapper psutil ────────────────────────────────────────────────────────────
class _PsutilProcessWrapper:
    """Simula a interface subprocess.Popen usando psutil.Process.

    Usado quando o servidor é lançado indiretamente via cmd.exe start
    (RunServer.cmd), pois nesse caso não temos o handle Popen direto
    do ShooterGameServer.exe — apenas do cmd.exe, que sai imediatamente.
    """

    def __init__(self, proc: Any) -> None:  # proc: psutil.Process
        self._proc = proc
        self.pid: int = proc.pid
        self.returncode: Optional[int] = None

    def poll(self) -> Optional[int]:
        try:
            if not self._proc.is_running() or self._proc.status() == "zombie":
                if self.returncode is None:
                    self.returncode = -1
                return self.returncode
        except Exception:
            if self.returncode is None:
                self.returncode = -1
            return self.returncode
        return None

    def wait(self, timeout: Optional[float] = None) -> int:
        try:
            rc = self._proc.wait(timeout=timeout)
            self.returncode = rc if rc is not None else -1
        except Exception:
            self.returncode = -1
        return self.returncode  # type: ignore[return-value]

    def terminate(self) -> None:
        try:
            self._proc.terminate()
        except Exception:
            pass

    def kill(self) -> None:
        try:
            self._proc.kill()
        except Exception:
            pass


def _a2s_probe_host(cfg: "ServerConfig") -> str:
    """Host da sonda A2S local: o endereço MultiHome, quando configurado."""
    host = (getattr(cfg, "server_ip", "") or "").strip()
    return host if host and host not in {"0.0.0.0", "::"} else "127.0.0.1"


def _find_server_process(
    install_dir: str,
    after: datetime,
    timeout: float = 20.0,
) -> Any:  # returns psutil.Process or None
    """Busca ShooterGameServer.exe criado após `after` com caminho dentro de
    `install_dir`.  Sonda o process_iter por até `timeout` segundos.
    Retorna None se não encontrado ou se psutil não estiver disponível.
    """
    if not _PSUTIL_OK or _psutil is None:
        return None

    install_norm = install_dir.replace("\\", "/").lower()
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            for p in _psutil.process_iter(["pid", "name", "exe", "create_time"]):
                try:
                    name = p.info.get("name") or ""
                    if "shootergameserver" not in name.lower():
                        continue
                    exe = (p.info.get("exe") or "").replace("\\", "/").lower()
                    if install_norm not in exe:
                        continue
                    ct = p.info.get("create_time") or 0.0
                    # Aceita processos criados até 5s antes do lançamento
                    # (margem de clock) e até timeout depois
                    if ct >= after.timestamp() - 5:
                        return p
                except Exception:
                    pass
        except Exception:
            pass
        time.sleep(0.5)
    return None


# ─────────────────────────────────────────────────────────────────────────────


def _build_server_env() -> dict:
    """Ambiente limpo para o processo do servidor ARK.

    Remove variáveis injetadas pelo PyInstaller/ARKLAND que não devem ser
    herdadas pelo servidor:
      - PATH: remove _MEIPASS para não carregar DLLs do Python
      - TCL_LIBRARY / TK_LIBRARY: apontam para _MEIPASS (Tcl/Tk do Python)
      - _PYI_*: marcadores internos do PyInstaller
      - __COMPAT_LAYER: shim de compatibilidade do Windows aplicado ao ARKLAND
        (DetectorsAppHealth); se herdado pelo servidor, os shims interceptam
        chamadas de sistema e podem interferir no SEH do ArkApi, convertendo
        exceções recuperáveis em crashes fatais no CheckOnTimerCallbacks.
      - CHROME_CRASHPAD_PIPE_NAME: pipe do Chrome herdado do processo pai
    """
    env = os.environ.copy()

    # Remove _MEIPASS do PATH
    if hasattr(sys, '_MEIPASS'):
        meipass = sys._MEIPASS.rstrip(os.sep)
        parts = [p for p in env.get('PATH', '').split(os.pathsep)
                 if p.rstrip(os.sep) != meipass]
        env['PATH'] = os.pathsep.join(parts)

    # Remove variáveis exclusivas do ambiente PyInstaller / ARKLAND
    _vars_to_remove = (
        'TCL_LIBRARY',
        'TK_LIBRARY',
        '_PYI_APPLICATION_HOME_DIR',
        '_PYI_ARCHIVE_FILE',
        '_PYI_PARENT_PROCESS_LEVEL',
        '__COMPAT_LAYER',
        'CHROME_CRASHPAD_PIPE_NAME',
    )
    for _v in _vars_to_remove:
        env.pop(_v, None)

    return env


# Linhas de log do ARK SE que indicam que o servidor terminou de inicializar
# NOTA: Estes marcadores aparecem no ShooterGame.log, não no console do ArkAPI.
# O ArkAPI carrega plugins em ~60s mas o mundo leva 10-15 min para carregar.
_ARK_READY_MARKERS = (
    "has successfully started!",
)
# Marcadores que indicam INÍCIO do carregamento (não pronto ainda — apenas log)
_ARK_LOADING_MARKERS = (
    "[API][info] Loaded all plugins",  # ArkAPI: plugins carregados, mundo ainda não
    "Initialized hooks",               # ArkAPI: hooks inicializados
    "API was successfully loaded",     # ArkAPI: API pronta
    "BeginPlay",
    "Networking initialized",
    "Game Engine Initialized",
    "Set New", "Set Summer", "Set Fear", "Set Winter",
    "Set Turkey", "Set Easter", "Set Love", "Set Anniversary",
)
# Linha que indica registro bem-sucedido no Steam (acessível WAN)
_ARK_STEAM_MARKERS = (
    "OnCreateLobbyComplete",
    "Steam lobby created",
    "OnlineLobbyID",
    "bLANMatch=false",
    "STEAM: Search result",
)

# DLLs/módulos do engine que NÃO são candidatos a "culpado" em crash
_ENGINE_DLL_PREFIXES = (
    "shootergameserver",
    "kernel32",
    "ntdll",
    "msvcrt",
    "vcruntime",
    "d3d",
    "opengl32",
    "dxgi",
    "ue4",
    "steamapi",
    "steamclient",
    "tier0",
    "vstdlib",
    "version",      # ArkApi principal (version.dll)
)


def _identify_crash_culprit(crash_text: str) -> str:
    """Retorna o primeiro DLL não-engine encontrado no call stack do crash."""
    import re
    for line in crash_text.splitlines():
        m = re.search(r'([\w\-]+\.dll)', line, re.IGNORECASE)
        if m:
            dll = m.group(1).lower()
            if not any(dll.startswith(p) for p in _ENGINE_DLL_PREFIXES):
                return m.group(1)
    return ""


# ── Tabela de diagnósticos conhecidos ─────────────────────────────────────────
# (padrão_no_erro, dll_culpada, diagnóstico_legível)
_CRASH_INTERPRETATIONS: List[tuple] = [
    ("access violation",  "",               "Acesso ilegal à memória (ponteiro nulo ou corrompido). "
                                             "Causa mais comum: plugin incompatível com a versão atual do ArkApi."),
    ("out of memory",     "",               "Servidor ficou sem memória RAM. "
                                             "Reduza o número de mods, players ou objetos no mundo."),
    ("stack overflow",    "",               "Estouro de pilha (recursão infinita). "
                                             "Algum plugin está em loop de chamada."),
    ("assertion failed",  "",               "Falha de asserção interna do engine. "
                                             "Pode indicar dados de jogo corrompidos ou versão incompatível."),
    ("divide by zero",    "",               "Divisão por zero. Bug em plugin ou lógica interna do servidor."),
    ("",  "libmariadb.dll",                 "Falha na biblioteca MariaDB. "
                                             "Verifique conectividade com o banco de dados e compatibilidade da DLL."),
    ("",  "libmysql.dll",                   "Falha na biblioteca MySQL. "
                                             "Verifique conectividade com o banco de dados."),
    ("",  "customshop.dll",                 "O plugin CustomShop causou o crash. "
                                             "Verifique o config.json e se a versão é compatível com o ArkApi."),
    ("",  "permissions.dll",                "O plugin ASE Permissions causou o crash. "
                                             "Atualize para a versão mais recente."),
    ("",  "arkshop.dll",                    "O plugin ArkShop causou o crash."),
    ("",  "steam_api.dll",                  "Falha no módulo Steam. "
                                             "Verifique a conexão com os servidores Steam."),
]


def _interpret_crash(error_msg: str, culprit: str) -> str:
    """Retorna um diagnóstico legível baseado na mensagem de erro e DLL culpada."""
    em = error_msg.lower()
    cp = culprit.lower()
    for err_pat, dll_pat, diagnosis in _CRASH_INTERPRETATIONS:
        err_match = (not err_pat) or (err_pat in em)
        dll_match = (not dll_pat) or (dll_pat == cp) or (dll_pat in cp)
        if err_match and dll_match:
            return diagnosis
    if culprit and not any(culprit.lower().startswith(p) for p in _ENGINE_DLL_PREFIXES):
        return (f"Plugin externo suspeito: {culprit}. "
                "Tente desativar temporariamente para confirmar.")
    return "Causa não identificada. Consulte o call stack e o ShooterGame.log para mais detalhes."


def _parse_crash_from_logs_dir(install_dir: str, saved_root: "Path | None" = None) -> List[dict]:
    """Detecta crashes pelos arquivos .crashstack e Dump*.dmp em Saved/Logs/.

    O ARK ASE padrão salva os crash reports diretamente na pasta de logs,
    não em Saved/Crashes/ como o UE4 puro faria.
    """
    if saved_root is None:
        saved_root = Path(install_dir) / "ShooterGame" / "Saved"
    logs_dir = saved_root / "Logs"
    if not logs_dir.exists():
        return []

    records: list[dict] = []
    try:
        crashstack_files = sorted(
            logs_dir.glob("*.crashstack"),
            key=lambda f: f.stat().st_mtime,
            reverse=True,
        )
        if not crashstack_files:
            return []

        # Pré-carrega Dump*.dmp para associação por proximidade de tempo
        dump_files = [(f, f.stat().st_mtime) for f in logs_dir.glob("Dump*.dmp")]

        for cs_file in crashstack_files:
            cs_mtime = cs_file.stat().st_mtime
            ts = datetime.fromtimestamp(cs_mtime)

            # Encontra o Dump*.dmp mais próximo (janela de 15 min)
            nearest_dump_path = ""
            nearest_dump_kb   = 0
            if dump_files:
                best = min(dump_files, key=lambda x: abs(x[1] - cs_mtime))
                if abs(best[1] - cs_mtime) < 900:
                    nearest_dump_path = str(best[0])
                    try:
                        nearest_dump_kb = best[0].stat().st_size // 1024
                    except Exception:
                        pass

            try:
                content = cs_file.read_text(encoding="utf-8", errors="replace")
            except Exception:
                content = ""

            lines = [ln.strip() for ln in content.splitlines() if ln.strip()]
            error_msg = lines[0] if lines else "Fatal error! (ver call stack)"
            culprit   = _identify_crash_culprit(content)

            records.append({
                "folder":        cs_file.stem,
                "path":          str(cs_file),
                "timestamp":     ts,
                "error_message": error_msg,
                "call_stack":    lines[:25],
                "culprit":       culprit,
                "has_dump":      bool(nearest_dump_path),
                "dump_size_kb":  nearest_dump_kb,
                "dump_path":     nearest_dump_path,
                "diagnosis":     _interpret_crash(error_msg, culprit),
                "log_lines":     lines[:25],
                "source":        "crashstack",
            })
    except Exception:
        pass

    return records


def _parse_crash_folder(crash_dir: Path) -> dict:
    """Extrai informações estruturadas de uma pasta de crash do ARK."""
    import re as _re
    result: dict = {
        "folder":       crash_dir.name,
        "path":         str(crash_dir),
        "timestamp":    datetime.fromtimestamp(crash_dir.stat().st_mtime),
        "error_message": "",
        "call_stack":   [],
        "culprit":      "",
        "has_dump":     False,
        "dump_size_kb": 0,
        "dump_path":    "",
        "diagnosis":    "",
        "log_lines":    [],
    }

    # CrashContext.runtime-xml
    ctx_file = crash_dir / "CrashContext.runtime-xml"
    if ctx_file.exists():
        try:
            ctx = ctx_file.read_text(encoding="utf-8", errors="replace")
            m_err = _re.search(r'<ErrorMessage>(.*?)</ErrorMessage>', ctx,
                               _re.DOTALL | _re.IGNORECASE)
            if m_err:
                result["error_message"] = m_err.group(1).strip()[:500]
            m_stack = _re.search(r'<CallStack>(.*?)</CallStack>', ctx,
                                 _re.DOTALL | _re.IGNORECASE)
            if m_stack:
                lines = [ln.strip() for ln in m_stack.group(1).splitlines() if ln.strip()]
                result["call_stack"] = lines[:20]
                result["culprit"] = _identify_crash_culprit("\n".join(lines))
        except Exception:
            pass

    # .dmp files
    try:
        dmp_files = sorted(crash_dir.glob("*.dmp"),
                           key=lambda f: f.stat().st_size, reverse=True)
        if dmp_files:
            result["has_dump"]     = True
            result["dump_size_kb"] = dmp_files[0].stat().st_size // 1024
            result["dump_path"]    = str(dmp_files[0])
    except Exception:
        pass

    # Log tail (Fatal error! section)
    log_file = crash_dir / "ShooterGame.log"
    if not log_file.exists():
        log_file = crash_dir.parent.parent / "Logs" / "ShooterGame.log"
    if log_file.exists():
        try:
            file_size = log_file.stat().st_size
            offset = max(0, file_size - 20480)
            with open(log_file, "rb") as fh:
                fh.seek(offset)
                tail = fh.read().decode("utf-8", errors="replace")
            fatal_idx = tail.rfind("Fatal error!")
            if fatal_idx != -1:
                crash_section = tail[fatal_idx:]
                lines = [ln.strip() for ln in crash_section.splitlines() if ln.strip()]
                result["log_lines"] = lines[:20]
                if not result["culprit"]:
                    result["culprit"] = _identify_crash_culprit(crash_section)
                if not result["error_message"] and lines:
                    result["error_message"] = lines[0]
        except Exception:
            pass

    result["diagnosis"] = _interpret_crash(result["error_message"], result["culprit"])
    return result


def _parse_crash_from_log(install_dir: str, saved_root: "Path | None" = None) -> List[dict]:
    """Extrai blocos 'Fatal error!' do ShooterGame.log como registros sintéticos.

    Fallback para quando não há pastas de crash com .dmp — o crash fatal do ARK
    deixa rastro no log mesmo quando o UE4 crash reporter não gera dump.
    """
    import re as _re

    if saved_root is None:
        saved_root = Path(install_dir) / "ShooterGame" / "Saved"
    log_file = saved_root / "Logs" / "ShooterGame.log"
    if not log_file.exists():
        return []

    records: list[dict] = []
    try:
        # Lê os últimos 1 MB do log (evita ler arquivos gigantes inteiros)
        file_size = log_file.stat().st_size
        offset = max(0, file_size - 1024 * 1024)
        with open(log_file, "rb") as fh:
            fh.seek(offset)
            content = fh.read().decode("utf-8", errors="replace")

        fatal_positions = [m.start() for m in _re.finditer(r'Fatal error!', content)]
        for idx, pos in enumerate(fatal_positions):
            next_pos = fatal_positions[idx + 1] if idx + 1 < len(fatal_positions) else pos + 3000
            block = content[pos:next_pos]
            lines = [ln.strip() for ln in block.splitlines() if ln.strip()]

            # Tenta extrair timestamp da linha que precede o bloco no log
            pre = content[max(0, pos - 120):pos]
            ts_match = _re.search(r'\[(\d{4}\.\d{2}\.\d{2}-\d{2}\.\d{2}\.\d{2})', pre)
            if ts_match:
                try:
                    ts: datetime = datetime.strptime(ts_match.group(1), "%Y.%m.%d-%H.%M.%S")
                except ValueError:
                    ts = datetime.fromtimestamp(log_file.stat().st_mtime)
            else:
                ts = datetime.fromtimestamp(log_file.stat().st_mtime)

            culprit = _identify_crash_culprit(block)
            records.append({
                "folder":        f"ShooterGame.log #{idx + 1}",
                "path":          str(log_file),
                "timestamp":     ts,
                "error_message": "Fatal error! (ver call stack abaixo)",
                "call_stack":    lines[:25],
                "culprit":       culprit,
                "has_dump":      False,
                "dump_size_kb":  0,
                "dump_path":     "",
                "diagnosis":     _interpret_crash("fatal error", culprit),
                "log_lines":     lines[:25],
                "source":        "log",
            })
    except Exception:
        pass

    # Mais recente primeiro
    records.sort(key=lambda r: r["timestamp"], reverse=True)
    return records


def _list_crash_records(install_dir: str, alt_save_dir: str = "") -> List[dict]:
    """Lista todos os registros de crash da instalação (mais recente primeiro).

    Combina pastas de dump em ShooterGame/Saved/Crashes/ com blocos
    'Fatal error!' do ShooterGame.log (crashs sem dump gerado).
    Também busca em AltSaveDirectoryName se fornecido.
    """
    records: list[dict] = []
    saved_root = Path(install_dir) / "ShooterGame" / "Saved"

    # Diretórios de Saved a checar: padrão + subdir do AltSaveDirectoryName
    saved_roots: list[Path] = [saved_root]
    if alt_save_dir:
        alt_root = saved_root / alt_save_dir.strip()
        if alt_root != saved_root:
            saved_roots.append(alt_root)

    # ── 1. Pastas de dump (CrashReport-*) — UE4 padrão ──────────────────
    for sr in saved_roots:
        crash_base = sr / "Crashes"
        if crash_base.exists():
            try:
                subdirs = [d for d in crash_base.iterdir() if d.is_dir()]
                subdirs.sort(key=lambda d: d.stat().st_mtime, reverse=True)
                records.extend(_parse_crash_folder(d) for d in subdirs)
            except Exception:
                pass

    # ── 2. Arquivos .crashstack em Saved/Logs/ — ARK ASE padrão ──────────
    for sr in saved_roots:
        for cs in _parse_crash_from_logs_dir(install_dir, saved_root=sr):
            duplicate = any(
                abs((cs["timestamp"] - r["timestamp"]).total_seconds()) < 60
                for r in records
                if not r.get("source")
            )
            if not duplicate:
                records.append(cs)

    # ── 3. Fallback: blocos Fatal error! no ShooterGame.log ──────────────
    for sr in saved_roots:
        for lr in _parse_crash_from_log(install_dir, saved_root=sr):
            duplicate = any(
                abs((lr["timestamp"] - r["timestamp"]).total_seconds()) < 120
                for r in records
                if r.get("source") != "log"
            )
            if not duplicate:
                records.append(lr)

    records.sort(key=lambda r: r["timestamp"], reverse=True)
    return records


def _read_crash_info(install_dir: str) -> str:
    """Lê arquivos de crash do ARK e retorna um resumo diagnóstico.

    Examina:
    - ShooterGame/Saved/Crashes/<mais_recente>/   (CrashContext, .dmp)
    - ShooterGame/Saved/Logs/ShooterGame.log      (tail com Fatal error!)
    """
    import re

    base = Path(install_dir)
    parts: list[str] = []

    # ── 1. Pasta de crash mais recente ────────────────────────────────────
    crash_base = base / "ShooterGame" / "Saved" / "Crashes"
    crash_dir: Optional[Path] = None
    if crash_base.exists():
        try:
            subdirs = [d for d in crash_base.iterdir() if d.is_dir()]
            if subdirs:
                crash_dir = max(subdirs, key=lambda d: d.stat().st_mtime)
        except Exception:
            pass

    if crash_dir:
        parts.append(f"Pasta de crash: {crash_dir.name}")

        # CrashContext.runtime-xml
        ctx_file = crash_dir / "CrashContext.runtime-xml"
        if ctx_file.exists():
            try:
                ctx = ctx_file.read_text(encoding="utf-8", errors="replace")
                for tag, label in (
                    ("ErrorMessage", "Erro"),
                    ("CallStack", None),
                ):
                    m = re.search(rf'<{tag}>(.*?)</{tag}>', ctx, re.DOTALL | re.IGNORECASE)
                    if m:
                        content = m.group(1).strip()
                        if tag == "CallStack":
                            stack_lines = [sl.strip() for sl in content.splitlines() if sl.strip()]
                            if stack_lines:
                                culprit = _identify_crash_culprit("\n".join(stack_lines[:15]))
                                if culprit:
                                    parts.append(f"** Possível causador: {culprit} **")
                                parts.append("Call Stack (CrashContext):")
                                for sl in stack_lines[:12]:
                                    parts.append(f"  {sl}")
                        else:
                            parts.append(f"{label}: {content[:200]}")
            except Exception:
                pass

        # .dmp
        try:
            dmp_files = sorted(crash_dir.glob("*.dmp"), key=lambda f: f.stat().st_size, reverse=True)
            if dmp_files:
                kb = dmp_files[0].stat().st_size // 1024
                parts.append(f"Dump gerado: {dmp_files[0].name} ({kb} KB) — em {crash_dir}")
        except Exception:
            pass

    # ── 2. Tail de ShooterGame.log ────────────────────────────────────────
    log_file = base / "ShooterGame" / "Saved" / "Logs" / "ShooterGame.log"
    # Fallback: cópia dentro da pasta de crash
    if not log_file.exists() and crash_dir:
        alt = crash_dir / "ShooterGame.log"
        if alt.exists():
            log_file = alt

    if log_file.exists():
        try:
            file_size = log_file.stat().st_size
            offset = max(0, file_size - 20480)  # últimos 20 KB
            with open(log_file, "rb") as fh:
                fh.seek(offset)
                tail = fh.read().decode("utf-8", errors="replace")

            # Última ocorrência de "Fatal error!" no log
            fatal_idx = tail.rfind("Fatal error!")
            if fatal_idx != -1:
                crash_section = tail[fatal_idx:]
                crash_lines = [cl for cl in crash_section.splitlines() if cl.strip()]

                culprit = _identify_crash_culprit(crash_section)
                if culprit and not any("Possível causador" in p for p in parts):
                    parts.append(f"** Possível causador: {culprit} **")

                parts.append("Log (Fatal error!):")
                for cl in crash_lines[:20]:
                    parts.append(f"  {cl.strip()}")
        except Exception:
            pass

    return "\n".join(parts)


class ServerInstance:
    """Representa o estado de execução de um servidor ARK."""

    def __init__(self, config: ServerConfig) -> None:
        self.config  = config
        self.status  = SERVER_STATUS_STOPPED
        self.process: Optional[subprocess.Popen] = None
        self.log_buffer: List[str] = []
        self.start_time: Optional[datetime] = None
        self.pid: Optional[int] = None
        self.online_mode: str = "—"   # "—" | "LAN" | "WAN"
        self._log_thread: Optional[threading.Thread] = None
        self._monitor_thread: Optional[threading.Thread] = None
        # BattleMetrics — dados da API pública (None = ainda não consultado ou sem BM ID)
        self.bm_online: Optional[bool] = None
        self.bm_players: Optional[int] = None
        self.bm_max_players: Optional[int] = None
        self.last_crash_info: str = ""   # preenchido por _emit_crash_details antes de _set_status(crashed)

    @property
    def uptime(self) -> str:
        if not self.start_time or self.status != SERVER_STATUS_RUNNING:
            return "—"
        delta = datetime.now() - self.start_time
        h, rem = divmod(int(delta.total_seconds()), 3600)
        m, s = divmod(rem, 60)
        return f"{h:02d}:{m:02d}:{s:02d}"

    def push_log(self, line: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        self.log_buffer.append(f"[{ts}] {line}")
        if len(self.log_buffer) > 2000:
            self.log_buffer = self.log_buffer[-2000:]


class ServerManager:
    """
    Gerencia múltiplas instâncias de servidor ARK.
    Thread-safe para operações concorrentes.
    """

    def __init__(
        self,
        on_status_change: Optional[Callable[[str, str], None]] = None,
        on_log: Optional[Callable[[str, str, str], None]] = None,
        on_visibility_change: Optional[Callable[[str, str], None]] = None,
        on_bm_update: Optional[Callable[[str], None]] = None,
        get_cluster_profile: Optional[Callable[[str], Optional[Any]]] = None,
        get_dynamic_config_url: Optional[Callable[[str], str]] = None,
        get_mod_path_blacklist: Optional[Callable[[], List[str]]] = None,
        get_crash_archive_dir: Optional[Callable[[], str]] = None,
        discord_notifier: Optional[Any] = None,
        start_background_workers: bool = True,
    ) -> None:
        self._instances: Dict[str, ServerInstance] = {}
        self._lock = threading.Lock()
        self._on_status_change   = on_status_change   or (lambda server_id, status: None)
        self._on_log             = on_log             or (lambda server_id, msg, level: None)
        self._on_visibility_change = on_visibility_change or (lambda server_id, mode: None)
        self._on_bm_update_cb    = on_bm_update       or (lambda server_id: None)
        self._get_cluster_profile: Optional[Callable[[str], Optional[Any]]] = get_cluster_profile
        self._get_dynamic_config_url: Optional[Callable[[str], str]] = get_dynamic_config_url
        self._get_mod_path_blacklist = get_mod_path_blacklist
        self._get_crash_archive_dir = get_crash_archive_dir
        self._discord_notifier   = discord_notifier

        # BattleMetrics poller
        self._bm_poller = BattleMetricsPoller(on_update=self._on_bm_update)
        self._external_bm_mapping: Dict[str, str] = {}

        # RecoveryCircuitBreaker/RecoveryAuditLogger (acima) ainda não têm chamadores:
        # não há recuperação automática; não instanciar nem criar pastas no AppData.

        # Scheduler de tarefas agendadas
        self._sched_fired: Dict[str, date] = {}   # chave: "{srv_id}::{task_idx}::{hhmm}"
        self._sched_warned: Dict[str, date] = {}  # idem, para avisos de warn_minutes
        self._sched_stop = threading.Event()
        self._sched_thread = threading.Thread(
            target=self._scheduler_loop, daemon=True, name="ARKTaskScheduler"
        )
        # Observa sinais existentes; não substitui watchdogs nem reinicia mapas.
        self._health_monitor = UnifiedHealthMonitor(self.get_instance)
        if start_background_workers:
            self._bm_poller.start()
            self._sched_thread.start()

        # ── Unified Health Monitor ──────────────────────────────────────────────

    # ── Scheduler de tarefas agendadas ────────────────────────────────────────

    def _scheduler_loop(self) -> None:
        while not self._sched_stop.is_set():
            try:
                self._scheduler_tick()
            except Exception:
                pass
            self._sched_stop.wait(30)

    def _scheduler_tick(self) -> None:
        now = datetime.now()
        today = now.date()
        hhmm = now.strftime("%H:%M")
        weekday = now.weekday()  # 0=Seg..6=Dom

        # Limpeza de entradas antigas (dias anteriores) para evitar crescimento indefinido
        for d in (self._sched_fired, self._sched_warned):
            stale = [k for k, v in d.items() if v < today]
            for k in stale:
                del d[k]

        with self._lock:
            instances = list(self._instances.values())

        for inst in instances:
            if inst.status not in (SERVER_STATUS_RUNNING, SERVER_STATUS_STARTING):
                continue
            cfg = inst.config
            for idx, task in enumerate(cfg.scheduled_tasks):
                if not task.get("enabled", True):
                    continue
                days_raw = task.get("days", list(range(7)))
                if not isinstance(days_raw, list):
                    continue
                days = [d for d in days_raw if isinstance(d, int) and 0 <= d <= 6]
                if weekday not in days:
                    continue
                task_time = str(task.get("time", "")).strip()
                if len(task_time) != 5 or task_time[2] != ":":
                    continue
                try:
                    h, m = map(int, task_time.split(":"))
                except Exception:
                    continue
                if not (0 <= h <= 23 and 0 <= m <= 59):
                    continue
                action_raw = task.get("action", "restart")
                action = action_raw if action_raw in ("stop", "restart", "update_restart") else "restart"
                try:
                    warn_min = int(task.get("warn_minutes", 0))
                except Exception:
                    warn_min = 0
                if warn_min < 0:
                    warn_min = 0

                # ── Aviso antecipado ──────────────────────────────────────
                if warn_min > 0:
                    from datetime import timedelta
                    scheduled_dt = now.replace(hour=h, minute=m, second=0, microsecond=0)
                    warn_dt = scheduled_dt - timedelta(minutes=warn_min)
                    warn_hhmm = warn_dt.strftime("%H:%M")
                    warn_key = f"{cfg.id}::{idx}::warn::{warn_hhmm}"
                    if hhmm == warn_hhmm and self._sched_warned.get(warn_key) != today:
                        self._sched_warned[warn_key] = today
                        _labels = {"restart": "reiniciado", "stop": "desligado", "update_restart": "atualizado e reiniciado"}
                        self._sched_broadcast(cfg, f"⚠ Servidor será {_labels.get(action, action)} em {warn_min} minuto(s)!")

                # ── Ação principal ────────────────────────────────────────
                if hhmm != task_time:
                    continue
                fire_key = f"{cfg.id}::{idx}::{hhmm}"
                if self._sched_fired.get(fire_key) == today:
                    continue
                self._sched_fired[fire_key] = today

                self._emit_log(cfg.id, f"[Agendador] Executando tarefa: {action} às {hhmm}", "info")
                server_id = cfg.id

                if action == "stop":
                    threading.Thread(target=self.stop_server, args=(server_id,), daemon=True).start()
                elif action == "restart":
                    threading.Thread(target=self.restart_server, args=(server_id,), daemon=True).start()
                elif action == "update_restart":
                    def _update_restart(sid=server_id):
                        self.stop_server(sid)
                        deadline = time.monotonic() + 120
                        while time.monotonic() < deadline:
                            with self._lock:
                                inst2 = self._instances.get(sid)
                            if inst2 and inst2.status == SERVER_STATUS_STOPPED:
                                break
                            time.sleep(2)
                        self.start_server(sid)
                    threading.Thread(target=_update_restart, daemon=True).start()

    def _sched_broadcast(self, cfg, message: str) -> None:
        from .rcon_client import RconClient
        if not cfg.rcon_enabled:
            return
        try:
            rcon = RconClient("127.0.0.1", cfg.rcon_port, cfg.rcon_password)
            rcon.connect()
            rcon.send_command(f"Broadcast {message[:900]}")
            rcon.disconnect()
        except Exception:
            pass

    def stop_scheduler(self) -> None:
        """Para o scheduler de tarefas agendadas."""
        self._sched_stop.set()

    def shutdown(self) -> None:
        """Stop manager-owned background services without stopping game servers."""
        self.stop_scheduler()
        self._bm_poller.stop()
        self._health_monitor.shutdown()
        if self._sched_thread.is_alive() and threading.current_thread() is not self._sched_thread:
            self._sched_thread.join(timeout=1)

    # ── BattleMetrics ─────────────────────────────────────────────────────────

    def _bm_mapping(self) -> Dict[str, str]:
        """Retorna {server_id: battlemetrics_id} para todos os servidores configurados."""
        result: Dict[str, str] = {}
        with self._lock:
            for sid, inst in self._instances.items():
                bm_id = inst.config.battlemetrics_id
                if bm_id and bm_id.strip():
                    result[sid] = bm_id.strip()
            result.update(self._external_bm_mapping)
        return result

    def set_external_battlemetrics_servers(self, mapping: Dict[str, str]) -> None:
        """Add non-ServerConfig profiles (TEK) to the existing shared poller."""
        with self._lock:
            self._external_bm_mapping = {
                str(sid): str(bm_id).strip()
                for sid, bm_id in mapping.items()
                if bm_id and str(bm_id).strip()
            }
        self._refresh_bm_poller()

    def get_battlemetrics_data(self, server_id: str) -> Optional[BattleMetricsData]:
        """Return the latest shared-poller result for either manager profile."""
        return self._bm_poller.get(server_id)

    def _refresh_bm_poller(self) -> None:
        """Atualiza a lista de servidores monitorados pelo BattleMetrics poller."""
        self._bm_poller.set_servers(self._bm_mapping())

    def _on_bm_update(self, server_id: str, data: Optional[BattleMetricsData]) -> None:
        """Callback chamado pelo BattleMetricsPoller após cada consulta."""
        with self._lock:
            inst = self._instances.get(server_id)
            if inst:
                if data is not None:
                    inst.bm_online = data.online
                    inst.bm_players = data.players
                    inst.bm_max_players = data.max_players
                else:
                    inst.bm_online = None
                    inst.bm_players = None
                    inst.bm_max_players = None
        try:
            self._on_bm_update_cb(server_id)
        except Exception:
            pass

    # ── CRUD de instâncias ────────────────────────────────────────────────────

    def add_server(self, config: ServerConfig) -> None:
        with self._lock:
            self._instances[config.id] = ServerInstance(config)
        self._refresh_bm_poller()

    def remove_server(self, server_id: str) -> None:
        self.stop_server(server_id, force=True)
        with self._lock:
            self._instances.pop(server_id, None)
        self._refresh_bm_poller()

    def update_server_config(self, config: ServerConfig) -> None:
        with self._lock:
            if config.id in self._instances:
                self._instances[config.id].config = config
            else:
                self._instances[config.id] = ServerInstance(config)
        self._refresh_bm_poller()

    def get_instance(self, server_id: str) -> Optional[ServerInstance]:
        return self._instances.get(server_id)

    def get_health_snapshot(self, server_id: str) -> HealthSnapshot:
        """Read manager-derived health without probing or restarting a server."""
        return self._health_monitor.snapshot(server_id)

    def get_all_instances(self) -> List[ServerInstance]:
        return list(self._instances.values())

    # ── Reconexão de processos já em execução ─────────────────────────────────

    def scan_running_servers(self) -> int:
        """Varre processos em execução buscando ShooterGameServer.exe e reconecta
        instâncias configuradas cujo servidor já estava rodando (ex: após restart
        do app por atualização). A correspondência é feita pela porta TCP (-port=N).
        Retorna o número de instâncias reconectadas.
        """
        if not _PSUTIL_OK:
            return 0
        assert _psutil is not None

        reconnected = 0
        try:
            for proc in _psutil.process_iter(["pid", "name", "cmdline", "create_time"]):
                try:
                    name = proc.info.get("name") or ""
                    if "ShooterGameServer" not in name:
                        continue
                    cmdline = " ".join(proc.info.get("cmdline") or []).lower()
                    pid = proc.info["pid"]
                    create_time = proc.info.get("create_time")

                    with self._lock:
                        for inst in self._instances.values():
                            if inst.status != SERVER_STATUS_STOPPED:
                                continue  # já tem processo associado
                            port_flag = f"-port={inst.config.server_port}"
                            if port_flag not in cmdline:
                                continue
                            # Reconecta: sem subprocess.Popen, mas com PID e monitor
                            inst.pid = pid
                            inst.process = None
                            inst.start_time = (
                                datetime.fromtimestamp(create_time)
                                if create_time else datetime.now()
                            )
                            inst.status = SERVER_STATUS_RUNNING
                            self._emit_log(
                                inst.config.id,
                                f"Servidor detectado em execução (PID {pid}). Reconectado.",
                                "info",
                            )
                            self._on_status_change(inst.config.id, SERVER_STATUS_RUNNING)
                            # Inicia monitor para detectar quando o processo morrer
                            threading.Thread(
                                target=self._reconnect_monitor,
                                args=(inst.config.id, pid),
                                daemon=True,
                                name=f"ARKReconnect-{inst.config.id}",
                            ).start()
                            reconnected += 1
                            break
                except (_psutil.NoSuchProcess, _psutil.AccessDenied):
                    pass
        except Exception:
            pass
        if reconnected:
            self._refresh_bm_poller()
        return reconnected

    def _reconnect_monitor(self, server_id: str, pid: int) -> None:
        """Monitora um processo reconectado (sem subprocess.Popen).
        Atualiza o status para CRASHED/STOPPED quando o processo encerrar.
        """
        while True:
            time.sleep(5)
            with self._lock:
                inst = self._instances.get(server_id)
            if not inst or inst.status not in (SERVER_STATUS_RUNNING, SERVER_STATUS_STARTING):
                break
            # Verifica se o processo ainda existe
            alive = False
            try:
                if _PSUTIL_OK:
                    assert _psutil is not None
                    p = _psutil.Process(pid)
                    alive = p.is_running() and p.status() != _psutil.STATUS_ZOMBIE
            except Exception:
                alive = False
            if not alive:
                do_crash_action = False
                cfg = None
                with self._lock:
                    inst = self._instances.get(server_id)
                    if inst and inst.status == SERVER_STATUS_RUNNING:
                        inst.process = None
                        inst.pid = None
                        cfg = inst.config
                        do_crash_action = True
                if do_crash_action and cfg is not None:
                    if cfg.install_dir:
                        self._emit_crash_details(server_id, cfg.install_dir)
                    self._emit_log(
                        server_id,
                        f"Servidor encerrou (PID {pid} não encontrado).",
                        "warning",
                    )
                    self._set_status(server_id, SERVER_STATUS_CRASHED)
                    if cfg.auto_restart_on_crash:
                        self._emit_log(server_id, "Auto-restart configurado. Reiniciando em 30s...", "info")
                        time.sleep(30)
                        with self._lock:
                            inst = self._instances.get(server_id)
                        if inst and inst.status == SERVER_STATUS_CRASHED:
                            self.start_server(server_id)
                break

    # ── Controle de servidores ────────────────────────────────────────────────

    def start_server(self, server_id: str, *, hide_console: bool = False) -> bool:
        """Inicia o servidor. Retorna False se já rodando ou erro."""
        inst = self._instances.get(server_id)
        if not inst:
            return False
        if inst.status in (SERVER_STATUS_RUNNING, SERVER_STATUS_STARTING):
            return False

        cfg = inst.config
        if not cfg.install_dir:
            self._emit_log(server_id, "Diretório de instalação não configurado.", "error")
            return False

        exe_path = Path(cfg.install_dir) / "ShooterGame" / "Binaries" / "Win64" / cfg.server_exe
        if not exe_path.exists():
            exe_path = Path(cfg.install_dir) / cfg.server_exe
        if not exe_path.exists():
            self._emit_log(server_id, f"Executável não encontrado: {exe_path}", "error")
            return False

        from .world_save_guard import plan_world_launch
        plan = plan_world_launch(
            cfg.install_dir, cfg.alt_save_directory_name, cfg.map,
            cfg.use_old_save_format, server_id, cfg.use_new_save_format,
            defer_audit=True,
        )
        self._emit_log(server_id, plan.reason, "warning" if plan.migration_pending else "info")
        if not plan.allowed:
            self._emit_log(server_id, plan.reason, "error")
            return False

        self._set_status(server_id, SERVER_STATUS_STARTING)

        thread = threading.Thread(
            target=self._start_worker,
            args=(server_id, str(exe_path), plan.launch_mode, hide_console, plan),
            daemon=True,
            name=f"ARKServer-{cfg.name}",
        )
        thread.start()
        return True

    def stop_server(self, server_id: str, force: bool = False) -> bool:
        """Para o servidor graciosamente (RCON SaveWorld + Exit) ou forçado."""
        inst = self._instances.get(server_id)
        if not inst or inst.status == SERVER_STATUS_STOPPED:
            return False

        self._set_status(server_id, SERVER_STATUS_STOPPING)

        thread = threading.Thread(
            target=self._stop_worker,
            args=(server_id, force),
            daemon=True,
            name=f"ARKStop-{server_id}",
        )
        thread.start()
        return True

    def restart_server(self, server_id: str) -> None:
        """Para e reinicia o servidor."""
        def _do():
            self.stop_server(server_id)
            # Aguarda parar
            deadline = time.monotonic() + 120
            while time.monotonic() < deadline:
                with self._lock:
                    inst = self._instances.get(server_id)
                if inst and inst.status == SERVER_STATUS_STOPPED:
                    break
                time.sleep(1)
            time.sleep(2)
            self.start_server(server_id)

        threading.Thread(target=_do, daemon=True, name=f"ARKRestart-{server_id}").start()

    # ── Workers internos ──────────────────────────────────────────────────────

    def _start_worker(
        self, server_id: str, exe_path: str, launch_mode: str, hide_console: bool = False,
        plan: Any = None,
    ) -> None:
        inst = self._instances.get(server_id)
        if not inst:
            return
        if plan is not None:
            from .world_save_guard import run_deferred_audit
            note = run_deferred_audit(plan)  # hash do mundo fora da thread da UI, antes do processo
            if note:
                self._emit_log(server_id, note.strip(), "warning")

        cfg = inst.config
        # Resolve perfil de cluster (se o servidor tiver um vínculo)
        cluster_profile = None
        if cfg.cluster_profile_id and self._get_cluster_profile:
            cluster_profile = self._get_cluster_profile(cfg.cluster_profile_id)
            if cluster_profile:
                self._emit_log(server_id, f"Usando perfil de cluster: {cluster_profile.name}", "info")
        # Resolve URL de config dinâmica (se habilitada)
        dynamic_url = ""
        if cfg.dynamic_config_enabled and self._get_dynamic_config_url:
            dynamic_url = self._get_dynamic_config_url(server_id)
            if dynamic_url:
                self._emit_log(server_id, f"Config dinâmica ativa: {dynamic_url}", "info")
        # ── Blacklist: remove pastas de mod que causam crash ─────────────────
        if cfg.install_dir:
            bl = (
                self._get_mod_path_blacklist()
                if self._get_mod_path_blacklist
                else None
            )
            ModManager.purge_blacklisted_mod_paths(
                cfg.install_dir,
                bl,
                on_log=lambda msg, level: self._emit_log(server_id, msg, level),
            )
        # ── Restaurar/reparar arquivos .mod antes de iniciar ─────────────────
        if cfg.mods and cfg.install_dir:
            ModManager.ensure_mod_dot_files_before_start(
                cfg.install_dir,
                cfg.mods,
                on_log=lambda msg, level: self._emit_log(server_id, msg, level),
            )
        # ─────────────────────────────────────────────────────────────────────

        # Monta linha de comando
        from dataclasses import replace
        from .world_save_guard import launch_flag_for_mode, without_save_format_flags
        # O guard decide o formato; as preferências do perfil não emitem flag própria.
        launch_cfg = replace(
            cfg, use_old_save_format=False, use_new_save_format=False,
            extra_args=without_save_format_flags(cfg.extra_args),
        )
        launch_str = launch_cfg.build_launch_args(
            cluster_profile=cluster_profile, dynamic_config_url=dynamic_url,
        )
        if launch_flag_for_mode(launch_mode):
            launch_str += " " + launch_flag_for_mode(launch_mode)
        # Substitui o placeholder do executável pelo caminho real
        full_cmd = launch_str.replace(f'"{cfg.server_exe}"', f'"{exe_path}"', 1)

        from .ui_constants import active_event_launch_flag, normalize_active_event
        _evt = normalize_active_event(cfg.active_event)
        if _evt:
            _flag = active_event_launch_flag(_evt)
            self._emit_log(server_id, f"ActiveEvent CLI: {_flag}", "info")
            if _flag and _flag not in full_cmd:
                self._emit_log(
                    server_id,
                    f"AVISO: {_flag} ausente na cmdline — evento sazonal pode não aplicar.",
                    "warning",
                )

        self._emit_log(server_id, f"Iniciando: {full_cmd}", "info")

        # ── ENV DEBUG ─────────────────────────────────────────────────────────
        # Grava ambiente completo em arquivo para diagnóstico do crash ArkShopUI.
        # Arquivo: <Binaries/Win64>/_arkland_debug.txt
        _dbg_env = _build_server_env()
        _dbg_cwd = str(Path(exe_path).parent)

        try:
            _dbg_lines: list[str] = []
            _dbg_lines.append(f"=== ARKLAND ENV DEBUG  {datetime.now().isoformat()} ===\n")
            _dbg_lines.append(f"CMD: {full_cmd}\n")
            _dbg_lines.append(f"CWD: {_dbg_cwd}\n")
            _dbg_lines.append(f"sys._MEIPASS: {getattr(sys, '_MEIPASS', 'N/A')}\n")
            _dbg_lines.append("\n--- PATH entries ---\n")
            for _i, _p in enumerate(_dbg_env.get('PATH', '').split(os.pathsep), 1):
                _dbg_lines.append(f"  [{_i:03}] {_p}\n")
            _dbg_lines.append("\n--- ENV vars (sorted) ---\n")
            for _k in sorted(_dbg_env.keys()):
                _v = _dbg_env[_k]
                # Não logar PATH novamente; oculta senhas
                if _k == 'PATH':
                    continue
                _dbg_lines.append(f"  {_k}={_v}\n")
            _dbg_path = Path(_dbg_cwd) / "_arkland_debug.txt"
            _dbg_path.write_text("".join(_dbg_lines), encoding="utf-8")
            # Imprime caminho do ArkApi.log para diagnóstico adicional
            _arkapi_log = Path(_dbg_cwd) / "ArkApi" / "ArkApi.log"
            self._emit_log(server_id,
                f"[ENV-DEBUG] arquivo gravado: {_dbg_path}", "warning")
            self._emit_log(server_id,
                f"[ENV-DEBUG] ArkApi.log esperado em: {_arkapi_log}  (existe={_arkapi_log.exists()})", "warning")
        except Exception as _dbg_err:
            self._emit_log(server_id, f"[ENV-DEBUG] erro ao gravar: {_dbg_err}", "warning")
        # ─────────────────────────────────────────────────────────────────────

        # ── Tentativa 8: Replicar ASM exatamente ─────────────────────────────
        # ASM (ServerProfile.cs SaveLauncher) gera RunServer.cmd com:
        #   start "<ProfileName>" /normal "<exe>" <args>
        # e lança via ShellExecute (UseShellExecute=true) → os.startfile() em Python.
        # ShellExecute usa o ambiente do Desktop (não herda env/handles do processo
        # pai), isolando completamente o servidor do processo PyInstaller/ARKLAND.
        _run_server_cmd_path: Optional[Path] = None
        try:
            _run_server_dir = (
                Path(cfg.install_dir) / "ShooterGame" / "Saved" / "Config" / "WindowsServer"
            )
            _run_server_dir.mkdir(parents=True, exist_ok=True)
            _rsc = _run_server_dir / "RunServer.cmd"
            # Conteúdo idêntico ao gerado pelo ASM (SaveLauncher):
            _safe_cmd = full_cmd.replace("%", "%%")
            _rsc.write_text(
                f"start \"{cfg.server_name}\" /normal {_safe_cmd}\r\n",
                encoding="utf-8",
            )
            _run_server_cmd_path = _rsc
            self._emit_log(server_id, f"[T8] RunServer.cmd gerado em: {_rsc}", "info")
        except Exception as _rsc_err:
            self._emit_log(server_id, f"Aviso: RunServer.cmd não pôde ser criado: {_rsc_err}", "warning")
        # ─────────────────────────────────────────────────────────────────────

        # CREATE_BREAKAWAY_FROM_JOB: usado apenas no Popen de fallback.
        _CREATE_BREAKAWAY_FROM_JOB = 0x01000000

        try:
            proc: Any = None
            _startfile_called = False  # flag: startfile foi invocado com sucesso
            if hide_console and _PSUTIL_OK:
                existing = _find_server_process(cfg.install_dir, datetime(2000, 1, 1), timeout=2.0)
                if existing is not None:
                    proc = _PsutilProcessWrapper(existing)

            # ── Tentativa 8: os.startfile() = ShellExecute (igual ao ASM) ────
            # ASM usa UseShellExecute=true; os.startfile() é o equivalente em
            # Python. ShellExecute herda o ambiente do processo pai (incluindo
            # __COMPAT_LAYER), portanto o removemos temporariamente antes do
            # startfile para evitar que o shim DetectorsAppHealth seja propagado
            # para o servidor (veja bloco abaixo). Após o start, usamos psutil
            # para rastrear o processo filho.
            if proc is None and not hide_console and _run_server_cmd_path is not None and _PSUTIL_OK:
                try:
                    # ── Verificar instância já em execução antes de lançar ───
                    # Evita dupla instância quando um servidor manual ainda está ativo.
                    _epoch = datetime(2000, 1, 1)
                    _preexisting = _find_server_process(cfg.install_dir, _epoch, timeout=2.0)
                    if _preexisting is not None:
                        proc = _PsutilProcessWrapper(_preexisting)
                        self._emit_log(
                            server_id,
                            f"[T8] Instância já rodando (PID {proc.pid}), conectando sem relançar.",
                            "warning",
                        )
                    else:
                        _launch_time = datetime.now()
                        # Remove __COMPAT_LAYER do ambiente real do processo antes
                        # de chamar os.startfile(). Ao contrário de Popen(env=...),
                        # ShellExecute propaga o ambiente do processo pai inteiro —
                        # incluindo __COMPAT_LAYER (DetectorsAppHealth), que o
                        # subsistema de compat do Windows injeta no ARKLAND-Multi.
                        # Com esse shim ativo, o SEH do ArkApi é interceptado e
                        # exceções recuperáveis no CheckOnTimerCallbacks viram crash.
                        _compat_saved = os.environ.pop('__COMPAT_LAYER', None)
                        if _compat_saved:
                            self._emit_log(server_id,
                                f"[T8] __COMPAT_LAYER={_compat_saved!r} removido do env "
                                "antes do startfile (evita crash no CheckOnTimerCallbacks).",
                                "warning")
                        try:
                            os.startfile(str(_run_server_cmd_path))
                        finally:
                            if _compat_saved is not None:
                                os.environ['__COMPAT_LAYER'] = _compat_saved
                        _startfile_called = True
                        time.sleep(2)  # aguarda cmd.exe processar o "start" e criar o filho
                        # Procura ShooterGameServer.exe com caminho dentro de install_dir
                        _raw = _find_server_process(cfg.install_dir, _launch_time, timeout=20.0)
                        if _raw is not None:
                            proc = _PsutilProcessWrapper(_raw)
                            self._emit_log(
                                server_id,
                                f"[T8] Servidor iniciado via ShellExecute/RunServer.cmd (PID {proc.pid}).",
                                "info",
                            )
                        else:
                            self._emit_log(
                                server_id,
                                "[T8] ShooterGameServer.exe não encontrado após ShellExecute; monitorando via log.",
                                "warning",
                            )
                            # proc permanece None, mas _startfile_called=True impede o Popen abaixo
                except Exception as _cmd_err:
                    self._emit_log(
                        server_id,
                        f"[T8] ShellExecute falhou ({_cmd_err}); usando Popen direto...",
                        "warning",
                    )
                    proc = None

            # ── Fallback: Popen direto com CREATE_BREAKAWAY_FROM_JOB ──────────
            # Só usa Popen se o startfile NÃO foi invocado (evita dupla instância).
            if proc is None and not _startfile_called:
                startupinfo = None
                if hide_console:
                    startupinfo = subprocess.STARTUPINFO()
                    startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                    startupinfo.wShowWindow = subprocess.SW_HIDE
                proc = subprocess.Popen(
                    full_cmd,
                    cwd=_dbg_cwd,
                    creationflags=subprocess.CREATE_NEW_CONSOLE | _CREATE_BREAKAWAY_FROM_JOB,
                    env=_dbg_env,
                    startupinfo=startupinfo,
                )
                self._emit_log(server_id, f"Servidor iniciado via Popen direto (PID {proc.pid}).", "info")

            inst.process    = proc
            inst.pid        = proc.pid if proc is not None else None
            inst.start_time = datetime.now()
            inst.online_mode = "—"

            # Afinidade de CPU (se configurado)
            if _PSUTIL_OK and cfg.cpu_core_count > 0 and proc is not None:
                assert _psutil is not None
                try:
                    total = _psutil.cpu_count(logical=True) or 1
                    n = min(cfg.cpu_core_count, total)
                    _psutil.Process(proc.pid).cpu_affinity(list(range(n)))
                    self._emit_log(server_id, f"Afinidade de CPU definida: {n} núcleo(s).", "info")
                except Exception as e:
                    self._emit_log(server_id, f"Aviso: não foi possível definir afinidade de CPU: {e}", "warning")
            # Status permanece STARTING — será promovido para RUNNING
            # pelo watchdog que monitora o arquivo de log do ARK
            self._emit_log(server_id, f"Processo iniciado (PID {proc.pid}). Aguardando inicialização...", "info")

            # Thread que monitora o arquivo de log do ARK e tem fallback por timeout
            log_thread = threading.Thread(
                target=self._watch_ark_log,
                args=(server_id, proc, Path(exe_path)),
                daemon=True,
            )
            log_thread.start()
            inst._log_thread = log_thread

            # Aguarda o processo terminar
            proc.wait()

            if inst.status == SERVER_STATUS_RUNNING:
                self._emit_log(server_id, f"Servidor encerrou inesperadamente (código {proc.returncode}).", "warning")
                if cfg.install_dir:
                    self._emit_crash_details(server_id, cfg.install_dir)
                self._set_status(server_id, SERVER_STATUS_CRASHED)
                inst.process = None
                inst.pid = None

                # Auto-restart se configurado
                if cfg.auto_restart_on_crash:
                    self._emit_log(server_id, "Auto-restart configurado. Reiniciando em 30s...", "info")
                    time.sleep(30)
                    if inst.status == SERVER_STATUS_CRASHED:
                        self.start_server(server_id)
            else:
                # Processo encerrou durante STOPPING/STARTING — limpa referências
                # (_stop_worker definirá STOPPED; aqui só garantimos limpeza)
                inst.process = None
                inst.pid = None

        except Exception as exc:
            self._emit_log(server_id, f"Erro ao iniciar servidor: {exc}", "error")
            self._set_status(server_id, SERVER_STATUS_STOPPED)

    def _stop_worker(self, server_id: str, force: bool = False) -> None:
        inst = self._instances.get(server_id)
        if not inst:
            return

        proc = inst.process
        pid  = inst.pid

        # ── 1. Graceful shutdown via RCON (só se não for force e processo vivo) ──
        if not force and proc and proc.poll() is None:
            if inst.config.rcon_enabled and inst.config.rcon_password:
                self._graceful_shutdown(server_id)
            # Aguarda encerramento gracioso (90 s — suficiente para salvar mapa grande)
            deadline = time.monotonic() + 90
            while time.monotonic() < deadline and proc.poll() is None:
                time.sleep(1)

        # ── 2. taskkill /F /T mata toda a árvore de processos (Windows) ─────────
        #    ShooterGameServer.exe cria processos filhos que proc.terminate()
        #    não alcança. taskkill com /T encerra os filhos também.
        if pid:
            self._emit_log(server_id, f"Encerrando árvore de processos (PID {pid})...", "warning")
            try:
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(pid)],
                    capture_output=True,
                    timeout=15,
                )
            except Exception:
                pass

        # ── 3. terminate() como fallback (não-Windows ou taskkill falhou) ────
        if proc and proc.poll() is None:
            try:
                proc.terminate()
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    pass
            except Exception:
                pass

        # ── 4. kill() forçado ────────────────────────────────────────────────
        if proc and proc.poll() is None:
            self._emit_log(server_id, "Forçando encerramento (kill)...", "warning")
            try:
                proc.kill()
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    pass
            except Exception:
                pass

        inst.process = None
        inst.pid = None
        inst.online_mode = "—"
        self._on_visibility_change(server_id, "—")
        self._set_status(server_id, SERVER_STATUS_STOPPED)
        self._emit_log(server_id, "Servidor parado.", "info")

    def _graceful_shutdown(self, server_id: str) -> None:
        """Envia SaveWorld e DoExit via RCON antes de matar o processo."""
        from .rcon_client import RconClient, RconError
        inst = self._instances.get(server_id)
        if not inst:
            return
        cfg = inst.config
        try:
            rcon_host = getattr(cfg, "bind_ip", None) or "127.0.0.1"
            rcon = RconClient(rcon_host, cfg.rcon_port, cfg.rcon_password)
            rcon.connect()
            rcon.send_command("SaveWorld")
            time.sleep(15)  # aguarda o servidor concluir o salvamento do mundo e perfis
            rcon.send_command("DoExit")
            rcon.disconnect()
            self._emit_log(server_id, "Shutdown enviado via RCON.", "info")
        except RconError as e:
            self._emit_log(server_id, f"Não foi possível enviar shutdown via RCON: {e}", "warning")

    def _watch_ark_log(self, server_id: str, proc: subprocess.Popen, exe_path: Path) -> None:
        """
        Monitora o arquivo de log do ARK (ShooterGame/Saved/Logs/ShooterGame.log)
        em busca dos marcadores de pronto e WAN.
        Fallback 1: sonda RCON a cada 30s (após 60s) — se conectar, promove para RUNNING.
        Um processo vivo sem resposta A2S não é considerado operacional.
        """
        _STARTING_TIMEOUT  = 45 * 60   # 45 minutos máximo esperando
        _POLL_INTERVAL     = 3          # segundos entre leituras
        # RCON fica disponível cedo (ArkAPI hooks ~60s) mas o mundo leva 10-15 min.
        # Só usamos RCON como fallback se nenhum marcador de log for encontrado.
        _RCON_FIRST_CHECK  = 10 * 60   # aguarda 10 min antes da 1ª sonda RCON
        _RCON_CHECK_EVERY  = 60        # sonda RCON a cada 60s
        _RCON_FIRST_CHECK_NO_LOG = 60  # sem log: A2S periódico após 60 s

        # Caminho do log: dois níveis acima do Win64/ → ShooterGame/Saved/Logs/
        # exe_path = .../ShooterGame/Binaries/Win64/ShooterGameServer.exe
        # Mas se o exe estiver diretamente em install_dir, parents[2] ficaria errado;
        # por isso tentamos o caminho canônico primeiro.
        log_file_candidates = []
        try:
            log_file_candidates.append(exe_path.parents[2] / "Saved" / "Logs" / "ShooterGame.log")
        except Exception:
            pass
        # Fallback: tenta subir só 1 nível (install_dir/ShooterGame/...)
        try:
            log_file_candidates.append(exe_path.parent / "ShooterGame" / "Saved" / "Logs" / "ShooterGame.log")
        except Exception:
            pass
        log_file: Optional[Path] = None
        for cand in log_file_candidates:
            if cand.exists():
                log_file = cand
                break

        start = time.monotonic()
        last_size = 0
        found_ready = False
        saw_world_marker = False
        last_rcon_check = start
        last_a2s_check = start
        timeout_logged = False

        # Começa lendo só as linhas novas (ignora o conteúdo pré-existente do log)
        if log_file and log_file.exists():
            try:
                last_size = log_file.stat().st_size
            except Exception:
                last_size = 0

        # Se o log ainda não existe, tenta descobrir o caminho depois
        if log_file is None:
            self._emit_log(server_id, "Arquivo de log do ARK não encontrado ainda. Aguardando...", "debug")

        while True:
            inst = self._instances.get(server_id)
            if not inst or inst.status not in (SERVER_STATUS_STARTING,):
                break

            # Processo morreu antes de ficar pronto
            if proc.poll() is not None:
                if inst.status == SERVER_STATUS_STARTING:
                    self._set_status(server_id, SERVER_STATUS_CRASHED)
                    self._emit_log(server_id, f"Processo encerrou antes de inicializar (código {proc.returncode}).", "error")
                    cfg2 = inst.config
                    if cfg2.install_dir:
                        self._emit_crash_details(server_id, cfg2.install_dir)
                break

            # ── Tenta descobrir o log_file se ainda não encontrado ────────────
            if log_file is None:
                for cand in log_file_candidates:
                    if cand.exists():
                        log_file = cand
                        self._emit_log(server_id, f"Log detectado: {log_file}", "debug")
                        break

            # ── Lê novas linhas do arquivo de log ────────────────────────────
            if log_file and log_file.exists():
                try:
                    size = log_file.stat().st_size
                    if size < last_size:
                        last_size = 0  # arquivo rotacionado/truncado
                    if size > last_size:
                        with open(log_file, "r", encoding="utf-8", errors="replace") as fh:
                            fh.seek(last_size)
                            new_lines = fh.read()
                        last_size = size

                        for line in new_lines.splitlines():
                            if not line.strip():
                                continue
                            inst.push_log(line)
                            self._emit_log(server_id, line, "debug")

                            if not found_ready and inst.status == SERVER_STATUS_STARTING:
                                # Avisa que ArkAPI carregou mas mundo ainda não está pronto
                                if any(m.lower() in line.lower() for m in _ARK_LOADING_MARKERS):
                                    self._emit_log(
                                        server_id,
                                        "[ARKLAND] Engine/ArkAPI inicializados — aguardando carregamento do mundo...",
                                        "info",
                                    )
                                if any(m.lower() in line.lower() for m in _ARK_READY_MARKERS):
                                    saw_world_marker = True

                            if inst.status == SERVER_STATUS_RUNNING and inst.online_mode != "WAN":
                                if any(m.lower() in line.lower() for m in _ARK_STEAM_MARKERS):
                                    inst.online_mode = "WAN"
                                    self._on_visibility_change(server_id, "WAN")
                                    self._emit_log(server_id, "Servidor visível publicamente (WAN/Steam).", "info")
                except Exception:
                    pass

            # ── Fallback RCON: sonda a cada 30s após 60s de espera ────────────
            if saw_world_marker and not found_ready:
                from .server_visibility import probe_a2s_info
                if probe_a2s_info(_a2s_probe_host(inst.config), inst.config.query_port, timeout=1.0):
                    found_ready = True
                    self._set_status(server_id, SERVER_STATUS_RUNNING)
                    self._emit_log(server_id, "Mundo carregado e consulta A2S respondendo.", "info")
                    _init_mode = "LAN" if self._is_lan_only(inst.config) else "WAN"
                    inst.online_mode = _init_mode
                    self._on_visibility_change(server_id, _init_mode)

            if not found_ready and inst.status == SERVER_STATUS_STARTING:
                elapsed = time.monotonic() - start
                since_last = time.monotonic() - last_rcon_check
                cfg = inst.config
                if (elapsed >= _RCON_FIRST_CHECK
                        and since_last >= _RCON_CHECK_EVERY
                        and cfg.rcon_enabled
                        and cfg.rcon_password):
                    last_rcon_check = time.monotonic()
                    try:
                        from .rcon_client import RconClient, RconError  # noqa: F401
                        _rcon = RconClient("127.0.0.1", cfg.rcon_port, cfg.rcon_password)
                        _rcon.connect()
                        _rcon.disconnect()
                        from .server_visibility import probe_a2s_info
                        if not probe_a2s_info(_a2s_probe_host(cfg), cfg.query_port, timeout=1.0):
                            raise RuntimeError("A2S ainda não responde")  # cai no except: segue para o sleep
                        found_ready = True
                        self._set_status(server_id, SERVER_STATUS_RUNNING)
                        elapsed_min = int((time.monotonic() - start) / 60)
                        self._emit_log(
                            server_id,
                            f"Servidor marcado como rodando via RCON (fallback após {elapsed_min} min — "
                            f"marcadores de log não detectados; mundo pode estar carregando).",
                            "warning",
                        )
                        _init_mode = "LAN" if self._is_lan_only(inst.config) else "WAN"
                        inst.online_mode = _init_mode
                        self._on_visibility_change(server_id, _init_mode)
                    except Exception:
                        pass  # RCON ainda não disponível — continua aguardando

            # ── Sem log desta execução ou timeout: A2S periódico promove ────────
            elapsed = time.monotonic() - start
            if (not found_ready and inst.status == SERVER_STATUS_STARTING
                    and (log_file is None or elapsed >= _STARTING_TIMEOUT)
                    and elapsed >= _RCON_FIRST_CHECK_NO_LOG
                    and time.monotonic() - last_a2s_check >= 30):
                last_a2s_check = time.monotonic()
                from .server_visibility import probe_a2s_info
                if probe_a2s_info(_a2s_probe_host(inst.config), inst.config.query_port, timeout=1.0):
                    found_ready = True
                    self._set_status(server_id, SERVER_STATUS_RUNNING)
                    self._emit_log(server_id, "Consulta A2S válida confirmou o servidor (sem marcador de log).", "info")
                    _init_mode = "LAN" if self._is_lan_only(inst.config) else "WAN"
                    inst.online_mode = _init_mode
                    self._on_visibility_change(server_id, _init_mode)
            if not found_ready and elapsed >= _STARTING_TIMEOUT and not timeout_logged:
                timeout_logged = True
                self._emit_log(
                    server_id,
                    f"Timeout de {_STARTING_TIMEOUT // 60} min: mundo/A2S não confirmado; "
                    "processo não marcado ONLINE (a verificação A2S continua a cada 30 s "
                    "enquanto o processo estiver vivo).",
                    "error",
                )

            time.sleep(_POLL_INTERVAL)

        # Depois de RUNNING, continua lendo o log para WAN e para logs do usuário
        if log_file:
            self._tail_ark_log(server_id, proc, log_file, last_size)

    def _tail_ark_log(self, server_id: str, proc: subprocess.Popen, log_file: Path, offset: int) -> None:
        """Continua lendo o arquivo de log do ARK após o servidor estar RODANDO."""
        _POLL_INTERVAL = 3
        last_size = offset
        while True:
            inst = self._instances.get(server_id)
            if not inst or inst.status not in (SERVER_STATUS_RUNNING,):
                break
            if proc.poll() is not None:
                break
            try:
                if log_file.exists():
                    size = log_file.stat().st_size
                    if size < last_size:
                        last_size = 0  # arquivo rotacionado/truncado
                    if size > last_size:
                        with open(log_file, "r", encoding="utf-8", errors="replace") as fh:
                            fh.seek(last_size)
                            new_lines = fh.read()
                        last_size = size
                        for line in new_lines.splitlines():
                            if not line.strip():
                                continue
                            inst.push_log(line)
                            self._emit_log(server_id, line, "debug")
                            if inst.online_mode != "WAN":
                                if any(m.lower() in line.lower() for m in _ARK_STEAM_MARKERS):
                                    inst.online_mode = "WAN"
                                    self._on_visibility_change(server_id, "WAN")
                                    self._emit_log(server_id, "Servidor visível publicamente (WAN/Steam).", "info")
            except Exception:
                pass
            time.sleep(_POLL_INTERVAL)

    # ── Helpers ───────────────────────────────────────────────────────────────

    @staticmethod
    def _is_lan_only(cfg: ServerConfig) -> bool:
        """Retorna True se o servidor foi configurado explicitamente como LAN.
        Um servidor ARK é LAN apenas quando ``?bIsLanMatch=True`` é passado
        nos argumentos de lançamento; caso contrário ele se registra no Steam
        automaticamente (WAN).
        """
        combined = (cfg.extra_args or "").lower()
        if "bislanmatch=true" in combined:
            return True
        # Verifica também nos params de mapa/URL gerados por build_launch_args
        try:
            full_cmd = cfg.build_launch_args().lower()
            return "bislanmatch=true" in full_cmd
        except Exception:
            return False

    def _set_status(self, server_id: str, status: str) -> None:
        inst = self._instances.get(server_id)
        if inst:
            inst.status = status
        self._on_status_change(server_id, status)
        if self._discord_notifier and inst:
            detail_parts: List[str] = []

            if status in (SERVER_STATUS_STARTING, SERVER_STATUS_RUNNING):
                if inst.config.map:
                    detail_parts.append(f"map={inst.config.map}")
                if inst.config.server_port:
                    detail_parts.append(f"port={inst.config.server_port}")

            elif status == SERVER_STATUS_STOPPED:
                uptime = inst.uptime
                if uptime and uptime != "—":
                    detail_parts.append(f"uptime={uptime}")

            elif status == SERVER_STATUS_CRASHED:
                if inst.last_crash_info:
                    detail_parts.append(f"crash={inst.last_crash_info}")

            self._discord_notifier.notify_status(
                inst.config.name or server_id, status,
                detail="\n".join(detail_parts),
            )

    def _emit_log(self, server_id: str, msg: str, level: str = "info") -> None:
        inst = self._instances.get(server_id)
        if inst:
            inst.push_log(msg)
        self._on_log(server_id, msg, level)

    def _emit_crash_details(self, server_id: str, install_dir: str) -> None:
        """Lê arquivos de crash do ARK e emite as informações diagnósticas nos logs."""
        try:
            time.sleep(1.5)  # aguarda o ARK terminar de gravar os arquivos de crash
            info = _read_crash_info(install_dir)
            archive_dir = ""
            if self._get_crash_archive_dir:
                try:
                    archive_dir = (self._get_crash_archive_dir() or "").strip()
                except Exception:
                    archive_dir = ""
            if not archive_dir:
                archive_dir = str(Path(os.environ.get("APPDATA", Path.home())) / "ARKLAND-ServerManager" / "crash_reports")
            try:
                bundle = self._archive_crash_bundle(server_id, install_dir, Path(archive_dir), info)
                self._emit_log(server_id, f"Pacote de diagnóstico salvo em: {bundle}", "info")
            except Exception as exc:
                self._emit_log(server_id, f"Não foi possível arquivar evidências do crash: {exc}", "warning")
            if info:
                # Armazena para que _set_status(crashed) possa incluir no Discord
                inst = self._instances.get(server_id)
                if inst:
                    inst.last_crash_info = info
                self._emit_log(server_id, "─── Diagnóstico de Crash ───────────────────────────────", "error")
                for line in info.splitlines():
                    level = "error" if line.startswith("**") else "warning"
                    self._emit_log(server_id, line, level)
                self._emit_log(server_id, "────────────────────────────────────────────────────────", "error")
        except Exception as exc:
            self._emit_log(server_id, f"Não foi possível ler arquivos de crash: {exc}", "debug")

    # ── Status ────────────────────────────────────────────────────────────────

    def _archive_crash_bundle(self, server_id: str, install_dir: str, archive_root: Path, info: str) -> Path:
        """Preserva evidências recentes sem mover/remover os originais do ARK."""
        import re

        inst = self._instances.get(server_id)
        now = datetime.now()
        stamp = now.strftime("%Y%m%d_%H%M%S_%f")
        safe_id = re.sub(r"[^A-Za-z0-9_.-]+", "_", server_id).strip("._") or "server"
        destination = archive_root / safe_id / stamp
        saved = Path(install_dir) / "ShooterGame" / "Saved"
        saved_roots = [saved]
        alt_name = str(getattr(getattr(inst, "config", None), "alt_save_directory_name", "") or "").strip()
        if alt_name:
            alt = saved / alt_name
            if alt != saved:
                saved_roots.append(alt)
        cutoff = now.timestamp() - 15 * 60
        copied: list[str] = []
        destination.mkdir(parents=True, exist_ok=False)

        for root_index, saved_root in enumerate(saved_roots):
            tag = "default" if root_index == 0 else "alternate"
            logs = saved_root / "Logs"
            if logs.is_dir():
                try:
                    stacks = sorted(
                        (p for p in logs.glob("*.crashstack") if p.stat().st_mtime >= cutoff),
                        key=lambda p: p.stat().st_mtime, reverse=True,
                    )
                except OSError:
                    stacks = []
                for stack in stacks[:3]:
                    target = destination / tag / "Logs" / stack.name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(stack, target)
                    copied.append(str(target.relative_to(destination)))
                    try:
                        stack_time = stack.stat().st_mtime
                        dumps = [p for p in logs.glob("Dump*.dmp") if abs(p.stat().st_mtime - stack_time) < 900]
                        if dumps:
                            dump = min(dumps, key=lambda p: abs(p.stat().st_mtime - stack_time))
                            dump_target = target.parent / dump.name
                            shutil.copy2(dump, dump_target)
                            copied.append(str(dump_target.relative_to(destination)))
                    except OSError:
                        pass

                log_file = logs / "ShooterGame.log"
                if log_file.is_file():
                    log_target = destination / tag / "Logs" / "ShooterGame.log.tail.txt"
                    log_target.parent.mkdir(parents=True, exist_ok=True)
                    with log_file.open("rb") as source:
                        source.seek(max(0, log_file.stat().st_size - 5 * 1024 * 1024))
                        log_target.write_bytes(source.read())
                    copied.append(str(log_target.relative_to(destination)))

            crashes = saved_root / "Crashes"
            if crashes.is_dir():
                try:
                    crash_dirs = sorted(
                        (p for p in crashes.iterdir() if p.is_dir() and p.stat().st_mtime >= cutoff),
                        key=lambda p: p.stat().st_mtime, reverse=True,
                    )
                except OSError:
                    crash_dirs = []
                for crash_dir in crash_dirs[:2]:
                    for pattern in ("*.dmp", "CrashContext*", "ShooterGame.log"):
                        for artifact in crash_dir.glob(pattern):
                            if artifact.is_file():
                                target = destination / tag / "Crashes" / crash_dir.name / artifact.name
                                target.parent.mkdir(parents=True, exist_ok=True)
                                shutil.copy2(artifact, target)
                                copied.append(str(target.relative_to(destination)))

        if inst:
            (destination / "arkland-server-log.txt").write_text(
                "\n".join(inst.log_buffer[-500:]), encoding="utf-8"
            )
            copied.append("arkland-server-log.txt")
        dialog_messages: list[str] = []
        try:
            from .asm_engine.asm_server_manager import _visible_ark_error_dialogs
            dialog_messages = _visible_ark_error_dialogs(install_dir)
        except Exception:
            pass
        (destination / "mensagem-da-tela-de-erro.txt").write_text(
            "\n\n---\n\n".join(dialog_messages) if dialog_messages else
            "Nenhum texto de janela foi legível no instante da captura; consulte diagnosis e ShooterGame.log.",
            encoding="utf-8",
        )
        copied.append("mensagem-da-tela-de-erro.txt")
        manifest = {
            "server_id": server_id,
            "server_name": getattr(getattr(inst, "config", None), "name", server_id),
            "captured_at": now.isoformat(timespec="seconds"),
            "process_id": getattr(inst, "pid", None),
            "diagnosis": info,
            "visible_error_dialogs": dialog_messages,
            "files": copied,
        }
        (destination / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return destination

    def is_server_running(self, server_id: str) -> bool:
        inst = self._instances.get(server_id)
        if not inst or not inst.process:
            return False
        return inst.process.poll() is None
