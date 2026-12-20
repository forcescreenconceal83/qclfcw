# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Genome de l'arene (ADR-031, P5) : schema, bornes, rejet lisible, hachage canonique, voisins."""

from __future__ import annotations

import copy
import hashlib
import json
from typing import Any

import pytest

from app.arena import genome as genome_mod


def sample() -> dict[str, Any]:
    return {
        "kind": "rules",
        "pairs": ["ETH/USDT", "BTC/USDT"],
        "entry": {
            "type": "and",
            "children": [
                {
                    "type": "predicate",
                    "brick": {"brick": "rsi", "period": 14},
                    "op": "lt",
                    "threshold": 30,
                },
                {
                    "type": "predicate",
                    "brick": {"brick": "ma_cross", "fast": 20, "slow": 100, "kind": "ema"},
                    "op": "gt",
                    "threshold": 0,
                },
            ],
        },
        "exit": {
            "type": "predicate",
            "brick": {"brick": "rsi", "period": 14},
            "op": "gt",
            "threshold": 70,
        },
        "stop_loss": 0.02,
        "take_profit": 0.04,
        "max_hold_minutes": 240,
        "position_size": 0.3,
        "order_type": "limit",
        "limit_offset_bps": 5,
        "limit_ttl_minutes": 5,
    }


def test_parse_valid_genome_and_canonical_pairs() -> None:
    g = genome_mod.parse_genome(sample())
    assert g.kind == "rules"
    assert g.pairs == ["BTC/USDT", "ETH/USDT"]  # tri canonique
    assert g.order_type == "limit"
    assert g.limit_ttl_minutes == 5
    # aussi depuis une chaine JSON
    assert genome_mod.genome_hash(genome_mod.parse_genome(json.dumps(sample()))) == (
        genome_mod.genome_hash(g)
    )


def test_hash_is_stable_and_canonical() -> None:
    a = genome_mod.parse_genome(sample())
    d = sample()
    d["pairs"] = ["BTC/USDT", "ETH/USDT"]
    reordered = dict(reversed(list(d.items())))
    b = genome_mod.parse_genome(reordered)
    h = genome_mod.genome_hash(a)
    assert h == genome_mod.genome_hash(b)
    assert len(h) == 64 and all(c in "0123456789abcdef" for c in h)
    assert h == hashlib.sha256(genome_mod.canonical_json(a).encode()).hexdigest()
    # aller-retour JSON canonique
    again = genome_mod.parse_genome(json.loads(genome_mod.canonical_json(a)))
    assert genome_mod.genome_hash(again) == h
    # un parametre different change le hachage
    d2 = sample()
    d2["entry"]["children"][0]["threshold"] = 31
    assert genome_mod.genome_hash(genome_mod.parse_genome(d2)) != h


def _mutate(path: list[str | int], value: Any) -> dict[str, Any]:
    d = copy.deepcopy(sample())
    node: Any = d
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    return d


INVALID = [
    ("paire hors univers", _mutate(["pairs"], ["BTC/USDT", "PEPE/USDT"])),
    ("trop de paires", _mutate(["pairs"], ["BTC/USDT", "ETH/USDT", "SOL/USDT", "XRP/USDT"])),
    ("aucune paire", _mutate(["pairs"], [])),
    ("paire en double", _mutate(["pairs"], ["BTC/USDT", "BTC/USDT"])),
    ("stop hors bornes", _mutate(["stop_loss"], 0.9)),
    ("stop negatif", _mutate(["stop_loss"], -0.01)),
    ("duree trop longue", _mutate(["max_hold_minutes"], 10_000_000)),
    ("decalage hors bornes", _mutate(["limit_offset_bps"], 5000)),
    ("type d'ordre inconnu", _mutate(["order_type"], "stop_limit")),
    ("seuil RSI hors bornes", _mutate(["entry", "children", 0, "threshold"], 150)),
    ("periode RSI hors bornes", _mutate(["entry", "children", 0, "brick", "period"], 1)),
    ("rapide >= lente", _mutate(["entry", "children", 1, "brick", "fast"], 200)),
    ("brique inconnue", _mutate(["entry", "children", 0, "brick"], {"brick": "macd"})),
    ("operateur inconnu", _mutate(["entry", "children", 0, "op"], "eq")),
    ("champ en trop", _mutate(["leverage"], 3)),
    ("noeud ET a un enfant", _mutate(["entry", "children"], [sample()["exit"]])),
    ("taille x paires > 1", _mutate(["position_size"], 0.8)),
    (
        "modele mal nomme",
        _mutate(
            ["exit", "brick"],
            {"brick": "model_forecast", "model_id": "Kronos Mini!"},
        ),
    ),
]


@pytest.mark.parametrize(("label", "data"), INVALID, ids=[x[0] for x in INVALID])
def test_invalid_genomes_rejected_with_readable_reason(label: str, data: dict[str, Any]) -> None:
    genome, reasons = genome_mod.validate_genome(data)
    assert genome is None, label
    assert reasons and all(isinstance(r, str) and r for r in reasons)
    with pytest.raises(genome_mod.GenomeError) as exc:
        genome_mod.parse_genome(data)
    assert exc.value.reasons == reasons
    assert str(exc.value)


def test_reason_names_the_faulty_field_in_french() -> None:
    _, reasons = genome_mod.validate_genome(_mutate(["stop_loss"], 0.9))
    assert any("stop_loss" in r for r in reasons)
    _, reasons = genome_mod.validate_genome(_mutate(["entry", "children", 0, "threshold"], 150))
    assert any("seuil" in r for r in reasons)


def test_tree_too_deep_rejected() -> None:
    leaf = sample()["exit"]
    deep: dict[str, Any] = leaf
    for i in range(genome_mod.MAX_DEPTH + 1):
        deep = {"type": "and" if i % 2 else "or", "children": [deep, leaf]}
    genome, reasons = genome_mod.validate_genome(_mutate(["entry"], deep))
    assert genome is None and any("profondeur" in r for r in reasons)


def test_not_json_rejected() -> None:
    genome, reasons = genome_mod.validate_genome("{pas du json")
    assert genome is None and reasons


def test_json_schema_export_for_llm() -> None:
    schema = genome_mod.genome_json_schema()
    dumped = json.dumps(schema)
    assert "entry" in schema["properties"]
    for brick in ("rsi", "ma_cross", "donchian", "bollinger", "vwap", "volatility", "roc"):
        assert f'"{brick}"' in dumped
    assert '"model_forecast"' in dumped and '"sentiment"' in dumped and '"funding"' in dumped
    assert "witness" not in schema["properties"]  # le LLM ne compose pas de temoin


def test_neighbors_are_valid_close_and_deterministic() -> None:
    g = genome_mod.parse_rule_genome(sample())
    h = genome_mod.genome_hash(g)
    ns = genome_mod.neighbors(g, 12)
    assert 0 < len(ns) <= 12
    hashes = [genome_mod.genome_hash(n) for n in ns]
    assert len(set(hashes)) == len(hashes) and h not in hashes
    assert hashes == [genome_mod.genome_hash(n) for n in genome_mod.neighbors(g, 12)]
    for n in ns:
        # meme structure : memes paires, meme type d'ordre, memes briques
        assert n.pairs == g.pairs and n.order_type == g.order_type
        assert [p.brick.brick for p in genome_mod.iter_predicates(n.entry)] == [
            p.brick.brick for p in genome_mod.iter_predicates(g.entry)
        ]
        # revalidation complete
        assert genome_mod.validate_genome(genome_mod.canonical_json(n))[0] is not None
    # petit decalage : stop a moins de 50 % de l'original
    assert all(abs(n.stop_loss - g.stop_loss) <= 0.5 * g.stop_loss for n in ns)


def test_neighbors_can_exceed_single_moves() -> None:
    g = genome_mod.parse_genome(sample())
    ns = genome_mod.neighbors(g, 60)
    assert len(ns) > 20
    assert len({genome_mod.genome_hash(n) for n in ns}) == len(ns)


def test_parse_rule_genome_refuses_witness() -> None:
    with pytest.raises(genome_mod.GenomeError):
        genome_mod.parse_rule_genome({"kind": "witness", "witness": "cash"})


def test_witness_genomes() -> None:
    cash = genome_mod.witness_genome("cash")
    hold = genome_mod.witness_genome("btc_hold")
    assert cash.kind == "witness" and hold.witness == "btc_hold"
    assert genome_mod.genome_hash(cash) != genome_mod.genome_hash(hold)
    assert genome_mod.neighbors(cash, 5) == []
    assert genome_mod.parse_genome({"kind": "witness", "witness": "cash"}) == cash
    with pytest.raises(genome_mod.GenomeError):
        genome_mod.parse_genome({"kind": "witness", "witness": "eth_hold"})


def test_models_used_and_bricks() -> None:
    d = _mutate(["exit", "brick"], {"brick": "model_forecast", "model_id": "kronos-mini"})
    d["exit"]["threshold"] = 0.001
    g = genome_mod.parse_genome(d)
    assert genome_mod.models_used(g) == ["kronos-mini"]
    keys = genome_mod.brick_keys(g)
    assert "model_forecast:kronos-mini" in keys and "rsi(period=14)" in keys
