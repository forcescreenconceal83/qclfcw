# Système crypto autonome sur base open source

Version 0.1 (draft) - 13 septembre 2026

## 1. Principe

Ne pas réécrire ce qui existe. Réutiliser les moteurs d'exécution open source éprouvés, concentrer le code maison sur ce qui n'existe pas : le pipeline satellite, le dashboard explicatif et le post-mortem.

Objectif du système : espérance positive nette de frais, drawdown borné, montée en capital par paliers. La vitesse de gain vient du capital et de la composition, pas du levier.

Règle absolue : aucun LLM dans la boucle de décision d'achat/vente.

## 2. Vue d'ensemble

```
+--------------------------------------------------------------+
|                    Control Plane (maison)                     |
|  FastAPI + SQLite + React                                     |
|  - agrège les 3 moteurs                                       |
|  - risk global, kill switch                                   |
|  - pipeline satellite (filtres + scoring LLM)                 |
|  - dashboard explicatif, PnL, post-mortem                     |
+------------+------------------+---------------------+---------+
             |                  |                     |
   +---------v-------+  +-------v---------+  +--------v--------+
   |  Hummingbot     |  |  Freqtrade      |  |  Satellite      |
   |  funding arb    |  |  dry-run only   |  |  executor       |
   |  (core, 90 %)   |  |  (test d'idées) |  |  (maison, 10 %) |
   +-----------------+  +-----------------+  +-----------------+
             |                  |                     |
        CEX perps + spot    CEX spot            DEX + CEX spot
```

Trois moteurs, un seul plan de contrôle. Chaque moteur tourne dans son propre conteneur Docker et expose ses données (API ou base) au control plane.

## 3. Moteur core : Hummingbot (funding arbitrage)

### 3.1 Pourquoi Hummingbot
- Stratégie funding rate arbitrage déjà implémentée (spot long + perp short, gestion du delta)
- Connecteurs CEX spot et perps maintenus
- Mode paper trading natif
- API et base interne consultables

### 3.2 Configuration
- Exchange : OKX ou Bybit (univers perps large, funding fréquent), Kraken en alternative
- Paires : top 20 par volume perp, hors stablecoins
- Paramètres initiaux (à calibrer en backtest) :
  - Entrée si funding annualisé net > 15 % sur 7 jours glissants
  - Sortie si < 5 % sur 3 jours ou distance de liquidation < 25 %
  - Max 20 % du core par paire, max 5 paires
  - Levier 1x sur le short (marge = valeur notionnelle)
- Frais et slippage renseignés dans la config pour un PnL réaliste

### 3.3 Ce que le control plane fait en plus
- Lit les positions et le PnL de Hummingbot toutes les minutes
- Réconcilie avec l'exchange via ccxt
- Applique le risk global (voir section 7) : peut stopper Hummingbot
- Stocke les inputs de chaque position pour l'explication

### 3.4 Backtest préalable
Hummingbot ne backteste pas le funding arb. Script maison :
- Récupération de 2 ans de funding rates (ccxt, API exchange)
- Simulation des règles d'entrée/sortie avec frais
- Rapport : rendement net annualisé, drawdown, nombre de rotations, sensibilité aux seuils
Ce script est le premier livrable du projet.

## 4. Moteur test : Freqtrade (dry-run uniquement)

Rôle : laboratoire. Sert à tester des idées de stratégie sur bougies, y compris l'idée initiale "tendance + news", sans risquer un euro.

- Toujours en dry-run
- Stratégies Python : trend following (EMA cross, Donchian), et une stratégie "news sentiment" où un score LLM quotidien est injecté comme indicateur externe
- Backtest sur 3 ans, hyperopt avec walk-forward pour éviter le surapprentissage
- Critère de sortie du labo : Sharpe > 1 et bat BTC hold sur 3 ans net de frais. Alors seulement une stratégie peut être promue en exécution réelle (V2)

Le control plane lit les résultats de dry-run et les affiche dans la page Backtests. Aucune promotion automatique.

## 5. Moteur satellite (maison) : nouveaux tokens

Poche plafonnée à 10 % du capital, comptabilité isolée, peut aller à zéro.

### 5.1 Pipeline
1. Sourcing (agent LLM + APIs) : annonces listing CEX, CoinGecko recently added, DexScreener nouveaux pools, CryptoPanic. Une fiche par token.
2. Filtres durs (code) : rejet si liquidité < 500 k USD, contrat non vérifié ou mint illimité (GoPlus), top 10 wallets > 50 %, âge < 72 h, volume 24 h < 20 % de la liquidité, aucun listing CEX tier 1-2 dans les 30 jours ni annoncé.
3. Scoring LLM 0-100 sur les survivants : équipe, backers, utilité, traction mesurable, cohérence des news, signaux de shill. Justification JSON stockée.
4. Entrée mécanique : score >= 70, filtres verts, 2 % du capital total par token, max 5 tokens, ordre limite uniquement.
5. Sortie mécanique : stop -40 %, TP 50 % à +100 % puis trailing 30 %, sortie forcée si un filtre repasse rouge, sortie temporelle à 60 jours.

### 5.2 Exécution
- DEX : Jupiter (Solana) ou 0x/1inch (EVM) via wallet dédié, montant plafonné, gas budgété
- CEX spot via ccxt si le token est listé
- Simulation de transaction avant envoi (revert, taxe cachée)
- Wallet satellite séparé du core, clés jamais sur le control plane public

### 5.3 Validation
- V1 : validation humaine obligatoire avant chaque achat (bouton dans le dashboard, expiration 24 h)
- V2 : automatique si 3 mois de paper montrent une espérance positive

## 6. Control plane (maison)

### 6.1 Stack
- Backend : Python 3.12, FastAPI, SQLAlchemy 2, APScheduler, ccxt, httpx, anthropic SDK
- Base : SQLite en mode WAL, sauvegarde quotidienne
- Frontend : React 19, TypeScript, Vite, TanStack Query, Tailwind, shadcn/ui, Recharts
- Déploiement : Docker Compose sur VPS (Hetzner), reverse proxy avec auth

### 6.2 Modules backend
- `engines/` : adaptateurs Hummingbot, Freqtrade, Satellite (interface commune : positions, PnL, start, stop)
- `reconcile/` : positions déclarées vs. exchange, toutes les 5 min
- `risk/` : limites globales et kill switch
- `satellite/` : sourcing, filtres, scoring, exécution
- `agents/` : veille, analyse, explication, post-mortem (chaque appel stocké avec coût)
- `backtest/` : funding arb + lecture des résultats Freqtrade
- `api/` : routes

### 6.3 Modèle de données (extrait)
```sql
engines          (id, name, mode paper|live, status, last_seen)
positions        (id, engine, strategy, pair, opened_at, closed_at,
                  entry_price, exit_price, qty, pnl_net, fees, funding,
                  inputs_json, explanation_text, exit_reason)
pnl_daily        (date, engine, pnl_net, fees, funding, exposure, btc_hold_ref)
candidates       (id, token, chain, first_seen, filters_json, llm_score,
                  llm_reasoning, status, approved_by, approved_at)
funding_rates    (pair, ts, rate, annualized)
news             (id, source, url, title, published_at, hash)
risk_events      (id, ts, type, severity, details_json, action)
llm_calls        (id, agent, ts, model, response_json, cost_usd)
postmortems      (id, week, report_md, hypotheses_json, applied)
strategy_params  (id, engine, version, params_json, active)
```

### 6.4 API (extrait)
```
GET  /portfolio              PnL global et par moteur, exposition
GET  /positions              toutes positions, filtres par moteur
GET  /positions/{id}         inputs, narration, timeline
GET  /candidates             pipeline satellite
POST /candidates/{id}/approve
GET  /pnl/daily
GET  /risk/events
POST /risk/killswitch
GET  /backtests
GET  /postmortems
```

### 6.5 Pages frontend
- Dashboard : PnL cumulé net vs. BTC hold, jour/semaine/mois, exposition par moteur, distance de liquidation min, état kill switch
- Positions : tableau + détail (pourquoi ouverte, pourquoi fermée, attendu vs. réalisé)
- Candidats : pipeline visuel, 6 filtres, score, justification, bouton approuver
- Journal : ordres, événements risk, appels agents
- Backtests : funding arb et runs Freqtrade
- Post-mortem : rapport hebdo, hypothèses, statut

## 7. Risk global

- Drawdown journalier global > 5 % : kill switch, plus aucune nouvelle entrée sur aucun moteur
- Distance de liquidation core < 20 % : réduction automatique du short
- Écart de réconciliation non expliqué : stop du moteur concerné, alerte
- Satellite < -30 % sur 3 mois : arrêt de la stratégie
- Toute action risk journalisée avec raison, notification Telegram

## 8. Rôle de l'IA

- Construction : Claude Code écrit le control plane, les adaptateurs, les scripts de backtest
- Sourcing et scoring satellite : input des règles, jamais décision
- Explication : narration en français par position à partir des inputs stockés
- Post-mortem hebdo : lecture du journal, hypothèses d'amélioration, appliquées par l'humain après backtest
- Veille ops : alerte si un exchange change ses règles de funding, marge ou listing

## 9. Sécurité

- Clés API exchange en "trade only", retrait désactivé, IP whitelist
- Wallet satellite dédié, montant plafonné, clé sur le serveur d'exécution uniquement
- Secrets en variables d'environnement
- Accès dashboard par auth, jamais exposé sans reverse proxy
- Logs JSON, rétention 90 jours

## 10. Roadmap

**Semaine 1 : backtest funding arb**
- Collecte 2 ans de funding sur 20 paires, script de simulation, rapport
- Décision go/no-go sur les seuils

**Semaine 2-3 : Hummingbot en paper**
- Config, connecteur exchange, démarrage paper trading
- Control plane minimal : lecture positions, PnL journalier, dashboard page 1

**Semaine 4-5 : Freqtrade labo**
- Stratégies trend et news en dry-run, backtests 3 ans, page Backtests

**Semaine 6-8 : satellite en paper**
- Sourcing, filtres, scoring, exécution simulée, page Candidats

**Semaine 9-10 : explication et post-mortem**
- Agent d'explication, page Positions complète, premier rapport hebdo

**Semaine 11-18 : paper complet, 8 semaines minimum**
- Critères de passage en réel : Sharpe core > 1, réconciliation propre, zéro erreur d'exécution non gérée

**Ensuite : 100 EUR réels sur le core uniquement**
- Test des fills, latence, erreurs API
- Palier suivant après 4 semaines live cohérentes avec le paper
- Satellite en réel seulement après 3 mois de paper positif

## 11. Décisions ouvertes

- Exchange principal : OKX vs. Bybit vs. Kraken
- Chaîne satellite prioritaire : Solana (volume nouveaux tokens) vs. Base (EVM, outillage)
- Hébergement : VPS unique vs. exécution séparée du dashboard


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
