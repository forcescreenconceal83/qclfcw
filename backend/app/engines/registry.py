# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Construction des moteurs a partir de la configuration."""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.engines.base import Engine
from app.engines.core_paper import CorePaperEngine
from app.engines.freqtrade import FreqtradeEngine
from app.engines.hummingbot import HummingbotEngine
from app.engines.market_data import CcxtMarketData
from app.models import StrategyParams
from app.strategies.funding_arb import FundingArbParams

DEFAULT_UNIVERSE_BASES = [
    "BTC",
    "ETH",
    "SOL",
    "XRP",
    "DOGE",
    "ADA",
    "LINK",
    "AVAX",
    "DOT",
    "LTC",
    "BNB",
    "SUI",
    "NEAR",
    "UNI",
    "AAVE",
    "ARB",
    "ENA",
    "WLD",
    "ONDO",
    "ETHFI",
]


def load_universe(settings: Settings) -> list[dict[str, Any]]:
    f = settings.data_dir / "pairs.json"
    if f.exists():
        data: list[dict[str, Any]] = json.loads(f.read_text())
        return data
    return [
        {"base": b, "perp": f"{b}/USDT:USDT", "spot": f"{b}/USDT", "funding_interval_hours": 8.0}
        for b in DEFAULT_UNIVERSE_BASES
    ]


def core_capital(settings: Settings) -> float:
    return settings.initial_capital_usd * (1.0 - settings.satellite_max_pct)


def active_params(session: Session, engine: str, default: dict[str, Any]) -> dict[str, Any]:
    """Params actifs depuis strategy_params ; cree la version 1 si absente."""
    row = session.execute(
        select(StrategyParams)
        .where(StrategyParams.engine == engine, StrategyParams.active.is_(True))
        .order_by(StrategyParams.version.desc())
    ).scalar_one_or_none()
    if row is None:
        row = StrategyParams(
            engine=engine,
            version=1,
            params_json=json.dumps(default),
            active=True,
            note="valeurs par defaut",
        )
        session.add(row)
        session.flush()
    data: dict[str, Any] = json.loads(row.params_json)
    return data


# Seuils retenus pour le run paper (ADR-008) : entree 10 %, sortie 0 %, ordres limite.
PAPER_CORE_PARAMS = FundingArbParams(entry_threshold=0.10, exit_threshold=0.0, use_taker=False)


def build_core_paper(session: Session, settings: Settings | None = None) -> CorePaperEngine:
    from app.risk.killswitch import entries_allowed

    s = settings or get_settings()
    params = FundingArbParams(**active_params(session, "core", PAPER_CORE_PARAMS.model_dump()))
    engine = CorePaperEngine(
        market=_market_data(),
        universe=load_universe(s),
        params=params,
        initial_capital=core_capital(s),
        entries_allowed=entries_allowed,
    )
    return engine.bind(session)


@lru_cache
def _market_data() -> CcxtMarketData:
    return CcxtMarketData()


def build_hummingbot(settings: Settings | None = None) -> HummingbotEngine:
    s = settings or get_settings()
    return HummingbotEngine(
        s.hummingbot_api_url,
        s.hummingbot_api_user,
        s.hummingbot_api_password,
        s.hummingbot_bot_name,
        mode=s.mode,
    )


def build_freqtrade(settings: Settings | None = None) -> FreqtradeEngine:
    s = settings or get_settings()
    return FreqtradeEngine(s.freqtrade_api_url, s.freqtrade_api_user, s.freqtrade_api_password)


def external_engines(settings: Settings | None = None) -> list[Engine]:
    """Moteurs externes (conteneurs) synchronises en base par le job sync."""
    return [build_hummingbot(settings), build_freqtrade(settings)]
