# AI Arena de A à Z

L'AI Arena est le quatrième système de Maz CryptoBot, une plateforme de trading crypto. Ce document explique ce qu'elle est et comment elle fonctionne, des données brutes jusqu'à l'argent réel.

---

## 1. L'idée en une phrase

Faire naître chaque nuit des centaines de stratégies de trading, les tester sans pitié sur un an d'historique minute, garder les rares qui tiennent, les faire évoluer, les remettre à l'épreuve en papier sur le marché présent, et seulement ensuite, peut-être, leur confier de l'argent réel.

C'est une **sélection naturelle de stratégies**, avec un juge conçu pour tuer les gagnants dus au hasard.

---

## 2. Sa place dans la plateforme

Maz CryptoBot regroupe quatre systèmes indépendants. L'AI Arena est une application à part entière, au même niveau que les trois autres.

```mermaid
flowchart LR
    U((Propriétaire)) --> S{Sélecteur d'applications}
    S --> R[Revolut X<br/>compte réel, ordres confirmés à la main]
    S --> A[AutoCryptoBot<br/>robot réel, budget plafonné à 200 EUR]
    S --> F[Fake Engine<br/>trading papier]
    S --> AR[AI Arena<br/>arène d'agents]
    AR -. lit .-> D[(Historique minute<br/>des cryptos)]
    AR -. lit .-> N[(Actualités crypto,<br/>taux de funding)]
    AR -. étage 3 : interrupteur du propriétaire .-> RX[Argent réel]
```

| Système | Rôle |
|---|---|
| Revolut X | le compte réel, chaque ordre confirmé par un humain |
| AutoCryptoBot | un robot qui trade réellement avec un budget plafonné |
| Fake Engine | des stratégies classiques testées en papier |
| **AI Arena** | une usine qui invente, teste et sélectionne des stratégies |

L'arène a ses propres écrans, ses propres données et sa propre mémoire. Elle ne touche à rien des trois autres systèmes.

---

## 3. Vue d'ensemble : le pipeline en trois étages

On monte **lentement** d'un étage à l'autre, on redescend **instantanément**.

```mermaid
flowchart TB
    subgraph E1[Étage 1 : historique, chaque nuit]
        P[Population<br/>5 000 agents, 10 tours] --> FP[Passe rapide<br/>tri grossier]
        FP -->|top 500| FN[Passe fine<br/>simulation réaliste]
        FN --> J{Juge}
        J -->|PROMOUVOIR| PR[Promus]
        J -->|MUTER| MU[Mutés : enfants la nuit suivante]
        J -->|TUER| K[Tués, jamais réintroduits]
        MU --> P
    end
    subgraph E2[Étage 2 : papier sur le marché présent]
        PA[Trading papier minute par minute<br/>1 000 USD virtuels par agent]
        RV{Revue du lundi}
        PA --> RV
    end
    subgraph E3[Étage 3 : argent réel, interrupteur éteint]
        LV[Trading réel<br/>3 agents max, budget plafonné]
    end
    PR -->|50 max par jour| PA
    RV -->|5 jours + assez de trades + test de dégradation| RFL[Prêt pour le réel]
    RFL -. signature du propriétaire requise .-> LV
    PA -->|perte trop forte, échec, 45 jours sans succès| DOWN[Rétrogradé, ne remonte jamais]
```

| Étage | Terrain | Rythme | Sortie |
|---|---|---|---|
| 1. Historique | 365 jours de bougies minute | chaque nuit, 10 tours de 5 000 agents | promus vers l'étage 2 |
| 2. Papier | marché présent, minute par minute | toutes les 5 min, revue le lundi | "prêt pour le réel" |
| 3. Réel | compte Revolut X | bloqué | aucun ordre tant que le propriétaire n'a pas signé |

---

## 4. Les données

```mermaid
flowchart LR
    B[Exchange Bybit<br/>données publiques] -->|12 mois récupérés une fois| ST[(Historique minute<br/>20 cryptos)]
    B -->|mise à jour toutes les 5 min| ST
    NW[(Actualités crypto)] -->|analyse de sentiment<br/>chaque heure| SG[(Signaux des modèles)]
    ST -->|prévisions des modèles| SG
    FU[(Taux de funding<br/>des contrats perpétuels)] --> EX[Signaux externes]
    SG --> EX
    ST --> MW[Fenêtre de marché alignée]
    EX --> MW
```

- **20 paires**, les 20 premières cryptos tradables sur Revolut X (BTC, ETH, SOL, XRP...).
- **12 mois de bougies d'une minute** par paire, soit environ 524 000 bougies.
- **Double horodatage** : chaque bougie garde l'instant qu'elle décrit et le moment où on l'a reçue, pour savoir exactement ce qui était connu à quel moment.
- Une fenêtre de 90 jours se lit en moins de 5 secondes.

---

## 5. Le zoo de modèles

On réutilise des modèles d'intelligence artificielle déjà entraînés par d'autres, plutôt que de tout réinventer. Les modèles **ne tradent pas** : ce sont des sources de signaux que les agents peuvent écouter, au même titre qu'un indicateur technique.

| Modèle | Ce qu'il produit | Origine |
|---|---|---|
| Kronos (mini, small) | prévision du prix à 15 min | entraîné sur des bougies crypto, téléchargé |
| Chronos (Bolt tiny, Bolt base, Chronos-2) | prévision du prix à 15 min | modèles généralistes de séries temporelles, téléchargés |
| CryptoBERT | sentiment des actualités | entraîné sur des messages crypto, téléchargé |
| LightGBM | prévision du prix à 15 min | entraîné par nous chaque nuit, un modèle par crypto |

```mermaid
flowchart TB
    M[Modèle du zoo] --> C{Date de fin<br/>d'entraînement}
    C -->|avant la date| F[Signal ignoré<br/>anti-triche]
    C -->|après la date| S[Signal lisible<br/>par les agents]
    S --> A1[Agent avec le modèle]
    S -. retiré .-> A2[Jumeau sans le modèle]
    A1 --> CMP{Écart de score}
    A2 --> CMP
    CMP -->|apport positif| KEEP[Modèle gardé]
    CMP -->|3 jours sans apport| RET[Modèle retiré]
```

Trois règles :
1. **Calcul une fois, lecture ensuite.** Les prévisions sont calculées toutes les 15 minutes sur toute l'année et stockées. Tester un agent ne fait que les relire.
2. **Anti-triche.** Un modèle n'est jamais utilisé sur une période qu'il a pu voir pendant son entraînement : il ne peut pas "prévoir" ce qu'il connaît déjà.
3. **Preuve d'apport.** Chaque agent qui écoute un modèle est rejoué sans lui (son jumeau). Si le modèle n'améliore rien pendant 3 jours mesurés de suite, il est retiré du zoo.

---

## 6. Un agent = un génome

Un agent est une stratégie décrite comme une recette, à partir d'un vocabulaire fixe de briques. Personne, pas même l'IA, n'écrit de programme : on assemble des briques, comme des Lego.

```mermaid
flowchart TB
    G[Génome] --> PAIRS[Cryptos tradées : 1 à 20]
    G --> ENTRY[Condition d'entrée]
    G --> EXIT[Condition de sortie, facultative]
    G --> RISK[Stop, prise de profit,<br/>durée max, taille de position]
    G --> ORD[Type d'ordre : limite sans frais<br/>ou au marché à 0,09 %]
    ENTRY --> AND{ET / OU}
    AND --> P1[Règle : brique + comparaison + seuil]
    AND --> P2[Règle]
    P1 --> BR[(Briques)]
    P2 --> BR
```

**Les briques**
- Indicateurs techniques : moyennes mobiles, canal de Donchian, RSI, bandes de Bollinger, VWAP, volatilité, taux de variation.
- Signaux externes : prévision d'un modèle du zoo, sentiment des actualités, taux de funding.
- Comparaisons : au-dessus, en dessous, croise vers le haut, croise vers le bas.
- Sorties : stop, prise de profit, durée maximale de détention.

**Exemple de recette**

> Sur le **BTC**, entrer quand le **RSI 14 passe sous 30** ET que **Kronos prévoit plus de +0,2 % à 15 minutes**.
> Stop à **-2 %**, objectif **+4 %**, sortie forcée après **4 heures**.
> Engager **la moitié du capital**, avec un **ordre limite** (sans frais).

La même recette, telle que la machine la stocke :
```json
{
  "pairs": ["BTC/USDT"],
  "entry": {
    "type": "and",
    "children": [
      {"type": "predicate", "brick": {"brick": "rsi", "period": 14}, "op": "lt", "threshold": 30},
      {"type": "predicate", "brick": {"brick": "model_forecast", "model_id": "kronos-mini"}, "op": "gt", "threshold": 0.002}
    ]
  },
  "stop_loss": 0.02,
  "take_profit": 0.04,
  "max_hold_minutes": 240,
  "position_size": 0.5,
  "order_type": "limit"
}
```

**Un agent peut trader jusqu'à 20 cryptos à la fois**, c'est-à-dire tout l'univers. Les nouveaux agents reçoivent un panier de 1, 3, 5, 10 ou 20 cryptos : les petits paniers donnent des stratégies spécialisées, les grands testent une même règle sur une large part du marché. Une règle qui gagne sur 20 cryptos a beaucoup moins de chances d'être un coup de chance qu'une règle qui gagne sur une seule, et elle produit plus de trades. La mise par crypto est réduite d'autant : au total, un agent n'engage jamais plus que son capital, même si toutes ses positions s'ouvrent en même temps.

Chaque génome a une **empreinte unique** (pas de doublon possible) et une **lignée** (son ancêtre d'origine), comme un arbre généalogique.

---

## 7. Une nuit dans l'arène (étage 1)

```mermaid
sequenceDiagram
    autonumber
    participant H as Horloge (nuit)
    participant A as Arène
    participant M as Mémoire de l'arène
    participant Z as Zoo de modèles
    participant IA as AI-Engine
    H->>A: tour 1 de la nuit
    A->>M: survivants du tour précédent, agents tués, propositions de l'IA
    A->>Z: réentraîne LightGBM, lit prévisions, sentiment, funding
    A->>A: compose la population (5 000 agents + 2 témoins)
    A->>A: passe rapide (5 000 vers 500)
    A->>A: passe fine sur chaque fenêtre de test
    A->>A: juge, voisins, coffre-fort, verdict final
    A->>A: jumeaux sans modèle (preuve d'apport)
    A->>M: résultats, verdicts, promotions
    A->>IA: génération terminée
    IA->>M: explications, hypothèses, propositions pour le tour suivant
    H->>A: tour suivant, jusqu'au nombre de tours réglé
```

### 7.1 Qui compose la population

```mermaid
pie title Composition d'un premier tour (5 000 agents)
    "Enfants des meilleurs (mutations, croisements)" : 1500
    "Nouveaux agents aléatoires (dont 20 % qui écoutent un modèle)" : 3500
```

Dans l'ordre :
1. Les agents **PROMOUVOIR** du tour précédent, repris tels quels.
2. Les agents **MUTER**, remplacés par 5 variantes chacun.
3. Les **propositions de l'AI-Engine**, toujours testées en détail.
4. Des **enfants des meilleurs** jusqu'à 30 % de la population (10 % à partir du deuxième tour).
5. De **nouveaux agents aléatoires** pour compléter.
6. Deux **témoins**, les références à battre : "ne rien faire" et "acheter du BTC et le garder".

S'il n'y a aucun survivant, les 10 meilleurs scores servent de parents. Un agent tué n'est jamais réintroduit.

### 7.2 Comment les agents évoluent

- **Mutation** : modifier 1 à 3 réglages, ajouter ou retirer une règle, changer de crypto, ajouter ou retirer une crypto du panier.
- **Croisement** : combiner la règle d'entrée d'un parent avec les réglages de sortie d'un autre.
- **Reproductible** : le hasard est contrôlé par une graine liée à la date. Une nuit peut être rejouée à l'identique.

---

## 8. Le découpage du temps

C'est le cœur de l'honnêteté du système : on ne juge jamais un agent sur les données qui ont servi à le choisir.

```mermaid
gantt
    title 365 jours d'historique
    dateFormat YYYY-MM-DD
    axisFormat %b
    section Fenêtre 1
    Sélection 60 j :s1, 2025-11-02, 60d
    Test 15 j :t1, after s1, 15d
    section Fenêtre 2
    Sélection 60 j :s2, 2025-11-17, 60d
    Test 15 j :t2, after s2, 15d
    section Fenêtre 3
    Sélection 60 j :s3, 2025-12-02, 60d
    Test 15 j :t3, after s3, 15d
    section Et ainsi de suite
    18 fenêtres glissantes :2026-01-01, 2026-10-03
    section Coffre-fort
    30 derniers jours jamais vus :crit, 2026-10-03, 30d
```

- **Sélection** (60 jours) : on y fait un premier tri des agents.
- **Test** (15 jours) : on y mesure la vraie performance, sur des jours que le tri n'a pas vus. Les 18 tests mis bout à bout donnent la courbe de gain de l'agent.
- **Coffre-fort** (30 derniers jours) : l'examen final. Une famille d'agents qui l'a passé doit **attendre 15 jours** avant d'y revenir : à son retour, la moitié du coffre-fort lui est inédite.

---

## 9. La simulation en deux passes

```mermaid
flowchart LR
    POP[5 000 agents] --> VB[Passe rapide<br/>frais comptés au pire<br/>environ 50 s]
    VB -->|500 meilleurs<br/>+ témoins, promus, propositions IA| SIM[Passe fine<br/>simulation réaliste<br/>environ 90 s]
    VB -->|4 500 autres| KF[Tués dès le tri]
    SIM --> JG[Juge]
```

La passe fine est volontairement prudente :
- un **ordre limite** n'est rempli que si le prix **traverse** son niveau ; le toucher ne suffit pas ;
- frais réels de Revolut X : **0 %** pour un ordre limite, **0,09 %** pour un ordre au marché ;
- écart achat-vente et risque d'être exécuté au mauvais moment pris en compte ;
- l'ordre part à la **minute suivante** : aucun agent ne peut profiter d'une information future ;
- stops et sorties forcées passent au marché, donc payent les frais.

Un tour de 5 000 agents sur 20 cryptos prend environ 3 minutes et 6 Go de mémoire ; une nuit de 10 tours, environ 30 minutes.

---

## 10. Le juge

```mermaid
flowchart TB
    A[Agent en passe fine] --> E{Éliminatoires}
    E -->|moins de 50 trades<br/>perte max au-delà de 15 %<br/>pas mieux que BTC conservé<br/>surapprentissage au-delà de 10 %| KILL[TUER]
    E -->|passées| SC[Score de 0 à 1]
    SC --> FR{Fragilités ?<br/>gain dû à une seule période,<br/>réglages trop pointus,<br/>un seul type de marché}
    FR --> V{Coffre-fort}
    V -->|score au moins 0,5, aucune fragilité,<br/>coffre-fort mieux que BTC conservé,<br/>famille sous le plafond| PROM[PROMOUVOIR]
    V -->|score au moins 0,3| MUT[MUTER]
    V -->|sinon, ou coffre-fort nettement raté| KILL
```

**Ce qui compose le score**

```mermaid
pie title Poids du score
    "Sharpe déflaté" : 30
    "Sharpe sans la meilleure période" : 20
    "Sharpe brut" : 15
    "Robustesse des voisins" : 15
    "Tenue selon le type de marché" : 10
    "Part des périodes gagnantes" : 10
```

- **Sharpe** : le gain rapporté au risque pris.
- **Sharpe déflaté** : le Sharpe corrigé du nombre d'essais. Plus on teste d'agents, plus il faut être bon pour paraître bon.
- **Sans la meilleure période** : un agent qui ne gagne que grâce à une seule période est pénalisé.
- **Robustesse** : on teste des "voisins" aux réglages légèrement décalés. Si eux échouent, le succès de l'agent est sans doute un coup de chance.
- **Type de marché** : le marché est classé haussier, baissier ou sans tendance ; l'agent doit tenir dans plusieurs.
- **Probabilité de surapprentissage** : une méthode statistique reconnue qui mesure, sur des milliers de découpages, si les bons résultats se maintiennent hors de l'échantillon.

**Un gain jugé par rapport au marché.** Un agent n'a pas besoin de gagner de l'argent pour être gardé : il doit faire **mieux que le marché** (BTC conservé) sur la même période. Un agent qui perd 2 % quand le BTC perd 10 % est un bon agent. Ses gains et ses pertes pèsent quand même sur son score, à travers le Sharpe. Seul le passage à l'argent réel exige un vrai gain.

Tous les seuils se règlent depuis l'écran Réglages.

---

## 11. Les protections contre le surapprentissage

Le premier essai réel a montré le piège : la deuxième nuit, 21 agents ont été promus, dont 17 quasi-copies d'un même parent jugées sur les mêmes données. Quatre protections ont été ajoutées :

```mermaid
flowchart LR
    subgraph Protections
        C1[Essais cumulés<br/>chaque agent testé depuis le début<br/>durcit le Sharpe déflaté]
        C2[Plafond par famille<br/>2 promotions max]
        C3[Coffre-fort à accès limité<br/>15 jours d'attente par famille]
        C4[Types de marché équilibrés<br/>haussier, baissier, sans tendance]
    end
    Protections --> R[Nuit 2 rejouée :<br/>21 promus avant, 0 après]
```

Conséquence voulue : la promotion est **difficile et lente**. L'étage 2 reste le vrai filtre.

---

## 12. Plusieurs tours par nuit

```mermaid
flowchart LR
    T1[Tour 1<br/>30 % d'enfants, 70 % de nouveaux] --> T2[Tour 2<br/>10 % d'enfants, 90 % de nouveaux]
    T2 --> T3[Tours 3 à 10<br/>10 % d'enfants, 90 % de nouveaux]
    T3 -.->|lendemain| N1[Tour 1 du jour suivant]
```

- Par défaut, **10 tours de 5 000 agents** par nuit sur les mêmes données (réglable de 1 à 10), et un tour peut être lancé à la main.
- Chaque tour repart des survivants du précédent.
- À partir du tour 2, on privilégie l'**exploration** : les familles qui ont déjà passé le coffre-fort doivent attendre 15 jours avant de pouvoir être promues, donc on cherche surtout de nouvelles idées.
- Le plafond de 50 promotions est **partagé** par tous les tours d'une même journée.
- Pour juger un modèle du zoo, plusieurs tours le même jour comptent pour **un seul jour**.
- Le prix à payer : chaque tour ajoute environ 500 essais au compteur, donc relève la barre de promotion.
- Pourquoi pas 10 000 agents en un seul tour : la mémoire. 5 000 agents occupent environ 6 Go ; 10 000 en demanderaient environ 9.

---

## 13. L'AI-Engine

Le "chercheur" de l'arène : un agent d'IA (un grand modèle de langage) qui analyse les résultats et propose des idées. Il **ne passe aucun ordre** et n'écrit aucun programme.

```mermaid
flowchart LR
    G[Génération terminée] --> AN[Analyse<br/>classement, anomalies]
    AN --> H[Hypothèse<br/>ex : le RSI marche mieux<br/>quand le marché stagne]
    H --> PG[Recette proposée<br/>avec les briques autorisées]
    PG --> Q[(File d'attente)]
    Q --> NG[Tour suivant :<br/>toujours testée en détail]
    NG --> RES{Résultat}
    RES -->|confirmée| MEM[(Mémoire des hypothèses)]
    RES -->|réfutée| MEM
    MEM -. une idée réfutée n'est jamais reproposée .-> H
```

- Chaque appel à l'IA est journalisé : modèle utilisé, coût, réponse.
- L'IA utilisée est **gpt-4o-mini** d'OpenAI : environ 0,3 centime par tour, soit 3 centimes pour une nuit de 10 tours. Un budget quotidien plafonne la dépense.
- Sans IA disponible, l'arène continue en **mode dégradé** : explications automatiques et mutations simples.
- L'écran AI-Engine compare ce que rapportent les idées de l'IA par rapport aux mutations au hasard.

---

## 14. Étage 2 : le trading papier

```mermaid
stateDiagram-v2
    state "Rétrogradé" as Retro
    state "Prêt pour le réel" as PretPourLeReel
    state "Réel" as Reel
    [*] --> Papier: promu par le juge
    Papier --> Papier: mise à jour toutes les 5 min
    Papier --> Retro: perte max au-delà de 15 %
    Papier --> Retro: 5 jours + assez de trades, perte nette et moins bien que le BTC
    Papier --> Retro: 45 jours sans être éligible
    Papier --> PretPourLeReel: revue du lundi, critères remplis
    PretPourLeReel --> Papier: plus éligible à la revue suivante
    PretPourLeReel --> Reel: signature du propriétaire (étage 3)
    Retro --> [*]: ne remonte jamais (ses descendants peuvent)
```

- Chaque agent reçoit **1 000 USD virtuels** et un carnet d'ordres à lui.
- Il trade **minute par minute sur le marché présent**, avec exactement le même moteur de simulation qu'à l'étage 1 et les prévisions des modèles calculées **en direct**.
- **Pour être "prêt pour le réel"**, il faut :
  - au moins **5 jours** de papier ;
  - **assez de trades** : 80 % de ce que l'agent fait d'habitude sur la même durée, d'après son historique, avec un minimum de 10 et un maximum de 100. Un agent qui trade peu doit simplement trader à son rythme, mais il lui faut au moins 10 trades avant 45 jours ;
  - réussir le **test de dégradation** : gagner au moins 50 % de ce que promettait l'historique ;
  - une perte maximale sous 15 %, un gain net positif, et faire mieux que "ne rien faire" et que "garder du BTC" sur la même période.
- **Rétrogradation pour échec** : seulement si l'agent perd de l'argent **et** fait moins bien que le BTC sur la même période. Perdre moins que le marché n'est pas un échec.

---

## 15. Étage 3 : l'argent réel (prêt, interrupteur éteint)

Le code de l'étage 3 existe et a été testé contre un faux compte Revolut X. Le propriétaire a signé l'ouverture de l'étage 3 et levé l'interdiction générale du mode réel pour l'arène (2026-11-04). **Aucun ordre réel ne part tant qu'il n'a pas, lui-même, choisi le budget (200 EUR au plus, réservés à l'arène) et actionné l'interrupteur "Live AI Arena".**

Une fois l'interrupteur actionné :
- **Promotion** : chaque lundi, le meilleur agent "prêt pour le réel" monte à l'étage 3, s'il reste une place (3 agents au plus, une promotion par semaine). Il reçoit un tiers du budget.
- **Comment il trade** : l'agent continue d'être rejoué exactement comme à l'étage 2. Quand le rejeu entre sur une crypto, un vrai ordre part sur Revolut X (si l'entrée date de 10 minutes au plus : on ne court pas après le prix) ; quand le rejeu sort, la position réelle est vendue au marché.
- **Rétrogradation immédiate** : 10 % de perte sur sa poche, ou un drawdown du rejeu au-delà de la limite du juge. Tout est vendu et l'agent redescend à l'étage 1.
- **Coupe-circuits** : kill switch global, emballement (trop d'ordres), refus répétés de Revolut X, écart entre le livre et le compte, données ou prévisions périmées.
- **Poche isolée** : le conseiller Revolut X et AutoCryptoBot ne voient pas l'argent de l'arène, et inversement.
- **Arrêt** : couper l'interrupteur annule les ordres ouverts, laisse les positions sur le compte et renvoie les agents en papier.

---

## 16. Le rythme de l'arène

| Tâche automatique | Quand | Rôle |
|---|---|---|
| Nouvelles bougies | toutes les 5 min | tenir l'historique à jour |
| Prévisions en direct | toutes les 15 min | signaux des modèles pour l'étage 2 |
| Sentiment des actualités | chaque heure | signal CryptoBERT |
| Nuit de l'arène | 02:15 UTC (réglable) | les tours de l'étage 1, puis l'AI-Engine |
| Trading papier | toutes les 5 min | faire vivre les agents de l'étage 2 |
| Revue de promotion | lundi 03:00 UTC | désigner les agents "prêts pour le réel" |
| Rétrogradations | chaque jour 03:30 UTC | renvoyer les agents qui échouent |

```mermaid
timeline
    title Une journée type (UTC)
    02h15 : Tours de l'étage 1 : AI-Engine après chaque tour
    03h00 : Le lundi, revue de promotion de l'étage 2
    03h30 : Rétrogradations
    En continu : Bougies et trading papier toutes les 5 min : Prévisions toutes les 15 min : Sentiment chaque heure
```

---

## 17. Les écrans

| Écran | Ce qu'on y voit |
|---|---|
| Vue d'ensemble | effectifs des trois étages, dernière génération, témoins, état des données, bouton pour lancer un tour |
| Classement | les agents d'une génération triés par verdict et par score |
| Générations | l'historique des nuits (date, tour, verdicts, durées) et le détail de chacune |
| Fiche agent | la recette en clair, la courbe de gain, les raisons du juge, l'historique, le carnet papier |
| Modèles | le zoo, les dates de fin d'entraînement, l'apport mesuré, le statut |
| AI-Engine | hypothèses, leçons apprises, coût, apport de l'IA par rapport au hasard |
| Données | la couverture et la fraîcheur de l'historique par crypto |
| Réglages | seuils et poids du juge, taille de la population, tours par nuit, horaires |

---

## 18. Ce que l'arène mémorise

```mermaid
erDiagram
    GENERATION ||--o{ RESULTAT : "un par agent"
    AGENT ||--o{ RESULTAT : "évalué dans"
    AGENT ||--o{ CHANGEMENT_ETAGE : "monte ou descend"
    GENERATION ||--o{ COFFRE_FORT : "consommé par famille"
    HYPOTHESE ||--o{ AGENT : "propose"
    GENERATION ||--o{ EXPLICATION_IA : "commentée par"
    AGENT ||--o{ CARNET_PAPIER : "trade en papier"
    CARNET_PAPIER ||--o{ ORDRE : "contient"
    MODELE ||--o{ AGENT : "écouté par"
```

| Mémoire | Contenu |
|---|---|
| Agents | la recette, l'empreinte, les parents, l'origine, la famille, le statut, l'étage |
| Générations | date, tour, fenêtres de temps, effectifs, durées |
| Résultats | gains, perte max, score, rang, verdict et sa raison, coffre-fort, courbe de gain |
| Coffre-fort | les familles qui ont déjà passé l'examen final |
| Changements d'étage | chaque montée et descente, avec sa raison |
| Modèles | date de fin d'entraînement, apport mesuré, statut |
| Hypothèses et explications | la mémoire de l'AI-Engine |
| Carnets papier | ordres et exécutions de l'étage 2, avec ce que l'agent savait au moment de décider |

---

## 19. Où on en est (3 novembre 2026)

- Étages 1 et 2 en service ; étage 3 codé, testé et signé, interrupteur éteint en attente de son activation par le propriétaire.
- Trois générations jouées : deux tours de 1 000 agents le 2 novembre, puis un tour d'essai à 5 000 agents le 3 novembre (moins de 3 minutes, 6 Go de mémoire).
- **Aucun agent n'a encore été promu à l'étage 2.**
- Premiers signaux encourageants : lors de l'essai à 5 000 agents, deux nouveaux agents aléatoires ont gagné +12,9 % et +10,3 % sur les périodes de test, quand le BTC perdait 10,9 %. Ils ont été écartés par l'ancienne règle du coffre-fort, qui exigeait un gain positif. La règle juge désormais par rapport au marché.
- **Aucun modèle n'a prouvé qu'il aide** : LightGBM devine le bon sens du marché 49 à 51 % du temps, soit le hasard ; CryptoBERT voit les actualités trop en rose.
- Le juge fait son travail : les faux gagnants sont bloqués.
- Depuis le 3 novembre, chaque nuit enchaîne **10 tours de 5 000 agents**, dont 70 à 90 % de nouveaux agents aléatoires.

C'est un résultat honnête, pas un échec : l'arène sert justement à ne pas confier d'argent à une stratégie qui n'a eu que de la chance.

Décidé le 3 novembre : l'étage 2 exige des trades au rythme de chaque agent (minimum 10), l'AI-Engine utilise gpt-4o-mini, et les dates de fin d'entraînement non publiées sont remplacées par la date de publication des modèles.

Décisions encore ouvertes : les seuils définitifs du juge et l'ouverture de l'étage 3.

---

## 20. Glossaire

| Terme | Définition |
|---|---|
| Agent | une stratégie de trading qui vit dans l'arène |
| Génome / recette | la description d'une stratégie, assemblée à partir de briques |
| Brique | élément de base : indicateur, prévision de modèle, sentiment, funding |
| Famille / lignée | les descendants d'un même ancêtre |
| Génération / tour | un passage complet de l'étage 1 ; plusieurs tours possibles par nuit |
| Passe rapide / fine | tri grossier, puis simulation réaliste |
| Fenêtre de sélection / de test | période pour choisir, période pour vérifier |
| Coffre-fort | les 30 derniers jours, examen final ; 15 jours d'attente avant qu'une famille y revienne |
| Témoins | "ne rien faire" et "garder du BTC", les références à battre |
| Sharpe | gain rapporté au risque |
| Sharpe déflaté | Sharpe corrigé du nombre d'essais |
| Surapprentissage | une stratégie qui colle au passé par hasard et échoue ensuite |
| Preuve d'apport | comparer un agent à son jumeau privé d'un modèle |
| Test de dégradation | le papier doit tenir au moins la moitié de la promesse de l'historique |
| Funding | taux payé entre acheteurs et vendeurs de contrats perpétuels, reflet du sentiment du marché |
| Ordre limite / au marché | ordre à un prix fixé (sans frais ici) / ordre exécuté tout de suite (0,09 % de frais) |
| AI-Engine | l'IA qui analyse et propose des idées, sans jamais trader |


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
