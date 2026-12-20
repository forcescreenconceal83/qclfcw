# Revolut X advisor

The Revolut X page works on a **real Revolut X spot account**. It reads balances, executed orders and market data, shows gain and loss statistics, and turns the platform's rules into plain recommendations such as "Sell 120 $ of SOL" or "Buy 250 $ of BTC", each with its reasons and estimated cost.

This page is outside the platform's paper / live mode: the account is real by nature. That is an exception to the "paper by default" rule decided by the owner. Real orders go out only through the controls of [ADR-021](../decisions.md): a switch on the Configuration page, per-order and daily caps, and an explicit human confirmation of each order. Nothing is sent automatically from this page.

> **Backtest verdict: defensive.** The advisor's rules lost 19.1 % over the test period, about as much as holding BTC, but much less than an altcoin basket. They have **no demonstrated positive expectancy**. Use them as a guardrail, not as a promise of gains. The page shows this verdict above the recommendations.

## Authentication: Ed25519 keys

Revolut X signs API requests with an Ed25519 key pair: you keep the private key, Revolut X gets the public key.

```
openssl genpkey -algorithm ed25519 -out revolutx-private.pem
openssl pkey -in revolutx-private.pem -pubout -out revolutx-public.pem
```

1. In Revolut X (web), Profile > API Keys > Add: paste the public key. Revolut X returns a 64-character API key.
2. Whitelist the server IP if offered.
3. On the Configuration page, Revolut X group: paste the API key and the full private PEM. Both are encrypted in `data/secrets.json.enc` ([ADR-013](../decisions.md)), never stored in the database or in git. Use **Test** (reads balances).
4. Delete the `.pem` from your workstation if it is not the server.

Each request carries `X-Revx-API-Key`, `X-Revx-Timestamp` and `X-Revx-Signature`, the Ed25519 signature of `timestamp + METHOD + path + query + body` (`backend/app/revolutx/client.py`, using `cryptography`). The Revolut X API exposes no withdrawal route. The key needs trading rights only if you want to use the Execute button.

The client's write surface is deliberately small:

| Route | Caller |
|---|---|
| `POST /orders` (`place_order`) | `revolutx/execution.py` (human click), AutoCryptoBot live engine, AI Arena stage 3 |
| `DELETE /orders/{id}` (`cancel_order`) | AutoCryptoBot and AI Arena stage 3, to cancel stale limit orders ([ADR-030](../decisions.md)) |

Everything else is read only: balances, pair and currency configuration, tickers, daily candles, historical orders, transactions.

## Advisor rules

Pure functions in `backend/app/strategies/spot_advisor.py`, on closed daily Revolut X candles, parameters versioned in `strategy_params` (engine `revolutx`). No LLM is involved in computing a recommendation ([ADR-018](../decisions.md)). A computation runs every 30 minutes (`revolutx` job) and on the Refresh button.

Trend score per asset = mean of three signals transposed to daily candles from the Freqtrade lab strategies: EMA 20/50 cross, Donchian 55/20 channel state, EMA 100 regime filter (plus a weighted sentiment term).

| Rule | Trigger |
|---|---|
| Hard stop | loss of 40 % or more on average cost |
| Stop loss | loss of 25 % or more and a negative trend score |
| Trend exit | score of -0.6 or less |
| Defensive reduction | score between -0.6 and -0.3: weight capped at 25 % of max weight |
| Concentration | above the cap plus a 3 % band: 35 % for the 20 backtested majors, 10 % for other assets |
| Uptrend | score of +0.3 or more: target half of max weight; +0.9 or more: max weight (35 %) |
| Satellite candidate | token approved by a human on the Candidates page and listed on Revolut X: 2 % |

No buy is proposed if Revolut X 24 h volume is below 100,000 USD, if the kill switch is active, if Bybit 7-day annualized funding is above 30 % (crowded longs), or if news sentiment is at or below -0.4. 10 % of the wallet stays in cash, the rebalance band is 3 %, the minimum recommendation is 10 USD. Taker fee (0.09 %) and half-spread are included in each recommendation. Rules are idempotent: applying the recommendations and recomputing yields nothing new.

Optional signals tested in [ADR-020](../decisions.md) (cross-sectional momentum, RSI veto, BTC regime, volatility targeting, Fear and Greed veto) were all rejected and are disabled by default.

### News and LLM

- News from 7 public RSS feeds is collected hourly and matched to assets by ticker or name.
- An LLM scores sentiment per asset at most every 6 hours, logged in `llm_calls`. In the default `risk_only` mode, negative sentiment lowers the score and blocks buys at -0.4; positive sentiment is shown but never increases exposure ([ADR-022](../decisions.md)).
- The "Expliquer" button asks an LLM for a readable analysis of a recommendation. It never changes the amount or the rule.

### Speculative opportunities

A separate section proposes up to 3 lesser-known assets listed on Revolut X (outside the 20 majors and the top 50 market caps), after hard filters (volume, market cap 50 M to 5 B USD, 100 days of history, uptrend, no large unlock, no very negative sentiment) and a potential score where the quantitative part must reach 50/100 on its own and the AI part at least 60 ([ADR-023](../decisions.md)). 2 % of the wallet each, 6 % pocket. A human can also buy a candidate that passes all hard filters but scored too low, with a reinforced confirmation ([ADR-026](../decisions.md)). **Not backtested, no demonstrated expectancy.**

## Executing a recommendation (ADR-021)

```mermaid
sequenceDiagram
    actor H as Human
    participant UI as Revolut X page
    participant API as /revolutx/execute
    participant P as plan_order (pure)
    participant RX as Revolut X
    H->>UI: Execute (choose 1-100 %)
    UI->>API: preview
    API->>P: recompute from stored recommendation
    P-->>UI: plan + list of blockers
    H->>UI: confirm displayed amount
    UI->>API: execute(amount)
    API->>P: recompute everything again
    alt any blocker or amount differs
        API-->>UI: refused, with reasons
    else all checks pass
        API->>RX: POST /orders (deterministic client_order_id)
        API->>API: journal, risk event, Discord, recompute
    end
```

`plan_order` in `backend/app/revolutx/execution.py` is pure and lists every blocker. All of these must hold:

| # | Check |
|---|---|
| 1 | Switch `revolutx_execution_enabled` on in Configuration (off by default) |
| 2 | Recommendation present in the latest computation, computed at most 15 minutes ago |
| 3 | Price moved at most 2 % since the computation |
| 4 | Amount at most `revolutx_max_order_usd` (default 500 USD) and today's total at most `revolutx_daily_max_usd` (default 2,000 USD) |
| 5 | Buy: kill switch off and enough cash in the pair's quote currency. Sell: quantity available (capped at the balance) |
| 6 | Size rounded down to the pair's step and above the pair's minimum |
| 7 | Explicit confirmation of the displayed amount; the server recomputes and refuses if it differs |

The platform's live switch is **not** a condition: the owner removed it, because Revolut X is always real. The human can execute a fraction (1 to 100 %) of a recommendation; all checks apply to that fraction. Orders are market (0.09 %) or post-only limit at best price (0 %, may not fill). The `client_order_id` is a UUID v5 of the computation, side and asset, so the same advice can only be sent once. Each order is logged in `revolutx_executions` and `orders` (engine `revolutx`, with the recommendation's inputs), emits a risk event and a Discord notification, and triggers a recomputation.

The Execute path is only ever called by a route triggered by a human click, never by a job or an agent. Tests use a fake client: no test order is ever placed on the real account.

## Trading-only profit curve (ADR-019)

The page separates what trading earned from money moved in or out of the account.

- **Trading profit curve** (`daily_trading_profit`, pure, in `backend/app/revolutx/pnl.py`): a ledger that only holds quantities bought by Revolut X orders. Daily profit = ledger value at today's close - yesterday's value + today's trading flows (sales received - purchases paid, fees included). Fiat transfers, staking rewards, purchases made in the Revolut app, and the part of a sale on units with no known purchase are excluded. Tested property: the cumulative curve equals realized plus unrealized PnL at average cost.
- **Real money**: completed fiat `receive` minus `send` transactions, converted to USD at the rate of the transfer day.
- **Tile**: real money | current spot value | profit = value - real money, broken down into trading (the curve), staking, and other (EUR/USD exchange, in-app operations, received crypto) so the numbers reconcile.

Realized PnL uses weighted average cost per asset and real fees from each order. Holdings that arrived outside the order history (deposits, transfers from the Revolut app) have no cost basis, so no unrealized PnL and no stop.

Storage: `revolutx_orders`, `revolutx_transactions`, `revolutx_candles` and `revolutx_snapshots` (wallet, recommendations, signals and inputs at each computation; full payload kept 14 days).

## Backtest (ADR-018)

```
make backtest-revolutx
```

Replays the advisor rules on 2 years of Bybit spot daily candles, 20 assets, fees 0.09 % plus slippage 0.05 %, default parameters (not optimized). Run of 2026-09-13, 628 days from 2024-12-23 to 2026-09-12, 10,000 USD:

| | Return | Max drawdown |
|---|---|---|
| Advisor rules | **-19.1 %** (Sharpe -0.02) | -46 % |
| Equal-weight basket, hold | -60.6 % | -74 % |
| BTC hold | -18.6 % | -53 % |

192 orders, 20 winning sales for 62 losing ones, 226 USD of fees and slippage. Both halves beat the basket. The funding veto never fired. Verdict: **defensive**. The rules cut losses against altcoins in a bear market but do not beat BTC hold. No parameter changes without walk-forward.

## Pockets of the bots

When AutoCryptoBot or AI Arena stage 3 run live on the same account, their quantities and cash are removed from the wallet the advisor analyzes, so the advisor never recommends selling a bot's positions. See [autocryptobot.md](autocryptobot.md).


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
