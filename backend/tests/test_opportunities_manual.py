# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Achat et vente manuels d'une opportunite speculative (ADR-026). Tests avant code."""

from __future__ import annotations

from typing import Any

from app.revolutx.execution import client_order_id, manual_client_order_id
from app.strategies.opportunities import OpportunityParams, manual_opportunity_order

PARAMS = OpportunityParams()


def cand(**kw: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "asset": "FET",
        "name": "Fetch.ai",
        "price_usd": 0.5,
        "filters_passed": True,
        "recommended": False,
        "total_score": 16.0,
        "quant_score": 20.0,
        "ai_score": None,
        "checks": [{"name": "volume", "label": "Volume", "passed": True, "value": "300 k"}],
    }
    base.update(kw)
    return base


def order(c: dict[str, Any], **kw: Any):  # type: ignore[no-untyped-def]
    args: dict[str, Any] = {
        "action": "buy",
        "amount_usd": 25.0,
        "holding": None,
        "wallet_total_usd": 1700.0,
        "held_alt_weight": 0.0,
        "n_held_opportunities": 0,
        "params": PARAMS,
    }
    args.update(kw)
    return manual_opportunity_order(c, **args)


def test_buy_candidate_that_passed_filters_even_below_score() -> None:
    o = order(cand())
    assert o.blockers == []
    assert o.rec is not None
    assert o.rec["action"] == "buy" and o.rec["asset"] == "FET"
    assert o.rec["amount_usd"] == 25.0
    assert o.rec["qty"] == 50.0
    assert o.rec["rule"] == "manual_opportunity"
    inputs = o.rec["inputs"]
    assert inputs["source"] == "manual_opportunity"
    assert inputs["total_score"] == 16.0 and inputs["recommended"] is False
    assert inputs["default_amount_usd"] == 34.0  # 2 % de 1 700 USD
    assert inputs["checks"][0]["name"] == "volume"


def test_rejected_candidate_is_never_buyable() -> None:
    o = order(cand(filters_passed=False, checks=[{"name": "market_cap", "passed": False}]))
    assert o.rec is None
    assert o.blockers and "filtre dur" in o.blockers[0]


def test_amount_and_price_required() -> None:
    assert order(cand(), amount_usd=0.0).blockers
    assert order(cand(), amount_usd=None).blockers
    assert order(cand(price_usd=None)).blockers


def test_pocket_and_count_are_warnings_not_blockers() -> None:
    o = order(cand(), amount_usd=200.0, held_alt_weight=0.05, n_held_opportunities=3)
    assert o.blockers == []
    assert any("poche" in w for w in o.warnings)
    assert any("3 opportunit" in w for w in o.warnings)


def test_below_score_warning_is_explicit() -> None:
    o = order(cand())
    assert any("sous le seuil" in w for w in o.warnings)
    assert not any("sous le seuil" in w for w in order(cand(recommended=True)).warnings)


def test_sell_requires_holding_and_sells_it_all() -> None:
    assert order(cand(), action="sell").rec is None
    held = {"asset": "FET", "qty": 80.0, "value_usd": 40.0, "price_usd": 0.5}
    o = order(cand(filters_passed=False), action="sell", holding=held, amount_usd=None)
    assert o.blockers == []  # vendre reste possible meme si le candidat ne passe plus les filtres
    assert o.rec is not None
    assert o.rec["qty"] == 80.0 and o.rec["fraction_of_holding"] == 1.0
    assert o.rec["amount_usd"] == 40.0


def test_manual_ids_never_collide_with_recommendations_and_are_idempotent() -> None:
    a = manual_client_order_id(7, "buy", "FET", "intent-1")
    assert a == manual_client_order_id(7, "buy", "FET", "intent-1")
    assert a != manual_client_order_id(7, "buy", "FET", "intent-2")
    assert a != client_order_id(7, "buy", "FET")
    # identifiants des recommandations inchanges (idempotence historique, ADR-021)
    assert client_order_id(7, "buy", "FET") == client_order_id(7, "buy", "FET")
