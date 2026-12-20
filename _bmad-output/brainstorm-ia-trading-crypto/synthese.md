# Brainstorming : l'IA (LLM, agents) dans le trading crypto

## 1. En-tête

| Élément | Valeur |
|---|---|
| Sujet | Comment l'IA (LLM, agents) est utilisée dans le trading crypto |
| Objectif | Comprendre le paysage pour construire une plateforme de trading IA (Maz CryptoBot) |
| Dates | 2026-11-01 au 2026-11-02 (dernière mise à jour du journal : 2026-11-02, 00:33) |
| Mode | Creative Partner (coach et le propriétaire construisent ensemble) |
| Format | Session en chat, techniques choisies par le coach, session isolée (rattachée à aucune initiative) |
| Techniques jouées | Mind Mapping, Morphological Analysis, Failure Analysis (entamée, inachevée) |
| Technique prévue, non jouée | Disney Method |
| Statut | Terminé (le propriétaire a estimé avoir assez d'éléments et a demandé cette synthèse) |

### Cadrage posé en début de session (par le propriétaire)

- **Les LLM peuvent décider.** Le propriétaire a retiré de `CLAUDE.md` la règle « aucun LLM dans la boucle de décision achat/vente ». Le brainstorming part donc du principe qu'un LLM peut participer à la décision.
- **Le brainstorming s'appuie sur de la recherche web**, pas seulement sur des intuitions.

### Vocabulaire du projet utilisé dans ce document

- **Fake Engine** : le portefeuille de paper trading (anciennement « Portefeuille Paper »), qui trade en conditions de marché réelles sans argent réel.
- **AutoCryptoBot** : le bot qui trade de l'argent réel, avec un budget plafonné à 200 EUR.
- **Revolut X** : le compte d'exchange réel.
- **Freqtrade / FreqAI** : moteur déjà présent dans la stack du projet ; FreqAI est sa brique d'apprentissage automatique.

---

## 2. Ce que dit la recherche (état de l'art)

Tous les points de cette section sont des résultats de recherche web présentés par le coach pendant la phase Mind Mapping.

### 2.1 Architecture dominante en 2026 : l'hybride

L'architecture qui domine combine trois couches :

1. **ML rapide** pour produire les signaux ;
2. **LLM** pour les décisions de haut niveau ;
3. **Règles déterministes** pour les limites de risque.

### 2.2 Alpha Arena, saison 1 (Nof1)

- Période : octobre à novembre 2025, environ 2 semaines.
- 6 LLM, 10 000 USD chacun.
- Résultats : Qwen3-Max +22 %, DeepSeek +5 %, GPT-5 environ -63 %. **4 modèles sur 6 en perte.**
- **Réserve** : le fondateur lui-même indique que les résultats sont possiblement dus à la chance.

### 2.3 TradingAgents (UCLA / MIT)

- Simule une firme de trading complète : analystes (fondamental, sentiment, technique), chercheurs « bull » contre « bear » qui débattent, un trader, une équipe risque, un fund manager.
- **Réserves** : résultats en backtest seulement ; biais de lookahead (fuite d'information future) possible.

### 2.4 Échecs réels d'agents IA

- Cas cités : **AiXBT** (55 ETH perdus), **Grok / Bankr**, **ElizaOS** (injection dans la mémoire de l'agent).
- Point commun : des agents ayant une **autorité non bornée pour déplacer des fonds**.
- **Constat** : il n'existe aucune défense fiable contre la prompt injection.

### 2.5 Outils publiés par les exchanges pour les agents

- Kraken CLI : 134 commandes.
- Binance : « agent skills » (mars 2026).

### 2.6 Modèles ML prêts à l'emploi (question du propriétaire : « existe-t-il des modèles ML déjà construits réutilisables ? »)

| Famille | Modèles | Ce qu'on en sait | Réserve |
|---|---|---|---|
| Modèles de fondation pour séries temporelles | Chronos-2, TimesFM, Moirai, Kronos (spécialisé finance) | Prévision de séries sans entraînement dédié | Sur rendements journaliers : directionnel autour de 51 %, R² hors échantillon négatif. **Faibles utilisés seuls.** |
| FreqAI (déjà dans Freqtrade du projet) | LightGBM, XGBoost, CatBoost | Entraîne un modèle par paire, avec réentraînement périodique | Apprentissage par renforcement (RL) non confirmé en natif |
| Sentiment crypto (Hugging Face) | ElKulako/cryptobert | Classe bearish / neutral / bullish, entraîné sur posts sociaux | |
| Sentiment crypto (Hugging Face) | kk08/CryptoBERT | Base FinBERT, orienté news | |

### 2.7 Stratégies de trading crypto connues (question du propriétaire : « quelles sont les stratégies connues ? »)

- Suivi de tendance
- Momentum (horizon 1 à 4 semaines)
- Mean reversion (retour à la moyenne)
- Breakout (cassure)
- Grid trading
- DCA (achat périodique)
- Funding rate arbitrage / basis
- Arbitrage inter-exchanges
- Market making
- Pairs trading

**Réserve** : les preuves publiques sont surtout anecdotiques, et les frais et le slippage sont souvent ignorés.

### 2.8 Frais Revolut X (vérifiés pendant la Morphological Analysis)

- **0 % maker**, **0,09 % taker** (palier de base).
- **0 % maker et taker** pendant les 30 premiers jours.
- Vérifié dans le code du projet : l'autobot et `revolutx/execution.py` appliquent 0 % sur un ordre limite post-only, et 0,09 % sur un ordre au marché.

---

## 3. La vision construite

Construite pendant le Mind Mapping, majoritairement à partir des idées du propriétaire, consolidée par le coach.

### 3.1 Fondation : les données historiques

- Constituer un **historique de données de trading** comme base de tout (idée du propriétaire).

### 3.2 L'arène de 10 000 agents

- **Population de 10 000 agents = 100 stratégies x 100 paramétrages** (idée du propriétaire).
- Un agent peut s'appuyer sur des **modèles ML préconstruits** (idée du propriétaire).
- **Tout tester sur l'historique en cachant les résultats aux agents**, pour éviter toute fuite d'information (idée du propriétaire).
- **Mesurer le gain ou la perte** de chaque agent (idée du propriétaire).
- **Sélection darwinienne** : tuer les stratégies et paramétrages perdants, garder les gagnants (idée du propriétaire).

### 3.3 Le piège du test multiple et le coffre-fort

- **Piège signalé par le coach** : tester 10 000 configurations sur le même historique garantit des gagnants par pur hasard (problème du test multiple). Il faut un coffre-fort hors échantillon et un **Sharpe déflaté** (corrigé du nombre d'essais).
- **Coffre-fort temporel** (proposition du coach) : une période d'historique jamais vue, ouverte **une seule fois** pour juger les survivants. Ensuite, passage obligatoire en Fake Engine (paper en conditions réelles) avant le réel.

### 3.4 Le rôle de l'AI-Engine

- L'**AI-Engine** est un LLM qui (idée du propriétaire) :
  - surveille les agents ;
  - les juge ;
  - les paramètre ;
  - invente de nouvelles variations de paramètres selon les résultats.
- En synthèse, c'est un **« éleveur » de l'arène** : il surveille, juge et fait muter, mais **ne déplace jamais de fonds** (voir section 9).

### 3.5 Les critères de jugement

Le propriétaire était bloqué sur le choix des critères et a demandé de l'aide. Le coach a proposé six critères :

| # | Critère | Ce qu'il mesure |
|---|---|---|
| 1 | Drawdown maximal | La pire chute depuis un sommet |
| 2 | Régularité | Sharpe ; gain réparti sur beaucoup de trades plutôt que sur 1 ou 2 coups de chance |
| 3 | Taille d'échantillon | Nombre de trades suffisant pour être statistiquement crédible |
| 4 | Robustesse aux paramètres voisins | Un plateau de performance plutôt qu'un pic isolé |
| 5 | Tenue par régime de marché | Comportement en marché haussier, baissier, en range |
| 6 | Gain net et capacité | Gain après frais et slippage réels ; la stratégie marche-t-elle encore avec plus de capital |

- **Décision du propriétaire** : les six critères sont tous utilisés par l'AI-Engine.
- **Deux étages de jugement** (proposition du coach) :
  1. **Filtres éliminatoires** : échantillon minimal, drawdown maximal, gain net > 0.
  2. **Score de classement** : régularité, robustesse des paramètres, tenue par régime.

### 3.6 Agents témoins et comportement à 0 survivant

- **Si 0 survivant** : garder quand même les 10 meilleurs, car les tests historiques donnent toujours un classement des stratégies (idée du propriétaire).
- **Agents témoins dans l'arène** (proposition du coach) :
  - « ne rien faire » (rester en cash) ;
  - « buy and hold BTC ».
  - Tout agent qui fait moins bien que les témoins est éliminé.
- **Synthèse des deux idées** (proposition du coach) : si 0 survivant, le top 10 continue en Fake Engine, **mais le capital réel reste en cash**.

### 3.7 Ce dont un agent a besoin pour trader

Question du propriétaire. Réponse du coach : six familles de données, plus des règles et paramètres, plus un accès à l'exécution.

| Famille | Contenu |
|---|---|
| Marché | OHLCV, carnet d'ordres |
| Dérivés | Funding, open interest, liquidations |
| On-chain | Flux vers et depuis les exchanges, whales, stablecoins, déblocages de tokens (unlocks) |
| Sentiment / news | Réseaux sociaux, actualités |
| Macro | DXY, taux, actions, ETF |
| État du compte | Solde, positions, ordres |

- **Décision du propriétaire** : on garde les six familles, sans source exotique.

---

## 4. La configuration retenue (Morphological Analysis)

### 4.1 Grille morphologique

Le journal de session ne conserve que les options choisies, pas la liste complète des options alternatives présentées pour chaque paramètre. La grille ci-dessous reprend donc les choix, avec leur code.

| # | Paramètre | Choix retenu | Code |
|---|---|---|---|
| 1 | Rôle du LLM | LLM éleveur de l'arène (AI-Engine) | 1A |
| 2 | Horizon de trading | Minutes | 2A |
| 3 | Marché | Spot seul | 3A |
| 4 | Univers d'actifs | Top 20 | 4B |
| 5 | Source du signal | Signal ML FreqAI | 5B |
| 6 | Autonomie d'exécution | Automatique, plafonné à 200 EUR (cadre d'AutoCryptoBot) | 6B |
| 7 | Rythme d'évolution de l'arène | Chaque jour | 7A |

- **Première configuration (idée du propriétaire)** : 1A 2A 3A 4B 5B 6B, rythme d'évolution laissé ouvert.
- **Décision du propriétaire** : rythme quotidien (7A). Configuration complète : **1A 2A 3A 4B 5B 6B 7A**.
- **Garde-fou sur le rythme** (proposition du coach) : l'évolution est quotidienne, mais le jugement se fait sur une **fenêtre glissante longue** (par exemple 90 jours) plus le coffre-fort, pour ne pas suivre le bruit d'une seule journée.

### 4.2 Plusieurs options à la fois : la grille devient une dimension de la population

- **Idée du propriétaire** : plusieurs options par paramètre peuvent coexister (exemple : signal = règles + ML + modèle de fondation).
- **Proposition du coach** : les lignes multi-options deviennent des **dimensions de la population**. Chaque agent de l'arène porte sa propre combinaison ; l'arène explore elle-même la grille morphologique au lieu qu'on choisisse une seule case à la main.

---

## 5. Le pipeline en trois étages

### 5.1 Principe

- **Pipeline en trois phases** (idée du propriétaire) :
  1. Test des stratégies sur l'historique, choix des meilleures ;
  2. Les meilleures sont testées sur le Fake Engine ;
  3. Les meilleures du Fake Engine passent en réel.
- **Chaque phase a son propre rythme** (constat du propriétaire) : le rythme quotidien ne vaut pas pour toutes. Le propriétaire a ensuite demandé une proposition de rythmes par étage.
- **Asymétrie promotion / rétrogradation** (proposition du coach) : monter lentement (historique, puis Fake, puis réel, sur critères et durée minimale), redescendre instantanément (un seuil franchi en réel = retour immédiat au Fake).

### 5.2 Rythmes et règles de passage

| Étage | Où | Rythme | Règle de passage |
|---|---|---|---|
| 1 | Historique (backtest) | Chaque nuit, sur fenêtre glissante de 90 jours | Le top 50 est promu au Fake Engine |
| 2 | Fake Engine (paper live) | Décision de promotion une fois par semaine | **Minimum 5 jours ET 100 trades**, plus le test de dégradation |
| 3 | Réel (AutoCryptoBot, 200 EUR) | Au plus 1 promotion par semaine | 3 agents maximum se partagent les 200 EUR ; rétrogradation immédiate sur seuil de perte |

Origine : rythmes des étages 1, 2 et 3 proposés par le coach ; durée minimale de l'étage 2 fixée par le propriétaire.

### 5.3 Durée minimale en Fake Engine : décision finale

- Le coach avait proposé **14 jours** minimum ET 100 trades.
- **Décision du propriétaire : 5 jours minimum au lieu de 14**, jugé trop long. La condition des **100 trades** reste.
- **Décision finale : 5 jours minimum ET 100 trades en Fake Engine.**
- Conséquence relevée en synthèse : avec 5 jours, ce sont le seuil de 100 trades et le test de dégradation qui portent la preuve, pas la durée.

### 5.4 Test de dégradation

- Proposition du coach : en Fake Engine, un agent doit **conserver au moins la moitié de sa performance de backtest**. Sinon, sa performance historique venait du surapprentissage.

---

## 6. La tension frais / minutes et sa résolution partielle

### 6.1 Le problème (signalé par le coach)

- Horizon minutes + spot + 200 EUR : les frais aller-retour (de l'ordre de 0,1 à 0,2 %) mangent l'avantage.
- Un scalping rentable exige un **edge par trade supérieur aux frais**.

### 6.2 La résolution proposée (idée du propriétaire)

- Utiliser les **frais à 0 % de Revolut X sur les ordres limite maker**.
- Vérifié par le coach : 0 % maker, 0,09 % taker (base), 0 % maker et taker les 30 premiers jours ; le code du projet applique déjà 0 % en limite post-only et 0,09 % au marché.

### 6.3 Ce qui reste comme coûts, même à 0 % maker (signalé par le coach)

- **Le spread** ;
- **Les ordres limite non exécutés** (opportunités manquées) ;
- **La sélection adverse** : l'ordre limite se remplit surtout quand le prix part contre soi.

### 6.4 Condition pour que la configuration tienne

- La combinaison minutes + maker 0 % ne tient que si **l'étage historique simule honnêtement** les ordres limite non exécutés et la sélection adverse. Sinon, l'étage 1 promeut de faux gagnants.

---

## 7. Analyse des échecs (Failure Analysis, entamée)

Trois cas ont été présentés :

| Cas | Ce qui s'est passé | Leçon pour Maz CryptoBot |
|---|---|---|
| Alpha Arena, GPT-5 | Environ -63 % en 2 semaines de trading réel, sur 10 000 USD | Un modèle prometteur peut s'effondrer en réel ; la sélection doit filtrer avant l'argent réel |
| AiXBT | 55 ETH perdus ; agent avec autorité non bornée sur les fonds | Un LLM ne doit pas pouvoir déplacer des fonds librement ; pas de défense fiable contre la prompt injection |
| Knight Capital (2012) | Un ancien code réactivé lors d'un déploiement ; environ 440 M USD perdus en 45 minutes | Un déploiement peut réveiller un comportement oublié ; la vitesse d'automatisation amplifie la perte |

**Statut** : la Failure Analysis est restée inachevée. **Les protections correspondant à ces trois cas n'ont pas encore été définies.**

---

## 8. Décisions prises

| # | Décision | Origine |
|---|---|---|
| 1 | Les LLM peuvent décider : la règle « aucun LLM dans la boucle de décision » a été retirée de `CLAUDE.md` | Propriétaire (direction) |
| 2 | Le brainstorming s'appuie sur de la recherche web | Propriétaire (direction) |
| 3 | Session en chat, techniques choisies par le coach, session isolée | Propriétaire |
| 4 | Mode Creative Partner ; lot de techniques : Mind Mapping, Morphological Analysis, Failure Analysis, Disney Method | Proposition du coach, acceptée |
| 5 | Les six critères (drawdown, régularité, échantillon, robustesse des paramètres, tenue par régime, gain net) sont tous utilisés par l'AI-Engine | Proposés par le coach, décision du propriétaire |
| 6 | Jugement en deux étages : filtres éliminatoires puis score de classement | Proposition du coach, retenue |
| 7 | Si 0 survivant : le top 10 continue (en Fake Engine), le capital réel reste en cash | Idée du propriétaire, complétée par le coach |
| 8 | Agents témoins « cash » et « buy and hold BTC » ; tout agent sous les témoins est éliminé | Proposition du coach, retenue |
| 9 | Données : les six familles (marché, dérivés, on-chain, sentiment, macro, état du compte), sans source exotique | Propriétaire |
| 10 | Configuration : 1A 2A 3A 4B 5B 6B 7A (LLM éleveur, minutes, spot, top 20, ML FreqAI, auto plafonné 200 EUR, évolution quotidienne) | Propriétaire |
| 11 | Les paramètres multi-options deviennent des dimensions de la population de l'arène | Idée du propriétaire, formalisée par le coach |
| 12 | Frais en minutes : ordres limite maker à 0 % sur Revolut X | Idée du propriétaire, vérifiée par le coach |
| 13 | Pipeline en trois étages : historique, Fake Engine, réel | Propriétaire |
| 14 | Asymétrie : promotion lente, rétrogradation instantanée | Proposition du coach, retenue |
| 15 | Rythmes par étage : backtest nocturne sur 90 jours avec top 50 promu ; promotion hebdomadaire depuis le Fake ; en réel 1 promotion par semaine au plus, 3 agents maximum sur les 200 EUR | Proposition du coach, sur demande du propriétaire |
| 16 | **Fake Engine : 5 jours minimum (au lieu de 14) ET 100 trades** | Propriétaire (remplace la proposition du coach) |
| 17 | Test de dégradation : garder au moins la moitié de la performance de backtest en Fake | Proposition du coach |

---

## 9. Synthèse

1. **Une seule machine anti-hasard.** L'arène, le coffre-fort, les agents témoins, le test de dégradation et le pipeline en trois étages forment un tout cohérent. Ce dispositif aurait bloqué le GPT-5 d'Alpha Arena avant l'argent réel.
2. **L'AI-Engine ne touche jamais aux fonds.** L'éleveur surveille, juge et fait muter, mais ne déplace jamais d'argent. Cela neutralise la classe d'échecs AiXBT / Bankr (LLM ayant autorité sur les fonds).
3. **Minutes + maker 0 % est conditionnel.** Cela ne tient que si l'étage historique simule honnêtement les ordres limite non exécutés et la sélection adverse ; sinon l'étage 1 promeut de faux gagnants.
4. **La preuve en Fake Engine vient des trades, pas du temps.** Avec 5 jours, ce sont le seuil de 100 trades et le test de dégradation qui portent la preuve, pas la durée.

---

## 10. Questions ouvertes et prochaines étapes

### Restent ouverts

- **Seuils chiffrés** à fixer :
  - drawdown maximal (filtre éliminatoire) ;
  - taille d'échantillon minimale pour l'étage historique ;
  - poids de chaque critère dans le score de classement ;
  - seuil de perte déclenchant la rétrogradation immédiate en réel.
- **Failure Analysis inachevée** : trois cas présentés (Alpha Arena GPT-5, AiXBT, Knight Capital), aucune protection définie pour l'instant.
- **Disney Method non jouée** (rêveur, réaliste, critique sur la configuration retenue).
- **Configuration absurde non explorée** dans la grille morphologique.

### Prochaines étapes suggérées par ces points ouverts

1. Reprendre la Failure Analysis et définir une protection par cas.
2. Chiffrer les seuils manquants.
3. Jouer la Disney Method sur la configuration 1A 2A 3A 4B 5B 6B 7A.
4. Explorer une configuration volontairement absurde de la grille pour vérifier qu'on n'a rien écarté trop vite.

---

## 11. Sources

- [AI-driven quant strategies 2026 (Terabyte Triangle)](https://terabytetriangle.com/en/tutorial/ai-driven-quant-strategies-2026.html)
- [AI agents for crypto trading (Dysnix)](https://dysnix.com/blog/ai-agents-for-crypto-trading)
- [arXiv 2501.00826](https://arxiv.org/html/2501.00826v3)
- [LLM crypto trading contest finds LLMs can't trade crypto (Protos)](https://protos.com/llm-crypto-trading-contest-finds-llms-cant-trade-crypto)
- [Four out of six AI models suffer losses in trading tournament (ForkLog)](https://forklog.com/en/four-out-of-six-ai-models-suffer-losses-in-trading-tournament/)
- [TradingAgents (arXiv 2412.20138)](https://arxiv.org/html/2412.20138v4)
- [Six crypto AI agent heists: what static prompt analysis catches (dev.to)](https://dev.to/ppcvote/six-crypto-ai-agent-heists-what-static-prompt-analysis-catches-what-it-doesnt-45fg)
- [Grok, Bankr wallet, free NFT prompt injection (Cointelegraph)](https://cointelegraph.com/news/grok-bankr-wallet-free-nft-prompt-injection)
- [Kronos (arXiv 2508.02739)](https://arxiv.org/pdf/2508.02739)
- [Re(Visiting) Time Series Foundation Models in Finance (arXiv 2511.18578)](https://arxiv.org/html/2511.18578v1)
- [TIME benchmark (arXiv 2602.12147)](https://arxiv.org/pdf/2602.12147)
- [FreqAI (documentation Freqtrade)](https://www.freqtrade.io/en/joss_v3/freqai/)
- [ElKulako/cryptobert (Hugging Face)](https://huggingface.co/ElKulako/cryptobert)
- [kk08/CryptoBERT (Hugging Face)](https://huggingface.co/kk08/CryptoBERT)
- [Funding mean reversions (BitMEX, 2018)](https://www.bitmex.com/blog/funding-mean-reversions-2018)
- [Frais Revolut X (Revolut)](https://www.revolut.com/legal/crypto-exchange-fees/)


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
