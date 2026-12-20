# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Client REST Revolut X (ADR-018, ADR-021).

Authentification : en-tetes X-Revx-API-Key, X-Revx-Timestamp, X-Revx-Signature. La signature est
Ed25519 (base64) du message `timestamp + METHODE + chemin depuis /api + query sans ? + body`.

Routes d'ecriture : `place_order` (appelee par `app/revolutx/execution.py` apres les controles
ADR-021, ou par AutoCryptoBot et l'etage 3 de l'arene dans leurs plafonds) et `cancel_order`
(ordres limites expires, ADR-030). Aucun retrait.
Symboles : tiret en requete (BTC-USD), slash en reponse (BTC/USD).
"""

from __future__ import annotations

import base64
import json
import re
import time
from collections.abc import Callable, Iterator
from typing import Any
from urllib.parse import urlencode, urlparse

import httpx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.core.logging import get_logger

log = get_logger(__name__)

DEFAULT_BASE_URL = "https://revx.revolut.com/api/1.0"
WEEK_MS = 7 * 86_400_000
TX_WINDOW_MS = 30 * 86_400_000
RATE_LIMIT_RETRIES = 3
MAX_CANDLES_PER_CALL = 100

_PEM_RE = re.compile(r"-----BEGIN ([A-Z ]+)-----(.*?)-----END \1-----", re.S)


class RevolutXError(RuntimeError):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(f"Revolut X HTTP {status} : {message}")
        self.status = status
        self.message = message


def load_private_key(text: str) -> Ed25519PrivateKey:
    """Charge une cle privee Ed25519 : PEM (meme colle sur une ligne), DER ou brute en base64."""
    s = text.strip()
    if not s:
        raise ValueError("cle privee Revolut X absente")
    key: object
    m = _PEM_RE.search(s)
    if m:
        label, body = m.group(1), re.sub(r"\s+", "", m.group(2))
        lines = "\n".join(body[i : i + 64] for i in range(0, len(body), 64))
        pem = f"-----BEGIN {label}-----\n{lines}\n-----END {label}-----\n"
        key = serialization.load_pem_private_key(pem.encode(), password=None)
    else:
        raw = base64.b64decode(re.sub(r"\s+", "", s))
        if len(raw) == 32:
            key = Ed25519PrivateKey.from_private_bytes(raw)
        else:
            key = serialization.load_der_private_key(raw, password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("la cle privee Revolut X doit etre de type Ed25519")
    return key


def signature_message(ts: str, method: str, path: str, query: str = "", body: str = "") -> bytes:
    return f"{ts}{method.upper()}{path}{query}{body}".encode()


def dash(symbol: str) -> str:
    return symbol.replace("/", "-")


class RevolutXClient:
    def __init__(
        self,
        api_key: str,
        private_key: str,
        base_url: str = DEFAULT_BASE_URL,
        http: httpx.Client | None = None,
        timeout: float = 15.0,
    ) -> None:
        if not api_key:
            raise ValueError("cle API Revolut X absente")
        self.api_key = api_key
        self._key = load_private_key(private_key)
        parsed = urlparse(base_url.rstrip("/"))
        self._origin = f"{parsed.scheme}://{parsed.netloc}"
        self._base_path = parsed.path
        self._http = http or httpx.Client(timeout=timeout)
        self._sleep: Callable[[float], None] = time.sleep

    def close(self) -> None:
        self._http.close()

    # ------------------------------------------------------------------ transport

    def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        items = [(k, v) for k, v in (params or {}).items() if v is not None and v != ""]
        query = urlencode(items, safe=",")
        full_path = self._base_path + path
        ts = str(int(time.time() * 1000))
        sig = self._key.sign(signature_message(ts, "GET", full_path, query))
        url = self._origin + full_path + (f"?{query}" if query else "")
        headers = {
            "Accept": "application/json",
            "X-Revx-API-Key": self.api_key,
            "X-Revx-Timestamp": ts,
            "X-Revx-Signature": base64.b64encode(sig).decode(),
        }
        resp = self._http.get(url, headers=headers)
        for attempt in range(RATE_LIMIT_RETRIES):
            stale = resp.status_code == 409 and "timestamp" in resp.text.lower()
            if resp.status_code != 429 and not (stale and attempt == 0):
                break
            # limite de debit : attente croissante ; horodatage refuse (horloge du conteneur
            # en retard apres une pause de la VM) : une seule relance immediate. Dans les deux
            # cas nouvelle signature avec un horodatage frais. Lecture seule uniquement.
            if not stale:
                self._sleep(2.0 * (attempt + 1))
            ts = str(int(time.time() * 1000))
            headers["X-Revx-Timestamp"] = ts
            sig = self._key.sign(signature_message(ts, "GET", full_path, query))
            headers["X-Revx-Signature"] = base64.b64encode(sig).decode()
            resp = self._http.get(url, headers=headers)
        if resp.status_code >= 400:
            message = resp.text[:300]
            try:
                payload = resp.json()
                if isinstance(payload, dict) and payload.get("message"):
                    message = str(payload["message"])
            except ValueError:
                pass
            raise RevolutXError(resp.status_code, message)
        if not resp.content:
            return None
        return resp.json()

    def place_order(self, body: dict[str, Any]) -> dict[str, Any]:
        """POST /orders, corps JSON minifie signe. Pas de nouvelle tentative (ordre reel)."""
        payload = json.dumps(body, separators=(",", ":"))
        full_path = self._base_path + "/orders"
        ts = str(int(time.time() * 1000))
        sig = self._key.sign(signature_message(ts, "POST", full_path, "", payload))
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "X-Revx-API-Key": self.api_key,
            "X-Revx-Timestamp": ts,
            "X-Revx-Signature": base64.b64encode(sig).decode(),
        }
        resp = self._http.post(self._origin + full_path, content=payload, headers=headers)
        if resp.status_code >= 400:
            message = resp.text[:300]
            try:
                data = resp.json()
                if isinstance(data, dict) and data.get("message"):
                    message = str(data["message"])
            except ValueError:
                pass
            raise RevolutXError(resp.status_code, message)
        data = resp.json() if resp.content else {}
        out = data.get("data") if isinstance(data, dict) else None
        if isinstance(out, list):
            out = out[0] if out else {}
        return dict(out or {})

    def cancel_order(self, venue_order_id: str) -> None:
        """DELETE /orders/{id} : annule un ordre ouvert (AutoCryptoBot, ADR-030). Sans relance."""
        full_path = f"{self._base_path}/orders/{venue_order_id}"
        ts = str(int(time.time() * 1000))
        sig = self._key.sign(signature_message(ts, "DELETE", full_path))
        headers = {
            "Accept": "application/json",
            "X-Revx-API-Key": self.api_key,
            "X-Revx-Timestamp": ts,
            "X-Revx-Signature": base64.b64encode(sig).decode(),
        }
        resp = self._http.delete(self._origin + full_path, headers=headers)
        if resp.status_code >= 400:
            raise RevolutXError(resp.status_code, resp.text[:300])

    # ------------------------------------------------------------------ compte

    def balances(self) -> list[dict[str, Any]]:
        data = self._get("/balances")
        return list(data or [])

    def pairs(self) -> dict[str, dict[str, Any]]:
        data = self._get("/configuration/pairs")
        return dict(data or {})

    def currencies(self) -> dict[str, dict[str, Any]]:
        data = self._get("/configuration/currencies")
        return dict(data or {})

    # ------------------------------------------------------------------ marche

    def tickers(self, symbols: list[str] | None = None) -> list[dict[str, Any]]:
        params = {"symbols": ",".join(dash(s) for s in symbols)} if symbols else None
        data = self._get("/tickers", params)
        return list((data or {}).get("data") or [])

    def candles(self, symbol: str, interval: int, since: int, until: int) -> list[dict[str, Any]]:
        """Bougies sur [since, until], decoupees en appels de 100 bougies maximum."""
        step = interval * 60_000 * MAX_CANDLES_PER_CALL
        out: dict[int, dict[str, Any]] = {}
        start = since
        while start < until:
            end = min(until, start + step)
            data = self._get(
                f"/candles/{dash(symbol)}", {"interval": interval, "since": start, "until": end}
            )
            for c in (data or {}).get("data") or []:
                out[int(c["start"])] = c
            start = end
        return [out[k] for k in sorted(out)]

    # ------------------------------------------------------------------ ordres

    def historical_orders(
        self, start_date: int, end_date: int, cursor: str | None = None, limit: int | None = None
    ) -> dict[str, Any]:
        if end_date - start_date > WEEK_MS:
            raise ValueError("Revolut X limite l'historique a une semaine par requete")
        params: dict[str, Any] = {
            "start_date": start_date,
            "end_date": end_date,
            "cursor": cursor,
            "limit": limit,
        }
        return dict(self._get("/orders/historical", params) or {})

    def iter_historical_orders(self, start_date: int, end_date: int) -> Iterator[dict[str, Any]]:
        cursor: str | None = None
        while True:
            page = self.historical_orders(start_date, end_date, cursor=cursor)
            yield from page.get("data") or []
            cursor = (page.get("metadata") or {}).get("next_cursor")
            if not cursor:
                return

    def transactions(
        self, start_date: int, end_date: int, cursor: str | None = None, limit: int = 1900
    ) -> dict[str, Any]:
        if end_date - start_date > TX_WINDOW_MS:
            raise ValueError("Revolut X limite les transactions a 30 jours par requete")
        params: dict[str, Any] = {
            "start_date": start_date,
            "end_date": end_date,
            "cursor": cursor,
            "limit": limit,
        }
        return dict(self._get("/transactions", params) or {})

    def iter_transactions(self, start_date: int, end_date: int) -> Iterator[dict[str, Any]]:
        cursor: str | None = None
        while True:
            page = self.transactions(start_date, end_date, cursor=cursor)
            yield from page.get("data") or []
            cursor = (page.get("metadata") or {}).get("next_cursor")
            if not cursor:
                return

    def order(self, venue_order_id: str) -> dict[str, Any]:
        data = self._get(f"/orders/{venue_order_id}")
        return dict((data or {}).get("data") or {})
