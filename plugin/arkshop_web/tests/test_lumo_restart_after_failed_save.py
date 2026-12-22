"""Falha de gravação SEGUIDA DE reinício não pode reabrir a janela global de 6 h.

Relógio falso, canais falsos, settings em memória e sidecar em tmp_path; sem rede.
"""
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
    id = 20

    def __init__(self, sink, clock):
        self.sink, self.clock = sink, clock
        self.messages = [NS(author=NS(id=123, bot=False), webhook_id=None)]

    async def send(self, *a, **k):
        self.sink.append(self.clock[0])
        return NS(id=len(self.sink), author=NS(id=BOT_ID, bot=True), webhook_id=None)

    def history(self, limit=1):
        async def gen():
            for m in self.messages[:limit]:
                yield m
        return gen()


def _settings():
    return {"lumo_assistant_enabled": True, "lumo_game_chat_enabled": True,
            "lumo_game_chat_announcements_enabled": True, "lumo_game_general_announcements_enabled": True,
            "lumo_game_chat_channel_id": "20", "lumo_interaction_channel_id": "20",
            "lumo_auto_betland_enabled": True, "lumo_auto_betland_next_at": START.isoformat(),
            "lumo_game_general_next_at": START.isoformat()}


def _source(kind):
    if kind == "game_audience":
        return {"ok": True, "has_players": True, "confirmed_players": 3}
    return {"ok": True, "enabled": True, "polls": [],
            "campaign": {"status": "ACTIVE", "prize_amber_total": 100, "seconds_remaining": 3600,
                         "draw_at_display": "x", "amber_random_price": 1, "amber_reserve_price": 2}}


def _scenario(monkeypatch, state_path, *, corrupt_sidecar_before_restart=False, hours=8):
    current = [START]

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return current[0]
    monkeypatch.setattr(gateway, "datetime", Clock)
    stored = _settings()
    broken = {"on": False}
    sink: list = []

    def save(value):
        if broken["on"]:
            raise OSError("disco indisponivel")
        stored.update(copy.deepcopy(value))

    def build():
        return gateway.LumoGatewayRunner(lambda: copy.deepcopy(stored), save, _source, lambda *a, **k: None,
                                         state_path=state_path)
    channel = Channel(sink, current)
    client = NS(user=NS(id=BOT_ID), get_channel=lambda cid: channel if cid == 20 else None, is_closed=lambda: False)

    async def go():
        runner = build()
        broken["on"] = True  # o disco falha antes do primeiro envio e continua falhando
        await runner._scheduler_tick(client)
        assert len(sink) == 1
        restarted = False
        while current[0] < START + timedelta(hours=hours):
            current[0] += timedelta(minutes=1)
            channel.messages.insert(0, NS(author=NS(id=123, bot=False), webhook_id=None))
            if not restarted and current[0] >= START + timedelta(minutes=5):
                restarted = True
                broken["on"] = False  # após o reinício o disco volta, mas o carimbo não foi gravado
                if corrupt_sidecar_before_restart:
                    state_path.write_text("{lixo", encoding="utf-8")
                runner = build()  # reinício: carimbo em memória perdido
            await runner._scheduler_tick(client)
    asyncio.run(go())
    return sink


def test_failed_save_then_restart_does_not_resend_within_six_hours(monkeypatch, tmp_path):
    sink = _scenario(monkeypatch, tmp_path / "lumo_stamp.json")
    assert sink[0] == START
    assert all(b - a >= timedelta(hours=6) for a, b in zip(sink, sink[1:])), sink


def test_unreadable_sidecar_after_restart_fails_closed(monkeypatch, tmp_path):
    """Sem estado legível, o primeiro anúncio automático é adiado por 6 h (não enviado)."""
    sink = _scenario(monkeypatch, tmp_path / "lumo_stamp.json", corrupt_sidecar_before_restart=True)
    assert all(b - a >= timedelta(hours=6) for a, b in zip(sink, sink[1:])), sink


def test_missing_sidecar_is_a_fresh_install_and_does_not_block(tmp_path):
    runner = gateway.LumoGatewayRunner(dict, lambda s: None, _source, lambda *a, **k: None,
                                       state_path=tmp_path / "nada.json")
    assert runner._last_auto_mem is None
