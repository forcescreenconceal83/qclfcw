# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Broker papier : simulation de fills avec frais et slippage, journal dans `orders`."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from app.models import Order, utcnow


@dataclass
class Fill:
    pair: str
    side: str
    qty: float
    price: float  # prix de fill (slippage inclus)
    fees: float
    ts: datetime
    order: Order | None = None


def simulate_fill(
    side: str, qty: float, ref_price: float, fee_rate: float, slippage: float
) -> tuple[float, float]:
    """Retourne (prix de fill, frais). Fonction pure."""
    if side == "buy":
        price = ref_price * (1.0 + slippage)
    elif side == "sell":
        price = ref_price * (1.0 - slippage)
    else:
        raise ValueError(f"side inconnu: {side}")
    fees = qty * price * fee_rate
    return price, fees


class PaperBroker:
    def __init__(self, engine: str, fee_rate: float, slippage: float) -> None:
        self.engine = engine
        self.fee_rate = fee_rate
        self.slippage = slippage

    def execute(
        self,
        session: Session,
        pair: str,
        side: str,
        qty: float,
        ref_price: float,
        *,
        position_id: int | None = None,
        order_type: str = "limit",
        details: dict[str, object] | None = None,
        slippage: float | None = None,
    ) -> Fill:
        price, fees = simulate_fill(
            side, qty, ref_price, self.fee_rate, self.slippage if slippage is None else slippage
        )
        ts = utcnow()
        order = Order(
            engine=self.engine,
            position_id=position_id,
            pair=pair,
            side=side,
            order_type=order_type,
            qty=qty,
            price=ref_price,
            fill_price=price,
            fees=fees,
            status="filled",
            ts=ts,
            details_json=json.dumps(details or {}),
        )
        session.add(order)
        return Fill(pair=pair, side=side, qty=qty, price=price, fees=fees, ts=ts, order=order)
