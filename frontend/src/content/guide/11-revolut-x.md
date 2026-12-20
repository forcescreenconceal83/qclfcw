# Revolut X : conseils sur votre compte reel

La page **Revolut X** lit votre compte Revolut X (soldes, ordres executes, marche) et affiche des statistiques de gains et pertes, l'historique de vos ordres et des recommandations simples : "Vendre 120 $ de SOL", "Acheter 250 $ de BTC". Rien n'est envoye automatiquement : chaque recommandation a un bouton **Executer** qui previsualise l'ordre reel et attend votre confirmation (section 5).

## 1. Creer la cle API

Revolut X authentifie l'API par une paire de cles **Ed25519** : vous gardez la cle privee, Revolut X recoit la cle publique.

1. Sur la machine qui heberge la plateforme, generer la paire :

   ```
   openssl genpkey -algorithm ed25519 -out revolutx-private.pem
   openssl pkey -in revolutx-private.pem -pubout -out revolutx-public.pem
   ```

2. Dans Revolut X (web), **Profil > API Keys > Ajouter** : coller le contenu de `revolutx-public.pem` (lignes BEGIN et END comprises). Revolut X affiche une **cle API** de 64 caracteres.
3. Si Revolut X propose une liste blanche d'IP, y mettre l'adresse du serveur. La plateforme n'utilise que des routes de lecture : aucun droit de retrait n'existe dans l'API.

Si vous avez deja une cle API, il vous faut le fichier `private.pem` qui a servi a la creer : sans lui, recreez une paire.

## 2. Renseigner la cle dans la plateforme

Page **Configuration**, groupe **Revolut X (conseiller)** :

- **Cle API** : la cle de 64 caracteres ;
- **Cle privee Ed25519 (PEM)** : le contenu complet de `revolutx-private.pem`.

Enregistrer puis **Tester** : le message indique le nombre de devises detenues. Les deux valeurs sont chiffrees dans `data/secrets.json.enc`, jamais en base ni dans git. Supprimez ensuite le fichier `.pem` de votre poste s'il n'est pas sur le serveur.

## 3. Premier calcul

Sur la page Revolut X, cliquer **Actualiser**. Le premier passage :

- lit les soldes, la configuration des paires et les tickers ;
- telecharge 220 jours de bougies journalieres pour les actifs detenus et les 15 plus gros volumes ;
- importe les ordres de la semaine, puis remonte l'historique jusqu'a janvier 2024 en arriere-plan (une fenetre d'une semaine par requete, environ une minute) et lit les frais reels de chaque ordre.

Ensuite, un calcul automatique a lieu toutes les 30 minutes tant que le backend tourne.

## 4. Lire les recommandations

Chaque recommandation indique le montant en dollars, la quantite approximative, la **regle** qui la declenche et le cout estime. "Pourquoi" deroule les signaux :

| Regle               | Declencheur                                                                                                      |
| ------------------- | ---------------------------------------------------------------------------------------------------------------- |
| Stop dur            | perte de 40 % ou plus sur le prix de revient                                                                     |
| Stop loss           | perte de 25 % ou plus et score de tendance negatif                                                               |
| Sortie de tendance  | score de -0,6 ou moins (les 3 signaux baissiers)                                                                 |
| Reduction defensive | score entre -0,6 et -0,3 : poids ramene a 8,75 %                                                                 |
| Concentration       | un actif pese plus que son plafond (+3 % de marge) : 35 % pour les 20 majeures backtestees, 10 % pour les autres |
| Tendance haussiere  | score de +0,3 ou plus : viser 17,5 % ou 35 % du wallet                                                           |
| Candidat satellite  | token approuve dans la page Candidats et cote sur Revolut X : 2 %                                                |

Les poids cibles valent pour les 20 majeures du backtest (BTC, ETH, SOL, XRP...) ; un autre actif (badge "hors backtest") est plafonne a 10 % du wallet, car les regles n'ont jamais ete testees dessus. Aucun achat n'est propose si le volume 24 h sur Revolut X est sous 100 000 $, si le kill switch est actif, si le funding des perps Bybit depasse 30 % annualise, ou si le sentiment de l'agent de veille est tres negatif. 10 % du wallet reste en cash.

Conseil d'execution : un **ordre limite** au prix du carnet ne coute rien (maker 0 %), un ordre au marche coute 0,09 %.

## 5. Executer une recommandation

1. Dans **Configuration**, carte Modes live, activer l'interrupteur **Revolut X** puis, onglet Revolut X, regler les plafonds (500 $ par ordre et 2 000 $ par jour par defaut). La cle API doit avoir le droit de trader.
2. Choisir la **part a executer** (25, 50, 75, 100 % ou n'importe quelle valeur de 1 a 100 %) : une recommandation de vendre 1 000 $ executee a 50 % envoie une vente de 500 $. Le reste sera de nouveau propose au calcul suivant si les regles le demandent toujours. Pratique pour fractionner un ordre au-dessus du plafond par ordre.
3. Sur la page, **Executer** ouvre une previsualisation : paire choisie, taille exacte envoyee, montant et frais estimes. Au marche : execution immediate, 0,09 %. Limite (maker) : au meilleur prix du carnet, 0 %, peut rester en attente.
4. Les controles sont refaits cote serveur au moment de l'envoi : calcul de moins de 15 minutes, prix qui n'a pas bouge de plus de 2 %, solde disponible, taille minimale de la paire, plafonds, kill switch (achats). Le moindre blocage desactive la confirmation et dit quoi faire.
5. **Confirmer l'ordre reel** envoie un seul ordre (identifiant stable : un meme conseil ne part jamais deux fois). L'ordre est journalise (page Journal, notification Discord) et le wallet se recalcule.

Executer les ventes avant les achats : un achat exige le cash dans la devise de la paire.

## 6. News et LLM

- **Collecte** : 7 flux RSS publics (CoinDesk, Cointelegraph, Decrypt, Bitcoin Magazine, The Defiant, The Block, CryptoPotato), toutes les heures. Chaque news est rattachee aux actifs cites (ticker ou nom).
- **Score** : toutes les 6 h au plus, un LLM (fournisseur choisi dans Configuration) note le sentiment des news de 48 h pour chaque actif du conseiller, avec les faits cites. Chaque appel est journalise (page Journal) et compte dans le budget quotidien.
- **Effet** : entree prudente uniquement. Un sentiment negatif baisse le score et bloque l'achat sous -0,4 ; un sentiment positif est affiche mais n'augmente jamais un achat, faute de backtest possible (ADR-022). Survoler la colonne "Sentiment news" pour lire la justification.
- **Expliquer** : sur chaque recommandation, une analyse LLM (resume, risques, news citees, cohérence avec les news). Elle ne change ni le montant ni la regle.
- **Fear & Greed** : l'indice du marche est affiche a titre d'information (filtre desactive, ADR-020).

## 7. Opportunites speculatives et sources

**But** : reperer des cryptos peu connues cotees sur Revolut X avec un potentiel appuye par des faits, pas par du bruit.

**Sources, par ordre de fiabilite** (l'agent les lit dans cet ordre) :

1. Annonces officielles des exchanges : Binance, OKX, Bybit, Coinbase, Kraken (listings et changements de regles, avant toute news).
2. CryptoPanic : agregateur avec votes bullish / bearish (cle gratuite a saisir dans Configuration, groupe Sources).
3. Donnees : DefiLlama (TVL, revenus, unlocks), DexScreener (liquidite), CoinGecko (capitalisation, rang, activite GitHub).
4. Medias : CoinDesk, The Block, puis Cointelegraph et les autres, a lire avec recul.
5. Newsletters : The Daily Gwei, Bankless, Milk Road, The Block Daily.
6. X, Telegram, YouTube : non ingeres. Au mieux du sentiment, jamais un fait.

Arkham et Nansen (whales) sont payants et CoinMarketCap exige une cle : non branches. La carte "Sources de recherche" de la page montre l'etat de chacune.

**Selection** :

- Candidats : paires Revolut X hors 20 majeures, hors 50 premieres capitalisations, volume 24 h >= 250 k $.
- Filtres durs (un seul echec = rejet) : capitalisation entre 50 M et 5 Md $, 100 jours de cotation, tendance de fond haussiere, pas d'unlock > 2 % de l'offre sous 30 jours (un actif non couvert par le calendrier passe avec un avertissement), pas de sentiment news <= -0,4.
- Score de potentiel sur 100 : 60 % etude de marche (momentum 30 j relatif a BTC, croissance du volume, TVL et revenus DefiLlama, listing recent sur un grand exchange, activite GitHub), 40 % etude IA (these, catalyseurs, risques). Le serveur ne garde que les catalyseurs dont la source a vraiment ete fournie a l'IA et appartient a un niveau factuel.
- Garde-fous : l'etude de marche doit valoir au moins 50 a elle seule, l'etude IA au moins 60 avec une confiance d'au moins 0,5, le total au moins 65. Sans fait cite, le score IA est plafonne a 50 : l'IA ne peut pas faire entrer un actif seule.
- Conseil : 3 opportunites au plus, 2 % du wallet chacune, 6 % au total pour tout ce qui est hors majeures. Achat apres les achats de tendance, via le bouton Executer.

**Ordres manuels (ADR-026)** :

- Un candidat marque "filtres OK" (score insuffisant pour un conseil) peut etre achete avec **Acheter quand meme** ; un candidat conseille avec **Acheter**. Le montant est libre, pre-rempli avec 2 % du wallet, et borne par le cash disponible, le minimum de la paire et les plafonds par ordre et par jour de Configuration. Plusieurs achats par jour sont possibles.
- Depasser la poche de 6 % ou detenir plus de 3 opportunites affiche un avertissement, sans bloquer : c'est votre decision.
- Une opportunite detenue se vend avec **Vendre** (25 a 100 % de la position).
- Confirmation : recopier le ticker. Chaque fenetre ouverte correspond a un seul ordre possible.
- Un candidat "rejetee" par un filtre dur (capitalisation, historique, tendance, unlock, sentiment) n'est jamais achetable.

**A savoir** : non backteste, aucune esperance de gain demontree. Les tailles sont volontairement petites. N'y mettre que de l'argent que vous acceptez de perdre.

## 8. Profit de trading et argent reel

- **Courbe** : profit jour par jour et cumule des ordres Revolut X uniquement, valorises a la cloture de chaque jour (prix courant aujourd'hui), frais inclus. Les transferts EUR / USD, les recompenses de staking et les achats faits dans l'app Revolut n'y entrent pas.
- **Tuile** : argent reel transfere (recu moins envoye, au taux du jour du transfert) | valeur spot actuelle | profit = valeur - argent reel, detaille en trading, staking et autres (change EUR/USD, operations de l'app).

## 9. Ce que valent ces regles

`make backtest-revolutx` rejoue les regles sur 2 ans de bougies spot Bybit (20 actifs, frais et slippage inclus). Resultat du 2026-09-13 : **-19 %** contre -61 % pour le panier des 20 actifs en hold et -19 % pour BTC hold, avec un drawdown maximal de 46 % contre 74 % et 53 %. Les regles **limitent les pertes** face aux altcoins dans un marche baissier mais **n'ont pas d'esperance positive demontree**. Utilisez-les comme garde-fou (couper une tendance baissiere, eviter la concentration, garder du cash), pas comme promesse de gain. La page affiche ce verdict au-dessus des recommandations.

## 10. Limites

- Les avoirs arrives hors de l'historique d'ordres (depot, transfert depuis l'app Revolut, recompenses) n'ont pas de prix de revient : ils sont valorises, mais sans PnL latent ni stop.
- Le PnL est calcule dans la devise de cotation de chaque ordre puis converti en dollars au taux du jour.
- Un actif cote depuis moins de 100 jours sur Revolut X n'a pas de filtre de regime : il reste en "Indetermine" et n'est jamais achete (sauf candidat satellite approuve).
- Les parametres sont versionnes dans `strategy_params` (moteur `revolutx`). Toute modification passe par un backtest et une entree dans `docs/decisions.md`.


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
