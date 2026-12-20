# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Resume quotidien Discord : contenu et declenchement a l'heure de Paris."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core import notify
from app.jobs import daily_summary
from app.jobs.daily_summary import build_daily_summary, due, run_daily_summary
from app.models import Candidate, PnlDaily, RevolutXExecution, RevolutXSnapshot

# 2026-09-14 18:05 UTC = 20:05 a Paris (heure d'ete)
NOW = datetime(2026, 9, 14, 18, 5, tzinfo=UTC)


def test_due_once_per_day_from_paris_time() -> None:
    assert due(NOW, "20:00", None) is True
    assert due(NOW, "20:00", "2026-09-14") is False
    assert due(NOW, "20:30", None) is False
    assert due(datetime(2026, 9, 14, 19, 0, tzinfo=UTC), "20:00", None) is False  # 21:00
    assert due(NOW, "bad", None) is True  # repli sur 20:00


def _payload() -> dict[str, object]:
    return {
        "summary": {"total_value_usd": 1706.65, "invested_usd": 1536.37},
        "cash": [
            {"currency": "USD", "qty": 127.09, "value_usd": 127.09},
            {"currency": "EUR", "qty": 37.39, "value_usd": 43.19},
        ],
        "profit": {
            "days": [
                {"date": "2026-09-13", "profit_usd": 5.0, "cumulative_usd": 270.0},
                {"date": "2026-09-14", "profit_usd": -3.25, "cumulative_usd": 266.75},
            ]
        },
        "recommendations": [
            {"action": "sell", "asset": "SOL", "rule": "trend_exit", "amount_usd": 120.0},
            {"action": "buy", "asset": "ONDO", "rule": "opportunity_buy", "amount_usd": 40.0},
        ],
        "opportunities": {
            "candidates": [
                {"asset": "ONDO", "recommended": True, "filters_passed": True},
                {"asset": "FET", "recommended": False, "filters_passed": True},
            ]
        },
    }


def test_summary_content(session: Session) -> None:
    session.add(
        RevolutXSnapshot(
            ts=NOW,
            total_value_usd=1706.65,
            cash_usd=170.28,
            invested_usd=1536.37,
            n_recommendations=2,
            params_version=1,
            payload_json=json.dumps(_payload()),
        )
    )
    session.add(
        RevolutXExecution(
            client_order_id="c1",
            snapshot_id=1,
            action="sell",
            asset="SOL",
            est_amount_usd=60.0,
            status="filled",
            created_at=datetime(2026, 9, 14, 9, tzinfo=UTC),
        )
    )
    session.add(
        RevolutXExecution(
            client_order_id="c0",
            snapshot_id=1,
            action="buy",
            asset="BTC",
            est_amount_usd=10.0,
            status="filled",
            created_at=datetime(2026, 9, 13, 9, tzinfo=UTC),  # la veille : exclu
        )
    )
    session.add(PnlDaily(date="2026-09-14", engine="core_paper", pnl_net=1.5, equity=9001.5))
    session.add(
        Candidate(
            chain="base",
            token="ZAP",
            contract="0xzap",
            source="dexscreener",
            status="pending_approval",
        )
    )
    session.commit()

    n = build_daily_summary(session, NOW)
    assert n.category == "resume" and n.title == "Resume du 14/09/2026"
    f = n.fields
    assert "1 706.65 $" in f["Wallet Revolut X"] and "37.39 €" in f["Wallet Revolut X"]
    assert f["Profit de trading du jour"].startswith("-3.25 $")
    assert f["Recommandations en cours"] == "Vendre 120.00 $ de SOL"
    assert "conseillees : ONDO" in f["Opportunites speculatives"]
    assert "filtres OK : FET" in f["Opportunites speculatives"]
    assert f["Ordres Revolut X du jour"] == "vente SOL 60.00 $"
    assert "core_paper +1.50 $" in f["Moteurs paper (jour)"]
    assert f["Satellite a approuver"] == "ZAP"


def test_run_sends_once(session: Session) -> None:
    sink = notify.NullNotifier()
    notify.set_notifier(sink)
    daily_summary._last_sent_day = None
    try:
        assert run_daily_summary(session, NOW) is True
        assert run_daily_summary(session, NOW) is False
        assert len(sink.notifications) == 1
        assert sink.notifications[0].fields["Wallet Revolut X"] == "aucun calcul disponible"
    finally:
        notify.set_notifier(None)
        daily_summary._last_sent_day = None
