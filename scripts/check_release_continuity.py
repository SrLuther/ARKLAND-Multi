#!/usr/bin/env python3
"""Verificador de continuidade de release do ARKLAND (somente leitura, FAIL-CLOSED).

Garante que uma nova linha de release nao regrida/omita historico ja publicado.
Nunca executa merge/rebase/push/commit/checkout. Por padrao nunca faz fetch;
a flag explicita ``--allow-fetch`` executa apenas ``git fetch <remote>``.
``--verify-remote`` usa ``git ls-remote`` (leitura remota, sem alterar o repo).

Modos:
  release   todas as verificacoes (a)-(g) e arvore limpa.
  ci        ancestralidade + versao unica (sem exigir arvore limpa).
  pre-push  le stdin do hook git (local_ref local_sha remote_ref remote_sha).
  audit     relatorio historico (duplicidades de versao, tags x version.json); NAO e gate (so avisos).
  Em release o frescor da ref remota e provado por 'git ls-remote' (obrigatorio; falha => BLOQUEIO).
  --offline: nenhum acesso ao remoto; em release a prova de frescor e impossivel => BLOQUEIO (CONT-A06).
  Sem --offline, so ha contato com remoto em CAMINHO LOCAL; remoto de rede exige --allow-network-remote (CONT-A07).

Saida: 0 = liberado; 1 = BLOQUEADO; 2 = erro de uso/interno (tambem bloqueia).
Qualquer excecao inesperada, ref ausente ou falta de evidencia => exit != 0.

AVISO: o hook local (.githooks/pre-push) NAO e protecao suficiente contra
sobrescrita remota: pode ser contornado com ``git push --no-verify`` e nao
protege outras maquinas. A protecao real depende de regras no GitHub
(ver docs/audits/GITHUB_MAIN_PROTECTION_PROPOSAL.md).
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Optional

ZERO_SHA = "0" * 40
SEMVER_TAG = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")
DEFAULT_EXCEPTIONS = "docs/audits/continuity_known_exceptions.json"
DEFAULT_MAX_REF_AGE_HOURS = 24.0
# Diretorios de build/artefatos cujos arquivos nao rastreados sao ignorados (e).
BUILD_DIRS = frozenset(
    {
        "bin", "obj", "build", "dist", "installer", "__pycache__", "node_modules",
        ".pytest_cache", ".mypy_cache", ".ruff_cache", ".venv", "venv",
        ".python", ".python-full", ".local",
    }
)
DOC_SUFFIXES = (".md", ".txt", ".rst")

# Codigos de erro estaveis.
E = {
    "REMOTE_MISSING": "CONT-A01",
    "REF_MISSING": "CONT-A02",
    "REF_STALE": "CONT-A03",
    "REMOTE_MISMATCH": "CONT-A04",
    "FETCH_FAILED": "CONT-A05",
    "OFFLINE_NO_PROOF": "CONT-A06",
    "REMOTE_NOT_LOCAL": "CONT-A07",
    "HEAD_NOT_DESCENDANT": "CONT-B01",
    "TAG_NOT_ANCESTOR": "CONT-B02",
    "MAIN_BEHIND_LAST_TAG": "CONT-B03",
    "TAG_PIN_MISMATCH": "CONT-B04",
    "HEAD_UNRESOLVED": "CONT-B05",
    "DIVERGENT_BRANCH": "CONT-C01",
    "VERSION_UNREADABLE": "CONT-D01",
    "VERSION_INCONSISTENT": "CONT-D02",
    "VERSION_TAG_OTHER_COMMIT": "CONT-D03",
    "VERSION_IN_CHANGELOG": "CONT-D04",
    "DIRTY_TRACKED": "CONT-E01",
    "UNTRACKED": "CONT-E02",
    "OP_IN_PROGRESS": "CONT-F01",
    "AGENT_LOCK": "CONT-G01",
    "PUSH_NON_FF": "CONT-P01",
    "PUSH_DELETE": "CONT-P02",
    "PUSH_PROTECTED_NOT_DESC": "CONT-P03",
    "PUSH_TAG_OVERWRITE": "CONT-P04",
    "PUSH_BAD_INPUT": "CONT-P05",
    "PUSH_NO_TRACKING": "CONT-P06",
    "EXCEPTIONS_INVALID": "CONT-X01",
    "INTERNAL": "CONT-Z99",
}


@dataclass
class Finding:
    """Um achado do verificador."""

    code: str
    check: str
    message: str
    severity: str = "block"  # block | warn | info


@dataclass
class Report:
    """Resultado agregado."""

    mode: str
    repo: str
    findings: list[Finding] = field(default_factory=list)
    passed_checks: list[str] = field(default_factory=list)

    def add(self, code: str, check: str, message: str, severity: str = "block") -> None:
        self.findings.append(Finding(code, check, message, severity))

    @property
    def blocked(self) -> bool:
        return any(f.severity == "block" for f in self.findings)

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "repo": self.repo,
            "ok": not self.blocked,
            "findings": [asdict(f) for f in self.findings],
            "passed_checks": self.passed_checks,
        }


class GitError(RuntimeError):
    """Falha ao executar git (tratada como falta de evidencia => bloqueio)."""


class Git:
    """Wrapper somente-leitura sobre o executavel git."""

    def __init__(self, repo: Path) -> None:
        self.repo = repo
        self.env = dict(os.environ)
        self.env["GIT_OPTIONAL_LOCKS"] = "0"
        self.env["GIT_TERMINAL_PROMPT"] = "0"

    def run(self, *args: str, check: bool = True, stdin: Optional[str] = None) -> subprocess.CompletedProcess[str]:
        try:
            proc = subprocess.run(
                ["git", "-C", str(self.repo), *args],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                env=self.env, input=stdin, timeout=300, check=False,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise GitError(f"git {' '.join(args)}: {exc}") from exc
        if check and proc.returncode != 0:
            raise GitError(f"git {' '.join(args)} falhou (rc={proc.returncode}): {proc.stderr.strip()[:300]}")
        return proc

    def out(self, *args: str) -> str:
        return self.run(*args).stdout.strip()

    def rev(self, ref: str) -> Optional[str]:
        p = self.run("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}", check=False)
        s = p.stdout.strip()
        return s if p.returncode == 0 and re.fullmatch(r"[0-9a-f]{40}", s) else None

    def is_ancestor(self, anc: str, desc: str) -> bool:
        """True/False; qualquer erro (objeto ausente) levanta GitError => bloqueio."""
        p = self.run("merge-base", "--is-ancestor", anc, desc, check=False)
        if p.returncode == 0:
            return True
        if p.returncode == 1:
            return False
        raise GitError(f"merge-base --is-ancestor {anc} {desc}: {p.stderr.strip()[:200]}")

    def git_path(self, name: str) -> Path:
        p = Path(self.out("rev-parse", "--git-path", name))
        return p if p.is_absolute() else self.repo / p

    def toplevel(self) -> Path:
        return Path(self.out("rev-parse", "--show-toplevel"))


# --------------------------------------------------------------------------- helpers
def semver_key(tag: str) -> Optional[tuple[int, int, int]]:
    m = SEMVER_TAG.match(tag)
    return (int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None


def _require_explicit(item: dict[str, Any], label: str, date_re: "re.Pattern[str]") -> None:
    """Toda excecao precisa ser explicita: datada (YYYY-MM-DD) e justificada (note/justification)."""
    if not date_re.fullmatch(str(item.get("date", ""))):
        raise GitError(f"excecoes: {label} exige 'date' (YYYY-MM-DD)")
    just = item.get("justification") or item.get("note")
    if not (isinstance(just, str) and len(just.strip()) >= 10):
        raise GitError(f"excecoes: {label} exige 'justification'/'note' (>= 10 caracteres)")


def load_exceptions(path: Optional[Path], required: bool) -> dict[str, Any]:
    """Carrega excecoes documentadas. Ausente => vazio; malformado => GitError (fail-closed)."""
    empty: dict[str, Any] = {"tag_pins": [], "branch_exceptions": [], "known_gaps": []}
    if path is None or not path.is_file():
        if required:
            raise GitError(f"arquivo de excecoes exigido nao encontrado: {path}")
        return empty
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise GitError(f"arquivo de excecoes ilegivel/invalido ({path}): {exc}") from exc
    if not isinstance(data, dict):
        raise GitError("arquivo de excecoes deve ser um objeto JSON")
    for key in ("tag_pins", "branch_exceptions", "known_gaps"):
        val = data.get(key, [])
        if not isinstance(val, list):
            raise GitError(f"excecoes: '{key}' deve ser lista")
        data[key] = val
    date_re = re.compile(r"\d{4}-\d{2}-\d{2}")
    for item in data["tag_pins"]:
        if not (isinstance(item, dict) and isinstance(item.get("tag"), str) and re.fullmatch(r"[0-9a-f]{40}", str(item.get("sha", "")))):
            raise GitError("excecoes: tag_pins exige {tag, sha(40 hex)}")
        _require_explicit(item, f"tag_pins[{item.get('tag')}]", date_re)
        if item.get("ancestry_exempt") not in (None, True, False):
            raise GitError(f"excecoes: tag_pins[{item.get('tag')}].ancestry_exempt deve ser booleano")
    for item in data["branch_exceptions"]:
        if not (isinstance(item, dict) and isinstance(item.get("ref"), str) and re.fullmatch(r"[0-9a-f]{40}", str(item.get("sha", "")))):
            raise GitError("excecoes: branch_exceptions exige {ref, sha(40 hex)}")
        _require_explicit(item, f"branch_exceptions[{item.get('ref')}]", date_re)
    for item in data["known_gaps"]:
        if not (isinstance(item, dict) and isinstance(item.get("id"), str) and isinstance(item.get("description"), str)):
            raise GitError("excecoes: known_gaps exige {id, description} (somente documental; nunca relaxa verificacoes)")
    return data


def read_versions(repo: Path) -> dict[str, str]:
    """Le a versao pretendida de src/version.py, version.json e setup.iss."""
    out: dict[str, str] = {}
    try:
        txt = (repo / "src" / "version.py").read_text(encoding="utf-8")
        m = re.search(r'^APP_VERSION\s*(?::\s*str)?\s*=\s*["\']([^"\']+)["\']', txt, re.M)
        if m:
            out["src/version.py"] = m.group(1)
        jv = json.loads((repo / "version.json").read_text(encoding="utf-8"))
        if isinstance(jv, dict) and isinstance(jv.get("version"), str):
            out["version.json"] = jv["version"]
        iss = (repo / "setup.iss").read_text(encoding="utf-8", errors="replace")
        m = re.search(r'^#define\s+ReleaseVersion\s+"([^"]+)"', iss, re.M)
        if m:
            out["setup.iss"] = m.group(1)
    except (OSError, ValueError) as exc:
        raise GitError(f"leitura de versao falhou: {exc}") from exc
    return out


def remote_tracking_age_hours(git: Git, remote: str, ref: str) -> Optional[float]:
    """Idade (horas) da evidencia mais recente de fetch: FETCH_HEAD, ref solta ou packed-refs."""
    candidates: list[Path] = []
    try:
        common = Path(git.out("rev-parse", "--git-common-dir"))
        common = common if common.is_absolute() else git.repo / common
    except GitError:
        return None
    candidates.append(common / "FETCH_HEAD")
    candidates.append(common / "refs" / "remotes" / remote / ref)
    candidates.append(common / "packed-refs")
    mt = [p.stat().st_mtime for p in candidates if p.is_file()]
    if not mt:
        return None
    return max(0.0, (time.time() - max(mt)) / 3600.0)


# --------------------------------------------------------------------------- checks
_URL_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://")
_WIN_DRIVE = re.compile(r"^[A-Za-z]:[\\/]")
_SCP_LIKE = re.compile(r"^[^/\\:@]+@[^/\\:]+:|^[^/\\:]{2,}:[^/\\]")


def is_local_remote_url(url: str) -> bool:
    """True somente para remoto em caminho local do sistema de arquivos (ou file://): nenhum acesso de rede."""
    url = url.strip()
    if not url:
        return False
    if url.lower().startswith("file://"):
        return True
    if _URL_SCHEME.match(url):
        return False  # http(s)://, ssh://, git://, ftp://...
    if _WIN_DRIVE.match(url) or url.startswith(("/", "\\", ".")):
        return True
    return not _SCP_LIKE.match(url)  # 'user@host:path' / 'host:path' => rede


def check_remote_ref(git: Git, rep: Report, remote: str, branch: str, max_age_h: float,
                     allow_fetch: bool, verify_remote: bool, offline: bool = False,
                     allow_network_remote: bool = False) -> Optional[str]:
    """(a) Existencia e frescor da ref remota. Retorna o SHA da ref ou None.

    ``offline``: nenhuma operacao toca o remoto (nem fetch nem ls-remote). Se o chamador exige prova de
    frescor (``verify_remote``), a prova e IMPOSSIVEL => bloqueio (fail-closed). Sem ``offline``, so se
    contacta remoto cujo URL seja caminho local; remoto de rede exige ``allow_network_remote`` explicito.
    """
    name = "a:remote-ref"
    remotes = git.run("remote", check=False).stdout.split()
    if remote not in remotes:
        rep.add(E["REMOTE_MISSING"], name, f"remoto '{remote}' nao configurado; nao ha evidencia de linha de referencia.")
        return None
    if offline:
        if allow_fetch:
            rep.add(E["OFFLINE_NO_PROOF"], name, "--offline e --allow-fetch sao incompativeis (nenhum acesso ao remoto).")
            allow_fetch = False
        if verify_remote:
            rep.add(E["OFFLINE_NO_PROOF"], name,
                    "modo offline: o frescor da ref remota NAO pode ser provado (sem ls-remote); release/prova remota bloqueada (fail-closed).")
            verify_remote = False
    elif allow_fetch or verify_remote:
        url = git.run("remote", "get-url", remote, check=False).stdout.strip()
        if not allow_network_remote and not is_local_remote_url(url):
            rep.add(E["REMOTE_NOT_LOCAL"], name,
                    f"remoto '{remote}' nao e um caminho local; acesso de rede recusado (use --allow-network-remote com autorizacao expressa do operador, ou --offline).")
            allow_fetch = False
            verify_remote = False
    if allow_fetch:
        p = git.run("fetch", remote, check=False)
        if p.returncode != 0:
            rep.add(E["FETCH_FAILED"], name, f"git fetch {remote} falhou: {p.stderr.strip()[:200]}")
    sha = git.rev(f"refs/remotes/{remote}/{branch}")
    if sha is None:
        rep.add(E["REF_MISSING"], name,
                f"ref remota {remote}/{branch} ausente. Rode manualmente 'git fetch {remote}' e repita (o verificador nao faz fetch).")
        return None
    age = remote_tracking_age_hours(git, remote, branch)
    if age is None:
        rep.add(E["REF_STALE"], name, f"sem evidencia de idade do fetch para {remote}/{branch} (FETCH_HEAD/ref ausentes). Rode 'git fetch {remote}'.")
    elif age > max_age_h:
        rep.add(E["REF_STALE"], name, f"{remote}/{branch} pode estar desatualizada: ultimo fetch ha {age:.1f}h (limite {max_age_h:g}h). Rode 'git fetch {remote}' manualmente.")
    if verify_remote:
        p = git.run("ls-remote", remote, f"refs/heads/{branch}", check=False)
        line = p.stdout.strip().split()
        if p.returncode != 0 or not line:
            rep.add(E["REMOTE_MISMATCH"], name, f"ls-remote {remote} falhou/sem resposta para {branch}: nao foi possivel provar frescor.")
        elif line[0] != sha:
            rep.add(E["REMOTE_MISMATCH"], name, f"ref local {remote}/{branch}={sha[:8]} difere do remoto real {line[0][:8]}. Rode 'git fetch {remote}'.")
    if not any(f.check == name and f.severity == "block" for f in rep.findings):
        rep.passed_checks.append(name)
    return sha


def check_ancestry(git: Git, rep: Report, remote: str, branch: str, remote_sha: str, head: str,
                   exc: dict[str, Any]) -> None:
    """(b) HEAD descende de origin/main; main descende da ultima tag; tags semver sao ancestrais de HEAD."""
    name = "b:ancestry"
    before = len(rep.findings)
    if not git.is_ancestor(remote_sha, head):
        rep.add(E["HEAD_NOT_DESCENDANT"], name,
                f"HEAD {head[:8]} NAO descende de {remote}/{branch} {remote_sha[:8]}: a nova linha omitiria commits ja publicados.")
    pins = {p["tag"]: p for p in exc["tag_pins"]}
    # Pin apenas FIXA o SHA (deteccao de tag movida). So isenta a checagem de ancestralidade se
    # a entrada declarar 'ancestry_exempt': true (explicita, datada e justificada).
    exempt = {t for t, p in pins.items() if p.get("ancestry_exempt") is True}
    for t in sorted(exempt):
        rep.add(E["TAG_NOT_ANCESTOR"], name, f"tag {t} isenta de ancestralidade por excecao explicita de {pins[t]['date']}.", "info")
    tags = [t for t in git.out("tag", "--list").splitlines() if semver_key(t)]
    for t, pin in pins.items():
        cur = git.rev(f"refs/tags/{t}")
        if cur is not None and cur != pin["sha"]:
            rep.add(E["TAG_PIN_MISMATCH"], name, f"tag {t} aponta {cur[:8]} mas a excecao documentada fixa {pin['sha'][:8]}: tag foi movida/recriada.")
    if tags:
        # a tag que ja aponta o proprio HEAD (release em curso) nao conta como 'ultima tag publicada'
        prior = [t for t in tags if git.rev(f"refs/tags/{t}") != head] or tags
        last = max(prior, key=lambda t: semver_key(t) or (0, 0, 0))
        last_sha = git.rev(f"refs/tags/{last}")
        if last_sha is None:
            rep.add(E["TAG_NOT_ANCESTOR"], name, f"tag {last} nao resolve para commit.")
        elif not git.is_ancestor(last_sha, remote_sha) and last not in exempt:
            rep.add(E["MAIN_BEHIND_LAST_TAG"], name, f"{remote}/{branch} nao contem a ultima tag de release {last} ({last_sha[:8]}).")
        merged = set(git.out("tag", "--list", "--merged", head).splitlines())
        missing = sorted((t for t in tags if t not in merged and t not in exempt), key=lambda t: semver_key(t) or (0, 0, 0))
        if missing:
            shown = ", ".join(missing[:15]) + (f" ... (+{len(missing) - 15})" if len(missing) > 15 else "")
            rep.add(E["TAG_NOT_ANCESTOR"], name, f"{len(missing)} tag(s) semver NAO sao ancestrais de HEAD e nao tem excecao documentada: {shown}")
    if not any(f.severity == "block" for f in rep.findings[before:]):
        rep.passed_checks.append(name)


def _has_code_changes(git: Git, head: str, ref_sha: str) -> bool:
    """True se o ref traz mudancas fora de documentacao em relacao ao merge-base com HEAD."""
    mb = git.run("merge-base", head, ref_sha, check=False)
    if mb.returncode != 0:
        return True  # historia sem base comum: tratar como codigo (conservador)
    names = git.out("diff", "--name-only", mb.stdout.strip(), ref_sha).splitlines()
    return any(not n.lower().endswith(DOC_SUFFIXES) for n in names)


def check_divergence(git: Git, rep: Report, head: str, exc: dict[str, Any]) -> None:
    """(c) Branches release/* locais/remotas com commits fora de HEAD contendo codigo."""
    name = "c:divergence"
    before = len(rep.findings)
    allowed = {(b["ref"], b["sha"]) for b in exc["branch_exceptions"]}
    refs = git.out("for-each-ref", "--format=%(refname) %(objectname)", "refs/heads", "refs/remotes").splitlines()
    for line in refs:
        refname, _, sha = line.partition(" ")
        short = refname.split("/", 2)[2] if refname.count("/") >= 2 else refname
        is_local = refname.startswith("refs/heads/")
        patterns = ("release/*",) if is_local else ("*/release/*",)
        if not any(fnmatch.fnmatch(short, p) for p in patterns):
            continue
        if refname.endswith("/HEAD"):
            continue
        if git.is_ancestor(sha, head):
            continue
        short_ref = refname.replace("refs/heads/", "").replace("refs/remotes/", "")
        if (short_ref, sha) in allowed or (refname, sha) in allowed:
            rep.add(E["DIVERGENT_BRANCH"], name, f"{short_ref} ({sha[:8]}) fora de HEAD, mas excecao documentada.", "info")
            continue
        if _has_code_changes(git, head, sha):
            rep.add(E["DIVERGENT_BRANCH"], name, f"{short_ref} ({sha[:8]}) tem commits com codigo que NAO estao em HEAD (sem excecao documentada).")
        else:
            rep.add(E["DIVERGENT_BRANCH"], name, f"{short_ref} ({sha[:8]}) fora de HEAD, mas so com documentacao (.md/.txt/.rst): tolerado, registrado.", "info")
    if not any(f.severity == "block" for f in rep.findings[before:]):
        rep.passed_checks.append(name)


def check_version(git: Git, rep: Report, repo: Path, head: str, expected_commit: Optional[str]) -> None:
    """(d) Versao consistente e nunca usada antes por outro commit."""
    name = "d:version"
    before = len(rep.findings)
    try:
        versions = read_versions(repo)
    except GitError as exc:
        rep.add(E["VERSION_UNREADABLE"], name, str(exc))
        return
    needed = {"src/version.py", "version.json", "setup.iss"}
    if needed - set(versions):
        rep.add(E["VERSION_UNREADABLE"], name, f"versao nao lida de: {', '.join(sorted(needed - set(versions)))}")
        return
    if len(set(versions.values())) != 1:
        rep.add(E["VERSION_INCONSISTENT"], name, f"versoes inconsistentes: {versions}")
        return
    ver = next(iter(versions.values()))
    if not re.fullmatch(r"\d+\.\d+\.\d+", ver):
        rep.add(E["VERSION_UNREADABLE"], name, f"versao '{ver}' nao e semver X.Y.Z")
        return
    target = expected_commit or head
    tag = f"v{ver}"
    tag_sha = git.rev(f"refs/tags/{tag}")
    if tag_sha is not None and tag_sha != target:
        rep.add(E["VERSION_TAG_OTHER_COMMIT"], name, f"tag {tag} existe e aponta {tag_sha[:8]}, diferente do commit esperado {target[:8]}: versao ja usada.")
    # CHANGELOG: algum commit (de qualquer ref) que introduziu '## [ver]' diferente do alvo?
    changelog = repo / "CHANGELOG.md"
    if changelog.is_file():
        p = git.run("log", "--all", "--format=%H", f"-S## [{ver}]", "--", "CHANGELOG.md", check=False)
        if p.returncode != 0:
            rep.add(E["VERSION_IN_CHANGELOG"], name, f"nao foi possivel varrer o historico do CHANGELOG: {p.stderr.strip()[:200]}")
        else:
            others = [c for c in p.stdout.split() if c != target]
            if others and tag_sha != target:
                rep.add(E["VERSION_IN_CHANGELOG"], name,
                        f"versao {ver} ja consta no CHANGELOG em commit(s) {', '.join(c[:8] for c in others[:5])} diferente(s) de {target[:8]}: versao ja publicada/usada.")
    if len(rep.findings) == before:
        rep.passed_checks.append(name)


_UNTRACKED_SKIP = BUILD_DIRS


def check_worktree_clean(git: Git, rep: Report) -> None:
    """(e) Sem alteracoes rastreadas e sem nao rastreados relevantes."""
    name = "e:clean-worktree"
    p = git.run("status", "--porcelain=v1", "--untracked-files=all", "-z", check=False)
    if p.returncode != 0:
        rep.add(E["DIRTY_TRACKED"], name, f"git status falhou: {p.stderr.strip()[:200]}")
        return
    tracked: list[str] = []
    untracked: list[str] = []
    for ent in [e for e in p.stdout.split("\0") if e]:
        status, path = ent[:2], ent[3:]
        if status == "??":
            if not (set(Path(path).parts[:-1]) & _UNTRACKED_SKIP):
                untracked.append(path)
        elif status != "!!":
            tracked.append(path)
    if tracked:
        rep.add(E["DIRTY_TRACKED"], name, f"{len(tracked)} alteracao(oes) rastreada(s) pendente(s): {', '.join(tracked[:8])}")
    if untracked:
        rep.add(E["UNTRACKED"], name, f"{len(untracked)} arquivo(s) nao rastreado(s) relevante(s): {', '.join(untracked[:8])}")
    if not tracked and not untracked:
        rep.passed_checks.append(name)


def check_operation(git: Git, rep: Report) -> None:
    """(f) Sem merge/rebase/cherry-pick/revert/bisect em andamento."""
    name = "f:operation"
    markers = ["MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply", "BISECT_LOG", "sequencer"]
    active = [m for m in markers if git.git_path(m).exists()]
    if active:
        rep.add(E["OP_IN_PROGRESS"], name, f"operacao git em andamento: {', '.join(active)}")
    else:
        rep.passed_checks.append(name)


def check_agent_sessions(git: Git, rep: Report) -> None:
    """(g) Tolera ausencia; bloqueia sessao ativa de OUTRO agente na mesma worktree."""
    name = "g:agent-sessions"
    top = git.toplevel()
    d = top / ".local" / "agent-sessions"
    if not d.is_dir():
        rep.passed_checks.append(name)
        return
    me = os.environ.get("ARKLAND_AGENT_SESSION", "")
    blocked = False
    for f in sorted(d.glob("*.json")):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            rep.add(E["AGENT_LOCK"], name, f"lock de sessao ilegivel ignorado (formato nao reconhecido): {f.name}", "warn")
            continue
        if not isinstance(data, dict) or str(data.get("status", "")).lower() != "active":
            continue
        wt = data.get("worktree") or data.get("path")
        same = wt is not None and os.path.normcase(os.path.realpath(str(wt))) == os.path.normcase(os.path.realpath(str(top)))
        sid = str(data.get("session_id") or data.get("id") or f.stem)
        if same and sid != me:
            rep.add(E["AGENT_LOCK"], name, f"sessao de agente ativa '{sid}' possui escopo nesta worktree ({f.name}).")
            blocked = True
    if not blocked:
        rep.passed_checks.append(name)


# --------------------------------------------------------------------------- audit
RELEASE_SUBJECT = re.compile(r"^release: v(\d+\.\d+\.\d+)\s*$")


def check_history_audit(git: Git, rep: Report) -> None:
    """Auditoria historica (somente leitura, nao e gate): versoes cortadas por commits de linhas
    distintas (ex.: duas 'release: v1.12.54') e tags cujo version.json nao confere com o nome."""
    name = "audit:history"
    by_ver: dict[str, list[str]] = {}
    for line in git.out("log", "--all", "--format=%H%x09%s").splitlines():
        sha, _, subj = line.partition("\t")
        m = RELEASE_SUBJECT.match(subj)
        if m:
            by_ver.setdefault(m.group(1), []).append(sha)
    for ver, shas in sorted(by_ver.items(), key=lambda kv: semver_key("v" + kv[0]) or (0, 0, 0)):
        if len(shas) < 2:
            continue
        lines_: list[str] = []
        for sha in shas:  # mantem um representante por linha (nao ancestral um do outro)
            if any(git.is_ancestor(sha, o) or git.is_ancestor(o, sha) for o in lines_):
                continue
            lines_.append(sha)
        if len(lines_) > 1:
            rep.add(E["VERSION_TAG_OTHER_COMMIT"], name,
                    f"versao {ver} cortada por {len(lines_)} commits de linhas distintas: {', '.join(c[:8] for c in lines_)}", "warn")
    for t in sorted((t for t in git.out("tag", "--list").splitlines() if semver_key(t)), key=lambda t: semver_key(t) or (0, 0, 0)):
        p = git.run("show", f"refs/tags/{t}^{{commit}}:version.json", check=False)
        if p.returncode != 0:
            rep.add(E["VERSION_UNREADABLE"], name, f"tag {t}: version.json ilegivel no commit apontado", "warn")
            continue
        try:
            v = json.loads(p.stdout).get("version")
        except (ValueError, AttributeError):
            v = None
        if v != t[1:]:
            rep.add(E["VERSION_INCONSISTENT"], name, f"tag {t} aponta commit cujo version.json diz {v!r}", "warn")


# --------------------------------------------------------------------------- pre-push
def is_protected(remote_ref: str) -> bool:
    return remote_ref == "refs/heads/main" or remote_ref.startswith("refs/heads/release/")


def check_pre_push(git: Git, rep: Report, remote: str, lines: list[str]) -> None:
    """Valida cada linha do stdin do hook pre-push."""
    name = "pre-push"
    before = len(rep.findings)
    for raw in lines:
        parts = raw.split()
        if len(parts) != 4 or not all(re.fullmatch(r"[0-9a-f]{40}", x) for x in (parts[1], parts[3])):
            rep.add(E["PUSH_BAD_INPUT"], name, f"linha de pre-push malformada: {raw[:80]!r}")
            continue
        _lref, lsha, rref, rsha = parts
        if lsha == ZERO_SHA:
            rep.add(E["PUSH_DELETE"], name, f"delecao de ref remota bloqueada: {rref}")
            continue
        if rref.startswith("refs/tags/"):
            if rsha != ZERO_SHA and rsha != lsha:
                rep.add(E["PUSH_TAG_OVERWRITE"], name, f"sobrescrita de tag remota bloqueada: {rref} ({rsha[:8]} -> {lsha[:8]})")
            continue
        if rsha != ZERO_SHA:
            try:
                ff = git.is_ancestor(rsha, lsha)
            except GitError:
                rep.add(E["PUSH_NON_FF"], name, f"{rref}: commit remoto {rsha[:8]} desconhecido localmente; nao ha como provar fast-forward. Rode 'git fetch {remote}'.")
                continue
            if not ff:
                rep.add(E["PUSH_NON_FF"], name, f"push NAO fast-forward bloqueado em {rref}: remoto {rsha[:8]} nao e ancestral de {lsha[:8]}.")
                continue
        if is_protected(rref):
            branch = rref[len("refs/heads/"):]
            tracking = git.rev(f"refs/remotes/{remote}/{branch}")
            if tracking is None:
                if rsha == ZERO_SHA and branch.startswith("release/"):
                    continue  # nova branch de release: nao ha linha remota a regredir
                rep.add(E["PUSH_NO_TRACKING"], name, f"{rref}: sem ref de rastreio {remote}/{branch}; rode 'git fetch {remote}'.")
                continue
            try:
                desc = git.is_ancestor(tracking, lsha)
            except GitError:
                desc = False
            if not desc:
                rep.add(E["PUSH_PROTECTED_NOT_DESC"], name, f"{rref}: commit {lsha[:8]} nao descende de {remote}/{branch} ({tracking[:8]}).")
    if len(rep.findings) == before:
        rep.passed_checks.append(name)


# --------------------------------------------------------------------------- main
def run(args: argparse.Namespace, stdin_lines: Optional[list[str]] = None) -> Report:
    repo = Path(args.repo).resolve()
    rep = Report(mode=args.mode, repo=str(repo))
    try:
        git = Git(repo)
        top = git.toplevel()
        rep.repo = str(top)
        git.repo = top
        exc_path = Path(args.exceptions) if args.exceptions else top / DEFAULT_EXCEPTIONS
        exc = load_exceptions(exc_path, required=bool(args.exceptions))
        if args.mode == "pre-push":
            check_pre_push(git, rep, args.remote, stdin_lines or [])
            return rep
        if args.mode == "audit":
            check_history_audit(git, rep)
            return rep
        head = git.rev("HEAD")
        if head is None:
            rep.add(E["HEAD_UNRESOLVED"], "b:ancestry", "HEAD nao resolve para um commit.")
            return rep
        # release: a prova de frescor via ls-remote e OBRIGATORIA (remoto indisponivel => BLOQUEIO).
        remote_sha = check_remote_ref(git, rep, args.remote, args.branch, args.max_ref_age_hours,
                                      args.allow_fetch, args.verify_remote or args.mode == "release",
                                      offline=args.offline, allow_network_remote=args.allow_network_remote)
        if remote_sha is not None:
            check_ancestry(git, rep, args.remote, args.branch, remote_sha, head, exc)
        check_version(git, rep, top, head, args.expected_commit)
        if args.mode == "release":
            check_divergence(git, rep, head, exc)
            check_worktree_clean(git, rep)
            check_operation(git, rep)
            check_agent_sessions(git, rep)
        else:  # ci
            check_divergence(git, rep, head, exc)
            check_operation(git, rep)
    except GitError as exc_:
        rep.add(E["EXCEPTIONS_INVALID"] if "excecoes" in str(exc_) else E["INTERNAL"], "internal", f"falha ao coletar evidencia (fail-closed): {exc_}")
    except Exception as exc_:  # noqa: BLE001 - fail-closed: qualquer erro inesperado bloqueia
        rep.add(E["INTERNAL"], "internal", f"erro inesperado (fail-closed): {type(exc_).__name__}: {exc_}")
    return rep


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Verificador de continuidade de release (somente leitura, fail-closed).")
    ap.add_argument("--mode", choices=("release", "ci", "pre-push", "audit"), default="release")
    ap.add_argument("--repo", default=".", help="raiz do repositorio/worktree")
    ap.add_argument("--remote", default="origin")
    ap.add_argument("--branch", default="main")
    ap.add_argument("--json", action="store_true", help="saida JSON")
    ap.add_argument("--exceptions", default=None, help=f"JSON de excecoes (padrao: {DEFAULT_EXCEPTIONS}, opcional)")
    ap.add_argument("--expected-commit", default=None, help="commit que deve receber a tag da versao (padrao: HEAD)")
    ap.add_argument("--max-ref-age-hours", type=float, default=DEFAULT_MAX_REF_AGE_HOURS)
    ap.add_argument("--allow-fetch", action="store_true", help="permite APENAS 'git fetch <remote>' (padrao: desligado)")
    ap.add_argument("--verify-remote", action="store_true", help="compara a ref local com 'git ls-remote' (leitura); sempre ativo em --mode release")
    ap.add_argument("--offline", action="store_true",
                    help="nenhum acesso ao remoto (sem fetch/ls-remote); em release a prova de frescor e impossivel => BLOQUEIO")
    ap.add_argument("--allow-network-remote", action="store_true",
                    help="permite fetch/ls-remote em remoto de REDE (exige autorizacao expressa; padrao: so remoto em caminho local)")
    ap.add_argument("hook_args", nargs="*", help="(pre-push) <remote-name> <url> repassados pelo git")
    return ap


def main(argv: Optional[list[str]] = None) -> int:
    ap = build_parser()
    try:
        args = ap.parse_args(argv)
    except SystemExit as se:
        return 2 if se.code not in (0, None) else 0
    lines: list[str] = []
    if args.mode == "pre-push":
        if args.hook_args:
            args.remote = args.hook_args[0]
        if sys.stdin is None or sys.stdin.isatty():
            rep = Report(mode=args.mode, repo=str(args.repo))
            rep.add(E["PUSH_BAD_INPUT"], "pre-push", "modo pre-push exige o stdin do hook git (stdin interativo/ausente).")
            _emit(rep, args.json)
            return 1
        lines = [ln for ln in sys.stdin.read().splitlines() if ln.strip()]
    rep = run(args, lines)
    _emit(rep, args.json)
    return 1 if rep.blocked else 0


def _emit(rep: Report, as_json: bool) -> None:
    if as_json:
        print(json.dumps(rep.to_dict(), ensure_ascii=False, indent=2))
        return
    print(f"[continuidade] modo={rep.mode} repo={rep.repo}")
    for c in rep.passed_checks:
        print(f"  OK     {c}")
    for f in rep.findings:
        tag = {"block": "BLOQ ", "warn": "AVISO", "info": "INFO "}[f.severity]
        print(f"  {tag} {f.code} [{f.check}] {f.message}")
    print("RESULTADO: " + ("BLOQUEADO" if rep.blocked else "LIBERADO"))


if __name__ == "__main__":
    sys.exit(main())
