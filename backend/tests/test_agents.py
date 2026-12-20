# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.base import LlmClient, LlmUnavailableError, RawResponse, extract_json, spent_today
from app.agents.explication import explain_pending, explain_position
from app.agents.postmortem import iso_week, run_postmortem, week_bounds
from app.agents.veille import run_veille
from app.core import notify
from app.core.config import Settings
from app.models import LlmCall, News, PnlDaily, Position, RiskEvent

S = Settings(_env_file=None, llm_daily_budget_usd=1.0)


class Out(BaseModel):
    a: int


class Transport:
    def __init__(self, text: str) -> None:
        self.text = text
        self.calls = 0

    def complete(self, model: str, system: str, user: str, max_tokens: int) -> RawResponse:
        self.calls += 1
        return RawResponse(text=self.text, input_tokens=100_000, output_tokens=10_000, model=model)


def test_extract_json_variants() -> None:
    assert extract_json('{"a": 1}') == {"a": 1}
    assert extract_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json('voici : {"a": 1} fin') == {"a": 1}


def test_call_json_logs_and_enforces_budget(session: Session) -> None:
    llm = LlmClient(S, transport=Transport('{"a": 3}'))
    assert llm.call_json(session, "t", "sys", "user", Out).a == 3
    call = session.execute(select(LlmCall)).scalar_one()
    assert call.ok and call.input_tokens == 100_000 and call.cost_usd > 0.4
    # 2e appel : budget 1 USD depasse apres cout 0.45 x 3 -> le 3e leve
    llm.call_json(session, "t", "sys", "user", Out)
    llm.call_json(session, "t", "sys", "user", Out)
    assert spent_today(session) >= 1.0
    try:
        llm.call_json(session, "t", "sys", "user", Out)
        raise AssertionError("budget non applique")
    except LlmUnavailableError:
        pass


def test_no_key_raises_unavailable(session: Session) -> None:
    llm = LlmClient(Settings(_env_file=None, anthropic_api_key=""))
    assert llm.available is False
    try:
        llm.call_json(session, "t", "s", "u", Out)
        raise AssertionError("cle absente non detectee")
    except LlmUnavailableError:
        pass


def _position(session: Session, closed: bool = False) -> Position:
    p = Position(
        engine="core_paper",
        strategy="funding_arb",
        pair="BTC/USDT:USDT",
        qty=0.01,
        entry_price=100.0,
        notional_usd=1.0,
        opened_at=datetime.now(UTC),
        inputs_json=json.dumps(
            {
                "rule": "funding_arb_entry",
                "metrics": {
                    "net_annualized": 0.21,
                    "gross_annualized": 0.26,
                    "fee_drag": 0.05,
                    "entry_threshold": 0.10,
                },
                "notional_per_leg": 900.0,
                "spot_price": 100.0,
                "perp_price": 100.1,
            }
        ),
    )
    if closed:
        p.status = "closed"
        p.closed_at = datetime.now(UTC)
        p.exit_reason = "funding_low"
        p.pnl_net = 3.5
        p.funding = 5.0
        p.fees = 1.5
        p.state_json = json.dumps({"exit_metrics": {"net_annualized_exit": -0.01}})
    session.add(p)
    session.flush()
    return p


def test_explication_template_without_llm(session: Session) -> None:
    p = _position(session)
    text = explain_position(session, p, "open", LlmClient(Settings(_env_file=None)))
    assert "21.0 %" in text and "BTC/USDT:USDT" in text and p.explanation_text == text
    assert session.execute(select(LlmCall)).scalar_one_or_none() is None
    c = _position(session, closed=True)
    text = explain_position(session, c, "close", LlmClient(Settings(_env_file=None)))
    assert "sous le seuil de sortie" in text and "3.50" in text
    assert c.exit_explanation_text == text


def test_explication_with_llm_uses_only_inputs(session: Session) -> None:
    t = Transport(json.dumps({"text": "Narration LLM.", "inputs_used": ["metrics.net_annualized"]}))
    p = _position(session)
    text = explain_position(session, p, "open", LlmClient(S, transport=t))
    assert text == "Narration LLM." and t.calls == 1
    call = session.execute(select(LlmCall)).scalar_one()
    assert call.agent == "explication"
    report = explain_pending(session, LlmClient(S, transport=t))
    assert report == {"opened": 0, "closed": 0}


def test_veille_exports_sentiment_csv(
    session: Session, tmp_path: Path, monkeypatch: object
) -> None:
    import pytest

    assert isinstance(monkeypatch, pytest.MonkeyPatch)
    notify.set_notifier(notify.NullNotifier())
    settings = Settings(
        _env_file=None, freqtrade_user_data=str(tmp_path.relative_to(tmp_path.anchor))
    )
    monkeypatch.setattr("app.agents.veille.REPO_ROOT", Path(tmp_path.anchor))
    monkeypatch.setattr(
        "app.agents.veille.get_settings",
        lambda: Settings(_env_file=None, db_path=str(tmp_path / "x.db")),
    )
    session.add(
        News(
            source="bybit",
            url="u1",
            title="Bybit changes funding interval for BTCUSDT",
            published_at=datetime.now(UTC),
            hash="h1",
        )
    )
    session.flush()
    t = Transport(
        json.dumps(
            {
                "summary": "RAS",
                "sentiments": [{"pair": "BTC/USDT", "score": 0.4, "rationale": "x"}],
                "ops_alerts": [
                    {
                        "exchange": "bybit",
                        "title": "funding interval",
                        "severity": "warning",
                        "why": "regle",
                    }
                ],
            }
        )
    )
    now = datetime(2026, 9, 13, 8, tzinfo=UTC)
    report = run_veille(
        session, LlmClient(S, transport=t), settings, pairs=["BTC/USDT", "ETH/USDT"], now=now
    )
    assert report["sentiments"] == 2 and report["alerts"] == 1
    csv_file = tmp_path / "data" / "sentiment.csv"
    rows = csv_file.read_text().strip().splitlines()
    assert (
        rows[0] == "date,pair,score"
        and "2026-09-13,BTC/USDT,0.400" in rows
        and "2026-09-13,ETH/USDT,0.000" in rows
    )
    ev = session.execute(select(RiskEvent)).scalar_one()
    assert ev.type == "exchange_rule_change" and ev.severity == "warning"
    # relance le meme jour : remplace, pas de doublon
    run_veille(session, LlmClient(S, transport=t), settings, pairs=["BTC/USDT"], now=now)
    assert len(csv_file.read_text().strip().splitlines()) == 2
    notify.set_notifier(None)


def test_veille_without_llm_is_neutral(
    session: Session, tmp_path: Path, monkeypatch: object
) -> None:
    import pytest

    assert isinstance(monkeypatch, pytest.MonkeyPatch)
    settings = Settings(
        _env_file=None, freqtrade_user_data=str(tmp_path.relative_to(tmp_path.anchor))
    )
    monkeypatch.setattr("app.agents.veille.REPO_ROOT", Path(tmp_path.anchor))
    monkeypatch.setattr(
        "app.agents.veille.get_settings",
        lambda: Settings(_env_file=None, db_path=str(tmp_path / "x.db")),
    )
    report = run_veille(session, LlmClient(Settings(_env_file=None)), settings, pairs=["BTC/USDT"])
    assert report["sentiments"] == 1 and "pas d'analyse LLM" in report["summary"]


def test_postmortem_week_and_template(session: Session) -> None:
    now = datetime(2026, 9, 16, 10, tzinfo=UTC)  # mercredi
    start, end = week_bounds(now)
    assert start == datetime(2026, 9, 7, tzinfo=UTC) and end == datetime(2026, 9, 14, tzinfo=UTC)
    assert iso_week(start) == "2026-W37"
    p = _position(session, closed=True)
    p.opened_at = start + timedelta(days=1)
    p.closed_at = start + timedelta(days=3)
    session.add(PnlDaily(date="2026-09-10", engine="core_paper", pnl_net=3.5, equity=9003.5))
    session.flush()
    pm = run_postmortem(session, LlmClient(Settings(_env_file=None)), now=now)
    assert pm.week == "2026-W37" and "# Post-mortem 2026-W37" in pm.report_md
    assert "+3.50 USD" in pm.report_md and "core_paper : 3.50 USD" in pm.report_md
    assert json.loads(pm.hypotheses_json) == [] and pm.applied is False
    # idempotent sans force
    assert run_postmortem(session, LlmClient(Settings(_env_file=None)), now=now).id == pm.id


def test_postmortem_with_llm_and_api(session: Session, client: TestClient) -> None:
    t = Transport(
        json.dumps(
            {
                "report_md": "## Resume\nSemaine calme.",
                "hypotheses": [
                    {
                        "parameter": "entry_threshold",
                        "engine": "core",
                        "current_value": "0.10",
                        "proposed_value": "0.08",
                        "justification": "peu d'entrees",
                        "backtest_required": True,
                    }
                ],
            }
        )
    )
    from app.agents import base

    base.set_llm(LlmClient(S, transport=t))
    try:
        pm = run_postmortem(session, now=datetime(2026, 9, 16, tzinfo=UTC))
        assert json.loads(pm.hypotheses_json)[0]["parameter"] == "entry_threshold"
        session.commit()
        rows = client.get("/postmortems").json()
        assert (
            rows[0]["week"] == "2026-W37" and rows[0]["hypotheses"][0]["proposed_value"] == "0.08"
        )
        assert client.get(f"/postmortems/{rows[0]['id']}").json()["applied"] is False
        r = client.post("/postmortems/run")
        assert r.status_code == 200 and r.json()["report_md"].startswith("## Resume")
    finally:
        base.set_llm(None)
