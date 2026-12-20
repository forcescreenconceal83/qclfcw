# Risk and safety

> **Disclaimer: not financial advice. Real money can be lost.**
> Maz CryptoBot is a personal research and trading platform published for educational purposes. Nothing in this repository, its documentation or its user interface is investment, financial, legal or tax advice. Crypto assets are highly volatile. **None of the strategies in this repository has a demonstrated positive expectancy after fees** (see the verdicts in [decisions.md](./decisions.md): ADR-008, ADR-012, ADR-018, ADR-020, ADR-028). The systems that can trade real money (Revolut X execution, AutoCryptoBot, AI Arena stage 3) can lose the whole amount entrusted to them, and bugs, exchange outages, API changes or misconfiguration can cause losses beyond what a backtest suggests. Use it at your own risk, only with money you can afford to lose entirely, and check the laws that apply to you.

This page describes the safety model: what is allowed to trade, who can turn it on, and which checks every order goes through. The rules come from `CLAUDE.md` (the project's instructions for humans and coding assistants) and the ADRs in [decisions.md](./decisions.md), and are enforced in code under `backend/app/risk/`.

## Non-negotiable rules

| # | Rule | Enforcement |
|---|---|---|
| 1 | Everything runs in **paper / dry-run by default**. Live mode is enabled only by the switches on the Configuration page ([ADR-029](./decisions.md)). The coding assistant never switches to live. Three owner-decided exceptions are listed below. | `live_trading` defaults to `false`; switch plus confirmation phrase; Freqtrade forced to dry-run |
| 2 | Exchange API keys are **trade only, withdrawals disabled**. Never in the database, never in a commit. Entered in the UI and encrypted ([ADR-013](./decisions.md)). | `data/secrets.json.enc`; `.env` and `data/` are git-ignored |
| 3 | Every position stores its **inputs at decision time** (`inputs_json`). No inputs, no position. | `positions.inputs_json` is non-nullable; orders of every live system store their inputs too |
| 4 | Every **LLM call is logged** in `llm_calls` with model, cost and response. | Single client `agents/base.py`; see [systems/llm-agents.md](systems/llm-agents.md) |
| 5 | Strategies are **pure functions** `(state, portfolio, params) -> signals`, with no I/O. | `backend/app/strategies/`; no LLM call in `strategies/`, `risk/` or `engines/` |
| 6 | **Fees and slippage** are included in every PnL and every backtest. | Paper broker, backtests, Revolut X plans, AutoCryptoBot and arena simulators |
| 7 | No em dash characters in code, docs or UI. | Style rule |

Risk thresholds (`risk/limits.py` and its siblings) are never changed without an ADR entry first.

## Who can trade real money

| System | Default | Real orders | Activation | Per-order human confirmation | Budget cap |
|---|---|---|---|---|---|
| Core funding arb, satellite | Paper | Only after the platform switch | "Système" switch + typed phrase `JE PASSE EN LIVE` | n/a | Spec: 100 EUR first step |
| Freqtrade lab | Dry-run | Never | Not possible (forced dry-run) | n/a | n/a |
| Revolut X page | Real account, no orders | Exception 1 | "Revolut X" switch | **Yes, every order** | 500 USD per order, 2,000 USD per day (defaults) |
| AutoCryptoBot | Off | Exception 2 | "Live AutoCryptoBot" switch + budget + confirmation | No | **200 EUR, hard-coded** |
| AI Arena stage 3 | Off | Exception 3 | "Live AI Arena" switch + budget + explicit acknowledgement of prerequisites | No | **200 EUR, hard-coded**, 3 agents max |

The four switches live on the Configuration page, "Modes live" card, and are independent. Only the human operates them.

### The platform switch (ADR-029)

`POST /settings/mode` moves the platform to live only with the switch and the exact phrase `JE PASSE EN LIVE` typed in the confirmation dialog. The flag `live_trading` is persisted in the encrypted store. Each change writes a risk event (critical towards live, warning towards paper) and the top bar shows a permanent PAPER (green) or LIVE (red) badge. Back to paper is one click. Earlier, a hand-created `.live-confirmed` file was also required ([ADR-015](./decisions.md)); the owner removed that condition in ADR-029.

In the current code, the platform switch does not by itself route any order to an exchange: `core_paper` always stays in paper as the reference, the satellite has no real executor yet, and the live core requires a Hummingbot controller deployed by hand with exchange keys (see [systems/core-funding-arb.md](systems/core-funding-arb.md)). The core is also no-go for real capital (ADR-008).

### The three owner-decided exceptions

1. **Revolut X page** ([ADR-018](./decisions.md), [ADR-021](./decisions.md)). The account is real by nature and sits outside the paper / live mode. Orders go out only on a human click, through the ADR-021 controls: switch, caps, explicit confirmation of the displayed amount. See [systems/revolut-x.md](systems/revolut-x.md).
2. **AutoCryptoBot** ([ADR-028](./decisions.md), [ADR-030](./decisions.md)). Real orders without per-order confirmation once the human enables its switch, with a budget capped at 200 EUR. See [systems/autocryptobot.md](systems/autocryptobot.md).
3. **AI Arena stage 3** ([ADR-031](./decisions.md), [ADR-041](./decisions.md), decided on 2026-11-04). Real orders without per-order confirmation once the human enables the "Live AI Arena" switch, with a budget capped at 200 EUR, at most 3 agents and an isolated pocket. See [ai-arena/stages.md](ai-arena/stages.md).

The two autonomous systems share the Revolut X account with the human. Each has an isolated pocket: it buys only with its own cash, sells only what it bought, and the advisor and the other bot deduct its holdings before looking at the account.

## Order path through the risk checks

```mermaid
flowchart TD
    SIG["Signal from a pure strategy<br/>or a human click"] --> WHO{"Which system?"}

    WHO -- "core, satellite" --> MODE{"Platform mode"}
    MODE -- "paper (default)" --> SIM["Simulated fill<br/>fees + slippage"]
    MODE -- "live (switch + phrase)" --> HB["Hummingbot controller<br/>(manual deployment)"]
    WHO -- "Freqtrade" --> DRY["Dry-run only"]

    WHO -- "Revolut X advisor" --> RXSW{"Revolut X switch on?"}
    RXSW -- "no" --> BLOCK["Refused, reasons listed"]
    RXSW -- "yes" --> HUMAN{"Human confirms<br/>exact amount"}
    HUMAN -- "no" --> BLOCK
    HUMAN -- "yes" --> CAPS{"Per-order and daily caps<br/>age 15 min, drift 2 %"}
    CAPS -- "fail" --> BLOCK
    CAPS -- "ok" --> PLAN

    WHO -- "AutoCryptoBot" --> ABSW{"Live switch on?<br/>budget max 200 EUR"}
    WHO -- "AI Arena stage 3" --> ARSW{"Live AI Arena switch on?<br/>budget max 200 EUR, 3 agents"}
    ABSW -- "no" --> SHADOW["Shadow or nothing"]
    ARSW -- "no" --> PAPER2["Stage 2 paper only"]
    ABSW -- "yes" --> BRK{"Breakers<br/>runaway, refusals,<br/>ledger, cash, stale data"}
    ARSW -- "yes" --> BRK
    BRK -- "pause or skip" --> BLOCK
    BRK -- "ok" --> PLAN

    PLAN{"plan_order<br/>pair step, minimum,<br/>cash or quantity"} -- "fail" --> BLOCK
    PLAN -- "ok" --> KS{"Buy and kill switch active?"}
    KS -- "yes" --> BLOCK
    KS -- "no" --> SEND["POST /orders<br/>deterministic client_order_id"]
    SEND --> LOG["orders + inputs, risk event,<br/>Discord notification"]
```

## Kill switch

`backend/app/risk/killswitch.py`, state persisted in the single-row `risk_state` table.

- Triggered automatically by the risk monitor (global daily drawdown) or manually (Journal page, `POST /risk/killswitch`, with a reason).
- An engine that cannot be read reliably (unreachable, or prices missing during an exchange outage) counts for its last reliable equity instead of a false drop ([ADR-043](./decisions.md)). A real loss read reliably still triggers the switch.
- **Persistent**: survives restarts.
- **Blocks entries, not exits**: positions can always be closed.
- **Lifted only by a human.**
- Every activation and release writes a risk event and notifies Discord when configured.

Consumers: `core_paper` entries, satellite paper entries (approved candidates wait until their approval expires), Revolut X advisor (no buy recommendation) and Execute buys, AutoCryptoBot buys, AI Arena stage 3 buys.

## Risk limits

Three files hold the thresholds. Each header says the same thing: **do not change these values without an entry in [decisions.md](./decisions.md)**. All checks are pure functions, tested before implementation.

### `backend/app/risk/limits.py`: global limits

Defaults, versioned in `strategy_params` (engine `risk`), evaluated every minute by `risk/monitor.py`:

| Limit | Threshold | Automatic action |
|---|---|---|
| Global daily drawdown | -5 % from the start-of-day equity (UTC) | Kill switch: no new entry on any engine |
| Core short liquidation distance | below 20 % | Reduce the position by 50 % (both legs) |
| Satellite drawdown | -30 % over 90 days | Stop the satellite engine |
| Reconciliation gap | above `reconcile_tolerance` (1 % by default), unexplained | Stop the engine concerned, critical event |

Reconciliation (`backend/app/reconcile/`) compares declared positions with exchange positions every 5 minutes through ccxt. Paper engines (`core_paper`, `satellite`, `freqtrade`) are skipped.

### `backend/app/risk/autobot_limits.py`: AutoCryptoBot

| Item | Value |
|---|---|
| `AUTOBOT_MAX_BUDGET_EUR` | **200**, hard-coded; no API, parameter or environment variable raises it |
| Equity floor | pause buys at 50 % of budget |
| Daily loss | no more buys today beyond 25 % of budget |
| Runaway | more than 80 orders per day, or more than 3 on one asset in 10 minutes: pause |
| Refusals | 3 in a row: pause |
| Ledger mismatch, cash missing | pause |
| Stale data | daily candle older than 36 h, hourly older than 2 h: skip cycle |

### `backend/app/risk/arena_live_limits.py`: AI Arena stage 3

| Item | Value |
|---|---|
| `ARENA_LIVE_MAX_BUDGET_EUR` | **200**, hard-coded |
| Agents at stage 3 | 3 at most, each with budget / 3 |
| Promotions to stage 3 | one per 7 days at most |
| Demotion | 10 % loss of the agent's allocation, or replay drawdown above the judge's limit: market liquidation, agent back to stage 1, never re-promoted |
| Runaway | more than 40 sent orders per day, or more than 3 on one pair in 10 minutes: pause |
| Refusals | 3 in a row: pause |
| Stale data | store candles older than 10 minutes: skip; model forecast older than 45 minutes: no buy for that agent |
| Missed entry | replay entry older than 10 minutes is ignored |
| Limit order TTL | cancelled after 15 minutes |

In a pause, no buy goes out but sells continue, so a system can always exit. Resuming is a human action.

## Secrets

- Keys and secrets are typed on the Configuration page and encrypted with Fernet in `data/secrets.json.enc`; the key is generated on first use in `data/.secret-key` with mode 600 ([ADR-013](./decisions.md)). Values are masked in the UI (last 4 characters).
- Neither file is in the database or in git (`data/` is ignored). Back them up together; losing the key makes the store unreadable (re-enter the secrets).
- Anyone with disk access to the server can read both files: **never expose the dashboard without an authenticated reverse proxy**.
- A `.env` file is still possible and is git-ignored.
- Exchange keys: trade only, withdrawals disabled, IP whitelist. Revolut X uses an Ed25519 key pair and exposes no withdrawal route. Hummingbot credentials are added inside hummingbot-api, never in this repository.
- The Discord webhook URL is a secret too ([ADR-024](./decisions.md)). Discord is send only: nothing can control trading from Discord.

## Traceability

- **Inputs**: every position (`positions.inputs_json`) and every live order (`orders.details_json`, `revolutx_executions`, `autobot_orders`, `arena_live_orders`) stores the inputs that led to it.
- **Risk events**: `risk_events` records every automatic or human risk action with its reason; warnings and above go to Discord.
- **LLM calls**: `llm_calls` (see [systems/llm-agents.md](systems/llm-agents.md)).
- **Parameters**: every strategy and risk parameter set is versioned in `strategy_params`, with one active version per engine.

## Going live with the core (checklist)

Kept from the spec and the in-app guide. The core is currently no-go (ADR-008) and Bybit refuses French residents (ADR-017), so this list is informative.

- 8 weeks of paper minimum, core Sharpe above 1
- Zero unexplained reconciliation gap, zero unhandled execution error
- Kill switch tested at least once in paper
- Written and signed decision in [decisions.md](./decisions.md)
- Exchange reachable from your country, key trade only with withdrawals disabled and IP whitelist
- First step 100 EUR for 4 weeks, next step only if consistent with paper; satellite real money never before 3 months of positive paper and a dedicated wallet

See also: [systems/README.md](systems/README.md), [operations.md](operations.md), [architecture.md](architecture.md).


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
