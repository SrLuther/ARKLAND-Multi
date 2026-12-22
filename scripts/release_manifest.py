#!/usr/bin/env python3
"""Manifesto de release (JSON) com verificação fail-closed.

Registra: versão do projeto, versão de cada plugin (reaproveita
``scripts.sync_plugin_versions``/``src.plugin_versions``), commit e tree de
origem, data, ferramentas, SHA-256 dos artefatos (DLLs rastreadas em
``plugin/*/bin`` + ``--artifact nome=caminho``), evidência de testes (arquivo
referenciado por hash), relatórios de auditoria e estado dos gates.

  generate --out m.json [--artifact nome=caminho ...] [--test-evidence f.json]
           [--audit-report f ...] [--gates-state f.json]
  verify   --manifest m.json [--artifact nome=caminho ...]

``verify`` recalcula tudo e BLOQUEIA (exit 1) em: árvore suja; commit/tree
divergentes; artefato ausente ou com hash diferente; versão de plugin/projeto
divergente; evidência/relatório ausente ou alterado; manifesto ilegível ou
incompleto. Nenhuma operação de escrita no git.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCRIPT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPT_ROOT))

from scripts.sync_plugin_versions import ALL_PLUGINS, read_plugin_version  # noqa: E402
from src.plugin_versions import read_plugin_info_version  # noqa: E402

SCHEMA = 1
REQUIRED_KEYS = ("schema", "project_version", "plugins", "source", "generated_at", "tools",
                 "artifacts", "test_evidence", "audit_reports", "gates_state")
_APP_VERSION = re.compile(r'^APP_VERSION\s*:\s*str\s*=\s*"([^"]+)"', re.M)


class ManifestError(Exception):
    """Falha fechada na geração/verificação do manifesto."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _git(root: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", check=False)
    if proc.returncode != 0:
        raise ManifestError(f"git {' '.join(args)} falhou: {proc.stderr.strip()[:200]}")
    return proc.stdout


def source_state(root: Path) -> dict[str, Any]:
    status = _git(root, "status", "--porcelain", "--untracked-files=normal")
    return {
        "commit": _git(root, "rev-parse", "HEAD").strip(),
        "tree": _git(root, "rev-parse", "HEAD^{tree}").strip(),
        "dirty": bool(status.strip()),
        "dirty_entries": [ln for ln in status.splitlines()][:20],
    }


def project_version(root: Path) -> str:
    path = root / "src" / "version.py"
    if not path.is_file():
        raise ManifestError("src/version.py ausente")
    match = _APP_VERSION.search(path.read_text(encoding="utf-8-sig"))
    if not match:
        raise ManifestError("APP_VERSION não encontrada em src/version.py")
    return match.group(1)


def version_reuse_problems(root: Path, version: str) -> list[str]:
    """Versão já usada por OUTRO commit de release ou tag (qualquer ref, inclusive stash/órfãos)."""
    head = _git(root, "rev-parse", "HEAD").strip()
    problems: list[str] = []
    subjects = _git(root, "log", "--all", "--format=%H%x09%s").splitlines()
    pattern = re.compile(rf"^release:\s*v{re.escape(version)}\s*$")
    for line in subjects:
        sha, _, subject = line.partition("\t")
        if sha != head and pattern.match(subject.strip()):
            problems.append(f"versão {version} já usada pelo commit de release {sha[:8]} (não reutilizar)")
    tag = subprocess.run(["git", "rev-parse", "--verify", "--quiet", f"refs/tags/v{version}^{{commit}}"], cwd=root,
                         capture_output=True, text=True, check=False)
    if tag.returncode == 0 and tag.stdout.strip() != head:
        problems.append(f"tag v{version} já existe em {tag.stdout.strip()[:8]} != HEAD (não recriar/reutilizar)")
    return problems


def version_consistency_problems(root: Path, version: str) -> list[str]:
    """version.json e CHANGELOG.md concordam com APP_VERSION e não duplicam a versão (bloqueia publicação duplicada)."""
    problems: list[str] = []
    vjson = root / "version.json"
    if vjson.is_file():
        try:
            declared = json.loads(vjson.read_text(encoding="utf-8-sig")).get("version")
        except (OSError, json.JSONDecodeError):
            declared = None
        if declared != version:
            problems.append(f"version.json ({declared!r}) != APP_VERSION ({version!r})")
    changelog = root / "CHANGELOG.md"
    if changelog.is_file():
        heading = re.compile(rf"^## \[{re.escape(version)}\]", re.M)
        count = len(heading.findall(changelog.read_text(encoding="utf-8-sig")))
        if count > 1:
            problems.append(f"CHANGELOG.md tem {count} seções para a versão {version} (duplicada)")
    return problems


def plugin_dll_problems(root: Path, plugins: dict[str, dict[str, str | None]]) -> list[str]:
    """Cada DLL rastreada ``plugin/<P>/bin/<P>.dll`` deve conter a versão declarada de ``<P>`` (código x binário)."""
    problems: list[str] = []
    for rel in tracked_dlls(root):
        parts = rel.split("/")
        if len(parts) != 4 or parts[3] != f"{parts[1]}.dll" or parts[1] not in plugins:
            continue
        version = plugins[parts[1]].get("version")
        path = root / rel
        if not version or not path.is_file():
            continue
        data = path.read_bytes()
        if version.encode("ascii", "ignore") not in data and version.encode("utf-16le") not in data:
            problems.append(f"{rel}: binário não contém a versão {version} declarada em código (binário desatualizado?)")
    return problems


def plugin_versions(root: Path) -> dict[str, dict[str, str | None]]:
    out: dict[str, dict[str, str | None]] = {}
    for default_dir in ALL_PLUGINS:
        pdir = root / "plugin" / default_dir.name
        if not pdir.is_dir():
            raise ManifestError(f"plugin ausente: {default_dir.name}")
        try:
            version = read_plugin_version(pdir)
        except FileNotFoundError as exc:
            raise ManifestError(f"{default_dir.name}: {exc}") from exc
        info = pdir / "configs" / "PluginInfo.json"
        out[default_dir.name] = {
            "version": version,
            "plugin_info_label": read_plugin_info_version(info) if info.is_file() else None,
        }
    return out


def tracked_dlls(root: Path) -> list[str]:
    names = _git(root, "ls-files", "-z", "--", "plugin/*/bin/*.dll").split("\0")
    return sorted(n for n in names if n)


def _artifact_entry(name: str, path: Path, root: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ManifestError(f"artefato ausente: {name}")
    try:
        rel: str | None = path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        rel = None  # fora do repositório: só nome + hash (sem caminho do host)
    return {"path": rel, "sha256": sha256_file(path), "size": path.stat().st_size}


def parse_artifact_args(items: list[str]) -> dict[str, Path]:
    out: dict[str, Path] = {}
    for item in items:
        name, sep, raw = item.partition("=")
        if not sep or not name or not raw:
            raise ManifestError(f"--artifact inválido (use nome=caminho): {item!r}")
        out[name] = Path(raw)
    return out


def _file_ref(path: Path, root: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ManifestError(f"arquivo de evidência ausente: {path.name}")
    try:
        shown = path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        shown = path.name
    return {"path": shown, "sha256": sha256_file(path)}


def tool_versions(root: Path) -> dict[str, str]:
    tools = {"python": platform.python_version(), "git": _git(root, "--version").strip()}
    baseline = root / "docs" / "audits" / "static_baseline" / "baseline.json"
    if baseline.is_file():
        try:
            tools.update(json.loads(baseline.read_text(encoding="utf-8")).get("tool_versions", {}))
        except (OSError, json.JSONDecodeError):
            pass
    return tools


def generate(root: Path, artifacts: dict[str, Path], test_evidence: Path | None,
             audit_reports: list[Path], gates_state: Path | None) -> dict[str, Any]:
    src = source_state(root)
    if src["dirty"]:
        raise ManifestError("árvore suja: não é possível gerar manifesto (commit/tree não representam o conteúdo)")
    reuse = version_reuse_problems(root, project_version(root))
    if reuse:
        raise ManifestError("; ".join(reuse))
    problems = version_consistency_problems(root, project_version(root))
    problems += plugin_dll_problems(root, plugin_versions(root))
    if problems:
        raise ManifestError("; ".join(problems))
    entries: dict[str, Any] = {}
    for rel in tracked_dlls(root):
        entries[rel] = _artifact_entry(rel, root / rel, root)
    for name, path in artifacts.items():
        if name in entries:
            raise ManifestError(f"nome de artefato duplicado: {name}")
        entries[name] = _artifact_entry(name, path, root)
    evidence: dict[str, Any] | None = None
    if test_evidence is not None:
        evidence = _file_ref(test_evidence, root)
        try:
            data = json.loads(test_evidence.read_text(encoding="utf-8"))
            evidence["summary"] = {k: data.get(k) for k in ("exit_code", "passed", "failed", "skipped", "errors")}
        except (OSError, json.JSONDecodeError) as exc:
            raise ManifestError(f"evidência de testes ilegível: {exc}") from exc
    state: dict[str, Any] | None = None
    if gates_state is not None:
        state = _file_ref(gates_state, root)
    return {
        "schema": SCHEMA,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "project_version": project_version(root),
        "plugins": plugin_versions(root),
        "source": {"commit": src["commit"], "tree": src["tree"]},
        "tools": tool_versions(root),
        "artifacts": entries,
        "test_evidence": evidence,
        "audit_reports": [_file_ref(p, root) for p in audit_reports],
        "gates_state": state,
    }


def verify(root: Path, manifest_path: Path, artifacts: dict[str, Path] | None = None) -> list[str]:
    """Lista de bloqueios (vazia = manifesto consistente)."""
    errors: list[str] = []
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"manifesto ausente/ilegível: {exc}"]
    if not isinstance(manifest, dict) or manifest.get("schema") != SCHEMA:
        return ["manifesto com schema inválido"]
    missing = [k for k in REQUIRED_KEYS if k not in manifest]
    if missing:
        return [f"manifesto incompleto, faltam: {', '.join(missing)}"]
    try:
        src = source_state(root)
    except ManifestError as exc:
        return [str(exc)]
    if src["dirty"]:
        errors.append("árvore suja (alterações não commitadas)")
    if src["commit"] != manifest["source"].get("commit"):
        errors.append("commit diverge do manifesto")
    if src["tree"] != manifest["source"].get("tree"):
        errors.append("tree diverge do manifesto")
    try:
        if project_version(root) != manifest["project_version"]:
            errors.append("versão do projeto diverge do manifesto")
        errors.extend(version_reuse_problems(root, project_version(root)))
        errors.extend(version_consistency_problems(root, project_version(root)))
        current = plugin_versions(root)
        errors.extend(plugin_dll_problems(root, current))
        errors.extend(f"DLL rastreada sem entrada no manifesto: {rel}" for rel in tracked_dlls(root)
                      if rel not in manifest["artifacts"])
    except ManifestError as exc:
        errors.append(str(exc))
        current = {}
    for name, info in manifest["plugins"].items():
        if current and current.get(name, {}).get("version") != info.get("version"):
            errors.append(f"plugin {name}: versão diverge do manifesto")
    overrides = artifacts or {}
    if not manifest["artifacts"]:
        errors.append("manifesto sem artefatos")
    for name, entry in manifest["artifacts"].items():
        path = overrides.get(name) or (root / entry["path"] if entry.get("path") else None)
        if path is None:
            errors.append(f"artefato {name}: caminho não informado (use --artifact {name}=caminho)")
        elif not path.is_file():
            errors.append(f"artefato {name}: ausente")
        elif sha256_file(path) != entry.get("sha256"):
            errors.append(f"artefato {name}: hash diverge do manifesto (binário incompatível)")
    refs = list(manifest["audit_reports"])
    for key in ("test_evidence", "gates_state"):
        if manifest[key] is None:
            errors.append(f"manifesto sem {key}")
        else:
            refs.append(manifest[key])
    for ref in refs:
        path = root / ref["path"]
        if not path.is_file():
            errors.append(f"referência ausente: {ref['path']}")
        elif sha256_file(path) != ref.get("sha256"):
            errors.append(f"referência alterada: {ref['path']}")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", default=str(SCRIPT_ROOT))
    sub = parser.add_subparsers(dest="cmd", required=True)
    gen = sub.add_parser("generate")
    gen.add_argument("--out", required=True)
    gen.add_argument("--artifact", action="append", default=[])
    gen.add_argument("--test-evidence")
    gen.add_argument("--audit-report", action="append", default=[])
    gen.add_argument("--gates-state")
    ver = sub.add_parser("verify")
    ver.add_argument("--manifest", required=True)
    ver.add_argument("--artifact", action="append", default=[])
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    try:
        if args.cmd == "generate":
            manifest = generate(
                root, parse_artifact_args(args.artifact),
                Path(args.test_evidence) if args.test_evidence else None,
                [Path(p) for p in args.audit_report],
                Path(args.gates_state) if args.gates_state else None)
            Path(args.out).write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
            print(f"manifesto gravado: {args.out}")
            return 0
        errors = verify(root, Path(args.manifest), parse_artifact_args(args.artifact))
    except ManifestError as exc:
        print(f"BLOQUEIO: {exc}", file=sys.stderr)
        return 1
    if errors:
        print("BLOQUEIO: manifesto não confere:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1
    print("OK: manifesto confere com a árvore e os artefatos")
    return 0


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):
        _reconf = getattr(_stream, "reconfigure", None)
        if callable(_reconf):
            _reconf(encoding="utf-8", errors="replace")
    sys.exit(main())
