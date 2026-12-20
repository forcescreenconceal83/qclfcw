// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
// Explication de chaque page (dialogue "a quoi sert cette page").

export interface PageInfo {
  id: string;
  title: string;
  summary: string;
  body: string;
}

export const PAGES: Record<string, PageInfo> = {
  dashboard: {
    id: "dashboard",
    title: "Dashboard",
    summary:
      "Vue d'ensemble du Fake Engine (portefeuille paper) : equity, PnL, exposition, etat des moteurs et du kill switch.",
    body: `## Ce que montre cette page

- **Tuiles** : equity totale (cash + positions au marche), PnL total et par periode (jour, semaine, mois), exposition, distance de liquidation minimale du core, PnL qu'aurait donne un simple BTC hold.
- **Graphe** : equity cumulee par moteur contre la reference BTC hold, un point par jour (table pnl_daily, calculee toutes les heures).
- **Table des moteurs** : statut (running, stopped, offline), mode, capital initial, realise, latent, frais, funding, exposition, positions ouvertes. Les boutons Start / Stop arretent ou relancent un moteur (un moteur arrete ne prend plus de decision mais ses positions restent visibles).

## Ce qu'il faut regarder

1. Le bandeau rouge **kill switch** en haut : s'il est actif, plus aucune entree n'est possible tant qu'un humain ne le leve pas (page Journal).
2. La **distance de liquidation minimale** : sous 25 % la strategie sort, sous 20 % le risk reduit le short.
3. La coherence paper vs backtest : le core doit se comporter comme le rapport de phase 1 (peu d'entrees en regime de funding bas).

## Ce que la page ne fait pas

Aucune action de trading manuelle. Les decisions viennent des regles ; l'humain n'intervient que sur le kill switch, l'approbation satellite et la configuration.`,
  },
  positions: {
    id: "positions",
    title: "Positions",
    summary:
      "Toutes les positions ouvertes et fermees, tous moteurs, avec le detail de pourquoi elles ont ete ouvertes et fermees.",
    body: `## Liste

Filtrable par moteur (core_paper, satellite, hummingbot, freqtrade) ; onglets Toutes, Ouvertes, Fermées. Chaque ligne : paire, quantite, prix d'entree et de sortie, funding encaisse, frais, PnL net (couleur), raison de sortie.

## Detail d'une position

- **Pourquoi ouverte** : la narration en francais generee par l'agent d'explication a partir des inputs stockes, ou a defaut le rendu brut des inputs (regle, metriques, parametres au moment de la decision).
- **Pourquoi fermee** : raison mecanique (funding bas, distance de liquidation, stop, trailing, sortie temporelle, filtre rouge, reduction risk) et narration de sortie.
- **Attendu vs realise** : le funding annualise net attendu a l'entree compare au rendement annualise effectivement realise sur la duree de detention.
- **Ordres** : chaque leg avec prix de reference, prix de fill (slippage inclus) et frais.
- **Timeline** : ouverture, ordres, reductions, fermeture.

## Regle du projet

Sans inputs, pas de position : toute position en base porte les donnees qui ont conduit a la decision.`,
  },
  candidates: {
    id: "candidates",
    title: "Candidats (satellite)",
    summary:
      "Pipeline des nouveaux tokens : sourcing, six filtres durs, score LLM, approbation humaine, position.",
    body: `## Le pipeline

1. **Sources** (toutes les 6 h) : DexScreener (profils et boosts recents), CoinGecko recently added (cle optionnelle), annonces de listing Binance / OKX / Bybit, CryptoPanic (cle optionnelle). Une fiche par token, dedoublonnee par chaine et contrat.
2. **Filtres durs** (toutes les heures, code, pas de LLM) : liquidite >= 500 k USD, contrat verifie sans mint illimite, top 10 holders <= 50 %, age >= 72 h, volume 24 h >= 20 % de la liquidite, listing ou annonce CEX tier 1-2 dans les 30 jours. Un seul echec = rejet. Donnee absente = rejet.
3. **Score LLM** 0-100 sur les survivants uniquement, justification stockee.
4. **Attente d'approbation** si score >= 70 : un humain approuve ou rejette sous 24 h.
5. **Position** au tick d'execution suivant (5 min) : 2 % du capital total, ordre limite, 5 tokens maximum.

## Lire la page

- Les compteurs en haut suivent chaque etape ; cliquer une tuile ouvre l'onglet de ce statut.
- Onglets : Tous, A approuver, En position, Rejetes.
- Les six pastilles par ligne : vert = filtre passe, rouge = echec (survol pour la valeur mesuree et le seuil), gris = pas encore evalue.
- Le panneau de detail montre les valeurs, la justification LLM par axe, les risques cites et les liens.

## Ce qu'il faut savoir

La grande majorite des tokens sources sont rejetes : c'est le comportement attendu. L'approbation est la seule action humaine, et elle n'achete rien en direct : elle autorise la regle mecanique a entrer.`,
  },
  journal: {
    id: "journal",
    title: "Journal",
    summary:
      "Evenements risk, kill switch, ordres executes et appels aux agents LLM avec leur cout.",
    body: `## Kill switch

Etat courant, raison, qui l'a active. Le bouton l'active a la main (avec une raison) ou le leve. Actif, il bloque toute nouvelle entree sur tous les moteurs ; les sorties continuent.

## Evenements risk

Chaque decision du monitor (toutes les minutes) et de la reconciliation (toutes les 5 minutes) : drawdown journalier, distance de liquidation, drawdown satellite, ecart de reconciliation, changement de regles d'un exchange detecte par la veille, approbations. Severite info / warning / critical ; warning et critical sont envoyes sur Discord si configure.

## Ordres

Tous les ordres paper ou reels : moteur, paire, sens, quantite, prix de reference, prix de fill, frais, position liee.

## Appels agents

Chaque appel a un modele de langage : agent, modele, tokens, cout estime, succes ou erreur. Le total permet de suivre le budget quotidien (plafond configurable).`,
  },
  backtests: {
    id: "backtests",
    title: "Backtests",
    summary:
      "Rapports du backtest funding arb (core) et des walk-forward Freqtrade (labo), avec leurs verdicts.",
    body: `## Core : funding arbitrage

Backtest evenementiel sur 2 ans de funding et de bougies Bybit : rendement net annualise, Sharpe, max drawdown, rotations, funding encaisse contre frais, comparaison BTC hold, grille de sensibilite sur les seuils d'entree et de sortie. Le rapport HTML complet s'ouvre dans un nouvel onglet.

## Labo : Freqtrade

Walk-forward par strategie : hyperopt sur 12 mois, test sur les 3 mois suivants, glissant. Les metriques **OOS** (hors echantillon) sont les seules qui comptent. Verdict "candidate" si Sharpe moyen > 1 et si la strategie bat le panier en hold, sinon "rejected".

## Comment relancer

- \`make backtest\` pour le core (apres \`make backfill\`).
- \`make ft-walkforward STRATEGY=TrendEmaCross\` pour le labo.

Aucune promotion automatique : un verdict positif ouvre une discussion, pas un passage en reel.`,
  },
  postmortems: {
    id: "postmortems",
    title: "Post-mortem",
    summary:
      "Rapport hebdomadaire genere par un agent : faits de la semaine et hypotheses d'amelioration, jamais appliquees automatiquement.",
    body: `## Contenu

Chaque lundi (ou a la demande avec le bouton), l'agent lit les positions, les evenements risk et le PnL journalier de la semaine ecoulee. Il produit un rapport markdown (resume, ce qui a marche, ce qui n'a pas marche, evenements risk) et une liste d'**hypotheses** : parametre vise, valeur actuelle, valeur proposee, justification, backtest requis.

## Regle

Une hypothese n'est jamais appliquee par la plateforme. Le chemin est : hypothese, backtest (page Backtests), decision ecrite dans docs/decisions.md, nouvelle version des parametres.

## Sans cle LLM

Le rapport est factuel (chiffres de la semaine) et sans hypothese.`,
  },
  revolutx: {
    id: "revolutx",
    title: "Revolut X",
    summary:
      "Votre compte Revolut X réel en lecture seule : gains et pertes, historique des ordres et recommandations simples d'achat ou de vente calculées par les règles de la plateforme.",
    body: `## Ce que montre cette page

Page d'accueil, organisée en onglets (Synthèse, Recommandations, Avoirs, Marché, Ordres, Méthode). Le wallet lui-même (avoirs spot, cash en € et en $) s'ouvre depuis l'icône portefeuille en haut à droite, sur toutes les pages.

- **Statistiques** (Synthèse) : valeur du wallet, PnL total (réalisé + latent), PnL réalisé (et sur 30 jours), PnL latent sur prix de revient moyen, ventes gagnantes contre perdantes, meilleur et pire trade, frais payés. Frais réels lus sur chaque ordre.
- **Recommandations** : des phrases simples, "Vendre 120 $ de SOL", "Acheter 250 $ de BTC", avec la règle qui les déclenche, le coût estimé (frais + demi-spread) et le détail du pourquoi.
- **Avoirs** : chaque actif avec quantité, valeur, poids, prix de revient, PnL latent, signaux et avis.
- **Marché** : actifs détenus et plus gros volumes de Revolut X, classés par score.
- **Ordres** : tous les ordres exécutés importés depuis l'API, avec le PnL réalisé de chaque vente.
- **Méthode** : avertissements, moteurs et stratégies utilisés, sources de recherche.

## Comment les recommandations sont calculées

Sans LLM, par des règles pures (fichier \`strategies/spot_advisor.py\`) sur les bougies journalières de Revolut X :

1. **Trois signaux de tendance** repris des stratégies du labo : croisement EMA 20/50 (TrendEmaCross), canal de Donchian 55/20 (TrendDonchian), prix au-dessus de l'EMA 100 (filtre de régime). Score = moyenne, ajusté par le sentiment de l'agent de veille.
2. **Poids cible** : score au moins +0,9 = 35 % du wallet, au moins +0,3 = 17,5 %, entre -0,3 et +0,3 = conserver, sous -0,3 = plafond défensif de 8,75 %, sous -0,6 = sortie totale.
3. **Garde-fous** : stop dur à -40 % du prix de revient, stop à -25 % si le score est négatif, plafond de 35 % par actif pour les 20 majeures backtestées et de 10 % pour les autres, pas d'achat si le volume 24 h Revolut X est sous 100 000 $, 10 % de cash conservé, pas d'achat si le kill switch est actif, si le funding Bybit dépasse 30 % annualisé (longs surchargés) ou si le sentiment est très négatif.
4. **Satellite** : un candidat approuvé par un humain et coté sur Revolut X peut recevoir 2 % du wallet.

5. **News et LLM** : 7 flux RSS (CoinDesk, Cointelegraph, Decrypt, The Block...) collectés chaque heure ; toutes les 6 h un LLM note le sentiment des news de 48 h par actif (journalisé, budget quotidien). Faute d'historique pour le backtester, ce score ne peut que **rendre un conseil plus prudent** (moins d'achat, blocage sous -0,4), jamais l'augmenter. Le bouton **Expliquer** demande au LLM une analyse du conseil (résumé, risques, news citées, cohérence) qui ne change ni le montant ni la règle.

6. **Opportunités spéculatives** : cryptos peu connues cotées sur Revolut X (hors 20 majeures et hors 50 premières capitalisations), passées au crible de filtres durs (volume, capitalisation entre 50 M et 5 Md $, 100 jours d'historique, tendance haussière, pas d'unlock important sous 30 jours, pas de news très négatives), puis notées sur 100 : étude de marché (momentum, volume, DefiLlama, listings récents, GitHub) et étude IA des news hiérarchisées par fiabilité, avec catalyseurs cités et vérifiés. 3 au plus, 2 % chacune, 6 % au total. Non backtesté : section séparée avec avertissement.

Les règles sont idempotentes : une fois les conseils appliqués, le calcul suivant ne propose plus rien tant que le marché ne change pas.

## À savoir

- **Opportunités hors conseil** (ADR-026) : un candidat qui passe tous les filtres durs peut être acheté à la main ("Acheter quand même"), montant libre borné par le cash, le minimum de la paire et les plafonds de Configuration ; une opportunité détenue peut être vendue. Il faut recopier le ticker pour confirmer. Un candidat rejeté par un filtre n'est jamais achetable.
- Rien n'est envoyé automatiquement. Le bouton **Exécuter** d'une recommandation prévisualise l'ordre réel (paire, taille, montant, frais), vérifie soldes, prix, plafonds et kill switch, puis attend votre confirmation. Il faut d'abord activer l'interrupteur Revolut X de la carte Modes live dans Configuration. Revolut X est un compte réel : il ne dépend pas de la bascule paper / live de la plateforme.
- **Profit de trading** : courbe jour par jour et cumulée des seuls ordres Revolut X. Les transferts d'argent, le staking et les opérations de l'app Revolut n'y entrent pas. La tuile "argent réel | valeur spot | profit" décompose l'écart en trading, staking et autres.
- Le bandeau de backtest dit honnêtement ce que valent ces règles sur 2 ans : elles ont limité les pertes face aux altcoins mais n'ont pas d'espérance positive démontrée.
- Les avoirs arrivés hors de l'historique d'ordres (dépôt, transfert depuis l'app Revolut) n'ont pas de prix de revient : pas de stop sur ces quantités.
- Calcul automatique toutes les 30 minutes, ou bouton Actualiser.`,
  },
  autobot: {
    id: "autobot",
    title: "AutoCryptoBot",
    summary:
      "Bot plafonné à 200 € qui achète et vend seul sur Revolut X à partir des règles, des opportunités, des news et d'une conviction IA. Mode ombre : aucun ordre réel.",
    body: `## Principe (ADR-028)

Vous confiez un budget de 200 € au plus (plafond codé en dur). Le bot gère une poche isolée : il n'achète qu'avec son cash et ne vend que ce qu'il a acheté. Pour l'instant il tourne en **mode ombre** : décisions réelles sur les prix Revolut X, livre virtuel, aucun ordre envoyé.

## Comment il décide

- **Score quantitatif** : tendance journalière (EMA 20/50, Donchian 55/20, régime EMA 100) et tendance horaire ; pour une opportunité spéculative, la part quantitative de son score de potentiel.
- **IA qui oriente et encourage** : une conviction de 0 à 100 par actif (agent IA toutes les 4 h) et le sentiment des news pèsent 40 % du score combiné, augmentent le poids d'un actif jusqu'à x1,5, font varier la part spéculative de 20 à 40 % du budget et retardent les prises de profit. Aucun veto IA : une conviction basse réoriente le budget.
- **Règle 1** : aucune entrée sans signal quantitatif favorable ; l'IA ne fixe jamais un ordre ni un montant.
- **Profil courageux** : tout le budget utilisable, 10 positions, 50 % par actif au plus, petits ordres limite à 0 % de frais, prises de profit partielles à +8 % et +15 %, stop dur à -40 %.

## Coupe-circuits

Pause des achats si l'equity tombe à 50 % du budget (reprise par vous), plus d'achat du jour au-delà de 25 % de perte dans la journée, aucune liquidation automatique. Garde-fous techniques : kill switch, plus de 80 ordres par jour ou 3 sur un actif en 10 minutes, données périmées.

## Lire la page

- **Pilotage** : positions et ordres simulés.
- **Décisions** : chaque cycle, ses scores (quantitatif, IA, combiné), ses cibles et ses ordres, avec la version sans IA.
- **Performance** : equity avec IA contre sans IA. L'écart est l'apport (ou le coût) réel de l'IA.
- **IA** : convictions en cours et leurs faits.
- **Méthode** : ce que le bot utilise et le verdict du backtest (aucun avantage mesuré à ce jour).
- **Réglages** : paramètres et conditions du passage en réel.

## Passage en réel

Configuration (icône engrenage) > carte Modes live > interrupteur **AutoCryptoBot** : saisir le budget (200 EUR au plus, et au plus le cash disponible sur le compte), puis confirmer. Le bot envoie alors de vrais ordres : limite post-only (0 % de frais) pour les entrées, rééquilibrages et prises de profit, marché pour les stops et sorties. Le livre ne compte que ce que Revolut X a réellement exécuté ; un ordre limite non exécuté est annulé après 55 minutes. Le conseiller Revolut X ignore la poche du bot. Couper l'interrupteur annule les ordres ouverts et laisse les positions sur le compte ; "Tout vendre et arrêter" vend tout au marché (ADR-030).`,
  },
  news: {
    id: "news",
    title: "News",
    summary:
      "Résumé IA des news crypto qui concernent le portefeuille : thèmes, actifs détenus et suivis, calendrier, articles classés par pertinence.",
    body: `## Ce que montre cette page

- **Résumé** : ce qui compte aujourd'hui, en quelques phrases, puis des thèmes avec leurs faits. Chaque fait renvoie vers l'article d'où il vient ; un fait sans article cité est retiré avant affichage.
- **Mes actifs** : pour chaque actif détenu ou suivi cité dans les news, un résumé, une tonalité et les derniers articles.
- **Calendrier** : événements datés à venir cités par les sources (unlocks, listings, votes, lancements).
- **Articles** : toutes les news des 72 dernières heures, filtrables, avec leur score de pertinence (survoler pour voir pourquoi).
- **Historique** : résumés précédents (conservés 90 jours).

## Comment les articles sont choisis

Sans IA : un score additionne les actifs cités (détenus sur Revolut X, suivis par les recommandations et les opportunités, univers des majeures) et les termes que les règles regardent déjà (listings, unlocks, TVL, revenus, mainnet, hacks, régulation, ETF, funding...), puis pondère par la fiabilité de la source (annonces d'exchanges devant les médias, réseaux sociaux loin derrière) et par la fraîcheur (demi-vie de 24 h). Les 60 meilleurs articles des dernières 24 h vont à l'IA.

## À savoir

- Résumé toutes les 6 h et chaque matin à 07:00 (heure réglable dans Configuration > Sources), envoyé sur Discord. Bouton Régénérer : une fois par heure au plus.
- L'IA ne recommande jamais d'acheter ou de vendre et n'influence aucune règle du conseiller (ADR-027). Chaque appel est journalisé (page Journal, onglet Appels agents) et compte dans le budget LLM du jour.
- Sans clé LLM ou budget épuisé : pas de résumé, les articles classés restent disponibles.`,
  },
  settings: {
    id: "settings",
    title: "Configuration",
    summary:
      "Cles API, fournisseur LLM, exchange, moteurs externes, notifications, capital de reference et bascule paper / live.",
    body: `## Acces et onglets

La page s'ouvre par l'icone engrenage en haut a droite. La carte Modes live reste visible (trois interrupteurs indépendants : Système, Revolut X, AutoCryptoBot) ; les groupes sont ranges en onglets (General, LLM, Exchanges, Revolut X, Sources, Notifications). Un changement non enregistre est conserve quand on change d'onglet.

## Stockage des secrets

Les valeurs saisies ici sont chiffrees dans un fichier local du serveur (data/secrets.json.enc, cle generee au premier demarrage). Elles ne vont ni en base de donnees ni dans le depot git, et remplacent les variables d'environnement. Les secrets sont masques a l'affichage (4 derniers caracteres).

## Tests de connexion

Chaque groupe a un bouton Tester : exchange (lecture publique et, si cle, solde), Anthropic, OpenAI, Discord (envoie un message de test dans le salon), Hummingbot, Freqtrade.

## Mode paper / live

Le mode est affiche en permanence dans la barre du haut. Passer le système en live se fait avec l'interrupteur Système de la carte Modes live et la phrase de confirmation exacte (ADR-029). L'interrupteur Revolut X autorise le bouton Exécuter ; celui d'AutoCryptoBot reste verrouillé tant que son mode réel n'existe pas (ADR-028).

Le retour en paper est immediat. Voir le guide "Passage en reel" pour la liste des criteres a remplir avant.

## Redemarrage

Quelques parametres (exchange, chemin de la base) exigent un redemarrage du backend ; ils sont marques.`,
  },
  guide: {
    id: "guide",
    title: "Guide",
    summary:
      "Documentation d'utilisation de la plateforme : architecture, demarrage, strategies, risk, agents, comptes et wallets, passage en reel, glossaire.",
    body: `Le guide explique comment la plateforme fonctionne et comment l'utiliser au quotidien. Commencer par "Vue d'ensemble", puis "Demarrage". La page "Comptes et wallets" repond a la question : quels comptes et quelles cles faut-il, et comment les configurer en securite.`,
  },
  arena: {
    id: "arena",
    title: "AI Arena",
    summary:
      "Arène d'agents de trading testés sur l'historique, puis en paper, puis en réel : les meilleurs montent lentement, les mauvais redescendent instantanément.",
    body: `## Principe (ADR-031)

Une population d'agents (des génomes : stratégie et paramètres) est testée chaque nuit sur les bougies minute des 20 paires du top 20 tradables sur Revolut X. Un juge applique des éliminatoires puis un score, et rend un verdict par agent : PROMOUVOIR, MUTER ou TUER. Un AI-Engine (LLM) surveille, explique et propose des variations ; il ne passe jamais d'ordre.

## Les trois étages

1. **Historique** : test nocturne sur le passé, frais et slippage inclus.
2. **Fake Engine de l'arène** : paper sur les prix en direct, 5 jours au moins et des trades au rythme de l'agent (entre 10 et 100) avant toute promotion.
3. **Réel** : 3 agents au plus sur 200 EUR, rétrogradation immédiate. Interrupteur "Live AI Arena" dans Configuration, activé par le propriétaire seul après signature.

## Témoins

"Ne rien faire" et "acheter et garder du BTC" passent les mêmes épreuves. Un agent qui fait moins bien qu'eux est éliminé.

## Ce que montre cette page

- **Les trois étages** et leurs effectifs ; l'étage 3 reste verrouillé.
- **La dernière génération** : date, statut, population, survivants. Le bouton "Lancer la génération du jour" fait le même traitement que le run nocturne.
- **Les témoins** et leur rendement sur la dernière génération.
- **L'état des données** minute.

## Pour aller plus loin

Le chapitre "AI Arena" du Guide explique le génome, le juge, les modèles, l'AI-Engine et les résultats obtenus à ce jour.`,
  },
  "arena-ranking": {
    id: "arena-ranking",
    title: "Classement de l'arène",
    summary:
      "Les agents d'une génération classés par rang, avec le verdict du juge (promouvoir, muter, tuer) et ses motifs.",
    body: `## Ce que montre cette page

Une ligne par agent de la génération choisie (la dernière terminée par défaut) : rang, agent, verdict, score du juge, rendement net, drawdown, nombre de trades, étage et principaux motifs du juge. Les filtres portent sur la génération, l'étage et le verdict. Cliquer sur une ligne ouvre la fiche de l'agent.

## Comment lire le rang

Le rang trie d'abord par verdict (promouvoir, muter, tuer), puis par score décroissant. Les agents arrêtés à la passe rapide sont en fin de liste, sans score du juge.

## Ce qu'il faut savoir

Un rendement net élevé ne suffit pas : un agent peut être tué pour trop peu de trades, un drawdown excessif, une probabilité de surapprentissage trop forte ou un coffre-fort raté. Les motifs le disent.`,
  },
  "arena-agent": {
    id: "arena-agent",
    title: "Fiche agent",
    summary:
      "Tout sur un agent : ce qu'il fait, son génome, ses métriques, sa courbe d'équité, ses résultats par génération et son historique d'étages.",
    body: `## Ce que montre cette page

- **Ce que fait cet agent** : le génome traduit en français (paires, conditions d'entrée, sorties).
- **Identité** : famille, origine (graine, mutation, croisement, AI-Engine), lignée, parents, génération de naissance, étage et statut.
- **Courbe d'équité** des fenêtres de test chaînées, frais compris.
- **Résultats par génération** : verdict, score, métriques et motifs du juge à chaque nuit où l'agent a été évalué, et le coffre-fort.
- **Historique d'étages** : promotions et rétrogradations avec leur motif.

## Suivre un agent

La fiche permet de suivre un agent de sa naissance à l'étage 2 : génération de naissance, verdicts successifs, puis date de promotion. On y arrive depuis le Classement, une génération ou un parent.`,
  },
  "arena-generations": {
    id: "arena-generations",
    title: "Générations",
    summary:
      "L'historique des runs nocturnes de l'étage 1 : population, verdicts, promus, durées ; le détail d'un run avec sa composition et ses témoins.",
    body: `## La liste

Une ligne par run nocturne : date, statut (en cours, terminé, échec), population, répartition des verdicts, promus à l'étage 2 et durée. Une génération par date : relancer une date déjà faite ne fait rien.

## Le détail d'une génération

- **Composition** : survivants repris, mutations, croisements, propositions de l'AI-Engine, nouvelles graines et témoins.
- **Motifs d'élimination** les plus fréquents.
- **Témoins** : "ne rien faire" et BTC conservé, sur les fenêtres de test et le coffre-fort.
- **Meilleur agent**, **durées** de chaque étape et mémoire maximale.
- **PBO** : probabilité de surapprentissage de la génération entière. Une valeur élevée signale une population de clones jugés sur les mêmes données.
- **Fenêtres** de sélection, de test et du coffre-fort.`,
  },
  "arena-models": {
    id: "arena-models",
    title: "Modèles",
    summary:
      "Le zoo de modèles pré-entraînés : date de fin d'entraînement sourcée, prévisions disponibles, apport mesuré et statut.",
    body: `## Ce que montre cette page

Une carte par modèle (Kronos, Chronos-Bolt, Chronos-2, CryptoBERT, LightGBM) : famille, licence, version, poids présents ou non, nombre de prévisions et période couverte.

## La règle anti-triche

Chaque modèle a une date de fin d'entraînement et sa source. Ses prévisions ne sont utilisées qu'après cette date. Sans date connue, le modèle est limité à l'étage 2.

## La preuve d'apport

Les agents qui écoutent un modèle sont rejoués sans lui. L'écart de score moyen (avec moins sans) est affiché par modèle. Après 3 jours mesurés sans apport positif (plusieurs tours le même jour comptent pour un), le modèle passe "retiré" : il reste listé mais n'est plus écouté.

## Statuts

- **candidat** : pas encore branché dans l'arène ;
- **actif** : écouté par des agents ;
- **retiré** : sans apport démontré.`,
  },
  "arena-ai-engine": {
    id: "arena-ai-engine",
    title: "AI-Engine",
    summary:
      "Le LLM de l'arène : explication du classement, anomalies, hypothèses et génomes proposés, leçons, coût et apport mesuré. Il ne passe jamais d'ordre.",
    body: `## Ce que montre cette page

- **Dernière revue** : l'explication en français de la dernière génération.
- **Anomalies** : famille qui domine, lignée qui s'épuise, témoin qui dérive, modèle sans apport.
- **Hypothèses** : énoncé, critère de réfutation, génomes proposés et statut (en attente, confirmée, réfutée, rejetée, retirée).
- **Leçons retenues** sur les hypothèses closes.
- **Apport mesuré de l'IA** : taux de survie des génomes proposés par l'IA contre ceux de la mutation déterministe, à armes égales en passe fine.
- Le coût LLM du jour et le budget.

## Ce que l'AI-Engine ne fait jamais

Il ne passe aucun ordre, ne déplace aucun fonds, n'écrit aucun code et ne décide d'aucun verdict : ses génomes passent par le même schéma et le même juge que les autres. Sans clé API, il tourne en mode dégradé (explication par gabarit, aucune proposition).

## Relancer

Le bouton relance l'AI-Engine sur la dernière génération terminée, en arrière-plan.`,
  },
  "arena-data": {
    id: "arena-data",
    title: "Données de l'arène",
    summary:
      "Couverture et fraîcheur des bougies minute des 20 paires de l'arène, avec les trous éventuels.",
    body: `## Ce que montre cette page

Une ligne par paire : première et dernière bougie, nombre de bougies, minutes manquantes, nombre de trous (les plus grands au survol), retard et statut. Le statut global vaut "vide", "partiel", "à jour" ou "en retard".

## D'où viennent les données

Bougies 1 minute spot de Bybit (API publique), stockées en fichiers numpy hors de la base, avec deux horodatages (événement et réception). Le job \`arena_1m\` ajoute les dernières bougies toutes les 5 minutes ; le backfill initial couvre 12 mois.

## Ce qu'il faut regarder

Une paire "en retard" ou avec de gros trous est écartée du run nocturne si sa couverture est incomplète sur la période : moins de 5 paires complètes, et le run se met en veille.`,
  },
  "arena-settings": {
    id: "arena-settings",
    title: "Réglages de l'arène",
    summary:
      "Seuils et poids du juge, paramètres et horaire du run nocturne, versionnés : chaque enregistrement crée une nouvelle version.",
    body: `## Ce que montre cette page

Cinq groupes de réglages, chacun avec une explication courte, sa valeur par défaut et ses bornes :

- **Éliminatoires** : trades minimum, drawdown maximal, probabilité de surapprentissage maximale.
- **Poids du score** : poids des six composantes (Sharpe déflaté, Sharpe hors échantillon, Sharpe en retirant une fenêtre, robustesse, régimes, fenêtres gagnantes) et Sharpe cible.
- **Verdicts et coffre-fort** : scores de promotion et de mutation, durée et tolérance du coffre-fort.
- **Anti-surapprentissage** : promotions par lignée, seuils de fragilité, régimes, fenêtres glissantes.
- **Run nocturne** : taille de la population, top de la passe fine, promus par nuit, parts de descendants et de graines externes, heure du run (UTC).

## Enregistrer

Les valeurs sont vérifiées pendant la saisie avec les mêmes bornes que le backend. "Enregistrer" ouvre une confirmation qui liste les changements et signale ceux qui assouplissent un garde-fou anti-hasard. Chaque enregistrement crée une version dans \`strategy_params\` (engine \`arena\`) et une ligne au journal des événements risk, avec l'ancien et le nouveau jeu. "Revenir aux défauts" crée aussi une nouvelle version.

## Ce qu'il faut savoir

- Les réglages s'appliquent à la **prochaine génération** ; les générations passées gardent la version avec laquelle elles ont été jugées.
- Le **Sharpe déflaté** et le **coffre-fort** sont les garde-fous contre les gagnants par hasard : les assouplir augmente le risque de promouvoir des agents chanceux.
- Rien ici ne touche à l'étage 3 ni au mode live.`,
  },
};
