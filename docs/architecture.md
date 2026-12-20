# Architecture

Maz CryptoBot reuses open-source execution engines (Hummingbot, Freqtrade) and concentrates the
home-made code in a **control plane**: a FastAPI + SQLAlchemy + SQLite backend with an in-process
APScheduler, and a React frontend. The control plane aggregates the engines, enforces global risk,
runs the satellite pipeline, the Revolut X advisor, AutoCryptoBot and the AI Arena, and explains
every decision.

The reference specification is `docs/02-spec-open-source.md` (French). Architecture decisions
taken since then are recorded in [decisions.md](./decisions.md). When this page and the code
disagree, the code wins. Per-system details live in [systems/README.md](./systems/README.md) and
[ai-arena/README.md](./ai-arena/README.md).

## Containers and external services

`make dev` starts the Docker Compose project `mazcrypto` defined in `infra/docker-compose.yml`
([ADR-016](./decisions.md)). Everything persistent lives in the bind-mounted `data/` directory.

```mermaid
flowchart LR
    browser["Browser"] --> fe["frontend<br/>Vite dev server :5174"]
    fe -->|"/api proxy"| api

    subgraph cp["control-plane container :8100"]
        api["FastAPI routes"]
        sched["APScheduler jobs"]
        sub["subprocesses<br/>(research collectors)"]
        scr["backend/scripts<br/>(one-shot, manual)"]
    end

    subgraph data["data/ (bind mount)"]
        db[("platform.db<br/>SQLite WAL")]
        sec["secrets.json.enc<br/>+ .secret-key"]
        files["arena/ numpy store,<br/>backtests/, pairs.json"]
    end

    subgraph hb["Hummingbot"]
        hbapi["hummingbot-api :8001"]
        hbmq["hummingbot-broker<br/>(EMQX)"]
        hbpg[("hummingbot-postgres")]
    end
    ft["freqtrade dry-run :8081"]

    api --- db
    sched --- db
    api --- sec
    sched --- files
    sched -->|"REST"| hbapi
    sched -->|"REST, read-only"| ft
    hbapi --- hbmq
    hbapi --- hbpg

    sched -->|"ccxt, public data"| bybit["Bybit<br/>(EXCHANGE, default)"]
    sched -->|"httpx, signed"| revx["Revolut X API"]
    sched -->|"httpx"| pub["Public sources<br/>DexScreener, GoPlus, CoinGecko,<br/>CryptoPanic, DefiLlama,<br/>exchange announcements"]
    sched -->|"webhook"| discord["Discord"]
    sched -->|"LLM agents"| llm["Anthropic API<br/>(or OpenAI)"]
    sched --> sub
    sub -->|"httpx"| pub
    scr -->|"model weights"| hf["Hugging Face"]
    scr --- files
```

| Component | Technology | Notes |
|---|---|---|
| `control-plane` | Python 3.12, FastAPI, SQLAlchemy 2, Pydantic 2, APScheduler 3, uvicorn `--reload` | Image `infra/control-plane/Dockerfile` (python:3.12-slim + uv + libgomp1 for LightGBM). `backend/app`, `backend/scripts` and `data/` are bind-mounted; the repo root is mounted read-only at `/srv/host`. |
| `frontend` | React 19, TypeScript, Vite, TanStack Query, Tailwind v4, hand-written shadcn/ui components ([ADR-002](./decisions.md)), Recharts | Runs the Vite dev server in `node:22-alpine`; `/api/*` is proxied to the control plane with the prefix stripped ([ADR-003](./decisions.md)). |
| `hummingbot-api` + broker + postgres | Hummingbot | Core funding-arb engine **for live**. In paper, the core runs inside the control plane as `core_paper` because Hummingbot has no native paper mode for perpetuals ([ADR-007](./decisions.md)). |
| `freqtrade` | Freqtrade | Strategy lab, dry-run forced; the adapter is read-only and reports `error` if `dry_run` is false. |
| SQLite | `data/platform.db`, WAL mode, `busy_timeout=5000` | Single file shared by the API and the scheduler. |
| Exchanges | ccxt for the configured `EXCHANGE` (Bybit by default, [ADR-006](./decisions.md)); a signed httpx client for Revolut X ([ADR-018](./decisions.md)) | Bybit is used for public market data; live trading on Bybit is not available to French residents ([ADR-017](./decisions.md)). |
| Discord | Channel webhook, outbound only | No inbound command can steer trading ([ADR-024](./decisions.md)). |
| LLM | Anthropic (default) or OpenAI ([ADR-014](./decisions.md)) | Support agents only, every call logged in `llm_calls` with a daily budget ([ADR-011](./decisions.md)). |

Heavy collectors (DefiLlama, CoinGecko, DexScreener assets; news) run in a separate Python process
(`python -m app.research.cli`) so they do not freeze the API ([ADR-023](./decisions.md)).

## Backend package map

```mermaid
flowchart TD
    main["app/main.py<br/>FastAPI app + lifespan"] --> api
    main --> core

    api["api/<br/>HTTP routes"] --> engines
    api --> risk
    api --> satellite
    api --> arena
    api --> revolutx
    api --> backtest
    api --> agents

    core["core/<br/>config, db, logging, scheduler,<br/>secrets, notify, exchange"] --> jobs["jobs/<br/>sync, pnl, daily summary"]
    core --> engines
    core --> reconcile
    core --> satellite
    core --> agents
    core --> arena
    core --> revolutx

    engines["engines/<br/>adapters: core_paper, hummingbot,<br/>freqtrade, autobot"] --> strategies["strategies/<br/>pure rules"]
    engines --> risk["risk/<br/>limits, kill switch, monitor"]
    satellite["satellite/<br/>sourcing, filters, scoring,<br/>executor"] --> agents
    reconcile["reconcile/<br/>declared vs exchange"] --> risk
    agents["agents/<br/>LLM support agents"] --> llm(["llm_calls"])
    backtest["backtest/<br/>funding arb, advisor, autobot,<br/>Freqtrade results"] --> strategies
    revolutx["revolutx/<br/>client, advisor service,<br/>execution"] --> strategies
    arena["arena/<br/>genomes, simulation, judge,<br/>model zoo, paper, live"] --> risk
    research["research/<br/>external data collectors"] --> agents

    models["models/<br/>SQLAlchemy tables"]
```

| Package | Responsibility |
|---|---|
| `api/` | FastAPI routers: `/health`, `/portfolio`, `/engines`, `/pnl/daily`, `/positions`, `/risk`, `/journal`, `/backtests`, `/candidates`, `/satellite`, `/postmortems`, `/settings`, `/revolutx`, `/news`, `/autobot`, `/arena`. |
| `core/` | Settings (`config.py`), SQLite engine and sessions (`db.py`), lightweight migrations (`migrate.py`), structlog (`logging.py`), the scheduler, the encrypted secret store (`secrets.py`), the settings registry behind the Configuration page, Discord notifications (`notify.py`), the ccxt factory (`exchange.py`), hourly funding sync (`funding.py`). |
| `engines/` | The common `Engine` interface and its adapters, the paper broker, ccxt market data, the AutoCryptoBot engine (`autobot.py`, `autobot_live.py`). No LLM calls. |
| `strategies/` | Pure decision functions: funding arbitrage, Revolut X spot advisor, AutoCryptoBot policy, speculative opportunities, indicators. No I/O. |
| `risk/` | Global limits (`limits.py`), persistent kill switch, the 1-minute monitor, risk events, AutoCryptoBot and arena live limits. No LLM calls. |
| `reconcile/` | Compares positions declared in the DB with the exchange; a mismatch writes a critical risk event and stops the engine. |
| `satellite/` | New-token pipeline: sourcing, enrichment, hard filters, LLM scoring, pure entry/exit rules, paper executor. |
| `agents/` | LLM support agents (explanation, news watch, post-mortem, news digest, AutoCryptoBot outlook, opportunity study, arena AI-Engine) on top of a logged, budgeted client (`base.py`). |
| `backtest/` | Funding-arb backtester, advisor and AutoCryptoBot backtests, Freqtrade result reader, HTML reports. |
| `arena/` | AI Arena: genomes and bricks, vectorbt fast pass and fine simulator, judge, nightly run, model zoo (`arena/models/`), stage 2 paper runner, stage 3 live runner. |
| `revolutx/` | Revolut X client (Ed25519 signatures), advisor service, alerts, PnL, human-confirmed execution ([ADR-021](./decisions.md)). |
| `research/` | External data collectors run as subprocesses (assets, news). |
| `jobs/` | Engine sync, daily PnL, daily Discord summary. |
| `models/` | SQLAlchemy models (see [Data model](#data-model)). |

## A decision, end to end

The core funding-arbitrage paper engine is the reference path. Every other system follows the same
shape: pure rule, risk gate, execution, journal with inputs, reconciliation and monitoring.

```mermaid
sequenceDiagram
    participant S as Scheduler
    participant E as CorePaperEngine
    participant M as MarketData (ccxt)
    participant R as strategies.funding_arb
    participant K as risk.killswitch
    participant B as PaperBroker
    participant DB as SQLite
    participant A as Explanation agent
    participant Q as Reconcile and risk monitor
    participant D as Discord

    S->>E: core_paper_tick (every 5 min)
    E->>M: funding history and prices
    E->>DB: accrue funding, store marks
    E->>R: evaluate(snapshots, portfolio, params)
    R-->>E: signals (enter / exit, reason, metrics)
    E->>K: entries_allowed?
    K-->>E: false if kill switch active
    E->>B: execute legs (fees + slippage)
    B->>DB: insert orders
    E->>DB: insert position with inputs_json
    S->>A: explications (every 10 min)
    A->>DB: narration + llm_calls row
    S->>Q: reconcile (5 min), risk_monitor (1 min)
    Q->>DB: risk_events, kill switch state
    Q->>D: notify if severity >= warning
```

1. **Signal**: the engine builds an immutable snapshot (funding window, spot and perp prices) and a
   portfolio, then calls the pure rule `evaluate(snapshots, portfolio, params)`.
2. **Risk**: exits always go through; entries are blocked while the kill switch is active.
3. **Engine and order**: the paper broker simulates each leg with fees and slippage and journals it
   in `orders`. In live, Hummingbot executes and the `sync_engines` job imports its positions.
4. **Position with inputs**: the position row stores `inputs_json` (rule, reason, metrics,
   parameters, funding window, prices, timestamp).
5. **Reconcile**: every 5 minutes, live engines' declared positions are compared to the exchange
   (paper engines are skipped). A mismatch writes a critical `reconcile_mismatch` event and stops
   the engine.
6. **Journal and monitoring**: the risk monitor checks daily drawdown, liquidation distance and the
   satellite window loss; risk events of severity warning or above are sent to Discord. The
   explanation agent narrates entries and exits from `inputs_json` only.

## Core abstractions

### Engine adapter interface

`backend/app/engines/base.py` defines the contract every execution engine implements:

| Method | Returns | Purpose |
|---|---|---|
| `status()` | `EngineStatus` (`name`, `mode`, `status`: running / stopped / offline / error / unknown, `last_seen`, `details`) | Health and mode. |
| `positions()` | `list[EnginePosition]` (pair, strategy, side, qty, prices, notional, PnL, funding, fees, `inputs`, `liq_distance`) | Declared open positions. |
| `pnl()` | `EnginePnl` (realized, unrealized, fees, funding, exposure, equity, initial capital) | Aggregated PnL. |
| `start()` / `stop()` | none | Lifecycle, exposed by `POST /engines/{name}/start` and `/stop`. |
| `reduce_short(pair, fraction)` | none | Optional risk action (liquidation distance); default raises `NotImplementedError`. |
| `close_position(external_id, reason)` | none | Optional; default raises `NotImplementedError`. |

Implementations: `CorePaperEngine` (`core_paper`), `HummingbotEngine`, `FreqtradeEngine`
(read-only) and `SatelliteEngine`. `engines/registry.py` builds them from settings;
`external_engines()` returns the container engines that the `sync_engines` job mirrors into the
`engines` and `positions` tables. AutoCryptoBot and the arena runners have their own books and
tables and do not implement `Engine`.

### Pure strategies

Strategies are pure functions `(state, portfolio, params) -> signals` with no I/O (rule 5 of
`CLAUDE.md`). For funding arbitrage (`strategies/funding_arb.py`):

- `FundingArbParams` (Pydantic) holds every threshold, fee and slippage value;
- `PairSnapshot`, `OpenPosition` and `Portfolio` are frozen dataclasses;
- `evaluate(...)` returns `Signal` objects (`action`, `pair`, `reason`, `metrics`, `notional`).

The same functions drive the backtest and the engine, so paper results are comparable with the
backtest ([ADR-007](./decisions.md)). Strategy parameters are versioned in `strategy_params`
(one active version per engine; `active_params()` creates version 1 from defaults). Risk limits are
versioned the same way under engine `risk`. Other pure rule modules: `strategies/spot_advisor.py`,
`strategies/autobot.py`, `strategies/opportunities.py`, `satellite/filters.py`,
`satellite/rules.py`, `arena/live_plan.py`, and the checks in `risk/`.

### `inputs_json`: no inputs, no position

Every position stores what the rule saw when it decided (rule 3 of `CLAUDE.md`). `positions.inputs_json`
is non-nullable, and `sync_engines` skips (with a `position_without_inputs_skipped` warning) any
external position declared without inputs. The arena and AutoCryptoBot order tables carry their
own inputs columns. Agents explain decisions from these inputs and are told never to invent any
([ADR-011](./decisions.md)).

### Where LLMs are allowed

LLM calls live in `agents/` (and the satellite scoring step), go through `agents/base.py`, are logged
in `llm_calls` (model, tokens, cost, raw response, error) and stop at the daily budget. They are
never made from `strategies/`, `risk/` or `engines/`. Where an AI opinion feeds a system
(AutoCryptoBot convictions, satellite scores, AI-Engine hypotheses for the arena), it is produced
by an agent, stored, then read by pure code.

## Data model

Tables are created by `Base.metadata.create_all` at startup; `core/migrate.py` adds missing columns
automatically, and destructive migrations are manual and documented ([ADR-009](./decisions.md)).
Every datetime column uses the `UtcDateTime` type. Tables beyond the spec extract are listed in
[ADR-005](./decisions.md).

```mermaid
erDiagram
    ENGINES ||--o{ POSITIONS : "engine name"
    POSITIONS ||--o{ ORDERS : "position_id"
    ENGINES ||--o{ PNL_DAILY : "engine, date"
    ENGINES ||--o{ STRATEGY_PARAMS : "versioned params"
    ENGINES ||--o{ RISK_EVENTS : "engine"
    POSITIONS {
        int id
        string engine
        string strategy
        string pair
        string status
        text inputs_json
        text state_json
        float pnl_net
    }
    ORDERS {
        int id
        string engine
        int position_id
        string side
        float qty
        float fill_price
        float fees
    }
    LLM_CALLS {
        int id
        string agent
        string model
        float cost_usd
        text response_json
    }
```

Relationships are logical (by engine name or id): the models declare no foreign-key constraints.

| Domain | Tables |
|---|---|
| Execution and portfolio | `engines`, `positions`, `orders`, `pnl_daily`, `strategy_params` |
| Risk and journal | `risk_events`, `risk_state` (single row: kill switch, day-start equity), `llm_calls`, `postmortems`, `backtest_runs` |
| Market data and news | `funding_rates`, `ohlcv` (keyed by exchange, pair, ts), `news`, `news_digests` |
| Satellite | `candidates` (one row per chain and contract, with status from `sourced` to `closed`) |
| Research | `exchange_markets_seen`, `research_asset_data` |
| Revolut X | `revolutx_orders`, `revolutx_transactions`, `revolutx_snapshots`, `revolutx_candles`, `revolutx_candle_ranges`, `revolutx_executions`, `revolutx_explanations`, `revolutx_sync`, `asset_sentiment`, `opportunity_studies` |
| AutoCryptoBot | `autobot_runs`, `autobot_books`, `autobot_positions`, `autobot_orders`, `autobot_decisions`, `autobot_ai_views` |
| AI Arena | `arena_genomes`, `arena_generations`, `arena_results`, `arena_vault_uses`, `arena_stage`, `arena_models`, `arena_hypotheses`, `arena_ai_reviews`, stage 2 `arena_paper_books` / `arena_paper_orders` / `arena_paper_fills`, stage 3 `arena_live_runs` / `arena_live_books` / `arena_live_positions` / `arena_live_orders` |

Not in SQLite: 1-minute candles, model forecasts and sentiment series (numpy files under
`data/arena/`), model weights (`data/arena/models/`), backtest reports (`data/backtests/`), the
trading universe (`data/pairs.json`) and secrets (`data/secrets.json.enc`). See
[operations.md](./operations.md#the-data-directory).

## Scheduled jobs

`core/scheduler.py` builds one `BackgroundScheduler` (UTC) inside the backend process. Every job
opens its own session, runs with `max_instances=1` and is idempotent. Three consecutive failures of
a job send an `ops` Discord alert. Set `SCHEDULER_ENABLED=false` to disable the scheduler (tests,
scripts). `GET /engines/jobs` lists jobs with their next run.

| Job id | Schedule (UTC) | Purpose |
|---|---|---|
| `sync_engines` | every 1 min | Mirror status and positions of external engines (Hummingbot, Freqtrade) into the DB. |
| `core_paper_tick` | every 5 min | Funding accrual, funding-arb rules and paper execution for `core_paper`. |
| `reconcile` | every 5 min | Declared positions vs exchange for live engines; mismatch stops the engine. |
| `pnl_daily` | every 1 h | Upsert daily PnL per engine with the BTC hold reference. |
| `risk_monitor` | every 1 min | Daily drawdown (kill switch), liquidation distance (reduce short), satellite window loss (stop). |
| `satellite_sourcing` | every 6 h | Source new tokens (DexScreener, CoinGecko, exchange announcements, CryptoPanic). |
| `satellite_filters` | every 1 h | Hard filters, then LLM scoring of the candidates that passed. |
| `satellite_execution` | every 5 min | Approval expiry, approved entries, exits of the satellite paper engine. |
| `revolutx` | every 30 min | Revolut X sync and advisor computation (no-op if not configured). |
| `news` | every 1 h | Collect news in a subprocess, LLM sentiment scoring, opportunity study (12 h minimum between studies). |
| `research_assets` | every 12 h, first run 10 min after start | DefiLlama, CoinGecko and DexScreener asset data in a subprocess. |
| `explications` | every 10 min | Narrate newly opened and closed positions. |
| `daily_summary` | every 1 min (checks the time) | Daily Discord summary at the configured Paris time (20:00 by default). |
| `news_digest_morning` | every 1 min (checks the time) | Morning AI news digest at the configured Paris time (07:00 by default). |
| `news_digest` | every 6 h | AI news digest ([ADR-027](./decisions.md)). |
| `autobot_hourly` | cron, minute 2 of every hour | AutoCryptoBot full cycle after each hourly close (only with an active run). |
| `autobot_stops` | every 5 min | AutoCryptoBot stops. |
| `autobot_outlook` | every 4 h | AutoCryptoBot AI convictions, only with an active run. |
| `arena_1m` | every 5 min | Latest 1-minute candles of the arena pairs (numpy store). |
| `funding_sync` | cron, minute 7 of every hour | Funding rates of the perps in `data/pairs.json` ([ADR-037](./decisions.md)). |
| `arena_nightly` | cron 02:15 (configurable in the arena settings) | Stage 1 generation rounds (fast pass, fine pass, judge, promotion), up to `rounds_per_day` rounds ([ADR-033](./decisions.md)). |
| `arena_forecasts` | cron, minutes 3, 18, 33, 48 | Live forecast of every active zoo model. |
| `arena_paper` | every 5 min | Stage 2 paper runner (replays minutes since the last pass). |
| `arena_live` | cron, minutes 1-59/5 | Stage 3 live runner; idle until the "Live AI Arena" switch is on ([ADR-041](./decisions.md)). |
| `arena_promotion` | cron, Monday 03:00 | Weekly stage 2 review; may promote one agent to stage 3 if a live run is active. |
| `arena_demotions` | cron, daily 03:30 | Daily stage 2 demotions (drawdown, net failure, expiry). |
| `arena_sentiment` | cron, minute 40 of every hour | CryptoBERT sentiment of news received since the last pass. |
| `veille` | cron, daily 06:30 | News watch agent: sentiment export (`sentiment.csv`) and ops alerts. |
| `postmortem` | cron, Monday 07:00 | Weekly post-mortem report (never applied automatically). |

Arena jobs that need numpy or torch log an `arena_*_unavailable` warning and skip if the image lacks
them.

## Configuration and secrets

- `core/config.py` (Pydantic Settings) reads the environment and the optional root `.env`.
- At startup, `core/secrets.py` decrypts `data/secrets.json.enc` and applies its values over the
  settings; the Configuration page writes to the same store and resets cached clients on save
  ([ADR-013](./decisions.md)).
- The live flag `live_trading` is persisted in that store and toggled only from the Configuration
  page with a confirmation phrase ([ADR-029](./decisions.md)). AutoCryptoBot and the arena stage 3
  have their own switches and hard-coded 200 EUR budget caps ([ADR-030](./decisions.md),
  [ADR-041](./decisions.md)). See [risk-and-safety.md](./risk-and-safety.md).


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
