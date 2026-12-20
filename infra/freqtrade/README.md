# Freqtrade (laboratoire, dry-run uniquement)

Role : tester des idees de strategies sur bougies sans risquer un euro. `dry_run` est force a
`true` dans `config.dryrun.json` et le control plane refuse tout autre mode (adaptateur en
lecture seule, `backend/app/engines/freqtrade.py`).

Strategies (`user_data/strategies/`) :
- `TrendEmaCross` : croisement EMA rapide / lente, filtre de tendance EMA 200
- `TrendDonchian` : cassure du canal de Donchian, sortie sur le canal bas
- `NewsSentiment` : tendance + score de sentiment quotidien par paire lu dans
  `user_data/data/sentiment.csv` (produit par l'agent de veille, phase 6). Aucun appel LLM
  depuis Freqtrade.

## Commandes (image `freqtradeorg/freqtrade:stable`)

```
# donnees 3 ans, 1h, spot Bybit
make ft-download
# backtest simple
make ft-backtest STRATEGY=TrendEmaCross
# walk-forward (train 12 mois / test 3 mois glissant) avec hyperopt sur le train
cd backend && uv run python scripts/freqtrade_walkforward.py --strategy TrendEmaCross
# dry-run (profil compose)
docker compose -f infra/docker-compose.yml up -d freqtrade
```

`config.dryrun.json` est versionne (aucune cle). Les fichiers `config*.json` supplementaires
sont ignores par git (cles locales).
