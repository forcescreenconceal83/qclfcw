# Trading systems

Maz CryptoBot runs several trading systems side by side. They share one control plane (FastAPI + SQLite + React), one global risk layer (kill switch, limits, reconciliation) and one journal (`orders`, `risk_events`, `llm_calls`). Each system keeps its own books, so a loss in one pocket never contaminates another.

Everything runs in paper or dry-run mode by default. Real money moves only on Revolut X, and only through switches a human operates on the Configuration page. See [Risk and safety](../risk-and-safety.md) before anything else.

> **Honest summary.** No strategy in this repository has a demonstrated positive expectancy after fees. The funding arbitrage is positive but yields about 1 % a year (no-go for real capital), the Freqtrade lab rejected all three strategies, and the Revolut X advisor and AutoCryptoBot both lost money in backtest, less than an altcoin basket and no better than holding BTC. The AI Arena exists to search for an edge, not to assume one.

## Map

```mermaid
flowchart TB
    subgraph CP["Control plane (FastAPI + SQLite + React)"]
        RISK["Global risk layer<br/>kill switch, limits, reconciliation"]
        JOURNAL["Journal<br/>orders, risk_events, llm_calls"]
        AGENTS["LLM agents<br/>explain, score, summarize"]
    end

    CORE["1. Core funding arb<br/>Hummingbot (live) / core_paper (paper)"]
    LAB["2. Freqtrade lab<br/>dry-run only"]
    SAT["3. Satellite<br/>new tokens, paper"]
    RX["Revolut X advisor<br/>+ AutoCryptoBot<br/>(real account)"]
    ARENA["4. AI Arena<br/>agents, models, 3 stages"]

    CORE --> RISK
    LAB --> RISK
    SAT --> RISK
    RX --> RISK
    ARENA --> RISK
    RISK --> JOURNAL
    AGENTS --> JOURNAL
    AGENTS -.->|"scores, never orders"| SAT
    AGENTS -.->|"context, never orders"| RX
```

The original specification ([docs/02-spec-open-source.md](../02-spec-open-source.md)) describes three engines (core, lab, satellite). The Revolut X page and AutoCryptoBot were added later on a real account, and the AI Arena became the fourth system with [ADR-031](../decisions.md).

## The systems

| System | Engine | Money | Status | Doc |
|---|---|---|---|---|
| Core funding arbitrage | `core_paper` (home-made), Hummingbot for live | Paper | No-go for live (ADR-008), paper run continues | [core-funding-arb.md](core-funding-arb.md) |
| Freqtrade lab | Freqtrade | Dry-run, forced | All strategies rejected (ADR-012) | [freqtrade-lab.md](freqtrade-lab.md) |
| Satellite (new tokens) | `satellite` (home-made) | Paper, human approval per entry | Running in paper, no DEX executor yet | [satellite.md](satellite.md) |
| Revolut X advisor | `revolutx` | Real account, human confirms each order | Defensive verdict (ADR-018) | [revolut-x.md](revolut-x.md) |
| AutoCryptoBot | `autobot` | Real, autonomous, 200 EUR hard cap | No measured edge (ADR-028), live behind a switch (ADR-030) | [autocryptobot.md](autocryptobot.md) |
| AI Arena | `arena` | Historical, paper, then real (200 EUR cap) | Stages 1 and 2 running, stage 3 behind a switch (ADR-041) | [../ai-arena/README.md](../ai-arena/README.md) |
| LLM agents | `agents/` | None (they never trade) | Degraded mode without API key | [llm-agents.md](llm-agents.md) |

### 1. Core funding arbitrage

Long spot and short perpetual on the same asset, delta neutral, to collect the funding rate. Rules are pure functions in `backend/app/strategies/funding_arb.py`, shared by the backtest and the paper engine; the Hummingbot controller config mirrors the same thresholds. A two-year backtest on 20 Bybit pairs gave a positive but tiny return (0.77 % to 0.89 % a year), so the verdict is **no-go for real capital** in the current funding regime ([ADR-008](../decisions.md)). Bybit also refuses French residents ([ADR-017](../decisions.md)).

### 2. Freqtrade lab

A laboratory to test candle-based ideas without risking a cent. Freqtrade runs with `dry_run` forced, and the control plane refuses any other mode. Three strategies (EMA cross, Donchian breakout, trend plus news sentiment) were tested walk-forward over 21 months and all were rejected out of sample ([ADR-012](../decisions.md)).

### 3. Satellite

A speculative pocket capped at 10 % of capital with isolated accounting. New tokens are sourced from public APIs, pass six hard filters written in code, get an LLM score, and then need a **human approval** within 24 hours before a mechanical entry. Exits are mechanical (stop, partial take profit, trailing stop, time exit, filter turned red). Paper only.

### Revolut X advisor and AutoCryptoBot

The Revolut X page reads a real Revolut X spot account and turns the platform's rules into plain recommendations ("sell 120 $ of SOL"). An **Execute** button can send a real order, but only after a switch, caps and an explicit human confirmation ([ADR-021](../decisions.md)). AutoCryptoBot is an autonomous bot on the same account with a hard-coded 200 EUR budget cap, its own isolated pocket and a set of circuit breakers ([ADR-028](../decisions.md), [ADR-030](../decisions.md)).

### 4. AI Arena

A population of agents built from a fixed vocabulary of bricks (indicators, pre-trained model forecasts, sentiment, funding), evolved every night, judged against "do nothing" and "hold BTC" witnesses, and promoted through three stages: history, paper, real money. See [../ai-arena/README.md](../ai-arena/README.md) and [../ai-arena/stages.md](../ai-arena/stages.md).

## Shared building blocks

| Block | Where | Role |
|---|---|---|
| Engine interface | `backend/app/engines/base.py` | `status`, `positions`, `pnl`, `start`, `stop`, optional `reduce_short`, `close_position` |
| Pure strategies | `backend/app/strategies/` | `(state, portfolio, params) -> signals`, no I/O, no LLM |
| Versioned parameters | `strategy_params` table | One active version per engine (`core`, `risk`, `revolutx`, `autobot`, `arena`, ...) |
| Global risk | `backend/app/risk/` | Kill switch, global limits, per-system breakers |
| Reconciliation | `backend/app/reconcile/` | Declared positions vs exchange, every 5 minutes |
| Scheduler | `backend/app/core/scheduler.py` | APScheduler jobs for every system |
| Notifications | `backend/app/core/notify.py` | Discord webhook, send only ([ADR-024](../decisions.md)) |

Related documents: [architecture](../architecture.md), [getting started](../getting-started.md), [operations](../operations.md), [development](../development.md), [decisions (ADRs, in French)](../decisions.md).
