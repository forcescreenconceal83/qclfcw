# Hors phases : Discord, navigation, onglets, marque, opportunités, news IA

Référence : `docs/03-plan-discord-ux-marque.md` (lots 0 à 6). Une case par commit. `make test` vert à chaque commit, `tasks/STATUS.md` mis à jour à chaque lot terminé.

## Lot 0 : décisions
- [x] ADR-024 (Discord, retrait de Telegram), ADR-025 (navigation, onglets, marque), ADR-026 (exécution manuelle des opportunités), ADR-027 (résumé IA des news) dans `docs/decisions.md`
- [x] ADR-028 (AutoCryptoBot) en statut proposé, ligne de signature vide
- [x] `.autobot-live-confirmed` ajouté à `.gitignore`

## Lot 1 : marque et thème
- [x] `chore(brand): assets du logo Maz CryptoBot` (logos versionnés, `frontend/scripts/build-brand.sh`, favicons, logo du robot)
- [x] `feat(ui): theme aux couleurs du logo` (tokens, boutons, graphiques)
- [x] `chore(brand): renommage en Maz CryptoBot` (title, barre du haut, FastAPI, README, textes d'aide)
- [x] `chore(macos): app Dock Maz CryptoBot avec le logo`

Fin du lot : nom accessible "Maz CryptoBot" testé, plus de "crypto-platform" visible dans l'UI, contrôle visuel.

## Lot 2 : coquille
- [x] `feat(ui): Revolut X en page d'accueil` (`/` redirige vers `/revolut-x`, Dashboard en `/dashboard`)
- [x] `feat(ui): icones Wallet et Configuration, wallet dans un dialog global` (avoirs spot, cash en € et en $, rien d'autre ; un seul commit pour ne pas livrer une icone inerte)

Fin du lot : `/` ouvre Revolut X, Configuration uniquement par l'icône, dialog accessible au clavier.

## Lot 3 : onglets
- [x] `feat(ui): composant Tabs` (ARIA, clavier, `?onglet=`)
- [x] `refactor(revolutx): page en onglets`
- [x] `refactor(ui): dashboard en onglets`
- [x] `refactor(ui): positions et detail en onglets`
- [x] `refactor(ui): candidats en onglets`
- [x] `refactor(ui): journal sur le composant Tabs`
- [x] `refactor(ui): backtests en onglets`
- [x] `refactor(ui): post-mortem en onglets`
- [x] `refactor(ui): configuration en onglets`

Fin du lot : un test `?onglet=` par page, textes d'aide à jour.

## Lot 4 : Discord
- [x] `feat(notify): message structure et dispatcher asynchrone`
- [x] `feat(notify): canal Discord par webhook`
- [x] `refactor(notify): retrait de Telegram` (meme commit que le canal Discord)
- [x] `feat(settings): groupe notifications Discord et type multiselect`
- [x] `feat(notify): catalogue ordres, recommandations, opportunites, alertes`
- [x] `feat(notify): resume quotidien de 20:00`
- [x] `docs(guide): notifications Discord`

Fin du lot : message de test reçu dans le salon (à faire par le propriétaire avec son webhook), kill switch paper activé puis relâché = deux messages, aucun secret dans les logs.

## Lot 5 : opportunités spéculatives exécutables
- [x] `feat(opportunities): intention (meme commit que l'execution) d'achat manuel pure`
- [x] `feat(revolutx): execution des opportunites hors conseil`
- [x] `feat(ui): boutons d'execution des opportunites`

Fin du lot : tests purs et API au faux client, aucun ordre de test sur le compte réel.

## Lot 6 : page News
- [x] `feat(news): score de pertinence pur` (termes des recommandations et des opportunités)
- [x] `feat(agents): resume IA des news`
- [x] `feat(api): routes news` (meme commit que l'agent)
- [x] `feat(ui): page News`

Fin du lot : résumé généré (ou mode dégradé sans clé), faits reliés à leurs articles, envoi Discord du matin.


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
