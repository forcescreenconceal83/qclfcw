# Phase 0 : bootstrap

Objectif : repo qui build, teste et lance en local.

## Tâches
1. `backend/pyproject.toml` (uv ou poetry), deps : fastapi, uvicorn, sqlalchemy, pydantic-settings, apscheduler, ccxt, httpx, anthropic, structlog, pytest, ruff, mypy
2. `backend/app/core/config.py` : Settings Pydantic, `LIVE_TRADING=false` par défaut, `DB_PATH`, `ANTHROPIC_API_KEY`, `EXCHANGE`, clés API
3. `backend/app/core/db.py` : engine SQLite WAL, session factory
4. `backend/app/models/` : tables de `docs/02-spec-open-source.md` section 6.3
5. `backend/app/main.py` : FastAPI, route `GET /health`
6. `frontend/` : Vite + React + TS + Tailwind + shadcn, page vide qui appelle `/health`
7. `Makefile`, `.gitignore`, `.env.example`, `docs/decisions.md` (vide avec template)
8. `infra/docker-compose.yml` : service control-plane uniquement pour l'instant

## Fin de phase
- `make test` vert
- `make dev` affiche le frontend avec le statut du backend


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
