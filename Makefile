# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
.PHONY: dock-app backtest-autobot setup test test-backend test-frontend lint dev dev-local dev-backend dev-frontend backtest backtest-revolutx backfill up down logs ps

BACKEND=cd backend && uv run
FRONTEND=cd frontend && npm

setup:
	cd backend && uv sync
	cd frontend && npm install
	mkdir -p data/backtests

lint:
	$(BACKEND) ruff check .
	$(BACKEND) ruff format --check .
	$(BACKEND) mypy
	$(FRONTEND) run lint
	$(FRONTEND) run typecheck

test-backend:
	$(BACKEND) ruff check .
	$(BACKEND) ruff format --check .
	$(BACKEND) mypy
	$(BACKEND) pytest -q

test-frontend:
	$(FRONTEND) run lint
	$(FRONTEND) run typecheck
	$(FRONTEND) test

test: test-backend test-frontend

dev-backend:
	$(BACKEND) uvicorn app.main:app --reload --port 8100

dev-frontend:
	$(FRONTEND) run dev

# Tout en conteneurs : backend :8100, frontend :5174, hummingbot-api :8001, freqtrade :8081
dev:
	docker compose -f infra/docker-compose.yml up --build

# Sans Docker (developpement) : backend :8100 et frontend :5174 en local
dev-local:
	@echo "Backend sur :8100, frontend sur :5174 (Ctrl+C pour arreter les deux)"
	@trap 'kill 0' INT TERM; \
	( $(MAKE) dev-backend ) & ( $(MAKE) dev-frontend ) & wait

logs:
	docker compose -f infra/docker-compose.yml logs -f --tail=100

ps:
	docker compose -f infra/docker-compose.yml ps

backfill:
	$(BACKEND) python scripts/backfill_funding.py
	$(BACKEND) python scripts/backfill_ohlcv.py

backtest:
	$(BACKEND) python scripts/backtest_funding_arb.py

# Regles du conseiller Revolut X sur l'historique spot stocke (ADR-018)
backtest-revolutx:
	$(BACKEND) python scripts/backtest_revolutx_advisor.py

# AutoCryptoBot (ADR-028) : walk-forward journalier / horaire, verdict informatif
backtest-autobot:
	$(BACKEND) python scripts/backtest_autobot.py

up:
	docker compose -f infra/docker-compose.yml up -d --build

down:
	docker compose -f infra/docker-compose.yml down

# --- Freqtrade (labo dry-run) -----------------------------------------------------
FT_IMG=freqtradeorg/freqtrade:stable
FT_RUN=docker run --rm -v $(PWD)/infra/freqtrade/user_data:/freqtrade/user_data -v $(PWD)/infra/freqtrade/config.dryrun.json:/freqtrade/config.dryrun.json:ro $(FT_IMG)
STRATEGY?=TrendEmaCross
FT_DAYS?=1100

ft-download:
	$(FT_RUN) download-data --config /freqtrade/config.dryrun.json --timeframe 1h --days $(FT_DAYS)

ft-backtest:
	$(FT_RUN) backtesting --config /freqtrade/config.dryrun.json --strategy $(STRATEGY) --timeframe 1h --export trades

ft-walkforward:
	cd backend && uv run python scripts/freqtrade_walkforward.py --strategy $(STRATEGY)

# --- macOS : app Dock (ouvre l'UI si la pile tourne, sinon `make dev` dans Terminal)
# Icone : robot du logo -> infra/macos/AppIcon.icns via frontend/scripts/build-brand.sh
DOCK_APP?=$(HOME)/Applications/Maz CryptoBot.app
OLD_DOCK_APP=$(HOME)/Applications/Crypto Platform.app

dock-app:
	mkdir -p "$(HOME)/Applications"
	rm -rf "$(OLD_DOCK_APP)"
	sed "s|__REPO__|$(PWD)|" infra/macos/MazCryptoBot.applescript.in > /tmp/crypto-platform-dock.applescript
	rm -rf "$(DOCK_APP)"
	osacompile -o "$(DOCK_APP)" /tmp/crypto-platform-dock.applescript
	cp infra/macos/AppIcon.icns "$(DOCK_APP)/Contents/Resources/applet.icns"
	rm -f "$(DOCK_APP)/Contents/Resources/Assets.car"
	-/usr/libexec/PlistBuddy -c "Delete :CFBundleIconName" "$(DOCK_APP)/Contents/Info.plist"
	codesign --force --deep --sign - "$(DOCK_APP)"
	touch "$(DOCK_APP)"
	@if defaults read com.apple.dock persistent-apps | grep -q "Maz%20CryptoBot.app"; then \
		killall Dock; \
		echo "Deja dans le Dock (icone rafraichie)"; \
	else \
		defaults write com.apple.dock persistent-apps -array-add "<dict><key>tile-data</key><dict><key>file-data</key><dict><key>_CFURLString</key><string>file://$$(python3 -c 'import sys,urllib.parse;print(urllib.parse.quote(sys.argv[1]))' "$(DOCK_APP)")/</string><key>_CFURLStringType</key><integer>15</integer></dict></dict></dict>"; \
		killall Dock; \
		echo "Ajoute au Dock"; \
	fi
