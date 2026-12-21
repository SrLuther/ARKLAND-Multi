"""WEB-05: apenas um processo mantém o Gateway do Lumo (lock exclusivo do SO, falha fechada)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import lumo_gateway as gateway  # noqa: E402
from instance_lock import ExclusiveFileLock  # noqa: E402


def test_second_holder_is_refused_until_the_first_releases(tmp_path):
    path = tmp_path / "lumo_gateway.lock"
    first, second = ExclusiveFileLock(path), ExclusiveFileLock(path)
    assert first.acquire() and first.held
    assert first.acquire()  # idempotente para o mesmo dono
    assert not second.acquire() and not second.held
    first.release()
    first.release()  # idempotente
    assert second.acquire()
    second.release()


def test_unwritable_location_does_not_grant_the_lock(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    assert not ExclusiveFileLock(blocker / "sub" / "lock").acquire()


class _Refusing:
    def acquire(self):
        return False


@pytest.fixture
def restore_lock():
    yield
    gateway.set_exclusive_lock(None)


def test_gateway_does_not_start_when_another_process_holds_the_lock(restore_lock):
    settings = {"lumo_assistant_enabled": True, "lumo_bot_token": "token-fake", "lumo_guild_id": "123",
                "lumo_interaction_channel_id": "456"}
    runner = gateway.LumoGatewayRunner(lambda: dict(settings), lambda _s: None, lambda _k: {"ok": False},
                                       lambda *a, **k: None)
    gateway.set_exclusive_lock(_Refusing())
    ok, message = runner.reconfigure()
    assert not ok and "Outra instância" in message
    assert runner._thread is None
    assert runner.snapshot()["state"] == "error"
