# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Resume lisible en francais des genomes (fiche agent)."""

from __future__ import annotations

from app.arena.describe import describe_genome, duration_text
from app.arena.genome import parse_rule_genome, witness_genome


def test_describe_single_pair_limit_genome() -> None:
    g = parse_rule_genome(
        {
            "kind": "rules",
            "pairs": ["BTC/USDT"],
            "entry": {
                "type": "and",
                "children": [
                    {"type": "predicate", "brick": {"brick": "rsi", "period": 14}, "op": "lt",
                     "threshold": 30},
                    {"type": "predicate",
                     "brick": {"brick": "ma_cross", "fast": 20, "slow": 100, "kind": "ema"},
                     "op": "gt", "threshold": 0.001},
                ],
            },
            "stop_loss": 0.02,
            "take_profit": 0.03,
            "max_hold_minutes": 240,
            "position_size": 0.25,
        }
    )  # fmt: skip
    assert describe_genome(g) == (
        "Achète BTC quand RSI 14 < 30 et écart EMA 20/100 > 0,1 %. Revend au stop de -2 %, "
        "à l'objectif de +3 % ou après 4 h. Ordres limite post-only au cours de clôture, "
        "annulés après 5 min ; 25 % du capital par paire."
    )


def test_describe_multi_pair_market_with_exit_and_nested_or() -> None:
    g = parse_rule_genome(
        {
            "kind": "rules",
            "pairs": ["ETH/USDT", "BTC/USDT"],
            "entry": {
                "type": "and",
                "children": [
                    {"type": "predicate", "brick": {"brick": "roc", "period": 60}, "op": "gt",
                     "threshold": 0.01},
                    {"type": "or", "children": [
                        {"type": "predicate", "brick": {"brick": "donchian", "period": 30},
                         "op": "cross_above", "threshold": 1.0},
                        {"type": "predicate",
                         "brick": {"brick": "volatility", "period": 60, "method": "atr"},
                         "op": "lt", "threshold": 0.002},
                    ]},
                ],
            },
            "exit": {"type": "predicate",
                     "brick": {"brick": "bollinger", "period": 20, "width": 2.5},
                     "op": "cross_below", "threshold": 0.5},
            "stop_loss": 0.015,
            "take_profit": 0.1,
            "max_hold_minutes": 2880,
            "position_size": 0.33,
            "order_type": "market",
        }
    )  # fmt: skip
    text = describe_genome(g)
    assert text.startswith("Sur BTC et ETH, chaque paire séparément : achète quand ")
    assert "variation sur 1 h > 1 % et (position dans le canal de Donchian 30 passe" in text
    assert "ou volatilité ATR 60 < 0,2 %)" in text
    assert "Revend quand %B de Bollinger 20 (2,5 écarts-types) passe sous 0,50, au stop" in text
    assert "après 2 j. Ordres au marché (taker 0,09 %) ; 33 % du capital par paire." in text


def test_describe_witnesses_and_durations() -> None:
    assert describe_genome(witness_genome("cash")).startswith("Témoin : ne fait rien")
    assert "BTC" in describe_genome(witness_genome("btc_hold"))
    assert [duration_text(m) for m in (5, 60, 90, 1440, 2880)] == [
        "5 min", "1 h", "1 h 30", "1 j", "2 j",
    ]  # fmt: skip
