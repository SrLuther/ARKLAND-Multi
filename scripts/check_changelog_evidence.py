#!/usr/bin/env python3
"""Verifica entradas do changelog (src/version.py::CHANGELOG) contra evidência no código.

Fonte de verdade: ``src/version.py`` (lista ``CHANGELOG``); ``CHANGELOG.md`` é
GERADO por ``scripts/sync_changelog_md.py`` a partir dela, portanto só a fonte é
verificada. Este verificador só lê (git em modo leitura).

Baseline congelada (``docs/audits/changelog_baseline.json``): hash de cada
entrada histórica (até a versão atual quando congelada). Qualquer alteração,
remoção ou inserção retroativa dessas entradas BLOQUEIA. Itens da entrada
``Unreleased`` já existentes no congelamento ficam em ``legacy_items`` (hash por
item) e não exigem evidência; qualquer item NOVO exige.

Formato de evidência (um item da lista ``changes`` da entrada, que cobre os
itens novos da mesma entrada)::

    Evidência: commit <sha>; arquivos <p1,p2>; requisito <texto>; teste <arquivo.py::[Classe::]funcao>

Verificações: o commit existe e é ancestral de HEAD; cada arquivo foi alterado
naquele commit; o teste existe (arquivo + função no HEAD); o requisito é
declarado. LIMITAÇÃO: presença de arquivo/símbolo NÃO prova equivalência
funcional; a evidência liga commit + requisito + teste para revisão humana, e
não substitui a execução do teste.

Exceções documentadas: versões do changelog sem commit próprio (ex.: 1.12.47-49)
ficam em ``exceptions`` da baseline, sem reescrever o histórico.

Uso: check_changelog_evidence.py [--release] | freeze
  --release  itens novos sem evidência em ``Unreleased`` também bloqueiam.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
BASELINE_REL = "docs/audits/changelog_baseline.json"
SCHEMA = 1
_EVID = re.compile(r"^\s*Evid[êe]ncia\s*:", re.I)
_FIELDS = ("commit", "arquivos", "requisito", "teste")
_VER = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")


class EvidenceError(Exception):
    """Falha fechada: fonte/baseline/git indisponível."""


def _git(root: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", check=False)
    if check and proc.returncode != 0:
        raise EvidenceError(f"git {' '.join(args)} falhou: {proc.stderr.strip()[:200]}")
    return proc


def version_key(version: str) -> tuple[int, int, int] | None:
    m = _VER.match(version)
    return (int(m[1]), int(m[2]), int(m[3])) if m else None


def parse_changelog(root: Path) -> tuple[str, list[dict[str, Any]]]:
    path = root / "src" / "version.py"
    if not path.is_file():
        raise EvidenceError("src/version.py ausente")
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    app_version = ""
    entries: list[dict[str, Any]] | None = None
    for node in tree.body:
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            if node.target.id == "APP_VERSION" and node.value is not None:
                app_version = ast.literal_eval(node.value)
            if node.target.id == "CHANGELOG" and node.value is not None:
                entries = ast.literal_eval(node.value)
    if not app_version or entries is None:
        raise EvidenceError("APP_VERSION/CHANGELOG não encontrados em src/version.py")
    return app_version, entries


def entry_hash(entry: dict[str, Any]) -> str:
    payload = json.dumps({"date": entry.get("date", ""), "changes": entry.get("changes", [])},
                         ensure_ascii=True, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def item_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()


def commits_mentioning_versions(root: Path, versions: list[str]) -> set[str]:
    out = _git(root, "log", "--format=%s%n%b", "HEAD").stdout
    if not out.strip():
        raise EvidenceError("histórico git vazio/indisponível (clone raso?): não é possível verificar commits")
    return {v for v in versions if re.search(rf"(?<![\d.]){re.escape(v)}(?!\d)", out)}


def load_baseline(root: Path) -> dict[str, Any]:
    path = root / BASELINE_REL
    if not path.is_file():
        raise EvidenceError(f"baseline congelada ausente: {BASELINE_REL}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise EvidenceError(f"baseline congelada ilegível: {exc}") from exc
    if data.get("schema") != SCHEMA or "entries" not in data or "frozen_through" not in data:
        raise EvidenceError("baseline congelada com formato inválido")
    return data


def parse_evidence(text: str) -> dict[str, str]:
    body = _EVID.sub("", text, count=1)
    fields: dict[str, str] = {}
    for part in body.split(";"):
        key, _, value = part.strip().partition(" ")
        if key.lower() in _FIELDS and value.strip():
            fields[key.lower()] = value.strip()
    return fields


def _test_exists(root: Path, nodeid: str) -> bool:
    file_part, _, rest = nodeid.partition("::")
    if not file_part.endswith(".py") or not rest:
        return False
    proc = _git(root, "show", f"HEAD:{file_part}", check=False)
    if proc.returncode != 0:
        return False
    name = rest.split("::")[-1].split("[")[0]
    try:
        tree = ast.parse(proc.stdout)
    except SyntaxError:
        return False
    return any(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name for n in ast.walk(tree))


def verify_evidence(root: Path, text: str) -> list[str]:
    fields = parse_evidence(text)
    problems = [f"campo obrigatório ausente: {f}" for f in _FIELDS if f not in fields]
    if problems:
        return problems
    sha = fields["commit"]
    if not re.fullmatch(r"[0-9a-fA-F]{7,40}", sha):
        return [f"commit inválido: {sha!r}"]
    if _git(root, "cat-file", "-e", f"{sha}^{{commit}}", check=False).returncode != 0:
        return [f"commit inexistente: {sha}"]
    if _git(root, "merge-base", "--is-ancestor", sha, "HEAD", check=False).returncode != 0:
        return [f"commit {sha} não é ancestral de HEAD"]
    changed = set(_git(root, "diff-tree", "--no-commit-id", "--name-only", "-r", "-m", sha).stdout.split("\n"))
    for rel in (p.strip() for p in fields["arquivos"].split(",")):
        if rel and rel not in changed:
            problems.append(f"arquivo {rel!r} não foi alterado no commit {sha}")
    if not _test_exists(root, fields["teste"]):
        problems.append(f"teste inexistente no HEAD: {fields['teste']}")
    return problems


def check(root: Path, release: bool = False) -> tuple[list[str], list[str]]:
    """Devolve (bloqueios, avisos)."""
    errors: list[str] = []
    warnings: list[str] = []
    base = load_baseline(root)
    app_version, entries = parse_changelog(root)
    frozen_through = version_key(base["frozen_through"])
    by_version = {e.get("version"): e for e in entries}
    # Versões duplicadas só são aceitas se documentadas na baseline (ex.: 1.12.45 aparece 3x no
    # histórico) E se o conjunto de hashes das cópias for exatamente o congelado. Duplicata nova
    # (ou cópia alterada/removida) bloqueia; o histórico NÃO é reescrito.
    documented: dict[str, Any] = base.get("documented_duplicates", {})
    seen: dict[str, list[str]] = {}
    for e in entries:
        seen.setdefault(str(e.get("version")), []).append(entry_hash(e))
    for version, hashes in seen.items():
        if len(hashes) < 2:
            continue
        doc = documented.get(version)
        if doc is None:
            errors.append(f"changelog contém versão duplicada não documentada: {version}")
        elif sorted(hashes) != sorted(doc.get("hashes", [])):
            errors.append(f"versão duplicada {version} diverge do congelado (cópia alterada/removida/adicionada)")
    frozen: dict[str, str] = base["entries"]
    for version, digest in frozen.items():
        entry = by_version.get(version)
        if entry is None:
            errors.append(f"entrada histórica {version} removida (alteração retroativa)")
        elif version in documented:
            continue  # coberto pela verificação do conjunto de hashes acima
        elif entry_hash(entry) != digest:
            errors.append(f"entrada histórica {version} alterada (alteração retroativa)")
    legacy = set(base.get("legacy_items", []))
    exceptions: dict[str, str] = base.get("exceptions", {})
    # Versões históricas sem commit: só as documentadas são aceitas.
    mentioned = commits_mentioning_versions(root, list(frozen))
    orphan = sorted(v for v in frozen if v not in mentioned and v not in exceptions)
    for v in orphan:
        errors.append(f"versão {v} no changelog sem commit correspondente e sem exceção documentada")
    for entry in entries:
        version = str(entry.get("version"))
        if version in frozen:
            continue
        key = version_key(version)
        if key is not None and frozen_through is not None and key <= frozen_through:
            errors.append(f"versão {version} inserida retroativamente (<= {base['frozen_through']})")
            continue
        items = [str(c) for c in entry.get("changes", [])]
        evidence = [c for c in items if _EVID.match(c)]
        # Em --release a isenção de itens legados NÃO vale: afirmações sem commit/teste não saem como release.
        new_items = [c for c in items if not _EVID.match(c) and (release or item_hash(c) not in legacy)]
        for ev in evidence:
            errors.extend(f"{version}: evidência inválida: {p}" for p in verify_evidence(root, ev))
        if new_items and not evidence:
            msg = f"{version}: {len(new_items)} item(ns) novo(s) sem 'Evidência:' (commit; arquivos; requisito; teste)"
            if version == "Unreleased" and not release:
                warnings.append(msg + " [pendente: bloqueia em --release]")
            else:
                errors.append(msg)
    return errors, warnings


def historical_notes(root: Path) -> list[str]:
    """Inconsistências históricas documentadas na baseline (apenas informativo; nunca reescreve)."""
    try:
        data = load_baseline(root)
    except EvidenceError:
        return []
    return [f"{k}: {v}" for k, v in data.get("historical_inconsistencies", {}).items()]


def freeze(root: Path) -> dict[str, Any]:
    """Cria a baseline a partir do estado atual (somente se ainda não existir)."""
    if (root / BASELINE_REL).exists():
        raise EvidenceError("baseline já existe; congelar de novo reescreveria o histórico (recusado)")
    app_version, entries = parse_changelog(root)
    cur = version_key(app_version)
    frozen: dict[str, str] = {}
    legacy: list[str] = []
    for entry in entries:
        version = str(entry.get("version"))
        key = version_key(version)
        if key is not None and cur is not None and key <= cur:
            frozen[version] = entry_hash(entry)
        elif version == "Unreleased":
            legacy.extend(item_hash(str(c)) for c in entry.get("changes", []))
    mentioned = commits_mentioning_versions(root, list(frozen))
    exceptions = {v: "versão no changelog sem commit próprio (registrado, sem reescrever histórico)"
                  for v in frozen if v not in mentioned}
    dup_hashes: dict[str, list[str]] = {}
    for entry in entries:
        dup_hashes.setdefault(str(entry.get("version")), []).append(entry_hash(entry))
    duplicates = {v: {"hashes": sorted(h), "note": "versão repetida no changelog histórico (registrado, sem reescrever)"}
                  for v, h in dup_hashes.items() if len(h) > 1 and v in frozen}
    return {
        "schema": SCHEMA,
        "documented_duplicates": duplicates,
        "note": "Baseline congelada do changelog. Qualquer alteração retroativa destas entradas bloqueia.",
        "frozen_through": app_version,
        "entries": frozen,
        "legacy_items": legacy,
        "exceptions": exceptions,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", default=str(ROOT))
    parser.add_argument("--release", action="store_true")
    parser.add_argument("cmd", nargs="?", choices=("check", "freeze"), default="check")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    try:
        if args.cmd == "freeze":
            data = freeze(root)
            out = root / BASELINE_REL
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
            print(f"baseline gravada: {len(data['entries'])} entradas, {len(data['exceptions'])} exceções")
            return 0
        errors, warnings = check(root, args.release)
    except (EvidenceError, SyntaxError, ValueError) as exc:
        print(f"BLOQUEIO (fail-closed): {exc}", file=sys.stderr)
        return 2
    for w in warnings:
        print(f"AVISO: {w}")
    for note in historical_notes(root):
        print(f"INCONSISTENCIA HISTORICA REGISTRADA (nao reescrita): {note}")
    if errors:
        print("BLOQUEIO: changelog sem evidência suficiente:", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        return 1
    print("OK: changelog consistente com a baseline congelada e as evidências")
    return 0


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):
        _reconf = getattr(_stream, "reconfigure", None)
        if callable(_reconf):
            _reconf(encoding="utf-8", errors="replace")
    sys.exit(main())
