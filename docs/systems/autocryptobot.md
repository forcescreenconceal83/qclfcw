# AutoCryptoBot

AutoCryptoBot is an autonomous bot that buys and sells on the real Revolut X account with a small, isolated budget. Once a human turns on its switch, it places **real orders without per-order confirmation**. This is the second exception to the "paper by default" rule, decided by the owner ([ADR-028](../decisions.md), [ADR-030](../decisions.md)).

> **Read this first.** The bot's backtest shows **no measured edge**: -44.8 % to -50.2 % over 628 days, worse than holding BTC (-21.7 %). The owner chose to display this verdict without letting it block activation. The maximum loss is the budget entrusted to the bot, capped at 200 EUR in code.

## Activation

```mermaid
stateDiagram-v2
    [*] --> Off
    Off --> Shadow: start shadow run, no orders
    Off --> Live: switch on, budget max 200 EUR, confirm
    Shadow --> Live: switch on, shadow run replaced
    Live --> Paused: breaker fires
    Paused --> Live: owner resumes
    Live --> Off: switch off, orders cancelled
    Paused --> Off: switch off
    Live --> Off: sell everything and stop
```

The switch lives on the Configuration page, "Modes live" card. `POST /autobot/live` checks:

| Condition | Where |
|---|---|
| Revolut X configured (API key and private key) | `api/autobot.py` |
| Budget strictly positive and **at most 200 EUR** | `validate_budget` in `risk/autobot_limits.py` (`AUTOBOT_MAX_BUDGET_EUR`, hard-coded: no API, parameter or environment variable can raise it) |
| Account cash available, minus the AI Arena pocket, at least the budget (converted at the live EUR/USD rate) | `start_live_run` in `engines/autobot.py` |
| No live run already active | same |

ADR-028 originally required a signed ADR, a `.autobot-live-confirmed` file, 7 days of shadow mode and a typed acceptance phrase. The owner removed the file and shadow-period conditions in ADR-030 ("the limit is 200 EUR, that's all"): the switch, the budget and the confirmation dialog are the only activation gates. The assistant that develops the code never activates it.

Shadow mode still exists: same decisions on Revolut X prices, virtual ledger, no orders.

## How it decides

The policy is a pure function in `backend/app/strategies/autobot.py`, parameters versioned in `strategy_params` (engine `autobot`).

- **Quantitative score**: daily trend (EMA 20/50, Donchian 55/20, EMA 100 regime, same signals as the [Revolut X advisor](revolut-x.md)) plus an hourly trend (25 % weight). For speculative opportunities, the quantitative part of the potential score.
- **AI orients and encourages** (owner decision): conviction per asset from the `autobot_outlook` agent and news sentiment weigh 40 % of the combined score, can raise weights up to x1.5, move the speculative share between 20 % and 40 % of the budget, and delay take-profits. There is **no AI veto**.
- **Hard limit from the platform rules**: every entry requires at least one favorable quantitative signal. The LLM never sets an order or an amount and is never called in the loop: the engine reads stored views from `autobot_ai_views` and `asset_sentiment`.
- **"Brave" profile**: the whole budget is usable (no cash reserve), up to 10 positions, 50 % max per asset, small orders down to the pair minimum, no cap on the number of strategy orders.
- Entry threshold 0.15, exit below -0.2, partial take profits at +8 % and +15 % (one third each), stop loss -25 % in a downtrend, hard stop -40 %.

Cadence: a full cycle at minute 2 of every hour (after the hourly close, `autobot_hourly`), stop checks every 5 minutes (`autobot_stops`), AI conviction refresh every 4 hours while a run is active (`autobot_outlook`).

### Two books

Each cycle maintains two ledgers:

| Book | Content |
|---|---|
| `ia` | The bot's actual decisions. In live mode, these are the real orders |
| `sans_ia` | Same rules with neutral AI scores. Always simulated, even in live mode |

The difference between the two measures what the AI adds or costs.

## Real orders

Live execution is in `backend/app/engines/autobot_live.py`. No LLM call happens there.

1. Each signal of the `ia` book goes through `plan_order` from `revolutx/execution.py`: pair, step, minimum, available cash, kill switch for buys.
2. Entries, rebalances and take profits are **post-only limit orders** (0 % fee). Stops, exits and liquidation are **market orders** (0.09 %).
3. `client_order_id` is deterministic per run, decision, asset and side.
4. Cash is reserved when a buy is sent, quantity when a sell is sent. Each cycle re-reads the order (`GET /orders/{id}`), applies filled quantities at the real average price and real fees, and releases the unfilled part when the order closes. The ledger only records what Revolut X actually executed.
5. A limit order not filled after **55 minutes** is cancelled (`DELETE /orders/{id}`).
6. Every order is logged in `autobot_orders` and `orders` (engine `autobot`) with its inputs, emits a risk event and a Discord notification (category `autobot`).

## Limits and breakers

Defined in `backend/app/risk/autobot_limits.py` (pure functions, tested before the code). Changing any value requires a new ADR, like `risk/limits.py`.

| Breaker | Threshold | Action |
|---|---|---|
| Equity floor | pocket equity at or below 50 % of budget | Pause buys (no automatic liquidation), owner resumes |
| Daily loss | loss of the day above 25 % of budget | No more buys today |
| Global kill switch | active | No buys |
| Runaway (day) | more than 80 orders actually sent in a day (blocked attempts do not count, [ADR-043](../decisions.md)) | Pause |
| Runaway (asset) | more than 3 orders sent on one asset within 10 minutes | Pause |
| Unsellable leftover | a sell below the pair minimum, or a rest under 1 USD after a sell | The leftover leaves the book and stays on the account (rule `dust`) |
| Refusals | 3 consecutive orders refused by Revolut X | Pause |
| Ledger mismatch | pocket ledger differs from account balances | Pause |
| Cash missing | pocket cash not found on the account | Pause |
| Stale data | daily candle older than 36 h or hourly candle older than 2 h | Skip the cycle |

In pause, no buy goes out. Sells (stops, exits) continue so the bot can always get out. Each pause sends a critical Discord notification.

## Pocket isolation

The bot shares the Revolut X account with the human and with AI Arena stage 3, so isolation is enforced in accounting:

- The bot buys only with its own cash and sells only what it bought.
- The Revolut X advisor removes the bot's quantities and cash from the wallet it analyzes, so it never recommends selling the bot's positions.
- The account checks of AutoCryptoBot and of the AI Arena each deduct the other's pocket (positions and cash), so neither mistakes the other's holdings for its own ([ADR-041](../decisions.md)).

## Stopping

| Action | Effect |
|---|---|
| Switch off (`POST /autobot/live/off`) | Open orders cancelled, run stopped, positions **left on the account** (they become the advisor's concern again) |
| "Sell everything and stop" (`POST /autobot/stop?liquidate=true`) | Market sale of all pocket positions, then stop |
| Pause / resume | Owner controls on the AutoCryptoBot page |

## Backtest ([ADR-028](../decisions.md))

```
make backtest-autobot
```

20 Bybit spot assets, 1 h candles, 2024-12-24 to 2026-09-12 (628 days after 100 days of warm-up), capital 216 USD (200 EUR), brave profile defaults, neutral AI scores (no history), stops at market (0.09 % + 0.05 %), limit orders filled only if touched.

| Variant | Return | Sharpe | Max drawdown | Orders |
|---|---|---|---|---|
| Daily | **-44.8 %** | -0.30 | -58.6 % | 680 |
| Hourly | **-50.2 %** | -0.39 | -65.4 % | 1,821 |
| BTC hold | -21.7 % | | -53 % | |
| Equal-weight basket | -61.2 % | | -74 % | |

Walk-forward (180 days train, 90 days test, variant chosen per window): **-12.7 %** out of sample (Sharpe 0.10, drawdown -59.7 %) against -23.4 % for BTC hold, but the second half did worse than BTC hold (-11.6 % vs +0.4 %). Verdict: **no measured edge**. The AI contribution cannot be measured in this backtest (neutral scores); it is measured live by the `sans_ia` counterfactual book.


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
