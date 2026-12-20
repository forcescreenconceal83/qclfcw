#!/bin/zsh
# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
# Lanceur pour l'app Dock Maz CryptoBot (make dock-app).
# Si le frontend repond deja (ou si les conteneurs tournent), ouvre l'UI sans relancer Compose.
# Sinon demarre OrbStack au besoin, puis `make dev` au premier plan (Ctrl+C arrete tout).

cd "${0:A:h}/../.." || exit 1

APP_URL="http://localhost:5174/revolut-x"
FRONTEND_URL="http://localhost:5174/"

export PATH="${HOME}/.orbstack/bin:/usr/local/bin:/opt/homebrew/bin:${PATH}"

frontend_up() { curl -s -m 2 -o /dev/null "${FRONTEND_URL}"; }

open_app() { open "${APP_URL}"; }

# docker info peut se figer si le daemon est bloque : delai maximal de 10 s
docker_ok() { perl -e 'alarm 10; exec @ARGV' docker info >/dev/null 2>&1; }

stack_running() {
  local running
  running="$(docker compose -f infra/docker-compose.yml ps --status running --format '{{.Service}}' 2>/dev/null)" || return 1
  print -r -- "${running}" | grep -qx frontend && print -r -- "${running}" | grep -qx control-plane
}

wait_and_open() {
  local i
  for i in {1..300}; do
    if frontend_up; then
      open_app
      return 0
    fi
    sleep 2
  done
  return 1
}

if frontend_up; then
  echo "Frontend deja disponible : ouverture de l'app, conteneurs inchanges."
  open_app
  exit 0
fi

if ! docker_ok; then
  echo "Docker ne repond pas : demarrage d'OrbStack..."
  open -a OrbStack
  for _ in {1..45}; do
    docker_ok && break
    sleep 2
  done
  if ! docker_ok; then
    echo "Docker toujours indisponible apres 90 s. Verifier OrbStack puis relancer."
    read -k1 "?Appuyer sur une touche pour fermer..."
    exit 1
  fi
fi

if stack_running; then
  echo "Conteneurs deja en cours : ouverture de l'app des que le frontend repond (sans relancer Compose)."
  if wait_and_open; then
    exit 0
  fi
  echo "Le frontend n'a pas repondu a temps. Conteneurs laisses tels quels."
  read -k1 "?Appuyer sur une touche pour fermer..."
  exit 1
fi

# ouverture du navigateur des que le frontend repond (10 minutes max, premier build compris)
(
  wait_and_open
) &!

echo "Lancement de la plateforme (make dev). Ctrl+C pour arreter."
exec make dev
