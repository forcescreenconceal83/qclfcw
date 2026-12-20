# Hors phases : AutoCryptoBot

Référence : `docs/03-plan-discord-ux-marque.md` (lot 7) et ADR-028. Dépend des lots 4, 5 et 6 de `tasks/08-discord-ux-marque.md`.

Budget de 200 € au plus (plafond codé en dur), profil "courageux", IA qui oriente et encourage sans veto, au moins un signal quantitatif par entrée (règle 1).

## 7.1 Politique pure
- [x] `feat(agents): conviction IA pour autobot` (`agents/autobot_outlook.py`, `autobot_ai_views`)
- [x] `feat(autobot): politique pure` (`strategies/autobot.py`, tests d'abord : orientation IA, plafonds, stops, prises de profit, rotation horaire, idempotence)
- [x] `feat(risk): coupe-circuits autobot` (pause achats à -50 %, plus d'achat du jour à -25 %, anti-emballement, réconciliation, données périmées)

Porte : `make test` vert.

## 7.2 Backtest walk-forward
- [x] `feat(backtest): walk-forward autobot` (`make backtest-autobot`, variantes journalière et horaire, frais et slippage, scores IA neutres)
- [x] Verdict écrit dans ADR-028 et affiché sur la page

Porte : aucune. Le verdict informe, il ne bloque pas (décision du propriétaire).

Résultat (2026-09-14) : aucun avantage mesuré. Journalier -44,8 %, horaire -50,2 %, BTC hold -21,7 %, panier -61,2 % ; walk-forward -12,7 % contre -23,4 % pour BTC, seconde moitié sous BTC hold.

## 7.3 Mode ombre
- [x] `feat(engines): moteur autobot en mode ombre` (livre virtuel, contrefactuel sans IA, aucun ordre)
- [x] `feat(ui): page AutoCryptoBot`
- [x] `feat(notify): notifications autobot` (préfixe OMBRE ; livrées avec le moteur)

Porte : au moins 7 jours d'ombre, zéro erreur non gérée, zéro écart de livre.

Run #1 démarré en mode ombre le 2026-09-14 (200 EUR, 231 USD) : premier cycle réel sur 22 actifs, 10 achats simulés par livre, 16 convictions IA générées. Fin de la période minimale : 2026-09-21.

## 7.4 Mode réel
- [x] `feat(autobot): mode reel par l'interrupteur (ADR-030)` (ordres réels, réservations, suivi des exécutions, annulation, garde-fous, exclusion du conseiller)
- [x] `feat(ui): interrupteur reel AutoCryptoBot`

Décision du propriétaire (2026-09-15) : ni fichier `.autobot-live-confirmed`, ni durée d'ombre minimale ; seul garde-fou d'activation, le budget de 200 EUR au plus (et au plus le cash disponible). Activation par l'interrupteur Live AutoCryptoBot, jamais par l'assistant.

## 7.5 Suivi
- [ ] Revue à 30 jours (avec IA contre sans IA, frais, drawdown)
- [ ] Revue à 90 jours : continuer, ajuster ou arrêter


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
