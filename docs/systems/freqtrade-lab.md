# Freqtrade lab

The lab tests candle-based strategy ideas **without risking a cent**. Freqtrade always runs in dry-run, and nothing is promoted to real trading without a written decision in [decisions.md](../decisions.md). So far, every strategy tested here has been rejected ([ADR-012](../decisions.md)).

## Dry-run, enforced twice

- `infra/freqtrade/config.dryrun.json` sets `dry_run: true` (Bybit spot, 10 USDT pairs, 1 h candles, 1,000 USDT virtual wallet, 5 open trades max). It contains no key and is versioned. Any other `config*.json` is git-ignored.
- The Docker service starts with `--dry-run` (strategy `TrendDonchian` by default) and exposes the Freqtrade REST API on port 8081.
- The read-only adapter `backend/app/engines/freqtrade.py` reports the engine as `error` and logs `freqtrade_not_dry_run` if the bot ever reports `dry_run = false`. The control plane never places orders through Freqtrade.

## Strategies

Located in `infra/freqtrade/user_data/strategies/`, each with a `.json` parameter file.

| Strategy | Logic | Tuned parameters |
|---|---|---|
| `TrendEmaCross` | Fast/slow EMA cross with an EMA trend filter (200 by default), stop -8 %, trailing stop from +6 % | `fast` 8-30, `slow` 30-80, `trend` 100-250 |
| `TrendDonchian` | Donchian channel breakout, exit on the lower channel, stop -10 % | `entry_len` 20-120, `exit_len` 10-60 |
| `NewsSentiment` | EMA cross plus a daily sentiment score per pair read from `user_data/data/sentiment.csv` | `fast`, `slow`, `min_sentiment`, `exit_sentiment` |

`sentiment.csv` is written by the watch agent ([llm-agents.md](llm-agents.md)). Freqtrade never calls an LLM: the score is just another input column, and the rule stays mechanical. All strategies are long only on 1 h candles.

## Method: walk-forward

Only out-of-sample results count.

1. Optimize parameters with hyperopt (`SharpeHyperOptLoss`) on a 12-month training window.
2. Test the optimized parameters on the following 3 months, never seen during training.
3. Slide by 3 months and repeat.
4. Compound the test windows and compare with the basket held over the same period.

The script is `backend/scripts/freqtrade_walkforward.py`. It writes `data/backtests/<run_id>/summary.json` and a `backtest_runs` row (engine `freqtrade`) displayed on the Backtests page. Strategies with sell-side parameters must be declared in its `SPACES` dictionary.

Lab exit criterion (spec section 4): **Sharpe above 1 and beat BTC hold over 3 years, net of fees.** Only then could a strategy be promoted, and never automatically.

## Make targets

```
make ft-download                              # 3 years of 1 h candles (FT_DAYS=1100), Bybit spot
make ft-backtest STRATEGY=TrendDonchian       # one plain backtest
make ft-walkforward STRATEGY=TrendDonchian    # full walk-forward
```

`ft-download` and `ft-backtest` run the `freqtradeorg/freqtrade:stable` image with `user_data` mounted. Without Docker, point `FREQTRADE_BIN` at a native Freqtrade virtualenv (TA-Lib required):

```
FREQTRADE_BIN=/path/to/venv/bin/freqtrade make ft-walkforward STRATEGY=TrendDonchian
```

Walk-forward options: `--train-months 12 --test-months 3 --epochs 40 --start 2023-10-01 --end 2026-09-01`. The recorded runs of ADR-012 used 60 epochs.

## Results (ADR-012)

10 Bybit spot pairs, 1 h candles, 0.1 % fees, 7 sliding windows from October 2024 to July 2026 (21 months). The spot basket lost 39.5 % over the period.

| Strategy | Out-of-sample total | Mean Sharpe | Max drawdown | Positive windows | Trades |
|---|---|---|---|---|---|
| `TrendEmaCross` | -61 % | -4.1 | 30 % | 1 / 7 | 750 |
| `TrendDonchian` | -7.5 % | -2.4 | 32 % | 3 / 7 | 545 |
| `NewsSentiment` | -57 % | -3.5 | | 1 / 7 | |

`NewsSentiment` had no sentiment history at the time (the CSV only starts with the first run of the watch agent), so it degenerated into an EMA cross. That result says nothing about the value of news.

**Decision: no strategy promoted.** Hourly trend following on the majors had no positive expectancy net of fees over 2024-2026. Dry-run remains available for observation but carries no decision value. The "trend plus news" idea can only be evaluated after several months of daily sentiment scores, or a sentiment backfill on historical news (to be budgeted in LLM calls).

## Adding an idea

1. Write the strategy in `infra/freqtrade/user_data/strategies/`.
2. If it has sell-side parameters, add it to `SPACES` in the walk-forward script.
3. Run `make ft-walkforward STRATEGY=<Name>` and read the out-of-sample verdict.
4. Any promotion requires a new ADR in [decisions.md](../decisions.md).

The AI Arena reuses the lab's lessons (walk-forward, out-of-sample judging, fees everywhere) at a much larger scale. See [../ai-arena/README.md](../ai-arena/README.md).


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
