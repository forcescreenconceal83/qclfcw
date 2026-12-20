# Phase 6 : agents LLM de support

## Tâches
1. `agents/base.py` : wrapper anthropic, sortie JSON validée par Pydantic, journalisation `llm_calls`, budget quotidien en USD.
2. `agents/veille.py` : quotidien. Résumé des news top crypto, score sentiment par paire (export `data/sentiment.csv` pour Freqtrade), alertes ops (changement règles exchange).
3. `agents/explication.py` : à l'ouverture et à la fermeture d'une position, génère `explanation_text` en français à partir de `inputs_json` uniquement. Interdit d'inventer un input absent.
4. `agents/postmortem.py` : hebdomadaire. Lit positions, risk_events, pnl_daily. Produit `report_md` et `hypotheses_json` (chaque hypothèse : paramètre, valeur proposée, justification, backtest requis oui/non). Jamais appliqué automatiquement.
5. Routes `GET /postmortems`, `GET /positions/{id}` avec narration.
6. Frontend : détail Position (inputs, règle, narration, timeline), page Post-mortem.

## Fin de phase
- Chaque position ouverte a une narration
- Premier rapport hebdo produit


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
