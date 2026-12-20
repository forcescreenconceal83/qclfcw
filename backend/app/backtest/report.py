# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Rendu HTML autonome d'un run de backtest (Jinja2 + SVG inline, sans dependance graphique)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.backtest.funding_arb import BacktestResult

TEMPLATES = Path(__file__).parent / "templates"


def _fmt_ts(ms: int | None) -> str | None:
    if ms is None:
        return None
    return datetime.fromtimestamp(ms / 1000, tz=UTC).strftime("%Y-%m-%d %H:%M")


def line_chart_svg(
    series: list[tuple[str, list[float]]], width: int = 1000, height: int = 320
) -> str:
    """Graphe en lignes SVG, toutes les series partagent l'axe x (index)."""
    all_vals = [v for _, s in series for v in s]
    if not all_vals:
        return "<svg></svg>"
    lo, hi = min(all_vals), max(all_vals)
    if hi == lo:
        hi = lo + 1
    pad = 40
    n = max(len(s) for _, s in series)

    def x(i: int) -> float:
        return pad + (width - 2 * pad) * (i / max(1, n - 1))

    def y(v: float) -> float:
        return height - pad - (height - 2 * pad) * ((v - lo) / (hi - lo))

    paths = []
    for color, s in series:
        pts = " ".join(f"{x(i):.1f},{y(v):.1f}" for i, v in enumerate(s))
        paths.append(f'<polyline fill="none" stroke="{color}" stroke-width="1.5" points="{pts}"/>')
    ticks = []
    for k in range(5):
        v = lo + (hi - lo) * k / 4
        yy = y(v)
        ticks.append(
            f'<line x1="{pad}" y1="{yy:.1f}" x2="{width - pad}" y2="{yy:.1f}" stroke="#e5e7eb"/>'
            f'<text x="{pad - 6}" y="{yy + 4:.1f}" font-size="11" text-anchor="end" '
            f'fill="#627d98">{v:,.0f}</text>'
        )
    return (
        f'<svg viewBox="0 0 {width} {height}" width="100%" '
        f'xmlns="http://www.w3.org/2000/svg">{"".join(ticks)}{"".join(paths)}</svg>'
    )


def per_pair_table(result: BacktestResult) -> list[dict[str, Any]]:
    agg: dict[str, dict[str, float]] = {}
    for t in result.trades:
        a = agg.setdefault(
            t.pair, {"trades": 0, "funding": 0.0, "fees": 0.0, "basis": 0.0, "days": 0.0}
        )
        a["trades"] += 1
        a["funding"] += t.funding
        a["fees"] += t.fees
        a["basis"] += t.basis_pnl
        a["days"] += t.hold_days
    rows: list[dict[str, Any]] = []
    for pair, a in agg.items():
        rows.append(
            {
                "pair": pair,
                "trades": int(a["trades"]),
                "funding": a["funding"],
                "fees": a["fees"],
                "basis": a["basis"],
                "pnl": a["funding"] + a["basis"] - a["fees"],
                "avg_days": a["days"] / a["trades"] if a["trades"] else 0.0,
            }
        )
    rows.sort(key=lambda r: r["pnl"], reverse=True)
    return rows


def render_report(
    result: BacktestResult,
    grid: list[dict[str, Any]],
    run_id: str,
    exchange: str,
    n_pairs: int,
    out_dir: Path,
) -> Path:
    env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape(["html"]))
    tpl = env.get_template("funding_arb_report.html")
    trades = [
        {
            "pair": t.pair,
            "opened": _fmt_ts(t.opened_ts),
            "closed": _fmt_ts(t.closed_ts),
            "hold_days": t.hold_days,
            "notional": t.notional,
            "funding": t.funding,
            "fees": t.fees,
            "basis_pnl": t.basis_pnl,
            "pnl_net": t.pnl_net,
            "exit_reason": t.exit_reason,
            "entry_net": t.entry_metrics.get("net_annualized", 0.0),
        }
        for t in sorted(result.trades, key=lambda t: t.opened_ts)
    ]
    html = tpl.render(
        run_id=run_id,
        exchange=exchange,
        n_pairs=n_pairs,
        start=_fmt_ts(result.equity_ts[0]) if result.equity_ts else "-",
        end=_fmt_ts(result.equity_ts[-1]) if result.equity_ts else "-",
        summary=result.summary(),
        params=result.params,
        equity_svg=line_chart_svg([("#9aa5b1", result.btc_hold), ("#2563eb", result.equity)]),
        grid=grid,
        per_pair=per_pair_table(result),
        trades=trades,
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "report.html"
    path.write_text(html, encoding="utf-8")
    return path
