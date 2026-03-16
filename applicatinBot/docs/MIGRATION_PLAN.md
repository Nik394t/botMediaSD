# Migration Plan

## Phase 1: Foundation

- Stand up backend API and Firestore schema.
- Keep Telegram bot running on existing server.
- Add one-way sync from SQLite to Firestore (bootstrap).

## Phase 2: Dual write

- Bot writes to SQLite and Firestore in parallel.
- Compare outputs for rotations, holds, notifications, and RSVPs.
- Resolve drift automatically where possible.

## Phase 3: Cloud authority

- Switch bot reads to Firestore.
- Keep SQLite as backup-only snapshot.
- Enable mobile admin operations for positions/holds/partners.

## Phase 4: Full mobile operations

- End-service flow from mobile.
- Manual position changes and partner assignment from mobile.
- In-app push notifications + Telegram fallback.

## Phase 5: Cleanup

- Remove business state dependence on SQLite.
- Keep export backups only.
- Add analytics and audit logs.

## Safety checks before each phase

- Rotation parity test across one full Sunday cycle.
- Hold decrement test.
- Unassigned decision workflow test.
- Notification deduplication test.
