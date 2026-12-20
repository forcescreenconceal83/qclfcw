# Vue d'ensemble

La plateforme est un systeme de trading crypto **a regles**, en paper par defaut, avec trois moteurs sous un seul plan de controle.

## Principe

- Les **regles quantitatives decident** (entrees, sorties, tailles, limites de risque). Elles sont ecrites comme des fonctions pures, testees, versionnees.
- Les **modeles de langage (LLM) ne decident jamais**. Ils sourcent des candidats, les notent, expliquent les positions en francais et redigent le post-mortem hebdomadaire. Chaque appel est journalise avec son cout.
- **Tout est paper** tant que l'humain n'a pas bascule en live (page Configuration), et le live n'est possible qu'apres 8 semaines de paper conformes aux criteres.
- **Frais et slippage** sont inclus dans tout calcul de PnL et de backtest.

## Les trois moteurs

| Moteur                      | Role                                                               | Part du capital | Etat                                                                      |
| --------------------------- | ------------------------------------------------------------------ | --------------- | ------------------------------------------------------------------------- |
| Core (funding arbitrage)    | Long spot + short perp pour encaisser le funding, delta neutre     | 90 %            | Paper dans le control plane (`core_paper`), Hummingbot prevu pour le live |
| Satellite (nouveaux tokens) | Filtres durs + score LLM + approbation humaine, sorties mecaniques | 10 % max        | Paper                                                                     |
| Freqtrade (labo)            | Tester des idees sur bougies (tendance, news) en dry-run           | 0               | Dry-run, aucune strategie promue                                          |

## Le control plane

Backend FastAPI + SQLite, frontend React. Il lit les donnees de marche publiques (Bybit via ccxt, DexScreener, GoPlus), applique les regles, simule les executions, surveille le risque (kill switch, distance de liquidation, reconciliation), et affiche tout : positions avec leurs inputs et leur narration, candidats, journal, backtests, post-mortem.

## Pages

- **Dashboard** : equity, PnL, exposition, moteurs.
- **Positions** : pourquoi ouverte, pourquoi fermee, attendu vs realise.
- **Candidats** : pipeline satellite et bouton Approuver.
- **Journal** : kill switch, evenements risk, ordres, appels LLM.
- **Backtests** : rapports core et labo.
- **Post-mortem** : rapport hebdo et hypotheses.
- **Configuration** : cles, fournisseur LLM, mode paper / live.

Chaque terme technique de l'interface porte une icone d'information qui ouvre son explication.


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
