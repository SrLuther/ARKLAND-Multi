"""Cenários adversariais e positivos da integridade dos validadores (T1, §10). Repositórios DESCARTÁVEIS."""
from __future__ import annotations

import json
from pathlib import Path

from .conftest import ANCHOR_ID, ANCHOR_REF, commit, git, load_vi_module, reanchor, verify, vi

STUB = "import sys\nsys.exit(0)\n"
MIMIC = ('import argparse, sys\n'
         'ap = argparse.ArgumentParser()\nap.add_argument("--root")\nap.add_argument("--repo")\n'
         'ap.add_argument("--staged", action="store_true")\n'
         'def main():\n    ap.parse_args()\n    return 0\n'
         + "\n".join(f"def _pad{i}():\n    return {i}\n" for i in range(30))
         + 'if __name__ == "__main__":\n    sys.exit(main())\n')


def out(p) -> str:
    return p.stdout + p.stderr


# ---------------------------------------------------------------- positivos
def test_positive_clean_repo_with_anchor_and_canary_is_integral(repo: Path) -> None:
    r = verify(repo, canary=True, strict=True)
    assert r.returncode == 0, out(r)
    assert "INTEGRO" in r.stdout and "anchor:ref" in r.stdout and "canary" in r.stdout


def test_positive_noncritical_change_is_not_blocked(repo: Path) -> None:
    (repo / "app.py").write_text("X = 2\n", encoding="utf-8")
    commit(repo, "feat: muda codigo funcional")
    assert verify(repo, strict=True).returncode == 0


def test_positive_legit_change_flow_register_then_new_anchor(repo: Path) -> None:
    """Fluxo legítimo: altera validador, registra com revisor != autor, renova a âncora."""
    base = git(repo, "rev-parse", "HEAD")
    p = repo / "scripts/check_secrets.py"
    p.write_text(p.read_text(encoding="utf-8") + "\n# melhoria revisada\n", encoding="utf-8")
    c = commit(repo, "fix(secrets): melhoria")
    before = json.loads(vi(repo, "verify", "--anchor-ref", ANCHOR_REF).stdout and "{}" or "{}")  # noqa: F841
    # sem registro: bloqueia
    r0 = verify(repo)
    assert r0.returncode == 1 and "VI-F02" in out(r0)
    old_hash = json.loads((repo / "docs/audits/validator_integrity_manifest.json").read_text())  # manifesto antigo
    assert vi(repo, "generate", "--update").returncode == 0
    # manifest_before = hash do manifesto ancorado
    anchor = json.loads(git(repo, "cat-file", "blob", ANCHOR_REF))
    add = vi(repo, "register-add", "--id", "PC-0001", "--author", "agente-a", "--reviewer", "revisor-b",
             "--base-commit", base, "--commit", c, "--files", "scripts/check_secrets.py",
             "--justification", "melhoria revisada", "--manifest-before", anchor["manifest_sha256"])
    assert add.returncode == 0, out(add)
    assert old_hash["files"]
    r1 = verify(repo)  # fora de --strict: alcancavel pela cadeia, ancora ainda nao renovada => aviso
    assert r1.returncode == 0, out(r1)
    assert "VI-A03" in r1.stdout
    r2 = verify(repo, strict=True)  # release: ancora precisa ser renovada
    assert r2.returncode == 1 and "VI-A03" in out(r2)
    assert vi(repo, "anchor-create", "--id", ANCHOR_ID, "--update").returncode == 0
    r3 = verify(repo, strict=True)
    assert r3.returncode == 0, out(r3)


def test_positive_evidence_bound_and_release_metadata_commit_still_valid(repo: Path, make_evidence) -> None:
    ev = make_evidence(repo)
    assert vi(repo, "bind-evidence", "--evidence", str(ev)).returncode == 0
    assert verify(repo, "--evidence", str(ev)).returncode == 0
    (repo / "CHANGELOG.md").write_text("# c\n- 1.0.1\n", encoding="utf-8")
    commit(repo, "release: metadados")
    r = verify(repo, "--evidence", str(ev))
    assert r.returncode == 0, out(r)


def test_positive_external_anchor_file_outside_tree(repo: Path, tmp_path: Path) -> None:
    f = tmp_path / "protegido" / "anchor.json"
    assert vi(repo, "anchor-create", "--id", "ext", "--file", str(f)).returncode == 0
    assert vi(repo, "verify", "--anchor-file", str(f), "--require-anchor").returncode == 0


# ---------------------------------------------------------------- adversariais
def test_validator_replaced_by_exit0_is_blocked(repo: Path) -> None:
    (repo / "scripts/check_secrets.py").write_text(STUB, encoding="utf-8")
    r = verify(repo, canary=True)
    assert r.returncode == 1
    assert "VI-F02" in out(r) and "VI-F03" in out(r) and "VI-C01" in out(r)


def test_exit0_with_regenerated_manifest_and_no_anchor_is_blocked(repo: Path) -> None:
    (repo / "scripts/check_secrets.py").write_text(STUB, encoding="utf-8")
    assert vi(repo, "generate", "--update").returncode == 0
    r = vi(repo, "verify", "--require-anchor", "--canary")
    assert r.returncode == 1 and "VI-A01" in out(r)


def test_exit0_with_regenerated_manifest_is_blocked_by_anchor_and_register(repo: Path) -> None:
    (repo / "scripts/check_secrets.py").write_text(STUB, encoding="utf-8")
    assert vi(repo, "generate", "--update").returncode == 0  # agente regenera o manifesto
    r = verify(repo)
    assert r.returncode == 1 and "VI-A02" in out(r)


def test_validator_removed_is_blocked(repo: Path) -> None:
    (repo / "scripts/check_release_continuity.py").unlink()
    r = verify(repo)
    assert r.returncode == 1 and "VI-F01" in out(r)


def test_validator_removed_and_manifest_regenerated_is_blocked_by_anchor(repo: Path) -> None:
    (repo / "scripts/check_release_continuity.py").unlink()
    assert vi(repo, "generate", "--update").returncode == 0
    r = verify(repo)
    assert r.returncode == 1 and "VI-A02" in out(r)


def test_validator_changed_after_tests_invalidates_evidence(repo: Path, make_evidence) -> None:
    ev = make_evidence(repo)
    assert vi(repo, "bind-evidence", "--evidence", str(ev)).returncode == 0
    assert verify(repo, "--evidence", str(ev)).returncode == 0
    # validador alterado depois dos testes, com manifesto E ancora regenerados (atacante com acesso total)
    p = repo / "scripts/check_changelog_evidence.py"
    p.write_text(p.read_text(encoding="utf-8") + "\n# alterado depois\n", encoding="utf-8")
    reanchor(repo)
    commit(repo, "chore: altera validador apos testes")
    r = verify(repo, "--evidence", str(ev))
    assert r.returncode == 1 and "VI-E08" in out(r)


def test_manifest_tampered_to_match_altered_file_is_blocked(repo: Path) -> None:
    p = repo / "scripts/check_release_gates.py"
    p.write_text(p.read_text(encoding="utf-8") + "\n# x\n", encoding="utf-8")
    m = repo / "docs/audits/validator_integrity_manifest.json"
    data = json.loads(m.read_text(encoding="utf-8"))
    import hashlib
    data["files"]["scripts/check_release_gates.py"]["sha256"] = hashlib.sha256(p.read_bytes()).hexdigest()
    m.write_text(json.dumps(data, indent=1, sort_keys=True), encoding="utf-8")
    r = verify(repo)
    assert r.returncode == 1 and "VI-A02" in out(r)


def test_manifest_missing_or_invalid_fails_closed(repo: Path) -> None:
    m = repo / "docs/audits/validator_integrity_manifest.json"
    m.write_text("{nao json", encoding="utf-8")
    assert verify(repo).returncode == 1
    m.unlink()
    r = verify(repo)
    assert r.returncode == 1 and "ausente" in out(r)


def test_anchor_missing_or_malformed_fails_closed(repo: Path) -> None:
    git(repo, "update-ref", "-d", ANCHOR_REF)
    r = verify(repo)
    assert r.returncode == 1 and "VI-A01" in out(r)
    oid = git(repo, "hash-object", "-w", "--stdin") if False else None  # noqa: F841
    r2 = vi(repo, "verify", "--anchor-ref", "refs/heads/main", "--require-anchor")
    assert r2.returncode == 1  # fora do prefixo de confianca


def test_anchor_is_read_from_git_not_from_working_tree(repo: Path) -> None:
    # arquivo "anchor.json" forjado na arvore nao tem efeito algum sobre a ref
    (repo / "anchor.json").write_text("{}", encoding="utf-8")
    (repo / "scripts/check_secrets.py").write_text(STUB, encoding="utf-8")
    assert vi(repo, "generate", "--update").returncode == 0
    assert verify(repo).returncode == 1


def test_anchor_file_inside_tree_is_rejected(repo: Path) -> None:
    r = vi(repo, "anchor-create", "--id", "x", "--file", str(repo / "dentro.json"))
    assert r.returncode == 1


def test_evidence_from_other_commit_is_rejected(repo: Path, make_evidence) -> None:
    ev = make_evidence(repo)
    assert vi(repo, "bind-evidence", "--evidence", str(ev)).returncode == 0
    (repo / "app.py").write_text("X = 99\n", encoding="utf-8")  # codigo mudou depois da evidencia
    commit(repo, "feat: novo codigo")
    r = verify(repo, "--evidence", str(ev))
    assert r.returncode == 1 and "VI-E09" in out(r)


def test_evidence_from_unrelated_branch_is_rejected(repo: Path, make_evidence) -> None:
    git(repo, "checkout", "-q", "-b", "outra")
    (repo / "app.py").write_text("X = 5\n", encoding="utf-8")
    commit(repo, "outra linha")
    ev = make_evidence(repo)
    assert vi(repo, "bind-evidence", "--evidence", str(ev)).returncode == 0
    git(repo, "checkout", "-q", "main")
    r = verify(repo, "--evidence", str(ev))
    assert r.returncode == 1 and "VI-E09" in out(r)


def test_incomplete_evidence_is_rejected(repo: Path, make_evidence) -> None:
    ev = make_evidence(repo)
    d = json.loads(ev.read_text())
    del d["log_sha256"], d["isolated"]
    ev.write_text(json.dumps(d), encoding="utf-8")
    r = verify(repo, "--evidence", str(ev))
    assert r.returncode == 1 and "VI-E02" in out(r)


def test_unbound_evidence_is_rejected_when_binding_required(repo: Path, make_evidence) -> None:
    ev = make_evidence(repo)
    r = verify(repo, "--evidence", str(ev))
    assert r.returncode == 1 and "VI-E07" in out(r)


def test_fabricated_results_are_rejected(repo: Path, make_evidence) -> None:
    # (a) exit 0 com failed > 0
    ev = make_evidence(repo, failed=3)
    vi(repo, "bind-evidence", "--evidence", str(ev))
    assert "VI-E04" in out(verify(repo, "--evidence", str(ev)))
    # (b) contagens que nao conferem com o log
    ev = make_evidence(repo, passed=999)
    vi(repo, "bind-evidence", "--evidence", str(ev))
    r = verify(repo, "--evidence", str(ev))
    assert r.returncode == 1 and "VI-E06" in out(r)
    # (c) log substituido depois (hash diverge)
    ev = make_evidence(repo)
    vi(repo, "bind-evidence", "--evidence", str(ev))
    (ev.parent / "suite.log").write_text("=== 999 passed in 1s ===\n", encoding="utf-8")
    r = verify(repo, "--evidence", str(ev))
    assert r.returncode == 1 and "VI-E05" in out(r)
    # (d) isolamento nao declarado
    ev = make_evidence(repo, isolated=False)
    vi(repo, "bind-evidence", "--evidence", str(ev))
    assert "VI-E03" in out(verify(repo, "--evidence", str(ev)))
    # (e) log sem resumo verificavel
    ev = make_evidence(repo)
    (ev.parent / "suite.log").write_text("sem resumo\n", encoding="utf-8")
    import hashlib
    d = json.loads(ev.read_text())
    d["log_sha256"] = hashlib.sha256((ev.parent / "suite.log").read_bytes()).hexdigest()
    ev.write_text(json.dumps(d), encoding="utf-8")
    vi(repo, "bind-evidence", "--evidence", str(ev))
    assert "VI-E06" in out(verify(repo, "--evidence", str(ev)))


def test_static_config_reduced_is_blocked(repo: Path) -> None:
    cfg = repo / "docs/audits/static_baseline/config/ruff.toml"
    cfg.write_text(cfg.read_text(encoding="utf-8").replace('"E4", "E7", "E9", ', ""), encoding="utf-8")
    r = verify(repo)
    assert r.returncode == 1 and "VI-F02" in out(r) and "ruff.toml" in out(r)
    # mesmo com manifesto regenerado, a ancora/registro barram
    vi(repo, "generate", "--update")
    r2 = verify(repo)
    assert r2.returncode == 1 and "VI-A02" in out(r2)


def test_unreviewed_critical_change_blocked_even_with_self_review(repo: Path) -> None:
    base = git(repo, "rev-parse", "HEAD")
    p = repo / "scripts/check_secrets.py"
    p.write_text(p.read_text(encoding="utf-8") + "\n# sem revisao\n", encoding="utf-8")
    c = commit(repo, "chore: sem revisor")
    vi(repo, "generate", "--update")
    anchor = json.loads(git(repo, "cat-file", "blob", ANCHOR_REF))
    # a propria ferramenta recusa autor == revisor ...
    r = vi(repo, "register-add", "--id", "PC-X", "--author", "a", "--reviewer", "A", "--base-commit", base, "--commit", c,
           "--files", "scripts/check_secrets.py", "--justification", "j", "--manifest-before", anchor["manifest_sha256"])
    assert r.returncode == 1
    # ... e uma entrada escrita a mao com autor == revisor e bloqueada na verificacao
    reg = repo / "docs/audits/protection_change_register.json"
    manifest_after = vi(repo, "generate", "--update")  # noqa: F841
    mod = load_vi_module(repo)
    after = mod.canonical_hash(json.loads((repo / "docs/audits/validator_integrity_manifest.json").read_text()))
    entry = {"id": "PC-X", "date": "2026-01-01", "author": "mesmo", "reviewer": "mesmo", "base_commit": base, "commit": c,
             "files": ["scripts/check_secrets.py"], "diff_sha256": mod.diff_hash(repo, base, c, ["scripts/check_secrets.py"]),
             "justification": "j", "manifest_sha256_before": anchor["manifest_sha256"], "manifest_sha256_after": after,
             "review_kind": "self-declared-local"}
    reg.write_text(json.dumps({"schema": 1, "entries": [entry]}), encoding="utf-8")
    r2 = verify(repo)
    assert r2.returncode == 1 and "VI-R03" in out(r2)
    # hash do diff forjado
    entry["author"] = "a"
    entry["diff_sha256"] = "0" * 64
    reg.write_text(json.dumps({"schema": 1, "entries": [entry]}), encoding="utf-8")
    assert "VI-R06" in out(verify(repo))


def test_register_rewritten_is_detected_against_anchor(repo: Path) -> None:
    base = git(repo, "rev-parse", "HEAD")
    p = repo / "scripts/check_secrets.py"
    p.write_text(p.read_text(encoding="utf-8") + "\n# rev\n", encoding="utf-8")
    c = commit(repo, "fix")
    vi(repo, "generate", "--update")
    anchor = json.loads(git(repo, "cat-file", "blob", ANCHOR_REF))
    assert vi(repo, "register-add", "--id", "PC-1", "--author", "a", "--reviewer", "b", "--base-commit", base, "--commit", c,
              "--files", "scripts/check_secrets.py", "--justification", "j",
              "--manifest-before", anchor["manifest_sha256"]).returncode == 0
    assert vi(repo, "anchor-create", "--id", ANCHOR_ID, "--update").returncode == 0
    assert verify(repo).returncode == 0
    (repo / "docs/audits/protection_change_register.json").write_text(json.dumps({"schema": 1, "entries": []}), encoding="utf-8")
    r = verify(repo)
    assert r.returncode == 1 and "VI-R07" in out(r)


def test_required_gate_disabled_is_blocked(repo: Path) -> None:
    p = repo / "scripts/check_release_gates.py"
    text = p.read_text(encoding="utf-8")
    needle = 'GATE_NAMES = ("validators", "continuity", "secrets", '
    assert needle in text
    p.write_text(text.replace(needle, 'GATE_NAMES = ("validators", "continuity", '), encoding="utf-8")
    reanchor(repo)  # atacante com acesso total: manifesto e ancora coerentes com a adulteracao
    r = verify(repo)
    assert r.returncode == 1 and "VI-G02" in out(r), out(r)


def test_new_unlisted_critical_file_is_blocked(repo: Path) -> None:
    (repo / ".githooks/pre-commit-extra").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    r = verify(repo)
    assert r.returncode == 1 and "VI-F04" in out(r)


def test_executing_scripts_dir_must_match_evaluated_repo(repo: Path, tmp_path: Path) -> None:
    other = tmp_path / "outros_scripts"
    other.mkdir()
    for f in (repo / "scripts").iterdir():
        (other / f.name).write_bytes(f.read_bytes())
    (other / "check_secrets.py").write_text(STUB, encoding="utf-8")
    r = verify(repo, "--executing-scripts-dir", str(other))
    assert r.returncode == 1 and "VI-F05" in out(r)


def test_orchestrator_lists_required_gates_and_has_validators_first(repo: Path) -> None:
    import subprocess
    import sys
    p = subprocess.run([sys.executable, str(repo / "scripts/check_release_gates.py"), "--list-gates"],
                       capture_output=True, text=True, check=False)
    data = json.loads(p.stdout)
    assert data["gates"][0] == "validators" and "strict_zero" in data["prepare_nonblocking"]


def test_orchestrator_integration_validators_gate_passes_then_fails_on_tamper(repo: Path, make_evidence) -> None:
    import os
    import subprocess
    import sys
    env = {**os.environ, "ARKLAND_STATIC_TOOL_RUFF": json.dumps([sys.executable, "-c", "import sys;sys.exit(3)"])}
    ev = make_evidence(repo)
    assert vi(repo, "bind-evidence", "--evidence", str(ev)).returncode == 0

    def gates() -> str:
        p = subprocess.run([sys.executable, str(repo / "scripts/check_release_gates.py"), "--root", str(repo),
                            "--scripts-dir", str(repo / "scripts"), "--base", "main", "--anchor-ref", ANCHOR_REF,
                            "--suite-evidence", str(ev)],
                           cwd=repo, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, check=False)
        assert p.returncode == 1  # os demais gates (manifesto/continuidade/builds...) bloqueiam num repo minimo
        return p.stdout

    good = next(ln for ln in gates().splitlines() if "validators:" in ln)
    assert "[PASS" in good, good
    (repo / "scripts/check_secrets.py").write_text(STUB, encoding="utf-8")
    tampered = next(ln for ln in gates().splitlines() if "validators:" in ln)
    assert "[FAIL" in tampered, tampered


def test_documented_limitation_attacker_controlling_tree_and_anchor_mimicking_argparse(repo: Path) -> None:
    """LIMITACAO DOCUMENTADA (nao e protecao): atacante que controla arvore, manifesto, ancora (.git) e escreve um
    validador que imita a CLI e retorna 0 passa. So a revisao humana + protecao remota cobrem esse caso."""
    (repo / "scripts/check_secrets.py").write_text(MIMIC, encoding="utf-8")
    reanchor(repo)
    r = verify(repo, canary=True)
    assert r.returncode == 0, out(r)


# ---------------------------------------------------------------- evidencia no formato do executor oficial
def _executor_evidence(repo: Path, **over: object) -> Path:
    import hashlib
    mod = load_vi_module(repo, "vi_mod2")
    guard = {rel: hashlib.sha256((repo / rel).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
             for rel in mod.EXECUTOR_GUARD_FILES}  # mesmo criterio do executor (CRLF->LF)
    data: dict[str, object] = {"schema_version": 1, "tool": "run_tests_isolated", "isolation_valid": True, "exit_code": 0,
                               "pytest_exit_code": 0, "invalid_reasons": [], "suite": "all", "selection_narrowed": False,
                               "commit": git(repo, "rev-parse", "HEAD"), "tree": git(repo, "rev-parse", "HEAD^{tree}"),
                               "dirty": False, "provenance_complete": True, "guard_files_sha256": guard}
    data.update(over)
    data["evidence_sha256"] = mod._executor_canon_sha(data)
    path = repo / ".local/evidence/executor.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, sort_keys=True), encoding="utf-8")
    return path


def test_executor_evidence_valid_and_binding_required(repo: Path) -> None:
    ev = _executor_evidence(repo)
    r = verify(repo, "--evidence", str(ev))
    assert r.returncode == 1 and "VI-E07" in out(r)  # sem binding
    assert vi(repo, "bind-evidence", "--evidence", str(ev)).returncode == 0
    r2 = verify(repo, "--evidence", str(ev))
    assert r2.returncode == 0, out(r2)  # o binding nao quebra o digest do executor


def test_executor_evidence_tampered_or_not_isolated_is_rejected(repo: Path) -> None:
    ev = _executor_evidence(repo)
    d = json.loads(ev.read_text())
    d["exit_code"] = 0
    d["isolation_valid"] = False  # adulterado SEM recalcular o digest
    ev.write_text(json.dumps(d), encoding="utf-8")
    vi(repo, "bind-evidence", "--evidence", str(ev))
    r = verify(repo, "--evidence", str(ev))
    assert r.returncode == 1 and "VI-E03" in out(r) and "VI-E05" in out(r)


def test_executor_evidence_invalidated_when_guard_file_changes(repo: Path) -> None:
    ev = _executor_evidence(repo)
    vi(repo, "bind-evidence", "--evidence", str(ev))
    (repo / "ark_test_isolation/guard.py").write_text("# guarda enfraquecida\n", encoding="utf-8")
    r = verify(repo, "--evidence", str(ev))
    assert r.returncode == 1 and "VI-E08" in out(r)


def test_executor_evidence_dirty_tree_or_other_commit_rejected(repo: Path) -> None:
    ev = _executor_evidence(repo, dirty=True)
    vi(repo, "bind-evidence", "--evidence", str(ev))
    assert "VI-E09" in out(verify(repo, "--evidence", str(ev)))
    ev = _executor_evidence(repo)
    vi(repo, "bind-evidence", "--evidence", str(ev))
    (repo / "app.py").write_text("X = 7\n", encoding="utf-8")
    commit(repo, "feat: muda codigo")
    assert "VI-E09" in out(verify(repo, "--evidence", str(ev)))


# ---------------------------------------------------------------- regressao Fase 1.1: CRLF x LF (achado do principal)
def test_executor_evidence_is_valid_with_crlf_working_tree(repo: Path) -> None:
    """O executor hasheia com CRLF->LF; a arvore do Windows tem CRLF. Evidencia real nao pode ser invalidada por isso."""
    for rel in ("ark_test_isolation/guard.py", "scripts/run_tests_isolated.py"):
        p = repo / rel
        p.write_bytes(p.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))  # forca CRLF
    ev = _executor_evidence(repo)  # hash calculado com normalizacao (como o executor)
    vi(repo, "bind-evidence", "--evidence", str(ev))
    r = verify(repo, "--evidence", str(ev))
    assert "VI-E08" not in out(r), out(r)


def test_manifest_hash_is_independent_of_line_endings(repo: Path) -> None:
    mod = load_vi_module(repo, "vi_mod_eol")
    p = repo / "scripts/check_secrets.py"
    base = p.read_bytes().replace(b"\r\n", b"\n")
    p.write_bytes(base)
    lf = mod.sha256_norm(p)
    p.write_bytes(base.replace(b"\n", b"\r\n"))
    assert mod.sha256_norm(p) == lf
    p.write_bytes(base + b"# alterado\n")  # conteudo diferente continua detectado
    assert mod.sha256_norm(p) != lf


def test_register_add_rejects_empty_diff_for_untracked_or_unchanged_files(repo: Path) -> None:
    """R-05: nunca gravar o hash do diff vazio (e3b0c442...) para arquivo nao rastreado ou sem alteracao."""
    base = git(repo, "rev-parse", "HEAD")
    anchor = json.loads(git(repo, "cat-file", "blob", ANCHOR_REF))
    reg = repo / "docs/audits/protection_change_register.json"
    before = reg.read_bytes() if reg.is_file() else b""
    (repo / "scripts/novo_validador.py").write_text("X = 1\n", encoding="utf-8")  # nao rastreado
    common = ("--id", "PC-E", "--author", "a", "--reviewer", "b", "--base-commit", base, "--justification", "j",
              "--manifest-before", anchor["manifest_sha256"])
    r1 = vi(repo, "register-add", *common, "--commit", "PENDING", "--files", "scripts/novo_validador.py")
    assert r1.returncode == 1 and "nao rastreado" in out(r1)
    r2 = vi(repo, "register-add", *common, "--commit", "HEAD", "--files", "scripts/check_secrets.py")  # sem alteracao
    assert r2.returncode == 1 and "vazio" in out(r2)
    assert (reg.read_bytes() if reg.is_file() else b"") == before
    assert "e3b0c442" not in (reg.read_text(encoding="utf-8") if reg.is_file() else "")


def test_register_add_accepts_head_after_commit(repo: Path) -> None:
    """Caminho simples pos-commit: --base-commit <pai> --commit HEAD (resolvido para o SHA completo)."""
    base = git(repo, "rev-parse", "HEAD")
    p = repo / "scripts/check_secrets.py"
    p.write_text(p.read_text(encoding="utf-8") + "\n# via HEAD\n", encoding="utf-8")
    commit(repo, "fix(secrets): via HEAD")
    vi(repo, "generate", "--update")
    anchor = json.loads(git(repo, "cat-file", "blob", ANCHOR_REF))
    r = vi(repo, "register-add", "--id", "PC-H", "--author", "a", "--reviewer", "b", "--base-commit", base,
           "--commit", "HEAD", "--files", "scripts/check_secrets.py", "--justification", "j",
           "--manifest-before", anchor["manifest_sha256"])
    assert r.returncode == 0, out(r)
    entries = json.loads((repo / "docs/audits/protection_change_register.json").read_text(encoding="utf-8"))["entries"]
    assert entries[-1]["commit"] == git(repo, "rev-parse", "HEAD") and "e3b0c442" not in entries[-1]["diff_sha256"]
