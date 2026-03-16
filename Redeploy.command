#!/bin/zsh
set -euo pipefail

# Double-clickable launcher for redeploy
ROOT_DIR="/Users/sergey_andrienkobk.ru/Desktop/ЗАВЕРШЕННЫЕ ПРОЕКТЫ/bot_mediaSD"
SCRIPT="$ROOT_DIR/redeploy.sh"

# Ensure common PATH locations for Docker
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:$PATH"

if [[ ! -f "$SCRIPT" ]]; then
  echo "Не найден скрипт: $SCRIPT"
  echo "Закрытие окна..."
  read -r _
  exit 1
fi

# Start Docker Desktop if daemon not ready
if ! command -v docker >/dev/null 2>&1; then
  echo "Docker не найден в PATH. Убедитесь, что Docker Desktop установлен."
  read -r _
  exit 1
fi

if ! docker info >/dev/null 2>&1; then
  echo "Запускаю Docker Desktop..."
  # This will open Docker Desktop app if available
  open -a Docker || true
  echo "Ожидаю запуска Docker (до 3 минут)..."
  for i in {1..90}; do
    if docker info >/dev/null 2>&1; then
      echo "Docker готов."
      break
    fi
    sleep 2
    printf "."
  done
  echo ""
fi

# Run redeploy script
/bin/zsh "$SCRIPT" || {
  echo "Перезапуск завершился с ошибкой. См. вывод выше."
  echo "Нажмите Enter для закрытия..."
  read -r _
  exit 1
}

echo "Готово. Код обновлён, контейнер перезапущен."
echo "Нажмите Enter для закрытия..."
read -r _