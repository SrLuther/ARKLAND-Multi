"""Baseline v2 (T3, §13): identidade individual de diagnosticos; reducao do total NAO compensa diagnostico novo."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from .gates_helpers import ROOT, SCRIPTS, commit, init_repo, run_script, write

sys.path.insert(0, str(SCRIPTS))
import static_analysis_baseline as sab  # noqa: E402

FAKE_RUFF = '''import json, sys
if "--version" in sys.argv:
    print("fakeruff 9.9.9"); sys.exit(0)
files = sys.argv[sys.argv.index("--exit-zero") + 1:]
out = []
for f in files:
    for i, line in enumerate(open(f, encoding="utf-8"), 1):
        if "UNUSED" in line:
            out.append({"filename": f, "code": "F401", "message": "`" + line.split("UNUSED")[1].strip() + "` imported but unused",
                        "location": {"row": i, "column": 1}})
print(json.dumps(out))
'''


def _enrich(tmp_path: Path, files: dict[str, str], diags: list[tuple[str, str, str, str]]) -> list[dict]:
    for rel, text in files.items():
        write(tmp_path, rel, text)
    return sab.enrich({"ruff": diags}, tmp_path)


def test_normalize_message_removes_positions_and_paths() -> None:
    a = sab.normalize_message("Name 'x' is not defined at line 12 in C:\\Users\\u\\proj\\src\\a.py:12:5 (0x7ffd12)")
    b = sab.normalize_message("Name 'x' is not defined at line 99 in D:\\other\\src\\a.py:99:1 (0x1abc)")
    assert a == b and "12" not in a


def test_symbol_and_line_shift_tolerance(tmp_path: Path) -> None:
    src1 = "import os\n\n\ndef f():\n    x = UNUSED\n    return 1\n"
    src2 = "\n\n# comentario novo acima\n" + src1  # desloca 3 linhas
    d1 = _enrich(tmp_path, {"src/a.py": src1}, [("src/a.py", "F841", "unused", "5:5")])
    d2 = _enrich(tmp_path, {"src/a.py": src2}, [("src/a.py", "F841", "unused", "8:5")])
    assert d1[0]["symbol"] == "f" == d2[0]["symbol"] and d1[0]["ctx"] == d2[0]["ctx"]
    res = sab.classify(d1, d2)
    assert len(res["preexistente"]) == 1 and not res["novo"] and not res["resolvido"]


def test_total_reduction_does_not_hide_new_diagnostic(tmp_path: Path) -> None:
    base = _enrich(tmp_path, {"src/a.py": "def f():\n    a = 1\n    b = 2\n    c = 3\n    return 0\n",
                              "src/b.py": "def g():\n    return 0\n"},
                   [("src/a.py", "F841", "Local variable `a` is assigned to but never used", "2:5"),
                    ("src/a.py", "F841", "Local variable `b` is assigned to but never used", "3:5"),
                    ("src/a.py", "F841", "Local variable `c` is assigned to but never used", "4:5")])
    cur = _enrich(tmp_path, {"src/a.py": "def f():\n    a = 1\n    return 0\n",  # corrige 2
                             "src/b.py": "def g():\n    z = 5\n    return 0\n"},  # introduz 1 novo em OUTRO arquivo
                  [("src/a.py", "F841", "Local variable `a` is assigned to but never used", "2:5"),
                   ("src/b.py", "F841", "Local variable `z` is assigned to but never used", "2:5")])
    assert len(cur) < len(base)  # o total caiu (3 -> 2)
    res = sab.classify(base, cur)
    assert [d["file"] for d in res["novo"]] == ["src/b.py"]
    assert len(res["resolvido"]) == 2 and len(res["preexistente"]) == 1


def test_same_rule_same_file_different_symbol_is_new_not_hidden(tmp_path: Path) -> None:
    base = _enrich(tmp_path, {"src/a.py": "def f():\n    a = 1\n    return 0\n\n\ndef g():\n    return 1\n"},
                   [("src/a.py", "F841", "Local variable `a` is assigned to but never used", "2:5")])
    cur = _enrich(tmp_path, {"src/a.py": "def f():\n    return 0\n\n\ndef g():\n    q = 1\n    return 1\n"},
                  [("src/a.py", "F841", "Local variable `q` is assigned to but never used", "6:5")])
    res = sab.classify(base, cur)
    assert len(res["novo"]) == 1 and len(res["resolvido"]) == 1  # corrigir um NAO autoriza introduzir outro


def test_message_changed_is_altered_and_not_blocking_class(tmp_path: Path) -> None:
    src = "def f():\n    return foo()\n"
    base = _enrich(tmp_path, {"src/a.py": src}, [("src/a.py", "reportUndefinedVariable", '"foo" is not defined', "2:12")])
    cur = _enrich(tmp_path, {"src/a.py": src}, [("src/a.py", "reportUndefinedVariable", '"foo" is not defined (hint)', "2:12")])
    res = sab.classify(base, cur)
    assert len(res["alterado"]) == 1 and not res["novo"]


def test_duplicate_identical_diagnostics_are_counted_individually(tmp_path: Path) -> None:
    src = "def f():\n    x = 1\n    x = 1\n"
    one = _enrich(tmp_path, {"src/a.py": src}, [("src/a.py", "F841", "same", "2:5")])
    two = _enrich(tmp_path, {"src/a.py": src}, [("src/a.py", "F841", "same", "2:5"), ("src/a.py", "F841", "same", "2:5")])
    res = sab.classify(one, two)
    assert len(res["preexistente"]) == 1 and len(res["novo"]) == 1


def test_unparsable_file_is_indeterminate_and_blocks(tmp_path: Path) -> None:
    broken = "def f(:\n    pass\n"
    cur = _enrich(tmp_path, {"src/a.py": broken}, [("src/a.py", "syntax-error", "invalid syntax", "1:7")])
    res = sab.classify([], cur)
    assert cur[0]["symbol"] in ("<unparsed>", "<unreadable>") and len(res["indeterminado"]) == 1 and not res["novo"]


@pytest.fixture()
def fake_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    repo = init_repo(tmp_path / "r")
    cfg = repo / "docs/audits/static_baseline/config"
    cfg.mkdir(parents=True)
    for f in (ROOT / "docs/audits/static_baseline/config").iterdir():
        (cfg / f.name).write_bytes(f.read_bytes())
    fake = tmp_path / "fake_ruff.py"
    fake.write_text(FAKE_RUFF, encoding="utf-8")
    monkeypatch.setenv("ARKLAND_STATIC_TOOL_RUFF", json.dumps([sys.executable, str(fake)]))
    write(repo, "src/a.py", "import UNUSED_one\nimport UNUSED_two\nimport UNUSED_three\n\n\ndef f():\n    return 1\n")
    write(repo, "src/b.py", "def g():\n    return 2\n")
    commit(repo, "base")
    return repo


def _sab(repo: Path, *args: str):
    return run_script(SCRIPTS / "static_analysis_baseline.py", "--root", str(repo), "--tools", "ruff", *args, cwd=repo)


def test_measure_compare_cli_blocks_new_even_when_total_drops(fake_repo: Path) -> None:
    m = _sab(fake_repo, "measure", "--out", "docs/audits/static_baseline/baseline_v3.json")
    assert m.returncode == 0, m.stdout + m.stderr
    data = json.loads((fake_repo / "docs/audits/static_baseline/baseline_v3.json").read_text(encoding="utf-8"))
    assert data["schema"] == 2 and data["totals"] == {"ruff": 3} and len(data["diagnostics"]) == 3
    assert data["git"]["commit"] and data["git"]["tree"] and data["config_sha256"] and data["tool_commands"]["ruff"]
    assert data["legacy_v1"]["totals"] == {"ruff": 166, "mypy": 492, "pyright": 3508}
    assert _sab(fake_repo, "compare").returncode == 0  # sem mudanca: nada novo
    write(fake_repo, "src/a.py", "import UNUSED_one\n\n\ndef f():\n    return 1\n")  # resolve 2
    write(fake_repo, "src/b.py", "import UNUSED_novo\n\n\ndef g():\n    return 2\n")  # 1 novo
    c = _sab(fake_repo, "compare")
    assert c.returncode == 1 and "[novo]" in c.stdout and "src/b.py" in c.stdout, c.stdout
    assert "'resolvido': 2" in c.stdout


def test_measure_never_overwrites_existing_baseline(fake_repo: Path) -> None:
    assert _sab(fake_repo, "measure", "--out", "docs/audits/static_baseline/baseline_v3.json").returncode == 0
    r = _sab(fake_repo, "measure", "--out", "docs/audits/static_baseline/baseline_v3.json")
    assert r.returncode == 1 and "baseline_v3.json" in (r.stdout + r.stderr) and "BLOQUEIO" in r.stderr


def test_compare_blocks_when_config_changed(fake_repo: Path) -> None:
    assert _sab(fake_repo, "measure", "--out", "docs/audits/static_baseline/baseline_v3.json").returncode == 0
    cfg = fake_repo / "docs/audits/static_baseline/config/mypy.ini"
    cfg.write_text(cfg.read_text(encoding="utf-8") + "\n# alterado\n", encoding="utf-8")
    assert _sab(fake_repo, "compare").returncode == 2  # fail-closed: configuracao divergente


def test_bootstrap_refuses_network_without_explicit_flag() -> None:
    with pytest.raises(sab.BaselineError, match="allow-network"):
        sab.bootstrap(False)


def test_historical_baseline_v1_is_preserved() -> None:
    v1 = json.loads((ROOT / "docs/audits/static_baseline/baseline.json").read_text(encoding="utf-8"))
    assert v1["schema"] == 1 and v1["totals"] == {"ruff": 166, "mypy": 492, "pyright": 3508}


def test_environment_drift_detects_python_and_package_changes() -> None:
    base = {"python": "3.12.9", "packages_sha256": "a" * 64}
    assert sab.environment_drift(base, dict(base)) == []
    d = sab.environment_drift(base, {"python": "3.13.1", "packages_sha256": "b" * 64})
    assert len(d) == 2 and any(x.startswith("python") for x in d) and any(x.startswith("packages_sha256") for x in d)


def test_compare_blocks_on_environment_drift_unless_allowed(fake_repo: Path) -> None:
    out = fake_repo / "docs/audits/static_baseline/baseline_v3.json"
    assert _sab(fake_repo, "measure", "--out", str(out.relative_to(fake_repo))).returncode == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    data["environment"]["packages_sha256"] = "f" * 64
    out.write_text(json.dumps(data), encoding="utf-8")
    r = _sab(fake_repo, "compare")
    assert r.returncode == 1 and "ambiente de análise difere" in r.stderr
    ok = _sab(fake_repo, "compare", "--allow-env-drift")
    assert ok.returncode == 0 and "AVISO: ambiente de análise difere" in ok.stderr


def test_current_baseline_is_v3_and_historical_v1_v2_are_preserved() -> None:
    """compare usa a v3 por padrao; v1 e v2 permanecem intactas (nao sobrescritas) e v3 deriva da mesma arvore/config."""
    assert sab.BASELINE_CURRENT_REL.endswith("baseline_v3.json") and sab.BASELINE_V2_REL.endswith("baseline_v2.json")
    assert sab.build_parser().parse_args(["compare"]).baseline == sab.BASELINE_V3_REL
    base = ROOT / "docs/audits/static_baseline"
    v2 = json.loads((base / "baseline_v2.json").read_text(encoding="utf-8"))
    v3 = json.loads((base / "baseline_v3.json").read_text(encoding="utf-8"))
    assert v2["totals"] == {"ruff": 166, "mypy": 492, "pyright": 3508}
    assert v3["totals"] == {"ruff": 166, "mypy": 492, "pyright": 2592} and v3["schema"] == 2
    assert v3["git"]["commit"] == v2["git"]["commit"] and v3["git"]["tree"] == v2["git"]["tree"]  # mesma arvore de referencia
    assert v3["config_sha256"] == v2["config_sha256"] and v3["scope"]["files_sha256"] == v2["scope"]["files_sha256"]
    assert v3["rebaseline"]["id"] == "P2B-STATIC-001"


def test_v3_does_not_hide_ruff_mypy_and_only_drops_unresolved_imports() -> None:
    """A v3 so difere da v2 no pyright; o que sai e reportMissingImports (imports passaram a resolver)."""
    base = ROOT / "docs/audits/static_baseline"
    v2 = json.loads((base / "baseline_v2.json").read_text(encoding="utf-8"))["diagnostics"]
    v3 = json.loads((base / "baseline_v3.json").read_text(encoding="utf-8"))["diagnostics"]
    key = lambda d: (d["tool"], d["rule"], d["file"], d["symbol"], d["message"])  # noqa: E731
    from collections import Counter
    for tool in ("ruff", "mypy"):
        assert Counter(key(d) for d in v2 if d["tool"] == tool) == Counter(key(d) for d in v3 if d["tool"] == tool)
    dropped = Counter(key(d) for d in v2 if d["tool"] == "pyright") - Counter(key(d) for d in v3 if d["tool"] == "pyright")
    missing = sum(n for k, n in dropped.items() if k[1] == "reportMissingImports")
    assert missing >= 0.95 * sum(dropped.values())  # >=95% do que saiu sao imports agora resolvidos
