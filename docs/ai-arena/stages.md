# Stages: from backtest to real money

[Back to the AI Arena index](./README.md)

The arena is a three-stage pipeline ([ADR-031](../decisions.md)). The golden rule is asymmetry: **climb slowly, drop instantly**. Each stage has its own rhythm.

| Stage | Ground | Rhythm | Exit upwards |
|---|---|---|---|
| 1. Backtest | 365 days of minute candles | Every night, 10 rounds of 5,000 agents | PROMOTE verdict, at most 50 per date |
| 2. Paper ("Fake Engine of the arena") | Live market, minute by minute, virtual money | Runner every 5 min, Monday review | "Ready for live" status |
| 3. Real money | Revolut X account, isolated pocket | Runner every 5 min, at most one promotion per week | None: the top of the pipeline |

## Agent lifecycle

```mermaid
stateDiagram-v2
    state "Stage 1 backtest" as S1
    state "Killed" as K
    state "Stage 2 paper" as S2
    state "Ready for live" as RFL
    state "Stage 3 real money" as S3
    state "Retired after demotion" as R
    [*] --> S1: born as seed, child or AI proposal
    S1 --> S1: MUTATE, children bred next round
    S1 --> K: KILL
    S1 --> S2: PROMOTE, top 50 per date
    S2 --> RFL: Monday review, all criteria met
    RFL --> S2: not eligible at next Monday review
    RFL --> S3: Monday, switch on, free slot, 7 days since last
    S2 --> R: drawdown, clear failure or 45 days expired
    RFL --> R: drawdown or clear failure
    S3 --> R: 10 pct loss or replay drawdown
    S3 --> S2: owner turns the switch off
    K --> [*]
    R --> [*]: never promoted again, descendants can
```

## Stage 1: backtest

Described in [Evolution and judge](./evolution-and-judge.md). Promotion to stage 2 happens at every round: the best PROMOTE agents still at stage 1 move up, within a cap of `max_promoted` (50) shared by all rounds of a date ([ADR-033](../decisions.md)). An agent already demoted from stage 2 never climbs back. Each move writes a row in `arena_stage` with its reason.

## Stage 2: paper trading

Code: `backend/app/arena/paper.py` (runner) and `backend/app/arena/pipeline.py` (pure promotion and demotion rules, tested first). Thresholds live in `strategy_params` (engine `arena`, key `stage2`, `Stage2Params`).

**Same engine as stage 1.** At every pass, the runner replays each agent with the fine simulator over the whole period of its book, with bricks warmed up exactly like the fine pass. The simulator is causal, so extending the window never changes the past: missed minutes after an interruption are reprocessed naturally, and on past data the paper book reproduces the simulator exactly. Two readings differ live: the forced "end of window" exit becomes an open position marked at the last close, and an unfilled limit order whose delay is still running stays open.

| Aspect | Value |
|---|---|
| Book | `arena_paper_books`, `arena_paper_orders`, `arena_paper_fills`, separate from the platform Fake Engine |
| Capital | 1,000 USD virtual per agent |
| Fees | Maker 0 % (post-only, filled only if crossed), taker 0.09 %, spread and slippage |
| Inputs | Every order stores genome, bricks, prices and equity seen at decision time (rule 3 of `CLAUDE.md`) |
| Idempotence | Deterministic `client_order_id` per book, pair, decision time and side |
| Book start | At promotion, at most 24 h before the book opens |
| Max replay | 60 days; beyond, the book is closed and a new one starts (criteria must be met again) |
| Live forecasts | Used only if computed live (within 15 min of their decision time), from their computation time, stale after 30 min. LightGBM has no live forecast: its predicates stay false |

### Ready for live (Monday review)

The decision is taken only on Monday (`arena_promotion` job, 03:00 UTC, after the nightly run). An agent becomes `ready_for_live` if **all** criteria hold on its paper period:

| Criterion | Default |
|---|---|
| Days at stage 2 | at least 5 (owner decision) |
| Closed trades | `required_trades`: 80 % of the trades the agent would make at its backtest pace over its paper period, at least 10, at most 100 ([ADR-036](../decisions.md)) |
| Degradation test | Paper net return at least 50 % of the backtest return scaled to the paper duration, `(1 + R)^(paper days / backtest days) - 1`. A backtest without gain fails. A Sharpe-based variant is configurable |
| Drawdown | within the judge's `max_drawdown` (15 %) |
| Net gain | strictly positive after fees |
| Witnesses | above "do nothing" (0 %) and above "buy and hold BTC" over the same period |

Statistical criteria (deflated Sharpe, PBO, windows, neighbours, regimes) cannot be measured over a few days: they were held at stage 1. A `ready_for_live` agent stays at stage 2 and keeps trading in paper; it returns to `alive` at the next review if it is no longer eligible.

The 10-trade floor dominates for slow agents: an agent trading 0.3 times a day needs about 33 days, one at 0.5 a day 20 days. This is why the stay limit was raised from 28 to 45 days.

### Stage 2 demotion

Immediate, back to stage 1 (status `retired`, book closed, `arena_stage` row with the reason):

| Reason | Check |
|---|---|
| Drawdown | Paper drawdown beyond the judge's `max_drawdown`, checked at every runner pass |
| Clear failure | Complete sample (5 days and the required trades) and net loss, unless the agent lost less than BTC hold over the same period ([ADR-035](../decisions.md)) |
| Expired | 45 days at stage 2 without becoming eligible (not applied to a `ready_for_live` agent) |

Daily check by the `arena_demotions` job at 03:30 UTC. Discord notifications (category `arena`) are sent on entry to stage 2, demotion and "ready for live", once per book.

## Stage 3: real money on Revolut X

Code delivered with the switch off on 2026-11-04 ([ADR-041](../decisions.md)): `backend/app/arena/live.py` (runner, pockets, orders, promotion, stop), `backend/app/arena/live_plan.py` (pure rule) and `backend/app/risk/arena_live_limits.py` (breakers and hard cap). Rule 1 of `CLAUDE.md` carries the corresponding owner exception.

### Activation is human only

- Preconditions from ADR-031, met on 2026-11-04 by the owner: stage 3 signed, exception added to rule 1 of `CLAUDE.md`.
- Real orders start only when the owner turns on the **"Live AI Arena"** switch in the "Live modes" card of the Configuration page. The dialog restates the three preconditions, requires their explicit confirmation, and asks for a budget. The assistant and the code never turn it on.
- Without an active live run, the `arena_live` job does nothing and makes no Revolut X call.

### Budget and pockets

| Rule | Value |
|---|---|
| Budget | Strictly positive, **200 EUR at most**, hard-coded (`ARENA_LIVE_MAX_BUDGET_EUR`); no API, parameter or environment variable can raise it |
| Cash check | Budget converted at the Revolut X EUR/USD rate must not exceed the account's available cash minus the AutoCryptoBot pocket |
| Max agents | 3 at stage 3 at the same time |
| Allocation | Budget / 3 per agent, each with its own book (`arena_live_books`, `arena_live_positions`, `arena_live_orders`) |
| Ledger | Records only what Revolut X actually executed: cash reserved at send, fills read at the next pass, same logic as AutoCryptoBot live |
| Maximum loss | The budget entrusted |

**Pocket isolation.** The Revolut X advisor removes the arena pocket from the wallet it analyses, as it does for AutoCryptoBot. Account checks of AutoCryptoBot and of the arena each deduct the other's pocket (positions and cash), so neither mistakes the other's holdings for its own. Without an arena live run, AutoCryptoBot behaves exactly as before. See [Revolut X](../systems/revolut-x.md) and [AutoCryptoBot](../systems/autocryptobot.md).

### Weekly promotion

At the Monday review, after the "ready for live" step, if a live run is active and **running** (not paused), the best `ready_for_live` agent by paper net return moves to stage 3, provided there are fewer than 3 agents at stage 3, no stage 3 promotion happened in the previous 7 days, and the account has enough free cash for one allocation. Its paper book is closed and a live book opens with budget / 3. Turning the switch on never promotes anyone by itself; the first promotion waits for the next Monday review.

### What an agent does in real money: the replay diff

At every pass, the agent is replayed by the simulator over the period of its live book, exactly as at stage 2. The pure function `plan_actions` compares the pairs held by the replay (with the decision time of each entry) with the real positions:

| Situation | Action |
|---|---|
| Real position no longer held by the replay, or held from a different entry | Sell the whole position at market (exit, stop, take profit, max duration) |
| Replay entry absent in real, entry at most 10 minutes old | Buy `position_size x book equity`, bounded by the book cash; post-only limit if the genome uses limit orders, market otherwise |
| Replay entry older than 10 minutes | Ignored: the opportunity is missed, the runner never chases the price |
| Pair with an open real order | Wait for that order |

Sells are planned before buys. Each order then goes through `revolutx.execution.plan_order` (pair, step, minimum, account cash, kill switch), carries a deterministic `client_order_id` and stores its inputs (rule 3). An unfilled limit order is cancelled after 15 minutes. Orders below Revolut X minimums are blocked and logged without counting towards the runaway breaker; a leftover below 1 USD is removed from the book and left on the account.

### One stage 3 cycle

```mermaid
flowchart TB
    T["arena_live job<br/>every 5 min, 1 min after paper"] --> A{"Live run active?"}
    A -->|no| IDLE["Idle, no Revolut X call"]
    A -->|yes| SY["Sync orders: read fills,<br/>cancel limits older than 15 min"]
    SY --> BR["Evaluate breakers"]
    BR -->|"candles older than 10 min"| SK["Skip the cycle"]
    BR --> AG["For each stage 3 agent"]
    AG --> RP["Replay over the live book period"]
    RP --> DM{"Loss over 10 pct of allocation<br/>or replay drawdown over judge limit?"}
    DM -->|yes| LQ["Sell everything at market<br/>agent back to stage 1"]
    DM -->|no| PL["plan_actions: replay vs real positions"]
    PL --> SL["Sells at market"]
    PL --> BY{"Buys allowed?<br/>running, no kill switch,<br/>fresh forecasts, entry within 10 min"}
    BY -->|yes| BU["Buy: limit post-only or market"]
    BY -->|no| NB["No buy"]
    SL --> PO{"Pause breaker firing?"}
    BU --> PO
    PO -->|no| SEND["plan_order checks, send to Revolut X,<br/>store order with inputs"]
    PO -->|yes| HOLD["No order this cycle"]
```

### Breakers

Pure functions in `backend/app/risk/arena_live_limits.py`, tested before the code. Changing them requires an entry in [the decision log](../decisions.md).

| Breaker | Trigger (default) | Effect |
|---|---|---|
| Kill switch | Global platform kill switch active | No more buys |
| Runaway (day) | More than 40 orders **sent** today | Pause |
| Runaway (pair) | More than 3 orders sent on one pair within 10 minutes | Pause |
| Refusals | 3 consecutive refusals by Revolut X | Pause |
| Ledger mismatch | Arena book differs from the Revolut X balances (AutoCryptoBot pocket deducted) | Pause |
| Cash missing | Arena cash not found on the account | Pause |
| Stale data | Arena minute candles older than 10 minutes (or missing) | Cycle skipped |
| Stale forecasts | A forecast older than 45 minutes on a model the agent listens to | No buys for that agent |

A pause sends a critical Discord notification. While a pause breaker is firing, no order is sent in that cycle. Once the run is in `paused` status and the breaker has cleared, only sells go out, so positions can still be exited. Resuming is done by the owner (`POST /arena/live/resume`, which also resets the refusal counter); the owner can also pause manually (`POST /arena/live/pause`).

### Demotion and stop

- **Immediate demotion**: book equity at market below 90 % of its allocation, or replay drawdown beyond the judge's `max_drawdown` (15 %). Everything is sold at market, the agent goes back to stage 1 (status `retired`, `arena_stage` row 3 to 1). It never climbs again; its descendants can.
- **Switch off** (`POST /arena/live/off`): open orders cancelled, run stopped, books closed, positions **left on the account** (like AutoCryptoBot), stage 3 agents sent back to stage 2 (status `alive`, new paper book).
- No LLM call anywhere in this path.

Known limits stated in ADR-041: with baskets of up to 20 cryptos, 200 EUR / 3 agents gives about 66 EUR per agent and a few euros per position, so some orders will fall under Revolut X minimums. Real execution can diverge from the replay (fill prices, unfilled limit orders, missed entries); the gap is visible in the book.

Test coverage at delivery: 20 tests on the pure rules, 15 end-to-end tests against a fake Revolut X client, 2 API tests, 3 UI tests (`backend/tests/test_arena_live_plan.py`, `test_arena_live_limits.py`, `test_arena_live.py`).

## Schedule

All jobs are registered in `backend/app/core/scheduler.py` (times in UTC).

| Job | When | Role |
|---|---|---|
| `arena_1m` | every 5 min | Incremental minute candles |
| `funding_sync` | every hour at :07 | Bybit funding rates |
| `arena_forecasts` | :03, :18, :33, :48 | Live forecasts of active zoo models |
| `arena_sentiment` | every hour at :40 | CryptoBERT on new news |
| `arena_nightly` | 02:15 (editable in Settings) | All stage 1 rounds of the date, AI-Engine after each round |
| `arena_paper` | every 5 min | Stage 2 runner (drawdown demotion at every pass) |
| `arena_live` | every 5 min, at minutes 1, 6, 11... | Stage 3 runner, idle without a live run |
| `arena_promotion` | Monday 03:00 | "Ready for live" review, then stage 3 promotion if the switch is on |
| `arena_demotions` | daily 03:30 | Stage 2 demotions (clear failure, expiry) |


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
