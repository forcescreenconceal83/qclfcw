# Development

Conventions, quality gates and recipes for changing Maz CryptoBot. Read
[architecture.md](./architecture.md) first, and `CLAUDE.md` at the repository root: it holds the
non-negotiable rules that apply to humans and AI assistants alike.

## Repository layout

```
backend/
  app/
    api/          FastAPI routes
    core/         config, db session, logging, scheduler, secrets, notifications
    engines/      engine adapters (core_paper, Hummingbot, Freqtrade) and AutoCryptoBot engine
    strategies/   pure decision rules
    risk/         global limits, kill switch, monitor, live caps
    reconcile/    declared positions vs exchange
    satellite/    sourcing, hard filters, LLM scoring, execution
    agents/       LLM support agents (watch, explanation, post-mortem, digests, AI-Engine)
    backtest/     funding-arb backtester, other backtests, Freqtrade results
    arena/        AI Arena (genomes, simulation, judge, model zoo, paper and live runners)
    revolutx/     Revolut X client, advisor service, execution
    research/     external data collectors (run as subprocesses)
    jobs/         engine sync, daily PnL, daily summary
    models/       SQLAlchemy models
  scripts/        one-shot scripts (backfills, backtests, arena tools)
  tests/          pytest suite
frontend/
  src/
    pages/        one file per page (+ pages/arena/), tests next to them (*.test.tsx)
    components/   shared components, components/ui/ = hand-written shadcn/ui primitives
    api/          API client and TanStack Query hooks
    lib/          pure helpers (formatting, PnL, settings)
    content/guide/  in-app user guide (Markdown)
infra/            docker-compose.yml, control-plane Dockerfile, Hummingbot and Freqtrade configs, macOS launcher
tasks/            ordered backlog, one file per phase, and STATUS.md
docs/             specs, ADRs (decisions.md) and this documentation
```

## Conventions

### Language

- Code and identifiers are in **English**.
- Comments, docstrings, UI text, log messages shown to users, the in-app guide, the specs and the
  ADRs were written in **French**, which is the project convention in `CLAUDE.md`. Keep new
  comments and UI text consistent with the surrounding code. This `docs/` set of English pages is
  the entry point for readers who do not read French.
- Never use the em dash character (U+2014) in code, comments, docs or UI (rule 7 of `CLAUDE.md`).

### Design rules

These come from `CLAUDE.md` and are enforced in review:

1. Paper / dry-run by default. Live is enabled only by a human through the Configuration switches
   ([ADR-029](./decisions.md)). Code must never flip it.
2. Exchange keys are trade-only with withdrawals disabled, never stored in the database and never
   committed. They are entered in the UI and encrypted in `data/secrets.json.enc`
   ([ADR-013](./decisions.md)).
3. Every position stores its decision inputs in `inputs_json`. No inputs, no position.
4. Every LLM call is logged in `llm_calls` (model, cost, response), through `agents/base.py`.
5. Strategies are pure functions `(state, portfolio, params) -> signals`, with no I/O.
6. Fees and slippage are included in every PnL and every backtest.
7. No LLM calls in `strategies/`, `risk/` or `engines/`.

Other conventions:

- Configuration goes through Pydantic Settings (`core/config.py`); every strategy parameter is
  versioned in the `strategy_params` table.
- Logging goes through structlog (`core/logging.py`) as JSON; `print` is forbidden (ruff rule
  `T20`, allowed only in `scripts/`).
- Datetimes are always timezone-aware UTC (`UtcDateTime` column type, [ADR-009](./decisions.md)).
- Adding a column: change the model and restart; `core/migrate.py` adds missing columns.
  Destructive migrations are manual and documented in an ADR.
- Risk thresholds in `risk/limits.py` are never changed without an ADR.

### Commits

[Conventional commits](https://www.conventionalcommits.org/), with a scope, one commit per task of
`tasks/`. Examples from the history: `feat(arena): ...`, `feat(ui): ...`, `test(arena): ...`,
`docs(arena): ...`, `chore(tasks): ...`.

## Quality gates

```bash
make test           # test-backend + test-frontend
make test-backend   # ruff check . ; ruff format --check . ; mypy ; pytest -q
make test-frontend  # npm run lint (eslint) ; npm run typecheck (tsc -b) ; npm test (vitest run)
make lint           # ruff, ruff format check, mypy, eslint, tsc (no tests)
```

| Tool | Configuration |
|---|---|
| ruff | `backend/pyproject.toml`: line length 100, target py312, rules `E F I B UP W N SIM T20`. Vendored code in `app/arena/models/vendor/` (Kronos, MIT) is excluded. |
| mypy | `strict = true` with the pydantic plugin, over `app`, `scripts` and `tests`; vendored code skipped. |
| pytest | `backend/tests/`, `asyncio_mode = "auto"`. Tests run against an in-memory SQLite with the scheduler disabled and LLM keys emptied (`tests/conftest.py`). |
| eslint, tsc | `frontend/`, `npm run lint` and `npm run typecheck`. |
| vitest | jsdom environment, setup in `frontend/src/test/setup.ts`. |
| prettier | `npm run format` / `npm run format:check` (not part of `make test`). |

Tests that load the real model weights of the arena zoo are marked `models` and skipped by default:

```bash
cd backend && uv run pytest -m models   # needs the weights in data/arena/models/
```

The container image is built without dev dependencies, so run the test suite on the host
(`make setup` first).

### Tests first

Write the tests before the feature for `strategies/`, `risk/`, `satellite/filters`, and
`backtest/`. The same discipline has been applied to the pure parts of the arena (genome, bricks,
simulator, judge, live plan, live limits) and of AutoCryptoBot.

## Recipes

### Add a strategy

1. Write the tests first in `backend/tests/test_strategy_<name>.py`.
2. Create `backend/app/strategies/<name>.py` as pure code:
   - a Pydantic `Params` model holding every threshold **including fees and slippage**;
   - frozen dataclasses for the market state, the portfolio and the signals;
   - an `evaluate(state, portfolio, params) -> list[Signal]` style function with no I/O, no clock
     reads (pass `now` in) and no LLM.
3. Version the defaults in `strategy_params`: load them with
   `engines.registry.active_params(session, "<engine>", Params().model_dump())`, which creates
   version 1 if absent.
4. Use the **same** function in the backtest (`app/backtest/`, plus a script in `backend/scripts/`
   and a `make` target if useful) and in the engine that executes it.
5. When the engine opens a position, store everything the rule saw in `inputs_json`.
6. Record the verdict of the backtest in an ADR before any promotion.

Freqtrade lab strategies are different: they live in `infra/freqtrade/user_data/strategies/`,
stay in dry-run and are judged with `make ft-walkforward STRATEGY=<Name>`
([ADR-012](./decisions.md)).

### Add an engine adapter

1. Write an ADR if the engine changes the architecture (new container, new venue).
2. Create `backend/app/engines/<name>.py` with a class implementing `Engine`
   (`engines/base.py`): `status()`, `positions()`, `pnl()`, `start()`, `stop()`, and optionally
   `reduce_short()` and `close_position()`.
3. Tolerate the engine being absent: return `status="offline"` rather than raising, as the
   Hummingbot adapter does.
4. Every `EnginePosition` must carry `inputs`; `sync_engines` skips positions without them.
5. Add a `build_<name>()` function to `engines/registry.py`. If the engine runs as an external
   container, add it to `external_engines()`: the `sync_engines`, `pnl_daily` and `risk_monitor` jobs
   then pick it up.
6. Reconciliation compares every engine in the `engines` table with the exchange, except the names
   listed in `reconcile/job.py::PAPER_ENGINES`. Add a paper-only engine there.
7. If it is a container, add the service to `infra/docker-compose.yml` and its settings to
   `core/config.py` and `core/settings_registry.py` (Configuration page).
8. No LLM calls anywhere in `engines/`.

### Add a model to the arena zoo

The zoo, its anti-leak rule (training cutoff) and the activation and retirement rules are described
in [ai-arena/model-zoo.md](./ai-arena/model-zoo.md). The code path:

1. Write an ADR (model choice, license, measured inference cost, training cutoff and its source),
   as [ADR-039](./decisions.md) did for TiRex. Add any new dependency to
   `backend/pyproject.toml` and note it in the ADR.
2. `app/arena/models/weights.py`: add a `WeightSpec` with the Hugging Face repo, a **pinned
   commit revision**, the local folder name, the license and, if needed, `allow_patterns` and a
   `marker` file.
3. `app/arena/models/registry.py`: add a `ModelInfo` to `MODELS` with its `key`, `family`, `kind`
   (`forecast` or `sentiment`), `TrainingCutoff` (date, source text, and kind `documented`,
   `upper_bound`, `unknown` or `walk_forward`), `weight_repos`, `context_len`, `bar_min` and
   `default_status` (`candidate` for a new model). Any later change to a cutoff date needs a note
   in `docs/decisions.md`.
4. Implement the adapter in `app/arena/models/<family>.py`: subclass `ForecastModel`
   (`predict_returns(windows, horizon_min) -> list[float]`) or `SentimentModel`
   (`score(texts) -> list[float]`) from `arena/models/base.py`. Import torch inside the adapter
   only, so the registry stays importable without it. Wire the family in `load_forecast_model()`
   or `load_sentiment_model()`.
5. Tests: unit tests that run without weights, plus real-weight tests marked `models`.
6. Download the weights and compute the forecast history:

   ```bash
   cd backend
   uv run python scripts/arena_models_pull.py --only <local-folder>
   uv run python scripts/arena_signals.py history --models <key> --workers 4 --threads 1
   ```

   In the running container, follow the limits in [operations.md](./operations.md#heavy-jobs).
7. `sync_registry()` creates the `arena_models` row with `default_status`. The status kept in the
   database (`candidate`, `active`, `retired`) is what the arena uses from then on.

### Add a scheduled job

Add a `job_<name>()` function and an `add_job(...)` line in `core/scheduler.py` with a stable `id`
and `max_instances=1`. Open a session with `session_scope()` inside the job, keep it idempotent, and
move anything slow or memory-hungry to a subprocess (see `research/cli.py`). Update the job table
in [architecture.md](./architecture.md#scheduled-jobs).

## Architecture decisions (ADRs)

`docs/decisions.md` is the decision log. When a decision is not covered by the spec
(`docs/02-spec-open-source.md`), write the ADR **before** implementing. Format (`ADR-000`
template): date, context, decision, consequences, numbered sequentially. ADRs are also required
to:

- change a risk threshold in `risk/limits.py` or any hard-coded cap;
- add a dependency;
- change a model's training cutoff date in the arena zoo;
- perform a destructive database migration.

### Dependency rule

No dependency is added without a note in `docs/decisions.md` explaining why (see
[ADR-004](./decisions.md), [ADR-039](./decisions.md)). Python dependencies go in
`backend/pyproject.toml` and are locked in `backend/uv.lock` (`uv add <pkg>`); frontend
dependencies in `frontend/package.json`. Rebuild the image afterwards.

## Backlog: `tasks/` and `tasks/STATUS.md`

`tasks/` holds the ordered backlog, one file per phase (`00-bootstrap.md` to `10-ai-arena.md`).
Each phase lists its tasks and its end-of-phase criteria ("Fin de phase").

- Work through `tasks/` in numerical order; do not start a phase before the previous one meets
  its end criteria.
- Update `tasks/STATUS.md` every time a task is done (status table and phase notes).
- One conventional commit per task.

## Working with an AI coding assistant

The repository is set up for AI-assisted development. `CLAUDE.md` at the repository root
is the assistant's instruction file and the authoritative rule set: product name, the
non-negotiable rules, stack, structure, conventions, commands, work order, and an explicit list
of things the assistant never does:

- enable live mode (or any live switch);
- change risk thresholds in `risk/limits.py` without an ADR;
- add an LLM call in `strategies/`, `risk/` or `engines/`;
- commit a secret, a key or a `.env` file.

Operational caveats also apply to assistants working on a machine where the stack runs: no
database writes from the host while the container runs, and no edits under `backend/app` during
an arena run (see [operations.md](./operations.md)). The BMAD workflow used for planning is
described in [bmad.md](./bmad.md).

## Contributing

Contributions are welcome. Because this software can place real orders once a human enables it,
safety rules come first.

The project is under the [PolyForm Strict License 1.0.0](../LICENSE): forking on GitHub is fine for
proposing changes through a pull request, but the license does not allow publishing modified
versions or reusing the code elsewhere. By opening a pull request you agree that the owner may
include your contribution in the project under its license.

### Before you start

- Read `CLAUDE.md`, [architecture.md](./architecture.md) and the relevant ADRs.
- For anything beyond a small fix, open an issue describing the change. If it involves an
  architecture choice, propose the ADR text in the issue.

### Workflow

1. Fork the repository and create a branch from `main`.
2. `make setup`, then write tests first for strategies, risk, satellite filters and backtests.
3. Implement the change following the conventions above.
4. Run `make test` until it is green.
5. Add or update the ADR in `docs/decisions.md`, `tasks/STATUS.md` if a task is completed, and the
   docs.
6. Commit with conventional commit messages, one commit per task.
7. Open a pull request explaining what changes, why, and how it was tested (including backtest
   results for strategy changes, with fees and slippage).

### What will not be merged

- Anything that enables live trading by default, bypasses a live switch or its confirmation, or
  raises a hard-coded budget cap.
- LLM calls inside `strategies/`, `risk/` or `engines/`, or LLM calls that bypass `llm_calls`
  logging.
- Positions or orders created without their decision inputs.
- PnL or backtests computed without fees and slippage.
- Secrets, keys, `.env` files or anything from `data/`.
- New dependencies without an ADR note.

### Security

Never paste API keys, webhook URLs or private keys in issues, pull requests or logs. Exchange keys
must be trade-only with withdrawals disabled. The dashboard has no built-in authentication and
must never be exposed to the Internet without an authenticated reverse proxy
([ADR-013](./decisions.md)). See [risk-and-safety.md](./risk-and-safety.md).


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
