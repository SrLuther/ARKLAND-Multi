"""Eco/duplicidade do Lumo no chat do jogo e independência da captura (WEB-06/07)."""
import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import lumo_gateway as gateway  # noqa: E402
from chat_arkland_discord import ChatDiscordTransport  # noqa: E402

BOT_ID = 999
CONFIG = {
    "lumo_game_chat_enabled": True, "lumo_game_chat_keywords_enabled": True,
    "lumo_game_chat_webhooks_enabled": True, "lumo_guild_id": "1", "lumo_game_chat_channel_id": "20",
    "lumo_bot_user_id": str(BOT_ID),
}


def _runner():
    return gateway.LumoGatewayRunner(lambda: dict(CONFIG), lambda _v: None, lambda _s: {"ok": False},
                                     lambda *a, **k: None)


def _channel(sent):
    async def send(text, **kwargs):
        sent.append(text)
        return NS(id=len(sent))
    return NS(id=20, guild=NS(id=1), send=send)


def _client():
    return NS(user=NS(id=BOT_ID))


def _message(channel, content, *, author_id=456, bot=False, webhook_id=None, message_id="m1"):
    return NS(id=message_id, guild=channel.guild, channel=channel, content=content, mentions=[],
              author=NS(id=author_id, bot=bot), webhook_id=webhook_id)


def test_lumo_never_answers_its_own_messages_or_bridge_lines_labelled_lumo():
    sent = []
    channel = _channel(sent)
    runner = _runner()

    async def scenario():
        await runner._on_message(_client(), _message(channel, "qual o site?", author_id=BOT_ID, bot=True, message_id="own"))
        await runner._on_message(_client(), _message(channel, "[12:00][Lumo] Lumo: qual o site?", author_id=7, bot=True,
                                                     webhook_id=5, message_id="bridge-lumo"))
    asyncio.run(scenario())
    assert sent == []


def test_same_game_event_delivered_twice_is_answered_once():
    """Evento verificado do hub + linha do webhook da ponte: uma única resposta."""
    sent = []
    channel = _channel(sent)
    runner = _runner()

    async def scenario():
        await runner._on_message(_client(), _message(channel, "[12:00][Mapa] Sobrevivente: qual o site?",
                                                     author_id=7, bot=True, webhook_id=5, message_id="w1"))
        await runner._on_verified_game_relay(_client(), channel, {"event_id": "e1", "steam_id": "765", "body": "qual o site?"})
    asyncio.run(scenario())
    assert len(sent) == 1


def test_greeting_mention_keeps_ten_minute_cooldown():
    sent = []
    channel = _channel(sent)
    runner = _runner()

    async def scenario():
        await runner._on_message(_client(), _message(channel, "lumo", message_id="a"))
        await runner._on_message(_client(), _message(channel, "oi lumo", author_id=789, message_id="b"))
    asyncio.run(scenario())
    assert len(sent) == 1


@pytest.mark.parametrize("lumo_enabled", [True, False])
@pytest.mark.parametrize("assistant_enabled", [True, False])
def test_discord_capture_is_independent_of_lumo_participation(lumo_enabled, assistant_enabled):
    """Captura (Chat Arkland) depende só de servidor+canal dedicado, nunca das flags do Lumo."""
    settings = {"lumo_game_chat_enabled": lumo_enabled, "lumo_assistant_enabled": assistant_enabled,
                "lumo_guild_id": "76543210987654321", "lumo_game_chat_channel_id": "98765432109876543"}
    transport = ChatDiscordTransport(lambda: settings)
    client = NS(user=NS(id=123))
    message = NS(guild=NS(id=76543210987654321), channel=NS(id=98765432109876543),
                 author=NS(id=456, bot=False), webhook_id=None)
    assert transport.normalizes(client, message)
    other = NS(guild=message.guild, channel=NS(id=1), author=message.author, webhook_id=None)
    assert not transport.normalizes(client, other)


def test_lumo_participation_requires_game_chat_flag():
    """Participação (respostas) exige lumo_game_chat_enabled mesmo com a captura ativa."""
    sent = []
    channel = _channel(sent)
    config = dict(CONFIG, lumo_game_chat_enabled=False)
    runner = gateway.LumoGatewayRunner(lambda: dict(config), lambda _v: None, lambda _s: {"ok": False},
                                       lambda *a, **k: None)
    asyncio.run(runner._on_message(_client(), _message(channel, "qual o site?")))
    assert sent == []
