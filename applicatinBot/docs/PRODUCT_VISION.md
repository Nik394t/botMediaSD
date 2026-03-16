# Product Vision: Replace Bot with Full App

## Objective

Build a full mobile product that replaces the Telegram bot in all key workflows, while keeping the bot untouched during development.

## Product principles

- Feature parity first, then expansion.
- Cloud is the source of truth.
- No regression in Sunday operations.
- Faster admin workflows than Telegram.
- Clear audit trail for every critical change.

## Scope to replace

- Rotation generation and manual edits.
- Position holds with decrement after service end.
- Partner assignment per position.
- RSVP and sickness replacement flows.
- Start/end service workflows and checklist progress.
- Birthday automation and team notifications.
- Admin communication and announcements.

## UX direction

- Mobile-first control surfaces.
- Fast one-handed actions for admins during service.
- Modular dashboard with live state and exceptions.
- Clear status coding for risk items (unassigned, no RSVP, conflicts).

## Non-goals at first release

- Removing Telegram bot before parity is proven.
- Rewriting all historical data formats at once.
