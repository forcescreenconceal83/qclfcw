# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Adaptateur Freqtrade en lecture seule (API REST du dry-run + resultats de backtest).

start()/stop() sont volontairement inertes : le labo ne se pilote pas depuis le control plane
et ne peut jamais passer en live (regle : dry-run force).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import httpx

from app.core.logging import get_logger
from app.engines.base import Engine, EnginePnl, EnginePosition, EngineStatus

log = get_logger(__name__)


def _unpriced_currencies(bal: dict[str, Any]) -> list[str]:
    """Cryptos detenues par le bot dont la valeur estimee est nulle : prix manquant (panne de
    l'exchange), le total de /balance les compte alors pour 0 (ADR-043)."""
    stake = str(bal.get("stake") or "")
    out: list[str] = []
    for c in bal.get("currencies") or []:
        cur = str(c.get("currency") or "")
        if not cur or cur == stake:
            continue
        held = float(c.get("bot_owned") or c.get("balance") or 0.0)
        value = float(c.get("est_stake_bot") or c.get("est_stake") or 0.0)
        if held > 0 and value <= 0:
            out.append(cur)
    return out


class FreqtradeEngine(Engine):
    name = "freqtrade"

    def __init__(
        self, base_url: str, user: str, password: str, client: httpx.Client | None = None
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._client = client or httpx.Client(auth=(user, password), timeout=5.0)

    def _get(self, path: str) -> Any:
        r = self._client.get(f"{self.base_url}/api/v1{path}")
        r.raise_for_status()
        return r.json()

    def status(self) -> EngineStatus:
        try:
            cfg = self._get("/show_config")
        except (httpx.HTTPError, ValueError) as exc:
            return EngineStatus(
                name=self.name, mode="paper", status="offline", details={"error": str(exc)}
            )
        dry = bool(cfg.get("dry_run", True))
        state = str(cfg.get("state", "unknown")).lower()
        if not dry:
            log.error("freqtrade_not_dry_run")
        return EngineStatus(
            name=self.name,
            mode="paper" if dry else "live",
            status="error" if not dry else ("running" if state == "running" else state),
            last_seen=datetime.now(UTC),
            details={
                "strategy": cfg.get("strategy"),
                "dry_run": dry,
                "bot_name": cfg.get("bot_name"),
            },
        )

    def positions(self) -> list[EnginePosition]:
        try:
            trades = self._get("/status")
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("freqtrade_status_failed", error=str(exc))
            return []
        out: list[EnginePosition] = []
        for t in trades:
            try:
                open_date = str(t.get("open_date") or t.get("open_timestamp"))
                opened = (
                    datetime.fromtimestamp(float(t["open_timestamp"]) / 1000, tz=UTC)
                    if t.get("open_timestamp")
                    else datetime.fromisoformat(open_date.replace("Z", "+00:00"))
                )
                out.append(
                    EnginePosition(
                        external_id=str(t["trade_id"]),
                        pair=str(t["pair"]),
                        strategy=str(t.get("strategy", "freqtrade")),
                        side="long",
                        qty=float(t.get("amount") or 0.0),
                        entry_price=float(t.get("open_rate") or 0.0),
                        mark_price=float(t.get("current_rate") or t.get("open_rate") or 0.0),
                        notional_usd=float(t.get("stake_amount") or 0.0),
                        unrealized_pnl=float(t.get("profit_abs") or 0.0),
                        fees=float(t.get("fee_open_cost") or 0.0),
                        opened_at=opened,
                        inputs={
                            "source": "freqtrade",
                            "enter_tag": t.get("enter_tag"),
                            "strategy": t.get("strategy"),
                            "open_rate": t.get("open_rate"),
                            "stake_amount": t.get("stake_amount"),
                        },
                    )
                )
            except (KeyError, TypeError, ValueError) as exc:
                log.warning("freqtrade_trade_skip", error=str(exc))
        return out

    def pnl(self) -> EnginePnl:
        try:
            p = self._get("/profit")
            bal = self._get("/balance")
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("freqtrade_profit_failed", error=str(exc))
            return EnginePnl(equity_reliable=False)
        starting = float(bal.get("starting_capital") or 0.0)
        unpriced = _unpriced_currencies(bal)
        if unpriced:
            log.warning("freqtrade_equity_unpriced", currencies=unpriced)
        return EnginePnl(
            realized=float(p.get("profit_closed_coin") or 0.0),
            unrealized=float(p.get("profit_all_coin") or 0.0)
            - float(p.get("profit_closed_coin") or 0.0),
            exposure_usd=sum(pos.notional_usd for pos in self.positions()),
            equity_usd=float(bal.get("total_bot") or bal.get("total") or 0.0),
            initial_capital_usd=starting,
            equity_reliable=not unpriced,
        )

    def start(self) -> None:
        log.info("freqtrade_start_ignored")

    def stop(self) -> None:
        log.info("freqtrade_stop_ignored")
