# AI Arena : point d'étape du 2026-11-02

> **Mise à jour du 2026-11-03.** Docker tourne de nouveau et l'arène est en service dans le conteneur. Depuis ce point : plusieurs tours par nuit (ADR-033), 15 jours d'attente au coffre-fort au lieu de 30 (ADR-034), gain jugé par rapport au marché et 10 tours de 5 000 agents par nuit avec 70 à 90 % d'agents aléatoires (ADR-035). Trois générations jouées, aucun promu. Le point 1 (redémarrer OrbStack) est réglé ; les points 2 à 6 restent ouverts. État à jour : `docs/04-plan-ai-arena.md` et `docs/05-ai-arena-de-a-a-z.md`.

L'AI Arena est codée jusqu'à l'étage 2 inclus, mais elle ne tourne pas encore : Docker (OrbStack) est toujours figé. Elle compte 54 commits sur main, rien n'est poussé, et les tests passent (700 backend, 160 frontend). L'étage 3, l'argent réel, attend votre signature.

## Ce qui est fait (lots 10.0 à 10.11)

- **Une quatrième application dans le sélecteur, séparée des trois autres**, avec 9 pages : vue d'ensemble, classement, générations et leur détail, fiche agent, modèles, AI-Engine, données, réglages. Le Guide a un chapitre AI Arena.
- **Les données** : 12 mois de bougies minute sur 20 paires, mises à jour toutes les 5 minutes.
- **Les modèles téléchargés** : Kronos, Chronos-Bolt, Chronos-2 et CryptoBERT, plus un modèle LightGBM entraîné sur nos propres données. Une règle anti-triche les empêche d'être évalués sur une période qu'ils ont vue pendant leur entraînement, et chacun doit prouver qu'il améliore les résultats.
- **L'arène nocturne** :
  - stratégies décrites en JSON, simulation en deux passes (vectorbt pour le tri rapide, notre simulateur pour la passe fine) ;
  - juge anti-hasard et corrections contre le surapprentissage (ADR-032) ;
  - évolution des stratégies d'une nuit à l'autre.
- **L'AI-Engine** : il explique les classements, propose des hypothèses et des stratégies validées, et garde en mémoire les hypothèses déjà réfutées. Il ne passe aucun ordre.
- **L'étage 2** : les agents promus tradent en papier minute par minute. Revue de promotion chaque lundi, rétrogradation immédiate. Les agents éligibles passent en « prêt pour le réel », sans envoyer aucun ordre.

## Les résultats à ce jour sont négatifs, et c'est un vrai résultat

- Aucun agent ne bat durablement le simple fait de garder du BTC.
- Aucun modèle n'a montré d'apport : LightGBM prédit le bon sens du marché 49 à 51 % du temps.
- Le juge a bien bloqué les faux gagnants : 21 agents promus la nuit 2 avant la correction ADR-032, 0 après.

## Ce dont j'ai besoin de vous

1. **Redémarrer OrbStack.** Le backend et l'interface ne répondent plus, donc AutoCryptoBot et tous les jobs planifiés sont à l'arrêt. Une fois que c'est fait, je reconstruis l'image (avec libgomp1 pour LightGBM), je vérifie l'arène dans le navigateur et je lance la première génération réelle.
2. **Le nombre de trades exigé à l'étage 2.** Les meilleurs agents de l'étage 1 font environ 0,3 trade par jour. En 5 jours, ils n'atteindront jamais les 100 trades exigés, donc personne ne pourra être déclaré prêt pour le réel. Deux options :
   - favoriser à l'étage 1 des agents plus actifs ;
   - fixer le minimum de trades selon le rythme habituel de chaque agent.
3. **Le fournisseur LLM.** Votre configuration utilise OpenAI (`gpt-4o-mini`), pas Anthropic. M'autorisez-vous à l'utiliser pour l'AI-Engine ? Le coût est inférieur à 0,01 USD par nuit. Sans cela, l'AI-Engine ne fait que des explications automatiques et des mutations simples.
4. **Les seuils du juge et les bornes de la page Réglages.** J'ai gardé les valeurs par défaut :
   - au moins 50 trades et au plus 15 % de perte depuis un sommet ;
   - poids du Sharpe déflaté à 30 % et score de promotion à 0,5. Ensemble, ils rendent la promotion très difficile, c'est voulu.
5. **Les dates de fin d'entraînement des modèles.** Pour les modèles dont les auteurs ne publient pas cette date, j'ai pris la date de publication des poids. Préférez-vous les marquer « inconnue », ce qui les limiterait à l'étage 2 ?
6. **L'étage 3 (argent réel)**, quand vous voudrez le débloquer :
   - signer l'ADR-031 ;
   - ajouter l'exception à la règle 1 de CLAUDE.md ;
   - choisir le budget : 200 EUR propres à l'arène, ce que je propose, ou un budget partagé avec AutoCryptoBot.

## Encore ouvert dans les tâches

- La montée à 10 000 agents, à mesurer en conteneur.
- Les revues à 30 et 90 jours.

## Note

Un dossier de test de 530 Mo est resté dans le répertoire temporaire de la session : `<répertoire temporaire de la session>/vbt-venv`. Ma commande de suppression a été refusée par vos permissions. Vous pouvez l'effacer vous-même.

Références : `tasks/10-ai-arena.md`, `docs/04-plan-ai-arena.md`, ADR-031 et ADR-032 dans `docs/decisions.md`.


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
