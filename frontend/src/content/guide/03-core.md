# Core : funding arbitrage

## L'idee

Sur un perpetuel, les longs paient les shorts quand le funding est positif. En etant **short perp et long spot** de la meme quantite, on encaisse le funding sans exposition au prix (delta neutre). Le rendement vient du funding, les couts sont les frais des quatre legs, le slippage et la variation de base.

## Les regles (fonctions pures, `backend/app/strategies/funding_arb.py`)

- **Entree** : funding annualise net moyen sur 7 jours > seuil d'entree, et la fenetre de sortie (3 jours) n'est pas deja sous le seuil de sortie (anti-churn). On classe les paires eligibles par funding net decroissant et on ouvre jusqu'a 5 paires, 20 % du capital core par paire (spot + marge du short a levier 1).
- **Sortie** : funding annualise net moyen sur 3 jours < seuil de sortie, ou distance de liquidation du short < 25 %.
- **Net** = brut - amortissement des frais d'aller-retour sur 30 jours (environ 5 % annualise avec des frais taker).

Seuils actifs du run paper (version 1, apres backtest) : entree 10 %, sortie 0 %, ordres limite (frais maker). Les seuils de la spec (15 % / 5 %) sont dans la grille du rapport.

## Univers

Top 20 perps lineaires USDT Bybit par volume, hors stablecoins, avec marche spot actif et au moins 2 ans d'historique. Liste figee par le backfill dans `data/pairs.json`.

## Ce que dit le backtest (2024-09 a 2026-09)

Espérance positive et drawdown quasi nul, mais le regime de funding a ete bas : seulement 5 % des jours-paire au-dessus de 15 % annualise. Resultat : environ 1 % par an sur le capital total, capital investi 7 a 11 % du temps, aucune entree sur les 12 derniers mois. **Verdict : no-go pour du capital reel dans ce regime** (docs/decisions.md, ADR-008). Le paper continue pour mesurer la coherence paper vs backtest.

## Comment lire une position core

Dans la page Positions, une position core montre le funding annualise net a l'entree, le brut, l'amortissement des frais, les prix spot et perp, le notionnel par leg. La narration explique la decision avec ces seuls chiffres. La colonne funding se met a jour a chaque periode de funding encaissee.

## Paper vs live

En paper, le moteur `core_paper` applique les regles dans le control plane avec des fills simules. En live, le core est prevu sur Hummingbot (conteneur hummingbot-api) avec le controller funding rate arbitrage configure dans `infra/hummingbot/`. Le control plane lira alors ses positions et son PnL, et la reconciliation avec l'exchange devient active.


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
