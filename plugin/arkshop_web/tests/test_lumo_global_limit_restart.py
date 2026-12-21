"""Limite GLOBAL de 6 h entre anúncios automáticos do Lumo (fase 2b).

O operador confirmou 6 h mínimas somando TODOS os canais (principal e Chat do
Jogo), inclusive com canais separados, e que o estado sobrevive a reinícios.
Relógio falso, canais falsos e settings em memória; nenhum acesso externo.
"""
import asyncio
import copy
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import lumo_gateway as gateway  # noqa: E402
from chat_arkland_discord import ChatDiscordTransport, chat_code_block  # noqa: E402

BOT_ID = 999
START = datetime(2026, 12, 17, 12, tzinfo=timezone.utc)
SIX_HOURS = timedelta(hours=6)


class FakeChannel:
    def __init__(self, channel_id, clock, sink):
        self.id = channel_id
        self.clock = clock
        self.sink = sink  # lista compartilhada: todos os envios, de qualquer canal
        self.history_messages = [NS(author=NS(id=123, bot=False), webhook_id=None)]

    async def send(self, *args, **kwargs):
        self.sink.append(self.clock[0])
        message = NS(id=len(self.sink), author=NS(id=BOT_ID, bot=True), webhook_id=None)
        self.history_messages.insert(0, message)
        return message

    def history(self, limit=1):
        items = list(self.history_messages[:limit])

        async def generator():
            for item in items:
                yield item
        return generator()


def _settings(shared):
    return {
        "lumo_assistant_enabled": True,
        "lumo_game_chat_enabled": True,
        "lumo_game_chat_announcements_enabled": True,
        "lumo_game_general_announcements_enabled": True,
        "lumo_game_chat_channel_id": "20",
        "lumo_interaction_channel_id": "20" if shared else "10",
        "lumo_auto_betland_enabled": True,
        "lumo_auto_betland_next_at": START.isoformat(),
        "lumo_game_general_next_at": START.isoformat(),
    }


def _source(kind):
    if kind == "game_audience":
        return {"ok": True, "has_players": True, "confirmed_players": 3}
    return {"ok": True, "enabled": True, "polls": [],
            "campaign": {"status": "ACTIVE", "prize_amber_total": 100, "seconds_remaining": 3600,
                         "draw_at_display": "x", "amber_random_price": 1, "amber_reserve_price": 2}}


def _run(monkeypatch, *, shared, human_every_hours, restart_every_minutes=None, fail_saves=False,
         hours=48):
    current = [START]

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return current[0]
    monkeypatch.setattr(gateway, "datetime", Clock)
    settings = _settings(shared)
    sink: list[datetime] = []
    broken = {"on": False}

    def save(value):
        if broken["on"]:
            raise OSError("disco indisponivel")
        settings.update(copy.deepcopy(value))

    def build():
        # "Reinício": novo runner, mesmo estado persistido em settings.
        return gateway.LumoGatewayRunner(lambda: copy.deepcopy(settings), save, _source, lambda *a, **k: None)

    runner = build()
    game = FakeChannel(20, current, sink)
    main = game if shared else FakeChannel(10, current, sink)
    channels = {20: game, 10: main}
    client = NS(user=NS(id=BOT_ID), get_channel=lambda cid: channels.get(cid), is_closed=lambda: False)

    async def go():
        nonlocal runner
        next_human = START + timedelta(hours=human_every_hours) if human_every_hours else None
        minute = 0
        while current[0] < START + timedelta(hours=hours):
            if next_human and current[0] >= next_human:
                for channel in {id(main): main, id(game): game}.values():
                    channel.history_messages.insert(0, NS(author=NS(id=123, bot=False), webhook_id=None))
                next_human += timedelta(hours=human_every_hours)
            if restart_every_minutes and minute and minute % restart_every_minutes == 0:
                runner = build()
            broken["on"] = fail_saves and bool(sink) and current[0] < sink[0] + timedelta(minutes=2)
            await runner._scheduler_tick(client)
            current[0] += timedelta(minutes=1)
            minute += 1
    asyncio.run(go())
    return sink, settings


def _gaps(times):
    return [b - a for a, b in zip(times, times[1:])]


@pytest.mark.parametrize("shared", [True, False])
@pytest.mark.parametrize("human_every_hours", [None, 1])
def test_all_channels_together_never_exceed_one_announcement_per_six_hours(monkeypatch, shared, human_every_hours):
    sink, _ = _run(monkeypatch, shared=shared, human_every_hours=human_every_hours)
    assert sink, "esperava ao menos o primeiro anúncio"
    assert all(gap >= SIX_HOURS for gap in _gaps(sink)), _gaps(sink)
    assert len(sink) <= 9  # 48 h / 6 h + o primeiro


@pytest.mark.parametrize("shared", [True, False])
@pytest.mark.parametrize("human_every_hours", [None, 1])
def test_restart_in_the_middle_keeps_the_global_limit(monkeypatch, shared, human_every_hours):
    """Reinicia o gateway a cada 7 min durante 48 h: o estado persistido basta."""
    sink, _ = _run(monkeypatch, shared=shared, human_every_hours=human_every_hours, restart_every_minutes=7)
    assert sink
    assert all(gap >= SIX_HOURS for gap in _gaps(sink)), _gaps(sink)


@pytest.mark.parametrize("shared", [True, False])
def test_failed_state_save_after_send_does_not_reopen_the_window(monkeypatch, shared):
    """WEB-04: gravar o carimbo falhou após o envio; sem reenvio dentro das 6 h."""
    sink, _ = _run(monkeypatch, shared=shared, human_every_hours=1, fail_saves=True, hours=12)
    assert all(gap >= SIX_HOURS for gap in _gaps(sink)), _gaps(sink)


def test_switching_channel_cannot_bypass_the_interval(monkeypatch):
    """Anúncio recente no canal do jogo bloqueia o canal principal (e vice-versa)."""
    sink, settings = _run(monkeypatch, shared=False, human_every_hours=1, hours=5)
    assert len(sink) == 1, sink
    assert any(settings.get(key) for key in gateway._MAIN_STAMP_KEYS + gateway._GAME_STAMP_KEYS)


def test_relay_block_is_recognised_without_nonce_after_restart():
    """Relay antigo lido do histórico REST (sem nonce, transporte novo) não é anúncio do Lumo."""
    transport = ChatDiscordTransport(lambda: {})
    relay = NS(id=555, nonce=None, content=chat_code_block(["[12:00][Mapa] Jogador: oi"]))
    assert transport.is_relay_message(relay)
    announcement = NS(id=556, nonce=None, content="Conheça o catálogo em arkland.com.br")
    assert not transport.is_relay_message(announcement)
    embed_only = NS(id=557, nonce=None, content="")
    assert not transport.is_relay_message(embed_only)


def test_old_relay_message_counts_as_conversation_after_restart():
    runner = gateway.LumoGatewayRunner(lambda: {}, lambda _s: None, _source, lambda *a, **k: None)
    relay = NS(id=1, nonce=None, content=chat_code_block(["[12:00][Mapa] Jogador: oi"]),
               author=NS(id=BOT_ID, bot=True), webhook_id=None)
    channel = NS(id=20, history=lambda limit=1: _agen([relay]))
    state = asyncio.run(runner._channel_activity_state(str(BOT_ID), channel, shared=True))
    assert state == "ready"
    own_announcement = NS(id=2, nonce=None, content="Anúncio", author=NS(id=BOT_ID, bot=True), webhook_id=None)
    channel = NS(id=20, history=lambda limit=1: _agen([own_announcement]))
    assert asyncio.run(runner._channel_activity_state(str(BOT_ID), channel, shared=True)) == "waiting_for_conversation"


def _agen(items):
    async def generator():
        for item in items:
            yield item
    return generator()


def test_mention_reply_cooldown_stays_at_least_ten_minutes():
    """O cooldown de resposta de saudação/menção no chat do jogo não cai abaixo de 600 s."""
    source = (Path(__file__).resolve().parents[1] / "lumo_gateway.py").read_text(encoding="utf-8")
    assert 'max(600, min(86400, int(config.get("lumo_game_chat_greeting_cooldown_seconds", 600))))' in source


def test_automatic_betland_defaults_stay_disabled():
    app = (Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf-8")
    for key in ("lumo_auto_betland_enabled", "lumo_auto_polls_enabled", "lumo_game_auto_betland_enabled"):
        assert f'"{key}": False' in app, key


def test_scheduler_save_keeps_an_admin_change_made_during_the_cycle():
    """Lost-update: o ciclo grava só o que mudou; a edição do admin no meio do ciclo sobrevive."""
    stored = {"lumo_assistant_enabled": True, "lumo_game_chat_max_chars": 250}
    runner = gateway.LumoGatewayRunner(lambda: copy.deepcopy(stored), lambda value: stored.update(copy.deepcopy(value)),
                                       _source, lambda *a, **k: None)
    config = copy.deepcopy(stored)
    runner._config_baseline = dict(config)  # início do ciclo
    config["lumo_game_general_next_at"] = "2026-12-17T12:30:00Z"  # o ciclo altera o seu estado
    stored["lumo_game_chat_max_chars"] = 120  # o administrador salva durante o ciclo
    runner._persist_scheduler_state(config)
    assert stored["lumo_game_general_next_at"] == "2026-12-17T12:30:00Z"
    assert stored["lumo_game_chat_max_chars"] == 120
    # sem mudanças, nada é gravado
    stored["lumo_game_chat_max_chars"] = 99
    runner._persist_scheduler_state(config)
    assert stored["lumo_game_chat_max_chars"] == 99
