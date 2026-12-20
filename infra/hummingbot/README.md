# Hummingbot (core, funding rate arbitrage)

Conteneurs : `hummingbot-api` (REST, port 8000 dans le conteneur, expose sur 8001 en local car 8000
est pris sur la machine de dev) + `hummingbot-broker` (MQTT) + `hummingbot-postgres`.
Voir `infra/docker-compose.yml` (profil `hummingbot`).

Le control plane parle a hummingbot-api via `HUMMINGBOT_API_URL`, `HUMMINGBOT_API_USER`,
`HUMMINGBOT_API_PASSWORD`, `HUMMINGBOT_BOT_NAME` (voir `backend/app/engines/hummingbot.py`).

## Paper vs live

Hummingbot n'a pas de paper trading natif pour les connecteurs perpetuels (ADR-007). En paper,
le core tourne dans le control plane (`core_paper`) avec les memes regles. Ce dossier prepare le
passage en live : la config du controller ci-dessous reprend les seuils retenus en phase 1
(ADR-008) : entree 10 % annualise, sortie 0 %, levier 1, 20 % du capital par paire, 5 paires max.

Les cles API (trade only, retrait desactive, IP whitelist) se renseignent dans hummingbot-api
(route `/accounts/add-credentials`), jamais dans ce repo. `conf/*_keys*` est ignore par git.

## Demarrage

```
docker compose -f infra/docker-compose.yml up -d hummingbot-api
# puis deployer le controller :
curl -u admin:admin -X POST http://localhost:8001/bot-orchestration/deploy-v2-controllers \
  -H 'Content-Type: application/json' \
  -d @infra/hummingbot/deploy.json
```

Les routes exactes de hummingbot-api evoluent : verifier `http://localhost:8001/docs` et ajuster
`backend/app/engines/hummingbot.py` avant le live (phase 7).
