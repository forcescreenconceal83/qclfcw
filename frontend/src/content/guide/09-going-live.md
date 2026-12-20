# Passage en reel

## Ne pas se precipiter

Le mode live n'apporte rien tant que le paper n'a pas prouve la coherence du systeme. Le backtest du core conclut a un no-go dans le regime de funding 2024-2026 (ADR-008) : le premier palier reel n'a de sens que si le regime change ou si l'univers est elargi et re-backteste.

## Checklist (core uniquement, 100 EUR)

- [ ] 8 semaines de paper minimum (suivi hebdo dans tasks/STATUS.md)
- [ ] Sharpe du core > 1 sur la periode
- [ ] Zero ecart de reconciliation non explique
- [ ] Zero erreur d'execution non geree dans les journaux
- [ ] Kill switch teste au moins une fois en conditions reelles de paper
- [ ] Decision ecrite et signee dans docs/decisions.md
- [ ] Exchange accessible depuis votre pays choisi et signe (Bybit refuse les residents francais, voir ADR-017 : piste Kraken)
- [ ] Cle trade only, retrait desactive, IP whitelist, testee dans Configuration
- [ ] hummingbot-api demarre avec la cle et le controller funding arb deploye
- [ ] Discord configure et teste

## Bascule

1. Configuration (icone engrenage) > carte Modes live : basculer l'interrupteur Système sur Live et taper la phrase de confirmation exacte (la plateforme, ses agents et l'assistant de code ne basculent jamais seuls).
2. La barre du haut passe en rouge "LIVE". Les moteurs demarrent en mode live au prochain tick.

Le retour en paper est immediat : un clic sur le meme interrupteur (ADR-029).

## Apres la bascule

- 4 semaines a 100 EUR : tester fills, latence, erreurs API ; comparer au paper.
- Palier suivant seulement si les 4 semaines sont coherentes avec le paper.
- Satellite en reel : jamais avant 3 mois de paper positif, et avec un wallet dedie (voir "Comptes et wallets").


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
