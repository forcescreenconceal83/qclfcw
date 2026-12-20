# Evolution and judge (stage 1)

[Back to the AI Arena index](./README.md)

Stage 1 is the nightly backtest arena. It is implemented in `backend/app/arena/nightly.py` (orchestration), `evolve.py` (breeding), `sweep.py` and `simulate.py` (two simulation passes), `judge.py` (verdicts) and `backend/app/agents/arena_engine.py` (the LLM breeder).

## Nightly generation

| Setting | Default (code) | Bounds | Source |
|---|---|---|---|
| Agents per round (`size`) | 5,000 plus 2 witnesses | 50 to 10,000 | [ADR-035](../decisions.md) |
| Rounds per night (`rounds_per_day`) | 10 | 1 to 10 | [ADR-033](../decisions.md), [ADR-035](../decisions.md) |
| Agents sent to the fine pass (`top_n`) | 500 | up to `size` | [ADR-031](../decisions.md) |
| Promotions to stage 2 per date (`max_promoted`) | 50, shared by all rounds of a date | | [ADR-033](../decisions.md) |
| Fallback parents when nobody survives (`fallback_top`) | top 10 by judge score | | ADR-031 |
| Offspring share, round 1 (`offspring_share`) | 30 % (70 % new random seeds) | | ADR-035 |
| Offspring share, rounds 2+ (`extra_round_offspring_share`) | 10 % (90 % new random seeds) | | ADR-035 |
| Crossovers among offspring (`crossover_share`) | 30 % | | |
| Children per MUTATE agent (`mutations_per_mutate`) | 5 | | |
| Seeds listening to an external source (`external_share`) | 20 % of new seeds | | lot 10.8 |
| Backtest period (`lookback_days`) | 365 days before the run date | | |
| Schedule | 02:15 UTC, all rounds chained by the `arena_nightly` job | editable in the Settings page | |

All of these are versioned in `strategy_params` (engine `arena`, keys `nightly` and `judge`) and editable in the arena Settings page; every change is logged as a risk event with the old and new values (precisions of lot 10.11 in [ADR-031](../decisions.md)).

Measured cost: one round of 5,000 agents on 20 pairs takes about 3 minutes (172 s in the first container test) with a peak of 5.9 GB; a 10-round night takes about 30 minutes. A single round of 10,000 agents was rejected because it would need about 9 GB and starve the other containers.

### Composition of a round

In order (`compose_generation`, a pure function):

1. **Survivors** of the previous round: PROMOTE agents are kept as is (fine pass guaranteed); MUTATE agents enter only through their 5 mutations.
2. **AI-Engine proposals** waiting in the queue (origin `ai_engine`, fine pass guaranteed).
3. **Offspring** (mutations and crossovers) of the best agents up to the offspring share. The best are the previous round's survivors; with no survivor, the top 10 by judge score.
4. **New random seeds** to fill the population, 20 % of them listening to an external source available on their pairs.
5. The two **witnesses**.

No duplicates (hash), and a genome that was already killed is never reintroduced. A genome that listens to a source missing on one of its pairs, or to a model that is no longer active, is dropped. Round `n` starts from the survivors of the last finished round. Randomness is seeded by the date (`YYYYMMDD` for round 1, `YYYYMMDD x 100 + n` after), so a night can be replayed identically.

### Breeding and mutation

`backend/app/arena/evolve.py`, pure and deterministic. One operator per mutation:

| Operator | Weight | Effect |
|---|---|---|
| `shift` | 50 % | Bounded shift of 1 to 3 numeric parameters (thresholds, periods, stop, target, duration, size, limit offset and delay) |
| `add_predicate` | 12 % | Adds a predicate drawn from the vocabulary (to the exit one time in four) |
| `remove_predicate` | 12 % | Removes a predicate; an AND / OR node left with one child becomes that child |
| `change_pair` | 10 % | Replaces one pair with another available pair |
| `add_pair` | 8 % | Adds a pair to the basket, shrinking the per-pair size if needed ([ADR-038](../decisions.md)) |
| `remove_pair` | 8 % | Removes a pair from the basket |

**Crossover** of two valid parents keeps pairs, size and order type from the first parent, and either swaps an entry subtree with one from the second parent or takes the second parent's exit block (exit condition, stop, take profit, max duration). Every child goes back through the schema; invalid children, duplicates and children identical to a parent are discarded.

### Two simulation passes

```mermaid
flowchart LR
    POP["5,000 agents<br/>+ witnesses"] --> FAST["Fast pass (vectorbt)<br/>first selection window<br/>pessimistic fees"]
    FAST -->|top 500 + guaranteed| FINE["Fine pass (in-house)<br/>every test window"]
    FAST -->|others| K["KILL<br/>reason fast_pass"]
    FINE --> J1["Judge, pass 1<br/>eliminatories, provisional score"]
    J1 --> NV["Neighbours and vault<br/>for non-killed only"]
    NV --> J2["Judge, pass 2<br/>final verdicts"]
```

- **Fast pass** (`sweep.py`, vectorbt): every order priced as a market order (0.09 % plus 0.1 % slippage). Rank correlation with the fine pass measured at 0.91; the fast pass is more pessimistic in 94 % of cases.
- **Fine pass** (`simulate.py`): post-only limit orders at 0 % filled only if a later candle strictly crosses the price, cancellation after the genome's delay, non-fills counted, spread and adverse selection, execution on the next candle, market orders at 0.09 % plus slippage.

## Time split and the vault

The judge never scores an agent on data used to select it.

```mermaid
flowchart LR
    subgraph DEV["Development period (about 335 days)"]
        W1["Window 1<br/>select 60 d, test 15 d"] --> W2["Window 2<br/>shifted 15 d"] --> WN["... 18 test windows<br/>back to back"]
    end
    DEV --> VAULT["Vault<br/>last 30 days<br/>never used for selection"]
```

- **Selection window** (60 days): used by the fast pass ranking.
- **Test windows** (15 days, contiguous): the only data the judge scores. Chained, they give the agent's equity curve.
- **Vault** (last 30 days): the final exam, evaluated once per candidate in the judge's second pass.

## The judge

### The six criteria

The owner set six criteria in ADR-031. They map onto the implementation as follows (defaults from `JudgeParams` in `backend/app/arena/judge.py`):

| Owner criterion | Implementation |
|---|---|
| Drawdown | Eliminatory: max drawdown (worst window and chained curve) beyond 15 % |
| Regularity | Score: deflated Sharpe, out-of-sample Sharpe, leave-one-window-out Sharpe, share of winning windows |
| Sample size | Eliminatory: fewer than 50 trades cumulated over the test windows |
| Robustness | Score and fragility: median Sharpe of 6 neighbour genomes (small parameter shifts) relative to the agent |
| Holding across regimes | Score and fragility: share of active BTC regimes (bull, bear, range) where the agent wins |
| Net gain | Eliminatory: strictly above "buy and hold BTC", market-relative since [ADR-035](../decisions.md); vault must beat BTC hold |

### Eliminatories

A single failure kills the agent (all reasons are listed):

- fewer than `min_trades` (50) trades on the test windows;
- drawdown beyond `max_drawdown` (15 %);
- not strictly above the BTC hold witness;
- per-agent probability of backtest overfitting above `max_pbo` (10 %), when computable;
- only if `relative_to_market` is turned off: net gain after fees zero or negative, or not above "do nothing".

### Score

Agents that pass get a score between 0 and 1, a weighted sum of components normalised to [0, 1]:

| Component | Weight | Meaning |
|---|---|---|
| `dsr` | 30 % | Deflated Sharpe ratio (DSR, 2014): probability that the true Sharpe beats the maximum expected by chance after N trials |
| `loo` | 20 % | Worst Sharpe when each test window is removed in turn, over a target Sharpe of 2 |
| `sharpe` | 15 % | Annualised Sharpe of the chained test windows, over a target of 2 |
| `robustness` | 15 % | Median neighbour Sharpe over the agent's Sharpe (absent from the provisional first-pass score) |
| `regimes` | 10 % | Share of active regimes (at least 5 trades) where the agent wins |
| `windows` | 10 % | Share of test windows with a positive net return |

Regimes are computed on BTC minute closes: a 24 hour moving average, its 24 hour drift compared with a band of 0.5 standard deviations of 24 hour returns. Bull above the band, bear below, range otherwise ([ADR-032](../decisions.md) moved the band from 1 to 0.5, because with 1 the market was "range" 83 % of the time).

### Verdicts

| Verdict | Rule (defaults) |
|---|---|
| **PROMOTE** | Eliminatories passed, score at least 0.5, no fragility, vault passed (above BTC hold on the vault, drawdown within the limit), lineage under its cap |
| **MUTATE** | Promising but fragile: leave-one-out Sharpe below 0.5, robustness below 0.5, positive in one regime only, vault missed by at most 1 %, vault already consumed by the lineage, lineage cap reached, or score between 0.3 and 0.5. Replaced by 5 mutations next round |
| **KILL** | Any eliminatory, vault clearly failed, or score below 0.3 |

If no agent survives, the ranking still exists and its top 10 seeds the next round. No capital is ever committed in stage 1.

## Anti-overfitting measures

With 50,000 agents per night, winners will appear by chance. The measures, most of them added in [ADR-032](../decisions.md) after the second test night promoted 21 agents, 17 of which were near-clones of one parent judged on the same data:

| Measure | What it does |
|---|---|
| Cumulative deflated Sharpe | N is the number of distinct genomes evaluated in the fine pass since the first generation, not just tonight. The bar rises roughly as the square root of 2 ln N |
| Per-agent PBO | CSCV (16 blocks, 12,870 combinations): among the splits where the agent is above the in-sample median, the share where it falls below the out-of-sample median. Above 10 % kills. The classic generation PBO is logged too |
| Leave one window out | An agent that wins thanks to one period fails the `loo` fragility |
| Neighbour robustness | 6 neighbour genomes are simulated; a sharp parameter peak is sent to MUTATE |
| Balanced regimes | 0.5 standard deviation band so the regime criterion sees three regimes |
| Lineage cap | At most 2 PROMOTE verdicts per lineage per generation; extras become MUTATE (`lineage_cap`) |
| Single-use vault per lineage | Every vault evaluation is recorded in `arena_vault_uses`. A lineage evaluated on an overlapping vault less than `vault_cooldown_days` (15 days, [ADR-034](../decisions.md)) earlier gets the state `consumed`: never promoted, may still mutate |
| Killed genomes never return | A hash that was killed is never reintroduced |
| Stage 2 | Paper trading on market data no agent has seen remains the real filter |

Trade-off accepted in ADR-034: with a 15 day cooldown, half of the vault is new to a returning lineage and half has already informed its selection.

The fine-pass simulator is optimistic about microstructure (minute candles show neither the queue nor the order book). This is why stage 2 compares paper results with the backtest (degradation test).

## The AI-Engine (LLM breeder)

The AI-Engine is the arena's researcher, following the RD-Agent loop (hypothesis, genome, test, feedback) with a memory of hypotheses (`arena_hypotheses`). It runs **after** each finished round, never during judging. Its failure is logged and never affects the generation.

One pass (`after_generation`):

1. **Feedback**: open hypotheses are updated from the results of their genomes and their descendants. Confirmed if one of them is promoted or mutated with a score at least equal to the promotion score (0.5); refuted if all were evaluated and no member of their lineages is still alive; otherwise open. Other statuses: `rejected` (no genome entered the arena) and `withdrawn`.
2. **Reading**: generation summary (verdicts, reasons, top 10 agents with French summaries, top 5 killed, families, lineages, witnesses and PBO of the last 6 generations, zoo and measured uplift, code-detected anomalies, judge thresholds, genome schema) plus the hypothesis memory (last 30 refuted first).
3. **LLM call**: validated JSON output with an explanation, anomalies (dominant family, exhausted lineage, witness drift, model without uplift), at most 5 falsifiable hypotheses with a refutation criterion and 1 to 3 genomes each, and lessons for closed hypotheses.
4. **Control**: each proposed genome goes through the genome schema, the day's pairs, active models only, external bricks only on covered pairs, and the memory (already evaluated hash, already queued, from a refuted hypothesis, or a statement identical to a refuted one). Rejected genomes are logged with their reasons and never enter the arena. Accepted ones wait in the queue for the next round.

| Aspect | Value |
|---|---|
| Model | OpenAI `gpt-4o-mini`, authorised by the owner ([ADR-036](../decisions.md)); provider and model come from the platform LLM settings |
| Cost | About 0.003 USD per pass, about 0.03 USD per 10-round night, inside the daily LLM budget |
| Logging | Every call in `llm_calls` with model, cost and response (rule 4 of `CLAUDE.md`) |
| Degraded mode | Without key, budget or valid answer: template explanation, code-detected anomalies, no proposal; deterministic mutation is enough |
| Manual rerun | `POST /arena/ai-engine/run` on the last finished generation (409 if a run is in progress) |
| Measured contribution | Per generation and origin (`ai_engine`, `mutation`, `crossover`, `seed`): count, fine-pass count, promoted, mutated, survival rate and mean score. AI proposals always reach the fine pass, so the fine-pass survival rate compares on equal terms |

**What the AI-Engine never does**: it never places an order, never moves funds, never writes code (only JSON genomes from the fixed vocabulary), never changes the judge thresholds, and never decides a verdict. No LLM call exists in `strategies/`, `risk/` or `engines/`, nor in the stage 2 and stage 3 order paths.

## One night

```mermaid
sequenceDiagram
    autonumber
    participant S as Scheduler
    participant N as Nightly run
    participant Z as Model zoo and signals
    participant DB as Arena tables
    participant AI as AI-Engine
    S->>N: start round 1 at 02h15 UTC
    loop each round up to rounds_per_day
        N->>DB: read survivors, killed hashes, AI queue
        N->>Z: retrain LightGBM, read forecasts, sentiment, funding
        N->>N: compose 5,000 agents + 2 witnesses
        N->>N: fast pass, keep top 500
        N->>N: fine pass on 18 test windows
        N->>N: judge pass 1, then neighbours and vault
        N->>N: judge pass 2, lineage cap
        N->>N: twins without each model (uplift)
        N->>DB: results, verdicts, vault uses, promotions to stage 2
        N->>AI: generation finished
        AI->>DB: explanation, hypotheses, queued genomes
    end
```

Operational details:

- A generation is identified by its date and round number. A finished date and round is never replayed; a `failed` round, or one `running` for more than 6 hours, is resumed in the same row. A process lock prevents two concurrent runs.
- The run sleeps with a warning if numpy, pandas or vectorbt are missing, or if fewer than 5 pairs have complete data.
- A manual round can be launched from the Overview page until the `rounds_per_day` cap is reached (409 beyond).
- `scripts/arena_nightly.py --db <file>` runs a night against a designated database and refuses `data/platform.db`.
- Each round adds about 500 trials to the deflated Sharpe counter, so the promotion bar rises over time. This is intended.

## Statuses, retirement and resurrection

| Status | Meaning |
|---|---|
| `alive` | Last verdict PROMOTE or MUTATE, or active at stage 2 or 3 |
| `ready_for_live` | Stage 2 agent eligible for real money at the last Monday review |
| `killed` | KILL verdict; the hash is never reintroduced |
| `retired` | A stage 1 agent absent from the new round (for example a MUTATE parent replaced by its children), or an agent demoted from stage 2 or 3 |

- A demoted agent never climbs back to stage 2 on its own; its descendants can.
- There is **no automatic resurrection**. The only resurrection so far was a one-off owner decision, [ADR-040](../decisions.md): agents 5196 and 6575 had been killed on the vault by the pre-ADR-035 rule (-2.4 % and -3.3 % while BTC hold lost 9.7 %). Their verdict was recomputed with the current market-relative rule on the same evaluation (no new vault trial), they were set back to `alive` and moved to stage 2. The historical result row was not rewritten; the stage event carries the reason.
- Model retirement (a zoo model without uplift) is described in [Model zoo](./model-zoo.md#uplift-and-retirement).


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
