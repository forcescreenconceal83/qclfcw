# Results and limits

[Back to the AI Arena index](./README.md)

This page states what has actually been measured, as of 2026-11-04. Sources: the measurement sections of `docs/04-plan-ai-arena.md` (including "Preuve d'apport"), `docs/ai-arena-point-2026-11-02.md`, `tasks/10-ai-arena.md`, `tasks/STATUS.md` and [the decision log](../decisions.md). Numbers come from real minute candles; early trials ran in temporary databases, later ones in the production container.

## Summary

- **No proven edge.** No agent has yet been shown to beat buying and holding BTC durably, and no agent has completed stage 2.
- **No model has shown a contribution.** Forecast correlations with realised returns are close to zero, and the uplift measurements are small and unstable.
- **The judge does its job.** It blocked the false winners that evolution produced before the anti-overfitting fixes.
- **Stage 3 has never traded.** The code is delivered and tested, the switch is off until the owner turns it on.
- This is a valid outcome. The arena exists precisely to avoid giving money to a strategy that was only lucky, and it may conclude that there is nothing to gain.

## Status by component

| Component | Status |
|---|---|
| Stage 1 (nightly backtest) | In service in the container since 2026-11-03: 10 rounds of 5,000 agents per night |
| Stage 2 (paper) | In service; agents 5196 and 6575 entered it on 2026-11-04 after their resurrection ([ADR-040](../decisions.md)). First Monday review in the container scheduled for 2026-11-09 |
| Stage 3 (real money) | Code delivered and signed, switch off ([ADR-041](../decisions.md)) |
| Model zoo | 8 models active with one year of history on the 20 cryptos |
| AI-Engine | Delivered; OpenAI `gpt-4o-mini` authorised on 2026-11-03 ([ADR-036](../decisions.md)) |
| 30 and 90 day reviews (lot 10.13) | Not done yet |

## What has been measured

### Judge on the initial population (2026-11-02)

1,000 seed agents, 364 days, 17 complete pairs, 18 test windows of 15 days and a 30 day vault:

- **0 promoted**, 2 mutated, 498 killed. Main reasons: negative net gain 452, overfitting probability above 10 % 236, below BTC hold 230, drawdown beyond 15 % 223, fewer than 50 trades 132.
- BTC hold: -11.0 % on the test windows, -7.6 % on the vault. 48 agents had a positive net gain and 270 beat BTC hold.
- The deflated Sharpe was 0 for all the best agents (annualised Sharpe 1.2 to 1.8): after 1,000 trials, these Sharpe values cannot be told apart from chance.
- Generation PBO: 19 %. Runtime: 80 s of compute, 2.9 GB peak.

### Evolution and the overfitting trap

- First night (1,000 seeds): 0 promoted, 3 mutated, PBO 8 %.
- Simulated second night: **21 promoted**, 17 of them parameter shifts of a single parent, judged on the same test windows and vault as that parent. Generation PBO jumped from 8 % to 69 %.
- After the [ADR-032](../decisions.md) fixes (cumulative deflated Sharpe trials, lineage cap, single-use vault, balanced regimes), the same two nights gave **0 promoted**. The generation PBO stayed around 71 %: the fixes keep this overfitting from reaching stage 2, they do not remove it from stage 1.

### Scaling to 5,000 agents (2026-11-03, container)

- 5,000 agents in 172 s, 5.9 GB peak. 10,000 in one round was rejected (about 9 GB estimated).
- 0 promoted under the rules of the time. The two best scores (0.62 and 0.51, +12.9 % and +10.3 % on the test windows while BTC hold lost 10.9 %) were killed on the vault for losing 2.4 % and 3.3 % while BTC hold lost 9.7 %. This led to the market-relative rule ([ADR-035](../decisions.md)) and to their resurrection ([ADR-040](../decisions.md)). The 1,815 variants of the previous mutants produced nothing; the best agents were new random seeds, hence the shift to 70 to 90 % random seeds.
- Container generations recorded in the plan: generation 1 (1,000 agents, 0 promoted, 2 mutated), generation 2 (1,000 agents, 0 promoted, 45 mutated), generation 3 (5,000 agents, 0 promoted, 0 mutated before ADR-035).

### Trading frequency (first 6 generations, 3,007 agents in the fine pass)

From [ADR-036](../decisions.md): 242 of the 246 survivors trade between 0.185 and 0.5 times a day. Above 1 trade a day, the median net gain is -12 % (1 to 3 a day), -30 % (3 to 10) and -95 % (above 10): fees and adverse selection kill active agents. This is why stage 2 now requires trades at the agent's own pace (minimum 10).

### Models: proof of contribution

Forecast quality (out of sample, 15 minute horizon, BTC, ETH, SOL, XRP, DOGE):

| Model | Correlation with realised return | Correct sign |
|---|---|---|
| LightGBM | -0.002 to +0.024 | 49 to 51 % |
| Chronos-Bolt tiny | -0.028 to +0.010 | 49 to 50 % |

Uplift trial (two nights of 300 agents, 2026-11-02; mean score delta, then mean net return delta, original minus twin; night 1 then night 2; 6 to 12 genomes per model):

| Model | Score delta | Return delta |
|---|---|---|
| Chronos-Bolt tiny | +0.025, +0.001 | +24, +27 points |
| Kronos-mini | +0.021, +0.009 | +10, -3 points |
| LightGBM | -0.005, -0.002 | +26, +6 points |
| CryptoBERT (sentiment) | +0.0004, -0.091 | +36, +64 points |

- No genome listening to a model survived the judge (0 promoted, 0 mutated).
- The large positive return deltas do not prove prediction: the twin without the filter trades far more and dies of fees (mean return of technical genomes on night 1: -44 %, about 5,100 trades). Any filter that cuts trades "adds" return. The score delta is the signal to follow, and it is small and unstable.
- No model has been retired yet at the time of the trial (3 measured days without uplift are required). Since then, Chronos-Bolt base, Chronos-2, Kronos-small and TiRex were extended to the 20 cryptos and activated ([ADR-039](../decisions.md)); their uplift has not been reported yet.
- CryptoBERT reads headlines as too optimistic (mean +0.31, see [Model zoo](./model-zoo.md)).

### Stage 2 runner (host trial, 2026-11-02)

- Three stage 1 mutants (scores 0.64 to 0.65) replayed minute by minute over 24 h placed **no order**: they trade about 0.3 times a day.
- Three deliberately active agents over 72 h: -6.4 % (123 trades), +1.86 % (47 trades), -12.9 % (141 market trades, 78 USD of fees on 1,000 USD) while BTC hold made +1.86 %. None eligible.
- Replaying in 3 passes or in 4,320 minute passes gave exactly the same orders, fills and books (idempotence and resume verified). Replaying 3 agents over 60 days takes 0.19 s.

### AI-Engine

The trial of 2026-11-02 ran in degraded mode only (no key configured then): template explanation, no proposal, less than 0.1 s. The prompt measured about 8,000 input tokens. Since ADR-036, `gpt-4o-mini` is authorised at about 0.03 USD per 10-round night. **The quality of its proposals and its contribution versus random mutation have not been measured yet**; the AI-Engine page compares fine-pass survival by origin for this purpose.

## Known limits

| Limit | Mitigation |
|---|---|
| Massive multiple testing (50,000 agents per night) | Cumulative deflated Sharpe, per-agent PBO, leave one window out, neighbours, single-use vault, stage 2 |
| Stage 1 PBO stays high (around 70 % in trials) | Overfitting is kept out of stage 2, not removed from stage 1 |
| Low-exposure bias in falling markets (market-relative gain) | 50 trades minimum, Sharpe-based score, net gain required for real money |
| Pre-trained model leakage | Sourced cutoffs, use strictly after the cutoff, walk-forward LightGBM |
| Models with no edge (literature: about 51 % directional accuracy) | Uplift test and retirement |
| Frequency effect in the uplift test | Score delta preferred; a random-filter twin is suggested, not implemented |
| Microstructure: minute candles show no queue or order book, the fine simulator stays optimistic | Degradation test at stage 2 |
| Data source gap: Bybit data, Revolut X orders | Stage 2 on live data, stage 3 ledger checks |
| Correlated pairs: 20 cryptos are not 20 independent tests | Taken into account when reading basket results |
| Revolut X order minimums with small pockets | Orders below minimum blocked and logged |
| Vault cooldown of 15 days: half the vault is already known to a returning lineage | Accepted trade-off ([ADR-034](../decisions.md)) |
| Judge thresholds still provisional | Final values still to be validated by the owner |

## What the 30 and 90 day reviews will check (lot 10.13)

Two reviews are planned, at 30 days and at 90 days of operation:

- the measured contribution of **each zoo model** (uplift history, retirements);
- the contribution of the **AI-Engine** versus deterministic mutation (fine-pass survival by origin);
- the **gaps between stages**: stage 2 paper versus stage 1 backtest (degradation), and stage 3 versus its replay if the switch has been turned on;
- the **real costs**: compute time and memory, LLM spending, and fees.

The outcome is a decision: **continue, adjust or stop**. Stopping is an acceptable conclusion if no agent and no model beats the witnesses.

## Open decisions

- Final judge thresholds (50 trades, 15 % drawdown, 10 % PBO, deflated Sharpe weight 30 %, promotion score 0.5, vault and cooldown durations).
- Activation of stage 3, which belongs to the owner alone.
- Option P9, a "LLM trader" family deciding each trade at stage 2 as in Alpha Arena, is not retained for now: it cannot be backtested honestly because the LLM knows the past.


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
