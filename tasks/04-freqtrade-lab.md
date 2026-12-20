# Phase 4 : Freqtrade en laboratoire (dry-run)

Objectif : tester des idées de stratégie sans risque, y compris "tendance + news".

## Tâches
1. `infra/freqtrade/` : conteneur, dry-run forcé, exchange spot.
2. Stratégies dans `infra/freqtrade/user_data/strategies/` :
   - `TrendEmaCross.py`
   - `TrendDonchian.py`
   - `NewsSentiment.py` : lit un score quotidien par paire depuis `data/sentiment.csv` produit par l'agent de veille (phase 6). Le LLM n'est pas appelé depuis Freqtrade.
3. Backtests 3 ans, hyperopt avec walk-forward (train 12 mois / test 3 mois glissant).
4. `backend/app/engines/freqtrade.py` : adaptateur lecture seule (résultats dry-run et backtests).
5. Route `GET /backtests`, frontend page Backtests (comparaison de runs, courbes).

## Fin de phase
- Les 3 stratégies ont un rapport walk-forward
- Aucune n'est promue en live sans décision écrite dans `docs/decisions.md`


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
