# Comptes, cles et wallets

Cette page repond a la question : quels comptes et quels portefeuilles faut-il, et comment les configurer en securite.

## En paper (situation actuelle) : rien d'obligatoire

Le run paper lit des donnees publiques (Bybit, DexScreener, GoPlus, annonces des exchanges). Aucune cle d'exchange, aucun wallet. Les seules cles utiles sont :

- une cle **LLM** (Anthropic ou OpenAI) pour activer les agents ;
- un **webhook Discord** pour les notifications ;
- en option, une cle **CoinGecko** (demo) et une cle **CryptoPanic** pour elargir le sourcing.

## Pour le core en live : un compte exchange avec perps

> **Residents francais et EEE** : Bybit global refuse l'inscription ("IP address is not within Bybit's service zone"). Bybit EU ne propose que du spot (aucun perp), donc pas de funding arb possible. Les donnees publiques Bybit restent utilisables pour le paper. La piste live etudiee est Kraken (spot + Kraken Futures), qui demande du developpement avant usage (ADR-017).

Procedure pour un pays ou Bybit global est ouvert :

1. Ouvrir un compte **Bybit** (Unified Trading Account) et deposer des USDT. Premier palier prevu : 100 EUR.
2. Creer une cle API avec **uniquement** : Contract (trade) et Spot (trade). **Retrait desactive.** Liste blanche d'IP avec l'adresse du serveur.
3. Coller la cle et le secret dans Configuration > Exchange. Ils sont chiffres sur le serveur.
4. Renseigner la meme cle dans hummingbot-api (route `/accounts/add-credentials`, voir `infra/hummingbot/README.md`) : c'est Hummingbot qui execute le core en live.
5. Verifier la reconciliation pendant 48 h en paper avec la cle en lecture avant toute bascule.

Alternatives : OKX (memes droits, mais 3 mois d'historique public de funding ; en EEE, seuls les X-Perps sont accessibles et ccxt ne les expose pas encore) ou Kraken Futures (funding horaire, 1 an d'historique, pas de connecteur Hummingbot). Aucune des deux n'est branchee dans la plateforme aujourd'hui.

## Pour le satellite en live (V2, pas avant 3 mois de paper positif) : un wallet dedie

Le satellite achete sur des DEX. Il lui faut un **portefeuille on-chain dedie**, jamais votre wallet principal :

- **Solana** (Jupiter) : generer un keypair neuf (Phantom ou `solana-keygen`), l'alimenter en SOL pour le gas (0,1 SOL suffit) et en USDC pour la poche.
- **EVM / Base** (0x ou 1inch) : generer un wallet neuf (Rabby, MetaMask ou `cast wallet new`), l'alimenter en ETH sur Base pour le gas et en USDC.

Regles :

- Montant plafonne a la poche satellite (10 % du capital) plus le gas. La poche peut aller a zero.
- La **cle privee reste sur le serveur d'execution**, dans le stockage chiffre, jamais dans le depot, jamais dans le navigateur.
- Simulation de chaque transaction avant envoi (revert, taxe cachee).
- L'executeur DEX n'est pas encore implemente : la Configuration prevoit les champs, le moteur reste en paper.

## Stockage des secrets

Tout ce qui est saisi dans Configuration est chiffre (Fernet) dans `data/secrets.json.enc` avec une cle generee au premier demarrage dans `data/.secret-key` (permissions 600). Ces fichiers sont hors git. Sauvegarder les deux ensemble ; perdre la cle rend le fichier illisible (il suffit alors de ressaisir les secrets).

## Bonnes pratiques

- Un compte exchange dedie a la plateforme, separe de vos avoirs.
- 2FA sur le compte, cle API sans retrait, IP whitelist.
- Le dashboard n'est jamais expose sur Internet sans reverse proxy avec authentification.
- Faire tourner le paper 8 semaines et remplir la checklist de "Passage en reel" avant toute bascule.


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
