#!/usr/bin/env bash
set -euo pipefail

# Redeploy script for media-bot
# - Rebuilds the image with current code
# - Restarts services via Docker Compose
# Usage:
#   ./redeploy.sh                # normal rebuild + up
#   NO_CACHE=1 ./redeploy.sh     # force no-cache rebuild
#   QUIET=1 ./redeploy.sh        # less verbose output

log() { if [[ "${QUIET:-0}" != "1" ]]; then echo -e "$@"; fi }

die() { echo "ERROR: $*" >&2; exit 1; }

has_cmd() { command -v "$1" >/dev/null 2>&1; }

# Resolve script directory
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
COMPOSE_FILE="$SCRIPT_DIR/docker-compose.yml"
[[ -f "$COMPOSE_FILE" ]] || die "docker-compose.yml не найден по пути: $COMPOSE_FILE"

# Choose docker compose command (v2 'docker compose' preferred)
if has_cmd docker && docker compose version >/dev/null 2>&1; then
  DC=(docker compose)
elif has_cmd docker-compose; then
  DC=(docker-compose)
else
  die "Не найден docker compose. Установите Docker Desktop/Engine."
fi

# Check Docker is available
if ! has_cmd docker; then die "Docker не установлен или недоступен в PATH"; fi
if ! docker info >/dev/null 2>&1; then die "Docker daemon не запущен. Запустите Docker и повторите попытку."; fi

log "\n==> Сервис: media-bot"
log "==> Файл Compose: $COMPOSE_FILE"

# Build args
BUILD_ARGS=(build --pull)
if [[ "${NO_CACHE:-0}" == "1" ]]; then
  BUILD_ARGS+=(--no-cache)
  log "==> Режим сборки: без кеша"
else
  log "==> Режим сборки: с кешем"
fi

log "\n==> Шаг 1/3: Сборка образа"
"${DC[@]}" -f "$COMPOSE_FILE" "${BUILD_ARGS[@]}"

log "\n==> Шаг 2/3: Перезапуск контейнера (recreate + build)"
"${DC[@]}" -f "$COMPOSE_FILE" up -d --force-recreate --build

log "\n==> Шаг 3/3: Статус контейнеров"
"${DC[@]}" -f "$COMPOSE_FILE" ps

log "\n==> Последние логи (50 строк)"
"${DC[@]}" -f "$COMPOSE_FILE" logs --no-color --tail=50 media-bot || true

log "\nГотово. Код обновлён, контейнер перезапущен."

# Notes:
# - По умолчанию docker compose читает переменные из .env только для подстановки в compose-файл.
#   Чтобы переменные окружения (например, ALLOW_ADMIN_ASSIGNMENTS) попали внутрь контейнера во время запуска,
#   добавьте их в секцию 'environment' в docker-compose.yml или используйте 'env_file'.