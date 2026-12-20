# Demarrage

## Prerequis

- Docker (OrbStack ou Docker Desktop). C'est tout : `make dev` lance l'ensemble en conteneurs.
- En option pour travailler sans Docker : Python 3.12 + uv, Node 22.

## Lancer la plateforme

```
make dev
```

Cette commande construit et demarre tous les conteneurs : control-plane (backend, port 8100), frontend (port 5174), hummingbot-api (port 8001) avec son broker et sa base, freqtrade en dry-run (port 8081). Ouvrir http://localhost:5174.

`make down` arrete tout. `make logs` suit les journaux. `make dev-local` lance backend et frontend sans Docker (developpement).

## Premier passage dans la Configuration

1. **Fournisseur LLM** : choisir Anthropic ou OpenAI et coller la cle. Sans cle, la plateforme fonctionne en mode degrade (pas de score satellite, narrations deterministes).
2. **Exchange** : Bybit par defaut. Aucune cle n'est necessaire en paper (donnees publiques). Pour le live : cle trade only, retrait desactive.
3. **Discord** (optionnel) : onglet Notifications, URL du webhook d'un salon et identifiant utilisateur pour recevoir alertes, ordres, recommandations et resumes (voir le chapitre Risk).
4. **Capital de reference** : montant du run paper (10 000 USD par defaut), part satellite (10 %).
5. Bouton **Tester** sur chaque groupe.

## Donnees historiques et backtests

```
make backfill    # 2 ans de funding et de bougies 1 h Bybit, 20 paires
make backtest    # rapport funding arb dans data/backtests/<run_id>/report.html
make ft-download # 3 ans de bougies pour le labo Freqtrade
make ft-walkforward STRATEGY=TrendEmaCross
```

Les rapports apparaissent dans la page Backtests.

## Ce qui tourne tout seul

| Job                                                            | Frequence       |
| -------------------------------------------------------------- | --------------- |
| Tick du core paper (regles funding arb)                        | 5 min           |
| Execution satellite (expirations, entrees approuvees, sorties) | 5 min           |
| Filtres + scoring satellite                                    | 1 h             |
| Sourcing satellite                                             | 6 h             |
| Monitor risk                                                   | 1 min           |
| Synchronisation des moteurs externes                           | 1 min           |
| Reconciliation                                                 | 5 min           |
| PnL journalier                                                 | 1 h             |
| Narration des positions                                        | 10 min          |
| Veille (news, sentiment)                                       | 06:30 UTC       |
| Post-mortem                                                    | lundi 07:00 UTC |

Les jobs ne tournent que si le backend tourne : laisser `make dev` (ou `make up` sur un serveur) actif pendant le run paper.

## Tests

```
make test
```

Lance ruff, mypy strict, pytest, eslint, tsc et vitest.


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
