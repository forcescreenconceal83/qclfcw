// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
// Glossaire des termes crypto et quantitatifs utilises dans l'interface.
// Chaque terme : libelle court, resume d'une phrase, explication complete (markdown leger).

export interface GlossaryEntry {
  id: string;
  label: string;
  short: string;
  full: string;
}

export const GLOSSARY: Record<string, GlossaryEntry> = {
  funding: {
    id: "funding",
    label: "Funding rate",
    short: "Paiement periodique entre acheteurs et vendeurs d'un contrat perpetuel.",
    full: `Un contrat perpetuel n'a pas d'echeance. Pour que son prix reste proche du prix spot, l'exchange fait payer periodiquement (toutes les 8 h sur Bybit, parfois 4 h ou 1 h) un **taux de funding** entre les deux camps.

- Funding **positif** : les longs paient les shorts (le perp cote au-dessus du spot, le marche est haussier ou euphorique).
- Funding **negatif** : les shorts paient les longs.

Le taux s'exprime par periode (par exemple 0,01 % par 8 h). Sur la plateforme il est **annualise** pour etre lisible : 0,01 % x 3 periodes par jour x 365 = 10,95 % par an.

C'est la source de revenu du moteur core : etre short perp et long spot pour encaisser le funding positif sans exposition au prix.`,
  },
  annualized: {
    id: "annualized",
    label: "Annualise",
    short: "Taux ramene a une base d'un an pour comparer des periodes differentes.",
    full: `Un taux par periode (funding par 8 h, rendement sur 3 mois) est multiplie pour representer ce qu'il donnerait sur une annee complete, en supposant qu'il reste constant.

Exemple : un funding de 0,02 % toutes les 8 heures donne 0,02 % x 1095 periodes = 21,9 % annualise.

Attention : le funding change a chaque periode. L'annualisation sert a comparer et a fixer des seuils, pas a promettre un rendement.`,
  },
  net_annualized: {
    id: "net_annualized",
    label: "Funding annualise net",
    short:
      "Funding annualise moyen sur la fenetre, moins l'amortissement des frais d'aller-retour.",
    full: `La regle d'entree du core ne regarde pas le funding brut mais le funding **net** :

net = moyenne du funding annualise sur la fenetre (7 jours par defaut) - amortissement des frais.

L'amortissement des frais = cout aller-retour des 4 legs (achat spot, vente perp, puis l'inverse), frais + slippage, ramene sur la duree de detention minimale supposee (30 jours). Avec 0,055 % de frais et 0,05 % de slippage par leg, cela fait 0,42 % par aller-retour, soit environ 5,1 % annualise.

On n'entre que si ce net depasse le seuil d'entree, et on sort si la moyenne sur la fenetre de sortie (3 jours) passe sous le seuil de sortie.`,
  },
  perp: {
    id: "perp",
    label: "Perpetuel (perp)",
    short: "Contrat a terme sans echeance, dont le prix suit le spot grace au funding.",
    full: `Un **contrat perpetuel** (perpetual swap) permet de prendre une position longue ou courte avec levier, sans date d'expiration. Le prix du perp est maintenu proche du prix spot par le mecanisme de funding.

Sur Bybit, les perps lineaires USDT sont notes \`BTC/USDT:USDT\` dans la plateforme (le suffixe indique le reglement en USDT). Le marche spot equivalent est \`BTC/USDT\`.

Vendre un perp (short) sans lever = on depose une marge egale au notionnel : c'est le choix du core pour eloigner la liquidation.`,
  },
  spot: {
    id: "spot",
    label: "Spot",
    short: "Achat ou vente immediate du token lui-meme, sans levier ni echeance.",
    full: `Le marche **spot** est le marche au comptant : on achete reellement le token (par exemple 0,1 BTC) et on le detient dans le compte.

Dans le funding arb, la jambe spot (long) compense la jambe perp (short) : si le prix monte, le spot gagne ce que le short perd, et inversement. Le resultat ne depend que du funding encaisse, des frais et de la **base** (ecart spot / perp) a l'entree et a la sortie.`,
  },
  delta_neutral: {
    id: "delta_neutral",
    label: "Delta neutre",
    short: "Position dont la valeur ne bouge pas quand le prix du token bouge.",
    full: `Une position est **delta neutre** quand ses composantes s'annulent face au prix : long spot d'une quantite Q + short perp de la meme quantite Q.

Si le prix monte de 10 %, le spot gagne 10 % et le short perd 10 % : resultat nul sur le prix. Ce qui reste : le funding encaisse (positif si les longs paient), moins les frais, plus ou moins la variation de base.

Le risque n'est pas nul : la liquidation du short si le prix monte tres fort et que la marge n'est pas ajustee, le delisting, un changement de regles de l'exchange.`,
  },
  basis: {
    id: "basis",
    label: "Base (basis)",
    short: "Ecart entre le prix du perp et le prix du spot.",
    full: `La **base** est la difference perp - spot. Elle est en general faible (quelques points de base) mais elle bouge.

Pour une position long spot / short perp, le PnL de base = (base a l'entree - base a la sortie) x quantite. Entrer quand le perp est cher (base positive) et sortir quand il est revenu au spot est favorable ; l'inverse coute.

Dans les rapports, "PnL de base" isole cet effet du funding et des frais.`,
  },
  liquidation: {
    id: "liquidation",
    label: "Liquidation",
    short: "Fermeture forcee d'une position a levier par l'exchange quand la marge ne suffit plus.",
    full: `Quand une position perp perd plus que la marge deposee moins la marge de maintenance, l'exchange la **liquide** : il la ferme de force, souvent avec des frais de liquidation.

Pour un short a levier 1 (marge = notionnel), le prix de liquidation est environ 2 fois le prix d'entree. C'est loin, mais un token peut doubler.

Le core surveille la **distance de liquidation** et reduit le short si elle passe sous 20 % (risk) ; la regle de strategie sort meme avant, a 25 %.`,
  },
  liq_distance: {
    id: "liq_distance",
    label: "Distance de liquidation",
    short: "Ecart relatif entre le prix actuel et le prix de liquidation du short.",
    full: `distance = (prix de liquidation - prix actuel) / prix actuel.

Exemple : entree du short a 100, levier 1, marge de maintenance 0,5 % : liquidation vers 199,5. Si le prix est a 150, la distance est (199,5 - 150) / 150 = 33 %.

Deux seuils :
- **25 %** (strategie) : la position sort proprement.
- **20 %** (risk global) : le monitor reduit la position de moitie et ecrit un evenement risk.

Le dashboard affiche la distance minimale parmi toutes les positions ouvertes.`,
  },
  leverage: {
    id: "leverage",
    label: "Levier",
    short: "Rapport entre le notionnel de la position et la marge deposee.",
    full: `Un **levier** de 1x signifie que la marge deposee egale la valeur de la position : pas d'emprunt. A 5x, on controle 5 fois la marge, et une baisse de 20 % efface tout.

La plateforme utilise le levier 1x sur le short du core : la vitesse de gain vient du capital et de la composition, pas du levier (principe de la spec).`,
  },
  notional: {
    id: "notional",
    label: "Notionnel",
    short: "Valeur totale d'une position en USD (quantite x prix).",
    full: `Le **notionnel** d'un leg = quantite x prix. Pour une position core, on parle de notionnel par leg : 1 000 USD de spot et 1 000 USD de perp short.

Le capital immobilise est plus grand que le notionnel d'un leg : le spot (1 000) plus la marge du short (1 000 a levier 1) = 2 000 USD, soit 20 % d'un core de 10 000 USD.`,
  },
  margin: {
    id: "margin",
    label: "Marge",
    short: "Collateral depose pour ouvrir et tenir une position a levier.",
    full: `La **marge** est le depot qui garantit une position perp. A levier 1, elle egale le notionnel. La **marge de maintenance** est le minimum en dessous duquel l'exchange liquide.

Dans le paper, la marge est simulee et comptee dans l'exposition de la position.`,
  },
  exposure: {
    id: "exposure",
    label: "Exposition",
    short: "Capital engage dans les positions ouvertes, valorise au marche.",
    full: `L'**exposition** d'un moteur = somme de la valeur liquidative de ses positions ouvertes (spot au marche + marge + PnL latent du short pour le core ; valeur au marche des tokens pour le satellite).

Le reste du capital est du cash disponible. Le core peut deployer au maximum 5 x 20 % = 100 % de son capital, le satellite 5 x 2 % du capital total.`,
  },
  pnl: {
    id: "pnl",
    label: "PnL",
    short: "Profit and Loss : gain ou perte, net de frais.",
    full: `Le **PnL** (profit and loss) est toujours **net** sur la plateforme : funding encaisse + PnL de base (ou de prix) - frais - slippage.

- **Realise** : positions fermees.
- **Latent** (non realise) : positions ouvertes valorisees au prix courant.
- **PnL jour / semaine / mois** : variation d'equity sur la periode, d'apres la table pnl_daily.`,
  },
  equity: {
    id: "equity",
    label: "Equity",
    short: "Valeur totale du portefeuille : cash + positions au marche.",
    full: `L'**equity** est ce que vaudrait le compte si tout etait ferme au prix courant. Elle sert de base au calcul du drawdown journalier (kill switch) et de la courbe du dashboard.

Le capital initial du run paper est fixe dans la configuration (10 000 USD par defaut, dont 90 % core et 10 % satellite).`,
  },
  btc_hold: {
    id: "btc_hold",
    label: "BTC hold",
    short: "Reference : ce qu'aurait donne le meme capital simplement place en bitcoin.",
    full: `Toute strategie est comparee a la solution la plus simple : acheter du BTC le premier jour et ne rien faire.

La courbe **BTC hold** part du meme capital initial et suit le prix du BTC. Une strategie de funding arb vise un rendement plus faible que BTC en marche haussier mais sans le drawdown ; une strategie tendance doit battre BTC hold sur 3 ans pour sortir du labo.`,
  },
  sharpe: {
    id: "sharpe",
    label: "Sharpe",
    short: "Rendement par unite de risque : moyenne des rendements / leur ecart-type, annualise.",
    full: `Le **ratio de Sharpe** mesure la regularite d'un rendement. Il divise le rendement moyen (journalier ici) par sa volatilite, puis annualise (x racine de 365).

- Sharpe > 1 : bon ; > 2 : tres regulier ; < 0 : la strategie perd.
- Un Sharpe eleve avec un rendement minuscule (cas du funding arb 2024-2026) signifie "regulier mais peu rentable".

Critere de passage en reel du core : Sharpe > 1 sur la periode de paper.`,
  },
  drawdown: {
    id: "drawdown",
    label: "Drawdown",
    short: "Baisse depuis le plus haut atteint par l'equity.",
    full: `Le **drawdown** a un instant t = equity(t) / plus haut historique - 1. Le **max drawdown** est la pire baisse sur la periode.

Sur la plateforme :
- drawdown **journalier** global > 5 % : kill switch (plus aucune entree sur aucun moteur) ;
- satellite < -30 % sur 90 jours : arret du moteur satellite.`,
  },
  volatility: {
    id: "volatility",
    label: "Volatilite",
    short:
      "Amplitude des variations de l'equity (ecart-type des rendements journaliers, annualise).",
    full: `La **volatilite** mesure l'incertitude du rendement. Elle intervient au denominateur du Sharpe. Une strategie delta neutre a une volatilite tres faible ; le BTC hold a une volatilite de 50 a 80 % par an.`,
  },
  rotation: {
    id: "rotation",
    label: "Rotation",
    short: "Une entree en position (le capital tourne d'une paire a l'autre).",
    full: `Dans le backtest core, chaque ouverture de position compte pour une **rotation**. Beaucoup de rotations = beaucoup de frais d'aller-retour : c'est pourquoi la regle anti-churn refuse d'entrer sur une paire que la regle de sortie fermerait aussitot.`,
  },
  fees: {
    id: "fees",
    label: "Frais (maker / taker)",
    short:
      "Commission de l'exchange sur chaque ordre : maker (ordre limite) ou taker (ordre au marche).",
    full: `- **Taker** : on prend la liquidite disponible (ordre au marche) : plus cher, 0,055 % sur les perps Bybit par defaut.
- **Maker** : on place un ordre limite qui attend d'etre execute : moins cher, 0,02 %.

Tous les calculs de PnL et de backtest incluent les frais (regle 7 du projet). Le run paper du core utilise les frais maker (ordres limite) suite au backtest de phase 1.`,
  },
  slippage: {
    id: "slippage",
    label: "Slippage",
    short: "Ecart entre le prix attendu et le prix reellement obtenu a l'execution.",
    full: `Le **slippage** vient de la profondeur du carnet (CEX) ou de la taille du pool (DEX). Il est modelise :
- CEX : 0,05 % par leg par defaut ;
- DEX (satellite) : taille de l'ordre / liquidite du pool, borne a 3 % (modele AMM x*y=k).

Le slippage est inclus dans le prix de fill des positions paper, donc dans le PnL.`,
  },
  kill_switch: {
    id: "kill_switch",
    label: "Kill switch",
    short:
      "Interrupteur global : plus aucune nouvelle entree sur aucun moteur tant qu'il est actif.",
    full: `Le **kill switch** est declenche automatiquement par le monitor risk (drawdown journalier > 5 %) ou a la main depuis la page Journal. Il est persistant (survit a un redemarrage) et n'est leve que par un humain.

Il bloque les entrees, pas les sorties : les positions ouvertes continuent d'etre gerees par leurs regles de sortie. Chaque activation ecrit un evenement risk et envoie une notification Discord si configuree.`,
  },
  reconcile: {
    id: "reconcile",
    label: "Reconciliation",
    short:
      "Comparaison toutes les 5 minutes entre les positions declarees en base et celles de l'exchange.",
    full: `La **reconciliation** verifie que ce que le control plane croit detenir correspond a la realite de l'exchange (via ccxt, cles en lecture). Un ecart non explique (quantite differente, position manquante ou inattendue) declenche l'arret du moteur concerne et un evenement risk critique.

En paper, il n'y a pas d'exchange reel : la reconciliation est marquee "skipped (paper)". Elle devient obligatoire avant tout passage en reel (zero ecart non explique sur 8 semaines).`,
  },
  paper: {
    id: "paper",
    label: "Paper / dry-run",
    short:
      "Simulation avec des donnees de marche reelles mais des ordres fictifs : aucun argent engage.",
    full: `En mode **paper** (ou dry-run pour Freqtrade), la plateforme lit les prix et funding reels, applique ses regles et simule les executions (frais + slippage) sans envoyer d'ordre a un exchange.

C'est le mode par defaut. Le passage en **live** exige un basculement explicite (voir "Mode live").`,
  },
  live: {
    id: "live",
    label: "Mode live",
    short: "Ordres reels envoyes aux exchanges avec de l'argent reel.",
    full: `Le mode **live** s'active uniquement par l'interrupteur de la page Configuration, en tapant la phrase de confirmation (jamais par la plateforme ni par un agent).

Le retour en paper est immediat en un clic. Les criteres de passage en reel sont dans le guide (Sharpe > 1 sur 8 semaines de paper, zero ecart de reconciliation, zero erreur non geree, kill switch teste).`,
  },
  core: {
    id: "core",
    label: "Core",
    short: "Poche principale (90 % du capital) : funding arbitrage delta neutre.",
    full: `Le **core** vise un revenu regulier a faible risque en encaissant le funding des perpetuels : long spot + short perp sur les paires ou le funding annualise net depasse le seuil, au maximum 5 paires et 20 % du capital core par paire.

En paper, il tourne dans le control plane (moteur \`core_paper\`) avec les memes regles que le backtest. En live, il est prevu sur Hummingbot.`,
  },
  satellite: {
    id: "satellite",
    label: "Satellite",
    short:
      "Poche speculative plafonnee a 10 % du capital : nouveaux tokens, apres filtres et validation humaine.",
    full: `Le **satellite** cherche quelques multiples sur des tokens recents. Pipeline : sourcing automatique, six filtres durs (liquidite, contrat, holders, age, volume, listing CEX), score LLM 0-100, puis **validation humaine** obligatoire avant chaque achat (bouton Approuver, expiration 24 h).

Taille : 2 % du capital total par token, 5 tokens maximum. Sorties mecaniques : stop -40 %, prise de profit de 50 % a +100 % puis trailing 30 %, sortie a 60 jours, sortie forcee si un filtre repasse rouge. Comptabilite isolee : la poche peut aller a zero sans toucher le core.`,
  },
  liquidity: {
    id: "liquidity",
    label: "Liquidite",
    short:
      "Montant disponible dans les pools ou le carnet pour acheter ou vendre sans deplacer le prix.",
    full: `Pour un token DEX, la **liquidite** est la valeur en USD deposee dans ses pools (somme des paires DexScreener). Filtre dur : au moins 500 000 USD. En dessous, un ordre de quelques centaines d'USD deplace le prix et la sortie est incertaine.`,
  },
  volume_ratio: {
    id: "volume_ratio",
    label: "Volume 24 h / liquidite",
    short: "Activite reelle du marche rapportee a sa taille.",
    full: `Un token avec beaucoup de liquidite mais aucun volume est un marche mort (ou une liquidite artificielle). Filtre dur : volume 24 h >= 20 % de la liquidite. Un ratio enorme (10x) est en revanche un signe possible de wash trading : le score LLM en tient compte.`,
  },
  holders: {
    id: "holders",
    label: "Top 10 holders",
    short: "Part de la supply detenue par les 10 plus gros portefeuilles.",
    full: `Si dix wallets detiennent plus de 50 % de la supply, une seule vente peut effondrer le prix (ou un "rug pull"). Donnee fournie par GoPlus. Filtre dur : <= 50 %. Donnee absente = rejet.`,
  },
  contract_check: {
    id: "contract_check",
    label: "Contrat verifie / mint illimite",
    short: "Le code du token est public et la supply ne peut pas etre gonflee a volonte.",
    full: `Un contrat **non verifie** (code source non publie) ou avec une fonction de **mint illimite** (le createur peut emettre de nouveaux tokens) est rejete d'office. Verification via GoPlus (is_open_source, is_mintable sur EVM ; autorite de mint sur Solana). Les taxes cachees et honeypots remontent aussi dans les donnees de securite.`,
  },
  age: {
    id: "age",
    label: "Age du token",
    short: "Temps ecoule depuis la creation du premier pool.",
    full: `Filtre dur : au moins **72 heures**. On laisse passer le pump initial et les premieres heures ou la plupart des tokens meurent. L'age est calcule depuis la date de creation de la plus ancienne paire DexScreener.`,
  },
  cex_listing: {
    id: "cex_listing",
    label: "Listing CEX",
    short: "Cotation sur un exchange centralise de premier ou second rang.",
    full: `Un token liste (ou annonce) sur Binance, OKX, Bybit, Coinbase, Kraken, KuCoin, Gate ou Bitget dans les 30 derniers jours a passe une due diligence minimale et dispose d'une liquidite de sortie. Filtre dur : listing ou annonce dans la fenetre de 30 jours. Les annonces sont collectees automatiquement.`,
  },
  fdv: {
    id: "fdv",
    label: "FDV",
    short: "Fully Diluted Valuation : prix x supply totale (y compris tokens non encore emis).",
    full: `La **FDV** donne la valorisation si tous les tokens etaient en circulation. Un ecart enorme entre capitalisation circulante et FDV annonce des deblocages a venir qui pesent sur le prix. Le score LLM l'utilise dans l'axe "traction".`,
  },
  llm_score: {
    id: "llm_score",
    label: "Score LLM",
    short:
      "Note 0-100 de qualite fondamentale, produite par un modele de langage sur les survivants des filtres.",
    full: `Le **score LLM** evalue six axes : equipe, backers, utilite, traction mesurable, coherence des news, absence de signaux de shill. La justification JSON est stockee et affichee.

Le score est un **input** des regles (seuil 70), jamais une decision : l'entree exige aussi les six filtres verts et une approbation humaine. Chaque appel est journalise avec son cout.`,
  },
  approval: {
    id: "approval",
    label: "Approbation humaine",
    short: "Validation manuelle obligatoire avant tout achat satellite, valable 24 h.",
    full: `Un candidat eligible passe en **attente d'approbation**. Un humain clique Approuver (ou Rejeter avec un motif). Sans decision sous 24 h, le candidat expire. Une fois approuve, le moteur entre au prochain tick d'execution (5 min) si un slot et du cash sont disponibles.`,
  },
  stop_loss: {
    id: "stop_loss",
    label: "Stop loss",
    short: "Sortie automatique quand la perte atteint un seuil (-40 % pour le satellite).",
    full: `Le **stop loss** limite la perte maximale par position. Satellite : -40 % par rapport au prix d'entree. Le core n'a pas de stop de prix (delta neutre) mais des sorties sur funding et distance de liquidation.`,
  },
  take_profit: {
    id: "take_profit",
    label: "Take profit partiel",
    short: "Vente de la moitie de la position quand elle a double.",
    full: `A **+100 %**, le satellite vend 50 % de la position : la mise initiale est recuperee, le reste court avec un trailing stop. Une position qui a atteint le TP n'est plus soumise a la sortie temporelle de 60 jours.`,
  },
  trailing_stop: {
    id: "trailing_stop",
    label: "Trailing stop",
    short:
      "Stop qui suit le plus haut atteint : sortie si le prix retombe de 30 % depuis ce plus haut.",
    full: `Apres la prise de profit partielle, le **trailing stop** protege les gains : on memorise le plus haut (high water mark) et on sort si le prix perd 30 % depuis ce plus haut. Il monte avec le prix, ne redescend jamais.`,
  },
  time_exit: {
    id: "time_exit",
    label: "Sortie temporelle",
    short: "Fermeture automatique apres 60 jours sans prise de profit.",
    full: `Un token qui n'a pas double en 60 jours a probablement rate sa fenetre : le capital est libere pour un autre candidat. La regle ne s'applique pas si le take profit a deja ete atteint.`,
  },
  filter_red: {
    id: "filter_red",
    label: "Filtre repasse rouge",
    short: "Sortie forcee quand un filtre dur echoue de nouveau sur une position ouverte.",
    full: `Les six filtres sont re-evalues toutes les heures sur les positions satellite ouvertes. Si l'un d'eux passe rouge (liquidite retiree, mint active, concentration), la position est fermee au prochain tick d'execution, quel que soit le PnL.`,
  },
  inputs: {
    id: "inputs",
    label: "Inputs de decision",
    short: "Toutes les donnees vues par la regle au moment d'ouvrir la position.",
    full: `Chaque position stocke ses **inputs** (funding, prix, seuils, parametres, score, filtres, approbateur) au moment de la decision. Sans inputs, pas de position (regle 4). C'est ce qui permet d'expliquer a posteriori "pourquoi ouverte" et de comparer attendu et realise. La narration en francais est generee uniquement a partir de ces inputs.`,
  },
  backtest: {
    id: "backtest",
    label: "Backtest",
    short: "Simulation d'une strategie sur des donnees historiques, frais inclus.",
    full: `Un **backtest** rejoue les regles sur le passe pour mesurer rendement, Sharpe, drawdown et rotations. Ses limites : biais de survie, surapprentissage des parametres, execution idealisee. D'ou le walk-forward pour le labo et le run paper de 8 semaines avant tout capital reel.`,
  },
  walk_forward: {
    id: "walk_forward",
    label: "Walk-forward",
    short: "Optimisation sur une fenetre, test sur la fenetre suivante, en glissant dans le temps.",
    full: `Le **walk-forward** evite le surapprentissage : les parametres sont optimises (hyperopt) sur 12 mois, puis testes sur les 3 mois suivants jamais vus, et on glisse de 3 mois. Seuls les resultats **hors echantillon** (OOS, out of sample) comptent. Une strategie doit rester positive sur la majorite des fenetres.`,
  },
  hyperopt: {
    id: "hyperopt",
    label: "Hyperopt",
    short: "Recherche automatique des meilleurs parametres d'une strategie Freqtrade.",
    full: `**Hyperopt** teste des combinaisons de parametres (longueurs d'EMA, canaux, seuils) et garde celle qui maximise une fonction objectif (ici le Sharpe). Utilise seulement sur la fenetre d'entrainement du walk-forward : optimiser sur toute l'histoire donnerait des resultats trompeurs.`,
  },
  oos: {
    id: "oos",
    label: "Hors echantillon (OOS)",
    short: "Resultats mesures sur des donnees que l'optimisation n'a jamais vues.",
    full: `**OOS** (out of sample) : la seule mesure honnete d'une strategie optimisee. Sur la page Backtests, les colonnes "OOS" agregent les fenetres de test du walk-forward.`,
  },
  ema: {
    id: "ema",
    label: "EMA",
    short:
      "Moyenne mobile exponentielle : moyenne des prix qui donne plus de poids aux bougies recentes.",
    full: `Une **EMA** de 20 periodes lisse le prix en ponderant davantage les dernieres bougies. Strategie EMA cross : achat quand l'EMA rapide passe au-dessus de l'EMA lente (tendance haussiere), vente au croisement inverse. Filtre EMA 200 : n'acheter que si le prix est au-dessus de la tendance longue.`,
  },
  donchian: {
    id: "donchian",
    label: "Canal de Donchian",
    short:
      "Plus haut et plus bas des N dernieres bougies ; achat sur cassure du haut, vente sur cassure du bas.",
    full: `Le **canal de Donchian** est la strategie de suivi de tendance la plus simple : entrer quand le prix depasse son plus haut de N periodes (55 par defaut), sortir quand il casse son plus bas de M periodes (20). Parametres optimises par hyperopt dans le labo.`,
  },
  sentiment: {
    id: "sentiment",
    label: "Score de sentiment",
    short:
      "Note quotidienne entre -1 et +1 par paire, produite par l'agent de veille a partir des news.",
    full: `L'agent de veille lit les titres des dernieres 24 h et attribue a chaque paire un **sentiment** de -1 (tres negatif) a +1. Le score est exporte dans un CSV lu par la strategie NewsSentiment de Freqtrade comme un indicateur externe. Freqtrade n'appelle jamais le LLM : la regle d'entree reste mecanique (EMA cross + sentiment >= seuil).`,
  },
  agent: {
    id: "agent",
    label: "Agent LLM",
    short:
      "Programme qui appelle un modele de langage pour sourcer, scorer, expliquer ou analyser. Jamais pour decider.",
    full: `Quatre agents : veille (quotidien), scoring satellite, explication des positions, post-mortem hebdomadaire. Chaque appel est journalise (modele, tokens, cout, reponse) et plafonne par un budget quotidien. Sans cle API, les agents fonctionnent en mode degrade (narration deterministe, sentiment neutre, rapport factuel). Aucun agent n'est dans la boucle d'achat ou de vente.`,
  },
  postmortem: {
    id: "postmortem",
    label: "Post-mortem",
    short:
      "Rapport hebdomadaire : ce qui a marche, ce qui n'a pas marche, hypotheses d'amelioration.",
    full: `Chaque lundi, l'agent lit les positions, evenements risk et PnL de la semaine passee et redige un rapport avec des **hypotheses** (parametre, valeur proposee, justification, backtest requis). Rien n'est applique automatiquement : un humain decide apres backtest.`,
  },
  strategy_params: {
    id: "strategy_params",
    label: "Parametres de strategie",
    short: "Seuils et tailles versionnes en base ; chaque changement cree une nouvelle version.",
    full: `Les seuils (entree, sortie, tailles, limites risk) sont stockes dans la table strategy_params par moteur et par version. La version active est celle utilisee par les moteurs. Modifier un seuil de risk exige une decision ecrite dans docs/decisions.md.`,
  },
  goplus: {
    id: "goplus",
    label: "GoPlus",
    short:
      "Service public d'audit automatique de contrats de tokens (mint, taxes, honeypot, holders).",
    full: `**GoPlus Security** expose une API gratuite qui analyse un contrat : code verifie, fonction de mint, proxy, taxes d'achat et de vente, honeypot, repartition des holders. La plateforme l'utilise pour les filtres "contrat" et "holders". Aucune cle necessaire.`,
  },
  dexscreener: {
    id: "dexscreener",
    label: "DexScreener",
    short: "Agregateur public des paires DEX : prix, liquidite, volume, date de creation.",
    full: `**DexScreener** fournit les nouveaux profils et boosts de tokens (source du sourcing) et les donnees de marche par token (liquidite, volume 24 h, prix, FDV, date de creation du pool). Aucune cle necessaire. Le prix satellite en paper vient de la.`,
  },
  hummingbot: {
    id: "hummingbot",
    label: "Hummingbot",
    short: "Moteur open source de trading algorithmique, prevu pour executer le core en live.",
    full: `**Hummingbot** implemente nativement une strategie de funding rate arbitrage et les connecteurs Bybit spot et perp. Il tourne dans son propre conteneur (hummingbot-api) et le control plane lit ses positions et son PnL. Faute de paper trading natif pour les perps, le paper du core est simule dans le control plane avec les memes regles.`,
  },
  freqtrade: {
    id: "freqtrade",
    label: "Freqtrade",
    short:
      "Bot open source de trading sur bougies, utilise uniquement comme laboratoire en dry-run.",
    full: `**Freqtrade** sert a tester des idees (tendance, news) avec son backtester et son hyperopt. Il est force en dry-run : il ne peut pas passer d'ordre reel. Une strategie ne sort du labo que si son walk-forward donne un Sharpe > 1 et bat le BTC hold net de frais, avec une decision ecrite.`,
  },
  ccxt: {
    id: "ccxt",
    label: "ccxt",
    short: "Bibliotheque qui parle a tous les exchanges avec une seule API.",
    full: `**ccxt** unifie l'acces aux exchanges (prix, funding, bougies, positions, ordres). La plateforme l'utilise pour les donnees publiques Bybit (aucune cle) et, en live, pour la reconciliation avec des cles en lecture / trade only.`,
  },
  api_key: {
    id: "api_key",
    label: "Cle API (trade only)",
    short: "Identifiant qui autorise un programme a agir sur un compte, avec des droits limites.",
    full: `Une cle API d'exchange doit etre creee avec les droits minimaux : **trade only** (spot + derivatives), **retrait desactive**, et si possible une **liste blanche d'IP**. Les cles sont stockees chiffrees sur le serveur (page Configuration), jamais en base de donnees ni dans le depot git.`,
  },
  cost_basis: {
    id: "cost_basis",
    label: "Prix de revient moyen",
    short:
      "Cout moyen d'achat d'une unite detenue, frais inclus, qui sert a calculer le PnL latent.",
    full: `Le **prix de revient moyen pondere** additionne le cout de chaque achat (quantite x prix + frais) et le divise par la quantite detenue. Une vente ne le modifie pas : elle realise un PnL egal au produit de la vente, frais deduits, moins le prix de revient des unites vendues.

- **PnL latent** = quantite detenue x (prix actuel - prix de revient).
- **PnL realise** = somme des gains et pertes des ventes.

Sur la page Revolut X, les avoirs arrives sans ordre d'achat dans l'historique (depot, transfert depuis l'app Revolut) n'ont **pas de prix de revient** : ils sont valorises mais exclus du PnL et des stops.`,
  },
  win_rate: {
    id: "win_rate",
    label: "Taux de ventes gagnantes",
    short: "Part des ventes realisees avec un gain par rapport au prix de revient.",
    full: `Chaque vente est **gagnante** si son PnL realise (frais inclus) est positif, **perdante** sinon. Le taux seul ne suffit pas : une strategie de tendance gagne souvent moins d'une fois sur trois mais avec des gains plus gros que les pertes.

Le **profit factor** complete la lecture : somme des gains / somme des pertes. Au-dessus de 1, les gains couvrent les pertes.`,
  },
  maker_taker: {
    id: "maker_taker",
    label: "Maker / taker",
    short:
      "Un ordre qui attend dans le carnet (maker) paie moins de frais qu'un ordre execute immediatement (taker).",
    full: `- **Maker** : ordre limite qui ajoute de la liquidite et attend d'etre execute. Revolut X : 0 % de frais.
- **Taker** : ordre au marche, ou limite execute immediatement contre le carnet. Revolut X : 0,09 %.

Les couts estimes des recommandations supposent un ordre taker (hypothese prudente) plus un demi-spread de slippage.`,
  },
  wallet: {
    id: "wallet",
    label: "Wallet dedie",
    short:
      "Portefeuille on-chain separe, plafonne, dont la cle ne quitte jamais le serveur d'execution.",
    full: `Pour l'execution DEX du satellite (Solana via Jupiter, EVM via 0x/1inch), on utilise un **wallet dedie** cree pour la plateforme, alimente avec au plus la poche satellite plus le gas. Sa cle privee reste sur le serveur d'execution, jamais dans le control plane public. En paper, aucun wallet n'est necessaire.`,
  },
};

export function term(id: string): GlossaryEntry | undefined {
  return GLOSSARY[id];
}
