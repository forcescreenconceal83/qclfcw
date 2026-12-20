# Plan : Discord, navigation, onglets, marque "Maz CryptoBot", opportunités, news IA et AutoCryptoBot

Statut : proposé le 2026-09-14, complété le même jour (lots 5 à 7) puis ajusté avec les réponses du propriétaire (voir "Décisions du propriétaire"). Non implémenté.

Ce document découpe la demande en lots livrables, chacun avec ses fichiers, ses critères de fin et ses tests. Il ne remplace pas `docs/02-spec-open-source.md`. Les lots 0 à 6 ne touchent ni aux règles de décision, ni au risk, ni au mode live. Le lot 7 (AutoCryptoBot) demande une exception écrite et signée par le propriétaire (voir ADR-028).

## Demande

1. Intégrer Discord pour recevoir des notifications.
2. Faire de Revolut X la première page.
3. Déplacer le wallet Revolut X dans une fenêtre (dialog) ouverte par une icône en haut à droite.
4. Déplacer le lien de la page Configuration vers une icône en haut à droite.
5. Remplacer les longues pages qui défilent par des onglets.
6. Renommer l'application en "Maz CryptoBot".
7. Utiliser le logo fourni et ses couleurs comme thème.
8. Pouvoir exécuter les recommandations de la section "Opportunités spéculatives".
9. Une page de résumé IA des news crypto qui nous concernent.
10. Une fonctionnalité et une page AutoCryptoBot : un budget inférieur à 200 € confié au bot, qui achète et vend seul sur Revolut X en s'appuyant sur tout ce que la plateforme sait faire (algos, moteurs, IA, news).

## État actuel (constats)

- **Notifications** : `backend/app/core/notify.py` expose un `Notifier` (protocole `send(text) -> bool`), un `TelegramNotifier` et un `NullNotifier`. Seul `risk/events.py::emit()` envoie, pour severity >= warning. Le groupe `notifications` de `core/settings_registry.py` ne connaît que Telegram, avec un bouton de test (`settings_tests.py::_telegram`). `core/secrets.py` réinitialise le notifier après une sauvegarde (`notify.set_notifier(None)`). L'envoi est synchrone (timeout 5 s) dans la session DB de l'appelant.
- **Événements émis aujourd'hui** : réconciliation (`reconcile/job.py`), veille (`agents/veille.py`), kill switch activé / relâché (`api/risk.py`), ordres Revolut X (`revolutx/execution.py`), bascule de mode (`api/settings.py`), approbation satellite (`api/candidates.py`), limites du monitor (`risk/monitor.py`).
- **Navigation** : `frontend/src/components/layout/app-shell.tsx` porte une barre du haut (nom "crypto-platform" en dur, `ModePill`, `BackendStatus`) et une barre latérale `NAV_ITEMS` (Dashboard en `/`, Revolut X en 7e, Configuration en dernier). Routes dans `frontend/src/App.tsx`.
- **Pages longues** : `revolutx.tsx` (911 lignes, 9 blocs empilés), `candidates.tsx` (527), `backtests.tsx` (439), `journal.tsx` (422, déjà en onglets maison), `settings.tsx` (363, 9 groupes empilés), `postmortems.tsx`, `position-detail.tsx`.
- **Composants UI** : `components/ui/{badge,button,card,dialog,select,table}.tsx`. Le `Dialog` maison gère déjà Échap, clic sur le fond et piège de focus. Pas de composant `Tabs` réutilisable : `journal.tsx` code son `tablist` à la main.
- **Thème** : tokens Tailwind 4 dans `frontend/src/index.css` (`@theme`), fond `#0b0f14`, primaire bleu `#3b82f6`, thème sombre uniquement.
- **Nom** : "crypto-platform" dans `frontend/index.html` (title), `app-shell.tsx`, `backend/app/main.py` (titre FastAPI), `settings_tests.py` (message de test), `README.md`, et "Crypto Platform" dans l'app Dock (`Makefile` cible `dock-app`, `infra/macos/*`).
- **Logo** : déposé le 2026-09-14 dans `frontend/public/brand/` (non versionné à ce jour) : `logo-full-dark.png` (1254 x 1254, fond marine, sans transparence) et `logo-full-transparent.png` (500 x 500, fond transparent).
- **Opportunités spéculatives** (ADR-023) : `strategies/opportunities.py` évalue les candidats et n'en transforme en recommandation (avec bouton Exécuter) que 3 au plus, si la part quantitative vaut au moins 50 et le score IA au moins 60. Les autres candidats sont affichés dans `components/opportunities.tsx` ("filtres OK" ou "rejetée") **sans bouton**. Au calcul du 2026-09-14 20:23 : 8 candidats, 3 passent les filtres (T, PEPE, FET, potentiel 9 à 16 / 100), aucun conseillé. L'exécution passe par `revolutx/execution.py::prepare()`, qui exige une recommandation présente dans le dernier calcul (`_find_recommendation`).
- **News** : table `news` (542 articles du 2025-12-29 au 2026-09-14 ; The Defiant, Bankless, Decrypt, Cointelegraph, CryptoPotato, CoinDesk, The Block, Bitcoin Magazine, annonces Binance, Bybit, OKX, Kraken), job horaire. Scores LLM par actif dans `asset_sentiment` (`agents/revolutx_news.py`, toutes les 6 h), études d'opportunités dans `agents/opportunity_study.py`, agent de veille quotidien. Aucune page ne montre les news elles-mêmes. Budget LLM quotidien `llm_daily_budget_usd` (5 USD par défaut) appliqué par `agents/base.py`.
- **Compte Revolut X** (calcul du 2026-09-14) : wallet d'environ 1 707 USD, cash d'environ 170 USD (127 USD et 37 EUR), soit déjà la réserve de cash de 10 % du conseiller. Le budget d'AutoCryptoBot sera déposé par le propriétaire une fois le bot prêt.
- **Verdicts existants** : aucune stratégie de la plateforme n'a d'espérance positive démontrée. Freqtrade rejeté hors échantillon (ADR-012), conseiller Revolut X -19,1 % sur 21 mois contre -18,6 % pour BTC hold (ADR-018, verdict défensif), cinq signaux supplémentaires rejetés (ADR-020), opportunités non backtestées (ADR-023), funding arb en régime bas (ADR-008).

## Principes transverses

- Règle 1 (aucun LLM dans la décision) tenue partout, AutoCryptoBot compris : les notifications et le résumé de news sont des sorties. Dans le bot, l'IA **encourage et oriente** (décision du propriétaire) par des scores stockés que la règle pure utilise dans les deux sens ; elle ne fixe jamais un ordre ni un montant, et aucun appel LLM ni réseau n'est ajouté dans `strategies/`, `risk/` ou `engines/`.
- Règle 2 : seul le lot 7 la touche, par une exception au même titre que la page Revolut X (ADR-021), à signer par le propriétaire. L'assistant n'active jamais le mode réel du bot et ne crée jamais `.live-confirmed`.
- Aucune dépendance nouvelle : Discord passe par `httpx` (déjà présent), les onglets et le dialog sont des composants maison, la police système est conservée.
- Les ADR sont écrits avant le code (lot 0).
- Un commit conventional par tâche, `make test` vert à chaque commit, `tasks/STATUS.md` mis à jour.
- Pas de tiret cadratin (U+2014) dans le code, l'UI ou les docs.

## Ordre des lots

| Lot | Contenu | Dépend de | Risque |
|---|---|---|---|
| 0 | ADR-024 (Discord) et ADR-025 (navigation, onglets, marque) | aucun | nul |
| 1 | Marque et thème : nom, logo, favicon, couleurs, icône Dock | 0 | faible |
| 2 | Coquille : Revolut X en premier, icônes Wallet et Configuration en haut à droite | 1 | moyen (tests de routes) |
| 3 | Composant `Tabs` puis migration page par page | 2 | moyen (tests de pages) |
| 4 | Notifications Discord, retrait de Telegram | 0 | moyen (backend, secrets) |
| 5 | Exécution manuelle des opportunités spéculatives | 0 | moyen (ordres réels, confirmation humaine) |
| 6 | Page News : résumé IA des news qui nous concernent | 3 (onglets), 4 pour l'envoi Discord | faible (lecture seule) |
| 7 | AutoCryptoBot : backtest, mode ombre, puis mode réel plafonné | 4, 5, 6 et signature d'ADR-028 | élevé (ordres réels sans clic humain) |

Le lot 4 est indépendant de 1 à 3 et peut être fait en premier ou en parallèle. Le lot 7 se découpe en étapes ; le verdict du backtest informe mais ne bloque pas le passage en réel (décision du propriétaire).

## Décisions du propriétaire (2026-09-14)

| Sujet | Décision | Effet sur le plan |
|---|---|---|
| Logo | Fichiers déposés | Lot 1.1 : dérivés générés depuis ces fichiers |
| Dialog wallet | Uniquement le wallet : avoirs spot, cash en € et en $ | Lot 2.3 : ni profit, ni argent transféré, ni `MoneyTile` |
| Résumé quotidien Discord | 20:00 Europe/Paris | Lot 4.2 |
| Mentions Discord | Ordres, résumés, recommandations, opportunités spéculatives, alertes | Lot 4 : mention activée par défaut sur ces catégories, réglable par catégorie |
| Telegram | Retiré | Lot 4 : suppression du code, des réglages, des tests et des textes d'aide |
| Police | Police système | Lot 1.3 |
| Discord | Entièrement configurable dans la page Configuration | Lot 4.3 |
| Budget AutoCryptoBot | Dépôt par le propriétaire quand tout est prêt | Lot 7 : activation conditionnée au cash disponible |
| Profil du bot | "Courageux" : seuils larges, nombreux achats et ventes, même petits, dans la limite de ce qui est disponible pour le bot | Lot 7 : profil de paramètres et coupe-circuits revus |
| Backtest raté | Pas de blocage dans le code d'AutoCryptoBot, la décision reste au propriétaire | Lot 7.2 : verdict affiché, jamais bloquant |
| Opportunités manuelles | Même logique : plusieurs achats et ventes, petits montants possibles, limite = ce qui est disponible | Lot 5 : plus de plafond de 50 USD ni de limite d'un achat par jour |
| Mots-clés des news | Ceux qu'utilisent déjà les recommandations et les opportunités spéculatives | Lot 6 : liste dérivée du code, pas de saisie libre obligatoire |
| Coupe-circuits du bot | Pause des achats à -50 % du budget, sans liquidation automatique ; plus d'achat du jour à -25 % | Lot 7 : valeurs retenues |
| Mode ombre | 7 jours minimum, vérification technique | Lot 7.3 et activation |
| Liens Discord | Vers `http://localhost:5174`, consultés sur le Mac uniquement pour l'instant | Lot 4 : `public_base_url` par défaut ; accès mobile hors périmètre |
| IA dans AutoCryptoBot | L'IA ne freine pas le bot : elle l'encourage et l'oriente | Lot 7 : scores IA utilisés dans les deux sens, aucun veto IA, mesure de l'apport de l'IA par contrefactuel |

---

## Lot 0 : décisions à écrire dans `docs/decisions.md`

### ADR-024 : notifications Discord

- Contexte : le propriétaire veut recevoir les alertes sur Discord. Telegram existe mais n'est pas configuré ; le propriétaire décide de le retirer.
- Décision :
  - Canal par **webhook Discord** (URL de webhook d'un salon), pas de bot : aucun token de bot, aucune permission Discord à gérer, envoi seul. Un bot ne se justifierait que pour des commandes entrantes, exclues ici (rien ne doit piloter le trading depuis Discord).
  - L'URL du webhook est un **secret** (quiconque la connaît peut poster) : stockée chiffrée dans `data/secrets.json.enc` (ADR-013), jamais en base ni en log (on journalise seulement l'id du webhook, jamais le token).
  - Telegram est **retiré** (code, réglages, tests, guide). Discord devient le seul canal. La mention "notification Telegram" de `docs/02-spec-open-source.md` et d'ADR-021 se lit désormais "notification Discord" ; les ADR passés ne sont pas réécrits.
  - Mention de l'utilisateur configurable par catégorie, activée par défaut sur les ordres, résumés, recommandations, opportunités spéculatives et alertes.
  - Envoi **hors du chemin critique** : file en mémoire et un thread unique d'envoi, pour qu'un Discord lent ne bloque ni le monitor risk (1 min) ni une transaction DB.
  - Catalogue d'événements avec sévérité, anti-spam par clé, et interrupteurs par catégorie dans Configuration.
- Conséquences : pas de dépendance ; notifications perdues si le backend s'arrête avant l'envoi (acceptable, la base reste la source de vérité via `risk_events`) ; limite Discord de 30 messages par minute par webhook, gérée par le throttle et le `retry_after` des réponses 429.

### ADR-025 : navigation, onglets et marque Maz CryptoBot

- Contexte : la page Revolut X est la plus utilisée ; les pages longues obligent à défiler ; l'app n'a pas d'identité.
- Décision :
  - `/` redirige vers `/revolut-x` (chemin canonique conservé pour les liens du guide) ; le Dashboard passe en `/dashboard`.
  - Wallet Revolut X et Configuration sortent de la barre latérale et deviennent des icônes à droite de la barre du haut. Configuration reste une page (`/configuration`) ; le wallet devient un dialog global.
  - Composant `Tabs` unique, onglet actif synchronisé dans l'URL (`?onglet=`) pour garder les liens profonds et l'état au rechargement.
  - Nom affiché "Maz CryptoBot". Les identifiants techniques ne changent pas : nom du dépôt, `NAMESPACE` UUID de `revolutx/execution.py` (le changer casserait l'idempotence des `client_order_id` et pourrait renvoyer un ordre déjà passé), noms de conteneurs, chemins `data/`.
  - Palette dérivée du logo, en gardant des couleurs sémantiques distinctes de la couleur de marque (voir lot 1).
- Conséquences : les tests qui supposent le Dashboard en `/` sont à adapter ; les favoris `/` ouvrent désormais Revolut X.

### ADR-026 : exécution manuelle des opportunités spéculatives

Résumé ; détail au lot 5. Un candidat qui passe tous les filtres durs peut être acheté ou vendu sur clic humain même si son score ne suffit pas à en faire un conseil, plusieurs fois par jour et pour de petits montants. Le montant est choisi par l'humain (pré-rempli avec la taille de la règle), limité par le cash disponible, le minimum de la paire et les plafonds d'ADR-021 ; la poche de 6 % d'ADR-023 devient un avertissement pour ces ordres manuels. Tous les autres contrôles d'ADR-021 s'appliquent, avec une confirmation renforcée. Un candidat rejeté par un filtre dur n'est jamais exécutable.

### ADR-027 : résumé IA des news

Résumé ; détail au lot 6. Un agent produit un résumé structuré des news filtrées par un profil d'intérêt pur (actifs détenus, candidats, univers du bot, et les termes déjà utilisés par les recommandations et les opportunités spéculatives). Chaque fait cite sa source et son lien. Le résumé est journalisé dans `llm_calls`, stocké, et **sans effet** sur les règles.

### ADR-028 : AutoCryptoBot, exception de trading autonome plafonné sur Revolut X

Résumé ; détail au lot 7. Exception à la confirmation humaine par ordre (ADR-021) et à la règle 2, limitée à un budget de 200 € au plus (plafond codé en dur), un portefeuille isolé comptablement dans le compte Revolut X, une politique pure qui combine les signaux existants, orientée et encouragée par des scores IA stockés (sans veto IA, avec au moins un signal quantitatif par entrée), avec un profil "courageux" (rotation fréquente, petits ordres, tout le budget utilisable), une mise en service par étapes (backtest informatif et non bloquant, puis mode ombre, puis réel activé par le propriétaire) et des coupe-circuits larges mais automatiques. Cet ADR n'est valable qu'avec la mention "Décision du propriétaire, signée le AAAA-MM-JJ" écrite par le propriétaire, et une mise à jour de la règle 2 de `CLAUDE.md` faite par lui.

**Critère de fin du lot 0** : ADR-024 à ADR-027 dans `docs/decisions.md` (commit `docs(decisions): ADR-024 a ADR-027`). ADR-028 est écrit en statut "proposé" et n'est pas implémenté au-delà du mode ombre tant qu'il n'est pas signé.

---

## Lot 1 : marque et thème

### 1.1 Assets du logo

Fait par le propriétaire :

- `frontend/public/brand/logo-full-dark.png` : version sur fond marine (1254 x 1254, sans transparence).
- `frontend/public/brand/logo-full-transparent.png` : version fond transparent (500 x 500).

À versionner avec le lot. Dérivés générés par un script `frontend/scripts/build-brand.sh` (sips, déjà utilisé pour l'icône Dock) :

- `logo-mark.png` : le robot seul recadré sans le texte, depuis `logo-full-transparent.png` (fond transparent, adapté à la barre du haut), en 128 px et 64 px. La source ne fait que 500 px : le robot recadré fait environ 250 px, suffisant pour ces tailles.
- `favicon-32.png`, `favicon-16.png`, `apple-touch-icon.png` (180 px) depuis le robot de `logo-full-dark.png` (fond marine, meilleure résolution).
- `infra/macos/AppIcon.icns` régénéré depuis `logo-full-dark.png` recadré sur le robot : adapter `infra/macos/build-icon.sh` pour accepter un PNG source en plus du SVG. L'actuel `icon.svg` est remplacé ou supprimé.

Idéalement, redessiner le robot en SVG (formes simples : casque, visière, yeux arcs, antenne) pour un rendu net à 24 px dans la barre du haut. Optionnel, le PNG 64 px suffit pour commencer.

### 1.2 Nom

| Fichier | Changement |
|---|---|
| `frontend/index.html` | `<title>Maz CryptoBot</title>`, `<link rel="icon">`, `apple-touch-icon`, `<meta name="theme-color" content="#0a1122">` |
| `frontend/src/components/layout/app-shell.tsx` | `h1` remplacé par logo + mot-symbole "Maz**Crypto**Bot" (Maz et Bot en blanc, Crypto en vert), texte accessible "Maz CryptoBot" |
| `backend/app/main.py` | `title="Maz CryptoBot control plane"` |
| `backend/app/core/settings_tests.py` | message de test "Maz CryptoBot : test de notification OK" |
| `README.md` | titre `# Maz CryptoBot` (le dépôt garde son nom) |
| `Makefile` (`dock-app`), `infra/macos/*` | `DOCK_APP` devient `Maz CryptoBot.app`, commentaires et nom du fichier AppleScript ; prévoir la suppression de l'ancienne `Crypto Platform.app` |
| `frontend/src/content/pages.ts`, `content/guide/*` | occurrences du nom dans les textes d'aide |
| `CLAUDE.md` | première ligne : mentionner le nom produit |

Ne pas renommer : `NAMESPACE` UUID (`revolutx/execution.py`), `package.json` `name`, services Docker, `data/platform.db`. Les `User-Agent` des sources de recherche peuvent rester (neutres vis-à-vis des APIs tierces).

### 1.3 Palette issue du logo

Couleurs relevées sur le logo :

| Élément du logo | Couleur |
|---|---|
| Fond marine | `#0a1122` (dégradé jusqu'à `#070c18`) |
| Visière du robot | `#141d33` |
| Vert menthe (yeux, barres, "Crypto") | `#2ee59d` vers `#1fcf7f` |
| Flèche verte | `#4ade80` |
| Orange Bitcoin | `#f7931a` vers `#fbb03b` |
| Casque blanc / argent | `#f1f5f9` / `#cbd5e1` |

Tokens proposés dans `frontend/src/index.css` :

```css
@theme {
  --color-background: #0a1122;
  --color-foreground: #eef2f7;
  --color-card: #111a2e;
  --color-card-foreground: #eef2f7;
  --color-muted: #18233a;
  --color-muted-foreground: #94a3b8;
  --color-border: #22304a;
  --color-primary: #2ee59d;            /* vert menthe du logo */
  --color-primary-foreground: #06121f; /* texte sombre sur vert : contraste AA */
  --color-accent: #f7931a;             /* orange Bitcoin, usage ponctuel */
  --color-accent-foreground: #1a0f00;
  --color-positive: #4ade80;
  --color-negative: #f87171;
  --color-warning: #fbbf24;
  --color-ring: #2ee59d;
}
```

Points d'attention :

- **Collision vert de marque / vert de profit** : le vert primaire sert au chrome (boutons, onglet actif, lien actif, focus) ; le PnL positif garde un vert distinct et toujours un signe `+`. Vérifier les tableaux PnL : jamais la couleur seule pour porter l'information.
- **Orange Bitcoin / warning** : proches. L'orange reste un accent (icône wallet, badge "compte réel"), `warning` passe à l'ambre `#fbbf24`.
- **Boutons primaires** : texte sombre sur vert (le blanc sur `#2ee59d` échoue au contraste). Adapter `components/ui/button.tsx`.
- Vérifier le contraste AA (4,5:1) de `muted-foreground` sur `card` et de `primary` sur `background`.
- Graphiques Recharts (`equity-chart.tsx`, `profit-chart.tsx`, `windows-chart.tsx`) : couleurs de séries codées en dur à remplacer par les tokens (`var(--color-primary)`, etc.).
- Barre latérale : lien actif en `bg-primary/10 text-primary`, liseré gauche vert.
- Police : police système conservée (décision du propriétaire). Le mot-symbole de la barre du haut reproduit les couleurs du logo, pas sa typographie.

### Tests et critères de fin du lot 1

- `app-shell.test.tsx` : le nom accessible "Maz CryptoBot" est présent.
- Recherche vide de `crypto-platform` dans les textes visibles (`grep -rn "crypto-platform" frontend/src frontend/index.html`).
- Contrôle visuel de chaque page (Revolut X, Configuration, Journal, graphiques) en `make dev-local`.
- `make test` vert.
- Commits : `chore(brand): assets du logo Maz CryptoBot`, `feat(ui): theme aux couleurs du logo`, `chore(brand): renommage en Maz CryptoBot`, `chore(macos): app Dock Maz CryptoBot avec le logo`.

---

## Lot 2 : coquille de l'application

### 2.1 Revolut X en première page

- `frontend/src/App.tsx` : `<Route index element={<Navigate to="/revolut-x" replace />} />`, nouvelle route `dashboard` pour `DashboardPage`.
- `app-shell.tsx`, `NAV_ITEMS` : Revolut X en tête, puis AutoCryptoBot (`/autobot`, lot 7), News (`/news`, lot 6), Dashboard (`/dashboard`), Positions, Candidats, Journal, Backtests, Post-mortem, Guide. Les entrées News et AutoCryptoBot arrivent avec leurs lots. Configuration sort de la liste. Le `end: true` du Dashboard devient inutile (plus de chemin racine).
- Liens internes à vérifier : tout `to="/"` ou `navigate("/")` (retours depuis le détail de position, page introuvable) et les liens du guide vers le Dashboard.
- Tests : `app-shell.test.tsx` ("Equity totale" attendu sur `/` devient `/dashboard`), nouveau test "`/` affiche Revolut X", `dashboard.test.tsx` avec la nouvelle route.

### 2.2 Barre du haut : zone d'actions à droite

Disposition cible :

```
[robot] Maz CryptoBot  [paper]                     [état backend] [wallet] [engrenage]
```

- Nouveau composant `components/layout/top-bar-actions.tsx` : boutons icônes (`Button` variante `ghost`, taille icône 36 px), `aria-label` et `title` explicites ("Wallet Revolut X", "Configuration").
- L'engrenage est un `NavLink` vers `/configuration`, état actif visible (anneau vert) quand on est sur la page.
- Sur mobile, la barre garde les deux icônes visibles ; `BackendStatus` se réduit à une pastille.
- La bannière live ("Retour en paper dans Configuration") pointe désormais vers l'icône : transformer le mot en lien.

### 2.3 Wallet Revolut X en dialog

Périmètre décidé : **uniquement le wallet**. Le dialog montre :

- la valeur totale du wallet ;
- le cash par devise, en € et en $ (quantité et contre-valeur, depuis `payload.cash`) ;
- les avoirs spot (tableau `WalletTable` : actif, quantité, valeur, poids), et les actifs sans cotation ;
- si AutoCryptoBot est actif (lot 7), la part de la poche du bot signalée par un badge.

Il ne montre ni profit de trading, ni argent transféré, ni `MoneyTile`, ni recommandations : tout cela reste sur la page Revolut X.

- Extraire de `pages/revolutx.tsx` vers `components/revolutx/` : `WalletTable` et les petits helpers qu'il utilise (`fmtMoney`, `StanceBadge`, `Signals`). Nouveau composant `CashBalances` (une ligne par devise). La page devient plus courte et le dialog réutilise le même code.
- Nouveau `components/revolutx/wallet-dialog.tsx` :
  - données via `useRevolutXOverview()` (cache TanStack Query partagé avec la page, aucune requête en double) ;
  - en-tête : "Wallet Revolut X", badge "compte réel", date de calcul, bouton Actualiser (`useRevolutXRefresh`) ;
  - états : chargement, erreur, non configuré (lien vers `/configuration`), aucun calcul ;
  - largeur `max-w-4xl`, tableau dans un conteneur `overflow-x-auto`, plein écran sous 640 px ;
  - lecture seule : aucun bouton "Exécuter" dans le dialog (les ordres restent sur la page, avec les contrôles d'ADR-021).
- Option : afficher la valeur totale du wallet à côté de l'icône sur écran large, masquée si non configuré.
- La carte Wallet est retirée de la page Revolut X et remplacée dans l'onglet Synthèse (lot 3) par un lien "Voir le wallet" qui ouvre le même dialog, pour n'avoir qu'un seul endroit.
- Tests : `wallet-dialog.test.tsx` (ouverture par l'icône, fermeture par Échap, état non configuré, rendu des avoirs et du cash en € et en $ à partir du mock `revolutx.test.tsx`, absence de profit et d'argent transféré), `revolutx.test.tsx` adapté.

### Critères de fin du lot 2

- `/` ouvre Revolut X, `/dashboard` le Dashboard, `/configuration` accessible uniquement par l'icône (plus dans la barre latérale).
- Dialog wallet ouvrable depuis toutes les pages, accessible au clavier.
- `make test` vert. Commits : `feat(ui): Revolut X en page d'accueil`, `feat(ui): icones Wallet et Configuration dans la barre du haut`, `feat(revolutx): wallet dans un dialog global`.

---

## Lot 3 : onglets à la place du défilement

### 3.1 Composant `components/ui/tabs.tsx`

- API : `<Tabs items={[{ id, label, count?, badge? }]} value onChange />` plus `<TabPanel id>`, ou un hook `useTabParam(defaultId, ids)` qui lit et écrit `?onglet=` via `useSearchParams` (`replace: true` pour ne pas polluer l'historique).
- Accessibilité WAI-ARIA : `role="tablist"`, `role="tab"`, `aria-selected`, `aria-controls`, `role="tabpanel"`, flèches gauche / droite, Home / End, `tabIndex` itinérant.
- Style : reprend celui de `journal.tsx` (soulignement `border-primary`), défilement horizontal si les onglets débordent sur mobile.
- Compteur optionnel (ex. "Avertissements 3", "En attente 2") pour ne pas cacher une information importante derrière un onglet.
- Tests : `tabs.test.tsx` (clavier, synchronisation URL, id inconnu dans l'URL retombe sur l'onglet par défaut).

Règle d'usage : ce qui doit être vu en permanence reste **au-dessus** des onglets (en-tête, alertes, erreurs de synchro, tuiles de synthèse courtes, kill switch). Les onglets ne cachent jamais une alerte.

### 3.2 Découpage page par page

| Page | Au-dessus des onglets | Onglets |
|---|---|---|
| Revolut X | En-tête et Actualiser, statut d'import, erreur de synchro, `StatsTiles` | **Synthèse** (`ProfitCard`, lien "Voir le wallet") ; **Recommandations** (bandeau backtest, conseils core, opportunités spéculatives, bouton Exécuter) ; **Marché** (`MarketTable`) ; **Ordres** (`TradesTable`) ; **Méthode** (`EnginesCard`, sources de recherche, avertissements avec compteur) |
| Dashboard | Tuiles d'equity | **Equity** (graphique vs BTC hold) ; **Moteurs** (`EnginesTable`) |
| Positions | En-tête | **Ouvertes** ; **Fermées** ; **Toutes** (remplace le `Select` de statut ; le filtre moteur reste un `Select`) |
| Détail de position | En-tête de position et chiffres clés | **Pourquoi** (ouverte, fermée, attendu vs réalisé) ; **Ordres** ; **Chronologie** |
| Candidats | Pipeline (tuiles cliquables) | **À approuver** (compteur) ; **Scorés** ; **Rejetés** ; **Tous**. Les tuiles et les onglets pilotent le même filtre `status` |
| Journal | Carte kill switch | **Événements** ; **Ordres** ; **Appels LLM** (migration vers le composant commun, comportement inchangé) |
| Backtests | Liste des runs (colonne gauche) | Détail du run sélectionné : funding arb **Résumé** / **Référence BTC** / **Sensibilité** ; Freqtrade **Résumé** / **Profit par fenêtre** / **Walk-forward** |
| Post-mortem | Sélecteur de rapport | **Rapport** ; **Hypothèses** |
| Configuration | Carte Mode (paper / live), toujours visible | **Général** (capital) ; **LLM** ; **Exchanges** (exchange, Hummingbot, Freqtrade) ; **Revolut X** ; **Sources** (sources satellite, wallets V2) ; **Notifications** (Discord) |
| Guide | inchangé | déjà découpé par chapitres (`/guide/:slug`) |
| News (lot 6) | Date du résumé, bouton Régénérer | voir lot 6 |
| AutoCryptoBot (lot 7) | État du bot, mode, budget, coupe-circuits | voir lot 7 |

Pour Configuration, le regroupement se fait côté frontend par une table `id de groupe -> onglet` dans `settings.tsx` ; un groupe inconnu tombe dans "Général" pour ne jamais disparaître. Le bouton Enregistrer reste par groupe ; signaler une modification non enregistrée avant de changer d'onglet.

### Tests et critères de fin du lot 3

- Chaque test de page existant adapté : cliquer l'onglet avant de chercher un contenu qui n'est plus dans l'onglet par défaut.
- Un test par page vérifiant que `?onglet=<id>` ouvre le bon onglet.
- Aucune page ne dépasse environ deux hauteurs d'écran dans son onglet par défaut (contrôle visuel en 1440 x 900 et 390 x 844).
- Mettre à jour `content/pages.ts` (sections "Lire la page") et le guide.
- Un commit par page : `feat(ui): composant Tabs`, `refactor(revolutx): page en onglets`, etc.

---

## Lot 4 : notifications Discord (Telegram retiré)

### 4.0 Retrait de Telegram

| Fichier | Changement |
|---|---|
| `backend/app/core/notify.py` | suppression de `TelegramNotifier` |
| `backend/app/core/config.py` | suppression de `telegram_bot_token`, `telegram_chat_id` |
| `backend/app/core/settings_registry.py` | groupe `notifications` réécrit pour Discord |
| `backend/app/core/settings_tests.py` | `_telegram` remplacé par `_discord`, cible `discord` |
| `backend/app/api/settings.py` | case "Notifications Telegram configurees" devient "Notifications Discord configurees" |
| `backend/tests/test_risk.py`, `backend/tests/test_settings.py` | tests Telegram remplacés par leurs équivalents Discord |
| `.env.example` | lignes `TELEGRAM_*` supprimées (et les lignes vides ajoutées hors commit nettoyées), `DISCORD_WEBHOOK_URL=` ajoutée en commentaire : la saisie normale se fait dans Configuration |
| `frontend/src/content/pages.ts`, `content/guide/02-getting-started.md`, `06-risk.md`, `08-accounts.md`, `09-going-live.md` | Telegram remplacé par Discord |
| Secrets existants | les clés `telegram_*` éventuellement présentes dans `data/secrets.json.enc` sont ignorées à la lecture puis retirées à la prochaine sauvegarde |

Ne changent pas : `research/types.py`, `agents/opportunity_study.py`, `revolutx/service.py` et le guide Revolut X, où "Telegram" désigne une source sociale (sentiment seulement, ADR-023) ; `infra/freqtrade/config.dryrun.json` (bloc Telegram de Freqtrade, déjà désactivé).

### 4.1 Backend

**Configuration** (`core/config.py`, `core/settings_registry.py`), groupe `notifications` "Notifications Discord", tout saisissable dans la page Configuration :

| Clé | Type | Rôle |
|---|---|---|
| `discord_enabled` | bool | Interrupteur général, désactivé par défaut |
| `discord_webhook_url` | secret | URL du webhook du salon (Paramètres du salon > Intégrations > Webhooks) |
| `discord_mention_user_id` | text | Id utilisateur Discord à mentionner (`<@id>`) |
| `notify_min_severity` | select `info` / `warning` / `critical` | Seuil global, défaut `info` pour recevoir résumés et recommandations |
| `notify_categories` | liste de cases | Catégories envoyées (défaut : toutes) |
| `notify_mention_categories` | liste de cases | Catégories avec mention (défaut : `ordres`, `resume`, `recommandations`, `opportunites`, `alertes`) |
| `daily_summary_time` | text `HH:MM` | Heure du résumé quotidien, défaut `20:00` (Europe/Paris) |
| `public_base_url` | text | Base des liens vers les pages, défaut `http://localhost:5174` |

`test_target="discord"` envoie un message de test avec mention et rend le code HTTP de Discord. Le registre actuel ne connaît que les types `secret | text | number | bool | select` : ajouter le type `multiselect` (options fixes, stockage en liste JSON) au registre, à l'API et à `settings.tsx`.

Validation de l'URL : `https://discord.com/api/webhooks/<id>/<token>` (accepter aussi `discordapp.com` et `ptb.` / `canary.`), refus de tout autre hôte pour éviter qu'un secret mal saisi serve de SSRF.

**`core/notify.py`** :

- Faire évoluer le protocole vers un message structuré :

  ```python
  @dataclass(frozen=True)
  class Notification:
      category: str        # alertes, ordres, recommandations, opportunites, resume, satellite, ops, autobot
      severity: str        # info, warning, critical
      title: str
      body: str
      fields: dict[str, str] = field(default_factory=dict)
      url: str | None = None      # lien vers la page du control plane
      dedup_key: str | None = None
  ```

- `DiscordNotifier` : `POST <webhook>?wait=true` avec un embed :
  - `username` "Maz CryptoBot" ; `avatar_url` seulement si une URL publique du logo est configurée (sinon l'avatar du webhook, réglable dans Discord : y téléverser le logo) ;
  - couleur par sévérité : info `0x2EE59D` (vert du logo), warning `0xF7931A` (orange Bitcoin), critical `0xF87171` ;
  - `title` limité à 256 caractères, `description` à 4096, 25 `fields` maximum, total embed 6000 ; troncature propre ;
  - mention `<@id>` en tête du champ `content` si la catégorie est dans `notify_mention_categories` ; `allowed_mentions: {"parse": [], "users": [id]}` pour que seul l'utilisateur configuré puisse être mentionné (jamais `@everyone` depuis un texte d'événement) ;
  - 429 : lire `retry_after`, une seule nouvelle tentative si le délai est inférieur à 10 s, sinon abandon journalisé ; 4xx autre : abandon journalisé sans l'URL ; 5xx ou réseau : une nouvelle tentative.
- `NotificationDispatcher` : `queue.Queue` bornée (ex. 200) et un thread démon ; `publish()` n'effectue aucun I/O et ne lève jamais. Anti-spam : même `dedup_key` ignorée pendant une fenêtre (15 min par défaut, 0 pour les critiques et les ordres). Avec les mentions sur de nombreuses catégories, les messages rapprochés d'une même catégorie non critique sont regroupés dans un seul message toutes les 2 minutes au plus. Démarrage et arrêt dans le `lifespan` de `main.py` (vidage de la file à l'arrêt avec un délai court).
- `get_notifier()` construit le `DiscordNotifier` depuis les réglages (ou `NullNotifier` si désactivé) ; `secrets.py` continue d'appeler `set_notifier(None)` après sauvegarde.

**Points d'émission** : `risk/events.py::emit()` construit une `Notification` (catégorie `alertes`, ou `ordres` pour les événements d'exécution, `dedup_key = type:engine`) et appelle `publish()` au lieu de `send()`. Les nouveaux points d'émission du catalogue ci-dessous sont tous hors `strategies/`, `risk/limits.py` et `engines/`.

### 4.2 Catalogue des notifications

| Catégorie | Mention par défaut | Événement | Sévérité | Source |
|---|---|---|---|---|
| alertes | oui | Kill switch activé / relâché | critical / warning | `api/risk.py`, `risk/monitor.py` (existant) |
| alertes | oui | Réduction de short (distance de liquidation) | critical | `risk/monitor.py` (existant) |
| alertes | oui | Arrêt du moteur satellite | critical | `risk/monitor.py` (existant) |
| alertes | oui | Écart de réconciliation | warning | `reconcile/job.py` (existant) |
| alertes | oui | Bascule de mode paper / live | critical | `api/settings.py` (existant) |
| alertes | oui | Stop atteint sur un actif détenu Revolut X | warning | `revolutx/service.py` |
| alertes | oui | Synchronisation Revolut X en erreur (2 échecs consécutifs) | warning | `revolutx/service.py` |
| ordres | oui | Ordre Revolut X envoyé, exécuté ou refusé (conseil, opportunité manuelle, AutoCryptoBot) | warning | `revolutx/execution.py` (existant), lot 7 |
| recommandations | oui | Nouvelle recommandation d'achat ou de vente (changement par rapport au calcul précédent) | info | `revolutx/service.py` après snapshot |
| opportunites | oui | Nouvelle opportunité conseillée, ou candidat qui passe tous les filtres durs | info | `revolutx/service.py` après snapshot |
| resume | oui | Résumé quotidien à 20:00 Europe/Paris : wallet (spot, €, $), PnL du jour, ordres du jour, recommandations en cours, opportunités, AutoCryptoBot | info | nouveau job `jobs/daily_summary.py` |
| resume | oui | Résumé IA des news du matin (lot 6) | info | `agents/news_digest.py` |
| resume | oui | Post-mortem hebdomadaire publié | info | `agents/postmortem.py` |
| satellite | non | Candidat en attente d'approbation (délai 24 h), rappel à H-4 | info / warning | `satellite/jobs.py` |
| satellite | non | Position satellite paper ouverte / fermée | info | `satellite/executor.py` |
| ops | non | Backend démarré, job planifié en échec répété, moteur hors ligne, budget LLM dépassé | warning | `core/scheduler.py`, `jobs/sync_engines.py`, `agents/base.py` |
| autobot | oui | Voir lot 7 | selon événement | `engines/autobot.py` |

Chaque message porte un lien vers la page concernée (`public_base_url`, défaut `http://localhost:5174`). Le résumé quotidien réutilise les calculs existants (`pnl_daily`, snapshot Revolut X), frais et slippage inclus comme partout. Aucun conseil n'est formulé dans Discord au-delà de ce que la page affiche déjà.

Les recommandations Revolut X restent informatives : Discord ne propose aucun bouton d'exécution, l'ordre ne part que depuis l'UI avec la confirmation d'ADR-021.

### 4.3 Frontend

- Onglet **Notifications** de Configuration (page admin) : interrupteur Discord, URL du webhook (masquée), id utilisateur à mentionner, seuil de sévérité, grille catégorie par catégorie avec deux cases "Envoyer" et "Mentionner", heure du résumé quotidien, bouton "Envoyer un test" avec le résultat de Discord. Chaque catégorie affiche un exemple de message.
- Chapitre du guide "Notifications Discord" : créer le webhook, choisir le salon, téléverser le logo comme avatar, récupérer son id utilisateur (mode développeur Discord) pour les mentions.

### 4.4 Tests (écrits avant le code pour le dispatcher et le formatage)

- `tests/test_notify.py` avec `httpx.MockTransport` :
  - embed conforme (couleur par sévérité, troncatures, `allowed_mentions`) ;
  - mention présente seulement pour les catégories cochées ;
  - 429 avec `retry_after` court puis succès, 429 long abandonné, 404 (webhook supprimé) sans exception ;
  - l'URL du webhook n'apparaît dans aucun log capturé ;
  - dispatcher : `publish()` ne bloque pas quand Discord met 5 s, file pleine sans exception, déduplication et regroupement dans la fenêtre, ordres jamais dédoublonnés ;
  - seuil de sévérité, interrupteur général et catégories désactivées respectés.
- `tests/test_settings*.py` : validation de l'URL (hôte non Discord refusé), secret masqué dans `GET /settings`, type `multiselect`, test de notification Discord, clés `telegram_*` absentes du registre.
- `tests/test_daily_summary.py` : contenu du résumé calculé depuis des données factices, frais inclus, heure configurable.
- Vérification finale : `grep -rni telegram backend/app frontend/src` ne renvoie plus que les mentions de source sociale.
- `tests/test_risk.py` existant : l'émission passe par le dispatcher (notifier factice synchrone en test).

### Critères de fin du lot 4

- Un test depuis Configuration fait arriver un message "Maz CryptoBot : test de notification OK" dans le salon.
- Kill switch activé puis relâché en paper (`POST /risk/killswitch`) : deux messages, rouge puis orange. Cela contribue aussi au critère "kill switch testé" de la phase 7.
- Aucun secret dans les logs, la base ou git ; `make test` vert.
- Commits : `feat(notify): message structure et dispatcher asynchrone`, `feat(notify): canal Discord par webhook`, `refactor(notify): retrait de Telegram`, `feat(settings): groupe notifications Discord et type multiselect`, `feat(notify): catalogue ordres, recommandations, opportunites, alertes`, `feat(notify): resume quotidien de 20:00`, `docs(guide): notifications Discord`.

---

## Lot 5 : exécuter les opportunités spéculatives

### Ce qui change

Aujourd'hui, seules les opportunités "conseillées" deviennent des recommandations exécutables. Les candidats "filtres OK" sont visibles mais ne peuvent pas être achetés depuis la page. Le lot ajoute des achats et des ventes manuels, répétables dans la journée et possibles pour de petits montants (décision du propriétaire), limités à ce qui est disponible.

| Statut du candidat | Aujourd'hui | Après le lot 5 |
|---|---|---|
| conseillée (score quant >= 50 et IA >= 60) | recommandation, bouton Exécuter | inchangé, bouton mis en avant dans la section |
| filtres OK, score insuffisant | affiché, pas de bouton | bouton "Acheter quand même", confirmation renforcée |
| rejetée (un filtre dur échoue ou donnée absente) | affiché, pas de bouton | toujours pas de bouton, raison du rejet affichée |
| opportunité détenue | vente via les règles de sortie | bouton "Vendre" (tout ou partie) en plus des sorties automatiques |

La décision d'acheter un candidat non conseillé est **humaine** : la règle 1 est respectée, le LLM n'a fourni qu'un score affiché.

### Backend

- `strategies/opportunities.py` (pur, tests d'abord) : nouvelle fonction `manual_opportunity_order(assessment, wallet, amount_usd, params) -> OrderIntent | Refusal`.
  - Montant choisi par l'humain, pré-rempli avec la taille de la règle (2 % du wallet).
  - Refus seulement si : filtres durs non passés, kill switch actif, montant sous le minimum de la paire Revolut X, montant au-dessus du cash disponible dans la devise de la paire.
  - Poche de 6 % dépassée ou plus de 3 opportunités détenues : **avertissement** affiché et journalisé, pas de refus.
- Le calcul Revolut X publie dans le snapshot, pour chaque candidat "filtres OK", une intention d'achat manuel (`manual_intents`) avec ses inputs complets (scores, filtres, news citées, paramètres), pour que la règle 4 (inputs stockés) soit tenue au moment du clic.
- `revolutx/execution.py` : `_find_recommendation` cherche aussi dans `manual_intents` ; `prepare()` et `execute_recommendation()` gagnent un champ `source = "recommendation" | "manual_opportunity"` et un `amount_usd` saisi. Contrôles d'ADR-021 inchangés (interrupteur, âge du calcul <= 15 min, écart de prix <= 2 %, plafonds par ordre et par jour `revolutx_max_order_usd` / `revolutx_daily_max_usd` réglables dans Configuration, cash, pas et minimum de la paire, montant confirmé recalculé côté serveur), plus :
  - **aucun** plafond dédié ni limite de nombre d'ordres par jour (décision du propriétaire) ;
  - texte de confirmation à recopier : le ticker de l'actif (évite un clic sur le mauvais candidat) ;
  - `client_order_id` déterministe dans le même `NAMESPACE`, avec la source et un compteur d'envoi dans la graine : plusieurs ordres volontaires sur le même actif dans la journée sont possibles, un double clic sur le même envoi ne l'est pas.
- Ventes : les opportunités détenues reçoivent une intention de vente avec une part libre de 1 à 100 % (mécanisme d'ADR-021) et les mêmes contrôles ; la quantité est plafonnée au solde disponible hors poche AutoCryptoBot.
- Journalisation : `revolutx_executions.source`, `orders.details_json` avec les inputs, événement risk `revolutx_manual_opportunity` (warning, donc notification Discord du lot 4).
- Migration : colonne `source` dans `revolutx_executions` (défaut `recommendation`).

### Frontend

- `components/opportunities.tsx` : bouton dans chaque candidat selon le tableau ci-dessus ; l'`ExecuteDialog` existant est réutilisé avec un champ montant (pré-rempli, bornes affichées : minimum de la paire, cash disponible, plafonds du jour restants), un bandeau rouge "Hors conseil : score de potentiel X / 100 sous le seuil de 50 / 60. Non backtesté.", les avertissements de poche et le champ de recopie du ticker.
- Les candidats conseillés passent en tête de la section, avec leur bouton Exécuter visible sans déplier.
- Dans l'onglet Recommandations (lot 3), la section Opportunités spéculatives reste en bas, avertissement permanent conservé.

### Tests et critères de fin

- Tests purs : refus pour chaque filtre dur échoué, kill switch, montant sous le minimum de la paire ou au-dessus du cash ; poche pleine = avertissement sans refus ; plusieurs achats du jour acceptés.
- Tests d'API avec faux client Revolut X (jamais d'ordre de test sur le compte réel) : confirmation du ticker manquante refusée, montant confirmé différent refusé, même envoi rejoué = même `client_order_id`, deux envois volontaires = deux identifiants, plafond du jour d'ADR-021 respecté.
- Tests frontend : bouton absent sur un candidat rejeté, présent sur "filtres OK", bandeau hors conseil affiché.
- Commits : `feat(opportunities): intention d'achat manuel pure`, `feat(revolutx): execution des opportunites hors conseil`, `feat(ui): boutons d'execution des opportunites`.

---

## Lot 6 : page News, résumé IA des news qui nous concernent

### Profil d'intérêt (pur, sans LLM)

`strategies/news_relevance.py` (ou `agents/news_relevance.py` si des lectures DB sont nécessaires, la fonction de score restant pure) : note chaque article de `news` selon :

| Critère | Poids proposé |
|---|---|
| Actif détenu sur Revolut X (wallet ou poche AutoCryptoBot) | 5 |
| Actif d'une recommandation en cours, candidat d'opportunité (tous statuts), candidat satellite approuvé | 4 |
| Univers du bot (majeures de `data/pairs.json` cotées sur Revolut X) | 3 |
| Terme de catalyseur ou de risque des opportunités (liste ci-dessous) | 2 |
| Terme de signal des recommandations (liste ci-dessous) | 2 |
| Terme ajouté dans Configuration (`news_extra_keywords`, facultatif, vide par défaut) | 2 |
| Niveau de la source (`exchange` > `aggregator` > `data` > `media` > `newsletter` > `social`, ADR-023) | multiplicateur |
| Fraîcheur (demi-vie 24 h) | multiplicateur |

Seuls les articles au-dessus du seuil entrent dans le résumé, au plus 60 par résumé.

### Mots-clés : ceux des recommandations et des opportunités (décision du propriétaire)

Un seul module `research/interest_terms.py` regroupe les termes (français et anglais, variantes courantes), dérivés de ce que les règles regardent déjà :

| Groupe | Origine dans le code | Termes |
|---|---|---|
| Actifs | recommandations du dernier snapshot, `payload.opportunities`, wallet, `data/pairs.json` | tickers et noms des devises fournis par Revolut X |
| Momentum et volume | `QUANT_WEIGHTS` `momentum`, `volume` ; filtre volume 24 h | rally, surge, breakout, all-time high, volume, inflows, outflows |
| Fondamentaux | `QUANT_WEIGHTS` `fundamentals` ; DefiLlama | TVL, revenue, fees, buyback, burn, staking yield |
| Catalyseurs | `QUANT_WEIGHTS` `catalyst` ; annonces d'exchanges | listing, delisting, Binance, Coinbase, OKX, Bybit, Kraken, launchpool, airdrop, partnership |
| Développement | `QUANT_WEIGHTS` `dev` ; GitHub | mainnet, testnet, upgrade, hard fork, release, GitHub |
| Risques | filtre unlock ; risques demandés par `opportunity_study.py` | unlock, vesting, dilution, liquidity, regulation, SEC, MiCA, hack, exploit, lawsuit, delist |
| Signaux des recommandations | `spot_advisor.py`, ADR-020 et ADR-022 | trend, EMA, support, resistance, funding rate, liquidations, Fear & Greed, sentiment, ETF, Bitcoin dominance |
| Capitalisation | filtre de capitalisation d'ADR-023 | market cap, top 100, CoinGecko rank |

Un test vérifie que chaque clé de `QUANT_WEIGHTS` et chaque nom de filtre d'opportunité a au moins un groupe de termes : si une règle gagne un critère, le profil d'intérêt doit suivre.

### Agent `agents/news_digest.py`

- Planification : toutes les 6 h et un résumé du matin à 07:00 Europe/Paris. Bouton "Régénérer" limité à un appel par heure.
- Entrées : articles retenus (titre, résumé court, source, niveau, lien, date), derniers `asset_sentiment`, Fear & Greed, liste des actifs détenus avec leur variation 24 h.
- Sortie JSON validée par Pydantic :
  - `headline` : 3 à 5 phrases sur ce qui compte aujourd'hui ;
  - `themes[]` : titre, résumé, actifs concernés, faits cités (chaque fait avec l'id de l'article source ; un fait sans article est rejeté à la validation) ;
  - `by_asset{}` : pour chaque actif détenu ou suivi, résumé, tonalité (positive / neutre / négative), faits ;
  - `calendar[]` : événements datés à venir (unlocks, votes, lancements) repris des sources `data` et `exchange` ;
  - `watch[]` : points à surveiller, formulés comme des questions, jamais comme des ordres.
- Consigne système : ne jamais recommander d'acheter ou de vendre ; ne rien affirmer qui ne soit pas dans un article fourni ; les sources `social` ne comptent que comme sentiment (ADR-023).
- Journal `llm_calls`, budget `llm_daily_budget_usd` ; sans clé ou budget épuisé, la page affiche les articles classés par pertinence sans résumé.
- Stockage : table `news_digests` (ts, modèle, ids des articles, JSON de sortie, id de `llm_calls`), conservation 90 jours.
- Effet sur les règles : **aucun**. Les scores par actif qui alimentent le conseiller restent ceux d'ADR-022.

### API et page

- `GET /news/digest/latest`, `GET /news/digests?limit=`, `POST /news/digest/refresh`, `GET /news?asset=&tier=&relevant=&q=&limit=`.
- Page `/news` (`pages/news.tsx`) en onglets :
  - **Résumé** : titre, thèmes avec faits et liens, heure du résumé et modèle utilisé ;
  - **Mes actifs** : une carte par actif détenu ou suivi, tonalité, faits, derniers articles ;
  - **Calendrier** : événements datés à venir ;
  - **Tous les articles** : liste filtrable (actif, source, niveau, pertinent seulement), lien vers l'original ;
  - **Historique** : résumés précédents.
- Mention permanente en tête : "Résumé généré par IA à partir des sources citées. Information, pas un conseil. N'influence aucune règle."
- Discord (lot 4) : le résumé du matin est envoyé dans la catégorie `resume`, avec mention (headline, 3 thèmes, lien vers la page). Le résumé quotidien de 20:00 reprend les 3 thèmes du jour.
- Configuration, onglet Sources : `news_extra_keywords` (facultatif), heure du résumé du matin (07:00 par défaut). La liste des termes dérivés est affichée en lecture seule.

### Tests et critères de fin

- Tests purs du score de pertinence (actif détenu devant un article générique, terme de catalyseur détecté, source `social` sous une source `exchange`, décroissance avec l'âge) et test de couverture des termes par rapport à `QUANT_WEIGHTS` et aux filtres.
- Tests de l'agent avec un faux LLM : sortie invalide rejetée, fait sans article source retiré, `llm_calls` écrit, mode sans clé.
- Tests de la page : onglets, lien des faits vers les articles, état sans résumé.
- Commits : `feat(news): score de pertinence pur`, `feat(agents): resume IA des news`, `feat(api): routes news`, `feat(ui): page News`.

---

## Lot 7 : AutoCryptoBot

### Avertissement honnête, à afficher tel quel sur la page

Aucune stratégie de la plateforme n'a démontré d'espérance positive (voir "Verdicts existants"). Combiner des signaux qui n'ont pas d'avantage séparément n'en crée pas un par construction. Le résultat attendu d'AutoCryptoBot est proche du marché, moins les frais. C'est une expérience plafonnée avec de l'argent que l'on accepte de perdre, pas une source de revenu.

Le profil "courageux" demandé par le propriétaire accepte des pertes plus profondes et multiplie les ordres. Plus d'ordres ne crée pas d'avantage, mais augmente les coûts : un aller-retour au marché sur tout le budget coûte environ 0,36 € (0,09 % à l'achat et à la vente) plus le spread, et dix par jour environ 3,60 €, soit 1,8 % du budget par jour. Le bot privilégie donc les ordres limite à 0 % de frais, et la page affiche les frais cumulés à côté du PnL.

### Principe

Le propriétaire confie un budget B <= 200 € (plafond codé en dur `AUTOBOT_MAX_BUDGET_EUR = 200`, non modifiable depuis l'UI). Le bot gère une **poche** isolée comptablement dans le compte Revolut X : il n'achète qu'avec son cash, ne vend que ce qu'il a acheté, et le propriétaire garde la main (pause, arrêt, tout vendre).

La décision reste une **fonction pure** `strategies/autobot.py::decide(state, pocket, params) -> list[Signal]` (règle 6). L'IA et les news entrent comme des **données déjà stockées**, jamais comme un appel dans la boucle (règle 1).

### Rôle de l'IA : encourager et orienter

Décision du propriétaire : l'IA ne freine pas le bot, elle l'encourage et l'oriente. Traduction compatible avec la règle 1 ("les LLM sourcent, scorent, proposent ; les règles décident") :

- **Nouvel agent `agents/autobot_outlook.py`** (toutes les 4 h et après chaque résumé de news) : pour chaque actif de l'univers du bot et chaque candidat d'opportunité, une **conviction** de 0 à 100, un horizon (jours, semaines), une thèse courte et les faits cités (articles de `news`, données de `research/`). Sortie JSON validée, journalisée dans `llm_calls`, stockée dans `autobot_ai_views`. Consigne : proposer où aller, jamais un montant ni un ordre.
- **Orientation** : la règle classe les actifs par un score combiné, part quantitative (tendance, momentum, volume, fondamentaux) et part IA (conviction, sentiment `asset_sentiment` en mode `both`, potentiel des opportunités). Part IA : 40 % du score combiné par défaut, versionnée dans `strategy_params`. Le classement choisit les actifs retenus et répartit le budget entre majeures et sous-poche spéculative (de 20 % à 40 % de B selon la conviction moyenne des candidats).
- **Encouragement** : une conviction élevée augmente le poids cible d'un actif (jusqu'à x1,5), avance une entrée (seuil de tendance abaissé) et retarde une prise de profit partielle. Toujours dans les plafonds de la poche (50 % de B par actif, 40 % pour la sous-poche).
- **Pas de frein IA** : aucun veto d'achat venant d'un score IA ou d'un sentiment. Un score faible ou négatif **réoriente** simplement le budget vers les actifs mieux classés ; il ne bloque ni le bot ni un achat. Les freins restants sont quantitatifs (stops, coupe-circuits) et techniques.
- **Limite gardée pour la règle 1** : une entrée exige au moins un signal quantitatif favorable (tendance journalière ou horaire haussière, ou part quantitative >= 35 pour une opportunité). L'IA peut pousser fort un actif qui a un signal, elle ne peut pas acheter seule un actif qui n'en a aucun. Sans cette limite, c'est le LLM qui déciderait, ce que `CLAUDE.md` interdit.
- **Données périmées** : une vue IA de plus de 24 h est neutre (conviction 50), jamais bloquante.
- **Mesurer l'apport de l'IA** : aucun historique ne permet de backtester ces scores (ils sont neutres dans le backtest). À chaque cycle, le moteur calcule aussi la décision **sans IA** (mêmes règles, scores IA neutres) et tient un livre contrefactuel. L'onglet Performance montre "avec IA" contre "sans IA" : c'est la seule mesure honnête de ce que l'IA apporte ou coûte.

### Ce que le bot utilise, et comment

| Brique de la plateforme | Usage dans le bot | Pourquoi ce poids |
|---|---|---|
| Conseiller spot (`spot_advisor.py`) : EMA 20/50, Donchian 55/20, régime EMA 100 | Cœur : poids cibles sur les majeures cotées sur Revolut X | Seule politique backtestée sur 2 ans ; défensive |
| Ciblage de volatilité (ADR-020) | Variante testée au walk-forward du bot, activée si elle y fait mieux | Rejeté de justesse, meilleur drawdown |
| Signaux en horaire (EMA, Donchian, régime sur bougies 1 h Revolut X) | Couche de rotation courte du profil courageux : entrées et sorties intrajournalières dans le sens de la tendance journalière | Tendance horaire rejetée seule sur Bybit (ADR-012) : utilisée seulement dans le sens de la tendance journalière, verdict du walk-forward affiché |
| Stops (-40 % dur, -25 % si score négatif), plafonds de concentration, bande de rebalancement | Valeurs de départ, élargies pour le profil courageux (voir paramètres), ajustées au walk-forward | Garde-fous existants |
| Sentiment news par actif (`asset_sentiment`, ADR-022) | Mode `both` : augmente ou diminue le rang et le poids, sans veto | Orientation par l'IA (décision du propriétaire) ; apport mesuré par contrefactuel |
| Conviction IA (`agents/autobot_outlook.py`, nouveau) | 40 % du score combiné, encouragement des entrées et des poids | Voir "Rôle de l'IA" |
| Crypto Fear & Greed | Contexte affiché et transmis à l'agent de conviction ; pas de veto | Veto rejeté au backtest (ADR-020) |
| Funding Bybit du core | Veto d'achat si funding annualisé 7 j > 30 % (longs surchargés) | Déjà dans le conseiller |
| Opportunités spéculatives (ADR-023) | Sous-poche de 20 % à 40 % de B, 4 positions au plus : candidats "filtres OK" classés par score combiné (potentiel IA et conviction compris), part quantitative d'au moins 35 exigée | Non backtesté ; le LLM oriente et encourage, ne fait pas entrer un actif sans signal quantitatif (règle 1) |
| Pipeline satellite | Uniquement les candidats approuvés par un humain et cotés sur Revolut X | L'approbation humaine reste la porte |
| Kill switch global et moniteur risk | Coupe tout achat du bot | Règle du projet |
| Résumé IA des news (lot 6) | Texte non lu par la règle ; il alimente l'agent de conviction et s'affiche à côté de chaque décision | Seuls des scores structurés entrent dans la règle |
| Agent d'explication | Narration de chaque décision après coup | Explique, ne décide pas |
| Agent post-mortem | Revue hebdomadaire du bot, hypothèses de paramètres jamais appliquées seules | Règle du projet |
| Freqtrade (stratégies horaires) | Non utilisé : rejeté hors échantillon (ADR-012), résultats affichés dans l'onglet Méthode | Pas d'avantage mesuré |
| Hummingbot, funding arb | Non utilisables : pas de perpétuels sur Revolut X, Bybit inaccessible depuis la France (ADR-017) | Hors périmètre |

### Paramètres du profil "courageux" (versionnés dans `strategy_params`, engine `autobot`)

- Univers : paires Revolut X en EUR d'abord (le budget est en euros), USD sinon ; majeures de `data/pairs.json` plus la sous-poche spéculative.
- Poche : **tout le budget est utilisable** (pas de réserve de cash imposée), 10 positions au plus, 50 % de B par actif, 40 % de B pour la sous-poche spéculative.
- Cadence : allocation de fond recalculée après chaque clôture journalière ; couche de rotation évaluée **toutes les heures** (bougies 1 h Revolut X, déjà accessibles par `client.candles(interval=60)`) ; stops et prises de profit vérifiés toutes les 5 minutes.
- Rotation : prises de profit partielles (par exemple un tiers à +8 %, un tiers à +15 %) et ré-entrée si la tendance tient ; les seuils exacts sortent du walk-forward.
- Petits ordres : minimum = minimum de la paire Revolut X (règles de paire déjà lues par `execution.py`), sans plancher maison ; bande de rebalancement 2 % de B.
- Ordres : limite post-only au meilleur prix (0 % de frais) par défaut, repassé au marché (0,09 %) après 2 échecs ; stops toujours au marché.
- Nombre d'ordres : pas de limite de stratégie. Seul un garde-fou anti-emballement existe (voir coupe-circuits).
- Frais et demi-spread inclus dans chaque décision et dans le PnL (règle 7).

### Coupe-circuits (codés dans `risk/`, testés d'abord)

Larges pour les pertes, stricts pour les anomalies techniques.

| Condition | Action |
|---|---|
| Equity de la poche <= 50 % de B (perte de 50 %) | Pause des achats, stops et ventes maintenus, notification critique avec mention ; reprise par le propriétaire |
| Perte du jour > 25 % de B | Plus d'achat jusqu'au lendemain (probable anomalie de marché ou de données) |
| Liquidation automatique de toute la poche | **Aucune** : bouton "Tout vendre et arrêter" réservé au propriétaire |
| Kill switch global actif | Plus d'achat |
| Plus de 80 ordres dans la journée, ou plus de 3 ordres sur le même actif en 10 minutes | Pause et alerte : protection contre un bug de boucle, pas une limite de stratégie |
| Écart de réconciliation entre le livre de la poche et les ordres Revolut X (par `client_order_id`) | Pause et alerte |
| Données périmées (bougie 1 h de plus de 2 h, bougie journalière de plus de 36 h, calcul Revolut X en erreur, prix à plus de 2 % du calcul) | Aucune action ce cycle |
| Cash de la poche introuvable sur le compte (dépensé à la main) | Pause et alerte |
| 3 ordres refusés d'affilée | Pause et alerte |

Toute modification de ces seuils passe par une entrée dans `docs/decisions.md`, comme `risk/limits.py`.

### Isolement comptable dans le compte réel

- Tables : `autobot_runs` (budget, dates, mode, statut, version des paramètres), `autobot_ledger` (cash et quantités par actif, mis à jour à chaque exécution confirmée), `autobot_decisions` (signaux, inputs complets, résultat : envoyé, bloqué, raison), ordres dans `orders` avec le moteur `autobot`.
- `client_order_id` préfixé par le run (graine `autobot/<run_id>/<decision_id>/<asset>/<sens>`) : le livre se reconstruit depuis l'historique Revolut X et la réconciliation tourne toutes les 5 minutes.
- Le conseiller Revolut X exclut les quantités de la poche de ses recommandations (sinon il proposerait de vendre les positions du bot) et les affiche à part dans le wallet (dialog du lot 2).
- Le bot ne vend jamais plus que la quantité de son livre, même si le compte en détient davantage.
- Profit : reste dans la poche. L'equity peut dépasser B, mais le montant engagé total ne dépasse jamais B plus le profit réalisé ; aucun ajout de fonds sans nouveau run.

### Étapes et portes

| Étape | Contenu | Porte pour passer à la suite |
|---|---|---|
| 7.1 Politique pure | `strategies/autobot.py`, tests d'abord : idempotence, plafonds, vetos, stops, sous-poche | `make test` vert |
| 7.2 Backtest walk-forward | `make backtest-autobot` : variante journalière sur 2 ans de spot Bybit (20 majeures, données existantes) et variante avec rotation horaire (données 1 h du labo Freqtrade, complétées par `make ft-download`) ; capital 200 €, frais 0,09 % + slippage 0,05 %, ordres limite simulés sans frais seulement s'ils auraient été touchés ; signaux sans historique (news, IA) neutres ; critère déclaré **avant** les runs : Sharpe > 0, rendement total >= BTC hold sur la période et dans chaque moitié | Verdict écrit dans ADR-028 et affiché sur la page. **Non bloquant** (décision du propriétaire) : aucun contrôle du verdict dans le code |
| 7.3 Mode ombre | Moteur `engines/autobot.py` qui calcule et journalise les décisions sur les prix réels Revolut X, avec un livre virtuel de B, **sans aucun ordre**. Page complète. Notifications Discord marquées "OMBRE" | Au moins 7 jours d'ombre (environ 170 cycles horaires), zéro erreur non gérée, zéro écart de livre. C'est une vérification technique, pas de performance |
| 7.4 Mode réel | Activation par le propriétaire uniquement (voir ci-dessous), après son dépôt du budget sur Revolut X | ADR-028 signé, cash déposé et disponible |
| 7.5 Suivi | Rapport hebdomadaire (post-mortem), comparaison ombre / réel, résumé Discord quotidien | Revue à 30 et 90 jours : continuer, ajuster ou arrêter |

### Activation du mode réel (ADR-028)

Toutes les conditions sont exigées, sinon le bouton explique ce qui manque :

1. ADR-028 signé par le propriétaire dans `docs/decisions.md`, règle 2 de `CLAUDE.md` mise à jour par lui, et fichier `.autobot-live-confirmed` créé par lui à la racine (même principe que `.live-confirmed`, ignoré par git, jamais créé par l'assistant). Le code ne vérifie que ce fichier ; l'ADR et `CLAUDE.md` en sont la trace écrite ;
2. interrupteur `autobot_live_enabled` dans Configuration (désactivé par défaut), distinct de `revolutx_execution_enabled` ;
3. au moins 7 jours d'ombre terminés sans erreur non gérée ni écart de livre (le verdict du backtest n'est pas une condition) ;
4. budget saisi <= 200 € et <= cash disponible au moment de l'activation (le propriétaire dépose le budget quand tout est prêt ; le cash actuel sert de réserve au conseiller et n'est pas pris) ;
5. phrase à recopier : "J'ACCEPTE DE PERDRE <montant> EUR" ;
6. la clé Revolut X a le droit de trader, sans retrait (Revolut X n'en expose pas).

Le bot ne s'active jamais seul, ni après un redémarrage du backend sans que le run ait été actif avant ; un run en pause reste en pause au redémarrage.

### Page `/autobot` (onglets)

- Au-dessus des onglets, toujours visibles : état (arrêté, ombre, réel, en pause) avec sa raison, budget, equity de la poche, PnL net depuis le début (frais inclus), distance aux coupe-circuits, boutons Pause, Reprendre, Tout vendre et arrêter (confirmation).
- **Pilotage** : prochaine décision prévue, dernier cycle, cash de la poche, positions en cours avec stop et poids cible.
- **Décisions** : journal de chaque cycle, signal par signal, inputs affichés, raison des blocages, narration de l'agent d'explication, news du lot 6 liées aux actifs concernés.
- **Performance** : courbe d'equity de la poche contre BTC hold, panier et contrefactuel "sans IA" sur la même période, frais payés, ventes gagnantes et perdantes, comparaison ombre / réel.
- **IA** : convictions en cours par actif avec thèse et faits cités, part IA de chaque décision, apport cumulé de l'IA (avec IA moins sans IA).
- **Méthode** : tableau "Ce que le bot utilise", verdict du backtest, paramètres versionnés, avertissement honnête.
- **Réglages** : budget et activation (étape 7.4), paramètres en lecture seule ; toute modification crée une nouvelle version, relance le walk-forward et affiche son verdict, sans bloquer.

### Notifications (lot 4)

Catégorie `autobot`, mention par défaut : chaque ordre envoyé ou refusé (regroupés toutes les 2 minutes au plus, le profil courageux pouvant en produire beaucoup), stop ou prise de profit déclenchés, pause et arrêt (critique), réconciliation en écart. Section AutoCryptoBot dans le résumé quotidien de 20:00 (equity, PnL et frais du jour, nombre d'ordres, positions). En ombre, préfixe "OMBRE".

### Tests et critères de fin

- Tests purs d'abord (`strategies/autobot.py`, coupe-circuits dans `risk/`) : chaque coupe-circuit déclenche l'action attendue ; garde-fou anti-emballement déclenché par une boucle simulée ; jamais de vente au-delà du livre ; jamais d'achat au-delà du cash de la poche ; plafond de 200 € impossible à contourner (API, paramètres, env) ; aucune dépendance au verdict du backtest dans l'activation.
- Tests du moteur avec un faux client Revolut X : ordre refusé, remplissage partiel, ordre limite non exécuté puis passage au marché, redémarrage en plein cycle (idempotence par `client_order_id`), réconciliation.
- Aucun ordre de test sur le compte réel, jamais.
- Tests de l'orientation IA : une conviction haute augmente le poids dans les plafonds ; une conviction basse réoriente sans bloquer ; aucune entrée sans signal quantitatif ; vue IA périmée neutre ; livre contrefactuel "sans IA" identique au livre réel quand les scores IA sont neutres.
- Commits : `feat(agents): conviction IA pour autobot`, `feat(autobot): politique pure`, `feat(risk): coupe-circuits autobot`, `feat(backtest): walk-forward autobot`, `feat(engines): moteur autobot en mode ombre`, `feat(ui): page AutoCryptoBot`, `feat(autobot): activation du mode reel`, `feat(notify): notifications autobot`.

---

## Questions ouvertes

Aucune : toutes les réponses du 2026-09-14 sont reportées dans "Décisions du propriétaire". Plan validé le 2026-09-14.

## Suivi

Le plan est découpé en `tasks/08-discord-ux-marque.md` (lots 0 à 6) et `tasks/09-autocryptobot.md` (lot 7, une section par étape avec sa porte). Chaque lot terminé est reporté dans `tasks/STATUS.md` sous "Hors phases".


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
