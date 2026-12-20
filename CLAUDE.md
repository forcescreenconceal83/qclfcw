# CLAUDE.md

Nom produit : Maz CryptoBot (le depot garde le nom crypto-platform).

Système crypto autonome à espérance positive, bâti sur des moteurs open source (Hummingbot, Freqtrade) plus un control plane maison (FastAPI + SQLite + React).

Lis d'abord `docs/02-spec-open-source.md` (spec de référence). `docs/01-spec-initiale.md` est l'historique, ne pas l'implémenter tel quel.

## Règles non négociables

1. Tout tourne en paper / dry-run par défaut. Le mode live s'active uniquement par les interrupteurs de la page Configuration (ADR-029, décision du propriétaire). Ne jamais basculer toi-même en live. Exception décidée par le propriétaire : la page Revolut X porte sur un compte réel, hors mode paper / live ; ses ordres passent par les contrôles d'ADR-021 (interrupteur dans Configuration, plafonds, confirmation humaine). Seconde exception décidée par le propriétaire : AutoCryptoBot passe des ordres réels sans confirmation par ordre, une fois son interrupteur activé par l'humain, avec un budget plafonné à 200 EUR (ADR-028, ADR-030). Troisième exception décidée par le propriétaire le 2026-11-04 : l'étage 3 de l'AI Arena passe des ordres réels sans confirmation par ordre, une fois l'interrupteur "Live AI Arena" activé par l'humain, avec un budget plafonné à 200 EUR, 3 agents au plus et une poche isolée (ADR-031, ADR-041).
2. Clés API exchange : trade only, retrait désactivé. Jamais en base, jamais en commit. Saisies dans l'UI et chiffrées dans `data/secrets.json.enc` (ADR-013) ; `.env` reste possible et est dans `.gitignore`.
3. Chaque position stocke ses inputs au moment de la décision (`inputs_json`). Sans inputs, pas de position.
4. Chaque appel LLM est journalisé dans `llm_calls` avec modèle, coût, réponse.
5. Les stratégies sont des fonctions pures : `(état, portefeuille, params) -> signaux`. Aucun I/O dedans.
6. Frais et slippage inclus dans tout calcul de PnL et tout backtest.
7. Pas de tirets cadratins (U+2014) dans le code, les commentaires, les docs ou l'UI.

## Stack

- Backend : Python 3.12, FastAPI, SQLAlchemy 2, Pydantic 2, APScheduler, ccxt, httpx, anthropic
- Base : SQLite, mode WAL, fichier `data/platform.db`
- Frontend : React 19, TypeScript, Vite, TanStack Query, Tailwind, shadcn/ui, Recharts
- Qualité : ruff, mypy strict, pytest ; eslint, prettier, vitest
- Infra : Docker Compose (control-plane, hummingbot, freqtrade)

## Structure

```
backend/app/
  api/         routes FastAPI
  core/        config, logging, db session
  engines/     adaptateurs Hummingbot, Freqtrade, Satellite (interface commune)
  reconcile/   positions déclarées vs. exchange
  risk/        limites globales, kill switch
  satellite/   sourcing, filtres durs, scoring LLM, exécution
  agents/      veille, analyse, explication, post-mortem
  backtest/    moteur funding arb, lecture résultats Freqtrade
  models/      SQLAlchemy
backend/scripts/   scripts one-shot (backfill, backtest)
backend/tests/
frontend/src/{pages,components,api}
infra/             docker-compose, configs Hummingbot et Freqtrade
tasks/             backlog ordonné, un fichier par phase
docs/              specs
```

## Conventions

- Langue : code et identifiants en anglais, commentaires, docs, UI et messages en français.
- Commits : conventional commits, un commit par tâche de `tasks/`.
- Tests avant fonctionnalité pour `strategies`, `risk`, `satellite/filters`, `backtest`.
- Config via Pydantic Settings, tout paramètre de stratégie versionné dans `strategy_params`.
- Logs JSON via structlog, jamais de `print`.
- Pas de dépendance ajoutée sans la noter dans `docs/decisions.md` avec la raison.

## Commandes

```
make setup        installe backend et frontend
make test         ruff + mypy + pytest + vitest
make dev          tout en conteneurs (control-plane, frontend, hummingbot, freqtrade)
make dev-local    backend (uvicorn --reload) et frontend (vite) sans Docker
make backtest     python backend/scripts/backtest_funding_arb.py
make up           docker compose up -d
```

Ports : backend 8100, frontend 5174, hummingbot-api 8001, freqtrade 8081. Les cles se saisissent dans la page Configuration (stockage chiffre dans `data/`, ADR-013), pas dans `.env`.

Crée le Makefile si absent.

## Ordre de travail

Suis `tasks/` dans l'ordre numérique. Ne passe pas à la phase suivante tant que les critères de fin de phase ne sont pas remplis. Mets à jour `tasks/STATUS.md` à chaque tâche terminée.

Quand une décision d'architecture n'est pas couverte par la spec, écris-la dans `docs/decisions.md` (format ADR court : contexte, décision, conséquences) avant d'implémenter.

## Ce que tu ne fais jamais

- Activer le mode live
- Modifier les seuils de risk (`risk/limits.py`) sans une entrée dans `docs/decisions.md`
- Ajouter un appel LLM dans `strategies/`, `risk/` ou `engines/`
- Committer un secret, une clé, un fichier `.env`


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
