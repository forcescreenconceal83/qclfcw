# Phase 3 : risk global et kill switch

## Tâches
1. `backend/app/risk/limits.py` : seuils (drawdown jour 5 %, liq min 20 %, écart réconciliation), lus depuis `strategy_params`.
2. `backend/app/risk/monitor.py` : job toutes les minutes, évalue les limites, écrit `risk_events`, déclenche actions (stop moteur, réduction short via adaptateur).
3. Kill switch : `POST /risk/killswitch`, état persistant, bloque toute nouvelle entrée sur tous les moteurs.
4. Notifications Telegram (bot token en env) pour chaque événement severity >= warning.
5. Frontend : bandeau kill switch, page Journal (risk_events, ordres, appels agents).
6. Tests : chaque limite déclenche la bonne action.

## Fin de phase
- Simulation d'un drawdown > 5 % en paper déclenche le kill switch et la notification


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
