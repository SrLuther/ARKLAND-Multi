"""WEB-03: persistência atômica do settings.json e leitura corrompida."""
import json
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import settings_store  # noqa: E402


def test_failed_write_keeps_previous_file_valid(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    settings_store.write_text_atomic(path, json.dumps({"a": 1}))

    def boom(*_a, **_k):
        raise OSError("disco cheio")
    monkeypatch.setattr(settings_store.os, "replace", boom)
    with pytest.raises(OSError):
        settings_store.write_text_atomic(path, json.dumps({"a": 2}))
    assert json.loads(path.read_text(encoding="utf-8")) == {"a": 1}
    assert not list(tmp_path.glob("*.tmp"))


def test_backup_keeps_last_valid_version(tmp_path):
    path = tmp_path / "settings.json"
    settings_store.write_text_atomic(path, json.dumps({"v": 1}))
    settings_store.write_text_atomic(path, json.dumps({"v": 2}))
    assert json.loads(path.with_name("settings.json.bak").read_text(encoding="utf-8")) == {"v": 1}


def test_corrupt_file_reads_from_backup_and_is_never_silently_defaulted(tmp_path):
    path = tmp_path / "settings.json"
    settings_store.write_text_atomic(path, json.dumps({"v": 1}))
    settings_store.write_text_atomic(path, json.dumps({"v": 2}))
    path.write_text('{"v": 3, "trunca', encoding="utf-8")
    assert settings_store.read_json_object(path) == {"v": 1}
    path.with_name("settings.json.bak").unlink()
    with pytest.raises(ValueError):
        settings_store.read_json_object(path)


def test_corrupt_file_is_preserved_before_being_overwritten(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text('{"lumo_bot_token": "x", "trunca', encoding="utf-8")
    settings_store.write_text_atomic(path, json.dumps({"novo": True}))
    kept = list(tmp_path.glob("settings.json.corrupt-*"))
    assert len(kept) == 1 and kept[0].read_text(encoding="utf-8").startswith('{"lumo_bot_token"')
    assert json.loads(path.read_text(encoding="utf-8")) == {"novo": True}


def test_concurrent_writers_always_leave_a_valid_file(tmp_path):
    path = tmp_path / "settings.json"
    settings_store.write_text_atomic(path, "{}")

    def worker(n):
        for i in range(20):
            settings_store.write_text_atomic(path, json.dumps({"w": n, "i": i}))
    threads = [threading.Thread(target=worker, args=(n,)) for n in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert isinstance(json.loads(path.read_text(encoding="utf-8")), dict)
