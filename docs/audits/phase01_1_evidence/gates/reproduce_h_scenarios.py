#!/usr/bin/env python3
"""Roteiro REPRODUZIVEL dos cenarios H01-H07, H09-H13 e H15 (H08 e H14 sao do executor de testes/backup).

Tudo em repositorios git DESCARTAVEIS em pasta temporaria com remoto BARE LOCAL. NAO toca o repositorio real, NAO usa
rede, NAO le credenciais (o "segredo" de H09 e FICTICIO e montado em tempo de execucao). Usa os scripts REAIS de
``scripts/`` da arvore em que este arquivo esta.

Uso (offline; HOME/APPDATA/TEMP em pasta vazia sao recomendados):
    python docs/audits/phase01_1_evidence/gates/reproduce_h_scenarios.py --out <pasta> [--tools-dir <Scripts da venv com ruff>]

Saida: <out>/h_scenarios_transcript.txt e <out>/h_scenarios_result.json. Exit 0 somente se TODOS os cenarios
produziram o resultado esperado (bloqueio nos negativos, liberacao nos positivos).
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
GENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.invalid", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
        "GIT_TERMINAL_PROMPT": "0"}
PLUGINS = ("CustomShop", "CustomDinoDeliver", "ArkPlayer", "ArkEventHunt", "EngramLevel", "FazendaRecursos",
           "ChatArkland", "StructureLimits", "Moderation")
TRANSCRIPT: list[str] = []
RESULTS: list[dict[str, object]] = []


def git(repo: Path, *args: str) -> str:
    p = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, encoding="utf-8",
                       env={**os.environ, **GENV}, check=True)
    return p.stdout.strip()


def put(repo: Path, rel: str, text: str | bytes) -> None:
    p = repo / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))


def commit(repo: Path, msg: str) -> str:
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", msg)
    return git(repo, "rev-parse", "HEAD")


def run(repo: Path, script: str, *args: str, env: dict[str, str] | None = None, cwd: Path | None = None,
        root_flag: str | None = "--root") -> tuple[int, str]:
    cmd = [sys.executable, str(SCRIPTS / script), *([root_flag, str(repo)] if root_flag else []), *args]
    p = subprocess.run(cmd, cwd=cwd or repo, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env={**os.environ, "PYTHONIOENCODING": "utf-8", **GENV, **(env or {})}, check=False)
    out = (p.stdout + p.stderr).strip()
    lines = out.splitlines()
    shown = "\n".join(lines[:12] + (["  [...]"] if len(lines) > 12 else []))
    TRANSCRIPT.append(f"$ python scripts/{script} {' '.join(args)}\n  -> exit {p.returncode}\n" +
                      "\n".join("     " + ln for ln in shown.splitlines()))
    return p.returncode, out


def cont(repo: Path, *args: str) -> tuple[int, str]:
    return run(repo, "check_release_continuity.py", "--repo", str(repo), *args, root_flag=None)


def write_version(repo: Path, ver: str) -> None:
    put(repo, "src/version.py", f'APP_VERSION: str = "{ver}"\n')
    put(repo, "version.json", json.dumps({"version": ver}))
    put(repo, "setup.iss", f'#define ReleaseVersion "{ver}"\n')


class Env:
    """Remoto bare LOCAL + clone de trabalho + 'outra maquina' (tambem clone local)."""

    def __init__(self, base: Path, name: str) -> None:
        self.bare, self.work, self.other = base / f"{name}.git", base / f"{name}_work", base / f"{name}_other"
        for d in (self.bare, self.work):
            d.mkdir(parents=True)
        git(self.bare, "init", "-q", "--bare", "-b", "main")
        git(self.work, "init", "-q", "-b", "main")
        git(self.work, "config", "core.autocrlf", "false")
        git(self.work, "remote", "add", "origin", str(self.bare))
        put(self.work, ".gitignore", "bin/\nobj/\n.local/\n")
        write_version(self.work, "1.0.0")
        put(self.work, "CHANGELOG.md", "# Changelog\n\n## [1.0.0] - 2026-01-01\n\n- inicial\n")
        commit(self.work, "initial")
        git(self.work, "tag", "v1.0.0")
        git(self.work, "push", "-q", "origin", "main", "--tags")
        git(self.work, "fetch", "-q", "origin")
        git(self.bare.parent, "clone", "-q", str(self.bare), str(self.other))

    def release_commit(self, repo: Path, ver: str) -> str:
        write_version(repo, ver)
        cl = (repo / "CHANGELOG.md").read_text(encoding="utf-8")
        put(repo, "CHANGELOG.md", cl.replace("# Changelog\n", f"# Changelog\n\n## [{ver}] - 2026-02-01\n\n- novo\n", 1))
        return commit(repo, f"release: v{ver}")


def version_py(app: str, entries: list[tuple[str, list[str]]]) -> str:
    body = ""
    for v, ch in entries:
        items = "".join(f"            {c!r},\n" for c in ch)
        body += f'    {{"version": "{v}", "date": "2026-01-01", "changes": [\n{items}        ]}},\n'
    return f'APP_VERSION: str = "{app}"\nBUILD_DATE: str = "2026-01-01"\nCHANGELOG: list[dict] = [\n{body}]\n'


def new_repo(base: Path, name: str) -> Path:
    r = base / name
    r.mkdir(parents=True)
    git(r, "init", "-q", "-b", "main")
    git(r, "config", "core.autocrlf", "false")
    return r


def case(hid: str, title: str, condition: str, expected: str):  # type: ignore[no-untyped-def]  # decorador local
    def deco(fn):  # type: ignore[no-untyped-def]
        def wrapper() -> None:
            TRANSCRIPT.append(f"\n## {hid}: {title}\nCondicao simulada: {condition}\nEsperado: {expected}")
            try:
                obtained, ok = fn()
            except Exception as exc:  # noqa: BLE001 - qualquer falha e registrada, nunca escondida
                obtained, ok = f"EXCECAO NO CENARIO: {exc!r}", False
            TRANSCRIPT.append(f"Obtido: {obtained}\nSituacao: {'OK (esperado observado)' if ok else 'FALHOU'}")
            RESULTS.append({"id": hid, "titulo": title, "condicao": condition, "esperado": expected,
                            "obtido": obtained, "ok": ok})
        wrapper.__name__ = hid
        return wrapper
    return deco


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--tools-dir", help="pasta Scripts da venv local com ruff (H11); sem ela H11 fica NAO MEDIDO")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    base = Path(tempfile.mkdtemp(prefix="h_scn_"))
    hist = [("1.0.0", ["Historico um."]), ("0.9.0", ["Historico sem commit proprio."])]

    @case("H01", "Branch local desatualizada", "outra maquina publica commit no remoto SIMULADO; a ref local origin/main nao e atualizada",
          "release com prova de frescor local BLOQUEIA (CONT-A04); --offline BLOQUEIA (CONT-A06); depois de atualizar, libera")
    def h01():  # type: ignore[no-untyped-def]
        e = Env(base, "h01")
        put(e.other, "x.txt", "novo no remoto")
        git(e.other, "config", "core.autocrlf", "false")
        commit(e.other, "remoto avanca")
        git(e.other, "push", "-q", "origin", "main")
        e.release_commit(e.work, "1.0.1")
        a, oa = cont(e.work, "--mode", "release")
        b, ob = cont(e.work, "--mode", "release", "--offline")
        e2 = Env(base, "h01b")  # caso positivo: ref atualizada (fetch no remoto SIMULADO local + ff-only) e release novo
        git(e2.other, "config", "core.autocrlf", "false")
        put(e2.other, "x.txt", "novo no remoto")
        commit(e2.other, "remoto avanca")
        git(e2.other, "push", "-q", "origin", "main")
        git(e2.work, "fetch", "-q", "origin")
        git(e2.work, "merge", "-q", "--ff-only", "origin/main")
        e2.release_commit(e2.work, "1.0.1")
        c, oc = cont(e2.work, "--mode", "release")
        return (f"desatualizada={a} (CONT-A04: {'CONT-A04' in oa}); offline={b} (CONT-A06: {'CONT-A06' in ob}); apos atualizar={c}",
                a == 1 and b == 1 and c == 0 and "CONT-A04" in oa and "CONT-A06" in ob)

    @case("H02", "Historico divergente", "commit local e commit remoto a partir da mesma base", "BLOQUEIA (CONT-B01)")
    def h02():  # type: ignore[no-untyped-def]
        e = Env(base, "h02")
        git(e.other, "config", "core.autocrlf", "false")
        put(e.other, "r.txt", "remoto")
        commit(e.other, "remoto")
        git(e.other, "push", "-q", "origin", "main")
        e.release_commit(e.work, "1.0.1")
        git(e.work, "fetch", "-q", "origin")
        rc, o = cont(e.work, "--mode", "release", "--allow-fetch")
        return f"exit={rc} (CONT-B01: {'CONT-B01' in o})", rc == 1 and "CONT-B01" in o

    @case("H03", "Versao duplicada", "novo commit reutiliza a versao 1.0.0 ja marcada com tag em outro commit", "BLOQUEIA (CONT-D03/D04)")
    def h03():  # type: ignore[no-untyped-def]
        e = Env(base, "h03")
        put(e.work, "novo.txt", "x")
        commit(e.work, "feat: x")
        rc, o = cont(e.work, "--mode", "ci", "--offline", "--expected-commit", git(e.work, "rev-parse", "HEAD"))
        return f"exit={rc} (D03/D04: {'CONT-D03' in o or 'CONT-D04' in o})", rc == 1 and ("CONT-D03" in o or "CONT-D04" in o)

    @case("H04", "Tag inconsistente", "tag v1.0.0 fixada por pin documentado e depois movida para outro commit", "BLOQUEIA (CONT-B04)")
    def h04():  # type: ignore[no-untyped-def]
        e = Env(base, "h04")
        pin = git(e.work, "rev-parse", "v1.0.0^{commit}")
        exc = base / "h04_exc.json"
        exc.write_text(json.dumps({"tag_pins": [{"tag": "v1.0.0", "sha": pin, "note": "pin de teste descartavel",
                                                  "date": "2026-12-21"}]}), encoding="utf-8")
        put(e.work, "y.txt", "y")
        commit(e.work, "feat: y")
        git(e.work, "tag", "-f", "v1.0.0", "HEAD")
        rc, o = cont(e.work, "--mode", "ci", "--offline", "--exceptions", str(exc))
        return f"exit={rc} (CONT-B04: {'CONT-B04' in o})", rc == 1 and "CONT-B04" in o

    @case("H05", "Changelog sem evidencia", "entrada nova sem 'Evidencia:'; depois commit inexistente; depois evidencia valida",
          "1o e 2o BLOQUEIAM; 3o libera")
    def h05():  # type: ignore[no-untyped-def]
        r = new_repo(base, "h05")
        put(r, "src/version.py", version_py("1.0.0", hist))
        put(r, "tests/test_feature.py", "def test_feature():\n    assert 1 == 1\n")
        commit(r, "release: v1.0.0")
        assert run(r, "check_changelog_evidence.py", "freeze")[0] == 0
        commit(r, "chore: freeze")
        put(r, "src/version.py", version_py("1.0.1", [("1.0.1", ["Nova sem prova."]), *hist]))
        rc1, _ = run(r, "check_changelog_evidence.py")
        put(r, "src/version.py", version_py("1.0.1", [("1.0.1", ["Nova.", "Evidência: commit deadbeef; arquivos app/f.py; requisito R1; teste tests/test_feature.py::test_feature"]), *hist]))
        rc2, _ = run(r, "check_changelog_evidence.py")
        put(r, "app/f.py", "V = 2\n")
        put(r, "tests/test_feature.py", "def test_feature():\n    assert 1 == 1\n\n\ndef test_new():\n    assert 2 == 2\n")
        sha = commit(r, "feat: f")
        put(r, "src/version.py", version_py("1.0.1", [("1.0.1", ["Nova.", f"Evidência: commit {sha[:10]}; arquivos app/f.py; requisito R1 valor 2; teste tests/test_feature.py::test_new"]), *hist]))
        rc3, _ = run(r, "check_changelog_evidence.py")
        return f"sem evidencia={rc1}; commit inexistente={rc2}; evidencia valida={rc3}", (rc1, rc2, rc3) == (1, 1, 0)

    def mk_manifest_repo(name: str) -> Path:
        r = new_repo(base, name)
        put(r, "src/version.py", 'APP_VERSION: str = "9.9.9"\n')
        for n in PLUGINS:
            put(r, f"plugin/{n}/plugin_version.txt", "0.1.0\n")
        put(r, "plugin/CustomShop/bin/CustomShop.dll", b"DLL-A")
        put(r, "docs/rep.md", "relatorio\n")
        put(r, "docs/tests.json", json.dumps({"exit_code": 0, "passed": 3, "failed": 0}))
        put(r, "docs/gates.json", json.dumps({"gates": []}))
        commit(r, "base")
        return r

    ev = ["--test-evidence", "docs/tests.json", "--audit-report", "docs/rep.md", "--gates-state", "docs/gates.json"]

    @case("H06", "Binario incompativel com o manifesto", "manifesto gerado; instalador externo e DLL rastreada trocados depois",
          "verify BLOQUEIA ('hash diverge'); binarios nao sao alterados pelo verificador")
    def h06():  # type: ignore[no-untyped-def]
        r = mk_manifest_repo("h06")
        exe = base / "setup_fake.exe"
        exe.write_bytes(b"instalador-v1")
        m = base / "m6.json"
        g, _ = run(r, "release_manifest.py", "generate", "--out", str(m), *ev, "--artifact", f"setup={exe}")
        ok, _ = run(r, "release_manifest.py", "verify", "--manifest", str(m), "--artifact", f"setup={exe}")
        exe.write_bytes(b"instalador-TROCADO")
        b1, o1 = run(r, "release_manifest.py", "verify", "--manifest", str(m), "--artifact", f"setup={exe}")
        put(r, "plugin/CustomShop/bin/CustomShop.dll", b"OUTRA-DLL")
        b2, o2 = run(r, "release_manifest.py", "verify", "--manifest", str(m), "--artifact", f"setup={exe}")
        return (f"generate={g}; verify integro={ok}; instalador trocado={b1}; DLL trocada={b2}",
                (g, ok, b1, b2) == (0, 0, 1, 1) and "hash diverge" in o1 and "hash diverge" in o2)

    @case("H07", "Arvore inadequada para publicacao", "arquivo nao rastreado + alteracao nao commitada", "generate recusa e verify BLOQUEIA (arvore suja)")
    def h07():  # type: ignore[no-untyped-def]
        r = mk_manifest_repo("h07")
        m = base / "m7.json"
        g0, _ = run(r, "release_manifest.py", "generate", "--out", str(m), *ev)
        put(r, "novo_nao_rastreado.txt", "x")
        g1, o1 = run(r, "release_manifest.py", "generate", "--out", str(base / "m7b.json"), *ev)
        v1, _ = run(r, "release_manifest.py", "verify", "--manifest", str(m))
        return f"generate limpo={g0}; generate sujo={g1}; verify sujo={v1}", (g0, g1, v1) == (0, 1, 1)

    @case("H09", "Credencial ficticia indevida em commit", "segredo FICTICIO (montado em runtime) em arquivo staged com o hook pre-commit ativo "
          "SOMENTE neste repositorio descartavel", "check_secrets e o hook BLOQUEIAM; o valor nao aparece na saida; commit limpo passa")
    def h09():  # type: ignore[no-untyped-def]
        r = new_repo(base, "h09")
        for n in ("check_secrets.py",):
            put(r, f"scripts/{n}", (SCRIPTS / n).read_bytes())
        for f in (ROOT / ".githooks").iterdir():
            put(r, f".githooks/{f.name}", f.read_bytes())
        put(r, "a.txt", "a\n")
        commit(r, "base")
        git(r, "config", "core.hooksPath", ".githooks")  # config LOCAL do repositorio DESCARTAVEL
        fake = "sk-" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8S9t0"
        put(r, "cfg.txt", f"OPENAI_API_KEY={fake}\n")
        git(r, "add", "cfg.txt")
        direct, od = run(r, "check_secrets.py", "--staged", "--repo", str(r), root_flag=None)
        p = subprocess.run(["git", "commit", "-q", "-m", "tenta"], cwd=r, capture_output=True, text=True,
                           env={**os.environ, **GENV, "ARKLAND_PYTHON": sys.executable}, check=False)
        TRANSCRIPT.append(f"$ git commit (hook pre-commit)\n  -> exit {p.returncode}\n     {(p.stdout + p.stderr).strip()[:300]}")
        git(r, "reset", "-q", "cfg.txt")
        (r / "cfg.txt").unlink()
        put(r, "b.txt", "limpo\n")
        git(r, "add", "b.txt")
        p2 = subprocess.run(["git", "commit", "-q", "-m", "limpo"], cwd=r, capture_output=True, text=True,
                            env={**os.environ, **GENV, "ARKLAND_PYTHON": sys.executable}, check=False)
        leaked = fake in od or fake in (p.stdout + p.stderr)
        return (f"check_secrets={direct}; hook={p.returncode}; valor vazou na saida={leaked}; commit limpo={p2.returncode}",
                direct != 0 and p.returncode != 0 and not leaked and p2.returncode == 0)

    @case("H10", "Teste desabilitado sem justificativa", "skip + assert removido + tolerancia maior; depois justificativa registrada",
          "sem justificativa BLOQUEIA; adicao legitima de teste NAO e bloqueada (justificativa: formato novo do check_test_integrity)")
    def h10():  # type: ignore[no-untyped-def]
        r = new_repo(base, "h10")
        put(r, "tests/test_a.py", "import pytest\n\n\ndef test_a():\n    assert 1 == 1\n    assert 2 == 2\n\n\n"
                                  "def test_t():\n    assert pytest.approx(1.0, rel=1e-6) == 1.0\n")
        commit(r, "base")
        git(r, "branch", "base")
        put(r, "tests/test_a.py", "import pytest\n\n\n@pytest.mark.skip(reason='flaky')\ndef test_a():\n    assert 1 == 1\n\n\n"
                                  "def test_t():\n    assert pytest.approx(1.0, rel=1e-1) == 1.0\n")
        commit(r, "test: desabilita")
        rc1, o1 = run(r, "check_test_integrity.py", "--base", "base")
        # A justificativa registrada passou a exigir o formato NOVO do check_test_integrity (Subagente 2: id exato,
        # reviewer/reviewer_independent/diff_sha256/commit); o roteiro cobre o BLOQUEIO e o caso positivo legitimo.
        r2 = new_repo(base, "h10b")
        put(r2, "tests/test_a.py", "from app import f\n\n\ndef test_a():\n    assert f(1) == 2\n")
        put(r2, "app.py", "def f(x):\n    return x + 1\n")
        commit(r2, "base")
        git(r2, "branch", "base")
        put(r2, "tests/test_a.py", "from app import f\n\n\ndef test_a():\n    assert f(1) == 2\n\n\ndef test_b():\n    assert f(2) == 3\n    assert f(0) == 1\n")
        commit(r2, "test: adiciona teste novo (legitimo)")
        rc2, _ = run(r2, "check_test_integrity.py", "--base", "base")
        return (f"sem justificativa={rc1} (skip/asserts/tolerancia/valor esperado detectados: "
                f"{all(k in o1 for k in ('skip_added', 'asserts_reduced', 'tolerance_increased'))}); teste novo legitimo={rc2}",
                rc1 == 1 and rc2 == 0 and all(k in o1 for k in ('skip_added', 'asserts_reduced', 'tolerance_increased')))

    @case("H11", "Novo diagnostico estatico", "baseline v2 com 3 F401; 2 sao corrigidos e 1 NOVO e introduzido (total CAI 3 -> 2)",
          "baseline v1 (por contagem) NAO acusa; a comparacao individual v2 BLOQUEIA o novo")
    def h11():  # type: ignore[no-untyped-def]
        if not args.tools_dir:
            return "NAO MEDIDO: --tools-dir nao informado (ruff local indisponivel)", False
        env = {"STATICBL_TOOLS_DIR": args.tools_dir}
        r = new_repo(base, "h11")
        cfg = r / "docs/audits/static_baseline/config"
        cfg.mkdir(parents=True)
        for f in (ROOT / "docs/audits/static_baseline/config").iterdir():
            (cfg / f.name).write_bytes(f.read_bytes())
        put(r, "src/a.py", "import os\nimport sys\nimport json\n\n\ndef f() -> int:\n    return 1\n")
        put(r, "src/b.py", "def g() -> int:\n    return 2\n")
        commit(r, "base")
        t = ["--tools", "ruff"]
        u, _ = run(r, "static_analysis_baseline.py", *t, "update", "--initial", env=env)
        m, _ = run(r, "static_analysis_baseline.py", *t, "measure", "--out", "docs/audits/static_baseline/baseline_v2.json", env=env)
        put(r, "src/a.py", "import os\n\n\ndef f() -> int:\n    return 1\n")  # corrige 2
        put(r, "src/b.py", "import re\n\n\ndef g() -> int:\n    return 2\n")  # introduz 1 novo
        v1, _ = run(r, "static_analysis_baseline.py", *t, "check", env=env)
        v2, o2 = run(r, "static_analysis_baseline.py", *t, "compare", env=env)
        return (f"update={u}; measure={m}; check v1 (por contagem)={v1}; compare v2={v2} (novo apontado: {'src/b.py' in o2 and '[novo]' in o2})",
                (u, m, v1, v2) == (0, 0, 0, 1) and "src/b.py" in o2 and "[novo]" in o2)

    @case("H12", "Falha de validacao antes de release", "orquestrador REAL, arvore suja, sem evidencias, sem ancora; nenhum acesso ao remoto",
          "release e prepare BLOQUEIAM; HEAD e tags inalterados; remote-proof padrao e offline")
    def h12():  # type: ignore[no-untyped-def]
        r = new_repo(base, "h12")
        put(r, ".gitignore", ".local/\n")
        put(r, "README.md", "x\n")
        commit(r, "base")
        git(r, "branch", "base")
        put(r, "sujo.txt", "pendente")
        head = git(r, "rev-parse", "HEAD")
        rc, o = run(r, "check_release_gates.py", "--base", "base")
        rcp, _ = run(r, "check_release_gates.py", "--base", "base", "--mode", "prepare")
        return (f"release={rc}; prepare={rcp}; tags='{git(r, 'tag', '--list')}'; HEAD inalterado={git(r, 'rev-parse', 'HEAD') == head}",
                rc == 1 and rcp == 1 and git(r, "tag", "--list") == "" and "BLOQUEIO" in o)

    @case("H13", "Sessao interrompida com alteracoes pendentes", "sessao reivindica escopo, edita, para o heartbeat (relogio simulado +2h)",
          "marcada abandonada; arquivos PRESERVADOS; novo claim sobreposto BLOQUEADO ate revisao humana")
    def h13():  # type: ignore[no-untyped-def]
        reg = base / "reg13"
        reg.mkdir()
        wt = new_repo(base, "wt13")
        put(wt, "a.txt", "base")
        commit(wt, "base")
        put(wt, "a.txt", "alteracao PENDENTE")
        put(wt, "novo_pendente.txt", "novo pendente")
        c0, _ = run(reg, "agent_task_registry.py", "claim", "--id", "s-a", "--agent", "A", "--worktree", str(wt), "--branch", "b-a",
                    "--scope", "a.txt", "novo_pendente.txt")
        later = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
        d, od = run(reg, "agent_task_registry.py", "detect-stale", env={"ARKLAND_AGENT_NOW": later})
        c1, _ = run(reg, "agent_task_registry.py", "claim", "--id", "s-b", "--agent", "B", "--worktree", str(wt), "--branch", "b-b",
                    "--scope", "a.txt", env={"ARKLAND_AGENT_NOW": later})
        kept = (wt / "a.txt").read_text() == "alteracao PENDENTE" and (wt / "novo_pendente.txt").exists()
        rv, _ = run(reg, "agent_task_registry.py", "review", "--id", "s-a", "--reviewer", "humano-simulado", "--decision", "preservar")
        c2, _ = run(reg, "agent_task_registry.py", "claim", "--id", "s-b", "--agent", "B", "--worktree", str(wt), "--branch", "b-b",
                    "--scope", "a.txt", env={"ARKLAND_AGENT_NOW": later})
        return (f"claim A={c0}; detect-stale={d}; claim B sobreposto={c1}; preservados={kept}; review={rv}; claim B apos revisao={c2}",
                (c0, d, c1, rv, c2) == (0, 1, 1, 0, 0) and kept)

    @case("H15", "Informacao obrigatoria indisponivel", "baseline de changelog ausente; base de teste inexistente; manifesto ausente; "
          "scripts de gate ausentes; ancora de validadores ausente", "todos BLOQUEIAM (exit != 0)")
    def h15():  # type: ignore[no-untyped-def]
        r = new_repo(base, "h15")
        put(r, "src/version.py", version_py("1.0.0", hist))
        put(r, "README.md", "x\n")
        commit(r, "base")
        a, _ = run(r, "check_changelog_evidence.py")
        b, _ = run(r, "check_test_integrity.py", "--base", "ref-inexistente")
        c, _ = run(r, "release_manifest.py", "verify", "--manifest", str(base / "nao_existe.json"))
        d, od = run(r, "check_release_gates.py", "--scripts-dir", str(base / "scripts_vazio"), "--base", "main")
        e, _ = run(r, "validator_integrity.py", "verify", "--require-anchor")
        return (f"changelog sem baseline={a}; base inexistente={b}; manifesto ausente={c}; gates sem scripts={d}; validadores sem manifesto={e}",
                all(x != 0 for x in (a, b, c, d, e)))

    for fn in (h01, h02, h03, h04, h05, h06, h07, h09, h10, h11, h12, h13, h15):
        fn()

    def scrub(text: str) -> str:  # sem caminhos do host nas evidencias
        for raw, tag in ((str(base), "<DESCARTAVEL>"), (str(out), "<SAIDA>"), (str(ROOT), "<REPO>")):
            for variant in (raw, raw.replace("\\", "/"), raw.replace("\\", "\\\\")):
                text = text.replace(variant, tag)
        return re.sub(r"[A-Za-z]:(?:\\+|/)Users(?:\\+|/)[^\s'\"|]*", "<CAMINHO-DO-HOST>", text)

    (out / "h_scenarios_transcript.txt").write_text(scrub("\n".join(TRANSCRIPT)) + "\n", encoding="utf-8")
    (out / "h_scenarios_result.json").write_text(scrub(json.dumps(RESULTS, indent=1, ensure_ascii=False)) + "\n", encoding="utf-8")
    shutil.rmtree(base, ignore_errors=True)
    bad = [r["id"] for r in RESULTS if not r["ok"]]
    print(f"cenarios: {len(RESULTS)}; falhas: {bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
