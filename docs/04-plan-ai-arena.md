# Plan : AI Arena, quatrième système de Maz CryptoBot

Statut : proposé le 2026-11-02, révisé le même jour après une recherche de projets similaires (propositions P1 à P8 et P10 acceptées par le propriétaire). **Lots 10.0 à 10.11 livrés** (2026-11-02 et 2026-11-03), en service dans le conteneur ; lot 12 (étage 3) : code livré (ADR-041), signé par le propriétaire le 2026-11-04, interrupteur éteint jusqu'à son activation par le propriétaire ; lot 13 (revues) à venir. Décisions d'architecture : ADR-031, puis ADR-032 à ADR-035 (voir "Évolutions après livraison"). Tâches : `tasks/10-ai-arena.md`.

Source : session de brainstorming du 2026-11-01 et du 2026-11-02, compte rendu intégral dans `_bmad-output/brainstorm-ia-trading-crypto/brainstorm-ia-trading-crypto.md`, synthèse dans `synthese.md` du même dossier.

## Demande

1. Construire le système imaginé en brainstorming : une arène d'agents de trading testés sur l'historique, un AI-Engine (LLM) qui surveille, juge, paramètre et invente des variations, et un pipeline en trois étages (historique, Fake Engine, réel).
2. L'intégrer comme quatrième système de la plateforme, à côté de Revolut X, AutoCryptoBot et Fake Engine.
3. Le séparer des autres systèmes dans l'interface.
4. Télécharger et utiliser des modèles ML de trading déjà entraînés, pour profiter du travail existant (demande du propriétaire, 2026-11-02).

## Ce que le système doit faire (rappel des décisions)

| Sujet | Décision | Origine |
|---|---|---|
| Population | Jusqu'à 10 000 agents (100 stratégies x 100 paramétrages) ; en service : 5 000 agents par tour, 10 tours par nuit (ADR-035) | Propriétaire |
| Modèles | Modèles ML de trading pré-entraînés téléchargés et réutilisés | Propriétaire |
| AI-Engine | Surveille, juge, paramètre, invente des variations selon les résultats ; ne passe jamais d'ordre | Propriétaire |
| Configuration | 1A éleveur, 2A minutes, 3A spot, 4B top 20, 5B ML, 6B auto plafonné à 200 EUR, 7A évolution quotidienne (en plusieurs tours par nuit depuis ADR-033) | Propriétaire |
| Dimensions | Plusieurs options par paramètre possibles : elles deviennent des dimensions du génome | Propriétaire, prolongé par le coach |
| Critères | Les six critères : drawdown, régularité, taille d'échantillon, robustesse, tenue par régime, gain net ; gain jugé par rapport au marché depuis ADR-035 | Propriétaire |
| Jugement | Éliminatoires puis score ; verdicts PROMOUVOIR, MUTER, TUER | Coach, P7 |
| 0 survivant | Le classement existe toujours, le top 10 sert de base à la génération suivante | Propriétaire |
| Témoins | "Ne rien faire" et "acheter et garder du BTC" ; sous BTC conservé, élimination ("ne rien faire" n'élimine plus depuis ADR-035, sauf pour le passage au réel) | Coach, propriétaire |
| Données | Six familles : marché, dérivés, on-chain, sentiment, macro, état du compte | Propriétaire |
| Frais | Ordres limite maker à 0 % sur Revolut X, 0,09 % au marché | Propriétaire, vérifié |
| Pipeline | Historique, puis Fake Engine, puis réel ; chaque étage a son rythme | Propriétaire |
| Passage | On monte lentement, on redescend instantanément | Coach |
| Étage 2 | 5 jours minimum et 100 trades, test de dégradation, promotion hebdomadaire | Propriétaire (5 jours), coach |
| Étage 3 | Une promotion par semaine au plus, 3 agents au plus sur 200 EUR, rétrogradation immédiate | Coach |

## Ce qui existe déjà et ce qu'on en reprend

Recherche du 2026-11-02 sur GitHub et Hugging Face.

| Projet | Ce que c'est | Ce qu'on reprend |
|---|---|---|
| [Kronos](https://github.com/shiyu-coder/Kronos) (MIT, environ 45 000 étoiles) | Modèle de fondation pré-entraîné sur les bougies de plus de 45 marchés ; `NeoQuasar/Kronos-mini` (4,1 M), `Kronos-small` (24,7 M), `Kronos-base` (102 M) ; API `KronosPredictor.predict()` et `predict_batch()` ; réentraînement possible ; démo BTC/USDT | Les poids, et le code d'inférence copié dans `arena/models/vendor/kronos/` |
| [Chronos-Bolt et Chronos-2](https://huggingface.co/amazon/chronos-bolt-base) (Amazon, Apache 2.0) | Prévision de séries temporelles sans entraînement ; Bolt environ 600 fois plus rapide que Chronos ; environ 1,3 s (Bolt) et 9,8 s (Chronos-2) par prévision sur processeur dans une étude | Les poids via `chronos-forecasting` |
| [CryptoBERT](https://huggingface.co/ElKulako/cryptobert) | Sentiment crypto baissier, neutre, haussier, entraîné sur des posts crypto | Les poids via `transformers`, sur l'historique des news |
| [DARWIN](https://github.com/dobrinsm/darwin) (MIT, v0.1, très jeune) | Un LLM propose des stratégies en JSON à partir d'un vocabulaire fixe, sans écrire de code ; batterie de tests anti-fuite ; verdicts PROMOTE, MUTATE, KILL ; Sharpe hors échantillon en retirant une fenêtre ; survivants en paper | La conception (génome, anti-fuite, verdicts, statistiques), pas le code |
| [RD-Agent](https://github.com/microsoft/RD-Agent) (Microsoft, MIT, environ 15 000 étoiles) | Boucle LLM hypothèse, expérience, implémentation, évaluation, retour ; facteurs et modèles ; actions et Qlib uniquement | La boucle et la mémoire des hypothèses, pas le code |
| [vectorbt](https://github.com/Dreamsorcerer/vectorbt) | Backtest vectorisé (Numba), balayage de 10 000 combinaisons en exemple | Le balayage de la population (licence à vérifier avant ajout) |
| [intelligent-trading-bot](https://github.com/asavinov/intelligent-trading-bot) (environ 1 700 étoiles) | ML crypto à la minute, entraînement hors ligne et prédiction en ligne, scores de -1 à +1 | Les idées de variables et d'étiquettes pour la famille LightGBM |
| [FinRL-Crypto](https://arxiv.org/pdf/2209.05559) | Agents rejetés selon leur probabilité de surapprentissage (seuil 10 %) | Le test statistique dans le juge |
| Clones d'Alpha Arena (nof0, open-alpha-arena, crypto-trading-arena) | Des LLM qui décident chaque trade | Rien pour l'instant (P9 non retenue) |

Constat : aucun modèle crypto pré-entraîné "prêt à trader" et validé n'existe. Les modèles BTC publiés sur Hugging Face (LSTM, XGBoost) sont des expériences aux précisions non vérifiées. Les modèles retenus sont des modèles de prévision et de sentiment, qui fournissent des signaux et doivent prouver leur apport dans l'arène.

## État actuel de la plateforme (constats)

- **Navigation en applications** (travail non commité au 2026-11-02) : `frontend/src/lib/apps.ts` définit trois applications (`revolutx`, `autobot`, `fake-engine`) et des pages communes (News, Guide). `components/layout/app-switcher.tsx` affiche le sélecteur à droite de la barre du haut, `app-shell.tsx` montre les pages de l'application courante (`appForPath`). Ajouter une quatrième application revient à ajouter une entrée à `APPS`. Ce travail doit être commité avant le lot 1.
- **Moteurs existants** : `engines/paper_broker.py` (fills simulés avec frais et slippage), `engines/autobot_live.py` (ordres réels Revolut X, post-only, réservations, annulation après 55 min), `engines/registry.py`, `engines/market_data.py`.
- **Backtest** : `backtest/metrics.py`, `backtest/report.py`, `backtest/autobot.py` (walk-forward, ordres limite sans frais seulement s'ils sont touchés), en bougies 1 h.
- **Données** : table `ohlcv` dans SQLite (`data/platform.db`, 176 Mo), backfill Bybit public (`scripts/backfill_ohlcv.py`, qui sait déjà faire du `1m`). Funding Bybit en base. Table `news` (542 articles au 2026-09-14) et sentiment LLM par actif dans `asset_sentiment` (toutes les 6 h, sans historique profond). Aucune donnée minute.
- **LLM** : `agents/base.py` (JSON validé, journalisation `llm_calls`, budget quotidien, mode dégradé sans clé).
- **Dépendances** : ni `numpy`, ni `pandas`, ni `torch` dans le backend. Freqtrade (et FreqAI) tourne en natif dans un venv séparé (ADR-012).
- **Verdicts** : aucune stratégie de la plateforme n'a d'espérance positive démontrée (ADR-008, 012, 018, 020, 028).
- **Règles** : `CLAUDE.md` règle 1, le réel ne s'active que par les interrupteurs de Configuration, avec deux exceptions (Revolut X, AutoCryptoBot). L'étage 3 de l'arène en demande une troisième, à décider par le propriétaire.

## Principes transverses

- **Séparation stricte** : routes `/arena/...`, paquet `app/arena/`, tables `arena_*`, jobs, hooks et composants frontend propres (`api/arena.ts`, `components/arena/`). Aucune modification des pages, tables ou moteurs des trois autres systèmes. Points de contact : le sélecteur d'applications, la carte "Modes live" de Configuration (règle 1), et à l'étage 3 l'exclusion de la poche de l'arène dans le conseiller Revolut X et dans AutoCryptoBot.
- **Réutiliser avant de construire** : modèles téléchargés, vectorbt pour le balayage, conceptions de DARWIN, RD-Agent et FinRL-Crypto. Le code maison se limite à ce qui n'existe pas : simulation fine des ordres limite, juge, pipeline, interface.
- **Chaque modèle prouve son apport** : contrefactuel avec et sans le modèle.
- **Anti-fuite partout** : double horodatage des données, exécution à la bougie suivante, modèles évalués seulement après leur date de fin d'entraînement, LightGBM jamais entraîné sur la période de test.
- **Fonctions pures** (règle 5) : génome, simulateur fin, juge et règles de promotion sont purs et testés avant le code. Les I/O vivent dans les jobs, les runners et les adaptateurs de modèles.
- **Frais et slippage partout** (règle 6), y compris dans la passe rapide (frais pessimistes).
- **LLM hors du chemin des ordres** : l'AI-Engine vit dans `agents/arena_engine.py` et produit des génomes et des explications stockés, jamais un ordre. Aucun appel LLM dans `strategies/`, `risk/` ou `engines/`.
- **Inputs stockés** (règle 3) : chaque trade simulé ou réel garde le génome, les signaux et les prévisions de modèles vus au moment de la décision.
- **L'assistant n'active jamais l'étage 3.**

## Architecture

### Backend

```
backend/app/arena/
  store.py           bougies minute en fichiers numpy (data/arena/ohlcv/<paire>/<AAAA-MM>.npz), double horodatage
  models/            zoo de modèles pré-entraînés
    base.py          interface commune : predict(paire, fenetre) -> prévision datée, date de fin d'entraînement, version
    kronos.py        adaptateur Kronos (code d'inférence dans vendor/kronos/, licence MIT copiée)
    chronos.py       adaptateur Chronos-Bolt et Chronos-2
    cryptobert.py    sentiment des news
    lgbm.py          LightGBM par paire entraîné sur nos données (méthode FreqAI)
    registry.py      modèles actifs, dates de fin d'entraînement, résultats de la preuve d'apport
  signals.py         calcul et stockage des prévisions des modèles (data/arena/signals/), une fois pour tous les agents
  genome.py          graphe JSON à vocabulaire fixe, schéma, bornes, hachage, voisins
  bricks/            briques du vocabulaire (indicateurs, prévisions de modèles, sentiment, funding, conditions, sorties)
  sweep.py           passe rapide vectorbt sur toute la population
  simulate.py        passe fine maison : ordres limite post-only, fills si traversés, non-exécution, spread, sélection adverse
  judge.py           éliminatoires, Sharpe déflaté, probabilité de surapprentissage, Sharpe en retirant une fenêtre, robustesse, régimes, verdicts
  pipeline.py        promotion et rétrogradation entre étages
  evolve.py          mutation et croisement déterministes (repli sans LLM)
  nightly.py         run nocturne de l'étage 1
  paper.py           runner de l'étage 2
  live.py            runner de l'étage 3 (bloqué jusqu'à signature)
backend/app/agents/arena_engine.py   AI-Engine (boucle hypothèse, génome, test, retour, mémoire)
backend/app/models/arena.py          tables arena_*
backend/app/api/arena.py             routes /arena/...
backend/scripts/backfill_arena_1m.py backfill minute initial
backend/scripts/arena_models_pull.py téléchargement des poids des modèles (data/arena/models/, hors git)
```

### Tables

| Table | Contenu |
|---|---|
| `arena_genomes` | génome (JSON), hachage, parents, origine (`seed`, `mutation`, `ai_engine`, `temoin`), modèles écoutés |
| `arena_generations` | un run nocturne : fenêtres, effectifs, survivants, durée des deux passes, version des seuils |
| `arena_results` | résultat d'un génome dans une génération : métriques, verdict PROMOUVOIR / MUTER / TUER et motif, score, rang, coffre-fort |
| `arena_stage` | étage courant (1, 2, 3), historique des promotions et rétrogradations avec motif |
| `arena_models` | modèles du zoo : identifiant Hugging Face, version, date de fin d'entraînement et source, statut, apport mesuré |
| `arena_hypotheses` | mémoire de l'AI-Engine : hypothèse, génomes produits, résultat, leçon retenue |
| `arena_paper_orders`, `arena_paper_fills`, `arena_paper_books` | livre de l'étage 2, séparé du Fake Engine |
| `arena_live_orders`, `arena_live_books` | livre de l'étage 3 (bloqué) |
| `arena_ai_reviews` | explications et propositions de l'AI-Engine, lien vers `llm_calls` |

Seuils et poids du juge : `strategy_params` engine `arena`, versionnés.

### Frontend

Application "AI Arena" (identifiant `arena`), ajoutée à `APPS` dans `lib/apps.ts`, accueil `/arena`.

| Page | Route | Contenu |
|---|---|---|
| Vue d'ensemble | `/arena` | les trois étages et leurs effectifs, dernière génération, témoins, alertes |
| Classement | `/arena/classement` | agents filtrables par étage, verdict, modèles écoutés ; motifs |
| Fiche agent | `/arena/agents/:id` | génome lisible, métriques, courbe, historique d'étages, explication de l'AI-Engine |
| Générations | `/arena/generations` | historique des runs, survivants, mutations, apport de l'AI-Engine |
| Modèles | `/arena/modeles` | zoo : modèles, dates de fin d'entraînement, apport mesuré, statut |
| AI-Engine | `/arena/ai-engine` | hypothèses, propositions, leçons, coût LLM |
| Données | `/arena/donnees` | couverture et fraîcheur des bougies minute, prévisions, sentiment |
| Réglages | `/arena/reglages` | seuils et poids du juge, taille de population, horaires |

Le Guide et les News restent des pages communes ; un chapitre "AI Arena" est ajouté au Guide. Rien de l'arène n'apparaît dans les pages du Fake Engine, de Revolut X ou d'AutoCryptoBot.

## Lots

Chaque lot se termine par `make test` vert et la mise à jour de `tasks/STATUS.md`. Un commit par tâche. Les dépendances sont ajoutées dans le lot qui en a besoin.

### Lot 0 : décisions et préalables
- ADR-031 (écrit et révisé le 2026-11-02).
- Commit préalable de la navigation en trois applications (travail en cours non commité).
- `numpy` et `pandas` ajoutés au backend.

Fin : `make test` vert.

### Lot 1 : coquille de l'application, séparée
- `lib/apps.ts` : application `arena` et ses pages ; tests du sélecteur et d'`appForPath` pour `/arena/...`.
- Routes et pages vides avec état "pas encore de génération" ; `api/arena.ts` ; `components/arena/`.
- Backend : `api/arena.py` avec `GET /arena/overview` (état vide) ; tables créées.

Fin : on bascule sur AI Arena depuis le sélecteur, ses seules pages dans la barre latérale ; tests des trois autres applications verts.

### Lot 2 : données minute
- `scripts/backfill_arena_1m.py` : bougies 1 minute spot Bybit public des 20 paires du top 20 tradables sur Revolut X, 12 mois au départ, via `arena/store.py` avec double horodatage.
- Job incrémental et contrôle de fraîcheur ; page Données.

Fin : 12 mois x 20 paires sans trou non expliqué ; fenêtre de 90 jours lue en moins de 5 s.

### Lot 3 : zoo de modèles pré-entraînés (P1 à P4, P10)
- `torch` (processeur), `transformers`, `chronos-forecasting` ajoutés ; code d'inférence Kronos copié avec sa licence.
- `scripts/arena_models_pull.py` : téléchargement de Kronos-mini et Kronos-small, Chronos-Bolt (tiny puis base), Chronos-2, CryptoBERT.
- `arena/models/` : interface commune et adaptateurs ; `arena_models` avec la **date de fin d'entraînement sourcée** de chaque modèle.
- `arena/signals.py` : prévisions historiques toutes les 15 minutes (ou toutes les heures selon le temps mesuré), stockées une fois ; en direct, toutes les 15 minutes (même pas que l'historique, ADR-031, précisions du lot 10.3).
- CryptoBERT passé sur tout l'historique de `news` : sentiment daté par actif.
- Test anti-triche : un modèle ne produit aucune prévision exploitable avant sa date de fin d'entraînement.
- Page Modèles.

Fin : prévisions disponibles pour les 20 paires sur la période postérieure aux dates de fin d'entraînement ; temps de calcul mesuré et écrit dans le plan ; sentiment historique disponible.

#### Lot 3 : dates de fin d'entraînement retenues (2026-11-02)

| Modèle | Fin d'entraînement | Type | Source |
|---|---|---|---|
| Kronos-small | 2024-07-01 | documentée | arXiv 2508.02739v1, annexe D : « The pre-training data for Kronos extends up to June 2024 » |
| Kronos-mini | 2025-07-01 13:30 UTC | borne supérieure | absent de l'article (qui décrit small, base, large) ; commit des poids sur Hugging Face |
| Chronos-Bolt tiny | 2024-11-13 13:29 UTC | borne supérieure | carte sans date ; commit initial des poids sur Hugging Face |
| Chronos-Bolt base | 2024-11-13 13:08 UTC | borne supérieure | idem |
| Chronos-2 | 2025-10-30 14:59 UTC | borne supérieure | rapport arXiv 2510.15821v1 (17 octobre 2025) sans date de fin ni série crypto ; commit des poids |
| CryptoBERT | 2022-06-17 | documentée | carte Hugging Face : corpus StockTwits du 1er novembre 2021 au 16 juin 2022 |

Toutes ces dates précèdent la première bougie de l'arène (2025-11-02) : toute la période stockée est exploitable. Détail des sources dans `arena/models/registry.py` et la table `arena_models`.

#### Lot 3 : temps d'inférence mesurés (2026-11-02)

Apple M5 Pro (18 cœurs), torch 2.15 sur processeur, fenêtre de 512 bougies (Chronos) ou 512 barres de 15 minutes (Kronos), horizon 15 minutes, médiane de 2 ou 3 passages, `scripts/arena_signals.py bench`.

| Modèle | 1 prévision seule | par prévision, lot de 32 | par prévision, lot de 128 |
|---|---|---|---|
| Chronos-Bolt tiny | 2,7 ms | 0,35 ms | 0,30 ms |
| Chronos-Bolt base | 24 ms | 5,3 ms | 5,1 ms |
| Chronos-2 | 22,5 ms | 6,4 ms | 15,9 ms (lot 128 plus lent : lots de 32 retenus) |
| Kronos-mini, bougies 1 min (15 pas) | 125 ms | 82 ms | 81 ms |
| Kronos-small, bougies 1 min (15 pas) | 478 ms | 451 ms | 413 ms |
| Kronos-mini, barres 15 min (1 pas, retenu) | 21 ms | 14,5 ms | 13,9 ms (lot de 64) |
| Kronos-small, barres 15 min (1 pas, retenu) | 54 ms | 35 ms | 35 ms (lot de 64) |
| CryptoBERT (par article, 128 jetons) | | 31 ms (2 threads, machine chargée) | |

Les lignes Kronos en barres de 15 minutes ont été mesurées avec 4 threads pendant qu'un autre calcul tournait : ce sont des majorants. Plusieurs processus en parallèle n'aident pas : 12 processus Kronos à 1 thread donnent 8 prévisions par seconde au total, contre 12 pour un seul processus à 6 threads, et Chronos-Bolt base passe de 5 à plus de 200 ms par prévision quand la machine est saturée. Il faut calculer un modèle à la fois.

Ordres de grandeur pour un an au pas de 15 minutes (35 000 instants par paire) : Chronos-Bolt tiny 12 s par paire, Chronos-Bolt base et Chronos-2 3 à 4 min par paire, Kronos-mini 8 min par paire, Kronos-small 20 min par paire. Pour les 20 paires : environ 4 min, 1 h 10, 1 h 20, 2 h 40 et 7 h. En direct, un lot de 20 paires coûte moins de 1 s par modèle.

#### Lot 3 : ce qui est calculé et stocké (2026-11-02)

Bougies : 1 an (2025-11-02 au 2026-11-02) pour les 20 paires. Pas de 15 minutes sauf mention, horizon 15 minutes, `data/arena/signals/`, 12 Mo en tout.

| Modèle | Paires | Prévisions | Remarques |
|---|---|---|---|
| Chronos-Bolt tiny | les 20 paires | 700 213 | 35 000 par paire, 10 à 30 s par paire |
| Chronos-Bolt base | BTC, ETH, SOL | 105 033 | |
| Chronos-2 | BTC, ETH, SOL | 105 033 | |
| Kronos-mini | BTC, ETH, SOL | 103 599 | début le 2025-11-07 (5,3 jours de barres 15 min nécessaires) |
| Kronos-small | BTC, ETH, SOL, pas de 60 minutes | 25 899 | pas réduit à 60 minutes (60 à 95 ms par prévision, machine partagée) ; début le 2025-11-07 |
| CryptoBERT | 20 actifs + `MARKET` | 5 299 articles, 8 227 points | toute la table `news` (2025-12-29 au 2026-11-01), 165 s |

Extension aux 20 cryptos (ADR-039, du 2026-11-03 au 2026-11-04), calculée dans le conteneur par `data/history_chain.sh` (priorité basse, pause pendant le run de nuit) ; prévisions stockées au 2026-11-04, live compris :

| Modèle | Paires | Prévisions | Durée du dernier passage (reprises non comptées) |
|---|---|---|---|
| Chronos-Bolt base | les 20 paires | 704 283 | 4 h 26 |
| Kronos-small | les 20 paires, pas de 60 minutes | 174 320 | 2 h 55 (6 processus) |
| TiRex | les 20 paires | 705 183 | 29 min (6 processus, 1 thread) |
| Chronos-2 | les 20 paires | 704 883 | 4 h 16 (3 processus, 70 à 75 ms par prévision) |
| Kronos-mini | les 20 paires, début le 2025-11-07 | 695 963 | 4 h 04 (4 processus, environ 110 ms par prévision) |

Les huit modèles du zoo sont actifs (`arena_models.status = active`) et nourrissent le run de nuit et les prévisions en direct.

Temps réels observés : Kronos-mini 10 à 15 ms par prévision avec 8 threads (environ 7 min par paire), Chronos-Bolt base 6 à 7 ms, Chronos-2 9 à 12 ms ; deux ralentissements de 15 minutes inexpliqués pendant le calcul (charge d'autres processus de la machine). Reprise : `scripts/arena_signals.py history` saute les instants déjà stockés ; pour compléter les 20 paires des autres modèles, relancer modèle par modèle, un seul processus à la fois (voir mesures), soit environ 2 h pour Kronos-mini, 1 h chacun pour Chronos-Bolt base et Chronos-2. Le sentiment CryptoBERT est très optimiste en niveau (moyenne +0,31 sur `MARKET`, 74 % des articles au-dessus de +0,2) : modèle entraîné sur des messages StockTwits, appliqué ici à des titres de presse ; il vaut mieux lire ses variations que son niveau. Les prévisions de Kronos dépendent de son échantillonnage (un seul échantillon par prévision, graine fixée par lot) : elles sont plus bruitées que celles de Chronos (écart absolu moyen de 16 à 25 points de base contre 3 à 8) et une prévision peut changer légèrement si elle est recalculée dans un autre lot.

Preuve d'apport (lot 10.8, essai du 2026-11-02, deux nuits de 300 agents) : les prévisions des modèles actifs (Chronos-Bolt tiny, Kronos-mini) et le sentiment CryptoBERT sont branchés dans les deux passes du run nocturne. Écart de score moyen avec et sans le modèle : Chronos-Bolt tiny +0,025 puis +0,001, Kronos-mini +0,021 puis +0,009, CryptoBERT +0,0004 puis -0,091, sur 6 à 12 génomes par modèle ; aucun génome qui les écoute ne survit au juge. Pas d'avantage démontré ; la règle de retrait (3 générations mesurées sans apport) n'a encore touché aucun modèle. Détail au lot 8.

### Lot 4 : génome, briques et témoins (P5, tests d'abord)
- `arena/genome.py` : graphe JSON à vocabulaire fixe, schéma, bornes, hachage, génomes voisins.
- `arena/bricks/` : indicateurs (moyennes, Donchian, RSI, Bollinger, VWAP, volatilité), prévisions de chaque modèle du zoo, sentiment, funding, conditions, sorties (stop, prise de profit, durée maximale).
- Population de départ générée à partir d'une graine : environ 100 stratégies x 100 paramétrages ; témoins cash et BTC conservé.

Fin : génomes invalides rejetés ; population déterministe ; chaque brique testée sur séries synthétiques.

### Lot 5 : simulation en deux passes (P6, tests d'abord)
- `vectorbt` ajouté après vérification de sa licence (sinon, passe rapide dans le simulateur maison en mode simplifié).
- `arena/sweep.py` : passe rapide sur toute la population, frais pessimistes (0,09 % plus slippage).
- `arena/simulate.py` : passe fine sur les 500 meilleurs : post-only à 0 %, fill seulement si le prix traverse, annulation après délai, non-exécution comptée, spread, sélection adverse, exécution à la bougie suivante.
- Tests : maker 0 %, taker 0,09 %, ordre non traversé jamais rempli, aucune fuite du futur, idempotence, cohérence des deux passes sur un cas simple.

Fin : tests verts ; cas calculé à la main reproduit à 1 % près.

Mesures du 2026-11-02 (`scripts/arena_fast_pass.py`, Mac de développement, lecture seule de `data/arena/ohlcv/`) : population de départ de 1 000 agents plus les 2 témoins, 90 jours de bougies minute (129 600 bougies alignées) sur BTC, ETH et SOL.
- Passe rapide vectorbt : **22 s** pour les 1 002 agents (compilation numba et calcul des briques compris), mémoire maximale 2,5 Go, lots de 4 agents. Le cache global de vectorbt est désactivé : actif, il gardait chaque portefeuille en mémoire (9 Go). Des lots plus gros (32 agents) sont plus lents (35 s).
- Passe fine maison sur le top 500 plus les témoins : **2,7 s** (séries des briques déjà en cache). Sur les 1 002 agents : environ 50 s, coût dominé par les agents à forte rotation (jusqu'à 58 000 trades en 90 jours).
- Cohérence : corrélation de rang de Spearman de 0,91 entre les deux passes sur les 1 002 agents ; la passe rapide est plus pessimiste dans 94 % des cas (tout au marché, 0,09 % plus 0,1 % de slippage).
- Premier constat, indicatif et avant le juge du lot 6 : sur ces 90 jours, BTC conservé fait +22,6 % ; aucun des 500 agents retenus ne le bat en passe fine, 108 ont un rendement net positif.

### Lot 6 : juge renforcé (P7, tests d'abord)
- `arena/judge.py` : éliminatoires (trades minimum, drawdown maximal, gain net, témoins, probabilité de surapprentissage supérieure à 10 %), score (Sharpe déflaté, Sharpe hors échantillon en retirant une fenêtre, robustesse aux voisins, régimes, fenêtres gagnantes), coffre-fort, verdicts PROMOUVOIR / MUTER / TUER.
- Fenêtres glissantes sélection puis test sur 12 mois (valeurs de départ : 60 jours de sélection, 15 jours de test), coffre-fort final de 30 jours.
- Seuils initiaux dans `strategy_params` engine `arena`.

Fin : l'agent chanceux type (3 trades, un gros coup, -45 % en route) est tué ; l'agent régulier type est promu ; un pic isolé de paramètres est envoyé en mutation ; un agent qui ne gagne que sur une fenêtre perd au test en retirant une fenêtre.

Choix de mise en œuvre (détail dans l'en-tête de `arena/judge.py`) :
- Le juge travaille sur les fenêtres de test seulement, rendements horaires chaînés. La fenêtre de sélection sert au classement de la passe rapide.
- PBO : la CSCV de Bailey et al. (16 blocs, 12 870 combinaisons) donne le PBO classique de la génération, journalisé. L'éliminatoire porte sur une déclinaison par agent : parmi les combinaisons où l'agent est au-dessus de la médiane en échantillon, la part où il retombe sous la médiane hors échantillon.
- DSR : nombre d'essais = taille de la population (1 000), variance des Sharpe mesurée sur les agents jugés.
- Régimes : moyenne de 24 h du BTC, dérive sur 24 h comparée à un écart-type des rendements sur 24 h. Haussier ou baissier au-delà, range sinon.
- Deux passages : le premier tue sur les éliminatoires et donne un score provisoire, sans la robustesse. Les voisins (6) et le coffre-fort ne sont calculés que pour les agents non tués, et le coffre-fort une seule fois par candidat.
- Seuils et poids par défaut dans `JudgeParams`, lus par `load_judge_params` (strategy_params, engine `arena`, clé `judge`, version 0 si rien en base ; aucune écriture).

Validation sur données réelles du 2026-11-02 (`scripts/arena_judge_demo.py`, lecture seule) :
- Données : 17 paires complètes, 364 jours de bougies minute (524 240 bougies alignées), 18 fenêtres de test de 15 jours et un coffre-fort de 30 jours.
- Agents : 1 000, plus les témoins. La passe rapide tourne sur la première fenêtre de sélection et envoie le top 500 en passe fine.
- Temps de calcul : passe rapide 15,6 s, passe fine 47,4 s (500 agents x 18 fenêtres), juge 1,6 s, voisins et coffre-fort 2,6 s, soit **80 s** au total.
- Mémoire maximale : 2,9 Go.
- Le temps mural a été de 16 min. L'écart s'est produit avant le chargement des données : attente au lancement, pendant que le backfill et l'inférence des modèles du lot 3 tournaient sur la même machine. Il n'est pas imputable au juge.
- Verdicts : **aucun agent promu**, 2 en mutation, 498 tués.
- Motifs : gain net négatif 452, probabilité de surapprentissage au-dessus de 10 % 236, sous BTC conservé 230, drawdown au-delà de 15 % 223, moins de 50 trades 132. Un candidat a raté le coffre-fort.
- Témoin BTC conservé : -11,0 % sur les fenêtres de test et -7,6 % sur le coffre-fort. 48 agents ont un gain net positif et 270 battent BTC conservé.
- PBO classique de la génération : 19 %.
- Le Sharpe déflaté vaut 0 pour tous les meilleurs agents (Sharpe annualisés de 1,2 à 1,8). Après 1 000 essais, ces Sharpe ne se distinguent pas du hasard. Le score plafonne donc à 0,7 et c'est la principale barrière avant la promotion.
- Les deux agents en mutation :
  - le premier fait +17,8 % net, -11,3 % de drawdown, 317 trades, robustesse 0,86, et réussit le coffre-fort ; son score de 0,44 reste sous le seuil ;
  - le second fait +6,9 % net, -5,6 % de drawdown, 155 trades, et rate le coffre-fort de peu (-0,7 %).
- Le meilleur score (0,52 : +8,7 % net, 612 trades, drawdown -3,6 %) est tué : il perd 1,4 % sur le coffre-fort.
- Les régimes du BTC sont classés range 83 % du temps, haussiers 8 % et baissiers 9 %.

Lecture : le juge fait ce qu'on attend de lui. Sur cette année, aucune stratégie technique de la population de départ ne prouve d'avantage, et ce résultat est valable. Les seuils restent à valider par le propriétaire, notamment le poids du DSR et la tolérance du coffre-fort.

### Lot 7 : arène nocturne, étage 1
- `arena/evolve.py` : mutation et croisement déterministes.
- `arena/nightly.py` : génération du jour, passe rapide, passe fine, jugement, verdicts, top 50 promu à l'étage 2, top 10 conservé si 0 survivant.
- Démarrage à 1 000 agents, montée à 10 000 quand le run tient en moins de 4 h. Fait le 2026-11-03 sous une autre forme : 5 000 agents par tour et 10 tours par nuit (ADR-035), 10 000 en un seul tour étant écartés pour la mémoire.
- Pages Vue d'ensemble, Classement, Fiche agent, Générations.

Fin : trois nuits consécutives sans erreur ; durées affichées ; verdicts et motifs lisibles.

Choix de mise en œuvre (détail dans l'en-tête de `arena/nightly.py`) :
- Évolution (`arena/evolve.py`, pur) : mutation par décalage borné de 1 à 3 paramètres, ajout ou retrait d'un prédicat, changement de paire ; croisement par échange de sous-arbre d'entrée ou reprise des paramètres de sortie du second parent. Chaque enfant repasse par le schéma ; graine fixe ; hachage contre les doublons.
- Composition de la génération (1 000 agents par défaut, plus les témoins) : agents `promote` de la veille repris tels quels, agents `mutate` remplacés par 5 mutations chacun, propositions de l'AI-Engine (file vide jusqu'au lot 10.9), puis mutations et croisements des meilleurs jusqu'à la moitié de la population (30 % de croisements), le reste en nouvelles graines (graine = date du run). Les meilleurs sont les survivants de la veille ; sans survivant, le top 10 par score du juge. Un génome déjà tué n'est jamais réintroduit.
- Période : les 365 jours qui précèdent la date du run, paires complètes sur cette période. Les agents `promote` et les propositions de l'AI-Engine passent toujours en passe fine, comme les témoins.
- Résultats : une ligne par agent. Les agents arrêtés à la passe rapide sont stockés avec le verdict `kill`, le motif `fast_pass` et un score vide. Rang : verdict, puis score du juge, puis score rapide. Courbe d'équité des fenêtres de test chaînées sous-échantillonnée à 200 points dans `metrics_json`.
- Statuts : à l'étage 1, `alive` pour `promote` et `mutate`, `killed` pour `kill`, `retired` pour un vivant de l'étage 1 absent de la génération (parent remplacé par ses mutations). Les 50 meilleurs `promote` encore à l'étage 1 passent à l'étage 2 avec une ligne dans `arena_stage`. Les étages 2 et 3 ne sont pas touchés (lot 10.10).
- Idempotence : colonne `arena_generations.run_date` ; une date déjà faite n'est pas rejouée, une génération `failed` est reprise dans la même ligne ; verrou de processus contre deux runs simultanés.
- Job `arena_nightly` à 02:15 UTC ; en veille avec un avertissement sans numpy, pandas ou vectorbt, ou avec moins de 5 paires complètes. Notification Discord dans une nouvelle catégorie `arena` (à cocher dans Configuration si la liste des catégories a déjà été enregistrée).
- `scripts/arena_nightly.py --db <fichier>` lance le run à la main dans une base désignée ; il refuse `data/platform.db`.

Premier run réel du 2026-11-02 (`scripts/arena_nightly.py`, Mac de développement, base SQLite temporaire hors `data/`, bougies réelles en lecture seule) :
- Données : 20 paires complètes, 364 jours (524 160 bougies alignées), 18 fenêtres de test et un coffre-fort de 30 jours.
- Nuit du 2026-11-02 (1 000 graines) : **134 s** au total (chargement 6 s, passe rapide 30 s, passe fine 86 s, juge et coffre-fort 11 s, écriture 0,3 s), mémoire maximale **3,2 Go**. 0 promu, 3 en mutation, 497 tués en passe fine, 500 écartés par la passe rapide. BTC conservé -10,9 % sur les tests et -7,6 % sur le coffre-fort ; PBO de la génération 8 %. Base de 5,5 Mo après la nuit.
- Relance de la même date : rien n'est rejoué (`already_done`).
- Nuit suivante simulée (date du 2026-11-03, mêmes données décalées de quelques heures) : base `survivors`, 354 mutations, 28 croisements, 618 graines ; **163 s**, 2,8 Go. **21 promus** (passés à l'étage 2), 38 en mutation ; 3 parents en mutation retirés.
- Limite constatée : 17 des 21 promus sont des décalages de paramètres d'un même parent, jugés sur les mêmes fenêtres de test et le même coffre-fort que lui la veille. D'une nuit à l'autre, la fenêtre glisse d'un jour : l'évolution optimise donc sur les tests et le coffre-fort, qui cessent d'être hors échantillon pour les descendants. Le PBO de la génération passe de 8 % à 69 %. Ces promotions ne sont pas une preuve d'avantage ; l'étage 2 (marché présent, 5 jours et 100 trades) reste le vrai filtre. Pistes à trancher par le propriétaire : nombre d'essais du DSR cumulé sur toutes les générations, plafond de promotions par lignée, coffre-fort jamais réutilisé pour les descendants d'un agent déjà évalué dessus.
- Le premier run de production se fera dans le conteneur, après sa reconstruction.

Correction anti-surapprentissage (ADR-032), relance des deux mêmes nuits le 2026-11-02 dans une base temporaire (`/private/tmp/arena-adr032/run.db`), mêmes bougies, bande des régimes à 0,5 écart-type (BTC : range 50 %, haussier 24 %, baissier 26 %, contre 83 %, 8 % et 9 %) :
- Nuit du 2026-11-02 : **138 s** (134 s avant), 3,2 Go. 0 promu, 5 en mutation (3 avant), PBO de la génération 8 % (inchangé). N du Sharpe déflaté = 500 génomes évalués en passe fine (1 000 avant : la population entière comptait, passe rapide incluse). 6 lignées inscrites au coffre-fort.
- Nuit du 2026-11-03 : **130 s** (163 s avant : le coffre-fort n'est plus simulé pour les lignées qui l'ont consommé), 2,9 Go. **0 promu** (21 avant), 32 en mutation (38 avant). N = 1 000 (500 de la veille, 500 nouveaux). Les 500 descendants viennent des 5 lignées en mutation de la veille : tous ont l'état `consumed` ; 23 des 32 mutants, répartis sur les 5 lignées, ont un score au-dessus du seuil de promotion et le coffre-fort consommé pour seul motif : sans cette règle, leur sort aurait dépendu d'un coffre-fort déjà vu par leurs parents, et le plafond de 2 par lignée en aurait laissé passer au plus 8.
- Le PBO de la génération reste à **71 %** (69 % avant) : il mesure une population faite à moitié de clones jugés sur les mêmes tests, et la composition n'a pas changé. Les corrections empêchent ce surapprentissage d'atteindre l'étage 2 ; elles ne le font pas disparaître de l'étage 1. L'éliminatoire de probabilité de surapprentissage par agent tue 444 agents la deuxième nuit (219 la première).
- À suivre (révisé par ADR-034 : délai ramené à 15 jours, réglable) : une lignée retrouve un coffre-fort neuf 30 jours après sa dernière évaluation ; ses descendants continuent d'ici là à évoluer sur des fenêtres de test qui se recouvrent, ce que seul le N cumulé pénalise.

Essai de montée en charge (2026-11-03, conteneur, génération 3, tour 1 du 2026-11-03) : **5 000 agents** en **172 s** (passe rapide 53 s contre 30 s pour 1 000, LightGBM 34 s, passe fine 38 s, preuve d'apport 36 s), mémoire maximale du processus **5,9 Go** (3,2 Go pour 1 000), mémoire libre de la machine virtuelle au plus bas 5,1 Go sur 16 Go. Composition : 2 500 graines, 1 815 mutations et 682 croisements (base : les 45 mutants du tour 2 de la veille), 3 propositions de l'AI-Engine. Résultat : 503 agents en passe fine, 0 promu, 0 en mutation ; les deux meilleurs scores (0,62 et 0,51, nouvelles graines, +12,9 % et +10,3 % sur les tests contre -10,9 % pour BTC conservé) sont tués par le coffre-fort (-2,4 % et -3,3 %, contre -9,7 % pour BTC conservé). PBO de la génération 66 %. Le temps n'est pas une limite ; la mémoire l'est : en extrapolant, 10 000 agents demanderaient environ 9 Go et laisseraient trop peu de marge aux autres conteneurs de la machine. Plafond recommandé : 5 000 agents par tour, et plusieurs tours pour aller au-delà.

Plusieurs tours par jour (ADR-033, 2026-11-03) : une génération est identifiée par sa date et son tour (`arena_generations.round_no`). Le réglage `rounds_per_day` (1 par défaut à la livraison, 10 depuis ADR-035 ; 10 au plus) borne les tours d'une date ; le job de 02:15 UTC les enchaîne, le bouton de la vue d'ensemble lance le tour suivant. Le tour n repart du tour précédent ; à partir du tour 2, la part de descendants vaut `extra_round_offspring_share` (20 %) pour favoriser les nouvelles graines. Le plafond de 50 promotions est partagé par les tours d'une date ; la règle de retrait des modèles compte des jours mesurés, pas des tours.

### Lot 8 : famille LightGBM et preuve d'apport (P2)
- `lightgbm` ajouté ; `arena/models/lgbm.py` : un modèle par paire, entraîné sur la fenêtre de sélection uniquement, réentraîné chaque nuit, variables inspirées d'intelligent-trading-bot.
- Preuve d'apport de chaque modèle du zoo : agents identiques avec et sans le modèle ; un modèle sans apport passe au statut "retiré" (il reste consultable).

Fin : test sans fuite pour LightGBM ; apport de chaque modèle affiché sur la page Modèles.

Séries externes dans le run nocturne (préalable du lot, `arena/externals.py`) :
- Avant la composition, le run lit les prévisions stockées des modèles **actifs** du zoo (statut de `arena_models`, défaut du registre sinon), le sentiment CryptoBERT et le funding Bybit. Les deux passes les reçoivent (`Externals`), alignées "as of" sans fuite.
- Règle anti-triche : un point de prévision n'est gardé que si son instant de décision est strictement postérieur à la fin d'entraînement du modèle. Une prévision est utilisable à son instant de décision (elle ne lit que des bougies clôturées à cet instant) et périmée après deux pas de sa grille ; l'`asof` historique (instant du recalcul) ne sert pas au rejeu.
- Sentiment : moyenne des scores des articles connus sur 24 h glissantes, grille de 15 minutes ; un article est connu une heure après sa publication (relevé horaire des news). Funding : dernier taux réglé du perpétuel Bybit `<ACTIF>/USDT:USDT`, périmé après deux intervalles ; table `funding_rates` lue en lecture seule (session du run dans le conteneur, `--funding-db` en lecture seule `mode=ro` pour le script, par défaut `data/platform.db`). Le funding stocké s'arrête au 2026-09-13 : il ne couvre ni les dernières fenêtres de test ni le coffre-fort d'un run du 2026-11-02 (valeurs NaN, prédicat faux).
- Une source n'est déclarée disponible sur une paire qu'avec assez de points sur la période (200 pour les prévisions et le sentiment, 30 pour le funding). 20 % des nouvelles graines (`external_share`) écoutent une source disponible, à parts égales entre les sources, sur ses seules paires, avec au moins deux prédicats d'entrée (dont un sur la source, les autres techniques) pour que le jumeau sans la source reste défini. Un génome qui écoute une source absente sur l'une de ses paires, ou un modèle qui n'est plus actif, est écarté comme un génome dont une paire manque (survivants, descendants et propositions de l'AI-Engine compris).
- Le résumé de la génération porte `externals` : paires couvertes par source, nombre de génomes qui écoutent une source externe, passés en passe fine, survivants et promus. L'AI-Engine s'en sert pour contrôler ses propositions : `sentiment`, `funding` et `model_forecast:<m>` sont acceptés seulement sur des paires couvertes ; sans ce résumé (générations antérieures), l'ancien contrôle reste (ni sentiment ni funding).

LightGBM par paire (`arena/models/lgbm.py`, modèle `lgbm` du zoo) :
- Variables à la clôture de la bougie de décision, sur les seules bougies passées : rendements sur 1, 5, 15, 60, 240 et 1 440 minutes, volatilités sur 15, 60, 240 et 1 440 minutes, amplitude haut-bas moyenne sur 15 minutes, distances aux moyennes sur 15, 60, 240 et 1 440 minutes, volumes relatifs (1, 15, 60 et 240 minutes rapportés à 1 440), position dans le canal sur 60 et 1 440 minutes, plus les séries externes de la paire (prévisions des autres modèles actifs, sentiment, funding), alignées sans fuite. Étiquette : rendement à 15 minutes. Perte de Huber, 150 arbres de 15 feuilles, paramètres déterministes.
- Validation glissante : un modèle par paire et par fold du juge, entraîné sur la fenêtre de sélection seulement (une décision toutes les 5 minutes ; les lignes dont l'étiquette lit après la fin de la fenêtre sont retirées), qui prévoit la fenêtre de test du fold au pas de 15 minutes ; le modèle du dernier fold prévoit aussi le coffre-fort. Aucune prévision sur la sélection du premier fold : la passe rapide, qui y tourne, voit `model_forecast:lgbm` faux partout.
- Chaque prévision porte en `asof` la fin d'entraînement du modèle qui l'a produite ; la règle anti-triche exige `ts > asof` (type de date `walk_forward`). `arena_models.training_cutoff` garde la fin du dernier entraînement et `params_json.last_training` son compte rendu.
- Réentraînement : étape du run nocturne avant la composition (`NightlyConfig.lgbm`, `--no-lgbm` pour le script). Les folds glissent d'un jour par nuit : la série de chaque paire est remplacée (`SignalStore.replace`), jamais complétée ; sans réentraînement dans la nuit, `lgbm` n'est pas lu.
- Pas de prévision en direct pour l'étage 2 (pas de modèle entraîné sur la période la plus récente) : à faire au lot 10.10 si le modèle prouve un apport.

Mesure du 2026-11-02 (Apple M5 Pro, 4 threads, bougies réelles en lecture seule, run du 2026-11-02) : 20 paires, 18 folds, 524 160 bougies, **360 modèles en 60 s** (2,8 s par paire), 6,2 millions de lignes d'entraînement, 575 640 prévisions, mémoire maximale 1,2 Go. Variables les plus utilisées : volatilités sur 1 440, 240 et 60 minutes, rendement sur 1 440 minutes, prévision de Chronos-Bolt tiny. Corrélation entre prévision et rendement réalisé à 15 minutes hors échantillon sur BTC, ETH, SOL, XRP et DOGE : de -0,002 à +0,024, taux de bon signe de 49 à 51 % (Chronos-Bolt tiny : -0,028 à +0,010, 49 à 50 %). Rien de prédictif à ce stade : la preuve d'apport tranche.

Preuve d'apport (`arena/uplift.py`) :
- Pour chaque modèle actif mesuré cette nuit (prévisions disponibles, LightGBM compris ; CryptoBERT par la brique `sentiment`), chaque génome jugé en passe fine qui l'écoute reçoit un jumeau sans ses prédicats sur ce modèle (nœud ET / OU réduit à un enfant remplacé par cet enfant, sortie retirée si elle n'avait que ce prédicat). Les jumeaux sont simulés sur les mêmes fenêtres de test puis jugés avec les originaux (premier passage, même nombre d'essais). Un génome dont l'entrée n'a que des prédicats sur le modèle n'a pas de jumeau (`no_twin`).
- Apport par modèle et par génération dans le résumé (`uplift` : `n`, `no_twin`, `mean_score_delta`, `mean_return_delta`, `positive_share`) et cumulé dans `arena_models.contribution_json` (générations mesurées, moyennes, dernier écart, série sans apport, 10 dernières générations). Retrait après 3 générations mesurées consécutives sans apport positif (`retire_after`) : statut `retired`, plus de séries lues ni de graines, AI-Engine refusé ; le modèle reste listé avec son apport.
- `GET /arena/models` ajoute `uplift: {generations, mean_score_delta, mean_return_delta, last} | null` (`mean_return_delta` en fraction, `last` = écart de score de la dernière génération mesurée) ; pour LightGBM, `training_cutoff` est la fin du dernier entraînement et `cutoff_kind` vaut `walk_forward`.

Essai réel du 2026-11-02 (`scripts/arena_nightly.py --db /private/tmp/arena-lot108/run.db --size 300`, nuits du 2026-11-02 et du 2026-11-03, bougies et signaux réels, funding lu en lecture seule dans `data/platform.db`, AI-Engine en mode dégradé, aucune commande Docker) :
- Sources branchées : Chronos-Bolt tiny et LightGBM sur les 20 paires, Kronos-mini sur BTC, ETH et SOL, sentiment et funding sur les 20 paires (le funding stocké s'arrête le 2026-09-13).
- Durée **135 s** par nuit, dont LightGBM 60 s (360 modèles), passe fine 38 à 47 s (les 300 agents, `--top` par défaut), preuve d'apport 15 s puis 5 s ; mémoire maximale **2,4 Go** puis 2,1 Go.
- Génomes à briques externes : 60 graines sur 300 la première nuit (12 par source), 30 la seconde (150 graines, 150 mutations de l'unique survivant de la veille). Tous passent en passe fine, **aucun ne survit** (0 promu, 0 en mutation) ; la seconde nuit, les 61 agents en mutation sont tous techniques. Motifs dominants : drawdown au-delà de 15 % pour les génomes à forte rotation, perte nette, trop peu de trades (LightGBM : 5 génomes sur 12 ne tradent presque jamais, ses prévisions dépassent rarement les seuils tirés).
- Apport mesuré (écart de score moyen, puis de rendement net, original moins jumeau), nuit 1 puis nuit 2 : Chronos-Bolt tiny +0,025 et +0,001 (rendement +24 et +27 points) ; Kronos-mini +0,021 et +0,009 (+10 et -3 points) ; LightGBM -0,005 et -0,002 (+26 et +6 points) ; CryptoBERT +0,0004 et -0,091 (+36 et +64 points). 12 puis 6 génomes par modèle, part de génomes à écart de score positif de 0 à 50 %. Aucun modèle retiré (il faut 3 générations mesurées sans apport) ; LightGBM a 2 générations sans apport, CryptoBERT 1.
- Lecture honnête : les écarts de rendement très positifs ne prouvent pas une prédiction. Le jumeau sans le filtre trade beaucoup plus et meurt de frais (rendement moyen des génomes techniques de la nuit 1 : -44 %, 5 100 trades) : n'importe quel filtre qui réduit le nombre de trades « apporte » du rendement. L'écart de score, qui pèse la régularité et le Sharpe déflaté, est le signal à suivre ; il reste faible et instable, sur 6 à 12 génomes par modèle. Aucun modèle ne montre d'avantage à ce stade, ce qui concorde avec les corrélations quasi nulles mesurées plus haut. Piste : ajouter au contrefactuel un jumeau « filtre aléatoire de même fréquence » pour séparer l'effet de fréquence de l'effet de prédiction.

### Lot 9 : AI-Engine (P8)
- `agents/arena_engine.py` : boucle hypothèse, génome, test, retour ; mémoire `arena_hypotheses` lue avant chaque proposition ; explications des classements ; anomalies (familles qui dominent, modèles sans apport, dérive des témoins).
- Génomes proposés validés par le schéma du lot 4 ; rejets journalisés ; `llm_calls`, budget, mode dégradé.
- Page AI-Engine ; mesure de l'apport : survie des génomes proposés par l'IA contre ceux de la mutation déterministe.

Fin : une nuit complète avec propositions intégrées et leçons enregistrées ; aucune hypothèse déjà réfutée reproposée telle quelle.

Choix de mise en œuvre (détail dans l'en-tête de `agents/arena_engine.py`) :
- Déclenchement : à la fin de `arena/nightly.py`, une fois la génération enregistrée (champ `ai_engine` de `NightlyConfig`, vrai par défaut), donc aussi après un lancement depuis l'interface ou `scripts/arena_nightly.py`. Un échec de l'AI-Engine est journalisé et ne touche pas la génération. Relance manuelle : `POST /arena/ai-engine/run` sur la dernière génération terminée, en arrière-plan, 409 si l'AI-Engine ou un run nocturne tourne déjà.
- Ordre d'un passage : (1) retour sur les hypothèses ouvertes, (2) résumé de la génération et mémoire, (3) appel LLM, (4) contrôle et mise en file des génomes proposés.
- Sortie du LLM (`EngineOut`, JSON validé par `LlmClient.call_json`, journal `llm_calls`, budget quotidien) : `explanation`, `anomalies` (famille dominante, lignée qui s'épuise, dérive des témoins, modèle sans apport, autre), au plus K `hypotheses` (K = `arena_engine_max_hypotheses`, 5 par défaut ; énoncé, `refuted_if`, justification, 1 à 3 génomes), `lessons` pour les hypothèses closes. Modèle, fournisseur et budget : ceux des autres agents (`llm_provider`, `llm_model` ou `openai_model`, `llm_daily_budget_usd`) ; plafond de sortie `arena_engine_max_tokens` (12 000).
- Entrées du LLM : verdicts, motifs, 10 meilleurs agents avec `summary_fr`, métriques et famille, 5 meilleurs tués, familles, lignées avec l'historique de leur meilleur score, témoins et PBO des 6 dernières générations, modèles du zoo, apport mesuré, anomalies détectées par le code, paires du jour, seuils du juge, schéma du génome, et la mémoire : hypothèses réfutées (30 dernières), confirmées et en attente (10), hypothèses closes à commenter.
- Contrôle des génomes : `genome.validate_genome`, type `rules`, paires du jour, `model_forecast` limité aux modèles actifs du zoo ; `sentiment` et `funding` refusés tant que le run nocturne ne branche pas de série historique (la passe fine tourne sans `Externals`). Refus aussi d'un génome déjà évalué (même hachage), déjà en file ou issu d'une hypothèse réfutée, et de tout énoncé identique (normalisé) à une hypothèse réfutée. Chaque génome proposé laisse une ligne `arena_ai_reviews` de type `proposal` avec ses motifs ; un génome refusé ne part jamais dans l'arène.
- File : les lignes `proposal` dont `accepted` est vide. Le run nocturne les prend en étape 2 de la composition (origine `ai_engine`, passe fine garantie), puis marque dans la même transaction que les résultats : entrée (lien vers le génome, `arena_genomes.hypothesis_id`, `genome_ids_json` de l'hypothèse) ou écartée avec son motif. Une relance sur la même génération remplace ses propositions encore en file (hypothèse `withdrawn`).
- Statuts : `open` (en attente), `confirmed`, `refuted`, `rejected` (aucun génome entré dans l'arène), `withdrawn`. Le résultat compte les génomes proposés et leurs descendants (même lignée, ADR-032). Confirmée si l'un d'eux est promu ou muté avec un score au moins égal au seuil de promotion du juge (`promote_score`, 0,5) ; réfutée si tous les génomes proposés ont été évalués et qu'aucun membre de leurs lignées n'est encore vivant ; en attente sinon. La leçon est écrite par le code à la clôture, puis réécrite par le LLM au passage suivant s'il en fournit une.
- Mode dégradé (sans clé, budget atteint ou réponse refusée) : explication par gabarit, anomalies détectées par le code, aucune proposition ; la mutation déterministe suffit.
- Apport mesuré (`ai_contribution`, `GET /arena/ai-engine`) : pour chaque génération, les génomes nés dans la génération, par origine (`ai_engine`, `mutation`, `crossover`, `seed`) : effectif, passe fine, promus, en mutation, taux de survie, taux de survie en passe fine et score moyen. Les propositions de l'IA passent toujours en passe fine : le taux en passe fine compare à armes égales.

Essai sur données réelles du 2026-11-02 (`scripts/arena_nightly.py --size 300 --top 150`, base temporaire `/private/tmp/arena-ai-engine/run.db`, bougies réelles en lecture seule) :
- Aucune clé Anthropic n'est configurée : le stockage chiffré désigne OpenAI (`gpt-4o-mini`, modèle par défaut) comme fournisseur des agents. L'essai avec appel réel au LLM n'a donc pas été fait ; l'AI-Engine a tourné en mode dégradé.
- Nuit du 2026-11-02 (300 graines, 20 paires, 364 jours) : 53 s, 2,1 Go ; 0 promu, 2 en mutation. L'AI-Engine ajoute moins de 0,1 s : explication par gabarit (meilleur agent avec son résumé en français, motifs, témoins, PBO de 12,3 %), aucune anomalie détectée, aucune proposition.
- Taille du prompt mesurée sur cette génération : environ 26 000 caractères, soit de l'ordre de 8 000 jetons d'entrée (schéma du génome compris). Coût estimé d'un passage : moins de 0,01 USD avec `gpt-4o-mini`, environ 0,03 USD d'entrée plus au plus 0,18 USD de sortie (12 000 jetons) avec `claude-sonnet-5`.
- Pour l'essai réel, deux nuits dans une base neuve : `uv run python scripts/arena_nightly.py --db /private/tmp/arena-ai-engine/llm.db --size 300 --top 150 --date 2026-11-02 --llm`, puis la même commande avec `--date 2026-11-03`. La deuxième nuit consomme les propositions de la première, puis met à jour leurs statuts et en propose de nouvelles (deux appels LLM). `--llm` ne lit que les clés LLM du stockage chiffré ; le coût est journalisé dans `llm_calls` de la base temporaire. Qualité des propositions et taux de génomes valides : à mesurer à ce moment-là.

### Lot 10 : étage 2, Fake Engine de l'arène
- `arena/paper.py` : agents promus en direct minute par minute sur les données publiques, avec prévisions des modèles en direct et le simulateur fin, dans un livre propre à l'arène.
- `arena/pipeline.py` : promotion hebdomadaire vers l'étage 3 si au moins 5 jours, au moins 100 trades, test de dégradation réussi et juge tenu ; rétrogradation sinon.
- Notifications Discord (catégorie "arena", ADR-024).

Fin : un cycle hebdomadaire complet ; sans signature de l'étage 3, les agents éligibles restent "prêts pour le réel".

Choix de mise en œuvre (détail dans les en-têtes de `arena/paper.py` et `arena/pipeline.py`, précisions du lot 10.10 dans ADR-031) :
- Même moteur que l'étage 1 : à chaque passage, le runner rejoue chaque agent avec le simulateur fin sur toute la période de son livre, briques échauffées comme la passe fine. Le simulateur est causal, donc le passé ne change pas quand la fenêtre s'allonge : les minutes manquées sont retraitées naturellement après une interruption, et le papier reproduit exactement le simulateur sur des données passées. En direct, la sortie forcée de fin de fenêtre est une position ouverte marquée au dernier close ; un ordre limite dont le délai court encore reste ouvert.
- Livre propre à l'arène (`arena_paper_books`, `arena_paper_orders`, `arena_paper_fills`) : 1 000 USD virtuels, ordres limite post-only remplis seulement s'ils sont traversés, frais et slippage inclus, inputs de chaque ordre (génome, briques, prix, équité). Début du livre à la promotion, au plus 24 h avant son ouverture ; 60 jours rejoués au plus.
- Prévisions en direct seulement (calculées au plus 15 min après leur instant, utilisables à partir de leur calcul) ; LightGBM n'en a pas.
- Règles pures (`arena/pipeline.py`) : 5 jours et 100 trades, test de dégradation sur le rendement net ramené à la durée du papier (au moins la moitié), critères du juge sur la période papier (drawdown, gain net, témoins) ; rétrogradation immédiate sur drawdown (à chaque passage), échec net ou expiration à 28 jours (chaque jour) ; décision le lundi seulement. Les agents éligibles passent "prêts pour le réel" (`ready_for_live`) et restent à l'étage 2 : aucun ordre réel.
- Jobs `arena_paper` (5 min), `arena_promotion` (lundi 03:00 UTC), `arena_demotions` (03:30 UTC). Routes `GET /arena/paper` et `GET /arena/paper/{genome_id}` ; Vue d'ensemble (effectif, progression jours, trades, dégradation) et section "Étage 2 (papier)" de la Fiche agent. `scripts/arena_paper.py --db <fichier>` rejoue les dernières heures dans une base désignée ; il refuse `data/platform.db`.

Essai sur l'hôte du 2026-11-02 (`scripts/arena_paper.py`, copies de la base temporaire `/private/tmp/arena-adr032/run.db` dans `/private/tmp/arena-lot1010/`, bougies réelles en lecture seule, aucune commande Docker ; dernière bougie disponible : 2026-11-02 01:23 UTC) :
- Agents de la meilleure qualité disponible : 3 génomes en mutation de la nuit du 2026-11-03, une lignée chacun (scores 0,65, 0,65 et 0,64 ; +29 %, +6 % et +18 % sur 270 jours de test, 82, 73 et 56 trades), promus à la main, rejoués minute par minute sur 24 h (1 440 passages, 22 ms en moyenne, 38 ms au plus). **Aucun ordre en 24 h** : ces agents tradent environ 0,3 fois par jour, alors que l'étage 2 exige 100 trades en 5 jours (20 par jour). À ce rythme, ils n'atteindraient pas 100 trades avant l'expiration de 28 jours. Revue forcée : aucun éligible, aucune rétrogradation.
- Agents actifs choisis pour éprouver le runner (tués à la passe rapide, environ 2 900 trades sur 60 jours de sélection) : 1580 (Donchian, limite, AVAX et DOGE), 1654 (ROC, Donchian, Bollinger, limite, DOT, ETH et SOL), 1831 (croisement de moyennes, marché, BTC), rejoués minute par minute sur 72 h (4 320 passages, 30 ms en moyenne, 50 ms au plus, 131 s au total). Résultats : 1580 à 936,26 USD (-6,4 %, drawdown -8,5 %, 123 trades, 31 ordres limite annulés car non traversés, 35,44 USD de frais) ; 1654 à 1 018,63 USD (+1,86 %, drawdown -0,9 %, 47 trades, 5 annulés, 3,56 USD de frais) ; 1831 à 871,18 USD (-12,9 %, drawdown -13,0 %, 141 trades au marché, 78,45 USD de frais). BTC conservé sur la période : +1,86 %. Critères : 1580 et 1831 ont 100 trades mais perdent, 1654 est au-dessus des deux témoins mais n'a que 47 trades et 3 jours ; dégradation non mesurable (pas de passe fine pour ces agents). Aucun n'est éligible ; aucun n'atteint le drawdown de 15 %.
- Persistance et reprise : la même période rejouée en 3 passages espacés de 23 h 50 min, plus un passage final, donne exactement les mêmes 660 ordres, 624 fills et livres que les 4 320 passages minute par minute. Rejouer le dernier instant n'écrit rien (idempotence). Inputs présents sur chaque ordre, y compris les ordres annulés.
- Coût projeté : rejouer 3 agents sur 60 jours prend 0,19 s ; 50 agents à l'étage 2 tiennent en quelques secondes par passage de 5 minutes.
- Constat à trancher par le propriétaire : avec les seuils actuels du juge (50 trades minimum sur 270 jours de test), les survivants de l'étage 1 tradent trop peu pour remplir 100 trades en 5 jours. Soit l'étage 1 favorise des agents plus actifs, soit le seuil de l'étage 2 est rapporté à la fréquence de l'agent (par exemple un nombre de trades égal à celui de son backtest sur une durée comparable, avec un plancher). Seuil réglable (`stage2.min_trades`), non modifié ici.
- Porte non encore tenue : un cycle hebdomadaire complet en conteneur. Docker tourne de nouveau depuis le 2026-11-02 au soir ; première revue du lundi en conteneur le 2026-11-09 à 03:00 UTC.
- Révisé par ADR-035 : la rétrogradation pour échec net ne s'applique plus à un agent qui perd moins que BTC conservé sur la même période (`stage2.failure_relative_to_market`). Le statut "prêt pour le réel" exige toujours un gain net positif et de battre les deux témoins.

### Lot 11 : interface complète
- Pages Réglages éditables, chapitre du Guide, états vides et erreurs, tests vitest des pages.

Fin : un utilisateur suit un agent de sa naissance à l'étage 2 sans quitter AI Arena.

### Lot 12 : étage 3, argent réel (code livré interrupteur éteint, ADR-041 ; activation après signature)
Préalables du propriétaire : signature d'ADR-031 pour l'étage 3, exception ajoutée à la règle 1 de `CLAUDE.md`, choix du budget.
- `arena/live.py` sur le modèle d'`engines/autobot_live.py` : post-only, réservations, suivi des exécutions, annulation, `client_order_id` déterministe.
- 3 agents au plus, une promotion par semaine au plus, rétrogradation immédiate ; poche isolée exclue du conseiller et d'AutoCryptoBot ; coupe-circuits (kill switch, anti-emballement, réconciliation, données ou prévisions périmées, refus consécutifs) ; inputs stockés.
- Interrupteur "Live AI Arena" dans la carte Modes live de Configuration. L'assistant ne l'active jamais.

Fin : bout en bout en paper avec un client Revolut X simulé ; activation par le propriétaire uniquement.

Livré le 2026-11-04 (ADR-041) : `arena/live.py`, `arena/live_plan.py` (règle pure), `risk/arena_live_limits.py` (coupe-circuits, plafond 200 EUR codé en dur), tables `arena_live_*`, job `arena_live` (toutes les 5 minutes, inactif sans run), promotion dans la revue du lundi, routes `/arena/live`, interrupteur "Live AI Arena" (trois confirmations et budget) et panneau de l'étage 3. Tests : 20 sur les règles pures, 15 de bout en bout contre un faux client Revolut X, 2 d'API, 3 d'interface.

### Lot 13 : suivi
- Revue à 30 jours puis à 90 jours : apport de chaque modèle et de l'AI-Engine, écarts entre étages, coûts réels ; continuer, ajuster ou arrêter.

### Option non retenue pour l'instant (P9)
Famille "LLM trader" à l'étage 2 seulement, qui décide chaque trade comme dans Alpha Arena, pour comparer en conditions réelles. Non backtestable honnêtement (le LLM connaît le passé).

## Évolutions après livraison (2026-11-02 et 2026-11-03)

| Décision | Changement | Pourquoi |
|---|---|---|
| ADR-032 | Essais cumulés du Sharpe déflaté, plafond de 2 promotions par lignée, coffre-fort à usage unique par lignée, régimes à 0,5 écart-type | 21 clones promus la deuxième nuit d'essai |
| ADR-033 | Plusieurs tours par nuit sur les mêmes données (`rounds_per_day`, 1 à 10), bouton "tour supplémentaire", plafond de 50 promotions partagé par date, preuve d'apport comptée en jours | Une seule génération par jour n'apportait qu'un jour de données neuves |
| ADR-034 | Délai avant un nouveau coffre-fort pour une lignée : 15 jours (réglable) au lieu de 30 | Les mutants ne pouvaient plus être promus pendant un mois |
| ADR-037 | Collecte horaire du funding (job `funding_sync`), rattrapage du 13/09 au 03/11 | La table s'arrêtait au 2026-09-13 : brique `funding` vide sur deux mois, coffre-fort compris |
| ADR-038 | Paniers de 1 à 20 cryptos par agent, mutations `add_pair` et `remove_pair` | Plus de trades par agent sans baisser leur qualité ; une règle qui tient sur 20 cryptos est moins probablement un coup de chance |
| ADR-039 | Chronos-Bolt base et Chronos-2 étendus aux 20 cryptos ; TiRex ajouté au zoo (recherche TimesFM et TiRex) | Modèles candidats limités à 3 cryptos ; TiRex : petit, licence compatible, poids de mai 2025 |
| ADR-040 | Agents 5196 et 6575 ressuscités et promus à l'étage 2 (verdict de la génération 3 recalculé avec la règle relative au marché) | Tués par l'ancienne règle du coffre-fort alors qu'ils battaient BTC conservé |
| ADR-041 | Étage 3 codé, interrupteur éteint : poche par agent (budget / 3), ordres qui suivent le rejeu, coupe-circuits, rétrogradation à 10 % de perte, promotion du lundi, poche isolée du conseiller et d'AutoCryptoBot | Décision du propriétaire du 2026-11-04 : relire et tester avant de décider l'activation |
| ADR-036 | Trades exigés à l'étage 2 au rythme de l'agent (10 à 100), séjour maximal à l'étage 2 porté à 45 jours ; AI-Engine sur OpenAI `gpt-4o-mini` ; dates de publication des poids comme fin d'entraînement ; coût des appels LLM corrigé pour les noms de modèle datés | Décisions du propriétaire du 2026-11-03 ; les survivants tradent environ 0,3 fois par jour |
| ADR-035 | Gain jugé par rapport à BTC conservé (coffre-fort, éliminatoires, échec net de l'étage 2) ; 5 000 agents par tour, 10 tours par nuit ; 30 % puis 10 % de descendants (70 % puis 90 % d'agents aléatoires) | Les deux meilleurs agents de l'essai à 5 000 tués pour -2,4 % et -3,3 % au coffre-fort quand BTC faisait -9,7 % ; les mutants n'ont rien donné, les graines si |

Réglages actifs depuis le 2026-11-03 (version 2 de `strategy_params`, engine `arena`) : 5 000 agents, top 500 en passe fine, 10 tours par nuit à partir de 02:15 UTC, 30 % puis 10 % de descendants, gain relatif au marché, 15 jours d'attente au coffre-fort ; autres seuils du juge inchangés.

Générations en conteneur à ce jour :

| Génération | Date, tour | Agents | Durée, mémoire | Verdicts |
|---|---|---|---|---|
| 1 | 2026-11-02, tour 1 | 1 000 | environ 4 min | 0 promu, 2 en mutation |
| 2 | 2026-11-02, tour 2 | 1 000 | | 0 promu, 45 en mutation |
| 3 | 2026-11-03, tour 1 | 5 000 | 172 s, 5,9 Go | 0 promu, 0 en mutation (règles d'avant ADR-035) |

## Décisions attendues du propriétaire

1. **Étage 3** : signature, exception dans `CLAUDE.md`, budget propre de 200 EUR au plus (proposition) ou partagé avec AutoCryptoBot.
2. **Seuils du juge** (départ, modifiables dans Réglages) : 50 trades minimum par fenêtre de test cumulée, drawdown maximal 15 %, au-dessus de BTC conservé (gain relatif au marché, ADR-035 ; le gain net strictement positif n'est plus exigé qu'au passage au réel), probabilité de surapprentissage inférieure à 10 % ; coffre-fort de 30 jours avec 15 jours d'attente par lignée (ADR-034) ; poids du Sharpe déflaté 30 % et score de promotion 0,5 ; rétrogradation en réel à -10 % de la poche de l'agent.
4. ~~Trades minimum de l'étage 2~~ : décidé (ADR-036), trades exigés au rythme de l'agent (80 % de son rythme backtest sur la période papier, entre 10 et 100).
5. ~~Fournisseur LLM de l'AI-Engine~~ : décidé (ADR-036), OpenAI `gpt-4o-mini`.
6. ~~Dates de fin d'entraînement non publiées~~ : décidé (ADR-036), date de publication des poids retenue.

## Risques

- **Surapprentissage massif** : 10 000 essais produisent des gagnants par hasard. Parades : coffre-fort, Sharpe déflaté, probabilité de surapprentissage, test en retirant une fenêtre, robustesse aux voisins, test de dégradation, étage 2.
- **Fuite des modèles pré-entraînés** : un modèle testé sur une période qu'il a vue à l'entraînement paraît génial. Parade : date de fin d'entraînement sourcée, évaluation après cette date seulement, étage 2 sinon.
- **Modèles sans avantage** : la littérature donne environ 51 % de précision directionnelle. Parade : preuve d'apport, retrait des modèles inutiles.
- **Coût de calcul** : inférence sur processeur (environ 1,3 s par prévision pour Chronos-Bolt dans une étude) et run nocturne à 10 000 agents. Parades : prévisions calculées une fois et à pas de 15 minutes en historique, deux passes, montée progressive. Mesuré : 5 000 agents en 172 s et 5,9 Go ; une nuit de 10 tours dure environ 30 minutes.
- **Biais de faible exposition** (ADR-035) : en marché baissier, un agent qui reste souvent hors du marché bat BTC conservé sans talent. Parades : 50 trades minimum, score fondé sur le Sharpe absolu, étage 2, gain net exigé pour le passage au réel.
- **Dépendances lourdes** : torch et les poids des modèles grossissent l'image Docker et le disque (quelques Go).
- **Microstructure** : les bougies minute ne montrent ni la file d'attente ni le carnet ; le simulateur fin reste optimiste. Parade : comparaison systématique entre étage 2 et étage 1.
- **Écart de source** : données Bybit, ordres réels Revolut X.
- **Projets de référence jeunes** : DARWIN est en v0.1 sans utilisateurs ; on reprend ses idées, pas son code.
- **Limites d'API Revolut X** à l'étage 3 avec des agents à la minute.
- **Attentes** : l'arène peut conclure qu'aucun agent ni aucun modèle ne bat les témoins ; ce verdict est un résultat valable.


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
