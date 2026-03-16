# ServeOne Web App

Стартовый каркас нового веб-приложения.

## Что уже сделано
- отдельный `frontend` на Next.js
- отдельный `backend` на FastAPI
- PostgreSQL через Docker Compose
- seed первого пользователя `Creator`
- авторизация по логину и паролю
- `remember me`
- защищённый dashboard shell
- базовая адаптивная навигация
- PWA manifest, service worker и install flow
- модуль `Участники`
- модуль `Служения и ротация` с недельной сеткой, ручными назначениями, напарниками и фиксацией на N служений
- модуль `Дежурства` с очередью, ручным сдвигом, перестановкой, историей и автосдвигом по понедельникам
- модуль `Инструктажи` с привязкой к позициям, редактированием текстов и персональными чек-листами на текущее служение
- модуль `Дни рождения` с календарём команды, формой обращения, шаблонами поздравлений и предпросмотром текста
- модуль `Рассылки` с общей отправкой, сценарием сбора на подарок, выбором получателей и историей кампаний
- модуль `Сообщения` с inbox для рассылок, личной перепиской и ответами админа пользователю
- экран `Настройки` с установкой приложения, управлением push-подпиской и тестовым push
- push-уведомления для новых личных сообщений и рассылок
- модуль `Отчёты` с операционной аналитикой по команде, служениям, дежурствам, чек-листам, коммуникациям и ближайшим дням рождения
- role-based навигация и скрытие лишних разделов для обычного пользователя
- frontend-redirect и backend-ограничения для админских разделов
- персонализированная главная страница для `user / admin / creator`
- UI polishing: обновлён shell, типографика, карточки, mobile-nav и визуальная иерархия ключевых экранов
- усилена адаптация для mobile/tablet на `Главной`, `Отчётах`, `Участниках`, `Служениях`, `Сообщениях` и `Настройках`
- production-ready контур: отдельные production Dockerfile, `docker-compose.prod.yml`, nginx proxy и deploy/backup scripts

## Первый пользователь
- login: `Nikki394t`
- password: `Tfz+3940`

## Быстрый запуск для разработки
Из папки `web_app`:

```bash
docker compose up -d --build
```

Открыть:
- frontend: `http://localhost:3000`
- backend docs: `http://localhost:8000/docs`

## Production deploy
Основной production-стек:
- `/Users/pro/Desktop/ЗАВЕРШЕННЫЕ ПРОЕКТЫ/bot_mediaSD/web_app/docker-compose.prod.yml`
- `/Users/pro/Desktop/ЗАВЕРШЕННЫЕ ПРОЕКТЫ/bot_mediaSD/web_app/frontend/Dockerfile.prod`
- `/Users/pro/Desktop/ЗАВЕРШЕННЫЕ ПРОЕКТЫ/bot_mediaSD/web_app/backend/Dockerfile.prod`
- `/Users/pro/Desktop/ЗАВЕРШЕННЫЕ ПРОЕКТЫ/bot_mediaSD/web_app/infra/nginx/serveone.conf`

Шаги:
1. Клонировать репозиторий на сервер.
2. Скопировать `.env.example` в `.env`.
3. Обязательно заменить:
   - `POSTGRES_PASSWORD`
   - `JWT_SECRET`
   - `FIRST_CREATOR_PASSWORD`
   - `BACKEND_CORS_ORIGINS`
   - `VAPID_*`, если нужен push
4. При необходимости поменять `PROXY_PORT`.
5. Запустить:

```bash
./infra/scripts/deploy.sh
```

Для Windows:

```bat
infra\\scripts\\deploy.bat
```

После старта приложение будет доступно на порту `PROXY_PORT`, по умолчанию `80`.

## Backup базы
Сделал отдельные backup-скрипты для production-стека:
- `/Users/pro/Desktop/ЗАВЕРШЕННЫЕ ПРОЕКТЫ/bot_mediaSD/web_app/infra/scripts/backup-db.sh`
- `/Users/pro/Desktop/ЗАВЕРШЕННЫЕ ПРОЕКТЫ/bot_mediaSD/web_app/infra/scripts/backup-db.bat`

Linux/macOS:

```bash
./infra/scripts/backup-db.sh
```

Windows:

```bat
infra\\scripts\\backup-db.bat
```

SQL-бэкапы сохраняются в:
- `/Users/pro/Desktop/ЗАВЕРШЕННЫЕ ПРОЕКТЫ/bot_mediaSD/web_app/infra/backups`

## Локальная разработка без Docker
### Backend
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

### Frontend
```bash
cd frontend
npm install
npm run dev
```

## Push/PWA
Для web push в `.env` и `.env.example` добавлены:

```bash
VAPID_PUBLIC_KEY=...
VAPID_PRIVATE_KEY=...
VAPID_SUBJECT=mailto:admin@serveone.local
```

После запуска:
- открой `/dashboard/settings`
- разреши уведомления браузеру
- включи push на текущем устройстве
- проверь кнопкой `Отправить тестовое уведомление`

## Следующий этап
- обновление зависимостей frontend (`next`, `eslint`) и закрытие `npm audit`
- финальная ручная проверка production-сценария на сервере
