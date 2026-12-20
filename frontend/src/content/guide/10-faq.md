# Questions frequentes

## Pourquoi le core n'ouvre aucune position ?

Parce que le funding annualise net des 20 paires suivies est sous le seuil d'entree (10 %). C'est le comportement attendu dans un regime de funding bas ; le backtest montre 0 entree sur les 12 derniers mois. Le dashboard reste plat, le cash est intact.

## Pourquoi presque tous les candidats satellite sont rejetes ?

Les sources remontent surtout des tokens de quelques heures avec quelques milliers de dollars de liquidite. Les filtres durs (500 k USD de liquidite, 72 h, listing CEX) sont faits pour les ecarter. Un candidat en attente d'approbation par mois est un bon rythme.

## Le LLM peut-il acheter ou vendre ?

Non. Aucun appel LLM n'existe dans les modules de strategie, de risk ou d'execution. Le score LLM est un input parmi d'autres, et l'achat satellite exige un clic humain.

## Ou sont mes cles ?

Chiffrees dans `data/secrets.json.enc` sur le serveur, jamais en base ni dans git. Voir "Comptes et wallets".

## Comment passer en live ?

Voir "Passage en reel". Il suffit de l'interrupteur de Configuration et de la phrase de confirmation, apres la checklist.

## Comment arreter tout de suite ?

Journal > Kill switch (bloque les entrees), puis Dashboard > Stop sur chaque moteur (les positions restent, plus aucune action), ou `make down` pour tout eteindre. En live, les positions ouvertes sur l'exchange restent : les fermer depuis l'exchange si necessaire.

## Que se passe-t-il si le backend s'arrete pendant la nuit ?

Rien n'est perdu : les positions et l'etat sont en base. Les jobs ne tournent pas pendant l'arret (pas de sortie, pas de funding accru) ; au redemarrage, le funding manque est rattrape a partir de l'historique public, les regles reprennent au tick suivant.

## Comment changer un seuil ?

Ecrire la decision dans docs/decisions.md, puis creer une nouvelle version dans strategy_params. Les seuils de risk suivent la meme regle.

## Les chiffres du paper sont-ils realistes ?

Frais et slippage sont inclus. Ce qui manque au paper : les rejets d'ordre, la latence, les fills partiels, le slippage reel en marche stresse. D'ou le premier palier de 100 EUR pour les mesurer.


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
