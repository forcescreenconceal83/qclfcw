# Documentation

Everything about Maz CryptoBot, from a first install to how the AI Arena judges its agents. Start with the [project README](../README.md) for the overview.

```mermaid
flowchart LR
    start["Getting started"] --> arch["Architecture"]
    arch --> arena["AI Arena"]
    arch --> systems["Trading systems"]
    arena --> safety["Risk and safety"]
    systems --> safety
    safety --> ops["Operations"]
    ops --> dev["Development"]
    dev --> bmad["How it was designed (BMad)"]
```

## Use it

| Page | What you will find |
|---|---|
| [Getting started](getting-started.md) | Prerequisites, setup, containers or local mode, keys, first paper run, arena data setup |
| [Operations](operations.md) | Scheduled jobs, the nightly arena run, logs, `data/` layout, backups, SQLite caveats, troubleshooting |
| [Risk and safety](risk-and-safety.md) | Non-negotiable rules, who can trade real money, live switches, kill switch, risk limits, secrets |

## Understand it

| Page | What you will find |
|---|---|
| [Architecture](architecture.md) | Containers, backend packages, decision data flow, data model, every scheduled job |
| [AI Arena](ai-arena/README.md) | The flagship system: overview and pipeline diagram |
| [Arena concepts](ai-arena/concepts.md) | Genomes, signals, baskets, witnesses, market-relative gain |
| [Evolution and judge](ai-arena/evolution-and-judge.md) | One night of evolution, mutations, the six criteria, anti-overfitting, the AI-Engine |
| [Model zoo](ai-arena/model-zoo.md) | The 8 pre-trained models, cutoffs and leakage, forecast history, uplift |
| [Stages](ai-arena/stages.md) | Backtest, paper, real money: promotion, demotion, breakers |
| [Results and limits](ai-arena/results-and-limits.md) | What has been measured so far, honestly |
| [Trading systems](systems/README.md) | The other systems at a glance |
| [Core funding-rate arbitrage](systems/core-funding-arb.md) | Hummingbot, backtest engine, the no-go verdict |
| [Freqtrade lab](systems/freqtrade-lab.md) | Dry-run strategies and walk-forward |
| [Satellite](systems/satellite.md) | New-token sourcing, filters, LLM scoring, human approval |
| [LLM agents](systems/llm-agents.md) | Where LLMs are used, where they are forbidden, cost logging |
| [Revolut X](systems/revolut-x.md) | Real account, advisor, human-confirmed orders |
| [AutoCryptoBot](systems/autocryptobot.md) | Autonomous real-money bot, 200 EUR cap |

## Change it

| Page | What you will find |
|---|---|
| [Development](development.md) | Conventions, quality gates, adding a strategy, an engine, a model or a job, contributing |
| [How it was designed (BMad)](bmad.md) | BMad brainstorming, from ideas to plans, ADRs and code |
| [Architecture decisions](decisions.md) | Every ADR, in order (French) |

## Design records (French)

The original specifications and plans, kept as written. The English pages above are the reference for readers; these records explain why things are the way they are.

| Record | Content |
|---|---|
| [01-spec-initiale.md](01-spec-initiale.md) | First specification, historical only |
| [02-spec-open-source.md](02-spec-open-source.md) | Reference specification: open-source engines plus control plane |
| [03-plan-discord-ux-marque.md](03-plan-discord-ux-marque.md) | Discord notifications, navigation, brand, opportunities, AI news, AutoCryptoBot |
| [04-plan-ai-arena.md](04-plan-ai-arena.md) | AI Arena plan, decisions with their origin, measurements |
| [05-ai-arena-de-a-a-z.md](05-ai-arena-de-a-a-z.md) | AI Arena explained from A to Z |
| [ai-arena-point-2026-11-02.md](ai-arena-point-2026-11-02.md) | Arena checkpoint of 2026-11-02 |
| [decisions.md](decisions.md) | Architecture decision records (ADR-001 onwards) |
| [../tasks/](../tasks/STATUS.md) | Ordered backlog per phase and status |
| [../_bmad-output/](../_bmad-output/brainstorm-ia-trading-crypto/synthese.md) | BMad brainstorming transcript and synthesis |

The in-app guide (French) lives in `frontend/src/content/guide/` and is shown in the UI under **Guide**.
