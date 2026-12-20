# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Tests de connectivite lances depuis la page Configuration."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx

from app.core.config import Settings
from app.core.logging import get_logger

log = get_logger(__name__)


def _exchange(s: Settings) -> dict[str, Any]:
    from app.core.exchange import make_exchange

    ex = make_exchange(s, with_keys=bool(s.exchange_api_key))
    ticker = ex.fetch_ticker("BTC/USDT")
    details: dict[str, Any] = {"exchange": s.exchange, "btc_last": ticker.get("last")}
    if s.exchange_api_key:
        bal = ex.fetch_balance()
        usdt = (bal.get("total") or {}).get("USDT")
        details["usdt_total"] = usdt
        return {
            "ok": True,
            "message": f"{s.exchange} : cle valide, solde USDT {usdt}",
            "details": details,
        }
    return {
        "ok": True,
        "message": f"{s.exchange} : donnees publiques OK (aucune cle)",
        "details": details,
    }


def _anthropic(s: Settings) -> dict[str, Any]:
    if not s.anthropic_api_key:
        return {"ok": False, "message": "cle Anthropic absente"}
    import anthropic

    client = anthropic.Anthropic(api_key=s.anthropic_api_key)
    models = client.models.list(limit=5)
    ids = [m.id for m in models.data]
    return {
        "ok": True,
        "message": f"Anthropic OK, modele configure : {s.llm_model}",
        "details": {"models": ids},
    }


def _openai(s: Settings) -> dict[str, Any]:
    if not s.openai_api_key:
        return {"ok": False, "message": "cle OpenAI absente"}
    import openai

    client = openai.OpenAI(api_key=s.openai_api_key)
    models = client.models.list()
    ids = [m.id for m in list(models)[:5]]
    return {
        "ok": True,
        "message": f"OpenAI OK, modele configure : {s.openai_model}",
        "details": {"models": ids},
    }


def _discord(s: Settings) -> dict[str, Any]:
    from app.core.notify import (
        DiscordNotifier,
        Notification,
        is_discord_webhook,
        page_url,
        parse_list,
    )

    if not s.discord_webhook_url:
        return {"ok": False, "message": "URL du webhook absente"}
    if not is_discord_webhook(s.discord_webhook_url):
        return {"ok": False, "message": "URL de webhook Discord invalide"}
    mentions = parse_list(s.notify_mention_categories) | {"ops"}  # le test mentionne toujours
    ok = DiscordNotifier(s.discord_webhook_url, s.discord_mention_user_id, mentions).send(
        Notification(
            category="ops",
            severity="info",
            title="Maz CryptoBot : test de notification OK",
            body="Les notifications Discord sont branchees."
            + ("" if s.discord_enabled else " Interrupteur general encore desactive."),
            url=page_url("/configuration?onglet=notifications"),
        )
    )
    return {"ok": ok, "message": "message envoye" if ok else "envoi refuse par Discord"}


def _hummingbot(s: Settings) -> dict[str, Any]:
    from app.engines.registry import build_hummingbot

    st = build_hummingbot(s).status()
    ok = st.status not in {"offline", "error", "unknown"}
    return {"ok": ok, "message": f"hummingbot-api : {st.status}", "details": st.details}


def _freqtrade(s: Settings) -> dict[str, Any]:
    from app.engines.registry import build_freqtrade

    st = build_freqtrade(s).status()
    ok = st.status not in {"offline", "error", "unknown"}
    return {"ok": ok, "message": f"freqtrade : {st.status}", "details": st.details}


def _revolutx(s: Settings) -> dict[str, Any]:
    if not (s.revolutx_api_key and s.revolutx_private_key):
        return {"ok": False, "message": "cle API ou cle privee Revolut X absente"}
    from app.revolutx.client import RevolutXClient

    client = RevolutXClient(s.revolutx_api_key, s.revolutx_private_key, s.revolutx_api_url)
    try:
        balances = client.balances()
    finally:
        client.close()
    held = [b["currency"] for b in balances if float(b.get("total") or 0) > 0]
    return {
        "ok": True,
        "message": f"Revolut X : cle valide, {len(held)} devise(s) detenue(s)",
        "details": {"currencies": held},
    }


TESTS: dict[str, Callable[[Settings], dict[str, Any]]] = {
    "revolutx": _revolutx,
    "exchange": _exchange,
    "anthropic": _anthropic,
    "openai": _openai,
    "discord": _discord,
    "hummingbot": _hummingbot,
    "freqtrade": _freqtrade,
}


def run_test(target: str, settings: Settings) -> dict[str, Any]:
    fn = TESTS[target]
    try:
        return fn(settings)
    except (httpx.HTTPError, ValueError, OSError) as exc:
        return {"ok": False, "message": f"{target} : {exc}"[:400]}
    except Exception as exc:  # noqa: BLE001
        log.warning("settings_test_failed", target=target, error=str(exc)[:300])
        return {"ok": False, "message": f"{target} : {type(exc).__name__} : {exc}"[:400]}
