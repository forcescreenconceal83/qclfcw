# Statut

| Phase | Tâche | Statut | Date |
|---|---|---|---|
| 0 | Bootstrap | terminé | 2026-09-13 |
| 1 | Backtest funding arb | terminé (no-go live, paper continue) | 2026-09-13 |
| 2 | Hummingbot paper | terminé (paper via core_paper, run démarré) | 2026-09-13 |
| 3 | Risk global et kill switch | terminé | 2026-09-13 |
| 4 | Freqtrade labo | terminé (3 rapports walk-forward, aucune promotion, ADR-012) | 2026-09-13 |
| 5 | Satellite paper | terminé (pipeline paper démarré) | 2026-09-13 |
| 6 | Agents LLM | terminé (mode dégradé sans clé) | 2026-09-13 |
| 7 | Run paper 8 semaines | démarré (semaine 1 : 2026-09-13) | 2026-09-13 |
| hors phases | 08 Discord, navigation, onglets, marque, opportunités, news IA | terminé (lots 0 à 6 : ADR, marque, coquille, onglets, Discord, opportunités, News) | 2026-09-14 |
| hors phases | 09 AutoCryptoBot | 7.1 à 7.4 terminés : mode ombre et mode réel par l'interrupteur (ADR-030) | 2026-09-15 |
| hors phases | 10 AI Arena | lots 10.0 à 10.11 terminés et en service dans le conteneur ; ADR-032 à ADR-039 : anti-surapprentissage, 10 tours par nuit de 5 000 agents, 15 jours d'attente au coffre-fort, gain relatif au marché, trades de l'étage 2 au rythme de l'agent et séjour de 45 jours, collecte horaire du funding, paniers de 1 à 20 cryptos, TiRex ajouté au zoo (les huit modèles du zoo actifs avec un an d'historique sur les 20 cryptos) ; ADR-040 : agents 5196 et 6575 ressuscités à l'étage 2 ; 10.12 (étage 3) codé, testé et signé (ADR-031, ADR-041, exception dans `CLAUDE.md`), interrupteur éteint jusqu'à son activation par le propriétaire ; 10.13 (revues) à venir | 2026-11-04 |

Mettre à jour à chaque tâche terminée.

## Notes de phase

### Phase 0 (2026-09-13)
- `make test` vert (ruff, mypy strict, pytest ; eslint, tsc, vitest).
- `make dev` : backend sur :8100, frontend sur :5174 (ports 8000/5173 occupés sur la machine, voir ADR-003).
- Base SQLite WAL créée automatiquement au démarrage dans `data/platform.db`.

### Phase 1 (2026-09-13)
- Backfill Bybit : 20 paires, 49 254 fundings (2 ans), 700 k bougies 1 h spot + perp (`make backfill`, idempotent).
- Backtest `make backtest` : rapport `data/backtests/<run_id>/report.html` + `summary.json`, grille 4 x 3 seuils.
- Verdict ADR-008 : espérance positive mais rendement ~1 %/an (régime de funding bas, 7 % du temps investi). No-go capital réel, paper avec entrée 10 % / sortie 0 % / maker.

### Phase 2 (2026-09-13)
- Interface `Engine`, adaptateur Hummingbot (hummingbot-api REST, tolère l'absence du conteneur), moteur `core_paper` maison (ADR-007) qui applique les règles pures sur les données Bybit publiques, fills simulés, positions avec `inputs_json`.
- Jobs : sync moteurs (1 min), tick core paper (5 min), réconciliation (5 min), pnl_daily (1 h). Routes `/portfolio`, `/positions`, `/positions/{id}`, `/pnl/daily`, `/engines`.
- Infra Hummingbot : profil compose `hummingbot`, config controller funding arb avec les seuils ADR-008. Le critère "48 h sans erreur" s'applique au run paper de `core_paper` (démarré le 2026-09-13).

### Phase 3 (2026-09-13)
- `risk/limits.py` (seuils versionnés dans `strategy_params` engine `risk`), `risk/monitor.py` (1 min) : drawdown jour > 5 % -> kill switch, liq < 20 % -> réduction 50 %, satellite < -30 % / 90 j -> arrêt. Réconciliation en écart -> stop moteur.
- Kill switch persistant (`risk_state`), `GET/POST /risk/killswitch`, `GET /risk/events`, `GET /risk/limits`, journal `GET /journal/orders` et `/journal/llm-calls`.
- Telegram : `app/core/notify.py`, envoi pour severity >= warning, no-op sans token. Tests : chaque limite déclenche l'action attendue (`tests/test_risk.py`).

### Phase 4 (2026-09-13)
- `infra/freqtrade/` : config dry-run forcé (Bybit spot, 10 paires, 1 h), 3 stratégies (`TrendEmaCross`, `TrendDonchian`, `NewsSentiment` lisant `user_data/data/sentiment.csv`), profil compose `freqtrade`, cibles `make ft-download`, `ft-backtest`, `ft-walkforward`.
- `scripts/freqtrade_walkforward.py` : hyperopt 12 mois / test 3 mois glissant (7 fenêtres, 60 époques), agrège en `backtest_runs`. Exécuté en natif (le daemon Docker OrbStack s'est figé pendant le premier backtest ; `FREQTRADE_BIN` pointe vers un venv avec TA-Lib). Les 3 stratégies sont rejetées hors échantillon (ADR-012) : EMA cross -61 %, Donchian -7,5 %, NewsSentiment -57 % (sans historique de sentiment) contre -39,5 % pour le panier en hold.
- Adaptateur `engines/freqtrade.py` (lecture seule, statut `error` si dry_run=false), `GET /backtests`, page Backtests.

### Phase 5 (2026-09-13)
- Sourcing (DexScreener, CoinGecko, annonces Binance/OKX/Bybit, CryptoPanic), enrichissement GoPlus + DexScreener, 6 filtres purs testés, scoring LLM structuré, règles d'entrée/sortie pures testées, `SatelliteEngine` paper (TP partiel, trailing, stop, sortie temporelle, filtre rouge), approbation 24 h (`POST /candidates/{id}/approve`), page Candidats. Jobs : sourcing 6 h, filtres + scoring 1 h, exécution 5 min.

### Phase 6 (2026-09-13)
- `agents/base.py` (JSON validé, `llm_calls`, budget), `agents/veille.py` (quotidien 06:30 UTC, `sentiment.csv`, alertes ops), `agents/explication.py` (narration à l'ouverture et à la fermeture, template sans clé), `agents/postmortem.py` (lundi 07:00 UTC, jamais appliqué). Routes `/postmortems`, page Post-mortem et détail Position avec narration.
- Sans `ANTHROPIC_API_KEY` les agents tournent en mode dégradé (ADR-011) : renseigner la clé dans `.env` pour activer scoring, narration LLM, sentiment et hypothèses.

### Hors phases : page Revolut X (2026-09-13)
- Conseiller en lecture seule sur le compte Revolut X réel (ADR-018) : client signé Ed25519 sans aucune route d'écriture, règles pures `strategies/spot_advisor.py` (EMA 20/50, Donchian 55/20, régime EMA 100, sentiment veille, veto funding core, candidats satellite approuvés, kill switch, stops, plafonds 35 % majeures / 10 % autres, réserve de cash 10 %), PnL au prix de revient moyen avec frais réels, synchronisation des ordres par semaines, snapshots toutes les 30 min, page `/revolut-x`, groupe Revolut X dans Configuration, chapitre du guide.
- Backtest `make backtest-revolutx` (2 ans spot Bybit, 20 majeures) : -19,1 % contre -60,6 % panier et -18,6 % BTC hold, max drawdown -46 %. Verdict defensive : garde-fou, aucune espérance positive démontrée.

### Phase 7 : suivi hebdomadaire du run paper (démarré le 2026-09-13)

Le control plane doit tourner en continu (`make dev` ou `make up`) : les jobs (tick core 5 min, satellite 5 min / 1 h / 6 h, risk 1 min, pnl_daily 1 h, veille 06:30 UTC, post-mortem lundi 07:00 UTC) ne s'exécutent que si le backend est lancé.

| Semaine | Dates | Sharpe core | Écarts réconciliation | Erreurs d'exécution | Kill switch testé | Notes |
|---|---|---|---|---|---|---|
| 1 | 2026-09-13 au 2026-09-20 | | | | non | démarrage ; régime de funding bas, aucune entrée attendue à court terme ; Bybit refuse les comptes depuis la France (ADR-017), le paper continue sur les données publiques Bybit |

Critères de passage en réel (core, 100 EUR) : Sharpe core > 1, zéro écart non expliqué, zéro erreur non gérée, kill switch testé une fois en conditions réelles de paper (`POST /risk/killswitch`), décision écrite et signée dans `docs/decisions.md`. Le fichier `.live-confirmed` est créé par l'humain uniquement.

### Hors phases : Discord, navigation, marque, opportunités, news IA (2026-09-14)
- Marque Maz CryptoBot (logo, thème, app Dock), Revolut X en accueil, wallet en dialog, Configuration en icône, onglets sur toutes les pages (ADR-025).
- Discord seul canal (Telegram retiré), catégories et mentions réglables, résumé quotidien de 20:00 (ADR-024). Webhook à saisir par le propriétaire dans Configuration > Notifications.
- Opportunités spéculatives exécutables à la main, montant libre borné (ADR-026).
- Page News : pertinence sans LLM, résumé IA toutes les 6 h et à 07:00, premier résumé réel généré (56 articles, ADR-027).

### Hors phases : AutoCryptoBot (2026-09-14)
- Politique pure, coupe-circuits, conviction IA, moteur en mode ombre avec contrefactuel sans IA, page `/autobot` (ADR-028).
- Backtest walk-forward : aucun avantage mesuré (verdict affiché, non bloquant).
- Run #1 en mode ombre depuis le 2026-09-14 ; le mode réel n'est pas implémenté tant qu'ADR-028 n'est pas signé.



---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
