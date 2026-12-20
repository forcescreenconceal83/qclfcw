# Agents LLM et couts

## Ce qu'ils font, ce qu'ils ne font pas

Les agents appellent un modele de langage (Anthropic ou OpenAI, au choix dans Configuration) pour :

- **Veille** (quotidien 06:30 UTC) : resume des news des 24 h, score de sentiment par paire exporte pour Freqtrade, alertes si un exchange change ses regles (funding, marge, listing).
- **Scoring satellite** : note 0-100 avec justification, uniquement sur les tokens qui ont passe les filtres.
- **Explication** (10 min) : narration en francais de chaque position a l'ouverture et a la fermeture, construite uniquement a partir des inputs stockes. Interdit d'inventer un fait absent.
- **Post-mortem** (lundi) : rapport hebdo et hypotheses.

Aucun agent n'achete ni ne vend. Aucun appel LLM n'existe dans les modules strategies, risk ou engines.

## Journal et budget

Chaque appel est enregistre (agent, modele, tokens, cout estime, reponse brute, erreur) et visible dans Journal > Appels agents. Un **budget quotidien** en USD (5 par defaut) bloque les appels une fois atteint ; les taches concernees sont simplement differees.

## Sans cle

La plateforme fonctionne : narration deterministe depuis les inputs, sentiment neutre, rapport factuel sans hypothese, candidats en attente de score.

## Choisir un fournisseur

- **Anthropic** : modele par defaut `claude-sonnet-5` (bon rapport qualite / cout pour du JSON structure).
- **OpenAI** : modele par defaut `gpt-4o-mini` ; changer dans Configuration.

Les prix indicatifs par million de tokens servent au calcul du cout journalise ; les ajuster si le fournisseur change ses tarifs.


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
