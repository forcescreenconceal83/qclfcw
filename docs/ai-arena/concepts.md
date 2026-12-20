# AI Arena concepts

[Back to the AI Arena index](./README.md)

## What the arena is

The arena is a natural-selection loop for trading strategies. Every night it creates a large population of agents, tests them without mercy on a year of minute candles, keeps the rare ones that hold up, breeds them, re-tests them on the live market in paper, and only then, maybe, gives them real money.

It came out of a brainstorming session held on 2026-11-01 and 2026-11-02 (see [BMAD](../bmad.md); the synthesis lives in `_bmad-output/brainstorm-ia-trading-crypto/synthese.md`). The owner fixed the main design choices through a morphological analysis, recorded in [ADR-031](../decisions.md):

| Dimension | Choice |
|---|---|
| Role of the LLM | Breeder: monitors, judges, parameterises and invents variations, never places an order |
| Horizon | Minutes (minute candles, 15 minute forecasts) |
| Market | Spot only |
| Universe | Top 20 cryptos tradable on Revolut X |
| Signals | Pre-trained ML models plus a model trained on our data, technical rules allowed |
| Real money | Automatic, capped at 200 EUR |
| Evolution | Daily (several rounds per night since [ADR-033](../decisions.md)) |

The arena borrows designs, not code, from several projects found during research: DARWIN (JSON genomes from a fixed vocabulary, PROMOTE / MUTATE / KILL verdicts), RD-Agent (hypothesis loop with memory), FinRL-Crypto (overfitting probability test), intelligent-trading-bot (LightGBM features), and vectorbt for the vectorised fast pass. The plan in `docs/04-plan-ai-arena.md` lists them with links.

## Universe and data

- **20 spot pairs** quoted in USDT, fixed in `backend/app/arena/universe.py`: BTC, ETH, SOL, XRP, BNB, DOGE, ADA, LINK, AVAX, DOT, LTC, NEAR, SUI, UNI, AAVE, ARB, ENA, ONDO, WLD, ETHFI. All are tradable on Revolut X.
- **Minute candles** from Bybit public data, 12 months backfilled once (about 524,000 candles per pair) and updated every 5 minutes. Stored as numpy files under `data/arena/ohlcv/`, outside SQLite.
- **Double timestamps**: every data point keeps the time it describes and the time it was received, so the simulator knows exactly what was known at each moment.
- **External series**: model forecasts, CryptoBERT news sentiment and Bybit perpetual funding rates (see [Model zoo](./model-zoo.md)).

## Agents and genomes

An **agent** is a complete strategy described by a **genome**: a small JSON document built only from a fixed vocabulary of bricks, validated by a schema with strict bounds, and identified by a hash. Nobody writes code, neither a human nor the LLM. An invalid genome is rejected with a readable reason before it ever enters the arena (`backend/app/arena/genome.py`).

Two genome kinds exist:

- `rules`: a real strategy;
- `witness`: a control agent (see below).

### Genome fields (`rules`)

| Field | Bounds | Meaning |
|---|---|---|
| `pairs` | 1 to 20 pairs of the universe | Basket traded by the agent ([ADR-038](../decisions.md)) |
| `entry` | AND / OR tree, depth 3 max, 4 children max, 6 predicates max | Entry condition evaluated at each candle close |
| `exit` | optional, same structure | Extra exit condition, on top of the stops |
| `stop_loss` | 0.2 % to 25 % | Stop below entry price, executed at market |
| `take_profit` | 0.2 % to 100 % | Take profit above entry price |
| `max_hold_minutes` | 5 to 10,080 | Forced exit at market after this duration |
| `position_size` | 0.01 to 1 | Fraction of equity per pair; `position_size x pairs <= 1` |
| `order_type` | `limit` (default) or `market` | Post-only limit at 0 % maker fee, or market at 0.09 % taker fee |
| `limit_offset_bps` | 0 to 200 | Limit price offset in basis points |
| `limit_ttl_minutes` | 1 to 240 | Cancel delay of an unfilled limit order |

A **predicate** compares a brick series to a threshold with one of four operators: `gt`, `lt`, `cross_above`, `cross_below`. Each brick has its own allowed threshold range.

### Bricks

Defined in `backend/app/arena/bricks/specs.py`.

| Kind | Brick | Series produced |
|---|---|---|
| Technical | `ma_cross` | fast moving average / slow moving average - 1 (SMA or EMA) |
| Technical | `donchian` | position of the close in the channel of the previous N candles |
| Technical | `rsi` | Wilder RSI, 0 to 100 |
| Technical | `bollinger` | %B |
| Technical | `vwap` | close / rolling VWAP - 1 |
| Technical | `volatility` | std of log returns, or ATR / close |
| Technical | `roc` | return over N candles |
| External | `model_forecast` | 15 minute return forecast of a zoo model (`model_forecast:<model_id>`) |
| External | `sentiment` | dated CryptoBERT sentiment of the asset, -1 to 1 |
| External | `funding` | latest Bybit perpetual funding rate of the asset |

Example, as stored:

```json
{
  "pairs": ["BTC/USDT"],
  "entry": {
    "type": "and",
    "children": [
      {"type": "predicate", "brick": {"brick": "rsi", "period": 14}, "op": "lt", "threshold": 30},
      {"type": "predicate", "brick": {"brick": "model_forecast", "model_id": "kronos-mini"}, "op": "gt", "threshold": 0.002}
    ]
  },
  "stop_loss": 0.02,
  "take_profit": 0.04,
  "max_hold_minutes": 240,
  "position_size": 0.5,
  "order_type": "limit"
}
```

In words: on BTC, enter when RSI 14 is below 30 AND Kronos-mini forecasts more than +0.2 % over 15 minutes; stop at -2 %, target +4 %, forced exit after 4 hours; commit half the capital with a post-only limit order.

### Anatomy of an agent

```mermaid
flowchart LR
    subgraph G[Genome JSON]
        P["pairs (1 to 20)"]
        E["entry tree<br/>AND / OR of predicates"]
        X["exit tree (optional)"]
        R["stop_loss, take_profit,<br/>max_hold_minutes"]
        SZ["position_size"]
        OT["order_type, offset, ttl"]
    end
    subgraph B[Bricks]
        T["technical<br/>RSI, MA, Donchian..."]
        EXT["external<br/>forecast, sentiment, funding"]
    end
    E --> B
    X --> B
    B --> SIGS["Signals at candle close"]
    P --> SIGS
    SIGS --> DEC{"Entry or exit<br/>condition true?"}
    R --> DEC
    DEC -->|yes| ORD["Order on next candle<br/>limit post-only or market"]
    SZ --> ORD
    OT --> ORD
    ORD --> SIM["Simulator: fees, spread,<br/>fill only if price crosses"]
```

### Strategy families and lineages

- **Family**: the structure a seed was drawn from. The initial population is built as "structures x parameterisations": a structure fixes the shape of the strategy (pairs, entry tree shape among single predicate, AND of 2, OR of 2, AND with a nested OR; bricks and operators; optional exit; order type), and a parameterisation draws periods, thresholds, stops, sizes and delays from bounded grids. The family label looks like `s012-rsi+roc`. The design target is about 100 strategies x 100 parameterisations; discrete grids let agents share computed series.
- **Lineage**: the root ancestor of an agent, following the first parent (stored as `arena_genomes.lineage`). Lineages drive the anti-overfitting rules (promotion cap per lineage, single-use vault, see [Evolution and judge](./evolution-and-judge.md)).
- **Origin**: `seed`, `mutation`, `crossover`, `ai_engine` or `witness`.

## Baskets of 1 to 20 cryptos

Since [ADR-038](../decisions.md), an agent can trade up to the whole universe. New seeds draw a basket of 1, 3, 5, 10 or 20 pairs (weights 25, 25, 20, 15 and 15 %). Small baskets give specialised strategies; large ones apply one rule to a large part of the market, which produces more trades and is less likely to be a lucky fit on one pair. The per-pair size shrinks accordingly, so an agent never commits more than its capital even if all positions open together.

Caveat: the 20 pairs are correlated (altcoins follow BTC), so 20 pairs are worth much less than 20 independent tests.

## Signals and execution

- A predicate is evaluated at the close of each minute candle; a decision taken at candle `i` executes from candle `i + 1`. No agent can use future information.
- External series are aligned "as of": a forecast is usable only at or after its decision time and only after the model's training cutoff; sentiment counts an article one hour after publication.
- Execution follows Revolut X fees: post-only limit orders at 0 % (filled only if a later candle strictly crosses the price, not just touches it), market orders at 0.09 % plus slippage. Stops and forced exits go at market and pay the fee.

## Controls (witnesses)

Every generation includes two **witnesses**, the baselines to beat (`backend/app/arena/witnesses.py`):

| Witness | Behaviour |
|---|---|
| `cash` ("do nothing") | Stays in cash, 0 % return |
| `btc_hold` ("buy and hold BTC") | Buys BTC and holds it over the same period |

Witnesses are simulated with the same windows as the agents and have no verdict.

## Market-relative gain

Since [ADR-035](../decisions.md), the judge evaluates gain **relative to the market** (judge setting `relative_to_market`, true by default):

- In stage 1, an agent must be strictly above "buy and hold BTC" on the test windows and on the vault. Losing 2 % while BTC loses 10 % is a good result. A positive net gain is no longer required, and "do nothing" no longer eliminates.
- The score keeps absolute components (Sharpe, deflated Sharpe, winning windows and regimes), so an agent that loses money still has a negative Sharpe and a low score.
- In stage 2, the "clear failure" demotion does not apply to an agent that loses less than BTC over the same period.
- **Real money still requires a real gain.** To become "ready for live", an agent must have a strictly positive net return after fees and beat both witnesses.

Known bias: in a falling market, an agent that stays out of the market most of the time beats BTC without skill. The 50-trade minimum, the Sharpe-based score, stage 2 and the net-gain requirement for real money limit this bias.


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
