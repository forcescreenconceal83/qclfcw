# Model zoo

[Back to the AI Arena index](./README.md)

The arena reuses models that others have already trained instead of building everything from scratch (owner request, [ADR-031](../decisions.md), proposals P1 to P4 and P10). Models **do not trade**: they are signal sources that an agent may listen to, like a technical indicator, through the `model_forecast:<model_id>` and `sentiment` bricks.

Research of 2026-11-02 found no validated "ready to trade" pre-trained crypto model. The models kept are generic forecasting and sentiment models; each one must prove its contribution in the arena or be retired.

Code: `backend/app/arena/models/` (common interface in `base.py`, adapters `kronos.py`, `chronos.py`, `tirex.py`, `cryptobert.py`, `lgbm.py`, metadata and cutoffs in `registry.py`, pinned weight revisions in `weights.py`). Weights are downloaded by `backend/scripts/arena_models_pull.py` into `data/arena/models/`, never committed.

## Models

| Model (`key`) | Hugging Face repo | Size | Output | License | Training cutoff | Cutoff kind |
|---|---|---|---|---|---|---|
| Kronos-mini (`kronos-mini`) | `NeoQuasar/Kronos-mini` | 4.1 M | 15 min return forecast | MIT | 2025-07-01 13:30 UTC | upper bound (weights commit) |
| Kronos-small (`kronos-small`) | `NeoQuasar/Kronos-small` | 24.7 M | 15 min return forecast | MIT | 2024-07-01 | documented (arXiv 2508.02739, appendix D: data up to June 2024) |
| Chronos-Bolt tiny (`chronos-bolt-tiny`) | `amazon/chronos-bolt-tiny` | 9 M | 15 min return forecast | Apache 2.0 | 2024-11-13 13:29 UTC | upper bound (weights commit) |
| Chronos-Bolt base (`chronos-bolt-base`) | `amazon/chronos-bolt-base` | 205 M | 15 min return forecast | Apache 2.0 | 2024-11-13 13:08 UTC | upper bound (weights commit) |
| Chronos-2 (`chronos-2`) | `amazon/chronos-2` | 120 M | 15 min return forecast | Apache 2.0 | 2025-10-30 14:59 UTC | upper bound (weights commit, after the arXiv 2510.15821 report) |
| TiRex v1 (`tirex`) | `NX-AI/TiRex` | 35 M (xLSTM) | 15 min return forecast (median quantile) | NXAI Community License | 2025-05-26 07:16 UTC | upper bound (weights commit, [ADR-039](../decisions.md)) |
| CryptoBERT (`cryptobert`) | `ElKulako/cryptobert` | | bearish / neutral / bullish sentiment of news | recorded as `unknown` in `weights.py` | 2022-06-17 | documented (StockTwits corpus, 2021-11-01 to 2022-06-16) |
| LightGBM (`lgbm`) | trained locally (`microsoft/LightGBM`, MIT library) | 150 trees, 15 leaves | 15 min return forecast | MIT (library) | per forecast | walk forward |

Notes:

- Weight revisions are pinned to a Hugging Face commit so stored forecasts stay reproducible; changing revision means changing model version.
- Kronos inference code is not a pip package: it is copied from the official MIT repository into `backend/app/arena/models/vendor/kronos/` with its license.
- Kronos reads 512 bars of 15 minutes (5.3 days) aggregated from minute candles, so a 15 minute horizon costs one autoregressive step instead of 15. Chronos and TiRex read 512 minute candles.
- Kronos samples its tokens (one sample per forecast, seed fixed per batch): its forecasts are noisier than Chronos (mean absolute value of 16 to 25 basis points against 3 to 8) and can change slightly when recomputed in another batch.
- CryptoBERT was trained on StockTwits messages and is applied here to press headlines. Its level is very optimistic (mean +0.31 on the `MARKET` series, 74 % of articles above +0.2): read its variations rather than its level.
- Considered but not in the zoo: Kronos-base (planned in ADR-031, not added), TimesFM 2.5 (good second choice, not kept for now), TimesFM 3.0 (non-commercial license) and TiRex-2 (weights from June 2026, too recent for a clean 12 month backtest), see ADR-039.
- All eight models have status `active` in the `arena_models` table since 2026-11-04. In `registry.py`, Kronos-small, Chronos-Bolt base, Chronos-2 and TiRex still declare `candidate` as their default status for a fresh database; they were switched to `active` once their 20-pair history was computed (ADR-039).

### LightGBM

`backend/app/arena/models/lgbm.py`, inspired by FreqAI and intelligent-trading-bot:

- One model per pair and per judge fold, trained only on the fold's selection window (one decision every 5 minutes; rows whose label reads beyond the window are removed), forecasting the fold's test window on a 15 minute grid. The last fold's model also forecasts the vault.
- Features at the decision candle close, past candles only: returns over 1, 5, 15, 60, 240 and 1,440 minutes, volatilities, mean high-low range, distances to moving averages, relative volumes, channel position, plus the pair's external series (other active models, sentiment, funding). Label: 15 minute return. Huber loss, deterministic parameters.
- Retrained before every round (about 60 s for 360 models on 20 pairs and 18 folds, 1.2 GB peak). Its series is replaced each night, never appended.
- No live forecast: its predicates stay false at stages 2 and 3 until it proves an uplift.

## Leakage handling

A model evaluated on a period it saw during training looks brilliant without being so. Rules ([ADR-031](../decisions.md) P3, lot 10.3 precisions, [ADR-036](../decisions.md)):

| Cutoff kind | Meaning | Use |
|---|---|---|
| `documented` | Date written by the authors | Forecasts strictly after the date |
| `upper_bound` | No published date; the date of the weights commit on Hugging Face bounds the training data from above | Forecasts strictly after the date (owner confirmed this choice in ADR-036) |
| `walk_forward` | Trained on our data (LightGBM); every forecast carries the end of training of the model that produced it in `asof` | Forecast usable only if `ts > asof` |
| `unknown` | No reliable marker | No history, limited to stage 2 (live market) |

All cutoffs precede the first arena candle (2025-11-02), so the whole stored period is usable. A dedicated test checks that no model produces an exploitable forecast before its cutoff.

At replay time, a forecast point is used only at or after its decision time and is stale after two grid steps. The historical `asof` (time of the batch recomputation) is not used in the backtest replay. Live (stage 2), a forecast is used only if it was computed live, at most 15 minutes after its decision time, from its computation time, and for 30 minutes at most; points recomputed afterwards never serve.

## How history forecasts are computed

Forecasts are computed **once** per model, pair and time step, and stored as data. Agents only read them; they never run a model.

Storage (`backend/app/arena/signals.py`): numpy files outside SQLite, `data/arena/signals/<model>/<PAIR>/<YYYY-MM>.npz` with columns `ts` (decision time), `value` (forecast simple return from the close at `ts` to `ts + horizon`) and `asof` (actual computation time). Writes are idempotent (deduplicated by `ts`, the first stored value wins) and atomic (temp file then rename). CryptoBERT points are stored per article and per asset in `data/arena/signals/cryptobert/<ASSET>.npz`, plus a `MARKET` series of all articles; aggregation over a window happens at read time (24 hour rolling mean, an article counted one hour after publication).

Command (`backend/scripts/arena_signals.py`):

```
uv run python scripts/arena_signals.py history --models chronos-bolt-tiny,kronos-mini \
    [--pairs BTC/USDT,ETH/USDT] [--step 15] [--horizon 15] [--days 365] \
    [--threads 4] [--workers 12] [--data-dir /path/to/data]
uv run python scripts/arena_signals.py bench --models kronos-mini [--pair BTC/USDT] \
    [--batches 1,8,32,64] [--repeat 3]
```

- **Resume**: `history` skips instants already stored, so an interrupted run is simply relaunched.
- **Parallelism**: with `--workers N`, tasks (model, pair, month) are spread over N processes of `--threads` torch threads; month slicing guarantees two tasks never touch the same file. Kronos parallelises poorly within one process, so several single-thread processes are faster. Otherwise, run one model at a time: concurrent models saturate the CPU (Chronos-Bolt base goes from 5 ms to over 200 ms per forecast on a saturated machine).
- The script writes only numpy files (no SQLite writes). In the container, long history jobs ran at low priority and paused during the nightly run window, because heavy jobs can starve the control plane (see [operations](../operations.md)).

Stored history on 2026-11-04 (365 days of candles, 15 minute step unless noted):

| Model | Pairs | Forecasts | Last full pass |
|---|---|---|---|
| Chronos-Bolt tiny | 20 | 700,213 | 10 to 30 s per pair |
| Chronos-Bolt base | 20 | 704,283 | 4 h 26 |
| Chronos-2 | 20 | 704,883 | 4 h 16 (3 processes) |
| Kronos-mini | 20, from 2025-11-07 (5.3 days of 15 min bars needed) | 695,963 | 4 h 04 (4 processes) |
| Kronos-small | 20, 60 minute step | 174,320 | 2 h 55 (6 processes) |
| TiRex | 20 | 705,183 | 29 min (6 single-thread processes) |
| CryptoBERT | 20 assets + `MARKET` | 5,299 articles, 8,227 points | 165 s |

Inference measured on an Apple M5 Pro CPU (lot 10.3, per forecast in batches): Chronos-Bolt tiny 0.3 ms, Chronos-Bolt base about 5 ms, Chronos-2 about 6 ms (batches of 32), Kronos-mini on 15 minute bars about 14 ms, Kronos-small about 35 ms, TiRex about 80 ms without compilation (dominated by Python overhead), CryptoBERT about 31 ms per article.

## Live forecast job

| Job | Schedule | What it does |
|---|---|---|
| `arena_forecasts` | minutes 3, 18, 33 and 48 of every hour | Each **active** forecast model computes the forecast of the last grid instant for the 20 pairs in one batch and appends it to its signal files. Models stay loaded between passes. Runs 3 minutes after each quarter hour so `arena_1m` has received the candle |
| `arena_sentiment` | minute 40 of every hour | CryptoBERT scores the news articles received since the last pass (the model is loaded then released) |
| `arena_1m` | every 5 minutes | Incremental minute candles |
| `funding_sync` | minute 7 of every hour | Bybit funding rates for the 20 perpetuals ([ADR-037](../decisions.md)) |

The live step is 15 minutes, the same as history, so stage 2 sees the same signals as stage 1. Without torch in the image, the forecast and sentiment jobs sleep with a warning. Cost: a batch of 20 pairs takes less than 1 s per model (TiRex about 1.6 s).

## Uplift and retirement

Each model must prove it helps (`backend/app/arena/uplift.py`, [ADR-031](../decisions.md) P2, lot 10.8 precisions):

```mermaid
flowchart TB
    G["Genome judged in fine pass<br/>listens to model m"] --> T["Twin: same genome<br/>without predicates on m"]
    G --> SIM["Same test windows"]
    T --> SIM
    SIM --> JU["Judged together<br/>judge pass 1, same N"]
    JU --> D{"Mean score delta<br/>original minus twin"}
    D -->|"positive, or zero with positive return delta"| OK["Positive day"]
    D -->|otherwise| NO["Day without uplift"]
    NO --> R{"3 measured days<br/>in a row?"}
    R -->|yes| RET["Model retired"]
    R -->|no| KEEP["Model kept"]
```

- **Twin**: for each genome judged in the fine pass that listens to model `m` (`model_forecast:m`, or `sentiment` for CryptoBERT), the predicates on `m` are removed (an AND / OR node left with one child becomes that child, an exit left empty disappears). A genome whose entry uses only `m` has no twin (`no_twin`); this is why external seeds always have at least two entry predicates.
- **Uplift of a generation**: mean score delta and mean net return delta (original minus twin) over the model's genomes. Positive if the score delta is strictly positive, or zero with a strictly positive return delta.
- **Retirement**: a model without positive uplift for **3 consecutive measured days** is set to `retired`. Several rounds on the same date count as one day, positive if any round is ([ADR-033](../decisions.md)). A day where no genome of the model reaches the fine pass does not count. A retired model stays listed with its measured uplift, but its series is no longer read, no new seed uses it, genomes listening to it are dropped, and the AI-Engine may not propose it.
- **Storage**: `arena_models.contribution_json` (measured generations, means, last delta, streak without uplift, last 10 generations), served by `GET /arena/models` (`uplift`) and shown on the Models page.
- Funding is not a zoo model, so it has no uplift test.

Reading the numbers honestly: the **score delta** is the signal to follow, not the return delta. A twin without a filter trades much more and dies of fees, so any filter that cuts the number of trades "adds" return without predicting anything. A suggested improvement, not implemented yet, is a third twin with a random filter of the same frequency to separate the frequency effect from the prediction effect. Measured results so far are in [Results and limits](./results-and-limits.md).


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
