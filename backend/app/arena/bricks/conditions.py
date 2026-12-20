# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Evaluation vectorisee des conditions du genome (arbres ET / OU de predicats). Pur.

Un predicat sur une valeur NaN (chauffe, donnee externe absente) est faux.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np
from numpy.typing import NDArray

from app.arena.bricks.specs import AnyBrick, brick_key
from app.arena.genome import AndNode, OrNode, Predicate, iter_predicates
from app.arena.store import FloatArray

BoolArray = NDArray[np.bool_]
SeriesOf = Callable[[AnyBrick], FloatArray]


def predicate_mask(values: FloatArray, op: str, threshold: float) -> BoolArray:
    with np.errstate(invalid="ignore"):
        if op == "gt":
            return values > threshold
        if op == "lt":
            return values < threshold
        prev = np.concatenate(([np.nan], values[:-1]))
        if op == "cross_above":
            return (values > threshold) & (prev <= threshold)
        if op == "cross_below":
            return (values < threshold) & (prev >= threshold)
    raise ValueError(f"operateur inconnu : {op}")


def evaluate(cond: Predicate | AndNode | OrNode, series_of: SeriesOf) -> BoolArray:
    if isinstance(cond, Predicate):
        return predicate_mask(series_of(cond.brick), cond.op, cond.threshold)
    masks = [evaluate(c, series_of) for c in cond.children]
    if isinstance(cond, AndNode):
        return np.asarray(np.logical_and.reduce(masks), dtype=np.bool_)
    return np.asarray(np.logical_or.reduce(masks), dtype=np.bool_)


def snapshot(
    cond: Predicate | AndNode | OrNode | None, series_of: SeriesOf, i: int
) -> dict[str, float | None]:
    """Valeurs des briques de la condition a la bougie i (inputs stockes avec chaque trade)."""
    out: dict[str, float | None] = {}
    for p in iter_predicates(cond):
        v = float(series_of(p.brick)[i])
        out[brick_key(p.brick)] = None if np.isnan(v) else v
    return out
