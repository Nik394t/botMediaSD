# ServeOne Server Bundle (Windows)

Эта папка запускает **backend + проброс (Cloudflare Tunnel)** одной командой.

## Что нужно установить на Windows

1. Python 3.11+
2. `cloudflared` (добавить в PATH)  
   Проверка:
   - `python --version`
   - `cloudflared --version`

## Первый запуск

1. Открой папку `serveone_server_bundle`.
2. Запусти `start.cmd`.
3. Скрипт создаст `server_config.json` и откроет его в блокноте.
4. Заполни параметры:
   - `firebaseProjectId`
   - `firebaseCredentialsPath`
   - `backendApiKey`
   - при необходимости `apiPort` и `cloudflaredPath`
5. Сохрани файл и снова запусти `start.cmd`.

После успешного старта увидишь:
- `Backend PID`
- `Tunnel PID`
- `Public URL` (его вставляешь в приложение ServeOne).

## Остановка

- Запусти `stop.cmd`.

## Логи

Логи лежат в папке `logs`:
- `backend_*.out.log`
- `backend_*.err.log`
- `tunnel_*.out.log`
- `tunnel_*.err.log`
