"""Contratos estáticos do botão e da janela de atendimento."""
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "static" / "index.html").read_text(encoding="utf-8")


def test_help_button_contains_only_text_and_opens_existing_widget() -> None:
    button = HTML.split('<button id="support-fab"', 1)[1].split('</button>', 1)[0]
    assert 'onclick="supportWidgetOpenHelp()"' in button
    assert 'aria-controls="support-window"' in button
    plaque = '<span class="support-fab__plaque">Precisa de ajuda?</span>'
    assert button.split('>', 1)[1].strip() == plaque
    assert '<img' not in button
    assert '<svg' not in button
    assert button.count('<span') == 1
    assert 'data-support-pupil' not in HTML
    assert 'initSupportMascot' not in HTML


def test_faq_keeps_ticket_creation_and_covers_requested_topics():
    for topic in ("Catálogo e criaturas", "Resgates e entregas", "Kits", "Licenças e Ambares", "Doações", "Vincular Discord"):
        assert topic in HTML
    assert 'supportWidgetFaqNeedHelp()' in HTML
    assert 'supportWidgetTab("new")' in HTML
    assert 'fetchJson("/api/tickets"' in HTML
    assert 'supportWidgetTab("list")' in HTML


def test_personalized_greeting_uses_authenticated_display_name_safely() -> None:
    assert 'id="support-head-title"' in HTML
    assert '_auth?.steam_persona||_auth?.display_name' in HTML
    assert 'title.textContent=name?' in HTML
