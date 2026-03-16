# backend

FastAPI cloud sync backend for applicatinBot.

## Local run

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload --host 0.0.0.0 --port 8080
```

## Endpoints

- `GET /v1/health`
- `GET /v1/users`
- `GET /v1/weeks/upcoming`
- `GET /v1/rotations/{week_id}`
- `POST /v1/rotations/slot`
- `DELETE /v1/rotations/{week_id}/slots/{position}`
- `POST /v1/holds`
- `DELETE /v1/holds/{position}`
- `POST /v1/partners`
- `DELETE /v1/partners/{week_id}/{position}`
- `POST /v1/unassigned-decisions`

All write endpoints and most reads are protected by `x-api-key` when `BACKEND_API_KEY` is set.
