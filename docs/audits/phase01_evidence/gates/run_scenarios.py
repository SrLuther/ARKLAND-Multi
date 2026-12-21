#!/usr/bin/env python3
"""Executa, em repositórios git DESCARTÁVEIS (pasta temporária), os cenários §17 5, 6, 7, 10, 11, 12, 13 e 15
usando os scripts REAIS de scripts/ e grava a transcrição (condição, esperado, obtido, evidência, situação).

Uso (com APPDATA/HOME/TEMP redirecionados para uma pasta vazia):
    python docs/audits/phase01_evidence/gates/run_scenarios.py --out <pasta> [--tools-dir <Scripts da venv com ruff>]

Não acessa o repositório real nem a rede; credenciais não são usadas. Nada é commitado/publicado.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
SCRIPTS = ROOT / "scripts"
PLUGINS = ("CustomShop", "CustomDinoDeliver", "ArkPlayer", "ArkEventHunt", "EngramLevel",
           "FazendaRecursos", "ChatArkland", "StructureLimits", "Moderation")
GENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.invalid", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
TRANSCRIPT: list[str] = []
RESULTS: list[dict[str, object]] = []


def git(repo: Path, *args: str) -> str:
    p = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, encoding="utf-8",
                       env={**os.environ, **GENV}, check=True)
    return p.stdout.strip()


def new_repo(base: Path, name: str) -> Path:
    r = base / name
    r.mkdir(parents=True)
    git(r, "init", "-q", "-b", "main")
    git(r, "config", "core.autocrlf", "false")
    return r


def put(repo: Path, rel: str, text: str | bytes) -> None:
    p = repo / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))


def commit(repo: Path, msg: str) -> str:
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", msg)
    return git(repo, "rev-parse", "HEAD")


def run(repo: Path, script: str, *args: str, env: dict[str, str] | None = None) -> tuple[int, str]:
    cmd = [sys.executable, str(SCRIPTS / script), "--root", str(repo), *args]
    p = subprocess.run(cmd, cwd=repo, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env={**os.environ, "PYTHONIOENCODING": "utf-8", **GENV, **(env or {})}, check=False)
    out = (p.stdout + p.stderr).strip()
    lines = out.splitlines()
    shown = "\n".join(lines[:14] + (["  [...]"] if len(lines) > 14 else []))
    TRANSCRIPT.append(f"$ {script} {' '.join(a for a in args)}\n  -> exit {p.returncode}\n" +
                      "\n".join("     " + ln for ln in shown.splitlines()))
    return p.returncode, out


def scenario(num: int, title: str, condition: str, expected: str):  # type: ignore[no-untyped-def]  # decorador local de relatório
    def deco(fn):  # type: ignore[no-untyped-def]  # idem
        def wrapper() -> None:
            TRANSCRIPT.append(f"\n## Cenario {num}: {title}\nCondicao simulada: {condition}\nEsperado: {expected}")
            try:
                obtained, ok = fn()
            except Exception as exc:  # noqa: BLE001 - qualquer falha do cenário é registrada, nunca escondida
                obtained, ok = f"EXCECAO NO CENARIO: {exc!r}", False
            status = "OK (comportamento esperado observado)" if ok else "FALHOU"
            TRANSCRIPT.append(f"Obtido: {obtained}\nSituacao: {status}")
            RESULTS.append({"cenario": num, "titulo": title, "condicao": condition, "esperado": expected,
                            "obtido": obtained, "ok": ok})
        return wrapper
    return deco


def version_py(app: str, entries: list[tuple[str, list[str]]]) -> str:
    body = ""
    for v, ch in entries:
        items = "".join(f"            {c!r},\n" for c in ch)
        body += f'    {{"version": "{v}", "date": "2026-01-01", "changes": [\n{items}        ]}},\n'
    return f'APP_VERSION: str = "{app}"\nBUILD_DATE: str = "2026-01-01"\nCHANGELOG: list[dict] = [\n{body}]\n'


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--tools-dir", help="pasta Scripts da venv descartavel com ruff (cenario 11)")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    base = Path(tempfile.mkdtemp(prefix="gates_scn_"))
    hist = [("1.0.0", ["Historico um."]), ("0.9.0", ["Historico sem commit proprio."])]

    @scenario(5, "Changelog sem evidencia correspondente", "entrada nova no changelog sem 'Evidencia:'; depois com "
              "commit inexistente; depois com evidencia valida", "1o e 2o bloqueiam (exit 1); 3o passa (exit 0)")
    def s5():  # type: ignore[no-untyped-def]
        r = new_repo(base, "s5")
        put(r, "src/version.py", version_py("1.0.0", hist))
        put(r, "tests/test_feature.py", "def test_feature():\n    assert 1 == 1\n")
        commit(r, "release: v1.0.0")
        assert run(r, "check_changelog_evidence.py", "freeze")[0] == 0
        commit(r, "chore: freeze")
        put(r, "src/version.py", version_py("1.0.1", [("1.0.1", ["Nova funcionalidade sem prova."]), *hist]))
        rc1, _ = run(r, "check_changelog_evidence.py")
        put(r, "src/version.py", version_py("1.0.1", [("1.0.1", ["Nova.", "Evidência: commit deadbeef; arquivos app/f.py; requisito R1; teste tests/test_feature.py::test_feature"]), *hist]))
        rc2, _ = run(r, "check_changelog_evidence.py")
        put(r, "app/f.py", "V = 2\n")
        put(r, "tests/test_feature.py", "def test_feature():\n    assert 1 == 1\n\n\ndef test_new():\n    assert 2 == 2\n")
        sha = commit(r, "feat: f")
        put(r, "src/version.py", version_py("1.0.1", [("1.0.1", ["Nova.", f"Evidência: commit {sha[:10]}; arquivos app/f.py; requisito R1 valor 2; teste tests/test_feature.py::test_new"]), *hist]))
        rc3, _ = run(r, "check_changelog_evidence.py")
        return f"exit sem evidencia={rc1}, commit inexistente={rc2}, evidencia valida={rc3}", (rc1, rc2, rc3) == (1, 1, 0)

    @scenario(6, "Binario incompativel com o manifesto", "manifesto gerado; DLL rastreada e instalador externo trocados "
              "depois", "verify bloqueia (exit 1) apontando hash divergente; sem alterar os binarios")
    def s6():  # type: ignore[no-untyped-def]
        r = new_repo(base, "s6")
        put(r, "src/version.py", 'APP_VERSION: str = "9.9.9"\n')
        for n in PLUGINS:
            put(r, f"plugin/{n}/plugin_version.txt", "0.1.0\n")
        put(r, "plugin/CustomShop/bin/CustomShop.dll", b"DLL-A")
        put(r, "docs/rep.md", "relatorio\n")
        put(r, "docs/tests.json", json.dumps({"exit_code": 0, "passed": 3, "failed": 0}))
        put(r, "docs/gates.json", json.dumps({"gates": []}))
        commit(r, "base")
        exe = base / "setup_fake.exe"
        exe.write_bytes(b"instalador-v1")
        m = base / "m6.json"
        rc0, _ = run(r, "release_manifest.py", "generate", "--out", str(m), "--test-evidence", "docs/tests.json",
                     "--audit-report", "docs/rep.md", "--gates-state", "docs/gates.json", "--artifact", f"setup={exe}")
        ok0, _ = run(r, "release_manifest.py", "verify", "--manifest", str(m), "--artifact", f"setup={exe}")
        exe.write_bytes(b"instalador-TROCADO")
        rc1, o1 = run(r, "release_manifest.py", "verify", "--manifest", str(m), "--artifact", f"setup={exe}")
        put(r, "plugin/CustomShop/bin/CustomShop.dll", b"OUTRA-DLL")
        rc2, o2 = run(r, "release_manifest.py", "verify", "--manifest", str(m), "--artifact", f"setup={exe}")
        return (f"generate={rc0}, verify integro={ok0}, instalador trocado={rc1} ('hash diverge': {'hash diverge' in o1}), "
                f"DLL trocada={rc2} ('hash diverge': {'hash diverge' in o2})", (rc0, ok0, rc1, rc2) == (0, 0, 1, 1)
                and "hash diverge" in o1 and "hash diverge" in o2)

    @scenario(7, "Arvore de trabalho inadequada para publicacao", "arquivo nao rastreado + alteracao nao commitada",
              "generate recusa (exit 1) e verify bloqueia (exit 1) por arvore suja/commit divergente")
    def s7():  # type: ignore[no-untyped-def]
        r = new_repo(base, "s7")
        put(r, "src/version.py", 'APP_VERSION: str = "9.9.9"\n')
        for n in PLUGINS:
            put(r, f"plugin/{n}/plugin_version.txt", "0.1.0\n")
        put(r, "plugin/CustomShop/bin/CustomShop.dll", b"DLL-A")
        put(r, "docs/rep.md", "r\n")
        put(r, "docs/tests.json", "{}")
        put(r, "docs/gates.json", "{}")
        commit(r, "base")
        m = base / "m7.json"
        ev = ["--test-evidence", "docs/tests.json", "--audit-report", "docs/rep.md", "--gates-state", "docs/gates.json"]
        g0, _ = run(r, "release_manifest.py", "generate", "--out", str(m), *ev)
        put(r, "novo_nao_rastreado.txt", "x")
        g1, o1 = run(r, "release_manifest.py", "generate", "--out", str(base / "m7b.json"), *ev)
        v1, o2 = run(r, "release_manifest.py", "verify", "--manifest", str(m))
        return (f"generate limpo={g0}; generate sujo={g1} ('arvore suja': {'suja' in o1}); verify sujo={v1} "
                f"('arvore suja': {'suja' in o2})", g0 == 0 and g1 == 1 and v1 == 1)

    @scenario(10, "Teste desabilitado sem justificativa", "@pytest.mark.skip + assert removido + tolerancia maior; "
              "depois justificativa registrada", "sem justificativa exit 1; com justificativa (id+reason+evidence) exit 0")
    def s10():  # type: ignore[no-untyped-def]
        r = new_repo(base, "s10")
        put(r, "tests/test_a.py", "import pytest\n\n\ndef test_a():\n    assert 1 == 1\n    assert 2 == 2\n\n\n"
                                  "def test_t():\n    assert pytest.approx(1.0, rel=1e-6) == 1.0\n")
        commit(r, "base")
        git(r, "branch", "base")
        put(r, "tests/test_a.py", "import pytest\n\n\n@pytest.mark.skip(reason='flaky')\ndef test_a():\n    assert 1 == 1\n\n\n"
                                  "def test_t():\n    assert pytest.approx(1.0, rel=1e-1) == 1.0\n")
        commit(r, "test: desabilita")
        rc1, o1 = run(r, "check_test_integrity.py", "--base", "base")
        put(r, "docs/audits/test_change_justifications.json", json.dumps({"justifications": [
            {"id": "*:tests/test_a.py*", "reason": "simulacao descartavel", "evidence": "revisao simulada R-1"}]}))
        commit(r, "docs: justifica")
        rc2, _ = run(r, "check_test_integrity.py", "--base", "base")
        return (f"sem justificativa={rc1} (skip/asserts/tolerancia detectados: "
                f"{all(k in o1 for k in ('skip_added', 'asserts_reduced', 'tolerance_increased'))}); com justificativa={rc2}",
                rc1 == 1 and rc2 == 0 and all(k in o1 for k in ('skip_added', 'asserts_reduced', 'tolerance_increased')))

    @scenario(11, "Introducao de novo erro de analise estatica", "baseline criada com ruff real; depois um import "
               "nao usado novo", "check bloqueia (exit 1) apontando F401 novo; strict-zero falha enquanto houver diagnostico")
    def s11():  # type: ignore[no-untyped-def]
        if not args.tools_dir:
            return "NAO MEDIDO: --tools-dir nao informado (ruff real indisponivel)", False
        env = {"STATICBL_TOOLS_DIR": args.tools_dir}
        r = new_repo(base, "s11")
        shutil.copytree(ROOT / "docs/audits/static_baseline/config", r / "docs/audits/static_baseline/config")
        put(r, "src/a.py", "import os\n\n\ndef f() -> int:\n    return 1\n")  # 1 F401 legado
        commit(r, "base")
        u, _ = run(r, "static_analysis_baseline.py", "--tools", "ruff", "update", "--initial", env=env)
        c0, _ = run(r, "static_analysis_baseline.py", "--tools", "ruff", "check", env=env)
        put(r, "src/b.py", "import sys\nimport json\n\n\ndef g() -> int:\n    return 2\n")  # 2 novos F401
        c1, o1 = run(r, "static_analysis_baseline.py", "--tools", "ruff", "check", env=env)
        sz, _ = run(r, "static_analysis_baseline.py", "--tools", "ruff", "strict-zero", env=env)
        return f"update={u}, check sem mudanca={c0}, check com import novo={c1} ('F401' em saida: {'F401' in o1}), strict-zero={sz}", \
               (u, c0, c1, sz) == (0, 0, 1, 1) and "F401" in o1

    @scenario(12, "Falha de validacao antes de um release", "orquestrador REAL num repo descartavel sem evidencias "
               "(suite integral, builds, manifesto) e com arvore suja", "exit 1 em modo release; nenhum commit/tag/push criado")
    def s12():  # type: ignore[no-untyped-def]
        r = new_repo(base, "s12")
        put(r, ".gitignore", ".local/\n")
        put(r, "README.md", "x\n")
        commit(r, "base")
        git(r, "branch", "base")
        put(r, "sujo.txt", "alteracao pendente")
        heads_before = git(r, "rev-parse", "HEAD")
        rc, o = run(r, "check_release_gates.py", "--base", "base")
        rcp, op = run(r, "check_release_gates.py", "--base", "base", "--mode", "prepare")
        tags = git(r, "tag", "--list")
        return (f"modo release={rc}; modo prepare={rcp} (prepare tambem bloqueia gates anteriores); tags criadas='{tags}'; "
                f"HEAD inalterado={git(r, 'rev-parse', 'HEAD') == heads_before}; BLOQUEIO em saida: {'BLOQUEIO' in o}",
                rc == 1 and rcp == 1 and tags == "" and "BLOQUEIO" in o)

    @scenario(13, "Interrupcao de sessao com alteracoes pendentes", "sessao reivindica escopo, edita arquivos, "
               "para de dar heartbeat (relogio simulado +2h)", "marcada abandonada; arquivos pendentes PRESERVADOS; "
               "novo claim sobreposto bloqueado ate revisao humana; nada apagado")
    def s13():  # type: ignore[no-untyped-def]
        reg = base / "reg13"
        reg.mkdir()
        wt = new_repo(base, "wt13")
        put(wt, "a.txt", "base")
        commit(wt, "base")
        put(wt, "a.txt", "alteracao PENDENTE da sessao interrompida")
        put(wt, "novo_pendente.txt", "arquivo novo pendente")
        c0, _ = run(reg, "agent_task_registry.py", "claim", "--id", "s-a", "--agent", "agente-A", "--worktree", str(wt),
                    "--branch", "b-a", "--scope", "a.txt", "novo_pendente.txt")
        later = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
        d, od = run(reg, "agent_task_registry.py", "detect-stale", env={"ARKLAND_AGENT_NOW": later})
        c1, o1 = run(reg, "agent_task_registry.py", "claim", "--id", "s-b", "--agent", "agente-B", "--worktree", str(wt),
                     "--branch", "b-b", "--scope", "a.txt", env={"ARKLAND_AGENT_NOW": later})
        preserved = (wt / "a.txt").read_text() == "alteracao PENDENTE da sessao interrompida" and (wt / "novo_pendente.txt").exists()
        rv, _ = run(reg, "agent_task_registry.py", "review", "--id", "s-a", "--reviewer", "revisor-humano-simulado",
                    "--decision", "preservar")
        c2, _ = run(reg, "agent_task_registry.py", "claim", "--id", "s-b", "--agent", "agente-B", "--worktree", str(wt),
                    "--branch", "b-b", "--scope", "a.txt", env={"ARKLAND_AGENT_NOW": later})
        return (f"claim A={c0}; detect-stale={d} (preservadas: {'PRESERVADA' in od}); claim B sobreposto={c1}; "
                f"arquivos preservados={preserved}; review={rv}; claim B apos revisao={c2}",
                (c0, d, c1, rv, c2) == (0, 1, 1, 0, 0) and preserved)

    @scenario(15, "Informacao necessaria a aprovacao indisponivel", "baseline de changelog ausente; base de teste nao "
               "resolve; manifesto ausente; script de gate ausente", "todos bloqueiam (exit != 0), nunca aprovam por omissao")
    def s15():  # type: ignore[no-untyped-def]
        r = new_repo(base, "s15")
        put(r, "src/version.py", version_py("1.0.0", hist))
        put(r, "README.md", "x\n")
        commit(r, "base")
        a, _ = run(r, "check_changelog_evidence.py")
        b, _ = run(r, "check_test_integrity.py", "--base", "ref-inexistente")
        c, _ = run(r, "release_manifest.py", "verify", "--manifest", str(base / "nao_existe.json"))
        d, od = run(r, "check_release_gates.py", "--scripts-dir", str(base / "scripts_vazio"), "--base", "main")
        return (f"changelog sem baseline={a}; base inexistente={b}; manifesto ausente={c}; gates sem scripts={d} "
                f"('script ausente (fail-closed)': {'script ausente' in od})", a != 0 and b != 0 and c != 0 and d != 0)

    for fn in (s5, s6, s7, s10, s11, s12, s13, s15):
        fn()
    def scrub(text: str) -> str:  # sem caminhos do host nas evidências
        for raw in (str(base), str(base).replace("\\", "/"), str(base).replace("\\", "\\\\"),
                    str(out), str(out).replace("\\", "/"), str(out).replace("\\", "\\\\")):
            text = text.replace(raw, "<DESCARTAVEL>")
        return re.sub(r"[A-Za-z]:(?:\\+|/)Users(?:\\+|/)[^\s'\"|]*", "<CAMINHO-DO-HOST>", text)
    (out / "scenarios_transcript.txt").write_text(scrub("\n".join(TRANSCRIPT)) + "\n", encoding="utf-8")
    (out / "scenarios_result.json").write_text(scrub(json.dumps(RESULTS, indent=1, ensure_ascii=False)) + "\n",
                                               encoding="utf-8")
    shutil.rmtree(base, ignore_errors=True)
    bad = [r["cenario"] for r in RESULTS if not r["ok"]]
    print(f"cenarios: {len(RESULTS)}; falhas: {bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
