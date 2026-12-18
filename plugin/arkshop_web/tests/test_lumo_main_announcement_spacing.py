"""Anúncios automáticos do Lumo no canal principal: 6 h de intervalo global e
nenhum anúncio enquanto a última mensagem do canal for do próprio Lumo/bot."""
import asyncio
import copy
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import lumo_gateway as gateway  # noqa: E402

BOT_ID = 999
START = datetime(2026, 12, 17, 12, tzinfo=timezone.utc)


class Channel:
    id = 10

    def __init__(self, sent, history):
        self.sent, self.history_messages = sent, history

    async def send(self, **kwargs):
        self.sent.append(kwargs)
        message = NS(id=len(self.sent), author=NS(id=BOT_ID, bot=True), webhook_id=None)
        self.history_messages.insert(0, message)
        return message

    def history(self, limit=1):
        items = list(self.history_messages[:limit])

        async def generator():
            for item in items:
                yield item
        return generator()


def _human():
    return NS(author=NS(id=123, bot=False), webhook_id=None)


def _setup(monkeypatch, settings):
    current = [START]

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return current[0]
    monkeypatch.setattr(gateway, "datetime", Clock)

    def source(category):
        if category == "betland":
            return {"ok": True, "enabled": True, "campaign": {
                "status": "ACTIVE", "prize_amber_total": 100, "seconds_remaining": 3600,
                "draw_at_display": "2026-12-31T23:59:00-03:00", "amber_random_price": 1000, "amber_reserve_price": 2000}}
        return {"ok": True, "polls": []}

    runner = gateway.LumoGatewayRunner(lambda: copy.deepcopy(settings), settings.update, source,
                                       lambda *a, **k: None)
    return runner, current


def _base_settings():
    return {"lumo_assistant_enabled": True, "lumo_interaction_channel_id": "10",
            "lumo_auto_betland_enabled": True,
            "lumo_auto_betland_next_at": START.isoformat()}


def test_does_not_repeat_while_last_channel_message_is_lumo(monkeypatch):
    settings = _base_settings()
    runner, current = _setup(monkeypatch, settings)
    sent, history = [], [_human()]
    channel = Channel(sent, history)
    client = NS(user=NS(id=BOT_ID), get_channel=lambda _: channel)

    async def scenario():
        await runner._scheduler_tick(client)
        assert len(sent) == 1
        # 3 h e 7 h depois, sem ninguém conversar: nada de novo anúncio.
        for hours in (3, 7, 30):
            current[0] = START + timedelta(hours=hours)
            settings["lumo_main_announcements_not_before"] = ""
            await runner._scheduler_tick(client)
        assert len(sent) == 1
        assert runner.snapshot()["main_announcement_gate"]["state"] == "waiting_for_conversation"
    asyncio.run(scenario())


def test_waits_six_hours_even_after_conversation(monkeypatch):
    settings = _base_settings()
    runner, current = _setup(monkeypatch, settings)
    sent, history = [], [_human()]
    channel = Channel(sent, history)
    client = NS(user=NS(id=BOT_ID), get_channel=lambda _: channel)

    async def scenario():
        await runner._scheduler_tick(client)
        history.insert(0, _human())
        current[0] = START + timedelta(hours=5, minutes=59)
        await runner._scheduler_tick(client)
        assert len(sent) == 1
        current[0] = START + timedelta(hours=6, minutes=1)
        await runner._scheduler_tick(client)
        assert len(sent) == 2
    asyncio.run(scenario())


def test_history_unavailable_defers_instead_of_sending(monkeypatch):
    settings = _base_settings()
    runner, _ = _setup(monkeypatch, settings)
    sent = []

    class Broken(Channel):
        def history(self, limit=1):
            raise RuntimeError("sem permissão")
    channel = Broken(sent, [])
    client = NS(user=NS(id=BOT_ID), get_channel=lambda _: channel)
    asyncio.run(runner._scheduler_tick(client))
    assert sent == []
    assert settings["lumo_main_announcements_not_before"]


def test_previous_three_hour_schedule_is_respected_as_six_hours(monkeypatch):
    """Estado gravado pela regra antiga (último envio há 3 h) não libera envio."""
    settings = _base_settings()
    settings["lumo_last_auto_announcement_at"] = (START - timedelta(hours=3)).isoformat()
    runner, _ = _setup(monkeypatch, settings)
    sent = []
    channel = Channel(sent, [_human()])
    asyncio.run(runner._scheduler_tick(NS(user=NS(id=BOT_ID), get_channel=lambda _: channel)))
    assert sent == []
