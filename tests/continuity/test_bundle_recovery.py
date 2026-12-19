"""Cenario 14 (secao 17): recuperacao a partir de backup (git bundle) de repo descartavel."""
from __future__ import annotations

from pathlib import Path

from helpers_git import Env, commit, git


def test_scn14_bundle_roundtrip_preserves_refs_shas_and_tree(env: Env, tmp_path: Path) -> None:
    git(env.work, "checkout", "-q", "-b", "release/1.0.x")
    commit(env.work, "na release", **{"r.txt": "r"})
    git(env.work, "checkout", "-q", "main")
    env.release_commit("1.0.1")
    git(env.work, "tag", "-a", "v1.0.1", "-m", "tag anotada")

    bundle = tmp_path / "backup" / "all.bundle"
    bundle.parent.mkdir()
    git(env.work, "bundle", "create", str(bundle), "--all")
    assert git(env.work, "bundle", "verify", str(bundle))  # integridade do pacote

    restored = tmp_path / "restored"
    git(tmp_path, "clone", "-q", str(bundle), str(restored))

    def refs(repo: Path, prefix: str) -> dict[str, str]:
        out = git(repo, "for-each-ref", "--format=%(refname) %(objectname)", prefix)
        return dict(line.split(" ")[::1] for line in out.splitlines())

    # tags (incl. anotada) e SHA de HEAD idênticos
    assert refs(env.work, "refs/tags") == refs(restored, "refs/tags")
    assert git(restored, "rev-parse", "origin/main") == git(env.work, "rev-parse", "main")
    assert git(restored, "rev-parse", "origin/release/1.0.x") == git(env.work, "rev-parse", "release/1.0.x")
    # arvore identica
    assert git(restored, "rev-parse", "HEAD^{tree}") == git(env.work, "rev-parse", "main^{tree}")
    assert git(restored, "rev-list", "--count", "origin/main") == git(env.work, "rev-list", "--count", "main")
    # fsck limpo no clone restaurado
    git(restored, "fsck", "--no-progress")
