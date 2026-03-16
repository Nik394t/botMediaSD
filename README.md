# Media Service Telegram Bot

Телеграм-бот для автоматизации распределения служителей медиа-служения церкви с умной ротацией, напоминаниями и интерактивными инструктажами.

## Быстрый старт

1. Создайте файл `.env` рядом с `bot.py`:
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
