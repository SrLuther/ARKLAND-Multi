from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lumo_gateway import LumoGatewayRunner
from chat_arkland_discord import ChatDiscordTransport


def make_runner(settings: dict[str, object]) -> LumoGatewayRunner:
    return LumoGatewayRunner(
        load_settings=lambda: dict(settings),
        save_settings=lambda _settings: None,
        source_provider=lambda _source: {"ok": False},
        audit_event=lambda *_args, **_kwargs: None,
    )


def test_reconfigure_rejects_game_chat_without_its_dedicated_channel() -> None:
    runner = make_runner({
        "lumo_game_chat_enabled": True,
        "lumo_assistant_enabled": False,
        "lumo_bot_token": "token",
        "lumo_guild_id": "76543210987654321",
        "lumo_game_chat_channel_id": "",
    })

    ok, message = runner.reconfigure()

    assert not ok
    assert "canal dedicado" in message


def test_gateway_dispatches_messages_to_chat_transport_when_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each Gateway message reaches the ChatArkland transport exactly once.

    The transport is owned by the runner for its whole lifetime (v1.12.52
    design), so its mirror snapshot stays visible after the Gateway stops.
    """
    calls: list[str] = []
    guild = SimpleNamespace(id=76543210987654321)
    channel = SimpleNamespace(id=98765432109876543, guild=guild)
    message = SimpleNamespace(
        id="1", guild=guild, channel=channel, content="",
        author=SimpleNamespace(id=456, bot=False), webhook_id=None, mentions=[],
    )

    class FakeIntents:
        guilds = False
        messages = False
        message_content = False

        @classmethod
        def none(cls):
            return cls()

    class FakeDiscordClient:
        def __init__(self, *, intents):
            self.intents = intents
            self.closed = False

        async def start(self, _token: str, *, reconnect: bool):
            assert reconnect is True
            self.user = SimpleNamespace(id=123)
            await self.on_message(message)
            self.closed = True

        def is_closed(self):
            return self.closed

    class FakeTransport:
        def __init__(self, _load_settings, relay_handler=None):
            self.relay_handler = relay_handler

        async def incoming(self, _client, _message):
            calls.append("incoming")

        async def run(self, client):
            while not client.is_closed():
                await asyncio.sleep(0.001)

        def mirror_snapshot(self):
            return {"enabled": True, "ready": True}

    settings = {
        "lumo_game_chat_enabled": True,
        "lumo_assistant_enabled": False,
        "lumo_bot_token": "token",
        "lumo_guild_id": "76543210987654321",
        "lumo_game_chat_channel_id": "98765432109876543",
    }
    monkeypatch.setitem(sys.modules, "discord", SimpleNamespace(Intents=FakeIntents, Client=FakeDiscordClient))
    monkeypatch.setitem(sys.modules, "chat_arkland_discord", SimpleNamespace(ChatDiscordTransport=FakeTransport))

    runner = make_runner(settings)
    runner._run("token")

    assert calls == ["incoming"]  # no duplicate dispatch from on_message and _on_message
    assert runner.snapshot()["state"] == "stopped"
    assert runner.snapshot()["chat_channel_mirror"] == {"enabled": True, "ready": True}


@pytest.mark.xfail(strict=True, reason="ChatDiscordTransport.normalizes() never checked lumo_game_chat_enabled (main and v1.12.52 are identical); decide whether capture must stop when Lumo game chat is disabled")
def test_discord_capture_requires_the_explicit_game_chat_channel() -> None:
    settings = {
        "lumo_game_chat_enabled": True,
        "lumo_guild_id": "76543210987654321",
        "lumo_game_chat_channel_id": "98765432109876543",
    }
    transport = ChatDiscordTransport(lambda: settings)
    client = SimpleNamespace(user=SimpleNamespace(id=123))
    message = SimpleNamespace(
        guild=SimpleNamespace(id=76543210987654321),
        channel=SimpleNamespace(id=98765432109876543),
        author=SimpleNamespace(id=456, bot=False),
        webhook_id=None,
    )

    assert transport.normalizes(client, message)
    settings["lumo_game_chat_enabled"] = False
    assert not transport.normalizes(client, message)

