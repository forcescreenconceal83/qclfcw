# AI Arena

The AI Arena is the fourth system of Maz CryptoBot, next to Revolut X, AutoCryptoBot and the Fake Engine. It is a search machine for a trading edge that does not assume one exists: thousands of rule-based agents are bred and backtested every night on a year of minute candles, a statistical judge kills the ones that were only lucky, and the rare survivors climb slowly towards real money.

> **Honest status (2026-11-04):** no agent has yet proven a durable edge over simply holding BTC, and no pre-trained model has shown a measurable contribution. See [Results and limits](./results-and-limits.md).

The arena is fully separated from the other systems: its own UI application (`/arena/...`), backend package (`backend/app/arena/`), tables (`arena_*`), jobs and frontend components. Its only contact points are the application switcher, the "Live modes" card of the Configuration page, and, at stage 3, the exclusion of its money pocket from the Revolut X advisor and AutoCryptoBot ([ADR-031](../decisions.md)).

## Pages in this section

| Page | What it covers |
|---|---|
| [Concepts](./concepts.md) | Agents, genomes, bricks, strategy families, baskets of 1 to 20 cryptos, witnesses, market-relative gain |
| [Evolution and judge](./evolution-and-judge.md) | Nightly rounds, breeding and mutation, the AI-Engine (LLM breeder), the six criteria, anti-overfitting, the time vault |
| [Model zoo](./model-zoo.md) | Kronos, Chronos-Bolt, Chronos-2, TiRex, LightGBM, CryptoBERT: licenses, training cutoffs, forecasts, uplift and retirement |
| [Stages](./stages.md) | Stage 1 (backtest), stage 2 (paper), stage 3 (real money on Revolut X), promotion, demotion and breakers |
| [Results and limits](./results-and-limits.md) | What has been measured so far, what is not proven, what the 30 and 90 day reviews will check |

Related project docs: [architecture](../architecture.md), [risk and safety](../risk-and-safety.md), [operations](../operations.md), [Revolut X](../systems/revolut-x.md), [AutoCryptoBot](../systems/autocryptobot.md), [design origin (BMAD brainstorming)](../bmad.md), [decision log](../decisions.md).

## The whole pipeline

```mermaid
flowchart TB
    subgraph DATA[Data]
        C[("Minute candles<br/>20 cryptos, 365 days")]
        N[(News)]
        F[(Bybit funding)]
    end
    subgraph ZOO[Model zoo]
        M["Forecast models<br/>Kronos, Chronos, TiRex, LightGBM"]
        S[CryptoBERT sentiment]
    end
    C --> M
    N --> S
    M --> SIG[(Stored signals)]
    S --> SIG
    F --> SIG

    subgraph S1["Stage 1: nightly evolution (backtest)"]
        POP["Population<br/>5,000 agents x 10 rounds"] --> FAST[Fast pass]
        FAST -->|top 500| FINE[Fine pass]
        FINE --> J{Judge}
        J -->|MUTATE| POP
        J -->|KILL| DEAD[Killed forever]
    end
    C --> POP
    SIG --> POP
    V[("Time vault<br/>last 30 days")] --> J
    J -->|PROMOTE, max 50 per day| S2

    AI["AI-Engine (LLM breeder)<br/>explains, proposes genomes"]
    J -. generation summary .-> AI
    AI -. validated genomes .-> POP

    S2["Stage 2: paper on live market<br/>Monday review"] -->|ready for live| S3
    S3["Stage 3: real money on Revolut X<br/>switch set by a human, 200 EUR cap, 3 agents"]
    S2 -->|demoted| DEAD2[Back to stage 1, never re-promoted]
    S3 -->|demoted| DEAD2
```

Key rules, in one line each:

- **Climb slowly, drop instantly.** Weeks of evidence to gain a stage, a single breached threshold to lose it.
- **The LLM never trades.** The AI-Engine writes explanations and JSON genomes from a fixed vocabulary; the judge decides, the engine never places an order or moves funds.
- **Fees and slippage everywhere**, including the fast pass (pessimistic fees).
- **No leakage.** Each model is used only after its sourced training cutoff, decisions execute on the next candle.
- **Real money only by a human switch.** Stage 3 is off until the owner turns on "Live AI Arena" in Configuration, with a hard 200 EUR cap ([ADR-041](../decisions.md)).

## Where things live

| Area | Location |
|---|---|
| Genome, bricks, population, evolution | `backend/app/arena/genome.py`, `bricks/`, `population.py`, `evolve.py` |
| Simulation (fast and fine passes) | `backend/app/arena/sweep.py`, `simulate.py` |
| Judge | `backend/app/arena/judge.py` |
| Nightly run | `backend/app/arena/nightly.py` |
| Model zoo and signals | `backend/app/arena/models/`, `signals.py`, `forecast_job.py`, `sentiment.py`, `uplift.py` |
| AI-Engine | `backend/app/agents/arena_engine.py`, `backend/app/arena/ai_queue.py` |
| Stage 2 paper and promotion rules | `backend/app/arena/paper.py`, `pipeline.py` |
| Stage 3 real money | `backend/app/arena/live.py`, `live_plan.py`, `backend/app/risk/arena_live_limits.py` |
| API | `backend/app/api/arena.py` (`/arena/...`) |
| UI | `frontend/src/pages/arena/`, `frontend/src/components/arena/`, `frontend/src/api/arena.ts` |
| Scheduled jobs | `backend/app/core/scheduler.py` (see [Stages](./stages.md#schedule)) |

The original French design documents remain the detailed reference: `docs/04-plan-ai-arena.md` (plan and measurements), `docs/05-ai-arena-de-a-a-z.md` (walkthrough), `tasks/10-ai-arena.md` (task list).
