# Labo Freqtrade

## Role

Tester des idees de strategie sur bougies **sans risquer un euro**. Freqtrade tourne en dry-run force et ne peut pas passer d'ordre reel. Le control plane lit ses resultats et les affiche dans Backtests.

## Strategies presentes

- `TrendEmaCross` : croisement EMA rapide / lente avec filtre EMA 200, trailing stop.
- `TrendDonchian` : cassure du canal de Donchian, sortie sur le canal bas.
- `NewsSentiment` : EMA cross + score de sentiment quotidien par paire (fichier `sentiment.csv` produit par l'agent de veille). Freqtrade n'appelle jamais un LLM.

## Methode : walk-forward

Optimiser les parametres (hyperopt, 60 epoques) sur 12 mois, tester sur les 3 mois suivants jamais vus, glisser de 3 mois. Seuls les resultats hors echantillon comptent. Critere de sortie du labo : Sharpe > 1 et bat le panier en hold net de frais, sur toute la periode.

## Resultat (octobre 2024 a juillet 2026, 10 paires spot Bybit, 1 h)

Les trois strategies sont **rejetees** : EMA cross -61 %, Donchian -7,5 %, NewsSentiment -57 % (sans historique de sentiment, elle degenere en EMA cross), contre -39,5 % pour le panier en hold. Le suivi de tendance horaire sur les majeures n'a pas eu d'esperance positive nette de frais sur la periode (ADR-012).

## Commandes

```
make ft-download                              # bougies 3 ans
make ft-backtest STRATEGY=TrendDonchian       # backtest simple
make ft-walkforward STRATEGY=TrendDonchian    # walk-forward complet
```

Sans Docker : `FREQTRADE_BIN=/chemin/venv/bin/freqtrade make ft-walkforward ...` avec un venv Freqtrade natif (TA-Lib requis).

## Ajouter une idee

Ecrire la strategie dans `infra/freqtrade/user_data/strategies/`, la declarer dans `SPACES` du script de walk-forward si elle a des parametres de vente, lancer le walk-forward, lire le verdict. Aucune promotion en live sans decision ecrite dans docs/decisions.md.


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
