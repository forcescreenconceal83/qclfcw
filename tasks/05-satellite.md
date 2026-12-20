# Phase 5 : satellite nouveaux tokens (paper)

Poche 10 % max, comptabilité isolée. Voir spec section 5.

## Tâches
1. `satellite/sourcing.py` : collecteurs CoinGecko recently added, DexScreener nouveaux pools, annonces listing CEX (pages officielles), CryptoPanic. Une fiche par token dans `candidates`, dédup par (chain, contract).
2. `satellite/filters.py` : 6 filtres durs en fonctions pures, données via GoPlus (contrat), DexScreener (liquidité, volume), explorer (holders). Résultat `filters_json` avec valeur mesurée et seuil par filtre. Tests unitaires obligatoires.
3. `satellite/scoring.py` : appel LLM structuré (JSON) sur les survivants uniquement, score 0-100 et justification. Journalisé dans `llm_calls`.
4. `satellite/rules.py` : entrée et sortie mécaniques (fonctions pures), tests.
5. `satellite/executor.py` : PaperBroker d'abord. Simulation de fill avec slippage réaliste DEX.
6. Validation humaine : `POST /candidates/{id}/approve`, expiration 24 h.
7. Frontend page Candidats : pipeline visuel, filtres vert/rouge, score, justification, bouton approuver.
8. Job d'exécution des sorties toutes les 5 min.

## Fin de phase
- Pipeline tourne en paper depuis 2 semaines
- PnL satellite visible séparément dans le dashboard


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
