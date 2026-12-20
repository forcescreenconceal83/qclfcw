# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Notifications tirees des calculs Revolut X : seulement ce qui change."""

from __future__ import annotations

from typing import Any

from app.core import notify
from app.revolutx import alerts
from app.revolutx.alerts import record_sync_result, snapshot_notifications


def _rec(action: str, asset: str, rule: str, amount: float = 100.0) -> dict[str, Any]:
    return {"action": action, "asset": asset, "rule": rule, "amount_usd": amount, "headline": ""}


def _cand(asset: str, recommended: bool, passed: bool, score: float = 70.0) -> dict[str, Any]:
    return {
        "asset": asset,
        "recommended": recommended,
        "filters_passed": passed,
        "total_score": score,
    }


def _payload(recs: list[dict[str, Any]], cands: list[dict[str, Any]]) -> dict[str, Any]:
    return {"recommendations": recs, "opportunities": {"candidates": cands}}


def test_only_new_recommendations_are_notified() -> None:
    prev = _payload([_rec("sell", "SOL", "trend_exit")], [])
    new = _payload([_rec("sell", "SOL", "trend_exit"), _rec("buy", "BTC", "trend_buy", 250)], [])
    items = snapshot_notifications(prev, new)
    assert [n.category for n in items] == ["recommandations"]
    assert "Acheter 250.00 $ de BTC" in items[0].body
    assert "SOL" not in items[0].body
    assert snapshot_notifications(new, new) == []


def test_stop_is_an_alert() -> None:
    items = snapshot_notifications(
        _payload([], []), _payload([_rec("sell", "TON", "hard_stop")], [])
    )
    assert len(items) == 1
    assert items[0].category == "alertes" and items[0].severity == "warning"
    assert "TON" in items[0].title


def test_opportunities_appearing() -> None:
    prev = _payload([], [_cand("FET", False, False), _cand("T", False, True)])
    new = _payload(
        [], [_cand("FET", False, True, 16), _cand("T", True, True, 72), _cand("PEPE", False, False)]
    )
    items = snapshot_notifications(prev, new)
    assert [n.category for n in items] == ["opportunites"]
    assert "FET passe tous les filtres" in items[0].body
    assert "T conseillee (potentiel 72/100)" in items[0].body
    assert "PEPE" not in items[0].body


def test_sync_alert_after_two_consecutive_failures() -> None:
    sink = notify.NullNotifier()
    notify.set_notifier(sink)
    try:
        alerts._sync_failures = 0
        assert record_sync_result("timeout") is None
        assert record_sync_result("timeout") is not None
        assert record_sync_result(None) is None
        assert record_sync_result("x") is None
        assert [n.title for n in sink.notifications] == ["Synchronisation Revolut X en erreur"]
    finally:
        notify.set_notifier(None)
        alerts._sync_failures = 0
