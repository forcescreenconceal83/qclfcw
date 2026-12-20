# Risk global et kill switch

## Limites (versionnees dans strategy_params, moteur `risk`)

| Limite                                | Seuil              | Action automatique                                |
| ------------------------------------- | ------------------ | ------------------------------------------------- |
| Drawdown journalier global            | -5 %               | Kill switch : plus aucune entree sur aucun moteur |
| Distance de liquidation du short core | < 20 %             | Reduction de la position de 50 % (les deux legs)  |
| Satellite sur 90 jours                | -30 %              | Arret du moteur satellite                         |
| Ecart de reconciliation               | > 1 % non explique | Arret du moteur concerne                          |

Le monitor tourne toutes les minutes. L'equity de debut de journee (UTC) sert de reference au drawdown.

## Kill switch

- Declenche automatiquement (drawdown) ou a la main (page Journal, avec une raison).
- Persistant : survit a un redemarrage.
- Bloque les entrees, pas les sorties.
- Leve uniquement par un humain.
- Chaque activation et chaque levee ecrit un evenement risk et notifie Discord (si configure).

Le tester au moins une fois pendant le run paper fait partie des criteres de passage en reel.

## Reconciliation

Toutes les 5 minutes, les positions en base sont comparees a celles de l'exchange (ccxt). En paper, il n'y a pas d'exchange : "skipped". En live, un ecart arrete le moteur et remonte en critique.

## Notifications Discord

Les messages partent dans un salon Discord par webhook (ADR-024). Envoi seul : rien ne pilote le trading depuis Discord.

1. Dans Discord : Parametres du salon > Integrations > Webhooks > Nouveau webhook. Choisir le salon, televerser le logo Maz CryptoBot comme avatar, puis **Copier l'URL du webhook**. Cette URL est un secret : quiconque la connait peut ecrire dans le salon.
2. Pour etre mentionne (notification push sur le telephone) : Parametres utilisateur > Avances > Mode developpeur, puis clic droit sur votre profil > **Copier l'identifiant utilisateur**.
3. Dans Configuration (icone engrenage) > onglet **Notifications** : activer Discord, coller l'URL et l'identifiant, choisir les categories envoyees et celles qui vous mentionnent, l'heure du resume quotidien (20:00 par defaut, heure de Paris).
4. Bouton **Tester** : un message de test arrive dans le salon.

Categories :

- **Alertes** : kill switch, reduction de short, arret du satellite, ecart de reconciliation, bascule paper / live, stop atteint sur un actif Revolut X, synchronisation Revolut X en erreur.
- **Ordres** : chaque ordre Revolut X envoye ou refuse.
- **Recommandations** : nouveaux conseils du conseiller Revolut X (seulement ce qui change d'un calcul a l'autre).
- **Opportunites** : opportunite speculative conseillee ou candidat qui passe tous les filtres.
- **Resumes** : resume quotidien, post-mortem hebdomadaire.
- **Satellite** : candidat a approuver, positions paper ouvertes et fermees.
- **Exploitation** : demarrage du backend, job en echec repete, budget LLM atteint.
- **AutoCryptoBot** : ordres, pauses et resume du bot.

Les messages rapproches d'une meme categorie sont regroupes (au plus un message toutes les 2 minutes), sauf les ordres et les alertes critiques. Les liens des messages ouvrent l'interface sur le Mac qui fait tourner la plateforme.

## Modifier un seuil

Ecrire d'abord la decision dans docs/decisions.md (contexte, decision, consequences), puis creer une nouvelle version des parametres. Le code refuse par convention de changer les seuils sans cette trace.


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
