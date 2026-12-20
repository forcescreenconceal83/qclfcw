# Satellite: new tokens

A speculative pocket for newly launched tokens. It is capped at **10 % of total capital**, has isolated accounting, and is allowed to go to zero without touching the core. A piece of news never triggers a purchase: it only feeds a list of candidates that must pass hard filters, an LLM score, and a **human approval**. The satellite currently runs in **paper only**; there is no DEX executor yet.

## Pipeline

```mermaid
flowchart TD
    SRC["Sourcing (every 6 h)<br/>DexScreener, CoinGecko,<br/>CEX listing announcements, CryptoPanic"] --> CARD["One card per token<br/>status: sourced"]
    CARD --> ENR["Enrichment<br/>GoPlus + DexScreener"]
    ENR --> FIL{"6 hard filters (every 1 h)<br/>missing data = fail"}
    FIL -- "any fail" --> REJ["rejected"]
    FIL -- "all pass" --> SCO["LLM score 0-100<br/>JSON justification stored"]
    SCO -- "score below 70" --> KEEP["scored, no entry"]
    SCO -- "score 70+" --> PEND["pending_approval<br/>24 h window"]
    PEND -- "human approves" --> APP["approved"]
    PEND -- "human rejects" --> REJ
    PEND -- "24 h elapsed" --> EXP["expired"]
    APP --> ENT["Entry at next tick (5 min)<br/>2 % of capital, limit order,<br/>max 5 tokens"]
    ENT --> MON{"Exit rules (every 5 min)"}
    MON --> CLO["closed"]
```

### 1. Sourcing

`backend/app/satellite/sourcing.py` collects from public sources, each one tolerant to failures:

- DexScreener: recent token profiles and boosts, pairs.
- CoinGecko "recently added" (optional key).
- Listing announcements from Binance, OKX and Bybit.
- CryptoPanic (optional key).

Cards are deduplicated by (chain, contract). Sourcing is plain API collection; no LLM is involved at this step.

### 2. Hard filters

Pure functions in `backend/app/satellite/filters.py`, tested before implementation. A missing value always counts as a failure ([ADR-010](../decisions.md)).

| Filter | Threshold |
|---|---|
| Liquidity | at least 500,000 USD |
| Contract | verified, no unlimited mint (GoPlus) |
| Holders | top 10 wallets hold at most 50 % of supply |
| Age | at least 72 hours |
| Volume | 24 h volume at least 20 % of liquidity |
| CEX listing | tier 1-2 CEX listing within 30 days, or announced |

In practice almost every sourced token is a memecoin a few hours old with a few thousand dollars of liquidity, and gets rejected. The CEX listing filter is the most selective. A handful of candidates per month reach the score threshold.

### 3. LLM scoring

`backend/app/satellite/scoring.py` scores only the survivors of the filters, on a 0-100 scale with sub-scores (team, backers, utility, traction, news coherence, shill signals), comments and risks. The response is validated against a Pydantic schema and logged in `llm_calls` (agent `satellite_scoring`). The score is an **input** to the rules, never a decision. Without an API key or with the daily budget exhausted, scoring is simply deferred and the candidate stays `filtered` ([ADR-011](../decisions.md)).

### 4. Human approval

A candidate with all filters green and a score of at least 70 moves to `pending_approval`. A human approves or rejects it on the Candidates page (`POST /candidates/{id}/approve` or `/reject`). The approval expires after 24 hours. Each approval is recorded with who approved it and when, and emits a `candidate_approved` risk event.

### 5. Execution (paper)

`backend/app/satellite/executor.py`, pure rules in `backend/app/satellite/rules.py`:

| Parameter | Value |
|---|---|
| Entry condition | filters green, score at least 70, human approval still valid, engine not stopped |
| Size | 2 % of total capital per token |
| Max tokens | 5 |
| Order type | limit |
| Simulated DEX fee | 0.3 % |
| Simulated slippage | order size / pool liquidity (x*y=k AMM), capped at 3 % |
| Pocket capital | `initial_capital_usd x satellite_max_pct` (10 %) |

Exits, checked every 5 minutes:

| Exit | Rule |
|---|---|
| Filter turned red | full exit |
| Stop loss | -40 % from entry |
| Take profit | sell 50 % at +100 % |
| Trailing stop | after the take profit, exit if price falls 30 % below the high |
| Time exit | 60 days without take profit |

The paper price is the last DexScreener `price_usd`, refreshed by the hourly filter job, so exits can work on a price up to one hour old. That is acceptable in paper and must be replaced by a dedicated price feed before any real use (ADR-010). Every position stores its `inputs_json`.

## Jobs

| Job | Cadence |
|---|---|
| `satellite_sourcing` | every 6 hours |
| `satellite_filters` (enrichment, filters, scoring) | every hour |
| `satellite_execution` (entries and exits) | every 5 minutes |

## Risk

- The global risk monitor stops the satellite engine if its equity is down 30 % or more over 90 days (`risk/limits.py`).
- The kill switch blocks new satellite entries, like on every other engine: approved candidates are skipped (reason `kill_switch`) and stay approved until their approval window expires. Exits keep running.
- Approved satellite candidates that are listed on Revolut X can also appear as a 2 % recommendation in the [Revolut X advisor](revolut-x.md), still subject to the human Execute flow.

## Path to real money (not done)

The spec plans a V2 where entries become automatic after 3 months of positive paper results. Real satellite trading also needs a dedicated on-chain wallet (Solana via Jupiter, or EVM via 0x / 1inch), capped at the pocket size plus gas, with the private key kept only on the execution server in the encrypted store and every transaction simulated before sending (revert, hidden tax). None of this is implemented: the Configuration page has placeholders and the engine stays in paper. See [Risk and safety](../risk-and-safety.md).


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
