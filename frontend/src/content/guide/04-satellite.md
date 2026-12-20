# Satellite : nouveaux tokens

## Principe

Une poche speculative plafonnee (10 % du capital), a comptabilite isolee, qui peut aller a zero sans toucher le core. Une news ne declenche jamais un achat : elle alimente une liste de candidats qui passent des filtres durs, puis un score, puis une validation humaine.

## Etapes

1. **Sourcing** (6 h) : DexScreener, CoinGecko, annonces Binance / OKX / Bybit, CryptoPanic. Une fiche par token.
2. **Filtres durs** (1 h, code) :
   - liquidite >= 500 000 USD
   - contrat verifie, pas de mint illimite (GoPlus)
   - top 10 holders <= 50 %
   - age >= 72 h
   - volume 24 h >= 20 % de la liquidite
   - listing ou annonce CEX tier 1-2 dans les 30 jours
     Un echec = rejet. Donnee absente = rejet.
3. **Score LLM** 0-100 : equipe, backers, utilite, traction, coherence des news, signaux de shill. Justification stockee.
4. **Approbation humaine** : score >= 70 et filtres verts mettent le candidat en attente ; un humain approuve ou rejette dans les 24 h (page Candidats).
5. **Entree** au tick suivant : 2 % du capital total, ordre limite, 5 tokens maximum, slippage simule = taille / liquidite.
6. **Sorties** (5 min) : stop -40 % ; prise de profit de 50 % a +100 % puis trailing 30 % sous le plus haut ; sortie a 60 jours sans prise de profit ; sortie forcee si un filtre repasse rouge.

## Ce qu'on observe en pratique

La quasi-totalite des tokens sources sont des memecoins de quelques heures avec quelques milliers de dollars de liquidite : rejetes. Le filtre "listing CEX" est le plus selectif. Une poignee de candidats par mois atteint le score.

## Validation de la poche

Hypothese a valider en paper : sur 100 tokens filtres, quelques x5-x10 doivent compenser les pertes. Si apres 3 mois la poche est sous -30 %, le risk arrete le moteur satellite. Le passage en reel du satellite n'est envisage qu'apres 3 mois de paper positif, et exigera un wallet dedie (voir "Comptes et wallets").


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
