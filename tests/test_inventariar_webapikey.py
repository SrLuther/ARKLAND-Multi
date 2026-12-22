"""Inventário da WebApiKey: classifica sem nunca expor valores."""
from __future__ import annotations

import json
from pathlib import Path

from scripts.inventariar_webapikey import classify, main, scan

FAKE = "FAKE-NOT-A-SECRET-0001"


def test_states_without_values(tmp_path: Path, capsys: object) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "config.json").write_text(json.dumps({"Settings": {"WebApiKey": FAKE}}))
    (tmp_path / "b.json").write_text("{}")
    (tmp_path / "catalog.json").write_text(json.dumps({"Settings": {"WebApiKey": ""}}))
    (tmp_path / "config.json").write_text("{nao json")
    assert classify(tmp_path / "a" / "config.json") == "presente"
    assert classify(tmp_path / "catalog.json") == "vazia"
    assert classify(tmp_path / "config.json") is None
    assert {r["estado"] for r in scan([tmp_path])} == {"presente", "vazia"}
    assert main(["--root", str(tmp_path)]) == 0
    assert FAKE not in capsys.readouterr().out  # type: ignore[attr-defined]  # capsys tipado como object de propósito
