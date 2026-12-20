# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Configuration centrale via Pydantic Settings.

Tout parametre sensible vient de l'environnement (.env a la racine du repo).
Le mode live se bascule dans la page Configuration (interrupteur + phrase, ADR-029).
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Racine du repo : backend/app/core/config.py -> parents[3]
REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Mode d'execution
    live_trading: bool = Field(default=False, description="Bascule par l'interrupteur (ADR-029)")
    app_env: str = "dev"
    log_level: str = "INFO"

    # Base de donnees
    db_path: str = "data/platform.db"

    # LLM (agents de support uniquement)
    llm_provider: str = "anthropic"  # anthropic | openai
    anthropic_api_key: str = ""
    llm_model: str = "claude-sonnet-5"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    llm_daily_budget_usd: float = 5.0
    # AI-Engine de l'arene (lot 10.9) : modele et budget ci-dessus
    arena_engine_max_hypotheses: int = 5
    arena_engine_max_tokens: int = 12000

    # Exchange
    exchange: str = "bybit"
    exchange_api_key: str = ""
    exchange_api_secret: str = ""
    exchange_api_passphrase: str = ""

    # Revolut X (conseiller en lecture seule, ADR-018)
    revolutx_api_key: str = ""
    revolutx_private_key: str = ""  # PEM Ed25519
    revolutx_api_url: str = "https://revx.revolut.com/api/1.0"
    revolutx_execution_enabled: bool = False  # bouton Executer (ADR-021), compte reel
    revolutx_max_order_usd: float = 500.0
    revolutx_daily_max_usd: float = 2000.0

    # Moteurs externes
    hummingbot_api_url: str = "http://localhost:8001"
    hummingbot_api_user: str = "admin"
    hummingbot_api_password: str = "admin"
    hummingbot_bot_name: str = "funding_arb_paper"
    freqtrade_api_url: str = "http://localhost:8081"
    freqtrade_api_user: str = "freqtrader"
    freqtrade_api_password: str = "freqtrader"
    freqtrade_user_data: str = "infra/freqtrade/user_data"

    # Notifications Discord (ADR-024)
    discord_enabled: bool = False
    discord_webhook_url: str = ""
    discord_mention_user_id: str = ""
    notify_min_severity: str = "info"
    notify_categories: str = (
        "alertes,ordres,recommandations,opportunites,resume,satellite,ops,autobot,arena"
    )
    notify_mention_categories: str = "alertes,ordres,recommandations,opportunites,resume"
    daily_summary_time: str = "20:00"  # Europe/Paris
    public_base_url: str = "http://localhost:5174"

    # Resume IA des news (ADR-027)
    news_extra_keywords: str = ""
    news_digest_time: str = "07:00"  # Europe/Paris

    # Capital de reference (paper) en USD
    initial_capital_usd: float = 10_000.0
    satellite_max_pct: float = 0.10

    # Scheduler
    scheduler_enabled: bool = True

    # Wallets satellite (V2, execution DEX ; inutilises en paper)
    satellite_wallet_solana_address: str = ""
    satellite_wallet_solana_private_key: str = ""
    satellite_wallet_evm_address: str = ""
    satellite_wallet_evm_private_key: str = ""

    # Stockage chiffre des secrets saisis dans l'UI (defaut : data/)
    secrets_dir: str = ""

    # Sources satellite
    goplus_api_url: str = "https://api.gopluslabs.io/api/v1"
    dexscreener_api_url: str = "https://api.dexscreener.com"
    coingecko_api_url: str = "https://api.coingecko.com/api/v3"
    coingecko_api_key: str = ""
    cryptopanic_api_key: str = ""

    @property
    def db_file(self) -> Path:
        p = Path(self.db_path)
        return p if p.is_absolute() else REPO_ROOT / p

    @property
    def data_dir(self) -> Path:
        return REPO_ROOT / "data"

    @property
    def secrets_path(self) -> Path:
        return Path(self.secrets_dir) if self.secrets_dir else self.data_dir

    @property
    def active_llm_model(self) -> str:
        return self.openai_model if self.llm_provider == "openai" else self.llm_model

    @property
    def active_llm_key(self) -> str:
        return self.openai_api_key if self.llm_provider == "openai" else self.anthropic_api_key

    @property
    def is_live(self) -> bool:
        """Vrai si l'interrupteur de Configuration est sur live (ADR-029)."""
        return self.live_trading

    @property
    def mode(self) -> str:
        return "live" if self.is_live else "paper"


@lru_cache
def get_settings() -> Settings:
    return Settings()
