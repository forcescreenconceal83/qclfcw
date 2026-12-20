# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Resume lisible en francais d'un genome (fiche agent de l'arene). Module pur, sans I/O.

Exemple : "Achète BTC quand RSI 14 < 30 et écart EMA 20/100 > 0,1 %. Revend au stop de -2 %,
à l'objectif de +3 % ou après 4 h. Ordres limite post-only au cours de clôture, annulés après
5 min ; 25 % du capital par paire."
"""

from __future__ import annotations

from app.arena.bricks.specs import (
    AnyBrick,
    Bollinger,
    Donchian,
    Funding,
    MaCross,
    ModelForecast,
    Roc,
    Rsi,
    Sentiment,
    Volatility,
    Vwap,
)
from app.arena.genome import AndNode, AnyGenome, OrNode, Predicate, WitnessGenome

FAST_PASS_CODE = "fast_pass"

# libelles des motifs (codes du juge et de la passe rapide), pour le detail d'une generation
REASON_LABELS: dict[str, str] = {
    FAST_PASS_CODE: "écarté par la passe rapide",
    "min_trades": "trop peu de trades",
    "max_drawdown": "drawdown au-delà de la limite",
    "net_loss": "gain net nul ou négatif",
    "below_cash": "sous le témoin ne rien faire",
    "below_btc_hold": "sous le témoin BTC conservé",
    "overfit": "probabilité de surapprentissage trop forte",
    "robustness_unknown": "robustesse non mesurée",
    "fragile_robustness": "voisins fragiles",
    "fragile_loo": "Sharpe en retirant une fenêtre insuffisant",
    "fragile_regime": "positif dans un seul régime",
    "vault_missing": "coffre-fort non évalué",
    "vault_near_miss": "coffre-fort raté de peu",
    "vault_failed": "coffre-fort raté",
    "vault_consumed": "coffre-fort déjà consommé par la lignée",
    "lineage_cap": "plafond de promotions de la lignée",
    "score_below_promote": "score sous le seuil de promotion",
    "score_low": "score sous le seuil de mutation",
    "eliminatories_passed": "éliminatoires passées",
    "score_ok": "score au-dessus du seuil",
    "vault_pass": "coffre-fort réussi",
}
POSITIVE_CODES = frozenset({"eliminatories_passed", "score_ok", "vault_pass"})

# seuils exprimes en pourcentage (series de rendements ou d'ecarts relatifs)
PERCENT_BRICKS = frozenset({"ma_cross", "vwap", "volatility", "roc", "model_forecast", "funding"})


def _fr(x: float, fmt: str) -> str:
    return format(x, fmt).replace(".", ",")


def duration_text(minutes: int) -> str:
    if minutes % 1440 == 0:
        return f"{minutes // 1440} j"
    if minutes % 60 == 0:
        return f"{minutes // 60} h"
    if minutes > 60:
        return f"{minutes // 60} h {minutes % 60:02d}"
    return f"{minutes} min"


def brick_label(b: AnyBrick) -> str:
    if isinstance(b, MaCross):
        return f"écart {b.kind.upper()} {b.fast}/{b.slow}"
    if isinstance(b, Donchian):
        return f"position dans le canal de Donchian {b.period}"
    if isinstance(b, Rsi):
        return f"RSI {b.period}"
    if isinstance(b, Bollinger):
        return f"%B de Bollinger {b.period} ({_fr(b.width, 'g')} écarts-types)"
    if isinstance(b, Vwap):
        return f"écart au VWAP {b.period}"
    if isinstance(b, Volatility):
        return f"volatilité {'ATR' if b.method == 'atr' else 'écart-type'} {b.period}"
    if isinstance(b, Roc):
        return f"variation sur {duration_text(b.period)}"
    if isinstance(b, ModelForecast):
        return f"prévision {b.model_id}"
    if isinstance(b, Sentiment):
        return "sentiment"
    if isinstance(b, Funding):
        return "funding"
    raise ValueError(f"brique inconnue : {b}")


def threshold_text(brick: str, value: float) -> str:
    if brick in PERCENT_BRICKS:
        return f"{_fr(value * 100, '.3g')} %"
    if brick == "rsi":
        return _fr(value, "g")
    return _fr(value, ".2f")


def predicate_text(p: Predicate) -> str:
    label = brick_label(p.brick)
    thr = threshold_text(p.brick.brick, p.threshold)
    if p.op == "gt":
        return f"{label} > {thr}"
    if p.op == "lt":
        return f"{label} < {thr}"
    if p.op == "cross_above":
        return f"{label} passe au-dessus de {thr}"
    return f"{label} passe sous {thr}"


def condition_text(cond: Predicate | AndNode | OrNode, nested: bool = False) -> str:
    if isinstance(cond, Predicate):
        return predicate_text(cond)
    word = " et " if isinstance(cond, AndNode) else " ou "
    inner = word.join(condition_text(c, nested=True) for c in cond.children)
    return f"({inner})" if nested else inner


def _pct(x: float, signed: str) -> str:
    return f"{signed}{_fr(x * 100, 'g')} %"


def _bases(pairs: list[str]) -> str:
    names = [p.split("/")[0] for p in pairs]
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + " et " + names[-1]


def describe_genome(genome: AnyGenome) -> str:
    """Resume en francais, une a trois phrases."""
    if isinstance(genome, WitnessGenome):
        if genome.witness == "cash":
            return "Témoin : ne fait rien et reste en liquidités."
        return "Témoin : achète du BTC au début de chaque fenêtre et le garde jusqu'à la fin."
    pairs = list(genome.pairs)
    entry = condition_text(genome.entry)
    if len(pairs) == 1:
        buy = f"Achète {_bases(pairs)} quand {entry}."
    else:
        buy = f"Sur {_bases(pairs)}, chaque paire séparément : achète quand {entry}."
    exits = (
        f"au stop de {_pct(genome.stop_loss, '-')}, à l'objectif de "
        f"{_pct(genome.take_profit, '+')} ou après {duration_text(genome.max_hold_minutes)}"
    )
    if genome.exit is not None:
        sell = f"Revend quand {condition_text(genome.exit)}, {exits}."
    else:
        sell = f"Revend {exits}."
    if genome.order_type == "market":
        orders = "Ordres au marché (taker 0,09 %)"
    else:
        where = (
            f"à {_fr(genome.limit_offset_bps, 'g')} pb du cours de clôture"
            if genome.limit_offset_bps > 0
            else "au cours de clôture"
        )
        orders = (
            f"Ordres limite post-only {where}, annulés après "
            f"{duration_text(genome.limit_ttl_minutes)}"
        )
    size = f"{_fr(genome.position_size * 100, 'g')} % du capital par paire"
    return f"{buy} {sell} {orders} ; {size}."
