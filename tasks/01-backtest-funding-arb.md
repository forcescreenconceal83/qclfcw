# Phase 1 : backtest funding arb

Objectif : décider go / no-go sur la stratégie core avec des chiffres.

## Tâches
1. `backend/scripts/backfill_funding.py` : via ccxt, 2 ans d'historique de funding rates pour les 20 paires perp les plus liquides de l'exchange configuré. Stocke dans `funding_rates`. Idempotent (reprise possible).
2. `backend/scripts/backfill_ohlcv.py` : bougies 1h spot et perp sur les mêmes paires, 2 ans.
3. `backend/app/backtest/funding_arb.py` : moteur événementiel. Règles en fonction pure (`backend/app/strategies/funding_arb.py`) :
   - entrée si funding annualisé net > `entry_threshold` sur `lookback_days`
   - sortie si < `exit_threshold` sur `exit_days` ou distance de liquidation < `liq_min`
   - max `max_pct_per_pair` du capital, max `max_pairs`
   - frais maker/taker, slippage, coût de rotation
4. Rapport : rendement net annualisé, Sharpe, max drawdown, rotations, funding encaissé vs. frais, comparaison BTC hold. Sortie HTML dans `data/backtests/<run_id>/`.
5. Grille de sensibilité sur `entry_threshold` (10/15/20/30 %) et `exit_threshold` (0/5/8 %).
6. Tests unitaires sur les règles et sur le calcul de frais.

## Fin de phase
- Rapport produit sur données réelles
- Un paragraphe dans `docs/decisions.md` : seuils retenus et pourquoi, ou no-go


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
