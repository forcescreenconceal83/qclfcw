# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Adaptateur Hummingbot via hummingbot-api (REST, auth basic). Lecture defensive.

Routes verifiees sur l'OpenAPI de hummingbot-api (image latest, 2026-09) : GET
/bot-orchestration/{bot}/status, POST /trading/positions, POST /portfolio/state, POST
/bot-orchestration/start-bot et stop-bot. Toute erreur reseau donne un statut `offline` sans
lever : le control plane ne depend pas du conteneur.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import httpx

from app.core.logging import get_logger
from app.engines.base import Engine, EnginePnl, EnginePosition, EngineStatus

log = get_logger(__name__)


class HummingbotEngine(Engine):
    name = "hummingbot"

    def __init__(
        self,
        base_url: str,
        user: str,
        password: str,
        bot_name: str,
        mode: str = "paper",
        client: httpx.Client | None = None,
        account: str = "master_account",
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.bot_name = bot_name
        self.mode = mode
        self.account = account
        self._client = client or httpx.Client(auth=(user, password), timeout=5.0)

    def _get(self, path: str, **params: Any) -> Any:
        r = self._client.get(f"{self.base_url}{path}", params=params or None)
        r.raise_for_status()
        return r.json()

    def _post(self, path: str, body: dict[str, Any]) -> Any:
        r = self._client.post(f"{self.base_url}{path}", json=body)
        r.raise_for_status()
        return r.json()

    def status(self) -> EngineStatus:
        try:
            data = self._get(f"/bot-orchestration/{self.bot_name}/status")
        except (httpx.HTTPError, ValueError) as exc:
            return EngineStatus(
                name=self.name, mode=self.mode, status="offline", details={"error": str(exc)}
            )
        inner = data.get("data") if isinstance(data.get("data"), dict) else {}
        raw = str(inner.get("status") or data.get("status") or "unknown").lower()
        if raw in {"running", "active"}:
            mapped = "running"
        elif raw in {"not_found", "success", "stopped"}:
            # API joignable mais bot non deploye ou arrete
            mapped = "stopped"
        else:
            mapped = raw
        return EngineStatus(
            name=self.name,
            mode=self.mode,
            status=mapped,
            last_seen=datetime.now(UTC),
            details={"bot_name": self.bot_name, "raw": inner or data},
        )

    def positions(self) -> list[EnginePosition]:
        try:
            data = self._post("/trading/positions", {"account_names": [self.account], "limit": 200})
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("hummingbot_positions_failed", error=str(exc))
            return []
        rows = data if isinstance(data, list) else data.get("data") or data.get("positions") or []
        out: list[EnginePosition] = []
        for r in rows:
            try:
                out.append(self._normalize(r))
            except (KeyError, TypeError, ValueError) as exc:
                log.warning("hummingbot_position_skip", error=str(exc), row=r)
        return out

    def _normalize(self, r: dict[str, Any]) -> EnginePosition:
        pair = str(r.get("trading_pair") or r.get("pair"))
        qty = abs(float(r.get("amount") or r.get("quantity") or 0.0))
        entry = float(r.get("entry_price") or 0.0)
        mark = float(r.get("mark_price") or r.get("current_price") or entry)
        side = str(r.get("side") or r.get("position_side") or "short").lower()
        opened = r.get("timestamp") or r.get("opened_at")
        opened_at = (
            datetime.fromtimestamp(float(opened), tz=UTC)
            if isinstance(opened, int | float)
            else datetime.now(UTC)
        )
        return EnginePosition(
            external_id=str(r.get("id") or f"{r.get('connector_name', 'hb')}:{pair}:{side}"),
            pair=pair,
            strategy="funding_arb",
            side=side,
            qty=qty,
            entry_price=entry,
            mark_price=mark,
            notional_usd=qty * mark,
            unrealized_pnl=float(r.get("unrealized_pnl") or 0.0),
            funding=float(r.get("cumulative_funding") or r.get("funding") or 0.0),
            fees=float(r.get("fees") or r.get("cum_fees_quote") or 0.0),
            opened_at=opened_at,
            inputs={"source": "hummingbot", "raw": r},
        )

    def pnl(self) -> EnginePnl:
        try:
            data = self._post("/portfolio/state", {"account_names": [self.account]})
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("hummingbot_pnl_failed", error=str(exc))
            return EnginePnl()
        equity = 0.0
        payload = data.get("data", data) if isinstance(data, dict) else {}
        for account in payload.values() if isinstance(payload, dict) else []:
            if isinstance(account, dict):
                for connector in account.values():
                    if isinstance(connector, list):
                        for bal in connector:
                            equity += float(bal.get("value") or 0.0)
        positions = self.positions()
        return EnginePnl(
            unrealized=sum(p.unrealized_pnl for p in positions),
            funding=sum(p.funding for p in positions),
            fees=sum(p.fees for p in positions),
            exposure_usd=sum(p.notional_usd for p in positions),
            equity_usd=equity,
        )

    def start(self) -> None:
        self._post(
            "/bot-orchestration/start-bot",
            {"bot_name": self.bot_name, "log_level": "INFO", "async_backend": True},
        )

    def stop(self) -> None:
        self._post(
            "/bot-orchestration/stop-bot",
            {"bot_name": self.bot_name, "skip_order_cancellation": False, "async_backend": True},
        )
