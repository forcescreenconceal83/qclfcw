# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Client Revolut X : signature Ed25519 verifiee sur la requete reellement envoyee."""

from __future__ import annotations

import base64
import json
from typing import Any

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.revolutx.client import (
    WEEK_MS,
    RevolutXClient,
    RevolutXError,
    load_private_key,
    signature_message,
)


def make_pem() -> tuple[str, Ed25519PrivateKey]:
    key = Ed25519PrivateKey.generate()
    pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    return pem, key


def verifying_client(
    routes: dict[str, Any], seen: list[httpx.Request] | None = None, status: int = 200
) -> tuple[RevolutXClient, Ed25519PrivateKey]:
    pem, key = make_pem()
    public = key.public_key()

    def handler(request: httpx.Request) -> httpx.Response:
        raw = request.url.raw_path.decode()
        path, _, query = raw.partition("?")
        msg = signature_message(request.headers["X-Revx-Timestamp"], request.method, path, query)
        public.verify(base64.b64decode(request.headers["X-Revx-Signature"]), msg)
        assert request.headers["X-Revx-API-Key"] == "k" * 64
        if seen is not None:
            seen.append(request)
        body = routes.get(path)
        if callable(body):
            body = body(request)
        if body is None:
            return httpx.Response(404, json={"message": f"not found {path}"})
        return httpx.Response(status, content=json.dumps(body))

    http = httpx.Client(transport=httpx.MockTransport(handler))
    return RevolutXClient("k" * 64, pem, http=http), key


def test_balances_signed_request() -> None:
    client, _ = verifying_client({"/api/1.0/balances": [{"currency": "BTC", "total": "1"}]})
    assert client.balances() == [{"currency": "BTC", "total": "1"}]


def test_query_string_is_signed_with_commas() -> None:
    seen: list[httpx.Request] = []
    client, _ = verifying_client(
        {"/api/1.0/tickers": {"data": [{"symbol": "BTC/USD"}], "metadata": {}}}, seen
    )
    assert client.tickers(["BTC/USD", "ETH/USD"]) == [{"symbol": "BTC/USD"}]
    assert seen[0].url.raw_path.decode().endswith("symbols=BTC-USD,ETH-USD")


def test_error_message_extracted() -> None:
    client, _ = verifying_client({"/api/1.0/balances": {"message": "whitelisted IP"}}, status=401)
    with pytest.raises(RevolutXError) as exc:
        client.balances()
    assert exc.value.status == 401 and exc.value.message == "whitelisted IP"


def test_historical_orders_follow_cursor_and_week_limit() -> None:
    def page(request: httpx.Request) -> dict[str, Any]:
        if request.url.params.get("cursor") == "c2":
            return {"data": [{"id": "b"}], "metadata": {}}
        return {"data": [{"id": "a"}], "metadata": {"next_cursor": "c2"}}

    client, _ = verifying_client({"/api/1.0/orders/historical": page})
    assert [o["id"] for o in client.iter_historical_orders(0, WEEK_MS)] == ["a", "b"]
    with pytest.raises(ValueError):
        client.historical_orders(0, WEEK_MS + 1)


def test_candles_are_chunked_and_deduplicated() -> None:
    seen: list[httpx.Request] = []

    def candles(request: httpx.Request) -> dict[str, Any]:
        since = int(request.url.params["since"])
        return {"data": [{"start": since, "close": "1"}, {"start": 0, "close": "1"}]}

    client, _ = verifying_client({"/api/1.0/candles/BTC-USD": candles}, seen)
    day = 86_400_000
    out = client.candles("BTC/USD", 1440, 0, 250 * day)
    assert len(seen) == 3  # 100 + 100 + 50 jours
    assert [c["start"] for c in out] == [0, 100 * day, 200 * day]


def test_private_key_formats() -> None:
    pem, key = make_pem()
    raw = key.private_bytes(
        serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption()
    )
    collapsed = pem.replace("\n", " ")
    for text in (pem, collapsed, base64.b64encode(raw).decode()):
        loaded = load_private_key(text)
        assert (
            loaded.private_bytes(
                serialization.Encoding.Raw,
                serialization.PrivateFormat.Raw,
                serialization.NoEncryption(),
            )
            == raw
        )
    with pytest.raises(ValueError):
        load_private_key("")


def test_rate_limit_is_retried_with_fresh_signature() -> None:
    pem, key = make_pem()
    public = key.public_key()
    statuses = [429, 429, 200]

    def handler(request: httpx.Request) -> httpx.Response:
        raw = request.url.raw_path.decode()
        path, _, query = raw.partition("?")
        msg = signature_message(request.headers["X-Revx-Timestamp"], request.method, path, query)
        public.verify(base64.b64decode(request.headers["X-Revx-Signature"]), msg)
        status = statuses.pop(0)
        body = {"message": "Rate limit exceeded"} if status == 429 else [{"currency": "BTC"}]
        return httpx.Response(status, content=json.dumps(body))

    client = RevolutXClient(
        "k" * 64, pem, http=httpx.Client(transport=httpx.MockTransport(handler))
    )
    waits: list[float] = []
    client._sleep = waits.append
    assert client.balances() == [{"currency": "BTC"}]
    assert waits == [2.0, 4.0]


def test_transactions_window_limit() -> None:
    client, _ = verifying_client({"/api/1.0/transactions": {"data": [{"id": "t"}], "metadata": {}}})
    assert [t["id"] for t in client.iter_transactions(0, 30 * 86_400_000)] == ["t"]
    with pytest.raises(ValueError):
        client.transactions(0, 30 * 86_400_000 + 1)


def test_place_order_signs_minified_body() -> None:
    pem, key = make_pem()
    public = key.public_key()
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = request.content.decode()
        msg = signature_message(
            request.headers["X-Revx-Timestamp"], "POST", request.url.path, "", body
        )
        public.verify(base64.b64decode(request.headers["X-Revx-Signature"]), msg)
        assert " " not in body
        seen.append(request)
        return httpx.Response(
            200, json={"data": {"venue_order_id": "v", "client_order_id": "c", "state": "new"}}
        )

    client = RevolutXClient(
        "k" * 64, pem, http=httpx.Client(transport=httpx.MockTransport(handler))
    )
    order = {
        "client_order_id": "c",
        "symbol": "BTC-USD",
        "side": "buy",
        "order_configuration": {"market": {"quote_size": "10.00"}},
    }
    assert client.place_order(order) == {
        "venue_order_id": "v",
        "client_order_id": "c",
        "state": "new",
    }
    assert seen[0].url.path == "/api/1.0/orders"


def test_stale_timestamp_is_retried_once_for_reads() -> None:
    pem, key = make_pem()
    statuses = [409, 409]

    def handler(request: httpx.Request) -> httpx.Response:
        status = statuses.pop(0) if statuses else 200
        if status == 409:
            return httpx.Response(409, json={"message": "Request timestamp is too old"})
        return httpx.Response(200, json=[{"currency": "BTC"}])

    client = RevolutXClient(
        "k" * 64, pem, http=httpx.Client(transport=httpx.MockTransport(handler))
    )
    waits: list[float] = []
    client._sleep = waits.append
    with pytest.raises(RevolutXError):  # deux refus : une seule relance
        client.balances()
    statuses.append(409)
    assert client.balances() == [{"currency": "BTC"}] and waits == []
