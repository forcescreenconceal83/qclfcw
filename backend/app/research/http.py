# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Outils HTTP communs aux collecteurs de recherche : client, cadence, lecture tolerante."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

import httpx

USER_AGENT = "Mozilla/5.0 (crypto-platform research)"


def default_client(timeout: float = 30.0) -> httpx.Client:
    return httpx.Client(timeout=timeout, follow_redirects=True, headers={"User-Agent": USER_AGENT})


class Throttle:
    """Espace les appels d'au moins `min_interval` secondes (sommeil et horloge injectables)."""

    def __init__(
        self,
        min_interval: float,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.min_interval = min_interval
        self._sleep = sleep
        self._clock = clock
        self._last: float | None = None

    def wait(self) -> None:
        now = self._clock()
        if self._last is not None:
            delay = self.min_interval - (now - self._last)
            if delay > 0:
                self._sleep(delay)
                now += delay
        self._last = now


def get_json(http: httpx.Client, url: str, **kwargs: Any) -> Any:
    resp = http.get(url, **kwargs)
    resp.raise_for_status()
    return resp.json()


def as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def to_float(value: Any) -> float | None:
    """Nombre fini ou None (chaines numeriques acceptees, booleens refuses)."""
    if value is None or isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if out == out and out not in (float("inf"), float("-inf")) else None


def pct_to_fraction(value: Any) -> float | None:
    """Pourcentage API (12.5) vers fraction (0.125)."""
    v = to_float(value)
    return v / 100.0 if v is not None else None
