# Brainstorming : l'IA (LLM, agents) dans le trading crypto (compte rendu intégral)

| | |
|---|---|
| **Sujet** | Comment l'IA (LLM, agents) est utilisée dans le trading crypto |
| **Objectif** | Comprendre le paysage pour construire une plateforme de trading IA (Maz CryptoBot) |
| **Dates** | 2026-11-01 et 2026-11-02 |
| **Mode** | Creative Partner (le propriétaire génère, le coach relance et apporte la recherche web) |
| **Techniques** | Mind Mapping, Morphological Analysis, Failure Analysis (entamée), Disney Method (prévue, non jouée) |
| **Journal brut** | `_bmad-output/brainstorm-ia-trading-crypto/.memlog.md` |
| **Version organisée** | [synthese.md](synthese.md) |

Ce document reproduit toute la conversation dans l'ordre : chaque message du propriétaire mot pour mot, chaque réponse du coach en entier, plus les détails de recherche obtenus mais pas tous affichés à l'écran.

Préalable : BMad (module core-tools 6.13.0-next) a été installé dans le projet juste avant la session, à la demande du propriétaire, pour disposer du journal de session et des scripts du brainstorming.

---

## Partie 1 : Cadrage

> **Propriétaire :** comment l'ia (llm, agents..) est utilisé dans le trading crypto ? j'ai besoin de comprendre pour constuire une plateforme de tading IA

**Coach :**

Sujet noté : **comment l'IA (LLM, agents) est utilisée dans le trading crypto**. But : comprendre le paysage pour construire une plateforme de trading IA. La session sera isolée et rangée dans `_bmad-output/brainstorm-ia-trading-crypto/`.

**Sur le besoin de comprendre.** Un brainstorming sert à produire beaucoup d'idées, pas à transmettre des connaissances. Pour qu'il vous éclaire, le mode **Creative Partner** convient le mieux : j'apporte des usages concrets (sourcing, scoring, agents d'exécution, détection de régime, etc.) et vous réagissez. Pour un état de l'art sourcé, mieux vaut ensuite une recherche approfondie à part.

**Contrainte du projet.** CLAUDE.md impose « aucun LLM dans la boucle de décision d'achat/vente ». Je la note comme garde-fou de construction, mais elle ne limite pas les idées : pendant la session, on explore aussi ce qu'elle exclut.

**Prochaine étape : composer la session.** La page de composition devrait s'ouvrir dans votre navigateur. Choisissez le mode de facilitation et les techniques, cliquez sur **Copy prompt**, puis collez le résultat ici. Si elle ne s'est pas ouverte, ouvrez vous-même `~/.claude/skills/bmad-brainstorming/assets/brain-selector.html`, ou dites « faisons-le dans le chat ».

> **Propriétaire :**
> - j'ai enlevé la restriction "aucun LLM dans la boucle de décision d'achat/vente " de CLAUDE.md
> - notre brainstorming need research on the web
> - faisons-le dans le chat
> - je te laisse choisir le meilleur method de brainstorming adapté à notre context

Le coach a vérifié que la règle n'apparaît plus dans CLAUDE.md, choisi le mode Creative Partner et le lot de techniques, créé le journal de session, puis lancé quatre recherches web.

> **Détail de la recherche (non affiché en entier à l'écran)**
>
> **Pratiques 2026 des agents de trading crypto.**
> - Beaucoup de sources sont du marketing de vendeurs : à prendre avec précaution.
> - Architecture hybride décrite par plusieurs sources : un modèle ML rapide pour les signaux, un LLM pour les décisions de haut niveau et les cas limites, des règles déterministes pour les limites de risque dures.
> - Outils d'exchanges pour agents : la CLI open source de Kraken compterait 134 commandes conçues pour les agents IA ; Binance a publié en mars 2026 sept « skills » modulaires pour agents (exécution, analyse de wallet).
> - Stratégies d'agents rapportées : arbitrage entre pools, copy trading, exécution pilotée par le sentiment, rééquilibrage de portefeuille planifié.
> - Travaux académiques plus mesurés : un article arXiv propose un système à trois agents spécialisés par modalité pour la gestion de portefeuille, comparé à un LLM unique. Un article KuCoin affirme qu'un montage haussier / baissier / superviseur de risque bat les LLM seuls, affirmation non vérifiée contre la recherche d'origine.
> - Un guide de praticien juge que les agents LLM fonctionnent surtout pour des tâches basse fréquence et tolérantes, et que le trading en boucle entièrement fermée reste « expérimental, fragile ».
> - Les classements « top agents » viennent de sites qui vendent des produits et promettent des rendements comme « 88 % » : non fiables. Les chiffres d'adoption (250 000 agents on-chain par jour) sont de seconde main, attribués à KuCoin, non vérifiés.
>
> **Alpha Arena, saison 1 (Nof1), terminée le 3 novembre 2025.**
> - Qwen3-Max premier, environ +22 % sur 10 000 USD en environ deux semaines. DeepSeek V3.1 seul autre modèle en positif, environ +4,9 %. Les quatre autres, tous de sociétés américaines, en perte.
> - La perte de GPT-5 varie selon les sources : -62,66 % selon l'une, -72,49 % selon une autre, -63 % selon Protos.
> - Le fondateur de Nof1 prévient : durée courte, capital modeste, aucun contrôle statistique, les résultats « peuvent être le fruit de la chance ».
> - Comportements très différents : avec le même prompt, Qwen aurait passé 1 418 trades en un tour, contre 158 ordres pour Grok 4.20 (version qui ne correspond pas à la saison 1, peut-être un tour ultérieur).
> - La saison 2 prévoit recherche web, temps de raisonnement étendu, plus de sources de données et exécution en plusieurs étapes.
>
> **TradingAgents (arXiv 2412.20138, UCLA, MIT, Tauric Research).**
> - Simule une firme de trading : analystes fondamental, sentiment/news et technique ; chercheurs haussier et baissier qui débattent ; trader qui synthétise ; équipe risque qui surveille l'exposition ; gérant qui approuve.
> - Gains rapportés en rendement cumulé, ratio de Sharpe et drawdown maximal, mais uniquement en backtest. Le déploiement live est listé en travail futur.
> - Code public : github.com/TauricResearch/TradingAgents. Sur Hugging Face, un commentateur demande si les résultats ont été vérifiés avec du capital réel, un autre signale un possible biais d'anticipation dû à la période de pré-entraînement du modèle.
>
> **Échecs réels d'agents IA crypto.**
> - AiXBT (mars 2025) : environ 55,5 ETH, soit environ 106 000 USD, envoyés aux attaquants. Cause disputée : entrées externes répétées selon une analyse, prise de contrôle du tableau de bord selon une autre ; une troisième conteste qu'il s'agisse vraiment d'une injection de prompt.
> - Grok / Bankr (2026) : NFT offert combiné à une injection de prompt. Le vrai problème selon les commentateurs : un modèle de langage pouvait déclencher des transferts irréversibles.
> - Lobstar Wilde (février 2026) : environ 250 000 USD perdus lors d'un transfert exécuté par le wallet de l'agent. Une source parle de piratage, une autre d'erreur de lecture de quantité.
> - ElizaOS (2025) : des chercheurs montrent qu'un adversaire sur Discord peut injecter du texte stocké dans la mémoire de l'agent ; une source y relie environ 330 000 USD de pertes.
> - Une étude multi-institutions conclut qu'aucune défense testée ne protège de façon fiable contre l'injection de prompt.
> - Un exploit « 45 M USD » d'avril 2026 et un chiffre « 87 % d'empoisonnement de décisions » n'apparaissent que chez des vendeurs sans source primaire : non retenus.
> - Leçon commune : les dégâts viennent d'agents ayant une autorité non contrôlée pour déplacer des fonds. Correctifs recommandés : contrôles au niveau des outils et approbation humaine des transferts.

**Coach :**

Nous travaillerons en mode **Creative Partner**. Vous générez la majorité des idées et j'en lance aussi quelques-unes pour relancer, appuyées sur la recherche web. Vous gardez la main : rejetez n'importe quelle idée, demandez-moi d'en faire plus ou moins, imposez une direction.

J'ai choisi quatre techniques, dans cet ordre :
1. **Mind Mapping** : cartographier le terrain.
2. **Morphological Analysis** : combiner les choix pour trouver des configurations de plateforme inédites.
3. **Failure Analysis** : apprendre des agents IA qui ont perdu de l'argent.
4. **Disney Method** : rêver, rendre réaliste, critiquer.

Tout est consigné au fil de l'eau dans `_bmad-output/brainstorm-ia-trading-crypto/.memlog.md`, donc la session survit à une interruption.

**Ce que dit la recherche**
- **L'architecture qui domine en 2026 est hybride.** Un modèle ML rapide produit les signaux, un LLM prend les décisions de haut niveau et gère les cas limites, et des règles déterministes posent les limites de risque. Les praticiens jugent la boucle 100 % LLM encore expérimentale et fragile.
- **Dans Alpha Arena, la plupart des LLM ont perdu de l'argent.** Six LLM ont tradé avec 10 000 USD réels chacun pendant environ 2 semaines. Qwen3-Max a fini à +22 % et DeepSeek à +5 %. GPT-5 a perdu environ 63 %, et 4 modèles sur 6 ont fini en perte. Le fondateur reconnaît que la chance a pu jouer.
- **TradingAgents (UCLA/MIT) simule une salle de marché.** Des analystes spécialisés (fondamental, sentiment, technique) alimentent un débat entre un chercheur haussier et un chercheur baissier. Un trader tranche, puis une équipe risque et un gérant valident. Les résultats ne viennent que de backtests.
- **Les pertes réelles viennent d'agents qui pouvaient déplacer des fonds sans limite.** Exemples : AiXBT a perdu 55 ETH, et le wallet Grok/Bankr ainsi que les agents ElizaOS ont été piégés par injection de texte. Aucune défense fiable contre l'injection de prompt n'existe aujourd'hui.

---

## Partie 2 : Mind Mapping

**Coach (suite) :**

**Technique 1 : Mind Mapping.** Au centre : **« L'IA dans le trading crypto »**. Pour démarrer la carte, je propose six branches qui suivent le chemin d'une décision :

> **Données** → **Signal** → **Décision** → **Exécution** → **Risque** → **Apprentissage (post-mortem)**

Mon idée sur la branche *Données* : un agent qui lit en continu les propositions de gouvernance et les mises à jour de smart contracts des tokens détenus. Il lève une alerte avant que le marché réagisse, par exemple sur un unlock de tokens caché dans un vote DAO.

**À vous :** quelle branche vous attire le plus, et quelle première idée y accrochez-vous, même brute ? Vous pouvez aussi ajouter une branche qui manque, par exemple tout ce qui concerne l'utilisateur.

> **Propriétaire :** on idée:
> - avoir une historique de data de trading
> - avoir des 10000 agents
>     - 100 startegie
>     - 100 different parmetrage
> - an agent peut utiliser des modeles ML (preconstuit)
> - tout tester sur l'historique
>     - casher les resultats aux agent
>     - meseurer le gain/pert
> - Kill starts ou params et garder les gangenat

**Coach :**

J'ai noté vos 6 idées. Vous venez de créer une branche **Apprentissage par sélection** : une arène de 10 000 agents testés sur l'historique, où seuls les meilleurs survivent. C'est la logique d'Alpha Arena, mais à grande échelle et sans engager d'argent réel.

Votre idée de **cacher les résultats aux agents** est le bon instinct, mais il manque une étape. Si vous testez 10 000 configurations sur le même historique, vous obtiendrez forcément des « gagnants » par pur hasard : c'est le problème des tests multiples. Ce sont souvent ces agents qui s'effondrent ensuite en réel.

**J'ajoute un étage à votre idée, un « coffre-fort temporel ».**
1. Une période d'historique, par exemple les 6 derniers mois, n'est jamais montrée pendant la sélection.
2. Les survivants y sont jugés une seule fois.
3. Ceux qui tiennent passent alors obligatoirement par le **Fake Engine** en paper trading avant tout argent réel.

La sélection compte ainsi trois filtres : historique, coffre-fort, puis marché réel en paper trading.

**À vous :** dans votre arène, que fait concrètement *le LLM* ? Pour l'instant, vos 10 000 agents pourraient être de simples scripts de stratégie. Est-ce lui qui invente les 100 stratégies, qui juge les survivants, qui fait muter les gagnants, ou autre chose ?

> **Propriétaire :** le role de l'AI-Engine est surveiller, juger, parametrer, invinter d'autres variations de parametre selon les resultat.
>
> Q: exist-il des modeles ML, deja constuir qu'on peut utiliser?
> Q: il y a des strategiés connues de trading de crypto ?

Le coach a lancé quatre recherches web (modèles de fondation de séries temporelles, FreqAI, modèles de sentiment crypto, stratégies connues).

> **Détail de la recherche (non affiché en entier à l'écran)**
>
> **Modèles de fondation de séries temporelles sur la crypto.** Les évaluations spécifiques crypto sont rares et vont dans des sens différents.
> - Benchmark TIME : sur son jeu de données crypto, Chronos-2 a une erreur plus faible que TimesFM 2.5 et Kairos (rang 2 en MASE, rang 1 en CRPS). La ligne crypto de Moirai n'était pas visible.
> - Article FinCast : Chronos Small et Medium battent TimesFM 200M et 500M sur plusieurs horizons crypto, avec des écarts faibles en valeur absolue.
> - Article "Re(Visiting) Time Series Foundation Models in Finance" : sur les rendements du lendemain, Chronos large a un R2 hors échantillon d'environ -1,37 % et une précision directionnelle juste au-dessus de 51 % ; TimesFM 500M environ -2,80 % et juste en dessous.
> - Une étude TimeGPT sur la crypto favorise Chronos sur certains actifs (Chronos zéro-shot en tête sur le BTC cyclique).
> - Le tableau crypto de l'article Kronos est illisible dans l'extrait.
> - Conclusion : preuves minces et incohérentes, aucun gagnant net ; tout dépend de l'horizon, de la métrique et du fine-tuning.
>
> **FreqAI.** Huit modèles d'exemple dans la documentation officielle (classifieurs, régresseurs, réseau convolutif). LightGBM se choisit par `--freqaimodel LightGBMRegressor`. CatBoost, LightGBM et XGBoost sont supportés. Un modèle est entraîné par paire de la whitelist et réentraîné à fréquence fixe ; en live les paires sont réentraînées en séquence, d'où un décalage d'âge entre modèles. Aucun modèle d'apprentissage par renforcement natif confirmé. Les pages tierces décrivant de la "détection de dérive" ne sont pas des fonctions officielles.
>
> **Modèles de sentiment sur Hugging Face.**
> - `kk08/CryptoBERT` : FinBERT affiné sur un petit jeu "Custom Crypto Market Sentiment", binaire positif / négatif.
> - `ElKulako/cryptobert` : BERTweet entraîné sur des posts crypto, tête à trois classes (baissier, neutre, haussier) réglée sur 2 millions de posts StockTwits ; accès peut-être restreint par jeton.
> - `mathugo/crypto_news_bert` : affiné sur des articles de news crypto, peu documenté.
> - `Kosmosas/BERT-bitcoin-sentiment` : FinBERT avec tête de régression (score de -1 à 1) pour l'impact court terme des titres bitcoin.
>
> **Stratégies connues.** Sources surtout de courtiers et de vendeurs. Suivi de tendance : bon en marché volatil et tendanciel, souffre en range. Momentum : plus fort sur 1 à 4 semaines (affirmation sans backtest cité). Retour à la moyenne : l'analyse BitMEX du funding montre que les funding extrêmes précèdent les retournements (données de l'exchange lui-même). Arbitrage de funding : une newsletter résume un article selon lequel il améliore le Sharpe d'un portefeuille, article non vérifié ; un guide rappelle les risques de base, de funding, d'exécution, de liquidité, de marge et de plateforme. Grid et market making : aucune preuve trouvée.

**Coach :**

J'ai noté le rôle de l'**AI-Engine** : surveiller, juger, paramétrer et inventer des variantes. C'est un rôle de "chef d'élevage" au-dessus de l'arène, et c'est le design le plus sain qu'on ait vu jusqu'ici. Le LLM ne décide pas de chaque ordre, il fait évoluer la population. Dans votre arène, sa vraie valeur sera d'expliquer *pourquoi* un agent gagne, pas seulement de constater qu'il gagne.

**Q1 : des modèles ML prêts à l'emploi ?** Oui, en trois familles :

| Famille | Exemples | Ce qu'on en sait |
|---|---|---|
| **Modèles de fondation de séries temporelles** (prévision "zéro entraînement") | Chronos-2 (Amazon), TimesFM (Google), Moirai (Salesforce), Kronos (spécialisé marchés financiers) | Sur les rendements quotidiens, ils prédisent la bonne direction à peine plus d'une fois sur deux (environ 51 %). Ce sont des signaux faibles, à combiner avec d'autres. |
| **ML classique entraîné sur vos données** | LightGBM, XGBoost, CatBoost via **FreqAI** | **Vous l'avez déjà** : FreqAI fait partie de Freqtrade, qui est dans votre stack. Il entraîne un modèle par paire et le réentraîne régulièrement. |
| **Sentiment de texte** | `ElKulako/cryptobert` (classe les posts sociaux en baissier, neutre ou haussier), `kk08/CryptoBERT` (news, basé sur FinBERT) | Gratuits sur Hugging Face. Ils transforment le flux de news et de réseaux sociaux en score de sentiment. |

**Q2 : des stratégies de trading crypto connues ?** Oui. Elles fournissent la matière première de vos 100 stratégies :
- **Directionnelles :** suivi de tendance, momentum (le plus fort sur 1 à 4 semaines), cassure de range, retour à la moyenne.
- **Structurelles :** grid (ordres en escalier dans un range), DCA (achats réguliers), rééquilibrage de portefeuille.
- **Neutres au marché :** arbitrage du taux de financement des perpétuels et de l'écart futures/spot (votre projet a déjà un backtest dessus), arbitrage entre exchanges, paires corrélées, market making.
- **Événementielles :** sentiment, news, listings, déblocages de tokens.

Une mise en garde honnête : les preuves publiques sont surtout anecdotiques ou viennent de vendeurs, et les frais et le slippage y sont souvent oubliés. C'est justement ce que votre arène peut trancher.

**À vous, retour au brainstorming :** sur quels critères l'AI-Engine juge-t-il un agent, **au-delà du gain ou de la perte** ? Pensez à ce qui distingue un agent chanceux d'un agent réellement bon.

> **Propriétaire :** je ne sais pas, aide moi à choisir

**Coach :**

Prenons un cas concret. Deux agents finissent tous les deux à **+20 %** sur l'historique :

- **Agent A** : 400 trades, gains réguliers, jamais plus de 8 % de baisse en cours de route.
- **Agent B** : 3 trades, dont un coup énorme sur une seule bougie, et une chute de 45 % avant de remonter.

Le gain ou la perte ne les distingue pas, et pourtant vous savez instinctivement lequel garder. Voici six critères qui expliquent cet instinct. Ce sont des pistes à trier, pas des décisions :

1. **Drawdown maximal** : la pire chute subie depuis un sommet. B a perdu 45 % en route, ce qui suffirait à le disqualifier avec un budget de 200 EUR.
2. **Régularité** : le gain est-il réparti sur beaucoup de trades, ou dû à un ou deux coups ? Le ratio de Sharpe mesure exactement ça.
3. **Taille d'échantillon** : avec 3 trades, on ne peut rien conclure. On fixe un minimum, par exemple 50 trades.
4. **Robustesse des paramètres** : si on décale légèrement les réglages, l'agent gagne-t-il toujours ? Un "plateau" de bons réglages est sain, un pic isolé est un coup de chance.
5. **Tenue par régime** : marché haussier, baissier, sans tendance. Un agent qui ne gagne qu'en marché haussier n'est qu'un pari haussier déguisé.
6. **Gain net réel** : après frais et slippage, avec une liquidité réaliste pour la paire tradée.

**À vous :** lequel de ces six critères vous paraît le plus important pour **votre** situation, celle d'un budget réel plafonné à 200 EUR ? Et y en a-t-il un qui vous semble inutile ? Défendez votre choix en une phrase.

> **Propriétaire :** les six doivent etre utilsé

**Coach :**

C'est noté : l'AI-Engine juge sur les six critères.

Pour qu'ils tiennent ensemble, je propose de les répartir sur **deux étages** :

- **Étage 1, élimination.** Un agent qui rate un seul de ces seuils sort de l'arène, sans discussion : moins de 50 trades ; drawdown supérieur à X % ; gain net négatif après frais.
- **Étage 2, classement.** Les survivants reçoivent un score sur la régularité, la robustesse des paramètres et la tenue par régime de marché. Le LLM y sert surtout à **expliquer** le classement.

Ces seuils et ces poids restent à fixer : ce sont des pistes, pas des décisions.

**À vous, et c'est une question piège :** un jour, l'AI-Engine passe les 10 000 agents dans ce filtre et **aucun** ne survit, ce qui arrivera probablement en marché difficile. Que doit faire la plateforme à ce moment-là ? Donnez-moi au moins trois réactions possibles, même farfelues.

> **Propriétaire :** quand le nombre de agents tombe à 0, et on choisit les 10 meilleurs, en tout cas, les testes sur les données historique doit nous donner un ranking des strats

**Coach :**

Je retiens l'idée : le classement existe toujours, même quand personne ne survit. Le top 10 reste un bon point de départ pour la génération suivante d'agents.

Je la complète avec des **agents témoins** : on place dans l'arène deux faux agents qui ne réfléchissent pas.
- **"Ne rien faire"** : reste en cash, gain nul.
- **"Acheter et garder du BTC"**.

Tout agent classé sous ces deux témoins est éliminé. Si personne ne les bat, le top 10 continue de s'entraîner dans le Fake Engine, mais le capital réel reste en cash : ne pas trader devient alors la meilleure stratégie du moment.

Changeons de branche sur la carte, car l'arène est bien remplie. Passons à **Données**.

**À vous :** en dehors de l'historique des prix, que pourraient "voir" vos agents pour décider ? Lâchez au moins cinq sources, même improbables.

> **Propriétaire :** les agents ont besoin de quoi pour trader?

**Coach :**

Un agent a besoin de trois choses : **des données pour voir**, **des règles pour décider** et **un accès pour agir**. La plus riche des trois est la partie données, qui se range en six familles :

| Famille | Exemples | Ce que ça révèle |
|---|---|---|
| **1. Marché** | Bougies (ouverture, haut, bas, clôture, volume), carnet d'ordres, transactions | Le prix et la pression acheteur/vendeur. **Vous l'avez déjà via ccxt.** |
| **2. Dérivés** | Taux de financement, positions ouvertes, liquidations, écart futures/spot | Le positionnement et le levier des autres traders. **Votre backtest d'arbitrage de financement utilise déjà les taux de financement.** |
| **3. On-chain** | Flux vers et depuis les exchanges, mouvements des gros porteurs ("baleines"), émission de stablecoins, déblocages de tokens | Qui s'apprête à vendre, et l'argent frais qui entre sur le marché. |
| **4. Sentiment** | News, X/Reddit, indice Fear & Greed | L'humeur et l'emballement. C'est le terrain naturel des LLM. |
| **5. Macro** | Dollar, taux de la Fed, Nasdaq, flux des ETF bitcoin | Le contexte mondial qui pousse ou freine toute la crypto. |
| **6. État du compte** | Solde, positions, ordres ouverts, frais | Ce que l'agent peut réellement faire. |

Il leur faut ensuite des **règles** (stratégie, paramètres, limites de risque) et un **accès** pour passer les ordres via l'exchange.

**À vous :** ces six familles, tout le monde les utilise. Inventez **une source de données que personne n'utilise encore** et qui pourrait annoncer un mouvement de prix.

> **Propriétaire :** non, j'ai pas, on garde les 6

## Partie 3 : Morphological Analysis

**Coach :**

C'est noté : on garde les six familles de données. La carte est bien posée, on change d'angle.

On découpe la plateforme en **paramètres indépendants**, chacun avec plusieurs options possibles, puis on **combine** une option par ligne. Les options viennent de la recherche et de vos idées. Ce sont des pistes, pas des décisions.

| Paramètre | A | B | C | D |
|---|---|---|---|---|
| **1. Rôle du LLM** | Éleveur de l'arène : surveille, juge, fait muter (*votre idée*) | Décide chaque trade, comme dans Alpha Arena | Analyste qui produit un score parmi d'autres | Débat haussier contre baissier, comme dans TradingAgents |
| **2. Horizon de trading** | Minutes | Heures | Jours | Semaines |
| **3. Marché** | Spot seul | Perpétuels seuls | Spot + perpétuels | Arbitrage entre exchanges |
| **4. Univers** | BTC/ETH seulement | Top 20 | Petites capitalisations | Ce que l'IA choisit |
| **5. Source du signal** | Règles techniques | ML entraîné (FreqAI) | Modèle de fondation (Chronos...) | Sentiment lu par le LLM |
| **6. Autonomie** | Proposition + validation humaine | Automatique plafonné (200 EUR) | Automatique total | Fake Engine seulement |
| **7. Rythme d'évolution de l'arène** | Chaque jour | Chaque semaine | Chaque mois | Quand le régime de marché change |

**À vous :** composez **votre** configuration en donnant une lettre par ligne, par exemple `1A 2C 3A...`. Ensuite, composez une **deuxième configuration qui vous paraît absurde**, et dites-moi ce qu'elle aurait d'intéressant malgré tout.

> **Propriétaire :** 1A 2A 3A 4B 5B 6B
>
> par fois , plusieurs possiblité: ex, 5A & 5B & 5C

**Coach :**

Votre configuration : **1A** LLM éleveur, **2A** minutes, **3A** spot, **4B** top 20, **5B** ML FreqAI, **6B** automatique plafonné à 200 EUR. Vous n'avez pas choisi de rythme d'évolution de l'arène (ligne 7). On y reviendra.

**Sur les options multiples :** c'est une bonne idée, et on peut aller plus loin. Une ligne à plusieurs options peut devenir une **dimension de la population**. Chaque agent de l'arène porte alors sa propre combinaison, par exemple un agent en règles + minutes et un autre en ML + heures. L'arène explore ainsi elle-même le tableau morphologique, et l'AI-Engine découvre quelles combinaisons gagnent. Vos 10 000 agents ne testent plus seulement 100 stratégies x 100 réglages, mais des plateformes entières.

**Mais il y a une tension dans votre configuration.** Elle combine un horizon en **minutes**, du **spot** et **200 EUR**. Chaque aller-retour coûte des frais, souvent de l'ordre de 0,1 à 0,2 % ; c'est un ordre de grandeur, les vrais frais dépendent de l'exchange. En trading à la minute, les mouvements visés sont souvent à peine plus grands que ces frais. C'est le terrain où les bots perdent le plus souvent, face à des acteurs professionnels bien plus rapides.

**À vous :** comment dénoueriez-vous cette tension **sans renoncer aux minutes** ? Trouvez au moins deux idées.

> **Propriétaire :** dans l'app les fee sont à 0 avec RevolutX non?

Le coach a vérifié dans le code et sur le web.

> **Détail de la recherche**
>
> **Frais Revolut X (page officielle).** Base : 0 % maker, 0,09 % taker. Paliers de taker selon le volume sur 30 jours : 0,08 % à partir de 100 000 USD, 0,06 % à 1 M, 0,04 % à 10 M, 0,03 % à 50 M, 0 % à 100 M. Maker à 0 % dès le palier 10 000 USD. Nouveaux utilisateurs : 0 % maker et taker pendant les 30 premiers jours. Programme market maker pour les clients professionnels au-delà de 5 % du volume maker. La page "business" dit que le taux ne dépend pas du volume, ce qui contredit le tableau officiel.
>
> **Dans le code.** `backend/app/strategies/autobot.py` et `spot_advisor.py` : `taker_fee = 0.0009`, `maker_fee = 0.0` ; `autobot.py` applique le maker quand `use_limit_orders` est actif. `backend/app/revolutx/execution.py` : `TAKER_FEE = 0.0009`, ordres post-only au meilleur prix (maker, 0 % de frais, peuvent ne pas s'exécuter). `strategies/funding_arb.py` utilise d'autres frais (Bybit) : maker 0,02 %, taker 0,055 %.

**Coach :**

Pas tout à fait : les frais ne sont à 0 % que si l'agent passe des ordres limite. C'est le cas dans l'app comme chez Revolut X.

| Type d'ordre | Frais Revolut X (palier de base) | Dans votre code |
|---|---|---|
| **Ordre limite "maker"** (posé dans le carnet et qui attend preneur) | **0 %** | `autobot.py` applique `maker_fee = 0.0` quand `use_limit_orders` est actif. `revolutx/execution.py` envoie des ordres limite *post-only*, qui sont annulés plutôt que de payer des frais. |
| **Ordre au marché "taker"** (exécuté immédiatement) | **0,09 %** | `TAKER_FEE = 0.0009` dans `revolutx/execution.py` |

Revolut annonce aussi 0 % sur tout pendant les 30 premiers jours, puis des paliers dégressifs selon le volume.

C'est donc **votre première solution à la tension** : un agent qui travaille à la minute et ne passe *que* des ordres limite. Les frais disparaissent, mais trois coûts restent même à 0 % :

1. **Le spread** : l'écart entre le meilleur prix acheteur et le meilleur prix vendeur.
2. **Les ordres non exécutés** : l'occasion manquée quand le prix part sans vous.
3. **La sélection adverse** : un ordre limite se remplit surtout quand le prix va contre vous. Vous achetez parce que quelqu'un vend en masse.

Votre arène peut les mesurer. Il faut seulement que le backtest simule honnêtement les ordres limite, y compris ceux qui ne se remplissent pas.

**À vous, pour compléter votre configuration :** à quel rythme l'AI-Engine fait-il évoluer l'arène (ligne 7) ? Pour des agents qui tradent à la minute, une évolution chaque mois vous paraît-elle trop lente, ou au contraire une évolution chaque jour trop nerveuse ? Pourquoi ?

> **Propriétaire :** rythme: Chaque jour

## Partie 4 : Failure Analysis, et le pipeline en trois étages

**Coach :**

C'est noté : l'arène évolue **chaque jour**. Votre configuration est complète :

> **1A** LLM éleveur, **2A** minutes, **3A** spot, **4B** top 20, **5B** ML FreqAI, **6B** auto plafonné à 200 EUR, **7A** évolution quotidienne

Un garde-fou à ajouter : l'arène évolue tous les jours, mais chaque agent est **jugé sur une fenêtre glissante longue**, par exemple les 90 derniers jours, plus le coffre-fort. Sinon, l'AI-Engine récompenserait chaque matin les agents chanceux de la veille.

On dissèque de vrais échecs pour en tirer des protections. Voici trois cas documentés :

1. **Alpha Arena (fin 2025).** On a donné 10 000 USD réels à GPT-5, avec une décision à chaque trade. Il a perdu environ **63 % en deux semaines**, pendant que Qwen gagnait 22 % avec le même prompt. Les modèles différaient énormément par leur nombre de trades, de quelques centaines à plus de mille.
2. **AiXBT (mars 2025).** Un agent IA crypto avait le droit de déplacer des fonds. Des attaquants l'ont amené à envoyer **55 ETH, environ 106 000 USD**, en lui injectant des messages.
3. **Knight Capital (2012, hors crypto, mais c'est le cas d'école).** Un vieux code s'est réactivé par erreur lors d'un déploiement. Le robot a passé des ordres en rafale et perdu **440 millions de dollars en 45 minutes**, sans que personne ne puisse l'arrêter à temps.

**À vous :** pour chacun de ces trois échecs, quelle protection précise votre plateforme doit-elle avoir pour qu'il ne puisse **pas** lui arriver ? Une ligne par cas suffit.

> **Propriétaire :** avant cela:
> on doit etre d'accord qu'il y a trois phases :
> - test des strats sur les données historique => choix de meilleurs
> - selectonne les meilleurs et les tester sur le fake engine
> - selectionne les meilleurs et les mettre sur le real
>
> du coup, le rythme n'est pas le meme

**Coach :**

D'accord, et c'est la pièce qui manquait. Vous venez de dessiner un **pipeline à trois étages** :

```
1. Historique  --meilleurs-->  2. Fake Engine  --meilleurs-->  3. Réel (200 EUR)
   (passé, rapide, gratuit)       (présent, sans risque)          (présent, argent réel)
```

Chaque étage a son propre rythme, imposé par sa nature :
- **1. Historique :** un backtest prend des minutes, on peut le relancer souvent.
- **2. Fake Engine :** il avance au rythme du vrai marché, il faut attendre que les trades s'accumulent.
- **3. Réel :** chaque changement coûte de l'argent, il faut le moins de mouvements possible.

Je propose une règle de passage entre les étages, l'**asymétrie** : **on monte lentement, on descend instantanément.**
- Pour passer d'un étage au suivant, il faut réunir les critères **et** une durée minimale.
- Un agent en réel qui franchit un seuil de perte redescend aussitôt au Fake Engine, sans attendre la prochaine revue.

**À vous :** donnez un rythme à chaque étage. Combien de temps un agent doit-il rester au **Fake Engine** avant d'avoir le droit de toucher l'argent réel ? Combien de trades vous faudrait-il voir pour lui faire confiance ?

> **Propriétaire :** je ne sais pas, tu propose quoi?

**Coach :**

Voici ma proposition. Ce sont des **valeurs de départ à calibrer**, pas des vérités :

| Étage | Rythme | Règle de passage à l'étage suivant |
|---|---|---|
| **1. Historique** | Backtest **chaque nuit**, sur les 90 derniers jours | Le **top 50** passe au Fake Engine |
| **2. Fake Engine** | Suivi en continu, **décision de promotion une fois par semaine** | Au moins **14 jours** *et* **100 trades**, plus un **test de dégradation** |
| **3. Réel** | **Une promotion par semaine au maximum** | **3 agents au plus** se partagent les 200 EUR, et un agent qui franchit son seuil de perte redescend **immédiatement** au Fake Engine |

**Pourquoi 14 jours et 100 trades ?**
- **100 trades** : en dessous, gains et pertes restent indiscernables du hasard. À la minute, un agent actif y arrive en quelques jours.
- **14 jours** : il faut aussi voir passer plusieurs humeurs du marché (week-ends, annonces, journées calmes). 100 trades faits en une seule après-midi agitée ne prouvent rien.

**Le test de dégradation** est le plus précieux. Un agent qui faisait +10 % en backtest doit garder au moins la moitié de cette performance en Fake Engine. S'il s'effondre, c'est qu'il avait appris le passé par coeur au lieu de comprendre le marché, ce qu'on appelle du surapprentissage. C'est votre meilleur détecteur de faux gagnants.

**À vous, cas 1 :** dans **Alpha Arena**, GPT-5 a perdu 63 % en deux semaines avec 10 000 USD réels. À quel étage votre pipeline l'aurait-il arrêté, et grâce à quelle règle ?

> **Propriétaire :**
> - 14 jours, c trop => 5 jours
>
> Je crois que j'ai pas mal d'element.
> Fais-moi un .md avec tout ce qu'on a dit, discuté, decidé ensemble

La question sur les protections face aux trois échecs est restée sans réponse : la Failure Analysis est inachevée.

## Partie 5 : Clôture

**Coach :**

C'est noté : 5 jours minimum en Fake Engine. Le seuil de 100 trades reste, et c'est lui, avec le test de dégradation, qui apporte la preuve, plus que la durée.

Voici les quatre liens que je vois entre vos idées :

1. **Arène, coffre-fort, agents témoins et pipeline à trois étages forment une seule machine anti-hasard.** Elle aurait arrêté le GPT-5 d'Alpha Arena avant qu'il touche l'argent réel.
2. **L'AI-Engine reste un "éleveur" et ne déplace jamais de fonds.** Toute la famille d'échecs AiXBT et Bankr, des LLM qui avaient la main sur l'argent, est neutralisée par conception.
3. **Trader à la minute avec des ordres maker à 0 % ne tient que si le backtest simule honnêtement les ordres limite non exécutés.** Sinon, l'étage historique promeut de faux gagnants.
4. **Points encore ouverts :** les seuils chiffrés (drawdown maximal, poids du score) ; les protections face aux trois échecs ; la Disney Method, qu'on n'a pas jouée.

> **Propriétaire :**
> - pas de "récapitulatif" il me faut tout ce qu'on a dit.
> - Transformer ce document en tâches dans tasks/, avec une ADR dans docs/decisions.md
> - construit le plan d'implementation, qui integre se systeme comme 4 systeme dans notre plateforme à coté de "Revolut X","AutoCryptoBot" et "Fake Engine".
> - ce system doit etre seperaé coté interface aux autres systeme

Suite donnée : ce compte rendu intégral ; ADR-031 dans `docs/decisions.md` ; plan `docs/04-plan-ai-arena.md` ; tâches `tasks/10-ai-arena.md`.

## Annexe A : décisions prises

| # | Décision | Origine |
|---|---|---|
| 1 | La règle "aucun LLM dans la boucle de décision d'achat/vente" est retirée de `CLAUDE.md` : les LLM peuvent décider | Propriétaire |
| 2 | Le brainstorming s'appuie sur de la recherche web | Propriétaire |
| 3 | Session en chat, techniques choisies par le coach, session isolée | Propriétaire |
| 4 | Mode Creative Partner ; lot Mind Mapping, Morphological Analysis, Failure Analysis, Disney Method | Coach (délégation du propriétaire) |
| 5 | Base : un historique de données de trading | Propriétaire |
| 6 | Arène de 10 000 agents = 100 stratégies x 100 paramétrages, pouvant utiliser des modèles ML préconstruits | Propriétaire |
| 7 | Tout tester sur l'historique en cachant les résultats aux agents, mesurer gain/perte, tuer les perdants, garder les gagnants | Propriétaire |
| 8 | Coffre-fort temporel puis passage obligatoire au Fake Engine avant le réel | Coach, intégré au pipeline du propriétaire |
| 9 | Rôle de l'AI-Engine : surveiller, juger, paramétrer, inventer des variations de paramètres selon les résultats | Propriétaire |
| 10 | Les six critères de jugement sont tous utilisés (drawdown, régularité, échantillon, robustesse, tenue par régime, gain net) | Propriétaire |
| 11 | Jugement en deux étages : éliminatoires puis score de classement | Coach (proposition, non contestée) |
| 12 | Si 0 survivant : garder le top 10, le classement existe toujours | Propriétaire |
| 13 | Agents témoins "ne rien faire" et "acheter et garder du BTC" ; capital réel en cash si personne ne les bat | Coach (proposition, non contestée) |
| 14 | Données : les six familles (marché, dérivés, on-chain, sentiment, macro, état du compte) | Propriétaire |
| 15 | Configuration 1A 2A 3A 4B 5B 6B 7A | Propriétaire |
| 16 | Plusieurs options par paramètre possibles ; elles deviennent des dimensions de la population | Propriétaire, prolongé par le coach |
| 17 | Frais : ordres limite maker à 0 % sur Revolut X | Propriétaire (vérifié par le coach) |
| 18 | Pipeline en trois étages : historique, Fake Engine, réel, chacun avec son rythme | Propriétaire |
| 19 | Asymétrie : monter lentement, redescendre instantanément | Coach (proposition, non contestée) |
| 20 | Étage 1 : backtest chaque nuit sur 90 jours, top 50 promu | Coach (à la demande du propriétaire) |
| 21 | Étage 2 : **5 jours** minimum (au lieu de 14) et 100 trades, test de dégradation, promotion hebdomadaire | Propriétaire pour les 5 jours, coach pour le reste |
| 22 | Étage 3 : une promotion par semaine au plus, 3 agents au plus sur les 200 EUR, rétrogradation immédiate | Coach (à la demande du propriétaire) |

## Annexe B : questions ouvertes

- Seuils chiffrés : drawdown maximal, nombre minimal de trades à l'étage 1, poids du score de classement, seuil de perte de rétrogradation en réel.
- Protections face aux trois échecs (Alpha Arena, AiXBT, Knight Capital) : question posée, sans réponse.
- Disney Method (rêveur, réaliste, critique) : prévue, non jouée.
- Configuration "absurde" de l'analyse morphologique : demandée, non explorée.
- Budget de l'étage 3 : propre à l'arène ou partagé avec AutoCryptoBot.

## Annexe C : sources

- [Terabyte Triangle, AI-Driven Crypto Quant in 2026](https://terabytetriangle.com/en/tutorial/ai-driven-quant-strategies-2026.html)
- [Dysnix, Autonomous Crypto Trading with AI Agents](https://dysnix.com/blog/ai-agents-for-crypto-trading)
- [arXiv, LLM-Powered Multi-Agent System for Crypto Portfolio Management](https://arxiv.org/html/2501.00826v3)
- [KuCoin, AI Agents vs LLMs 2026](https://www.kucoin.com/blog/ai-agents-vs-llms-crypto-analysis-market-2026)
- [Protos, LLM crypto trading contest](https://protos.com/llm-crypto-trading-contest-finds-llms-cant-trade-crypto)
- [Benzinga, ChatGPT lost 63%](https://benzinga.com/crypto/cryptocurrency/25/11/48651974/chatgpt-lost-63-trying-to-trade-crypto-but-one-china-ai-made-a-healthy-profit)
- [Forklog, four out of six AI models suffer losses](https://forklog.com/en/four-out-of-six-ai-models-suffer-losses-in-trading-tournament/)
- [TradingAgents, arXiv 2412.20138](https://arxiv.org/html/2412.20138v4)
- [Hugging Face, discussion TradingAgents](https://huggingface.co/papers/2412.20138)
- [dev.to, Six Crypto AI Agent Heists](https://dev.to/ppcvote/six-crypto-ai-agent-heists-what-static-prompt-analysis-catches-what-it-doesnt-45fg)
- [Cointelegraph, Grok/Bankr prompt injection](https://cointelegraph.com/news/grok-bankr-wallet-free-nft-prompt-injection)
- [PointGuard AI, AI Trading Bot Manipulated](https://www.pointguardai.com/ai-security-incidents/ai-trading-bot-manipulated-into-six-figure-loss)
- [KuCoin, étude sur l'injection de prompt](https://www.kucoin.com/news/flash/study-reveals-ai-trading-agents-vulnerable-to-prompt-injection-attacks)
- [Kronos, arXiv 2508.02739](https://arxiv.org/pdf/2508.02739)
- [TIME benchmark, arXiv 2602.12147](https://arxiv.org/pdf/2602.12147)
- [FinCast, arXiv 2508.19609](https://arxiv.org/pdf/2508.19609)
- [Re(Visiting) Time Series Foundation Models in Finance](https://arxiv.org/html/2511.18578v1)
- [ProbFM, arXiv 2601.10591](https://arxiv.org/html/2601.10591)
- [FreqAI, documentation](https://www.freqtrade.io/en/joss_v3/freqai/)
- [Running FreqAI](https://www.freqtrade.io/en/joss_v2/freqai-running/)
- [ElKulako/cryptobert](https://huggingface.co/ElKulako/cryptobert)
- [kk08/CryptoBERT](https://huggingface.co/kk08/CryptoBERT)
- [Kosmosas/BERT-bitcoin-sentiment](https://huggingface.co/Kosmosas/BERT-bitcoin-sentiment)
- [BitMEX, Funding Mean Reversions 2018](https://www.bitmex.com/blog/funding-mean-reversions-2018)
- [Harbourfront Quant, Crypto Market Arbitrage](https://harbourfrontquant.substack.com/p/crypto-market-arbitrage-profitability)
- [Mudrex, stratégies futures](https://mudrex.com/learn/advanced-crypto-futures-trading-strategies)
- [daytrading.com, Crypto Trading Strategies](https://www.daytrading.com/crypto-trading-strategies)
- [Revolut, Crypto exchange fees](https://www.revolut.com/legal/crypto-exchange-fees/)
- [Revolut X](https://revolut.com/business/revolut-x/)
- [Bitcompare, Revolut crypto review](https://bitcompare.net/post/revolut-crypto-review)


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
