# applicatinBot

Cloud-first media service platform built from the current Telegram media bot.

## Why this architecture

Using Google Cloud as the source of truth is a good idea for your case.
The current local SQLite model works for one bot instance, but becomes fragile when you add:
- mobile apps,
- multiple admins,
- remote notifications,
- reliable audit/history.

The safer design is:
1. Cloud database is the single source of truth (Firestore).
2. Telegram bot and mobile app are clients of the same cloud data.
3. Notification delivery is centralized (Firebase Cloud Messaging + Telegram service).

This repository contains the initial production scaffold.

## Development policy

- Current Telegram bot remains unchanged during app buildout.
- New app reaches feature parity first.
- Cutover happens only after stable parity validation on real service cycles.

## Folder layout

- `backend/` FastAPI service for sync, admin actions, and business rules.
- `mobile_flutter/` cross-platform mobile app (iOS + Android from one codebase).
- `infra/` cloud configs (Firestore rules, Cloud Run notes).
- `docs/` architecture and migration plan.
- `scripts/` migration utilities from the current SQLite bot.

## Current status

This is a full project skeleton with core entities and APIs implemented.
You can now incrementally move each bot feature into cloud services.

## Next immediate steps

1. Create Firebase project and service account.
2. Configure `backend/.env` from `.env.example`.
3. Run backend locally.
4. Connect Flutter app to backend URL.
5. Start migration script for existing data.
