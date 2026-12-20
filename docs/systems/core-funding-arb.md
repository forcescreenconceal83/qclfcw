# Core: funding-rate arbitrage

The core was meant to carry 90 % of the capital. It collects the funding rate of perpetual futures while staying market neutral. In the 2024-2026 funding regime it earns about 1 % a year, so it is **not used with real money** ([ADR-008](../decisions.md)). A paper run continues so that paper and backtest can be compared.

## The idea

On a perpetual future, longs pay shorts when the funding rate is positive. Holding **long spot and short perp** for the same quantity collects that funding with no exposure to price (delta neutral). Returns come from funding. Costs are the fees on four legs (two in, two out), slippage, and basis moves between spot and perp.

## Rules

Pure functions in `backend/app/strategies/funding_arb.py`, no I/O. `evaluate()` applies exits first, then entries on the freed slots.

| Rule | Definition |
|---|---|
| Net funding | Gross annualized funding minus the round-trip cost amortized over `min_hold_days` (30 days) |
| Entry | 7-day mean net annualized funding above the entry threshold, **and** the 3-day exit window is not already below the exit threshold (anti-churn) |
| Ranking | Eligible pairs sorted by net funding, best first |
| Sizing | 20 % of core capital per pair (spot plus short margin at 1x leverage), 5 pairs at most |
| Exit | 3-day mean net annualized funding below the exit threshold, or short liquidation distance below 25 % |
| Leverage | 1x on the short (margin equals notional) |

Thresholds:

| Set | Entry | Exit | Orders | Where |
|---|---|---|---|---|
| Spec defaults (`FundingArbParams`) | 15 % | 5 % | Taker | `strategies/funding_arb.py` |
| Active paper run (version 1) | 10 % | 0 % | Limit (maker) | `PAPER_CORE_PARAMS` in `engines/registry.py`, stored in `strategy_params` (engine `core`) |

Fees and slippage are part of every rule and every PnL: taker 0.055 % or maker 0.02 % per leg, plus 0.05 % slippage per leg.

## Universe

Top 20 linear USDT perpetuals on Bybit by 24 h volume, stablecoins excluded, with an active spot market and at least two years of history. The list is frozen in `data/pairs.json` by the backfill ([ADR-006](../decisions.md)). The backtest, the paper engine and the Hummingbot controller all use the same list.

## Backtest engine

`backend/app/backtest/funding_arb.py` is an event-driven simulator. The clock is the funding timestamps (every 8 h or 4 h depending on the pair). At each event it accrues funding on open positions, marks to market, then applies the same pure rules. Fees and slippage are charged on every leg at entry and exit.

```
make backfill    # 2 years of funding rates and 1 h spot + perp candles from Bybit (idempotent)
make backtest    # backend/scripts/backtest_funding_arb.py
```

Options: `--capital 10000 --days 730 --entry 0.15 --exit 0.05 --no-grid`. Output: `data/backtests/<run_id>/report.html` (self-contained HTML with inline SVG charts, [ADR-004](../decisions.md)), `summary.json`, and a row in `backtest_runs` shown on the Backtests page. By default the script also runs a sensitivity grid over entry and exit thresholds.

Since [ADR-037](../decisions.md), funding rates are also collected every hour (`funding_sync` job at minute 7) into the `funding_rates` table.

## The verdict (ADR-008)

Backtest from 2024-09-13 to 2026-09-13, 20 Bybit pairs, 49,254 funding points, 10,000 USD capital, taker fee 0.055 % plus 0.05 % slippage per leg.

| Metric | Spec thresholds (15 % / 5 %) | Best grid point (10 % / 0 %, maker) |
|---|---|---|
| Net annualized return | 0.77 % | 0.89 % |
| Sharpe | 3.1 | 3.5 |
| Max drawdown | 0.07 % | |
| Time invested | 7 % | 11 % |
| Rotations | 8 | |
| Funding earned vs fees | 179 USD vs 18 USD | |

Over the last 12 months of the window there was **no entry at all**, while BTC buy-and-hold lost 34 %. No threshold pair in the grid exceeds 1 % a year. The limiting factor is the funding regime: only 5 % of pair-days had a 7-day mean above 15 % annualized, and 14 % above 10 %.

**Decision: no-go for real capital on the core in the current regime.** The strategy has a positive expectancy net of fees and an almost flat drawdown, but about 1 % a year on total capital does not justify going live. The paper run continues with entry 10 %, exit 0 %, 7-day lookback, 3-day exit window, limit orders.

Conditions to revisit before any go:

1. Widen the universe beyond the 20 majors (Bybit lists 700+ perps; recent altcoins carry the high funding, with delisting and liquidity risk).
2. The funding regime comes back (30-day mean above 10 % on at least 5 pairs).
3. Compare with OKX once a long history is available.

There is a second blocker: Bybit global refuses accounts from France and Bybit EU has no perpetuals. The live candidate for a French resident is Kraken spot plus Kraken Futures, which needs real development work (two ccxt clients, hourly funding annualization, a USD universe, a home-made perp executor) ([ADR-017](../decisions.md)).

## Paper engine (`core_paper`)

Hummingbot has no native paper trading for perpetual connectors, and the strategy needs a perp short. So paper trading runs inside the control plane ([ADR-007](../decisions.md)):

- `backend/app/engines/core_paper.py` applies the same pure rules to public Bybit funding rates and prices (via ccxt), every 5 minutes (`core_paper_tick` job).
- Fills are simulated by `engines/paper_broker.py` with fees and slippage, and journaled in `orders`.
- Each position is stored in `positions` with its `inputs_json` (net and gross funding, fee drag, spot and perp prices, notional per leg). The explanation agent writes a narrative from those inputs only.
- `core_paper` stays in paper even when the platform switch is set to live: it is the reference ([ADR-015](../decisions.md)).

```mermaid
sequenceDiagram
    participant S as Scheduler (5 min)
    participant E as core_paper
    participant B as Bybit public API
    participant R as funding_arb rules
    participant DB as SQLite
    S->>E: tick()
    E->>B: funding history + spot/perp prices
    E->>E: accrue funding on open positions
    E->>R: evaluate(snapshots, portfolio, params)
    R-->>E: exit and entry signals
    E->>E: check kill switch (entries only)
    E->>DB: simulated fills, positions with inputs_json, orders
```

## Hummingbot (live path)

The live core is planned on Hummingbot, through the `hummingbot-api` container (REST, exposed on port 8001) with an EMQX broker and Postgres. The adapter `backend/app/engines/hummingbot.py` reads bot status, positions and portfolio, can start and stop the bot, and returns `offline` instead of failing when the container is down.

The v2 controller config is `infra/hummingbot/conf/controllers/funding_arb_paper.yml` (`funding_rate_arbitrage`, connectors `bybit` and `bybit_perpetual`, the 20 tokens, 1x leverage, 1,800 USD per position, 5 positions max, entry at 10 % annualized, exit at 0 %). Deployment uses `infra/hummingbot/deploy.json`, see `infra/hummingbot/README.md`. Exchange keys are added inside hummingbot-api (`/accounts/add-credentials`), never in this repository.

Before any live use, the hummingbot-api routes must be checked against the deployed container version (ADR-007), and the going-live checklist must be met (8 weeks of paper, core Sharpe above 1, clean reconciliation, no unhandled execution error, kill switch tested, written decision). See [Risk and safety](../risk-and-safety.md).

## Risk hooks specific to the core

| Limit | Action | Source |
|---|---|---|
| Short liquidation distance below 25 % | Rule exit | `strategies/funding_arb.py` |
| Short liquidation distance below 20 % | Risk monitor reduces both legs by 50 % | `risk/limits.py`, `risk/monitor.py` |
| Global daily drawdown 5 % | Kill switch, no new entry | `risk/limits.py` |
| Unexplained reconciliation gap above `reconcile_tolerance` (1 % by default) | Stop the engine | `reconcile/job.py` (live only; paper engines are skipped) |


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
