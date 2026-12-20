# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.agents.base import LlmClient, RawResponse
from app.core import secrets as secrets_mod
from app.core.config import Settings, get_settings
from app.core.secrets import SecretStore, apply_overrides
from app.core.settings_registry import LIVE_CONFIRM_PHRASE


@pytest.fixture
def store(tmp_path: Path) -> Iterator[SecretStore]:
    st = SecretStore(tmp_path)
    secrets_mod.set_store(st)
    s = get_settings()
    s.live_trading = False
    s.anthropic_api_key = ""
    s.openai_api_key = ""
    s.llm_provider = "anthropic"
    yield st
    secrets_mod.set_store(None)
    s.live_trading = False


def test_store_roundtrip_and_permissions(tmp_path: Path) -> None:
    st = SecretStore(tmp_path)
    assert st.load() == {}
    st.update({"anthropic_api_key": "sk-abcd1234", "llm_daily_budget_usd": 2.0})
    assert (tmp_path / ".secret-key").stat().st_mode & 0o777 == 0o600
    raw = (tmp_path / "secrets.json.enc").read_bytes()
    assert b"sk-abcd" not in raw
    assert SecretStore(tmp_path).load() == {
        "anthropic_api_key": "sk-abcd1234",
        "llm_daily_budget_usd": 2.0,
    }
    st.update({"anthropic_api_key": ""})
    assert "anthropic_api_key" not in st.load()


def test_apply_overrides_coerces() -> None:
    s = Settings(_env_file=None)
    applied = apply_overrides(
        s, {"llm_daily_budget_usd": "3", "llm_provider": "openai", "nope": 1, "exchange": "kraken"}
    )
    assert applied == ["llm_daily_budget_usd", "llm_provider"]
    assert s.llm_daily_budget_usd == 3.0 and s.llm_provider == "openai" and s.exchange == "bybit"


def test_settings_api_masks_and_updates(client: TestClient, store: SecretStore) -> None:
    body = client.get("/settings").json()
    keys = {f["key"]: f for f in body["fields"]}
    assert keys["anthropic_api_key"]["value"] is None and keys["anthropic_api_key"]["set"] is False
    assert keys["exchange"]["restart_required"] is True
    assert [g["id"] for g in body["groups"]][:2] == ["capital", "llm"]
    r = client.put(
        "/settings",
        json={"values": {"anthropic_api_key": "sk-test-9999", "llm_daily_budget_usd": 1.5}},
    )
    assert r.status_code == 200
    keys = {f["key"]: f for f in r.json()["fields"]}
    assert (
        keys["anthropic_api_key"]["value"] == "••••9999"
        and keys["anthropic_api_key"]["source"] == "panel"
    )
    assert keys["llm_daily_budget_usd"]["value"] == 1.5
    assert get_settings().anthropic_api_key == "sk-test-9999"
    assert store.load()["anthropic_api_key"] == "sk-test-9999"
    assert client.get("/health").json()["llm_available"] is True
    # suppression -> retour au defaut
    r = client.put("/settings", json={"values": {"anthropic_api_key": ""}})
    assert {f["key"]: f for f in r.json()["fields"]}["anthropic_api_key"]["set"] is False
    assert client.put("/settings", json={"values": {"bogus": 1}}).status_code == 400
    assert client.put("/settings", json={"values": {"exchange": "kraken"}}).status_code == 400


def test_mode_switch_requires_only_toggle_and_phrase(
    client: TestClient, store: SecretStore
) -> None:
    from app.core import notify

    notify.set_notifier(notify.NullNotifier())
    m = client.get("/settings/mode").json()
    assert m["mode"] == "paper" and "live_confirmed_file" not in m
    assert m["confirm_phrase"] == LIVE_CONFIRM_PHRASE
    assert not any(".live-confirmed" in r["label"] for r in m["requirements"])
    r = client.post("/settings/mode", json={"mode": "live", "confirm": "oui"})
    assert r.status_code == 409 and "phrase" in r.json()["detail"]
    r = client.post("/settings/mode", json={"mode": "live", "confirm": LIVE_CONFIRM_PHRASE})
    assert r.status_code == 200 and r.json()["mode"] == "live"
    assert client.get("/health").json()["mode"] == "live"
    assert store.load()["live_trading"] is True
    r = client.post("/settings/mode", json={"mode": "paper"})
    assert r.json()["mode"] == "paper"
    events = client.get("/risk/events").json()
    assert [e["type"] for e in events[:2]] == ["mode_changed", "mode_changed"]
    notify.set_notifier(None)


def test_openai_provider_selection(store: SecretStore) -> None:
    s = Settings(
        _env_file=None, llm_provider="openai", openai_api_key="k", openai_model="gpt-4o-mini"
    )
    llm = LlmClient(s)
    assert llm.available and llm.model == "gpt-4o-mini" and llm.provider == "openai"
    s2 = Settings(_env_file=None, llm_provider="openai", anthropic_api_key="k")
    assert LlmClient(s2).available is False


def test_openai_transport_parses_response(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.agents.base import OpenAITransport

    class Usage:
        prompt_tokens = 10
        completion_tokens = 5

    class Msg:
        content = '{"a": 1}'

    class Choice:
        message = Msg()

    class Resp:
        choices = [Choice()]
        usage = Usage()
        model = "gpt-4o-mini"

    class Completions:
        def create(self, **kw: object) -> Resp:
            assert kw["response_format"] == {"type": "json_object"}
            return Resp()

    class Chat:
        completions = Completions()

    class FakeClient:
        def __init__(self, api_key: str) -> None:
            self.chat = Chat()

    import openai

    monkeypatch.setattr(openai, "OpenAI", FakeClient)
    t = OpenAITransport("k")
    r: RawResponse = t.complete("gpt-4o-mini", "s", "u", 100)
    assert json.loads(r.text) == {"a": 1} and r.input_tokens == 10 and r.model == "gpt-4o-mini"


def test_connectivity_test_endpoint_without_keys(client: TestClient, store: SecretStore) -> None:
    r = client.post("/settings/test/anthropic")
    assert r.status_code == 200 and r.json()["ok"] is False
    assert client.post("/settings/test/discord").json()["ok"] is False
    assert client.post("/settings/test/nope").status_code == 404


def test_discord_settings_validation_and_masking(client: TestClient, store: SecretStore) -> None:
    s = get_settings()
    old = (s.discord_webhook_url, s.notify_categories, s.daily_summary_time)
    try:
        bad = client.put("/settings", json={"values": {"discord_webhook_url": "https://evil.io/x"}})
        assert bad.status_code == 400
        url = "https://discord.com/api/webhooks/123/tok-en_XYZ9"
        ok = client.put(
            "/settings",
            json={
                "values": {
                    "discord_webhook_url": url,
                    "notify_categories": "ordres, alertes",
                    "daily_summary_time": "19:30",
                }
            },
        )
        assert ok.status_code == 200
        fields = {f["key"]: f for f in ok.json()["fields"]}
        assert fields["discord_webhook_url"]["value"] == "••••XYZ9"
        assert "tok-en" not in json.dumps(ok.json())
        # ordre canonique des options, valeurs inconnues refusees
        assert fields["notify_categories"]["value"] == "alertes,ordres"
        assert fields["notify_categories"]["kind"] == "multiselect"
        assert "resume" in fields["notify_categories"]["options"]
        bad_cat = client.put("/settings", json={"values": {"notify_categories": "alertes,spam"}})
        assert bad_cat.status_code == 400
        bad_time = client.put("/settings", json={"values": {"daily_summary_time": "25:00"}})
        assert bad_time.status_code == 400
    finally:
        s.discord_webhook_url, s.notify_categories, s.daily_summary_time = old


def test_telegram_removed_and_stale_keys_dropped_on_save(tmp_path: Path) -> None:
    from app.core.settings_registry import FIELDS

    assert not any(k.startswith("telegram") for k in FIELDS)
    st = SecretStore(tmp_path)
    st.save({"telegram_bot_token": "old", "live_trading": False, "llm_model": "x"})
    st.update({"llm_daily_budget_usd": 1.0})
    assert st.load() == {"live_trading": False, "llm_model": "x", "llm_daily_budget_usd": 1.0}
