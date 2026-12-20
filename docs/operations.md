# Operations

How to run Maz CryptoBot day to day: what runs on its own, where the logs and data are, how to
back up, and how to keep the stack responsive. Commands assume the default container setup
(`make dev` or `make up`, see [getting-started.md](./getting-started.md)); the backend container is
named `control-plane`, its code lives in `/srv/backend` and `data/` is mounted at `/srv/data`.

## What runs on its own

All periodic work runs in the APScheduler instance inside the backend process. The full list with
schedules is in [architecture.md](./architecture.md#scheduled-jobs). In short:

| Cadence | Jobs |
|---|---|
| Every minute | engine sync, risk monitor, checks for the daily summary and morning digest times |
| Every 5 minutes | core paper tick, reconciliation, satellite execution, AutoCryptoBot stops, arena 1-minute candles, arena stage 2 paper runner, arena stage 3 live runner (idle while its switch is off) |
| Every 10 to 30 minutes | position narrations (10 min), arena live forecasts (every 15 min), Revolut X sync (30 min) |
| Hourly | daily PnL, satellite filters and scoring, news, AutoCryptoBot cycle (minute 2), funding sync (minute 7), arena sentiment (minute 40) |
| Every 4 to 12 hours | AutoCryptoBot outlook (4 h), satellite sourcing and news digest (6 h), research assets (12 h) |
| Daily (UTC) | **arena nightly run 02:15**, arena demotions 03:30, news watch 06:30 |
| Weekly (UTC) | arena promotion review Monday 03:00, post-mortem Monday 07:00 |
| Paris time | Discord daily summary (20:00 by default), morning news digest (07:00 by default) |

Jobs only run while the backend runs. `GET /engines/jobs` returns each job id and its next run.

### The nightly arena run

`arena_nightly` starts at **02:15 UTC** by default. The time is part of the arena settings
(versioned, editable from the AI Arena settings page) and is applied at startup and on save. The job
runs successive stage 1 rounds until `rounds_per_day` is reached (default 10 rounds, population
5,000 agents, [ADR-033](./decisions.md), [ADR-035](./decisions.md)). Each round runs the vectorbt
fast pass, the fine simulator, the judge and promotions, then the AI-Engine. Expect the run to
take tens of minutes and several GB of RAM per round.

- A generation can also be started from the UI (`POST /arena/generations/run`).
- A generation interrupted mid-round (process restart) stays `running` until `stale_after_h`
  (6 hours) and is then picked up again.
- The stage 2 weekly review follows on Monday at 03:00 UTC and demotions run daily at 03:30 UTC.
- The run idles with a warning if numpy, pandas or vectorbt are missing, or with fewer than 5 pairs
  of 1-minute data.

Details of the stages: [ai-arena/stages.md](./ai-arena/stages.md).

## Logs

The backend logs JSON lines through structlog on stdout (never `print`): ISO UTC timestamp, level,
event name and the job's report fields. Uvicorn's own lines are plain text. The level comes from
`LOG_LEVEL` (default `INFO`).

```bash
make logs                                   # all services, follow, last 100 lines
docker logs -f --tail 200 control-plane     # backend only
docker logs control-plane 2>&1 | grep '^{' | jq 'select(.event == "arena_nightly")'
docker logs control-plane 2>&1 | grep -E '"job_failed"|missed by'
```

Useful event names: `startup`, `scheduler_started`, `core_paper_tick`, `risk_monitor`,
`reconcile`, `risk_event`, `job_failed`, `arena_nightly`, `arena_paper`, `arena_live`,
`arena_forecasts`, `secrets_unreadable`. Scripts in `backend/scripts/` log JSON events too
(`arena_signals_*`, `arena_1m_*`, `arena_nightly_*`).

Other logs:

- Freqtrade: `infra/freqtrade/user_data/logs/freqtrade.log`.
- The journal pages of the UI read `orders`, `risk_events` and `llm_calls` from the database.

## The data directory

`data/` holds all runtime state. It is entirely git-ignored (`.gitignore` lists `data/`, `*.db`,
`*.db-wal`, `*.db-shm`).

| Path | Kind | Content |
|---|---|---|
| `platform.db`, `platform.db-wal`, `platform.db-shm` | generated | SQLite database in WAL mode, created at startup. |
| `secrets.json.enc` | **secret** | Settings and secrets entered in the Configuration page, Fernet-encrypted ([ADR-013](./decisions.md)). |
| `.secret-key` | **secret** | Fernet key (mode 600), generated on first use. Useless without the file above, and vice versa. |
| `pairs.json` | generated | Trading universe (20 perps), written by `scripts/backfill_funding.py` ([ADR-006](./decisions.md)). |
| `backtests/<run_id>/` | generated | Backtest reports (`report.html`, `summary.json`). |
| `veille/<date>.json` | generated | Daily output of the news watch agent. |
| `sentiment.csv` | generated | Copy of the daily sentiment export (the main copy is `infra/freqtrade/user_data/data/sentiment.csv`). |
| `arena/ohlcv/<PAIR>/` | downloaded | 1-minute spot candles (public Bybit), numpy files. |
| `arena/models/<model>/` | downloaded | Model weights from Hugging Face at pinned revisions. |
| `arena/signals/<model>/` | generated | Forecast and sentiment series of the zoo (including `lgbm/` and `cryptobert/`). |

With `make dev-local`, the same `data/` directory is used from the host. `SECRETS_DIR` and
`DB_PATH` can move the secret store and the database elsewhere.

## Backups

What to back up, by priority:

1. `data/platform.db` (all decisions, positions, orders, journals, arena history).
2. `data/secrets.json.enc` **and** `data/.secret-key`, always together. Losing the key makes the
   file unreadable; you then re-enter the secrets.
3. `data/arena/signals/` if you want to avoid recomputing forecast history (expensive).
   Candles and weights can be downloaded again.

The database is live and in WAL mode, so do not copy `platform.db` alone while the stack runs. Two
safe options:

```bash
# Online, from inside the container (SQLite backup API, consistent snapshot)
docker exec control-plane python -c "import sqlite3; s = sqlite3.connect('/srv/data/platform.db'); d = sqlite3.connect('/srv/data/platform-backup.db'); s.backup(d); d.close(); s.close()"
mv data/platform-backup.db <backup-location>/platform-$(date -u +%Y%m%d).db

# Offline: stop the stack, then copy the three files together
make down
cp data/platform.db data/platform.db-wal data/platform.db-shm <backup-location>/ 2>/dev/null
```

Keep backups out of the repository and treat the secret files as credentials.

## SQLite WAL caveat

The backend runs in the container with SQLite in WAL mode on the bind-mounted `data/`. WAL shared
memory does not work reliably across the Docker VM boundary (observed with OrbStack on macOS):
when a host process writes to `data/platform.db` while the container runs, the two sides can see
diverging snapshots and writes can be lost.

Rules:

- **Never write to `data/platform.db` from the host while the stack runs.** This includes
  `make backfill`, `make backtest*`, `scripts/arena_nightly.py --db data/platform.db` and any ad
  hoc script.
- Run DB-writing scripts inside the container:

  ```bash
  docker exec control-plane sh -c 'cd /srv/backend && python scripts/backfill_funding.py --symbols BTC,ETH'
  ```

- Or go through the API, or stop the stack first.
- Read-only access is fine: `scripts/arena_sentiment.py` and the `--funding-db` options open the
  database with `mode=ro`.
- Scripts that only write numpy files (`backfill_arena_1m.py`, `arena_models_pull.py`,
  `arena_signals.py`) can run on the host.
- `scripts/arena_nightly.py` and `scripts/arena_paper.py` require `--db <file>`: point them at a
  separate SQLite file, never the platform database.
- Back up `data/platform.db*` before any recovery attempt.

## Heavy jobs

Model inference, forecast history and arena rounds share the container with the API and the
trading jobs (risk monitor, AutoCryptoBot stops, paper runners). An oversized job can get the
uvicorn worker killed (most likely out of memory). The `uvicorn --reload` supervisor does not
respawn it: the container still shows "Up", port 8100 stops answering and **no scheduled job
runs** until a restart.

When running heavy work in the container:

- limit `arena_signals.py` to about 6 workers with 1 torch thread each;
- run it under `nice -n 15` with `OMP_NUM_THREADS=1`;
- do not run it during the nightly window (from a few minutes before 02:15 UTC until the rounds
  finish);
- poll the health endpoint after starting it.

```bash
docker exec -d control-plane sh -c 'cd /srv/backend && OMP_NUM_THREADS=1 nice -n 15 \
  python scripts/arena_signals.py history --models tirex --workers 6 --threads 1 \
  > /srv/data/arena/logs/signals-tirex.log 2>&1'
curl -m 10 -s -o /dev/null -w '%{http_code}\n' http://localhost:8100/health
```

On the host, keep heavy compute moderate too: long runs of torch inference and large vectorbt
rounds have made the Docker VM unresponsive on the development machine. The news and asset
collectors already run in subprocesses for the same reason ([ADR-023](./decisions.md)).

## `uvicorn --reload` caveat

The `control-plane` service runs `uvicorn --reload` with `backend/app` bind-mounted. Any file change
under `backend/app` restarts the backend process, and with it the scheduler and every job in
flight. A running arena generation is killed mid-round (it then stays `running` for up to 6 hours,
see above).

- Before editing backend code on a machine that runs the stack, check that no generation is
  running (AI Arena pages or `GET /arena/generations`).
- Avoid editing `backend/app` between 02:15 UTC and the end of the nightly rounds.
- Mind time zones: `date -u` gives UTC; host tools may print local time.

Changes to `backend/scripts` do not trigger a reload. A new Python dependency requires rebuilding
the image (`make up` or `make dev` both pass `--build`).

## Health checks

```bash
curl -m 10 http://localhost:8100/health        # direct
curl -m 10 http://localhost:5174/api/health    # through the frontend proxy
curl -m 10 http://localhost:8100/engines/jobs  # scheduler jobs and next run
curl -m 10 http://localhost:8100/engines       # engine statuses
```

`/health` returns `status` (`ok` or `degraded`), `mode` (`paper` or `live`), `live_trading_env`,
`exchange`, `llm_provider`, `llm_available` and `db`. A timeout or HTTP code `000` with nothing new in
`docker logs control-plane` means the app process is dead, not slow: restart the container.

## Discord notifications

Notifications go to a Discord channel webhook ([ADR-024](./decisions.md)), configured in
Configuration > Notifications Discord: webhook URL (stored as a secret), user to mention, minimum
severity, enabled categories, categories that mention, daily summary time and morning digest time
(Paris time).

- Categories: `alertes`, `ordres`, `recommandations`, `opportunites`, `resume`, `satellite`, `ops`,
  `autobot`, `arena`.
- Sent automatically: a startup message, risk events of severity `warning` or above, an `ops`
  warning after 3 consecutive failures of the same job, orders, recommendations, the daily summary
  and the news digests.
- Sending runs on a bounded queue in a dedicated thread, with deduplication and grouping of close
  messages (manual orders are never grouped). A queued message is lost if the backend stops; the
  database stays the source of truth.
- Only `https://discord.com/api/webhooks/...` style URLs are accepted. Links in messages use
  `PUBLIC_BASE_URL` (default `http://localhost:5174`).
- Without a webhook, notifications are a logged no-op. Discord is output only: nothing in Discord
  can drive a trade.

## Troubleshooting

| Symptom | Likely cause | What to do |
|---|---|---|
| :8100 times out, container shows "Up", empty recent logs | Uvicorn worker died (often memory pressure from a heavy job); the reload supervisor does not respawn it | `docker restart control-plane`, then check `/health`. Reduce the heavy job (see [Heavy jobs](#heavy-jobs)). |
| Requests hang, logs show APScheduler `missed by ...` | The process or the Docker VM was frozen | Wait and retry; if `docker info` itself hangs, restart Docker (OrbStack or Docker Desktop). |
| Data written from the host is missing, or the API shows stale data | Host writes to `platform.db` while the container runs (WAL divergence) | Back up `data/platform.db*`, restart the container gracefully (`docker restart -t 30 control-plane`), and run such scripts in the container from now on. |
| `arena_*_unavailable` warnings | The image lacks numpy, pandas, vectorbt or torch | Rebuild the image (`make up` or `make dev`). |
| `poids absents pour <model> : scripts/arena_models_pull.py` | Model weights not downloaded | Run `scripts/arena_models_pull.py` (optionally `--only <model>`). |
| `arena_signals_no_candles` | No 1-minute candles for a pair | Run `scripts/backfill_arena_1m.py`. |
| A generation stays `running` | The backend restarted during the run (code edit, crash) | It is picked up again after 6 hours; avoid edits during the nightly window. |
| `secrets_unreadable` at startup | `secrets.json.enc` and `.secret-key` do not match | Restore both from the same backup, or delete the store and re-enter the secrets. |
| Hummingbot engine `offline` | hummingbot-api not running or not reachable | Expected in paper and with `make dev-local`; the core runs as `core_paper`. |
| Freqtrade engine `error` | Freqtrade not in dry-run | The adapter refuses anything else; restore `dry_run: true`. |
| Agents produce template text, satellite candidates stay `filtered` | No LLM key, or the daily LLM budget is spent | Add a key in Configuration or wait for the next day ([ADR-011](./decisions.md)). |
| Exchange change has no effect | The ccxt client and universe are built at startup | Restart the backend ([ADR-013](./decisions.md)). |
| Port 8100 or 5174 already in use | Another process, or `make dev` and `make dev-local` together | Stop the other one; the ports themselves are fixed ([ADR-003](./decisions.md)). |
| Docker hangs during `make ft-backtest` | Docker daemon wedged under Freqtrade load | Use a native Freqtrade with `FREQTRADE_BIN` (see [getting-started.md](./getting-started.md#native-freqtrade-optional)). |
| Discord webhook rejected | URL is not an https Discord webhook | Copy the URL from the channel's Integrations > Webhooks. |


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
