# Architecture

## Goal

Replace local-only bot storage with cloud sync while keeping Telegram operations stable and adding mobile clients.

## High-level design

- `Firestore` stores users, rotations, holds, partners, RSVPs, settings, and decisions.
- `Backend API (FastAPI)` enforces business logic and writes consistent data.
- `Telegram bot worker` reads/writes through backend API (or shared Firestore repository).
- `Flutter mobile app` reads/writes through backend API.
- `Notification worker` sends push notifications (FCM) and Telegram messages.

## Data ownership

- Cloud is source of truth.
- No business-critical state in local SQLite after migration.
- Local caches are optional and disposable.

## Core collections

- `users/{user_id}`
- `rotations/{week_id}` with nested position docs
- `holds/{position}`
- `partners/{week_id_position}`
- `rsvp/{week_id_user_id}`
- `unassigned_decisions/{week_id_user_id}`
- `service_history/{service_date_user_id_position}`
- `settings/{key}`

## Key business rules

- Hold on a position decreases by 1 after each completed service.
- User with active hold remains on position until hold reaches 0.
- If user has no assignment at notify time, admin decision is required before user gets `rest` message.
- Partner can be assigned per position and receives same service reminders.

## Deployment model

- Backend: Cloud Run.
- Firestore: Native mode.
- Secret management: Google Secret Manager.
- CI/CD: Cloud Build or GitHub Actions.
