# Plateforme crypto quantitative avec IA en support

Version 0.1 (draft) - 13 septembre 2026

## 1. Objectif

Plateforme personnelle de trading crypto à espérance positive, pilotée par des règles quantitatives. L'IA (LLM) n'est jamais dans la boucle de décision d'achat/vente. Elle sert à :

- construire la plateforme (Claude Code)
- sourcer et scorer des opportunités (input des règles, pas décision)
- expliquer chaque position dans le dashboard
- produire un post-mortem hebdomadaire

Capital de test : 100 EUR. Montée en charge par paliers uniquement si les métriques tiennent.

## 2. Stratégies

### 2.1 Core (90 % du capital) : funding arbitrage

- Long spot + short perpétuel sur la même paire, delta-neutre.
- Revenu : funding rate encaissé toutes les 8 h.
- Règles :
  - Entrée si funding annualisé net > 15 % sur 7 jours glissants
  - Sortie si funding annualisé net < 5 % sur 3 jours ou si distance de liquidation < 25 %
  - Max 20 % du core par paire, max 5 paires ouvertes
  - Frais et slippage inclus dans le calcul de rendement net
- Risques : liquidation du short, frais de rééquilibrage, delisting, changement de règles exchange.

### 2.2 Satellite (10 % max du capital) : nouveaux tokens à potentiel

C'est la poche spéculative. Elle est plafonnée, isolée comptablement, et peut aller à zéro sans mettre en danger le core.

Principe : la news ne déclenche jamais un achat. Elle sert à constituer une liste de candidats, qui passent ensuite des filtres durs. Seuls les survivants sont éligibles à une règle d'entrée mécanique.

**Étape 1 : sourcing (LLM + APIs)**
- Sources : annonces de listing (Binance, OKX, Coinbase, Kraken), CoinGecko "recently added", DexScreener nouveaux pools, X/Telegram des projets, CryptoPanic.
- L'agent de veille produit une fiche par token : nom, chaîne, date de lancement, narratif, équipe, backers, liens.

**Étape 2 : filtres durs (code, pas LLM)**
Un token est rejeté si une seule condition échoue :
- Liquidité on-chain ou carnet < 500 k USD
- Contrat non vérifié, propriété non renoncée ou mint illimité (check GoPlus / Token Sniffer)
- Top 10 wallets détiennent > 50 % de la supply
- Pas de listing sur un CEX tier 1 ou 2 dans les 30 jours ni annoncé
- Âge < 72 h (on laisse passer le pump/dump initial)
- Volume 24 h < 20 % de la liquidité (marché mort ou wash trading)

**Étape 3 : scoring LLM (0 à 100)**
Sur les survivants, l'agent d'analyse note : crédibilité de l'équipe, backers, utilité réelle, traction mesurable (users, TVL, revenus), qualité et cohérence des news, signaux de shill. Le score est un input, avec justification stockée.

**Étape 4 : règle d'entrée mécanique**
- Score >= 70 et filtres verts
- Taille : 2 % du capital total par token, max 5 tokens ouverts
- Ordre limite uniquement, jamais market

**Étape 5 : règle de sortie mécanique**
- Stop loss : -40 %
- Take profit partiel : vendre 50 % à +100 %, le reste avec trailing stop 30 %
- Sortie forcée si un filtre dur repasse rouge (liquidité retirée, etc.)
- Sortie temporelle : 60 jours max sans TP atteint

**Hypothèse à valider en paper trading** : sur 100 tokens filtrés, il faut qu'une poignée de x5-x10 compense les pertes. Si après 3 mois la poche est en dessous de -30 % ou sous le core, on la coupe.

### 2.3 Hors scope V1
Trend following, market making, DeFi yield. Envisageables en V2 une fois le core stable.

## 3. Architecture

```
+------------------+     +-------------------+     +------------------+
|  Frontend React  | <-> |  Backend FastAPI  | <-> |  SQLite          |
|  (Vite, TS)      |     |  (Python 3.12)    |     |  (WAL mode)      |
+------------------+     +-------------------+     +------------------+
                                  |
              +-------------------+-------------------+
              |                   |                   |
       +------v------+    +-------v-------+   +-------v-------+
       |  Scheduler  |    |  Exchanges    |   |  Agents LLM   |
       |  (APScheduler)   |  (ccxt)       |   |  (Anthropic)  |
       +-------------+    +---------------+   +---------------+
```

Monorepo :
```
crypto-platform/
  backend/
    app/
      api/          routes FastAPI
      core/         config, logging, sécurité
      data/         collecte OHLCV, funding, on-chain
      strategies/   funding_arb.py, new_tokens.py (règles pures)
      execution/    ordre, reconciliation, paper/live
      risk/         limites, kill switch
      agents/       veille, analyse, explication, post-mortem
      backtest/     moteur + rapports
      models/       SQLAlchemy
    tests/
  frontend/
    src/
      pages/        Dashboard, Positions, Candidats, PostMortem, Backtest
      components/
      api/
  scripts/          backfill, migrations
  docker-compose.yml
```

## 4. Backend

### 4.1 Stack
- Python 3.12, FastAPI, SQLAlchemy 2, Pydantic 2
- ccxt (exchanges), APScheduler (jobs), httpx (APIs externes)
- anthropic SDK (agents), structlog (logs JSON)
- pytest, ruff, mypy

### 4.2 Modules

**data/**
- `collector_ohlcv` : bougies 1h et 1d, 2 ans d'historique
- `collector_funding` : historique funding par paire, toutes les 8 h
- `collector_onchain` : DexScreener, GoPlus, CoinGecko pour les candidats satellite
- `collector_news` : CryptoPanic + RSS + annonces listing, dédupliquées, stockées brutes

**strategies/**
- Fonctions pures : `(état_marché, portefeuille, params) -> liste de signaux`
- Aucun appel réseau, aucun LLM, 100 % testable
- Params versionnés en base (table `strategy_params`)

**execution/**
- Interface `Broker` avec deux implémentations : `PaperBroker` (simule frais, slippage, fills partiels) et `LiveBroker` (ccxt)
- Réconciliation toutes les 5 min : positions base vs. positions exchange, alerte si écart
- Idempotence : chaque ordre a un `client_order_id`, rejeu sans doublon

**risk/**
- Limites globales : exposition max, drawdown journalier max (kill switch à -5 % jour), distance de liquidation minimale
- Le kill switch coupe les nouvelles entrées et notifie ; ne ferme pas les positions core automatiquement
- Toute action du module risk est journalisée avec raison

**agents/**
- `veille_agent` : news -> résumé quotidien + fiches candidats (satellite)
- `analyse_agent` : fiche candidat -> score 0-100 + justification structurée (JSON)
- `explication_agent` : position + ses inputs -> narration en français pour le dashboard
- `postmortem_agent` : journal hebdo -> hypothèses d'amélioration (jamais appliquées automatiquement)
- Chaque appel LLM est stocké : prompt, réponse, modèle, coût, latence

**backtest/**
- Moteur événementiel simple sur données 1h
- Frais maker/taker et slippage paramétrables
- Sortie : PnL, Sharpe, max drawdown, win rate, comparaison BTC hold
- Rapport HTML versionné par run

### 4.3 API (extrait)
```
GET  /portfolio                 état global, PnL, exposition
GET  /positions?status=open     positions avec inputs et explication
GET  /positions/{id}            détail, historique, narration
GET  /candidates                tokens satellite avec filtres et score
POST /candidates/{id}/approve   validation manuelle optionnelle (V1 : requise)
GET  /pnl/daily                 série journalière net de frais
GET  /journal                   événements (ordres, risk, agents)
GET  /backtests                 runs et métriques
POST /backtests                 lancer un run avec params
GET  /postmortems               rapports hebdo
POST /killswitch                activer/désactiver
```

## 5. Modèle de données (SQLite)

```sql
exchanges        (id, name, mode paper|live, api_key_ref)
pairs            (id, exchange_id, symbol, type spot|perp, active)
ohlcv            (pair_id, ts, o, h, l, c, v)               -- index (pair_id, ts)
funding_rates    (pair_id, ts, rate, annualized)
news             (id, source, url, title, body, published_at, hash)
candidates       (id, token, chain, first_seen, source_news_ids,
                  filter_liquidity, filter_contract, filter_holders,
                  filter_listing, filter_age, filter_volume,
                  llm_score, llm_reasoning, status)
strategy_params  (id, strategy, version, params_json, created_at, active)
signals          (id, strategy, pair_id, ts, side, size, reason_json)
orders           (id, client_order_id, signal_id, exchange_order_id,
                  side, type, price, qty, filled_qty, fee, status, ts)
positions        (id, strategy, pair_id, opened_at, closed_at,
                  entry_price, exit_price, qty, pnl_net, funding_collected,
                  inputs_json, explanation_text, exit_reason)
pnl_daily        (date, strategy, pnl_net, fees, funding, exposure, btc_hold_ref)
risk_events      (id, ts, type, severity, details_json, action_taken)
llm_calls        (id, agent, ts, model, prompt_hash, response_json, cost_usd)
postmortems      (id, week, report_md, hypotheses_json, applied bool)
```

SQLite en mode WAL, sauvegarde quotidienne. Migration vers Postgres si multi-process ou > 5 Go.

## 6. Frontend

### 6.1 Stack
- React 19, TypeScript, Vite
- TanStack Query (données), Zustand (état UI)
- Tailwind + shadcn/ui
- Recharts pour les courbes, TanStack Table pour les tableaux

### 6.2 Pages

**Dashboard**
- PnL cumulé net vs. BTC hold (courbe)
- Gain/perte du jour, de la semaine, du mois
- Exposition par stratégie et par paire
- Distance de liquidation minimale (jauge)
- État du kill switch, dernières alertes risk

**Positions**
- Tableau : paire, stratégie, entrée, PnL, funding encaissé, distance liquidation
- Détail : inputs au moment de l'entrée, règle déclenchée, narration LLM, timeline des ordres, raison de sortie

**Candidats (satellite)**
- Pipeline visuel : sourcés -> filtrés -> scorés -> éligibles -> achetés
- Par token : 6 filtres (vert/rouge), score LLM, justification, news liées
- Bouton "approuver" (V1 : validation humaine obligatoire avant achat satellite)

**Journal**
- Flux chronologique : ordres, événements risk, appels agents, changements de params

**Backtests**
- Lancer un run, comparer plusieurs runs, voir courbes et métriques

**Post-mortem**
- Rapport hebdo, hypothèses proposées, statut (appliquée / rejetée / à tester)

## 7. Sécurité et ops

- Clés API exchange en "trade only", retrait désactivé, IP whitelist
- Secrets via variables d'environnement, jamais en base
- Backend et frontend derrière un reverse proxy avec auth (accès perso uniquement)
- Docker Compose : backend, frontend, scheduler
- Alertes Telegram : kill switch, écart de réconciliation, liquidation < 30 %, erreur API
- Logs JSON structurés, rétention 90 jours

## 8. Roadmap

**Semaine 1-2 : données et backtest**
- Backfill OHLCV + funding sur 20 paires, 2 ans
- Moteur de backtest, stratégie funding arb, premier rapport

**Semaine 3-4 : paper trading core**
- PaperBroker, scheduler, réconciliation, dashboard minimal
- Démarrage paper trading funding arb

**Semaine 5-6 : satellite**
- Collecte news + on-chain, filtres durs, agent de scoring
- Pipeline candidats en paper

**Semaine 7-8 : explication et post-mortem**
- Agent d'explication, page Positions complète, premier post-mortem

**Semaine 9-16 : paper trading complet, 8 semaines minimum**
- Critères de passage en réel : Sharpe > 1 sur le core, réconciliation sans écart, aucune erreur d'exécution non gérée

**Ensuite : 100 EUR réels**
- Test de l'exécution live (fills, latence, erreurs)
- Palier suivant uniquement si 4 semaines live cohérentes avec le paper

## 9. Critères d'arrêt

- Core : drawdown > 15 % ou Sharpe < 0,5 sur 3 mois -> révision des params, pas de scale
- Satellite : poche < -30 % après 3 mois -> arrêt de la stratégie
- Global : le LLM n'entre jamais dans la boucle de décision, quelle que soit la pression des résultats

## 10. Décisions ouvertes

- Exchange principal : Kraken (CLI, paper mode) vs. OKX/Bybit (meilleur univers perps)
- Validation humaine satellite : obligatoire en V1, automatisable en V2 si les backtests le justifient
- Stockage des news : brut intégral vs. résumé seul (coût vs. traçabilité)


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
