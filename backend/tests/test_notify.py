# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Notifications Discord (ADR-024) : format, mentions, erreurs HTTP, dispatcher."""

from __future__ import annotations

import json
import time
from typing import Any

import httpx
import pytest

from app.core import notify
from app.core.config import get_settings
from app.core.notify import (
    DiscordNotifier,
    Notification,
    NotificationDispatcher,
    NullNotifier,
    build_discord_payload,
    is_discord_webhook,
)

WEBHOOK = "https://discord.com/api/webhooks/123456/secret-token-abc"


def _client(handler: Any) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_webhook_url_validation() -> None:
    assert is_discord_webhook(WEBHOOK)
    assert is_discord_webhook("https://ptb.discord.com/api/webhooks/1/abc")
    assert is_discord_webhook("https://discordapp.com/api/webhooks/1/abc")
    assert not is_discord_webhook("http://discord.com/api/webhooks/1/abc")
    assert not is_discord_webhook("https://evil.example.com/api/webhooks/1/abc")
    assert not is_discord_webhook("https://discord.com.evil.io/api/webhooks/1/abc")
    assert not is_discord_webhook("https://discord.com/other/1/abc")


def test_payload_color_truncation_and_mentions() -> None:
    n = Notification(
        category="alertes",
        severity="critical",
        title="T" * 400,
        body="B" * 5000,
        fields={f"k{i}": "v" * 2000 for i in range(30)},
        url="http://localhost:5174/journal",
    )
    p = build_discord_payload(n, mention_user_id="42", mention=True)
    embed = p["embeds"][0]
    assert embed["color"] == 0xF87171
    assert len(embed["title"]) <= 256
    assert len(embed["description"]) <= 4096
    assert len(embed["fields"]) <= 25
    assert all(len(f["value"]) <= 1024 for f in embed["fields"])
    total = (
        len(embed["title"])
        + len(embed["description"])
        + sum(len(f["name"]) + len(f["value"]) for f in embed["fields"])
    )
    assert total <= 6000
    assert p["content"].startswith("<@42>")
    assert p["allowed_mentions"] == {"parse": [], "users": ["42"]}
    assert p["username"] == "Maz CryptoBot"
    assert embed["url"] == "http://localhost:5174/journal"


def test_payload_without_mention_never_pings() -> None:
    n = Notification(category="satellite", severity="info", title="x", body="@everyone go")
    p = build_discord_payload(n, mention_user_id="42", mention=False)
    assert "content" not in p or "<@" not in p["content"]
    assert p["allowed_mentions"] == {"parse": []}
    assert p["embeds"][0]["color"] == 0x2EE59D


def test_discord_notifier_posts_and_mentions_by_category() -> None:
    bodies: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url).startswith(WEBHOOK)
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json={"id": "1"})

    d = DiscordNotifier(WEBHOOK, "42", {"ordres"}, client=_client(handler))
    assert d.send(Notification(category="ordres", severity="warning", title="o", body="b"))
    assert d.send(Notification(category="ops", severity="warning", title="x", body="b"))
    assert bodies[0]["content"].startswith("<@42>")
    assert "content" not in bodies[1]
    assert bodies[0]["embeds"][0]["color"] == 0xF7931A


def test_discord_retries_short_429_then_succeeds() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, json={"retry_after": 0.01})
        return httpx.Response(204)

    d = DiscordNotifier(WEBHOOK, "", set(), client=_client(handler))
    assert d.send(Notification(category="ops", severity="info", title="x", body="y")) is True
    assert calls["n"] == 2


def test_discord_gives_up_on_long_429_and_404(caplog: pytest.LogCaptureFixture) -> None:
    def long_429(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"retry_after": 60})

    def gone(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"message": "Unknown Webhook"})

    n = Notification(category="ops", severity="info", title="x", body="y")
    assert DiscordNotifier(WEBHOOK, "", set(), client=_client(long_429)).send(n) is False
    assert DiscordNotifier(WEBHOOK, "", set(), client=_client(gone)).send(n) is False


def test_webhook_secret_never_logged(capsys: pytest.CaptureFixture[str]) -> None:
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    d = DiscordNotifier(WEBHOOK, "", set(), client=_client(boom))
    assert d.send(Notification(category="ops", severity="info", title="x", body="y")) is False
    out = capsys.readouterr()
    assert "secret-token-abc" not in out.out + out.err
    assert "secret-token-abc" not in repr(d)


class _Clock:
    def __init__(self) -> None:
        self.t = 1_000.0

    def __call__(self) -> float:
        return self.t


def _dispatcher(sink: NullNotifier, clock: _Clock) -> NotificationDispatcher:
    return NotificationDispatcher(lambda: sink, clock=clock)


def test_dispatcher_filters_severity_and_categories() -> None:
    s = get_settings()
    old = (s.notify_min_severity, s.notify_categories)
    s.notify_min_severity = "warning"
    s.notify_categories = "alertes,ordres"
    try:
        sink, clock = NullNotifier(), _Clock()
        d = _dispatcher(sink, clock)
        d.handle(Notification(category="alertes", severity="info", title="bas", body=""))
        d.handle(Notification(category="ops", severity="critical", title="ops", body=""))
        d.handle(Notification(category="ordres", severity="warning", title="ok", body=""))
        assert [n.title for n in sink.notifications] == ["ok"]
    finally:
        s.notify_min_severity, s.notify_categories = old


def test_dispatcher_dedup_and_grouping() -> None:
    sink, clock = NullNotifier(), _Clock()
    d = _dispatcher(sink, clock)
    rec = Notification(category="recommandations", severity="info", title="r1", body="a")
    d.handle(rec)
    # meme cle de deduplication dans la fenetre : ignoree
    d.handle(
        Notification(category="alertes", severity="warning", title="k", body="", dedup_key="x")
    )
    d.handle(
        Notification(category="alertes", severity="warning", title="k", body="", dedup_key="x")
    )
    # message rapproche de la meme categorie : mis en attente puis regroupe
    clock.t += 10
    d.handle(Notification(category="recommandations", severity="info", title="r2", body="b"))
    d.handle(Notification(category="recommandations", severity="info", title="r3", body="c"))
    assert [n.title for n in sink.notifications] == ["r1", "k"]
    clock.t += 200
    d.flush_due()
    assert len(sink.notifications) == 3
    grouped = sink.notifications[-1]
    assert "r2" in grouped.body and "r3" in grouped.body


def test_dispatcher_never_groups_manual_orders_or_critical() -> None:
    sink, clock = NullNotifier(), _Clock()
    d = _dispatcher(sink, clock)
    for i in range(3):
        d.handle(Notification(category="ordres", severity="warning", title=f"o{i}", body=""))
        d.handle(Notification(category="alertes", severity="critical", title=f"c{i}", body=""))
    assert len(sink.notifications) == 6


def test_publish_does_not_block_when_discord_is_slow() -> None:
    class Slow(NullNotifier):
        def send(self, n: Notification) -> bool:
            time.sleep(2)
            return super().send(n)

    slow = Slow()
    d = NotificationDispatcher(lambda: slow)
    d.start()
    try:
        t0 = time.monotonic()
        for i in range(5):
            d.publish(Notification(category="ordres", severity="warning", title=str(i), body=""))
        assert time.monotonic() - t0 < 0.5
    finally:
        d.stop(timeout=0.1)


def test_publish_is_synchronous_without_running_dispatcher() -> None:
    sink = NullNotifier()
    notify.set_notifier(sink)
    try:
        notify.publish(Notification(category="alertes", severity="warning", title="t", body="b"))
        assert sink.notifications[0].title == "t"
        assert "t" in sink.sent[0]
    finally:
        notify.set_notifier(None)


def test_risk_notifications_are_readable() -> None:
    from app.risk.events import risk_notification

    n = risk_notification(
        "autobot_order_sent",
        "warning",
        {
            "asset": "BTC",
            "action": "buy",
            "amount_usd": 29.58,
            "order_type": "limit",
            "rule": "entry",
            "state": "new",
            "run": 2,
        },
        "none",
        "autobot",
    )
    assert n.category == "autobot"
    assert n.title == "REEL AutoCryptoBot : Achat BTC 29.58 $"
    assert "limite" in n.body and "entree" in n.body
    assert n.fields["Montant"] == "29.58 $" and n.fields["Statut"] == "new"
    assert "autobot_order_sent" not in n.title
    ks = risk_notification(
        "daily_drawdown", "critical", {"drawdown": -0.06, "limit": -0.05}, "kill_switch", None
    )
    assert ks.title == "KILL SWITCH ACTIVE" and "-6.0 %" in ks.body
    other = risk_notification("unknown_event", "warning", {"x": 1}, "review", "core")
    assert other.title == "Unknown event (core)" and other.fields == {"x": "1"}
