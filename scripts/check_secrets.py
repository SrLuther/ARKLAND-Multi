#!/usr/bin/env python3
"""check_secrets: bloqueia segredos/credenciais em commits (staged) e audita a arvore rastreada.

Uso:
    python scripts/check_secrets.py --staged            # (padrao) conteudo em stage, so linhas adicionadas
    python scripts/check_secrets.py --all               # toda a arvore rastreada (indice)
    python scripts/check_secrets.py --repo <dir> ...    # outro repositorio (testes)

Regras de seguranca da PROPRIA ferramenta:
* A saida NUNCA contem o valor do segredo: apenas ``arquivo:linha:tipo [digest]`` onde digest sao os
  4 primeiros hex do sha256 do valor (apenas para correlacionar achados).
* Fail-closed: qualquer erro ao escanear => exit 2. Achados => exit 1. Limpo => exit 0.
* Somente leitura: nao altera indice, arvore de trabalho nem historico.

Codigos de saida: 0 limpo; 1 achados bloqueantes; 2 erro interno/ambiente (fail-closed).
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import math
import re
import subprocess
import sys
from collections.abc import Iterable
from dataclasses import dataclass

MAX_BYTES = 5 * 1024 * 1024

# ---------------------------------------------------------------------------------------------
# Allowlist (versionada AQUI, no proprio script). Placeholders/valores ficticios conhecidos.
# ---------------------------------------------------------------------------------------------
PLACEHOLDER_SUBSTRINGS = (
    "fake-", "fake_", "change_me", "changeme", "change-me", "your_", "your-", "<", ">", "${", "{{",
    "placeholder", "example", "redacted", "todo", "xxxx", "****", "dummy", "not-a-secret",
    "not_a_secret", "insert", "replace", "sample", "secret-here", "key-here", "token-here", "chave", "troque", "aqui", "sua_", "sua-", "sua ",
    "seu_", "seu-", "seu ",
)
PLACEHOLDER_EXACT = frozenset({
    "", "none", "null", "true", "false", "password", "secret", "token", "apikey", "api_key",
    "test-secret", "test", "testing", "changeit", "admin", "root", "default", "unset",
})
# Fingerprints aceitos explicitamente: "caminho-glob|digest4". Use com moderacao e justificativa.
# Fixtures de teste classificadas como credenciais FICTICIAS (auditoria da fase 1.1, docs/audits/ARKLAND_SECRETS_AUDIT.md;
# revalidadas em 22/12/2026: todas em arquivos de teste, valores com forma de palavras/marcadores, nenhum com formato de token real).
# Aceitas pelo operador. Qualquer valor novo ou alterado (digest diferente) volta a bloquear.
ALLOWED_FINGERPRINTS: frozenset[str] = frozenset({
    "plugin/arkshop_web/tests/test_app.py|11dd",
    "plugin/arkshop_web/tests/test_app.py|4325",
    "plugin/arkshop_web/tests/test_app.py|4c80",
    "plugin/arkshop_web/tests/test_app.py|66b9",
    "plugin/arkshop_web/tests/test_app.py|e587",
    "plugin/arkshop_web/tests/test_audit_optimizations.py|b74c",
    "plugin/arkshop_web/tests/test_blueprint_index.py|4c58",
    "plugin/arkshop_web/tests/test_catalog_dino_audit.py|b8e9",
    "plugin/arkshop_web/tests/test_catalog_import.py|2157",
    "plugin/arkshop_web/tests/test_chat_arkland_transport.py|506b",
    "plugin/arkshop_web/tests/test_dino_lab_block_service.py|4c80",
    "plugin/arkshop_web/tests/test_external_io_guards.py|8079",
    "plugin/arkshop_web/tests/test_fase2_background_io.py|4c80",
    "plugin/arkshop_web/tests/test_group_a_contracts.py|1f69",
    "plugin/arkshop_web/tests/test_group_a_contracts.py|62af",
    "plugin/arkshop_web/tests/test_instance_lock.py|6cf5",
    "plugin/arkshop_web/tests/test_license_sku_timed_bonus.py|4c80",
    "plugin/arkshop_web/tests/test_lumo_routes.py|e81a",
    "plugin/arkshop_web/tests/test_lumo_routes.py|f3ee",
    "plugin/arkshop_web/tests/test_mp_webhook_signature.py|d4d0",
    "plugin/arkshop_web/tests/test_multi_license.py|4c80",
    "plugin/arkshop_web/tests/test_order_cancel_policy.py|4c80",
    "plugin/arkshop_web/tests/test_pending_delivery_optimizations.py|2dda",
    "plugin/arkshop_web/tests/test_rcon_reload_all_maps.py|3838",
    "plugin/arkshop_web/tests/test_resource_vitrine.py|4c80",
    "plugin/arkshop_web/tests/test_seasonland_delivery_reliability.py|4c80",
    "plugin/arkshop_web/tests/test_server_connect.py|62af",
    "plugin/arkshop_web/tests/test_ticket_discord.py|1412",
    "plugin/arkshop_web/tests/test_ticket_discord.py|8b7d",
    "plugin/arkshop_web/tests/test_ticket_discord.py|df27",
    "tests/_diag_synth.py|2716",
    "tests/_diag_synth.py|2e2c",
    "tests/_diag_synth.py|4165",
    "tests/_diag_synth.py|9485",
    "tests/_diag_synth.py|bcbe",
    "tests/_diag_synth.py|f191",
    "tests/isolation/test_check_secrets.py|03d1",
    "tests/test_asm_change_history.py|1617",
    "tests/test_asm_change_history.py|ab60",
    "tests/test_asm_change_history.py|b8b9",
    "tests/test_chatarkland_deploy.py|d101",
    "tests/test_desktop_catalog_keeps_configured.py|22bc",
    "tests/test_diag_doctor.py|99f7",
    "tests/test_diag_logging.py|ad5d",
    "tests/test_diag_redact.py|2240",
    "tests/test_diag_redact.py|720b",
    "tests/test_diag_redact.py|8cff",
    "tests/test_diag_redact.py|999b",
    "tests/test_diag_redact.py|c4e2",
    "tests/test_diag_redact.py|dbbf",
    "tests/test_diag_redact.py|e11d",
    "tests/test_diag_sender.py|bcbe",
    "tests/test_discord_bot_cogs.py|dcc4",
    "tests/test_discord_bot_runner.py|dcc4",
    "tests/test_obobonic_bot.py|8aa5",
    "tests/test_obobonic_bot.py|9505",
    "tests/test_obobonic_bot.py|bae2",
    "tests/test_obobonic_bot.py|dcc4",
    "tests/test_obobonic_bot.py|fdb7",
    "tests/test_obobonic_panel_persistence.py|dcc4",
    "tests/test_register_arkshop_servers.py|85db",
    "tests/test_remote_agent_asm.py|4c5d",
    "tests/test_remote_agent_asm.py|930b",
    "tests/test_shop_connectivity.py|3a0a",
    "tests/test_shop_connectivity.py|4eb5",
    "tests/test_shop_connectivity.py|62af",
    "tests/test_tek_migration_preview.py|d347",
    "tests/test_windows_startup_preference.py|4c5d",
})

# Caminhos PROTEGIDOS: configuracao operacional real / material de segredo. Conteudo staged
# precisa ser TEMPLATE (todo valor sensivel vazio/placeholder).
PROTECTED_GLOBS = (
    "*/bin/config.json", "*/configs/config.json", "*/config/config.json", "config.json", "*/config.json",
    "cloud_credentials*.json", "*/cloud_credentials*.json", ".env", ".env.*", "*/.env", "*/.env.*",
    "*/secrets*.json", "secrets*.json", "*/credentials*.json", "credentials*.json", "*.pem", "*.pfx",
    "*.ppk", "*.p12", "*/id_rsa*", "id_rsa*", "*/id_ed25519*", "id_ed25519*", "*.keystore",
    "*/server_credentials*", "*.rcon", "*/rcon*.json",
)
PROTECTED_TEMPLATE_SUFFIXES = (".example", ".template", ".sample", ".dist", ".tpl")
KEY_FILE_GLOBS = ("*.pem", "*.pfx", "*.ppk", "*.p12", "*/id_rsa*", "id_rsa*", "*/id_ed25519*",
                  "id_ed25519*", "*.keystore")
# Nomes que NUNCA devem ser versionados (copias/backups de configuracao com credenciais, cofres, arquivos de
# credenciais de ferramentas). Bloqueiam mesmo se o conteudo parecer inofensivo (nao ha template valido).
BLOCKED_NAME_GLOBS = (
    "*.bak.config.json", "*config*.bak", "*config*.json.bak*", "*config*.json.old", "*config*.json.orig",
    "*credentials*.bak", "*credentials*.old", "*.kdbx", ".netrc", "*/.netrc", ".git-credentials",
    "*/.git-credentials", "*.htpasswd", "*/ARKLAND-recovery-backups/*", "ARKLAND-recovery-backups/*",
)
SKIP_GLOBS = ("node_modules/*", "*/node_modules/*", "*.lock", "package-lock.json", "*/package-lock.json",
              "*.min.js", "tools/_*.html", "*.map", "*.svg", "*.png", "*.jpg", "*.ico", "*.pub")

# ---------------------------------------------------------------------------------------------
# Detectores
# ---------------------------------------------------------------------------------------------
_KW = (r"api[_-]?key|webapikey|access[_-]?key|secret|token|passw(?:or)?d|pwd|rcon[_-]?pass(?:word)?|"
       r"private[_-]?key|client[_-]?secret|auth[_-]?key|bearer")
# nome da chave NAO pode terminar em sufixos que indicam metadado (…_file, …_path, …_env, …_url, …_name)
_KEYWORD_ASSIGN = re.compile(
    r"""(?ix)
    ["']?(?P<key>[A-Za-z0-9_.\-]*(?:%s)[A-Za-z0-9_.\-]*)["']?
    \s*[:=]\s*
    (?:"(?P<dq>[^"\r\n]*)"|'(?P<sq>[^'\r\n]*)')
    """ % _KW)
_ENV_ASSIGN = re.compile(r"(?im)^\s*(?P<key>[A-Z0-9_]*(?:%s)[A-Z0-9_]*)\s*=\s*(?P<val>[^\s#'\"]+)\s*$" % _KW)
_BENIGN_KEY_SUFFIX = re.compile(r"(?i)(file|path|env|url|name|label|hint|field|count|ttl|expires?|"
                                r"required|enabled|length|type|header|prompt|mask|id)$")

_PATTERNS: tuple[tuple[str, re.Pattern[str], int], ...] = (
    ("nvidia-api-key", re.compile(r"nvapi-[A-Za-z0-9_\-]{20,}"), 0),
    ("openai-style-key", re.compile(r"\bsk-(?:proj-|live-|test-)?[A-Za-z0-9_\-]{20,}"), 0),
    ("discord-token", re.compile(r"\b[MNO][A-Za-z\d_\-]{23,25}\.[A-Za-z\d_\-]{6}\.[A-Za-z\d_\-]{27,38}\b"), 0),
    ("discord-webhook", re.compile(r"discord(?:app)?\.com/api/webhooks/\d{6,}/[A-Za-z0-9_\-]{20,}"), 0),
    ("github-token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}"), 0),
    ("aws-access-key", re.compile(r"\bAKIA[0-9A-Z]{16}\b"), 0),
    ("google-api-key", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b"), 0),
    ("slack-token", re.compile(r"\bxox[baprs]-[A-Za-z0-9\-]{10,}"), 0),
    ("private-key-block", re.compile(r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY(?: BLOCK)?-----"), 0),
    ("conn-string-password",
     re.compile(r"\b[A-Za-z][A-Za-z0-9+.\-]*://[^\s:/@'\"<>{}$]+:(?P<v>[^\s@'\"/<>{}$]+)@[^\s'\"<>]+"), 1),
    ("conn-string-password",
     re.compile(r"(?i)\b(?:pwd|password)\s*=\s*(?P<v>[A-Za-z0-9_!@#%^&*+=\-]{6,})\s*;"), 1),
)


@dataclass(frozen=True)
class Finding:
    """Achado sem o valor: apenas local, tipo e digest curto."""
    path: str
    line: int
    kind: str
    digest: str

    def render(self) -> str:
        return f"{self.path}:{self.line}:{self.kind} [{self.digest}]"


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8", "replace")).hexdigest()[:4]


def is_placeholder(value: str) -> bool:
    """True se o valor e vazio/placeholder/ficticio conhecido."""
    v = value.strip()
    low = v.lower()
    if low in PLACEHOLDER_EXACT:
        return True
    if any(s in low for s in PLACEHOLDER_SUBSTRINGS):
        return True
    if len(set(v)) <= 2:  # "aaaaaa", "000000"
        return True
    return False


def _looks_secret(value: str) -> bool:
    """Heuristica para valores de atribuicao por palavra-chave (reduz falso positivo)."""
    v = value.strip()
    if len(v) < 6 or is_placeholder(v) or " " in v or "\\" in v:
        return False
    if v.startswith(("http://", "https://", "/", "./", "\\", "%", "$", "@", "self.", "os.", "request.")):
        return False
    if "(" in v and ("." in v or ")" in v):  # expressao de codigo, nao literal
        return False
    has_digit = any(c.isdigit() for c in v)
    has_alpha = any(c.isalpha() for c in v)
    mixed = any(c.islower() for c in v) and any(c.isupper() for c in v)
    sym = any(c in "!@#$%^&*-_+=/" for c in v)
    if len(v) < 8:
        return has_digit and has_alpha
    # identificadores puros em snake/camel sem digitos (nomes de campo) nao sao segredos
    if re.fullmatch(r"[A-Za-z_][A-Za-z_.]*", v) and not mixed or re.fullmatch(r"[a-z_]+(\.[a-z_]+)*", v):
        return False
    return has_digit or mixed or sym or _entropy(v) > 3.5


_STRONG_KEY = re.compile(r"(?i)(webapikey|api[_-]?key|secret|token|passw(?:or)?d|pwd|private[_-]?key)$")


def _opaque_alpha_secret(key: str, value: str) -> bool:
    """Valor longo, so letras, em chave forte (ex.: WebApiKey de 31 letras minusculas).

    ``_looks_secret`` descarta valores so-letras como "nomes de campo"; isso deixava passar chaves opacas
    alfabeticas (lacuna encontrada na auditoria da Fase 1.1). Aqui exigimos chave de segredo explicita,
    comprimento >= 20 e entropia >= 3.2 para manter baixo o falso positivo.
    """
    v = value.strip()
    return (bool(_STRONG_KEY.search(key)) and len(v) >= 20 and v.isalpha() and not is_placeholder(v)
            and _entropy(v) >= 3.2)


def _entropy(s: str) -> float:
    if not s:
        return 0.0
    freq = {c: s.count(c) for c in set(s)}
    return -sum(n / len(s) * math.log2(n / len(s)) for n in freq.values())


def _matches(path: str, globs: Iterable[str]) -> bool:
    p = path.replace("\\", "/").lower()  # sem diferenciar maiusculas (Windows/POSIX se comportam igual)
    return any(fnmatch.fnmatchcase(p, g.lower()) or fnmatch.fnmatchcase(p.rsplit("/", 1)[-1], g.lower()) for g in globs)


def is_protected(path: str) -> bool:
    """True para configs operacionais reais/segredos (exigem conteudo template)."""
    p = path.replace("\\", "/")
    if p.lower().endswith(PROTECTED_TEMPLATE_SUFFIXES):
        return False
    return _matches(p, PROTECTED_GLOBS)


def scan_text(path: str, text: str, only_lines: set[int] | None = None) -> list[Finding]:
    """Escaneia texto; ``only_lines`` restringe a linhas (1-based) adicionadas."""
    out: list[Finding] = []
    seen: set[tuple[int, str, str]] = set()
    is_env = path.replace("\\", "/").rsplit("/", 1)[-1].startswith(".env")

    def add(line_no: int, kind: str, value: str) -> None:
        d = _digest(value)
        if (line_no, kind, d) in seen:
            return
        if f"{path}|{d}" in ALLOWED_FINGERPRINTS or any(
                fnmatch.fnmatch(path, fp.split("|")[0]) and fp.endswith("|" + d) for fp in ALLOWED_FINGERPRINTS):
            return
        seen.add((line_no, kind, d))
        out.append(Finding(path, line_no, kind, d))

    for no, line in enumerate(text.splitlines(), 1):
        if only_lines is not None and no not in only_lines:
            continue
        if len(line) > 20000:
            line = line[:20000]
        for kind, rx, grp in _PATTERNS:
            for m in rx.finditer(line):
                val = m.group(grp) if grp else m.group(0)
                if kind == "conn-string-password" and (is_placeholder(val) or not _looks_secret(val)):
                    continue
                if kind != "private-key-block" and kind != "conn-string-password" and is_placeholder(val):
                    continue
                add(no, kind, val)
        for m in _KEYWORD_ASSIGN.finditer(line):
            key = m.group("key")
            val = m.group("dq") if m.group("dq") is not None else m.group("sq")
            if _BENIGN_KEY_SUFFIX.search(key) and not re.search(r"(?i)(passw|secret|token|key)$", key):
                continue
            if _looks_secret(val) or _opaque_alpha_secret(key, val):
                add(no, "secret-assignment", val)
        if is_env:
            for m in _ENV_ASSIGN.finditer(line):
                if _looks_secret(m.group("val")):
                    add(no, "env-secret", m.group("val"))
    return out


def scan_protected(path: str, text: str) -> list[Finding]:
    """Protegidos: alem dos detectores, QUALQUER valor sensivel nao-placeholder bloqueia."""
    out = scan_text(path, text)
    seen = {(f.line, f.digest) for f in out}
    for no, line in enumerate(text.splitlines(), 1):
        for m in _KEYWORD_ASSIGN.finditer(line):
            key, val = m.group("key"), (m.group("dq") if m.group("dq") is not None else m.group("sq"))
            if re.search(r"(?i)(passw|pwd|secret|token|api[_-]?key|webapikey|private)", key) \
                    and val.strip() and not is_placeholder(val):
                d = _digest(val)
                if (no, d) not in seen:
                    seen.add((no, d))
                    out.append(Finding(path, no, "protected-nonplaceholder", d))
    return out


# ---------------------------------------------------------------------------------------------
# Git (somente leitura)
# ---------------------------------------------------------------------------------------------
class ScanError(RuntimeError):
    """Erro de ambiente/escaneamento (fail-closed => exit 2)."""


def _git(repo: str, *args: str, input_bytes: bytes | None = None) -> bytes:
    try:
        r = subprocess.run(["git", "-C", repo, *args], input=input_bytes, capture_output=True, timeout=300)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ScanError(f"git indisponivel: {type(exc).__name__}") from exc
    if r.returncode != 0:
        raise ScanError(f"git {args[0]} falhou (rc={r.returncode})")
    return r.stdout


def _nul_list(b: bytes) -> list[str]:
    return [x.decode("utf-8", "surrogateescape") for x in b.split(b"\0") if x]


def _blobs(repo: str, paths: list[str]) -> dict[str, bytes | None]:
    """Le blobs do INDICE via cat-file --batch (None = ausente)."""
    if not paths:
        return {}
    req = "".join(f":{p}\n" for p in paths).encode("utf-8", "surrogateescape")
    data = _git(repo, "cat-file", "--batch", input_bytes=req)
    res: dict[str, bytes | None] = {}
    pos = 0
    for p in paths:
        nl = data.index(b"\n", pos)
        header = data[pos:nl].decode()
        pos = nl + 1
        if header.endswith("missing"):
            res[p] = None
            continue
        parts = header.split()
        if len(parts) == 2 and parts[1] == "submodule":  # gitlink: sem conteudo a escanear
            res[p] = b""
            continue
        if len(parts) != 3:
            raise ScanError("resposta inesperada do git cat-file")
        size = int(parts[2])
        res[p] = data[pos:pos + size]
        pos += size + 1
    return res


def _added_lines(repo: str, path: str) -> set[int] | None:
    diff = _git(repo, "diff", "--cached", "-U0", "--no-color", "--no-ext-diff", "--", path).decode("utf-8", "replace")
    lines: set[int] = set()
    for m in re.finditer(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", diff, re.MULTILINE):
        start, cnt = int(m.group(1)), int(m.group(2)) if m.group(2) is not None else 1
        lines.update(range(start, start + cnt))
    return lines


def _is_binary(b: bytes) -> bool:
    return b"\0" in b[:8000]


def run(repo: str, mode: str) -> tuple[list[Finding], list[str], int]:
    """Executa o escaneamento. Retorna (achados, alertas, arquivos_binarios_ou_grandes_ignorados)."""
    _git(repo, "rev-parse", "--git-dir")
    if mode == "staged":
        paths = _nul_list(_git(repo, "diff", "--cached", "--name-only", "-z", "--diff-filter=ACMR"))
    else:
        paths = _nul_list(_git(repo, "ls-files", "-z"))
    findings: list[Finding] = []
    skipped = 0
    blobs = _blobs(repo, [p for p in paths if not _matches(p, SKIP_GLOBS)])
    for p in paths:
        if _matches(p, BLOCKED_NAME_GLOBS):
            findings.append(Finding(p, 0, "sensitive-filename", _digest(p)))
            continue
        if _matches(p, KEY_FILE_GLOBS) and not p.lower().endswith(PROTECTED_TEMPLATE_SUFFIXES):
            findings.append(Finding(p, 0, "protected-key-file", _digest(p)))
            continue
        if p not in blobs:
            continue
        data = blobs[p]
        if data is None:
            raise ScanError(f"blob ausente no indice: {p}")
        if len(data) > MAX_BYTES or _is_binary(data):
            skipped += 1
            if is_protected(p) and len(data) > 0:
                findings.append(Finding(p, 0, "protected-unscannable", _digest(p)))
            continue
        text = data.decode("utf-8", "replace")
        if is_protected(p):
            findings.extend(scan_protected(p, text))
        else:
            only = _added_lines(repo, p) if mode == "staged" else None
            findings.extend(scan_text(p, text, only))
    alerts: list[str] = []
    try:
        ignored = _nul_list(_git(repo, "ls-files", "-ci", "--exclude-standard", "-z"))
    except ScanError:
        raise
    scope = set(paths) if mode == "staged" else None
    added = set(_nul_list(_git(repo, "diff", "--cached", "--name-only", "-z", "--diff-filter=A"))) if scope is not None else set()
    for p in ignored:
        if _matches(p, SKIP_GLOBS):
            continue
        if p in added and (is_protected(p) or _matches(p, KEY_FILE_GLOBS)):
            # `git add -f` de arquivo sensivel que o .gitignore protegia: bloqueia (novo commit com credencial)
            findings.append(Finding(p, 0, "forced-add-ignored-sensitive", _digest(p)))
        if scope is None or p in scope:
            alerts.append(f"{p}: rastreado mas casa .gitignore (o .gitignore NAO protege arquivos ja rastreados)")
    return findings, alerts, skipped


def main(argv: list[str] | None = None) -> int:
    """CLI. Exit 0 limpo, 1 achados, 2 erro (fail-closed)."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--staged", action="store_true", help="escaneia o que esta em stage (padrao)")
    g.add_argument("--all", action="store_true", help="escaneia toda a arvore rastreada")
    ap.add_argument("--repo", default=".", help="repositorio git (padrao: cwd)")
    ap.add_argument("--fail-on-tracked-ignored", action="store_true",
                    help="trata arquivos rastreados que casam .gitignore como erro")
    ns = ap.parse_args(argv)
    mode = "all" if ns.all else "staged"
    try:
        findings, alerts, skipped = run(ns.repo, mode)
    except ScanError as exc:
        print(f"check_secrets: ERRO (fail-closed): {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # fail-closed: nunca "passar por padrao"
        print(f"check_secrets: ERRO inesperado (fail-closed): {type(exc).__name__}", file=sys.stderr)
        return 2
    for f in sorted(findings, key=lambda x: (x.path, x.line, x.kind)):
        print(f.render())
    for a in alerts:
        print(f"ALERTA tracked-but-ignored: {a}", file=sys.stderr)
    print(f"check_secrets[{mode}]: {len(findings)} achado(s); {len(alerts)} alerta(s) de rastreado+ignorado; "
          f"{skipped} arquivo(s) binario/grande nao escaneado(s)", file=sys.stderr)
    if findings:
        print("BLOQUEADO: remova/substitua por placeholder (ex.: FAKE-NOT-A-SECRET-0001) ou use variavel de "
              "ambiente. Valores nunca sao exibidos.", file=sys.stderr)
        return 1
    if alerts and ns.fail_on_tracked_ignored:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
