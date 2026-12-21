"""Simulação de 48 h (relógio falso) dos anúncios automáticos do Lumo.

Regressão WEB-01/WEB-02: intervalo mínimo de 6 h entre anúncios automáticos no
canal de interação, com a mesma regra quando ele é o canal do Chat do Jogo, e
sem gravação/auditoria a cada minuto enquanto ninguém conversa.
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

BOT_ID = 999
START = datetime(2026, 12, 17, 12, tzinfo=timezone.utc)
SIX_HOURS = timedelta(hours=6)


class FakeChannel:
    def __init__(self, channel_id, clock, history):
        self.id = channel_id
        self.clock = clock
        self.history_messages = history
        self.sends = []

    async def _record(self):
        self.sends.append(self.clock[0])
        message = NS(id=len(self.sends), author=NS(id=BOT_ID, bot=True), webhook_id=None)
        self.history_messages.insert(0, message)
        return message

    async def send(self, *args, **kwargs):
        return await self._record()

    def history(self, limit=1):
        items = list(self.history_messages[:limit])

        async def generator():
            for item in items:
                yield item
        return generator()


def _simulate(monkeypatch, *, shared, human_every_hours):
    current = [START]

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return current[0]
    monkeypatch.setattr(gateway, "datetime", Clock)
    interaction = "20" if shared else "10"
    settings = {
        "lumo_assistant_enabled": True,
        "lumo_game_chat_enabled": True,
        "lumo_game_chat_announcements_enabled": True,
        "lumo_game_general_announcements_enabled": True,
        "lumo_game_chat_channel_id": "20",
        "lumo_interaction_channel_id": interaction,
        "lumo_auto_betland_enabled": True,
        "lumo_auto_polls_enabled": True,
        "lumo_auto_betland_next_at": START.isoformat(),
        "lumo_auto_polls_next_at": START.isoformat(),
        "lumo_game_auto_betland_enabled": True,
        "lumo_game_auto_polls_enabled": True,
        "lumo_game_auto_betland_next_at": START.isoformat(),
        "lumo_game_auto_polls_next_at": START.isoformat(),
        "lumo_game_general_next_at": START.isoformat(),
    }
    saves, audits = [], []

    def save(value):
        saves.append(copy.deepcopy(value))
        settings.update(copy.deepcopy(value))

    def source(kind):
        if kind == "game_audience":
            return {"ok": True, "has_players": True, "confirmed_players": 3}
        return {"ok": True, "enabled": True, "polls": [{"is_open": True}],
                "campaign": {"status": "ACTIVE", "prize_amber_total": 100, "seconds_remaining": 3600,
                             "draw_at_display": "x", "amber_random_price": 1, "amber_reserve_price": 2}}

    runner = gateway.LumoGatewayRunner(lambda: copy.deepcopy(settings), save, source,
                                       lambda *a, **k: audits.append((a, k)))
    human = lambda: NS(author=NS(id=123, bot=False), webhook_id=None)  # noqa: E731
    game_hist = [human()]
    game = FakeChannel(20, current, game_hist)
    main = game if shared else FakeChannel(10, current, [human()])
    channels = {20: game, 10: main}
    client = NS(user=NS(id=BOT_ID), get_channel=lambda cid: channels.get(cid), is_closed=lambda: False)

    async def run():
        next_human = START + timedelta(hours=human_every_hours) if human_every_hours else None
        while current[0] < START + timedelta(hours=48):
            if next_human and current[0] >= next_human:
                main.history_messages.insert(0, human())
                next_human += timedelta(hours=human_every_hours)
            await runner._scheduler_tick(client)
            current[0] += timedelta(minutes=1)
    asyncio.run(run())
    return main, game, saves, audits


def _gaps(times):
    return [b - a for a, b in zip(times, times[1:])]


@pytest.mark.parametrize("shared", [True, False])
@pytest.mark.parametrize("human_every_hours", [None, 2])
def test_interaction_channel_never_receives_automatic_posts_closer_than_six_hours(monkeypatch, shared, human_every_hours):
    main, _game, _saves, _audits = _simulate(monkeypatch, shared=shared, human_every_hours=human_every_hours)
    assert all(gap >= SIX_HOURS for gap in _gaps(main.sends)), _gaps(main.sends)
    assert len(main.sends) <= 8
    if human_every_hours is None:
        # Sem nenhuma conversa depois do primeiro anúncio, nada mais é enviado.
        assert len(main.sends) <= 1


@pytest.mark.parametrize("shared", [True, False])
def test_quiet_channel_does_not_write_or_audit_every_minute(monkeypatch, shared):
    _main, _game, saves, audits = _simulate(monkeypatch, shared=shared, human_every_hours=None)
    assert len(saves) < 60, len(saves)
    assert len(audits) < 60, len(audits)


def test_auto_betland_and_polls_announcements_default_to_disabled():
    """BetLand/votações automáticos permanecem desligados por padrão (decisão do operador)."""
    source = (Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf-8")
    for key in ("lumo_auto_betland_enabled", "lumo_auto_polls_enabled", "lumo_game_auto_betland_enabled"):
        assert f'"{key}": False' in source, key
