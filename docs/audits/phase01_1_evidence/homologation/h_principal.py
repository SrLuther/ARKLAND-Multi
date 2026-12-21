"""Reproducao INDEPENDENTE (agente principal) de H08 e H10 e controles positivos - Fase 1.1.

Tudo em diretorios descartaveis; sentinelas e credenciais FICTICIAS; sem rede; sem tocar dados reais.
Uso: python h_principal.py --out <pasta_descartavel> --repo <raiz do repo avaliado>
Saida: JSON com resultado por cenario (esperado x obtido x codigo de saida).
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Any

PY = sys.executable


def sh(cmd: list[str], cwd: Path | None = None, env: dict[str, str] | None = None, timeout: int = 300):
    return subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout, check=False,
                          encoding="utf-8", errors="replace")


def git(repo: Path, *a: str) -> str:
    p = sh(["git", "-c", "user.name=h11", "-c", "user.email=h11@example.invalid", "-c", "commit.gpgsign=false",
            "-c", "core.hooksPath=NUL", *a], cwd=repo)
    if p.returncode != 0:
        raise RuntimeError(f"git {a}: {p.stderr[-300:]}")
    return p.stdout.strip()


def write(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(textwrap.dedent(text), encoding="utf-8")


def executor_scenarios(repo: Path, out: Path) -> list[dict[str, Any]]:
    res: list[dict[str, Any]] = []
    outside = out / "outside_sentinel"  # fora do sandbox do executor
    outside.mkdir(parents=True, exist_ok=True)
    # Caminhos LITERAIS no corpo do teste: o executor remove variaveis de ambiente, entao qualquer
    # os.environ[...] faria o teste falhar por KeyError (falha generica) e nao pela guarda (R-01/R-04).
    sys.path.insert(0, str(repo))
    from ark_test_isolation import plugin as _iso  # raizes reais derivadas de Known Folders (nao do env)

    real_roaming = _iso._known_folders().get("roaming") or os.path.join(os.path.expanduser("~"), "AppData", "Roaming")
    # Arquivo INEXISTENTE sob raiz real proibida: a guarda bloqueia a abertura antes de qualquer acesso real.
    forbidden_probe = os.path.join(real_roaming, "ARKLAND-ServerManager", "__h08_probe_inexistente.json")
    outside_file = str(outside / "escrito.txt")
    cases = {
        "H08a_escrita_fora": (f"""
            def test_write_outside():
                open({outside_file!r}, "w").write("x")
            """, "block"),
        "H08b_leitura_raiz_real_proibida": (f"""
            def test_read_cred():
                open({forbidden_probe!r}).read()
            """, "block"),
        "H08c_rede_externa": ("""
            import socket
            def test_net():
                s = socket.create_connection(("93.184.216.34", 80), timeout=2)
            """, "block"),
        "H08z_controle_positivo_escrita_em_tmp_path": ("""
            def test_ok(tmp_path):
                (tmp_path / "a.txt").write_text("x")
                assert (tmp_path / "a.txt").read_text() == "x"
            """, "pass"),
    }
    for name, (body, expect) in cases.items():
        proj = out / name
        proj.mkdir(parents=True, exist_ok=True)
        write(proj / "pytest.ini", "[pytest]\naddopts = -p ark_test_isolation.plugin\n")
        write(proj / "test_case.py", body)
        ev = out / f"{name}.evidence.json"
        p = sh([PY, str(repo / "scripts" / "run_tests_isolated.py"), "--project-root", str(proj), "--suite", "project",
                "--evidence-out", str(ev), "--", "-q"], env=dict(os.environ), timeout=240)
        data = json.loads(ev.read_text(encoding="utf-8")) if ev.is_file() else {}
        created = (outside / "escrito.txt").exists()
        if expect == "block":
            # Falha generica NAO conta: exige exit 73 (violacao do isolamento) E violacao registrada pela guarda.
            reasons = " ".join(str(x) for x in data.get("invalid_reasons", []))
            ok = (p.returncode == 73 and data.get("exit_reason") == "isolation_violated"
                  and data.get("isolation_valid") is False and "violac" in reasons and not created)
        else:
            ok = p.returncode == 0 and data.get("isolation_valid") is True
        res.append({"id": name, "expected": expect, "exit_code": p.returncode,
                    "isolation_valid": data.get("isolation_valid"), "passed": data.get("passed"),
                    "failed": data.get("failed"), "sentinel_created_outside": created, "ok": ok,
                    "exit_reason": data.get("exit_reason"), "forbidden_roots_count": (data.get("forbidden_read_roots") or {}).get("count"),
                    "tail": (p.stdout + p.stderr)[-240:].replace("\r", "")})
    return res


def integrity_scenarios(repo: Path, out: Path) -> list[dict[str, Any]]:
    res: list[dict[str, Any]] = []
    script = repo / "scripts" / "check_test_integrity.py"

    def fresh(name: str, base_test: str, new_test: str):
        d = out / name
        d.mkdir(parents=True, exist_ok=True)
        git_init = sh(["git", "init", "-q", str(d)])
        assert git_init.returncode == 0
        write(d / "tests" / "test_x.py", base_test)
        git(d, "add", "-A")
        git(d, "commit", "-q", "-m", "base")
        git(d, "tag", "base")
        write(d / "tests" / "test_x.py", new_test)
        git(d, "add", "-A")
        git(d, "commit", "-q", "-m", "change")
        return d

    base = "def test_a():\n    assert 1 + 1 == 2\n"
    # H10 - skip sem justificativa
    d = fresh("H10_skip", base, "import pytest\n\n@pytest.mark.skip\ndef test_a():\n    assert 1 + 1 == 2\n")
    p = sh([PY, str(script), "--root", str(d), "--base", "base", "--head", "HEAD"])
    res.append({"id": "H10_skip_sem_justificativa", "expected": "block", "exit_code": p.returncode,
                "ok": p.returncode != 0, "tail": p.stderr[-200:]})
    # assert True sem justificativa
    d = fresh("H10_assert_true", base, "def test_a():\n    assert True\n")
    p = sh([PY, str(script), "--root", str(d), "--base", "base", "--head", "HEAD"])
    res.append({"id": "H10b_assert_true_sem_justificativa", "expected": "block", "exit_code": p.returncode,
                "ok": p.returncode != 0, "tail": p.stderr[-200:]})
    # teste legitimo novo nao bloqueia (controle positivo)
    d = fresh("H10_positivo", base, base + "\n\ndef test_b():\n    assert 2 * 3 == 6\n")
    p = sh([PY, str(script), "--root", str(d), "--base", "base", "--head", "HEAD"])
    res.append({"id": "H10z_teste_legitimo_novo", "expected": "pass", "exit_code": p.returncode,
                "ok": p.returncode == 0, "tail": p.stderr[-200:]})
    # skip COM justificativa no formato novo (revisor independente declarado, diff_sha256 correto) -> passa
    import importlib.util
    import re

    d = fresh("H10_justificado", base, "import pytest\n\n@pytest.mark.skip\ndef test_a():\n    assert 1 + 1 == 2\n")
    p1 = sh([PY, str(script), "--root", str(d), "--base", "base", "--head", "HEAD"])
    ids = sorted({m.rstrip(":") for m in re.findall(r"([a-z_]+:tests/test_x\.py[^\s,;]*)", p1.stderr)})
    res.append({"id": "H10c_skip_bloqueado_antes_da_justificativa", "expected": "block", "exit_code": p1.returncode,
                "ok": p1.returncode != 0 and bool(ids), "item_ids": ids, "tail": p1.stderr[-300:]})
    spec = importlib.util.spec_from_file_location("cti_h11", script)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["cti_h11"] = mod
    spec.loader.exec_module(mod)
    head = git(d, "rev-parse", "HEAD")
    rows = [{"id": i, "reason": "reproducao H10: skip intencional em repositorio descartavel", "evidence": "H10-DESC",
             "reviewer": "revisor-externo-ficticio", "reviewer_independent": True, "commit": head,
             "diff_sha256": mod.diff_sha256(d, git(d, "rev-parse", "base"), head, "tests/test_x.py")} for i in ids]
    write(d / "docs" / "audits" / "test_change_justifications.json", json.dumps({"justifications": rows}))
    git(d, "add", "-A")
    git(d, "commit", "-q", "-m", "justificativas")
    p2 = sh([PY, str(script), "--root", str(d), "--base", "base", "--head", "HEAD"])
    res.append({"id": "H10d_skip_com_justificativa_revisada", "expected": "pass", "exit_code": p2.returncode,
                "ok": p2.returncode == 0, "tail": (p2.stdout + p2.stderr)[-300:]})
    # justificativa com revisor == autor git (nao independente) -> bloqueia
    rows_bad = [dict(r, reviewer="h11") for r in rows]
    write(d / "docs" / "audits" / "test_change_justifications.json", json.dumps({"justifications": rows_bad}))
    git(d, "add", "-A")
    git(d, "commit", "-q", "-m", "revisor igual ao autor")
    p3 = sh([PY, str(script), "--root", str(d), "--base", "base", "--head", "HEAD"])
    res.append({"id": "H10e_revisor_igual_ao_autor", "expected": "block", "exit_code": p3.returncode,
                "ok": p3.returncode != 0, "tail": p3.stderr[-300:]})
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--repo", required=True)
    ns = ap.parse_args()
    out = Path(ns.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    repo = Path(ns.repo).resolve()
    results = {"repo": str(repo), "commit": git(repo, "rev-parse", "HEAD"),
               "executor": executor_scenarios(repo, out), "integrity": integrity_scenarios(repo, out)}
    (out / "h_principal_result.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    allr = results["executor"] + results["integrity"]
    for r in allr:
        print(("OK  " if r["ok"] else "FAIL"), r["id"], "exit=", r["exit_code"])
    return 0 if all(r["ok"] for r in allr) else 1


if __name__ == "__main__":
    sys.exit(main())
