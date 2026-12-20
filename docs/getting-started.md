# Getting started

This guide takes you from a fresh clone to a running Maz CryptoBot stack in paper mode, then
prepares the data the AI Arena needs. Every command below comes from the `Makefile` or from a
script in `backend/scripts/`.

> Everything runs in **paper / dry-run mode by default**. Live trading is only enabled by a human,
> from the switches of the Configuration page ([ADR-029](./decisions.md)). Nothing in this guide
> turns it on. See [risk-and-safety.md](./risk-and-safety.md) before you even consider it.

## 1. Prerequisites

| Tool | Needed for | Notes |
|---|---|---|
| Docker (OrbStack or Docker Desktop) | `make dev`, `make up` | The only hard requirement to run the full stack ([ADR-016](./decisions.md)). |
| `make` | every entry point | The `Makefile` is the single source of commands. |
| Python 3.12 and [uv](https://docs.astral.sh/uv/) | `make setup`, `make dev-local`, `make test`, scripts on the host | `requires-python = ">=3.12,<3.13"`; uv is the package manager ([ADR-001](./decisions.md)). |
| Node 22 and npm | `make setup`, `make dev-local`, frontend tests | The frontend container uses `node:22-alpine`. |
| TA-Lib (optional) | running Freqtrade natively instead of in Docker | See [Native Freqtrade](#native-freqtrade-optional). |
| macOS (optional) | the Dock launcher (`make dock-app`) | Uses `osacompile`, `codesign` and the Dock preferences. |

The backend pulls a scientific stack (numpy, pandas, vectorbt, torch, transformers,
chronos-forecasting, lightgbm, tirex-ts) for the AI Arena, so the first `uv sync` and the first
Docker build take a while. On Linux, torch comes from the PyTorch CPU index (no CUDA wheels); on
macOS it comes from PyPI.

## 2. Clone and install

```bash
git clone <repo-url> crypto-platform
cd crypto-platform
make setup        # cd backend && uv sync ; cd frontend && npm install ; mkdir -p data/backtests
```

`make setup` is only needed to work on the host (`make dev-local`, `make test`, scripts). The
containers install their own dependencies.

### Optional `.env`

Configuration normally happens in the UI (step 5). A root `.env` file is still supported and is
git-ignored. Docker Compose loads it if present (`required: false`), and the backend reads it
through Pydantic Settings.

```bash
cp .env.example .env    # optional
```

`.env.example` lists every setting with its default (mode, DB path, reference capital, LLM
provider, key and budget, exchange and Revolut X keys, engine URLs, satellite sources, news,
Discord, scheduler switch); optional ones are commented out.
Values saved in the Configuration page take precedence over the environment
([ADR-013](./decisions.md)).

## 3. Run the stack

### Everything in containers: `make dev` (default)

```bash
make dev          # docker compose -f infra/docker-compose.yml up --build (foreground)
```

This builds and starts the Compose project `mazcrypto`:

| Service | Host port | Role |
|---|---|---|
| `control-plane` | 8100 | FastAPI backend and APScheduler jobs (`uvicorn --reload`, code bind-mounted) |
| `frontend` | 5174 | Vite dev server; proxies `/api` to the control plane |
| `hummingbot-api` | 8001 | Hummingbot REST API (core engine for live; tolerated offline in paper) |
| `hummingbot-broker` | none | EMQX MQTT broker used by hummingbot-api |
| `hummingbot-postgres` | none | Postgres used by hummingbot-api |
| `freqtrade` | 8081 | Freqtrade in dry-run (`TrendDonchian`) |

Ports 8100 and 5174 were chosen because 8000 and 5173 are often taken ([ADR-003](./decisions.md)).

Related targets:

```bash
make up           # same stack, detached (up -d --build)
make ps           # container status
make logs         # follow logs (last 100 lines)
make down         # stop and remove the containers
```

Open <http://localhost:5174>.

### Without Docker: `make dev-local`

```bash
make dev-local    # uvicorn app.main:app --reload --port 8100  +  vite on :5174 (Ctrl+C stops both)
```

Hummingbot and Freqtrade are not started in this mode; their engines simply report `offline`.
Do not run `make dev-local` and `make dev` at the same time: they share the ports and the same
SQLite file, `data/platform.db` (see [operations.md](./operations.md#sqlite-wal-caveat)).

### macOS Dock launcher (optional)

```bash
make dock-app
```

This compiles `infra/macos/MazCryptoBot.applescript.in` into `~/Applications/Maz CryptoBot.app`,
applies the icon from `infra/macos/AppIcon.icns`, signs it ad hoc and pins it to the Dock. When
clicked:

- if the frontend already answers on :5174, it opens `http://localhost:5174/revolut-x` without
  touching Docker;
- otherwise it opens Terminal and runs `infra/macos/launch-dev.sh`, which starts OrbStack if Docker
  does not answer (90 s maximum), opens the UI if the containers are already running, and
  otherwise runs `make dev` in the foreground and opens the browser once the frontend responds.

`launch-dev.sh` assumes OrbStack (`open -a OrbStack`); with Docker Desktop, start Docker yourself
before clicking.

## 4. Check that it is alive

```bash
curl -m 10 http://localhost:8100/health
# or through the frontend proxy: curl http://localhost:5174/api/health
```

The response includes `status`, `mode` (`paper` on a fresh install), `exchange`,
`llm_provider`, `llm_available` and `db`. On startup the backend creates `data/platform.db` (SQLite,
WAL mode), applies the saved settings, starts the Discord dispatcher and the scheduler.
`GET /engines/jobs` lists the scheduled jobs and their next run.

## 5. Enter keys in the Configuration page

Open <http://localhost:5174/configuration>. Settings are grouped (capital, LLM provider,
exchange, Revolut X, Hummingbot, Freqtrade, satellite sources, Discord notifications, satellite
wallets) and each group with an external service has a **Test** button.

Nothing is mandatory in paper mode: market data comes from public endpoints.

| Group | When you need it |
|---|---|
| LLM provider (Anthropic or OpenAI) | To enable the support agents (scoring, narration, news watch, post-mortem, AI-Engine). Without a key they run in degraded mode ([ADR-011](./decisions.md), [ADR-014](./decisions.md)). |
| Exchange | Not needed in paper. For live: trade-only key, **withdrawals disabled**. |
| Notifications Discord | Optional channel webhook ([ADR-024](./decisions.md)). |
| Capital | Reference capital of the paper run (10,000 USD) and satellite share (10 %). |
| Revolut X | Only for the Revolut X pages (a real account, see [systems/README.md](./systems/README.md)). |

Where secrets go ([ADR-013](./decisions.md)):

- encrypted with Fernet in `data/secrets.json.enc`;
- the key is generated on first use in `data/.secret-key` (mode 600);
- never in the database, never in git (`data/` is ignored). Back up both files together.

Changing the exchange requires a backend restart (ccxt client and universe).

## 6. First run in paper mode

With the stack running, the scheduler does the work: the core funding-arbitrage paper engine ticks
every 5 minutes, the satellite pipeline sources, filters and executes on its own cadence, the risk
monitor runs every minute, and so on (full list in
[architecture.md](./architecture.md#scheduled-jobs)). Jobs only run while the backend runs, so
keep `make dev` or `make up` alive.

The top bar shows the mode permanently (PAPER / LIVE pill). Leave it on PAPER.

### Historical data and backtests

```bash
make backfill            # 2 years of Bybit funding + 1 h candles, 20 pairs (writes SQLite)
make backtest            # funding-arb report in data/backtests/<run_id>/report.html
make backtest-revolutx   # Revolut X advisor rules on stored spot history
make backtest-autobot    # AutoCryptoBot walk-forward
make ft-download         # Freqtrade data (Docker image freqtradeorg/freqtrade:stable)
make ft-backtest STRATEGY=TrendEmaCross
make ft-walkforward STRATEGY=TrendEmaCross
```

`make backfill` and the backtest targets write to `data/platform.db`. Run them **before** starting
the stack, or inside the container while it runs (see
[operations.md](./operations.md#sqlite-wal-caveat)). Note that `backfill_funding.py` without
`--symbols` recomputes the top 20 and rewrites `data/pairs.json`; the hourly `funding_sync` job is
enough to keep funding up to date ([ADR-037](./decisions.md)).

### Native Freqtrade (optional)

The Freqtrade lab can run without Docker. `scripts/freqtrade_walkforward.py` uses the binary
pointed to by `FREQTRADE_BIN` when set. A typical macOS setup:

```bash
brew install ta-lib
uv venv --python 3.12 <freqtrade-venv>
TA_INCLUDE_PATH=$(brew --prefix ta-lib)/include TA_LIBRARY_PATH=$(brew --prefix ta-lib)/lib \
  uv pip install --python <freqtrade-venv>/bin/python "freqtrade[hyperopt]"
FREQTRADE_BIN=<freqtrade-venv>/bin/freqtrade make ft-walkforward STRATEGY=TrendEmaCross
```

`make ft-download` and `make ft-backtest` always use the Docker image.

## 7. Prepare the AI Arena

The arena reads 1-minute candles, forecasts from a zoo of pre-trained models, and news sentiment
(see [ai-arena/README.md](./ai-arena/README.md) and [ai-arena/model-zoo.md](./ai-arena/model-zoo.md)).
The scripts below write **only numpy files under `data/arena/`** (no SQLite writes), so they can
run on the host while the stack runs. They all resume where they stopped. Run them from
`backend/`; `ARENA_DATA_DIR` or `--data-dir` overrides the data directory.

```bash
cd backend

# 1. 1-minute spot candles of the arena universe (public Bybit, ccxt) -> data/arena/ohlcv
uv run python scripts/backfill_arena_1m.py --days 365

# 2. Model weights from Hugging Face at pinned revisions -> data/arena/models/<name>/
uv run python scripts/arena_models_pull.py
uv run python scripts/arena_models_pull.py --only kronos-mini,chronos-bolt-tiny   # subset
uv run python scripts/arena_models_pull.py --force                                # re-download

# 3. Forecast history of the zoo -> data/arena/signals/<model>/
uv run python scripts/arena_signals.py history --models chronos-bolt-tiny,kronos-mini \
  --workers 4 --threads 1
#    options: --pairs BTC/USDT,ETH/USDT --step 15 --horizon 15 --days 400
#    inference benchmark: uv run python scripts/arena_signals.py bench --models kronos-mini

# 4. CryptoBERT sentiment over the stored news history (reads the DB read-only)
uv run python scripts/arena_sentiment.py
```

Notes:

- Without `--models`, `arena_signals.py history` processes every forecast model of the zoo; without
  `--pairs`, every arena pair.
- With `--workers N`, tasks (model, pair, month) are spread over N processes of `--threads` torch
  threads each. Several single-thread processes are faster than one multi-thread process for
  Kronos.
- These jobs are CPU and memory heavy. Keep them moderate while the stack must stay responsive and
  avoid the nightly arena window (02:15 UTC). See
  [operations.md](./operations.md#heavy-jobs) for the limits used in production.
- The LightGBM model is not downloaded: the nightly run retrains it on our data.
- The 1-minute store is then kept up to date by the `arena_1m` job (every 5 minutes) for pairs
  already backfilled.

Once data is in place, the nightly run (`arena_nightly`, 02:15 UTC by default) evolves the
agents; you can also start a generation from the AI Arena pages.

## 8. Run the tests

```bash
make test         # ruff check + ruff format --check + mypy strict + pytest ; eslint + tsc + vitest
```

Details in [development.md](./development.md#quality-gates).

## Next steps

- [architecture.md](./architecture.md): how the pieces fit together.
- [operations.md](./operations.md): day-to-day running, logs, backups, troubleshooting.
- [development.md](./development.md): conventions and how to contribute.
- [risk-and-safety.md](./risk-and-safety.md): limits, kill switch, live switches.


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
