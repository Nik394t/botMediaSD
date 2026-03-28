# Media Service Telegram Bot

Телеграм-бот для автоматизации распределения служителей медиа-служения церкви с умной ротацией, напоминаниями и интерактивными инструктажами.

## Быстрый старт

1. Создайте файл `.env` рядом с `bot.py` по образцу `.env.example`:
```
BOT_TOKEN=ТОКЕН_БОТА
TZ=Europe/Moscow
```
2. Установите зависимости и запустите локально:
```
pip install -r requirements.txt
python bot.py
```
3. Либо запустите через Docker:
```
docker-compose up -d --build
```

## Важно для Telegram-бота

Для этого проекта не нужен внешний HTTP-порт, nginx или проброс портов на роутере.
Бот работает через long polling и сам устанавливает исходящее соединение с Telegram.

Нужно только:
- запущенный Docker
- доступ сервера в интернет
- корректный `BOT_TOKEN` в `.env`

## Структура проекта
```
media_bot/
├── docker-compose.yml
├── Dockerfile
├── requirements.txt
├── bot.py
├── config/
│   ├── instructions.json
│   └── admin_list.txt
├── data/
│   └── user_data.db
└── README.md
```

## Обновление
```
docker-compose down
# обновите файлы / git pull
docker-compose up -d --build
```

Важно: данные и статистика хранятся в `data/` и `config/` (они монтируются как volume в `docker-compose.yml`). 
При обновлении или переносе сервера обязательно сохраните/перенесите эти папки, чтобы не потерять историю и настройки.

## GitHub Actions деплой на Windows

Для деплоя именно Telegram-бота добавлен workflow:
- `.github/workflows/telegram-bot-deploy-windows.yml`

И серверный deploy script:
- `deploy_bot_from_github.ps1`

Workflow:
- копирует только файлы Telegram-бота
- не затирает серверные `.env`, `config`, `data`
- делает `docker compose up -d --build`

Нужные GitHub Secrets:
- `TG_BOT_DEPLOY_HOST`
- `TG_BOT_DEPLOY_PORT`
- `TG_BOT_DEPLOY_USER`
- `TG_BOT_DEPLOY_SSH_KEY`
- `TG_BOT_DEPLOY_KNOWN_HOSTS`
- `TG_BOT_DEPLOY_PATH`

Перед первым запуском на сервере один раз подготовь:
- папку проекта
- файл `.env`
- Docker / Docker Desktop
- доступ по SSH ключу
