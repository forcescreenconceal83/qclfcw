# AI Arena : l'arène d'agents

L'**AI Arena** est la quatrième application de la plateforme, séparée de Revolut X, d'AutoCryptoBot et du Fake Engine (ADR-031). Elle cherche un avantage de trading sans le supposer : des milliers d'agents sont mis à l'épreuve chaque nuit, un juge statistique écarte ceux qui ont seulement eu de la chance, et les rares survivants montent lentement vers le marché réel. On bascule dessus par le sélecteur d'applications, en haut à droite.

Résumé honnête avant de commencer : **à ce jour, aucun agent ne bat durablement BTC conservé et aucun modèle pré-entraîné n'a d'apport démontré** (section 9). L'arène peut conclure qu'il n'y a rien à gagner ; ce verdict est un résultat valable.

## 1. Le principe

### Une population d'agents

Un **agent** est une stratégie complète : paires tradées, conditions d'entrée, sorties (stop, prise de profit, durée maximale), taille des ordres. Il est décrit par un **génome** (section 3). Chaque nuit, une **génération** de 5 000 agents (réglable jusqu'à 10 000) est construite, et l'opération se répète en 10 tours (réglable) :

1. les agents promus la veille, repris tels quels ;
2. les propositions de l'AI-Engine (section 5) ;
3. des **mutations** (petits décalages de paramètres, ajout ou retrait d'une condition, changement de paire) et des **croisements** des meilleurs, jusqu'à 30 % de la population au premier tour et 10 % aux tours suivants ;
4. de nouvelles **graines** tirées au hasard pour compléter, dont 20 % écoutent une source externe (prévision de modèle, sentiment, funding) ;
5. deux **témoins** : "ne rien faire" et "acheter et garder du BTC".

Un génome déjà tué n'est jamais réintroduit. Si aucun agent ne survit, le classement existe quand même et les 10 meilleurs scores servent de parents à la génération suivante.

### La sélection

Le run nocturne (02:15 UTC par défaut) simule toute la population sur les 365 derniers jours de bougies minute des 20 paires de l'arène :

- **passe rapide** (vectorbt) sur tous les agents, avec des frais pessimistes (0,09 % par ordre plus du slippage) ;
- **passe fine** (simulateur maison) sur les 500 meilleurs : ordres limite à 0 % de frais remplis seulement si le prix les traverse, non-exécution, spread, sélection adverse, exécution à la bougie suivante ;
- **juge** (section 4), qui rend un verdict par agent : **PROMOUVOIR**, **MUTER** ou **TUER**.

Frais et slippage sont inclus partout : un agent qui ne gagne qu'avant frais est un agent perdant.

### Le pipeline à trois étages

| Étage | Où | Pour monter à l'étage suivant |
|---|---|---|
| 1. Historique | run nocturne sur le passé | verdict PROMOUVOIR ; au plus 50 promus par nuit |
| 2. Fake Engine de l'arène | paper sur les prix en direct, livre propre à l'arène | au moins 5 jours et des trades à son rythme habituel (80 % du rythme de son historique, entre 10 et 100), au moins la moitié de la performance du backtest, promotion hebdomadaire |
| 3. Réel | argent réel sur Revolut X | **interrupteur éteint** : signé le 2026-11-04, activable par le propriétaire seul (section 10) |

La règle d'or est l'**asymétrie : monter lentement, descendre instantanément**. Il faut des semaines de preuves pour gagner un étage ; un seul seuil franchi suffit pour en redescendre.

## 2. Les modèles pré-entraînés

Plutôt que de tout réinventer, l'arène réutilise des modèles déjà entraînés par d'autres (page **Modèles**) :

- **Kronos** (mini et small) : modèle de fondation entraîné sur des bougies de nombreux marchés ;
- **Chronos-Bolt** et **Chronos-2** (Amazon) : prévision de séries temporelles sans réentraînement ;
- **CryptoBERT** : sentiment des articles de la page News ;
- **LightGBM** : un modèle par paire, entraîné chaque nuit sur nos propres données, uniquement sur la fenêtre de sélection.

Les prévisions sont calculées une seule fois par paire et par pas de 15 minutes, puis stockées : les agents les lisent comme une donnée, ils ne lancent jamais un modèle.

### La règle anti-triche

Un modèle testé sur une période qu'il a vue pendant son entraînement paraît génial sans l'être. Chaque modèle a donc une **date de fin d'entraînement sourcée** (article, carte du modèle ou, à défaut, date de publication des poids, qui borne forcément les données par le haut). Ses prévisions ne sont utilisées qu'**après** cette date. Un modèle sans date connue est limité à l'étage 2, où le marché est forcément nouveau pour lui.

### La preuve d'apport

Un modèle reste dans le zoo seulement s'il apporte quelque chose. Chaque nuit, chaque agent qui écoute un modèle est rejoué **sans** ce modèle (son jumeau), sur les mêmes fenêtres. Si l'agent avec le modèle ne fait pas mieux que son jumeau pendant 3 jours mesurés de suite (plusieurs tours le même jour comptent pour un), le modèle passe au statut **retiré** : il reste consultable mais n'est plus écouté.

L'écart de score est le signal à suivre, plus que l'écart de rendement : un filtre qui réduit le nombre de trades économise des frais et "apporte" du rendement sans rien prédire.

## 3. Le génome

Un génome est un petit document JSON construit à partir d'un **vocabulaire fixe de briques**, validé par un schéma, avec des bornes pour chaque paramètre et un hachage qui identifie l'agent :

- **indicateurs** : moyennes mobiles, canaux de Donchian, RSI, bandes de Bollinger, VWAP, volatilité ;
- **signaux externes** : prévision d'un modèle du zoo, sentiment CryptoBERT, funding Bybit ;
- **conditions** combinées par ET et OU ;
- **sorties** : stop, prise de profit, durée maximale ;
- **exécution** : paires, taille, type d'ordre.

Personne n'écrit de code : ni l'humain, ni le LLM. Un génome invalide est rejeté avant d'entrer dans l'arène. La **lignée** d'un agent est son ancêtre racine, en suivant le premier parent ; elle sert aux protections anti-surapprentissage.

La fiche d'un agent (cliquer sur une ligne du classement) affiche son génome en clair, ses métriques, sa courbe et son historique d'étages.

## 4. Le juge

Le juge travaille sur des **fenêtres glissantes** : 60 jours de sélection puis 15 jours de test, décalées de 15 jours, sur la période de développement. Les 30 derniers jours forment le **coffre-fort**, jamais utilisés pour la sélection. Seules les fenêtres de test comptent pour le jugement.

### Les éliminatoires

Un seul échec suffit pour tuer l'agent :

- moins de 50 trades cumulés sur les fenêtres de test ;
- drawdown au-delà de 15 % ;
- pas strictement au-dessus de BTC conservé (le gain est jugé par rapport au marché : perdre 2 % quand le BTC perd 10 % n'est pas éliminatoire ; réglage « Juger par rapport au marché », qui, désactivé, exige en plus un gain net positif) ;
- probabilité de surapprentissage au-dessus de 10 %.

### Le score

Les agents qui passent les éliminatoires reçoivent un score entre 0 et 1, somme pondérée de six composantes :

| Composante | Poids | Ce qu'elle mesure |
|---|---|---|
| Sharpe déflaté | 30 % | le Sharpe dépasse-t-il ce que le hasard donne après tous les essais déjà faits ? |
| Sharpe en retirant une fenêtre | 20 % | le pire Sharpe quand on retire chaque fenêtre de test à tour de rôle |
| Sharpe hors échantillon | 15 % | Sharpe des fenêtres de test chaînées |
| Robustesse aux voisins | 15 % | les génomes voisins (petits décalages de paramètres) font-ils aussi bien ? |
| Tenue par régime | 10 % | part des régimes de marché (haussier, baissier, range) où l'agent gagne |
| Fenêtres gagnantes | 10 % | part des fenêtres de test positives |

### Les verdicts

- **PROMOUVOIR** : éliminatoires passées, score d'au moins 0,5, aucune fragilité, coffre-fort réussi (au-dessus de BTC conservé, drawdown dans la limite).
- **MUTER** : prometteur mais fragile (robustesse ou Sharpe en retirant une fenêtre insuffisants, positif dans un seul régime, coffre-fort raté de peu ou déjà consommé par la lignée, score entre 0,3 et 0,5). L'agent est remplacé par 5 mutations la nuit suivante.
- **TUER** sinon.

### Les protections contre le hasard

Avec des milliers d'essais, des gagnants apparaissent par simple chance. Ces protections sont là pour les écarter :

- **Sharpe déflaté** (Bailey et López de Prado) : le seuil à battre monte avec le **nombre d'essais cumulé** depuis la première génération, pas seulement ceux de la nuit.
- **Probabilité de surapprentissage** (PBO, méthode CSCV) : on découpe les rendements en 16 blocs et on essaie toutes les façons de les partager en moitié "échantillon" et moitié "hors échantillon" ; on compte combien de fois un agent bon en échantillon retombe sous la médiane hors échantillon.
- **Test "retirer une fenêtre"** : un agent qui ne gagne que grâce à une seule période perd ce test.
- **Coffre-fort** : l'examen final sur 30 jours jamais vus pendant la sélection. Il est à **usage unique par lignée** : une lignée déjà évaluée sur un coffre-fort qui chevauche celui du jour ne peut pas être promue avant un délai réglable (15 jours par défaut, soit un coffre-fort à moitié inédit à son retour). Sans ce délai, l'évolution finirait par apprendre le coffre-fort.
- **Plafond par lignée** : au plus 2 promotions par lignée et par génération, pour ne pas promouvoir 20 clones d'un même parent.

Tous ces seuils se règlent dans la page **Réglages**. Les assouplir augmente le risque de promouvoir des agents chanceux.

## 5. L'AI-Engine

L'AI-Engine est un LLM qui intervient **après** chaque génération, jamais pendant le jugement :

- il **explique** le classement en français et signale les anomalies (une famille qui domine, une lignée qui s'épuise, un témoin qui dérive, un modèle sans apport) ;
- il formule des **hypothèses** ("un filtre de sentiment réduit les faux départs sur SOL") avec leur critère de réfutation, et propose 1 à 3 génomes pour chacune ;
- il tient une **mémoire** des hypothèses confirmées, réfutées ou en attente, pour ne pas reproposer ce qui a échoué.

Ses génomes passent par le même schéma et le même juge que les autres : c'est le juge qui décide, pas le LLM. Chaque appel est journalisé avec son coût, dans la limite du budget quotidien. Sans clé API, l'AI-Engine tourne en mode dégradé : explication par gabarit, aucune proposition, la mutation déterministe suffit.

**Ce que l'AI-Engine ne fait jamais** : il ne passe aucun ordre, ne déplace aucun fonds, n'écrit aucun code et ne modifie pas les seuils du juge.

## 6. Le rôle de chaque page

| Page | Ce qu'on y fait |
|---|---|
| **Vue d'ensemble** | effectifs des trois étages, dernière génération, témoins, état des données ; lancer la génération du jour à la main |
| **Classement** | les agents d'une génération (la dernière par défaut), filtrables par étage et par verdict, avec les motifs du juge |
| **Fiche agent** | génome lisible, métriques, courbe d'équité, coffre-fort, historique d'étages, parents ; suivre un agent de sa naissance à l'étage 2 |
| **Générations** | historique des runs : effectifs, survivants, durées, composition, témoins, probabilité de surapprentissage de la génération |
| **Modèles** | le zoo : date de fin d'entraînement et sa source, prévisions disponibles, apport mesuré, statut |
| **AI-Engine** | dernière explication, anomalies, hypothèses et génomes proposés, leçons, coût, apport de l'IA contre la mutation déterministe |
| **Données** | couverture et fraîcheur des bougies minute des 20 paires, trous éventuels |
| **Réglages** | seuils et poids du juge, taille de la population, promus par nuit, heure du run ; chaque enregistrement crée une version |

Chaque page a une icône "À quoi sert cette page" à côté de son titre.

## 7. Suivre un agent

1. **Générations** : ouvrir la dernière génération pour voir combien d'agents ont été promus, mutés ou tués et pourquoi.
2. **Classement** : filtrer sur le verdict "promouvoir" ; les motifs du juge sont résumés sur chaque ligne.
3. **Fiche agent** : lire le génome, vérifier le coffre-fort et la robustesse ; l'historique d'étages montre la date de promotion.
4. À l'étage 2, l'agent trade en paper sur les prix en direct dans le livre de l'arène, séparé du Fake Engine. Il y reste au moins 5 jours et doit faire des trades à son rythme habituel (80 % du rythme de son historique, entre 10 et 100) avant d'être jugé de nouveau. Le minimum de 10 trades domine pour les agents lents : un agent à 0,5 trade par jour l'atteint en 20 jours, un agent à 0,3 trade par jour en 33 jours, sous la limite de 45 jours à l'étage 2.

## 8. Les réglages

La page **Réglages** regroupe les seuils en cinq blocs : éliminatoires, poids du score, verdicts et coffre-fort, anti-surapprentissage, run nocturne. Chaque champ affiche son explication, sa valeur par défaut et ses bornes. L'enregistrement demande une confirmation, signale les modifications qui assouplissent un garde-fou, crée une nouvelle version dans `strategy_params` et inscrit l'ancien et le nouveau jeu au journal. **Revenir aux défauts** crée aussi une version. Les réglages s'appliquent à la génération suivante.

## 9. Les résultats à ce jour (2026-11-02)

Tous les essais ont été faits sur un an de bougies minute réelles, dans des bases temporaires.

- **Population de départ** (1 000 agents, 364 jours, 17 à 20 paires) : aucun agent promu la première nuit. Sur les fenêtres de test, BTC conservé fait -11 % et 270 agents le battent, mais le Sharpe déflaté de tous les meilleurs vaut 0 : après 1 000 essais, des Sharpe de 1,2 à 1,8 ne se distinguent pas du hasard.
- **Évolution sur deux nuits** : avant les protections d'ADR-032, la deuxième nuit promouvait 21 agents, dont 17 petits décalages d'un même parent jugés sur les mêmes données que lui. Avec le nombre d'essais cumulé, le plafond par lignée et le coffre-fort à usage unique, **0 promu**. La probabilité de surapprentissage de la génération reste élevée (71 %) : les protections empêchent ce surapprentissage d'atteindre l'étage 2, elles ne le font pas disparaître de l'étage 1.
- **Modèles** : sur deux nuits de 300 agents, aucun génome qui écoute un modèle ne survit au juge. Les écarts de score avec et sans le modèle sont faibles et instables (Chronos-Bolt tiny +0,025 puis +0,001, Kronos-mini +0,021 puis +0,009, LightGBM négatif, CryptoBERT +0,0004 puis -0,091). Les corrélations entre prévisions et rendements réalisés sont quasi nulles. **Aucun modèle n'a d'apport démontré.**
- **AI-Engine** : testé en mode dégradé seulement (pas de clé configurée lors de l'essai) ; la qualité de ses propositions reste à mesurer.

En clair : **aucun agent ne bat durablement BTC conservé** à ce stade. Le juge fait son travail en refusant de promouvoir des résultats qui peuvent s'expliquer par le hasard.

## 10. Ce qui reste bloqué

- **Étage 3 (argent réel)** : codé et testé, **interrupteur éteint** (ADR-041). Il ne s'active que par l'interrupteur "Live AI Arena" de la carte Modes live (Configuration), que seul le propriétaire actionne. Les préalables sont remplis depuis le 2026-11-04 : signature d'ADR-031 pour l'étage 3 et exception ajoutée à la règle 1 de `CLAUDE.md` ; la boîte de dialogue redemande ces confirmations et un budget de 200 EUR au plus. Une fois actif : le meilleur agent "prêt pour le réel" monte à l'étage 3 à la revue du lundi (3 agents au plus, une promotion par semaine), avec un tiers du budget. Il est rejoué comme à l'étage 2 et ses entrées et sorties deviennent des ordres Revolut X (entrée manquée si elle date de plus de 10 minutes). Rétrogradation immédiate à 10 % de perte ou au drawdown du juge ; coupe-circuits : kill switch, emballement, refus d'affilée, livre ou cash absents du compte, bougies ou prévisions périmées. Couper l'interrupteur annule les ordres ouverts, laisse les positions sur le compte et renvoie les agents en papier. La poche est exclue du conseiller Revolut X et d'AutoCryptoBot.
- **Revues à 30 et 90 jours** : apport des modèles et de l'AI-Engine, écarts entre étages, coûts ; puis continuer, ajuster ou arrêter.


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
