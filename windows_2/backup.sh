#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

CONTAINER_NAME="media_bot_windows2"
STAMP="$(date +%Y%m%d_%H%M%S)"
VERSIONS_DIR="$SCRIPT_DIR/versions"
BACKUP_DIR="$VERSIONS_DIR/$STAMP"
mkdir -p "$BACKUP_DIR" "$SCRIPT_DIR/data" "$SCRIPT_DIR/config"

if ! command -v docker >/dev/null 2>&1; then
  echo "docker not found" >&2
  exit 1
fi

if ! docker ps -a --format '{{.Names}}' | grep -q "^${CONTAINER_NAME}$"; then
  echo "ERROR: Контейнер $CONTAINER_NAME не найден" >&2
  exit 1
fi

docker cp "${CONTAINER_NAME}:/data" "$BACKUP_DIR/container_data" >/dev/null 2>&1 || true
docker cp "${CONTAINER_NAME}:/app/config" "$BACKUP_DIR/container_config" >/dev/null 2>&1 || true
docker cp "${CONTAINER_NAME}:/data/." "$SCRIPT_DIR/data" >/dev/null 2>&1 || true
if [[ ! -f "$SCRIPT_DIR/data/bot.db" ]]; then
  docker cp "${CONTAINER_NAME}:/app/data/." "$SCRIPT_DIR/data" >/dev/null 2>&1 || true
fi
docker cp "${CONTAINER_NAME}:/app/config/." "$SCRIPT_DIR/config" >/dev/null 2>&1 || true

if [[ ! -f "$SCRIPT_DIR/data/bot.db" ]]; then
  echo "ERROR: Не удалось выгрузить файл базы данных $SCRIPT_DIR/data/bot.db" >&2
  exit 1
fi

if [[ -d "$SCRIPT_DIR/app" ]]; then
  cp -a "$SCRIPT_DIR/app" "$BACKUP_DIR/"
fi
if [[ -d "$SCRIPT_DIR/config" ]]; then
  cp -a "$SCRIPT_DIR/config" "$BACKUP_DIR/"
fi
if [[ -d "$SCRIPT_DIR/data" ]]; then
  cp -a "$SCRIPT_DIR/data" "$BACKUP_DIR/"
fi
if [[ -f "$SCRIPT_DIR/Dockerfile" ]]; then
  cp -a "$SCRIPT_DIR/Dockerfile" "$BACKUP_DIR/"
fi
if [[ -f "$SCRIPT_DIR/docker-compose.yml" ]]; then
  cp -a "$SCRIPT_DIR/docker-compose.yml" "$BACKUP_DIR/"
fi
if [[ -f "$SCRIPT_DIR/.env" ]]; then
  cp -a "$SCRIPT_DIR/.env" "$BACKUP_DIR/"
fi
if [[ -f "$SCRIPT_DIR/.env.example" ]]; then
  cp -a "$SCRIPT_DIR/.env.example" "$BACKUP_DIR/"
fi

cat > "$BACKUP_DIR/manifest.json" <<EOF
{
  "createdAt": "$STAMP",
  "mode": "backup-only",
  "containerName": "$CONTAINER_NAME",
  "dbFile": "data/bot.db",
  "configDir": "config",
  "envFile": ".env"
}
EOF

echo "backup-ok" > "$BACKUP_DIR/health.txt"
echo "Резервная копия создана: $BACKUP_DIR"
