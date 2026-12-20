# LLM agents

LLM agents read, score, summarize and explain. **None of them places an order or moves funds.** Their outputs are stored in the database, and deterministic rules decide what, if anything, to do with them. Every call is logged with its model, cost and raw response.

## Where LLMs are allowed, and where they are forbidden

| Area | LLM calls | Why |
|---|---|---|
| `backend/app/agents/` | Allowed | All LLM calls live here, through one client (`agents/base.py`) |
| `backend/app/satellite/scoring.py` | Allowed | Scores filtered tokens; the score is an input, approval is human |
| `backend/app/strategies/` | **Forbidden** | Strategies are pure functions: `(state, portfolio, params) -> signals`, no I/O |
| `backend/app/risk/` | **Forbidden** | Limits and breakers must be deterministic and testable |
| `backend/app/engines/` | **Forbidden** | Execution paths never wait on, or depend on, a model |

Engines and strategies may **read stored LLM outputs** as data (for example AutoCryptoBot reads conviction rows from `autobot_ai_views` and sentiment from `asset_sentiment`), but they never invoke a model. A quick check: `grep -rn "call_json" backend/app` only returns files under `agents/` and `satellite/scoring.py`.

History: the original spec had an absolute rule "no LLM in the buy/sell decision loop". The owner removed that sentence from `CLAUDE.md` when the AI Arena was created ([ADR-031](../decisions.md)), but the ban on LLM calls in `strategies/`, `risk/` and `engines/` remains a non-negotiable rule. In the arena, the LLM composes strategy genomes from a fixed vocabulary; it never writes code and never trades.

## The agents

| Agent (`llm_calls.agent`) | Module | Cadence | What it does | Effect on trading |
|---|---|---|---|---|
| `veille` (watch) | `agents/veille.py` | Daily 06:30 UTC | Summary of the last 24 h of news, sentiment score per pair, alerts if an exchange changes funding, margin or listing rules | Writes `sentiment.csv` for the Freqtrade `NewsSentiment` strategy; ops alerts become risk events |
| `satellite_scoring` (analysis) | `satellite/scoring.py` | Hourly, survivors of the hard filters only | Token score 0-100 with sub-scores and justification | Score of 70+ makes a candidate eligible for **human** approval |
| `explication` (explanation) | `agents/explication.py` | Every 10 minutes | French narrative for each position at open and close, built only from `inputs_json` | None (display only) |
| `postmortem` | `agents/postmortem.py` | Mondays 07:00 UTC | Weekly report from positions, risk events and daily PnL, plus improvement hypotheses | None: hypotheses are never applied automatically; a human applies them after a backtest |
| `revolutx_news` | `agents/revolutx_news.py` | At most every 6 h | Sentiment per Revolut X asset from the last 48 h of news, with cited facts | Can only make the advisor **more cautious** (`risk_only` mode, [ADR-022](../decisions.md)) |
| `revolutx_explain` | `agents/revolutx_news.py` | On click ("Expliquer") | Reads a recommendation: summary, risks, news, coherence verdict | None: never changes amount or rule |
| `opportunity_study` | `agents/opportunity_study.py` | At most every 12 h | Potential score and thesis for lesser-known assets, catalysts kept only if their source was provided and is factual | AI part of a score; the quantitative part must reach 50/100 on its own ([ADR-023](../decisions.md)) |
| `news_digest` | `agents/news_digest.py` | Every 6 h and each morning (07:00 Paris by default) | Themes, per-asset summary, calendar, points to watch; every fact must cite a provided article | None on rules; context for AutoCryptoBot's outlook ([ADR-027](../decisions.md)) |
| `autobot_outlook` | `agents/autobot_outlook.py` | Every 4 h, only while a run is active | Conviction 0-100 per asset, horizon, thesis | Stored, then read by AutoCryptoBot's pure policy as 40 % of a combined score; no veto, never an amount ([ADR-028](../decisions.md)) |
| AI-Engine | `agents/arena_engine.py` | Arena generations | Proposes bounded, schema-validated genomes, explains rankings | See [../ai-arena/README.md](../ai-arena/README.md) |

The four agents of the original spec are the watch, analysis (satellite scoring), explanation and post-mortem agents. The others were added with the Revolut X page, AutoCryptoBot and the AI Arena.

News collection itself (`agents/news_sources.py`, 7 public RSS feeds, and `app/research/`) is mechanical: no LLM.

## The client: `agents/base.py`

`LlmClient.call_json(session, agent, system, user, schema)`:

1. Refuses the call if today's spend already reached the daily budget, and sends a Discord `ops` notification once.
2. Appends the JSON schema of the expected Pydantic model to the system prompt.
3. Calls the provider (`AnthropicTransport` or `OpenAITransport`).
4. Validates the response against the schema; an invalid response is an error, never a silent default.
5. Always writes a row to `llm_calls`, success or failure.

### `llm_calls` table

| Column | Content |
|---|---|
| `agent` | Agent name (see table above) |
| `ts` | UTC timestamp |
| `model` | Model actually used |
| `prompt_hash` | SHA-256 prefix of system plus user prompt |
| `input_tokens`, `output_tokens` | Token usage |
| `response_json` | Raw response text |
| `cost_usd` | Estimated cost |
| `ok`, `error` | Outcome |

Calls are visible on the Journal page (Agents tab).

## Providers and cost

| Setting | Default |
|---|---|
| `llm_provider` | `anthropic` (or `openai`, [ADR-014](../decisions.md)) |
| Anthropic model | `claude-sonnet-5` |
| OpenAI model | `gpt-4o-mini` |
| `llm_daily_budget_usd` | 5.0 USD, shared by all agents |

One provider is active at a time; it is chosen on the Configuration page and keys are stored in the encrypted secrets store. Cost is estimated from indicative per-million-token prices in `PRICES_PER_MTOK` (`agents/base.py`), for example 3 / 15 USD in / out for `claude-sonnet-5` and 0.15 / 0.60 USD for `gpt-4o-mini`. Unknown models fall back to 3 / 15 USD. Adjust the table if providers change their prices.

When the budget is reached, agents degrade until the next UTC day.

## Degraded mode without a key ([ADR-011](../decisions.md))

No code path depends on an LLM to function.

| Agent | Without key or budget |
|---|---|
| Watch | Neutral sentiment (0.0) exported for every pair |
| Satellite scoring | Deferred, candidate stays `filtered` |
| Explanation | Deterministic template narrative built only from `inputs_json` |
| Post-mortem | Factual report, no hypotheses |
| Revolut X news | No score; the advisor works without it |
| News digest | Ranked articles only (`sans_llm`) |

## Guardrails against invented facts

- The explanation agent receives only the stored inputs and must cite the values it used; it may not mention an input that is absent.
- The news digest and opportunity study drop any fact whose source article was not provided. Opportunity catalysts are kept only from factual source tiers (exchange, aggregator, data); social media is sentiment at best, never a fact.
- Outputs are JSON validated by Pydantic; malformed outputs are logged as errors.


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
