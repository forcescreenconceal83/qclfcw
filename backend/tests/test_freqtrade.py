# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
from __future__ import annotations

import json
import zipfile
from pathlib import Path

import httpx
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.backtest.freqtrade_results import latest_result_file, list_results, parse_result_file
from app.engines.freqtrade import FreqtradeEngine
from app.models import BacktestRun

SAMPLE = {
    "strategy": {
        "TrendEmaCross": {
            "backtest_start": "2025-01-01 00:00:00",
            "backtest_end": "2025-04-01 00:00:00",
            "total_trades": 12,
            "profit_total": 0.05,
            "profit_total_abs": 50.0,
            "sharpe": 1.4,
            "sortino": 2.0,
            "max_drawdown_account": 0.08,
            "winrate": 0.5,
            "market_change": 0.02,
            "profit_factor": 1.3,
        }
    }
}


def test_parse_json_and_zip(tmp_path: Path) -> None:
    j = tmp_path / "backtest-result-2025-04-01_00-00-00.json"
    j.write_text(json.dumps(SAMPLE))
    res = parse_result_file(j)
    assert res[0].strategy == "TrendEmaCross" and res[0].sharpe == 1.4
    assert res[0].max_drawdown == 0.08 and res[0].raw["profit_factor"] == 1.3
    z = tmp_path / "backtest-result-2025-05-01_00-00-00.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("backtest-result-2025-05-01_00-00-00.json", json.dumps(SAMPLE))
        zf.writestr("backtest-result-2025-05-01_00-00-00.meta.json", "{}")
    assert parse_result_file(z)[0].trades == 12
    (tmp_path / ".last_result.json").write_text(json.dumps({"latest_backtest": z.name}))
    assert latest_result_file(tmp_path) == z
    assert len(list_results(tmp_path)) == 2


def _client(handler: object) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))  # type: ignore[arg-type]


def test_freqtrade_engine_reads_dry_run() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        path = req.url.path
        if path.endswith("/show_config"):
            return httpx.Response(200, json={"dry_run": True, "state": "running", "strategy": "X"})
        if path.endswith("/status"):
            return httpx.Response(
                200,
                json=[
                    {
                        "trade_id": 1,
                        "pair": "BTC/USDT",
                        "amount": 0.01,
                        "open_rate": 100.0,
                        "current_rate": 110.0,
                        "stake_amount": 1.0,
                        "profit_abs": 0.1,
                        "open_timestamp": 1_700_000_000_000,
                        "strategy": "X",
                    }
                ],
            )
        if path.endswith("/profit"):
            return httpx.Response(200, json={"profit_closed_coin": 5.0, "profit_all_coin": 5.1})
        if path.endswith("/balance"):
            return httpx.Response(200, json={"total_bot": 1005.1, "starting_capital": 1000.0})
        return httpx.Response(404)

    eng = FreqtradeEngine("http://ft", "u", "p", client=_client(handler))
    st = eng.status()
    assert st.status == "running" and st.mode == "paper"
    pos = eng.positions()
    assert pos[0].external_id == "1" and pos[0].inputs["source"] == "freqtrade"
    pnl = eng.pnl()
    assert pnl.realized == 5.0 and abs(pnl.unrealized - 0.1) < 1e-9
    assert pnl.equity_usd == 1005.1 and pnl.equity_reliable is True


def test_freqtrade_equity_unreliable_when_prices_are_missing() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        path = req.url.path
        if path.endswith("/status"):
            return httpx.Response(200, json=[])
        if path.endswith("/profit"):
            return httpx.Response(200, json={"profit_closed_coin": 0.0, "profit_all_coin": 0.0})
        if path.endswith("/balance"):
            return httpx.Response(
                200,
                json={
                    "total_bot": 190.0,
                    "starting_capital": 990.0,
                    "stake": "USDT",
                    "currencies": [
                        {"currency": "USDT", "bot_owned": 190.0, "est_stake_bot": 190.0},
                        {"currency": "ETH", "bot_owned": 0.08, "est_stake_bot": 0.0},
                    ],
                },
            )
        return httpx.Response(404)

    eng = FreqtradeEngine("http://ft", "u", "p", client=_client(handler))
    assert eng.pnl().equity_reliable is False

    def down(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    eng = FreqtradeEngine("http://ft", "u", "p", client=_client(down))
    assert eng.pnl().equity_reliable is False


def test_freqtrade_engine_flags_non_dry_run_and_offline() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"dry_run": False, "state": "running"})

    eng = FreqtradeEngine("http://ft", "u", "p", client=_client(handler))
    assert eng.status().status == "error"

    def down(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    eng = FreqtradeEngine("http://ft", "u", "p", client=_client(down))
    assert eng.status().status == "offline" and eng.positions() == []


def test_backtests_api(client: TestClient, session: Session, tmp_path: Path) -> None:
    report = tmp_path / "report.html"
    report.write_text("<html>ok</html>")
    session.add(
        BacktestRun(
            run_id="r1",
            engine="funding_arb",
            strategy="funding_arb",
            params_json='{"a": 1}',
            metrics_json='{"sharpe": 2.0}',
            report_path=str(report),
        )
    )
    session.add(BacktestRun(run_id="r2", engine="freqtrade", strategy="TrendEmaCross"))
    session.commit()
    rows = client.get("/backtests").json()
    assert {r["run_id"] for r in rows} == {"r1", "r2"}
    assert client.get("/backtests", params={"engine": "freqtrade"}).json()[0]["run_id"] == "r2"
    one = client.get("/backtests/r1").json()
    assert one["metrics"]["sharpe"] == 2.0 and one["report_url"] == "/backtests/r1/report"
    assert client.get("/backtests/r1/report").text == "<html>ok</html>"
    assert client.get("/backtests/r2/report").status_code == 404
    assert client.get("/backtests/nope").status_code == 404
