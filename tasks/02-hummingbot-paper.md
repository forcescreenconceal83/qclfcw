# Phase 2 : Hummingbot en paper trading

Objectif : le core tourne en paper, le control plane le voit.

## Tâches
1. `infra/hummingbot/` : conteneur Hummingbot, config stratégie funding rate arbitrage avec les seuils de la phase 1, mode paper.
2. `backend/app/engines/base.py` : interface `Engine` (positions(), pnl(), start(), stop(), status()).
3. `backend/app/engines/hummingbot.py` : adaptateur, lit positions et PnL (API Hummingbot ou base SQLite du conteneur).
4. `backend/app/reconcile/` : job toutes les 5 min, positions moteur vs. exchange via ccxt, écrit `risk_events` si écart.
5. Job journalier : calcule `pnl_daily` par moteur, avec `btc_hold_ref`.
6. Routes : `GET /portfolio`, `GET /positions`, `GET /pnl/daily`, `GET /engines`.
7. Frontend page Dashboard : PnL cumulé vs. BTC hold, exposition, statut moteurs.

## Fin de phase
- Hummingbot en paper depuis 48 h sans erreur
- Dashboard affiche positions et PnL réels du paper


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
