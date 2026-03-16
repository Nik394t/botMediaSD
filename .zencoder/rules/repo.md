# Repo Overview

- Name: bot_mediaSD
- Language: Python 3 (PTB v20+), SQLAlchemy, SQLite
- Entry point: bot.py
- Data: SQLite at data/user_data.db; config in config/*.txt/json
- Docker: Dockerfile + docker-compose.yml

## Core Modules (bot.py)
- Database models: User, Rotation, ServiceHistory, Rsvp, DutyPref, DutyOrder, ServiceProgress
- Features:
  - Main menu for users/admins
  - Rotation generation and manual assignment
  - RSVP (yes/no/sick) flow
  - Duty (коморка) queue with admin UI (toggle participants, shuffle, next, reset, manual swap)
  - Notifications: per-user days/time reminders, Sunday checklist, Monday duty reminder
  - Reports: summary table and per-date history

## Configuration
- .env: BOT_TOKEN, TIMEZONE (TZ), ALLOW_ADMIN_ASSIGNMENTS
- config/admin_list.txt — admin IDs (one per line)
- config/superadmins.txt — superadmin IDs (one per line)
- config/instructions.json, config/full_instructions.json — instructions content

## Scheduler (Job Queue)
- notifier: every 60s — sends per-user reminders, RSVP prompt on second selected day
- generate_upcoming_rotation: hourly; acts on Mondays
- duty_daily_reminder: daily at 09:00 local TZ; only acts on Mondays

## Admin UI highlights
- Управление командой: toggle active, ask RSVP, edit user notifications, toggle admin role (superadmins only)
- Распределение мест: preview, regenerate, edit per position, ask all
- Подтверждения: RSVP overview
- Дежурства (коморка): manage participants and queue

## Storage notes
- Rotation and ServiceHistory ensure persistence of assignments and status history
- DutyOrder keeps queue (JSON) and cursor; DutyPref marks participants

## Common commands
- /start, /id, /help
- /stats, /force_rotate, /preview_rotation, /report_table, /report_dates

## Known conventions
- week_id format: YYYY-WW (week of upcoming Sunday)
- Notification days indices: 0=Mon .. 5=Sat (no Sunday)