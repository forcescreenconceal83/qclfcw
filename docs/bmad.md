# How the project was designed: BMad Method and AI-assisted development

Maz CryptoBot was designed and built with an AI coding assistant, under rules written by the owner. The AI Arena, the project's flagship system, came out of a structured brainstorming session run with the [BMad Method](https://github.com/bmad-code-org/BMAD-METHOD) (open source, "Agile AI-Driven Development"). This page explains what BMad is, what is installed in this repository, how the session was run, and how its output became plans, decisions (ADRs) and code.

## The development loop in one picture

```mermaid
flowchart LR
    idea["Owner's question or idea"] --> bmad["BMad brainstorming session"]
    bmad --> memlog[".memlog.md (append-only journal)"]
    memlog --> synth["Synthesis + full transcript"]
    synth --> plan["Plan (docs/04-plan-ai-arena.md)"]
    plan --> tasks["Ordered backlog (tasks/10-ai-arena.md)"]
    plan --> adr["ADRs (docs/decisions.md)"]
    tasks --> code["Code + tests"]
    adr --> code
    code --> status["tasks/STATUS.md"]
    status --> review["Owner review, reports"]
    review --> idea
```

Two layers work together:

1. **BMad** structures the *divergent* phase: exploring a problem, generating options, researching the state of the art and recording every decision with its author.
2. **Rules-driven implementation** structures the *convergent* phase: [`CLAUDE.md`](../CLAUDE.md) holds the non-negotiable rules for the assistant, `tasks/` holds the ordered backlog, [`decisions.md`](./decisions.md) records every architecture decision as a short ADR before it is implemented.

## What BMad is

BMad Method is a free, open-source framework of "skills" (structured instruction packs with helper scripts) for AI coding assistants. A skill turns the assistant into a facilitator for a specific activity: brainstorming, elicitation, review, research. BMad skills are installed per project and keep their state in files, so a session survives interruptions and its full history stays in the repository.

## What is in this repository

| Path | Content |
|---|---|
| `.agents/skills/bmad/` | The `bmad` core skill: setup, help, configuration, initiatives, helper scripts (`memlog.py`, `resolve_config.py`, ...) |
| `.agents/skills/bmod-core-tools/` | Manifest of the `core-tools` module (version `6.13.0-next`): `bmad-brainstorming`, `bmad-advanced-elicitation`, `bmad-party-mode`, `bmad-deep-recon`, `bmad-forge-idea`, `bmad-review`, `bmad-customize` |
| `.claude/skills/bmad`, `.claude/skills/bmod-core-tools` | Symlinks that expose the skills to Claude Code |
| `skills-lock.json` | Source (`bmad-code-org/BMAD-METHOD`) and content hash of each installed skill |
| `_bmad/config.toml` | Project configuration: project name and output folder |
| `_bmad/scripts/` | Shared scripts used by the skills (run with `uv run`) |
| `_bmad-output/` | Everything the sessions produced (see below) |

The module was installed with the skills installer (`npx skills add bmad-code-org/BMAD-METHOD --skill bmad`, then `bmad setup`). The scripts need [uv](https://docs.astral.sh/uv/).

## The brainstorming session that produced the AI Arena

| Item | Value |
|---|---|
| Topic | How AI (LLMs, agents) is used in crypto trading |
| Goal | Understand the landscape in order to build an AI trading platform |
| Dates | 2026-11-01 to 2026-11-02 |
| Mode | Creative Partner: the owner generates ideas, the coach (the assistant) pushes further and brings web research |
| Techniques | Mind Mapping, Morphological Analysis, Failure Analysis (started); Disney Method planned |
| Artifacts | [`_bmad-output/brainstorm-ia-trading-crypto/`](../_bmad-output/brainstorm-ia-trading-crypto/) (in French) |

The session left three files:

- **`.memlog.md`**: the append-only journal. Every idea, insight, question, decision and technique switch is one line, tagged with its author (`idea by user`, `insight by coach`, `decision by user`). It is written through `memlog.py` so writes are atomic, and it is what a resumed session reloads.
- **`brainstorm-ia-trading-crypto.md`**: the full transcript, every message in order, plus the research details, a decisions annex (22 decisions with their author) and the sources.
- **`synthese.md`**: the structured synthesis: state of the art, the vision, the chosen configuration, the three-stage pipeline, the fees tension, the failure analysis, decisions, open questions, sources.

### What each technique contributed

```mermaid
flowchart TD
    MM["Mind Mapping"] --> V["Vision: 10,000-agent arena on historical data,<br/>results hidden from agents, darwinian selection,<br/>LLM breeder (AI-Engine), six judging criteria"]
    MA["Morphological Analysis"] --> C["Configuration grid 1A 2A 3A 4B 5B 6B 7A<br/>multi-option rows become genome dimensions"]
    FA["Failure Analysis"] --> P["Three-stage pipeline: backtest, paper, real<br/>slow promotion, instant demotion"]
    R["Web research by the coach"] --> V
    R --> C
    V --> PLAN["docs/04-plan-ai-arena.md"]
    C --> PLAN
    P --> PLAN
```

**Mind Mapping** built the core vision, mostly from the owner's ideas: a trading-data history as the foundation; a population of agents (100 strategies x 100 parameter sets); everything tested on history with the results hidden from the agents; losers killed, winners kept; an LLM "AI-Engine" that monitors, judges, sets parameters and invents variations. The coach added the multiple-testing trap and the time vault, the six judging criteria (drawdown, regularity, sample size, robustness, behavior per regime, net gain) and the control agents ("do nothing", "buy and hold BTC").

**Morphological Analysis** fixed one value per design parameter:

| # | Parameter | Choice | Code |
|---|---|---|---|
| 1 | Role of the LLM | Breeder of the arena (AI-Engine) | 1A |
| 2 | Trading horizon | Minutes | 2A |
| 3 | Market | Spot only | 3A |
| 4 | Asset universe | Top 20 | 4B |
| 5 | Signal source | ML signals | 5B |
| 6 | Execution autonomy | Automatic, capped at 200 EUR | 6B |
| 7 | Evolution rhythm | Daily | 7A |

The owner then proposed that a parameter can hold several options at once; the coach turned those rows into **dimensions of the population**, so the arena explores the grid itself instead of a human picking one cell. This is why every arena genome carries its own signal sources, basket and order type.

**Failure Analysis** produced the three-stage pipeline (backtest, then paper "Fake Engine", then real money) with an asymmetry: promote slowly on criteria and minimum duration, demote instantly on a loss threshold. The owner shortened the paper stage from the proposed 14 days to 5 days, keeping the 100-trade condition.

## From the session to the code

Each decision of the session is traceable. The plan [`docs/04-plan-ai-arena.md`](./04-plan-ai-arena.md) opens with a decision table whose "Origine" column says who made each decision (owner, coach, or both). The plan was then cut into ordered lots in [`tasks/10-ai-arena.md`](../tasks/10-ai-arena.md), and each architecture choice was written as an ADR before implementation.

| Session decision | Plan / ADR | Where it lives in the code |
|---|---|---|
| Arena of rule-based agents evolved on history | [ADR-031](./decisions.md) | `backend/app/arena/` |
| Hide future results, time vault, anti-overfitting | ADR-031, ADR-032, ADR-034 | `backend/app/arena/judge.py` |
| Six judging criteria, controls, market-relative gain | ADR-031, ADR-035 | `backend/app/arena/judge.py` |
| Daily evolution (later several rounds per night) | ADR-033, ADR-035 | `backend/app/arena/pipeline.py`, `backend/app/core/scheduler.py` |
| Pre-trained ML models feeding agents | ADR-031, ADR-039 | `backend/app/arena/models/` |
| Top 20 universe, baskets of 1 to 20 cryptos | ADR-038 | `backend/app/arena/universe.py` |
| Three stages, 200 EUR cap, 3 agents at most, instant demotion | ADR-031, ADR-041 | `backend/app/arena/paper.py`, `backend/app/arena/live.py`, `backend/app/risk/arena_live_limits.py` |

Where the session and later evidence disagreed, the ADRs record the change. For example, ADR-035 replaced absolute gain by gain relative to the market, and ADR-036 made the stage-2 trade requirement follow each agent's own trading rhythm.

## The rules that frame the assistant

The brainstorming session explored freely. Implementation stays inside hard rules, in [`CLAUDE.md`](../CLAUDE.md):

- everything runs in paper / dry-run by default; real money only through switches a human operates on the Configuration page, with the owner-decided exceptions documented in [risk-and-safety.md](./risk-and-safety.md);
- the assistant never turns live mode on itself;
- strategies are pure functions; no LLM call in `strategies/`, `risk/` or `engines/`;
- every LLM call is logged with its model, cost and response;
- risk thresholds change only with an ADR;
- tests first for strategies, risk, satellite filters and backtests;
- one conventional commit per task, `tasks/STATUS.md` updated after each task.

## Running your own session

1. Install [uv](https://docs.astral.sh/uv/) and an AI coding assistant that supports skills (the project used Claude Code).
2. The `bmad` skill and the `core-tools` manifest are already in the repository. Ask the assistant to run `bmad setup` (or reinstall with `npx skills add bmad-code-org/BMAD-METHOD --skill bmad`) so the module's skills, including `bmad-brainstorming`, are available.
3. Ask for a brainstorming session ("help me brainstorm ..."). Pick a mode (Facilitator, Creative Partner, or Ideate for me) and a batch of techniques.
4. Outputs land in `_bmad-output/<session>/`. Turn the synthesis into a plan in `docs/`, cut it into a `tasks/` file, write the ADRs, then implement.


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
