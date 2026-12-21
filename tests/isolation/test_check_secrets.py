"""scripts/check_secrets.py em repositorio git descartavel, com credenciais FICTICIAS no formato real.

Cenario 9 do §17: credencial ficticia em commit e BLOQUEADA; placeholder passa; a saida nunca vaza
o valor. Nenhum segredo real e usado ou lido.
"""
from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

import pytest
from _iso_helpers import PY, REPO_ROOT

SCRIPT = REPO_ROOT / "scripts" / "check_secrets.py"
GIT_ID = ["-c", "user.name=Fake Tester", "-c", "user.email=fake@example.invalid"]

FAKE_NVIDIA = "nvapi-" + "A" * 60
FAKE_NVIDIA_MIXED = "nvapi-" + "".join(chr(65 + (i * 7) % 26) + str(i % 10) for i in range(30))
FAKE_DISCORD = "M" + "A" * 23 + "." + "B" * 6 + "." + "C" * 27
FAKE_PASSWORD = "Zq9" + "x7Lm" * 4 + "!w2"
FAKE_PLACEHOLDER = "FAKE-NOT-A-SECRET-0001"


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *GIT_ID, *args], check=True, capture_output=True, timeout=60)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    r = tmp_path / "repo"
    r.mkdir()
    _git(r, "init", "-q")
    return r


def _stage(repo: Path, rel: str, content: str, force: bool = False) -> None:
    p = repo / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    _git(repo, "add", *(["-f"] if force else []), rel)


def _check(repo: Path, child_env: dict[str, str], *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([PY, str(SCRIPT), "--repo", str(repo), *args], capture_output=True, text=True,
                          env=child_env, timeout=120)


def _no_leak(r: subprocess.CompletedProcess[str], *values: str) -> None:
    out = r.stdout + r.stderr
    for v in values:
        assert v not in out
        assert v[8:30] not in out


@pytest.mark.parametrize("secret,kind", [
    (FAKE_NVIDIA, "nvidia-api-key"),
    (FAKE_NVIDIA_MIXED, "nvidia-api-key"),
    (FAKE_DISCORD, "discord-token"),
])
def test_staged_fake_key_blocks_commit(repo: Path, child_env: dict[str, str], secret: str, kind: str) -> None:
    _stage(repo, "src/app.py", f'KEY = "{secret}"\n')
    r = _check(repo, child_env, "--staged")
    assert r.returncode == 1, r.stderr
    assert f"src/app.py:1:{kind} [" in r.stdout
    digest = hashlib.sha256(secret.encode()).hexdigest()[:4]
    assert f"[{digest}]" in r.stdout
    _no_leak(r, secret)


def test_placeholders_pass(repo: Path, child_env: dict[str, str]) -> None:
    _stage(repo, "plugin/X/bin/config.json",
           '{\n  "WebApiKey": "' + FAKE_PLACEHOLDER + '",\n  "RconPassword": "",\n  "Token": "CHANGE_ME"\n}\n')
    _stage(repo, "src/ok.py", 'api_key = os.environ["NVIDIA_API_KEY"]\npassword = ""\n')
    r = _check(repo, child_env, "--staged")
    assert r.returncode == 0, r.stdout + r.stderr


def test_protected_config_with_real_like_value_blocks(repo: Path, child_env: dict[str, str]) -> None:
    for rel in ("plugin/CustomShop/bin/config.json", "cloud_credentials.json", ".env"):
        content = (f'KEY_TOKEN={FAKE_PASSWORD}\n' if rel == ".env"
                   else '{\n  "WebApiKey": "' + FAKE_PASSWORD + '"\n}\n')
        _stage(repo, rel, content, force=True)
    r = _check(repo, child_env, "--staged")
    assert r.returncode == 1
    for rel in ("plugin/CustomShop/bin/config.json", "cloud_credentials.json", ".env"):
        assert f"{rel}:" in r.stdout
    _no_leak(r, FAKE_PASSWORD)


def test_protected_config_as_template_passes_and_example_not_protected(repo: Path, child_env: dict[str, str]) -> None:
    _stage(repo, "plugin/CustomShop/bin/config.json", '{\n  "WebApiKey": "",\n  "DbPassword": "CHANGE_ME"\n}\n',
           force=True)
    _stage(repo, "plugin/CustomShop/configs/config.json.example", '{\n  "WebApiKey": "sua chave aqui"\n}\n')
    assert _check(repo, child_env, "--staged").returncode == 0


def test_private_key_block_and_conn_string(repo: Path, child_env: dict[str, str]) -> None:
    _stage(repo, "k.txt", "-----BEGIN OPENSSH PRIVATE KEY-----\nAAAA\n-----END OPENSSH PRIVATE KEY-----\n")
    _stage(repo, "db.py", f'URL = "mysql://root:{FAKE_PASSWORD}@db.example.invalid/x"\n')
    _stage(repo, "id_rsa", "x\n")
    r = _check(repo, child_env, "--staged")
    assert r.returncode == 1
    assert "k.txt:1:private-key-block" in r.stdout
    assert "db.py:1:conn-string-password" in r.stdout
    assert "id_rsa:0:protected-key-file" in r.stdout
    _no_leak(r, FAKE_PASSWORD)


def test_only_added_lines_block_in_staged_but_all_reports(repo: Path, child_env: dict[str, str]) -> None:
    _stage(repo, "legacy.py", f'K = "{FAKE_NVIDIA}"\nx = 1\n')
    _git(repo, "commit", "-q", "-m", "legacy")
    (repo / "legacy.py").write_text(f'K = "{FAKE_NVIDIA}"\nx = 2\n', encoding="utf-8")
    _git(repo, "add", "legacy.py")
    assert _check(repo, child_env, "--staged").returncode == 0  # legado nao bloqueia edicoes alheias
    r = _check(repo, child_env, "--all")
    assert r.returncode == 1 and "legacy.py:1:nvidia-api-key" in r.stdout
    _no_leak(r, FAKE_NVIDIA)


def test_tracked_but_ignored_is_alerted_not_untracked(repo: Path, child_env: dict[str, str]) -> None:
    (repo / ".gitignore").write_text("secret_cfg.json\n", encoding="utf-8")
    _stage(repo, "secret_cfg.json", '{"WebApiKey": ""}\n', force=True)
    _git(repo, "add", ".gitignore")
    r = _check(repo, child_env, "--all")
    assert r.returncode == 0
    assert "ALERTA tracked-but-ignored: secret_cfg.json" in r.stderr
    assert _check(repo, child_env, "--all", "--fail-on-tracked-ignored").returncode == 1
    tracked = subprocess.run(["git", "-C", str(repo), "ls-files"], capture_output=True, text=True).stdout
    assert "secret_cfg.json" in tracked  # o script nao desrastreia nada


def test_fail_closed_outside_git_repo(tmp_path: Path, child_env: dict[str, str]) -> None:
    d = tmp_path / "not_a_repo"
    d.mkdir()
    r = _check(d, child_env, "--staged")
    assert r.returncode == 2
    assert "fail-closed" in r.stderr


def test_precommit_hook_calls_checker_in_staged_mode() -> None:
    hook = (REPO_ROOT / ".githooks" / "pre-commit").read_text(encoding="utf-8")
    assert "scripts/check_secrets.py" in hook and "--staged" in hook
    assert "exit 1" in hook


def test_opaque_alpha_key_in_strong_key_blocks_in_non_protected_file(repo: Path, child_env: dict[str, str]) -> None:
    """Regressao Fase 1.1: chave opaca so-letras (31 chars) em arquivo nao protegido nao pode passar."""
    opaque = "".join("qwertyuiopasdfghjklzxcvbnm"[(i * 7 + i // 3) % 26] for i in range(31))
    _stage(repo, "plugin/X/catalog.json", '{\n  "Settings": {\n    "WebApiKey": "' + opaque + '"\n  }\n}\n')
    r = _check(repo, child_env, "--staged")
    assert r.returncode == 1, r.stdout + r.stderr
    assert "plugin/X/catalog.json:3:secret-assignment [" in r.stdout
    _no_leak(r, opaque)


def test_alpha_identifier_values_remain_non_findings(repo: Path, child_env: dict[str, str]) -> None:
    """A nova regra nao deve acusar nomes de campo/identificadores: chave nao-forte ou valor curto/placeholder."""
    _stage(repo, "src/ok2.py", 'token_header_name = "authorizationheadernamevalue"\ntoken = "short"\n'
                               'api_key = "your_api_key_goes_here_please"\n')
    assert _check(repo, child_env, "--staged").returncode == 0


@pytest.mark.parametrize("rel", ["servers/m1/config.json.bak", "x/Config.Json.Bak", "backup.bak.config.json",
                                 "ARKLAND-recovery-backups/BK-1/notes.txt", ".git-credentials", "vault.kdbx"])
def test_sensitive_backup_filenames_block_even_with_innocuous_content(repo: Path, child_env: dict[str, str], rel: str) -> None:
    _stage(repo, rel, "nada sensivel aqui\n", force=True)
    r = _check(repo, child_env, "--staged")
    assert r.returncode == 1 and "sensitive-filename" in r.stdout


def test_forced_add_of_ignored_protected_config_blocks(repo: Path, child_env: dict[str, str]) -> None:
    (repo / ".gitignore").write_text("plugin/*/bin/config.json\n", encoding="utf-8")
    _stage(repo, "plugin/Novo/bin/config.json", '{"Settings": {"WebApiKey": ""}}\n', force=True)  # template vazio
    r = _check(repo, child_env, "--staged")
    assert r.returncode == 1 and "forced-add-ignored-sensitive" in r.stdout
    assert "WebApiKey" not in r.stdout


def test_example_templates_of_protected_names_still_pass(repo: Path, child_env: dict[str, str]) -> None:
    _stage(repo, "plugin/Novo/configs/config.json.example", '{"Settings": {"WebApiKey": ""}}\n')
    assert _check(repo, child_env, "--staged").returncode == 0
