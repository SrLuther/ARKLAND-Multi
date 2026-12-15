"""Refresh observational ownership facts from stable ASE file copies.

Invoked by the plugin's background worker, never a placement callback. No game
objects, SQL, network, world saves or user-controlled shell commands are used.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile

_HERE = Path(__file__).resolve().parent
for _directory in (_HERE / "tools", _HERE.parent / "arkshop_web" / "vendor"):
    if _directory.is_dir():
        sys.path.insert(0, str(_directory))

from owner_directory import build_directory, profile_owner_fact  # noqa: E402

INDEXER_VERSION = '1.0.1'

_NAME = re.compile(r"[0-9]{1,20}\.(arktribe|arkprofile)")
_FOLDER = re.compile(r"[A-Za-z0-9_-]{1,64}")
MAX_FILE = 8 * 1024 * 1024
MAX_TOTAL = 64 * 1024 * 1024


def _files(folder: Path):
    result = sorted((p for p in folder.iterdir() if p.is_file() and _NAME.fullmatch(p.name)), key=lambda p: p.name)
    if len(result) > 1024:
        raise ValueError("owner_source_count")
    for path in result:
        if path.is_symlink() or path.resolve().parent != folder.resolve():
            raise ValueError("owner_source_path")
    return result


def _stable_bytes(path: Path):
    before = path.stat()
    if not 0 < before.st_size <= MAX_FILE:
        raise ValueError("owner_source_size")
    with path.open("rb") as handle:
        data = handle.read(MAX_FILE + 1)
    after = path.stat()
    if len(data) != before.st_size or (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ValueError("owner_source_changed")
    return data


def _save_folder(instance: Path, index: Path, expected_instance: str):
    saved = (instance / "ShooterGame" / "Saved").resolve()
    if not saved.is_relative_to(instance):
        raise ValueError("owner_source_path")
    # A previous scoped index may identify the save folder even when its hashes
    # have expired. It supplies a location, never authority for owner facts.
    if index.is_file() and index.stat().st_size <= 2 * 1024 * 1024:
        try:
            old = json.loads(index.read_text(encoding="utf-8-sig"))
        except (ValueError, UnicodeError):
            old = {}
        if not isinstance(old, dict):
            old = {}
        canonical = os.path.normcase(os.path.normpath(str(instance)))
        if (old.get("instance") == expected_instance
                and os.path.normcase(os.path.normpath(str(old.get("canonical_instance_path", "")))) == canonical):
            folder = str(old.get("saved_directory", ""))
            if _FOLDER.fullmatch(folder):
                candidate = saved / folder
                if candidate.is_dir() and not candidate.is_symlink() and candidate.resolve().parent == saved:
                    return candidate
    candidates = []
    directories = list(saved.iterdir())
    if len(directories) > 256:
        raise ValueError("owner_directory_count")
    for candidate in directories:
        if (candidate.is_dir() and not candidate.is_symlink() and _FOLDER.fullmatch(candidate.name)
                and candidate.resolve().parent == saved and _files(candidate)):
            candidates.append(candidate)
    if len(candidates) != 1:
        raise ValueError("owner_save_directory_ambiguous_or_missing")
    return candidates[0]


def refresh(instance: Path, expected_instance: str, index: Path, *, tribe_loader=None, profile_loader=None):
    instance, index = instance.resolve(), index.resolve()
    plugin = instance / "ShooterGame" / "Binaries" / "Win64" / "ArkApi" / "Plugins" / "StructureLimits"
    if index.parent != plugin.resolve() or index.name != "offline-owners.json":
        raise ValueError("owner_index_output_scope")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,96}", expected_instance):
        raise ValueError("owner_instance_id")
    folder = _save_folder(instance, index, expected_instance)
    files = _files(folder)
    if not files:
        raise ValueError("owner_sources_missing")
    total = 0
    copies, sources = {}, []
    for path in files:
        data = _stable_bytes(path)
        total += len(data)
        if total > MAX_TOTAL:
            raise ValueError("owner_source_budget")
        copies[path.name] = data
        sources.append({"name": path.name, "source": str(path), "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})
    if tribe_loader is None or profile_loader is None:
        from arkparser import Profile, Tribe
        tribe_loader, profile_loader = Tribe.load, Profile.load
    tribes, profiles, names = [], [], {}
    for path in files:
        obj = (tribe_loader if path.suffix == ".arktribe" else profile_loader)(copies[path.name])
        if obj.is_asa or getattr(obj, "parse_errors", []):
            raise ValueError("owner_source_unsupported_or_partial")
        if path.suffix == ".arktribe":
            tribes.append({"tribe_id": obj.tribe_id, "member_ids": obj.member_ids, "source": path.name})
            names[path.name] = str(obj.name or "")[:120]
        else:
            profiles.append(profile_owner_fact(obj, path.name))
    result = build_directory({"instance": expected_instance, "canonical_instance_path": str(instance), "files": sources}, tribes, profiles)
    # Track every observed profile too: later membership changes and new files
    # must trigger a refresh even when a profile did not prove solo ownership.
    result["sources"] = [{k: source[k] for k in ("name", "sha256", "bytes")} for source in sources]
    for tribe in result["tribes"]:
        tribe["name"] = names[tribe["source"]]
    result["automatic_refresh"] = True
    result["indexer_version"] = INDEXER_VERSION
    if [p.name for p in _files(folder)] != [p.name for p in files]:
        raise ValueError("owner_source_set_changed")
    for path in files:
        if _stable_bytes(path) != copies[path.name]:
            raise ValueError("owner_source_changed_during_parse")
    # Nothing is written before the complete copy/parse/recheck succeeds.
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=index.parent, delete=False) as handle:
            temporary = Path(handle.name)
            json.dump(result, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, index)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instance-path", type=Path, required=True)
    parser.add_argument("--instance", required=True)
    parser.add_argument("--index", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = refresh(args.instance_path, args.instance, args.index)
        print(json.dumps({"ok": True, "version": INDEXER_VERSION, "tribes": len(result["tribes"]), "solos": len(result["solos"])}))
        return 0
    except Exception as error:
        print(json.dumps({"ok": False, "error": str(error)}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
