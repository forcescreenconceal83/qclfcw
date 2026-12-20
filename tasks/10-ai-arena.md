# Hors phases : AI Arena (quatrième système)

Référence : `docs/04-plan-ai-arena.md` et ADR-031 (révisé le 2026-11-02, propositions P1 à P8 et P10). Source : `_bmad-output/brainstorm-ia-trading-crypto/`.

Application séparée dans l'interface (routes `/arena/...`, paquet `app/arena/`, tables `arena_*`). Modèles pré-entraînés téléchargés et réutilisés (Kronos, Chronos, CryptoBERT), chacun soumis à une preuve d'apport. Pipeline en trois étages : historique, Fake Engine de l'arène, réel. L'étage 3 reste bloqué jusqu'à la signature du propriétaire.

## 10.0 Décisions et préalables
- [x] ADR-031 écrit et révisé dans `docs/decisions.md`
- [x] `chore(frontend): navigation en trois applications` (commit du travail en cours : `lib/apps.ts`, `app-switcher.tsx`, `app-shell.tsx`)
- [x] `build(backend): numpy et pandas`

Porte : `make test` vert.

## 10.1 Coquille de l'application
- [x] `feat(ui): application AI Arena dans le selecteur` (`lib/apps.ts`, routes `/arena/...`, pages vides, `api/arena.ts`, `components/arena/`, tests du sélecteur et d'`appForPath`)
- [x] `feat(arena): tables et route overview` (`models/arena.py`, `api/arena.py`, `GET /arena/overview`)

Porte : AI Arena accessible depuis le sélecteur, ses seules pages dans la barre latérale ; tests des trois autres applications verts.

## 10.2 Données minute
- [x] `feat(arena): stockage des bougies minute` (`arena/store.py`, fichiers numpy dans `data/arena/`, double horodatage)
- [x] `feat(arena): backfill 1m top 20` (`scripts/backfill_arena_1m.py`, paires du top 20 tradables sur Revolut X, 12 mois)
- [x] `feat(arena): job incremental et fraicheur`
- [x] `feat(ui): page Donnees de l'arene`

Porte : 12 mois x 20 paires sans trou non expliqué ; fenêtre de 90 jours lue en moins de 5 s.

## 10.3 Zoo de modèles pré-entraînés
- [x] `build(backend): torch cpu, transformers, chronos-forecasting` (raison dans ADR-031)
- [x] `feat(arena): telechargement des modeles` (`scripts/arena_models_pull.py` : Kronos-mini, Kronos-small, Chronos-Bolt, Chronos-2, CryptoBERT ; poids dans `data/arena/models/`, hors git)
- [x] `feat(arena): adaptateurs du zoo` (`arena/models/` : interface commune, Kronos avec code copié et licence MIT, Chronos, CryptoBERT ; table `arena_models` avec date de fin d'entraînement sourcée)
- [x] `test(arena): anti-triche des modeles` (aucune prévision exploitable avant la date de fin d'entraînement)
- [x] `feat(arena): previsions stockees` (`arena/signals.py` : historique toutes les 15 min ou toutes les heures selon le temps mesuré, direct toutes les minutes)
- [x] `feat(arena): sentiment historique CryptoBERT` (toute la table `news`)
- [x] `feat(ui): page Modeles`

Porte : prévisions disponibles pour les 20 paires après les dates de fin d'entraînement ; temps de calcul mesuré et reporté dans le plan.

## 10.4 Génome, briques et témoins (tests d'abord)
- [x] `test(arena): genome` (schéma, bornes, rejet des génomes invalides, voisins, hachage)
- [x] `feat(arena): genome en graphe JSON` (`arena/genome.py`, vocabulaire fixe)
- [x] `feat(arena): briques` (`arena/bricks/` : indicateurs, prévisions du zoo, sentiment, funding, conditions, sorties)
- [x] `feat(arena): population de depart et temoins` (environ 100 x 100, graine fixe ; cash et BTC conservé)

Porte : population déterministe ; chaque brique testée sur séries synthétiques.

## 10.5 Simulation en deux passes (tests d'abord)
- [x] `test(arena): simulateur fin` (maker 0 %, taker 0,09 %, ordre non traversé jamais rempli, pas de fuite du futur, idempotence)
- [x] `feat(arena): simulateur fin` (`arena/simulate.py` : post-only, non-exécution, spread, sélection adverse, exécution à la bougie suivante)
- [x] `build(backend): vectorbt` (après vérification de la licence ; sinon passe rapide maison simplifiée)
- [x] `feat(arena): passe rapide` (`arena/sweep.py`, frais pessimistes, top 500 vers la passe fine)

Porte : tests verts ; cas calculé à la main reproduit à 1 % près ; deux passes cohérentes sur un cas simple.

## 10.6 Juge renforcé (tests d'abord)
- [x] `test(arena): juge` (agent chanceux tué, agent régulier promu, pic de paramètres en mutation, gagnant d'une seule fenêtre pénalisé)
- [x] `feat(arena): juge` (`arena/judge.py` : éliminatoires dont probabilité de surapprentissage, Sharpe déflaté, Sharpe en retirant une fenêtre, robustesse, régimes, fenêtres gagnantes, coffre-fort, verdicts PROMOUVOIR / MUTER / TUER ; seuils dans `strategy_params` engine `arena`)

Porte : tests verts ; seuils initiaux validés ou modifiés par le propriétaire.

## 10.7 Arène nocturne, étage 1
- [x] `feat(arena): evolution deterministe` (`arena/evolve.py`)
- [x] `feat(arena): run nocturne` (`arena/nightly.py` : passe rapide, passe fine, juge, top 50 promu, top 10 conservé si 0 survivant, 1 000 agents au départ)
- [x] `feat(ui): vue d'ensemble, classement, fiche agent, generations`
- [x] `feat(arena): plusieurs tours par jour` (ADR-033 : réglage `rounds_per_day`, tours enchaînés par le job, bouton "tour supplémentaire", plafond de promotions partagé, preuve d'apport comptée en jours)
- [x] `feat(arena): delai reglable avant un nouveau coffre-fort` (ADR-034 : 15 jours par défaut au lieu de 30)
- [x] `feat(arena): gain relatif au marche, 5 000 agents en 10 tours` (ADR-035 ; essai à 5 000 agents : 172 s, 5,9 Go ; 10 000 en un tour écartés pour la mémoire)
- [x] Montée en charge : 5 000 agents par tour, 10 tours par jour (10 000 en un seul tour écartés, mémoire)

Porte : trois nuits consécutives sans erreur ; durées affichées.

## 10.8 LightGBM et preuve d'apport
- [x] `feat(arena): series externes dans la passe rapide et la passe fine` (prévisions des modèles actifs, sentiment CryptoBERT, funding Bybit en lecture seule ; 20 % des nouvelles graines ; contrôle de l'AI-Engine)
- [x] `build(backend): lightgbm` (`libomp` sur macOS, image Docker) : lightgbm 4.7.0 ; libomp présent ; `libgomp1` ajouté au Dockerfile (roue Linux liée à `libgomp.so.1`)
- [x] `test(arena): pas de fuite LightGBM` (étiquette à t + h retirée en fin de fenêtre, aucune bougie postérieure vue, prévision seulement après la fin d'entraînement)
- [x] `feat(arena): LightGBM par paire` (`arena/models/lgbm.py`, réentraînement nocturne, variables inspirées d'intelligent-trading-bot) : 360 modèles (20 paires x 18 folds) en 60 s, 1,2 Go
- [x] `feat(arena): preuve d'apport des modeles` (agents identiques avec et sans chaque modèle ; retrait des modèles sans apport) : jumeaux sans le modèle, apport dans `arena_models.contribution_json` et `GET /arena/models` (`uplift`), retrait après 3 générations mesurées sans apport

Porte : apport de chaque modèle affiché sur la page Modèles.

## 10.9 AI-Engine
- [x] `feat(agents): AI-Engine de l'arene` (`agents/arena_engine.py` : boucle hypothèse, génome, test, retour ; mémoire `arena_hypotheses` ; explications ; anomalies ; `llm_calls`, budget, mode dégradé)
- [x] `feat(ui): page AI-Engine` (hypothèses, leçons, coût, apport IA contre mutation déterministe)

Porte : une nuit complète avec propositions intégrées ; aucune hypothèse réfutée reproposée telle quelle.

## 10.10 Étage 2, Fake Engine de l'arène
- [x] `test(arena): regles de promotion` (5 jours, 100 trades, test de dégradation, rétrogradation)
- [x] `feat(arena): runner paper minute` (`arena/paper.py`, prévisions en direct, livre propre à l'arène)
- [x] `feat(arena): promotion hebdomadaire` (`arena/pipeline.py`)
- [x] `feat(notify): notifications arena` (Discord, catégorie "arena" ; livrées avec le runner et la promotion hebdomadaire : entrée à l'étage 2, rétrogradation, prêt pour le réel, dédoublonnées)

Porte : un cycle hebdomadaire complet ; sans signature de l'étage 3, les agents éligibles restent "prêts pour le réel".

## 10.11 Interface complète
- [x] `feat(ui): reglages de l'arene` (seuils, poids, population, horaires)
- [x] `docs(guide): chapitre AI Arena`
- [x] Tests vitest des pages, états vides et erreurs

Porte : suivi d'un agent de sa naissance à l'étage 2 sans quitter l'application.

## 10.12 Étage 3, argent réel (code livré interrupteur éteint, ADR-041)
Préalables du propriétaire : signature d'ADR-031 pour l'étage 3, exception dans la règle 1 de `CLAUDE.md`, choix du budget. L'assistant ne fait aucune de ces actions et n'active jamais l'interrupteur.
- [x] `feat(arena): runner reel` (`arena/live.py` sur le modèle d'`engines/autobot_live.py`, 3 agents au plus, rétrogradation immédiate, coupe-circuits, poche isolée)
- [x] `feat(revolutx): exclusion de la poche arena` (conseiller et AutoCryptoBot)
- [x] `feat(ui): interrupteur Live AI Arena` (carte Modes live de Configuration)

Porte : bout en bout en paper avec un client Revolut X simulé ; activation par le propriétaire uniquement. Porte de test franchie le 2026-11-04 (`tests/test_arena_live.py`). Préalables remplis le 2026-11-04 (ADR-031 signé, exception dans `CLAUDE.md`). Activation : par le propriétaire seul, interrupteur et budget.

## 10.13 Suivi
- [ ] Revue à 30 jours (apport des modèles et de l'AI-Engine, écarts entre étages, coûts)
- [ ] Revue à 90 jours : continuer, ajuster ou arrêter

## Option non retenue pour l'instant
- P9 : famille "LLM trader" à l'étage 2, comme dans Alpha Arena.


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
