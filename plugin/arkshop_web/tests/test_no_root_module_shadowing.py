"""WEB-10/GIT-08: arquivos soltos na raiz do repositório não podem sombrear módulos do WebStore."""
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
WEB = REPO / "plugin" / "arkshop_web"


def test_no_webstore_module_is_duplicated_at_repository_root():
    root_names = {p.name for p in REPO.glob("*.py")} | {p.name for p in REPO.glob("*.js")} | {p.name for p in REPO.glob("*.css")}
    web_names = {p.name for p in WEB.glob("*.py")} | {p.name for p in (WEB / "static").glob("*")}
    assert sorted(root_names & web_names) == []


def test_app_keeps_webstore_directory_ahead_of_repository_root():
    source = (WEB / "app.py").read_text(encoding="utf-8")
    assert "sys.path.insert(0, str(_REPO_ROOT))" not in source
    assert "sys.path.append(str(_REPO_ROOT))" in source
