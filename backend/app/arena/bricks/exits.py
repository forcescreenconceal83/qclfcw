# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Briques de sortie et recherches de premier contact, vectorisees et pures.

Utilisees par le simulateur fin : stop, prise de profit, remplissage d'un ordre limite (le prix
doit etre traverse strictement) et prochain signal.
"""

from __future__ import annotations

import numpy as np

from app.arena.bricks.conditions import BoolArray
from app.arena.store import FloatArray, IntArray


def next_true_index(mask: BoolArray) -> IntArray:
    """out[i] = plus petit j >= i tel que mask[j], ou len(mask) s'il n'y en a pas."""
    n = int(mask.shape[0])
    idx = np.where(mask, np.arange(n, dtype=np.int64), np.int64(n))
    return np.minimum.accumulate(idx[::-1])[::-1].astype(np.int64)


def _first(cond: BoolArray, start: int) -> int | None:
    if cond.shape[0] == 0:
        return None
    k = int(np.argmax(cond))
    return start + k if bool(cond[k]) else None


def first_below(low: FloatArray, start: int, stop: int, price: float) -> int | None:
    """Premiere bougie de [start, stop) dont le plus bas passe strictement sous `price`
    (achat limite rempli)."""
    return _first(low[start:stop] < price, start)


def first_above(high: FloatArray, start: int, stop: int, price: float) -> int | None:
    """Premiere bougie de [start, stop) dont le plus haut passe strictement au-dessus de `price`
    (vente limite remplie)."""
    return _first(high[start:stop] > price, start)


def first_at_or_below(low: FloatArray, start: int, stop: int, price: float) -> int | None:
    """Premiere bougie de [start, stop) qui touche `price` par le bas (declenchement du stop)."""
    return _first(low[start:stop] <= price, start)


def first_at_or_above(high: FloatArray, start: int, stop: int, price: float) -> int | None:
    """Premiere bougie de [start, stop) qui touche `price` par le haut (prise de profit au
    marche)."""
    return _first(high[start:stop] >= price, start)


def stop_price(entry_price: float, stop_loss: float) -> float:
    return entry_price * (1.0 - stop_loss)


def take_profit_price(entry_price: float, take_profit: float) -> float:
    return entry_price * (1.0 + take_profit)
