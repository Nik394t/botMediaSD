#!/usr/bin/env python3
from __future__ import annotations

import argparse
import sqlite3
from datetime import datetime, timezone

import firebase_admin
from firebase_admin import credentials, firestore


def _connect_firebase(project_id: str | None):
    if not firebase_admin._apps:
        cred = credentials.ApplicationDefault()
        options = {"projectId": project_id} if project_id else None
        firebase_admin.initialize_app(cred, options)
    return firestore.client()


def _read_rows(conn: sqlite3.Connection, query: str):
    cur = conn.execute(query)
    cols = [c[0] for c in cur.description]
    for row in cur.fetchall():
        yield dict(zip(cols, row))


def migrate(db_path: str, project_id: str | None) -> None:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    db = _connect_firebase(project_id)

    now = datetime.now(timezone.utc)

    # users
    for row in _read_rows(conn, "SELECT user_id, username, full_name, role, notification_days, notification_time, is_active FROM users"):
        db.collection("users").document(str(row["user_id"])).set(
            {
                "user_id": row["user_id"],
                "username": row.get("username"),
                "full_name": row.get("full_name"),
                "role": row.get("role") or "media",
                "notification_days": row.get("notification_days"),
                "notification_time": row.get("notification_time"),
                "is_active": bool(row.get("is_active", 1)),
                "migrated_at": now,
            },
            merge=True,
        )

    # rotations
    for row in _read_rows(conn, "SELECT week_id, position, user_id, serving_order FROM rotations"):
        db.collection("rotations").document(str(row["week_id"])).collection("slots").document(str(row["position"])).set(
            {
                "week_id": row["week_id"],
                "position": row["position"],
                "user_id": row.get("user_id"),
                "serving_order": row.get("serving_order"),
                "migrated_at": now,
            },
            merge=True,
        )

    # holds (if table exists)
    try:
        for row in _read_rows(conn, "SELECT position, user_id, remaining, set_by FROM rotation_holds"):
            db.collection("holds").document(str(row["position"])).set(
                {
                    "position": row["position"],
                    "user_id": row.get("user_id"),
                    "remaining": row.get("remaining"),
                    "set_by": row.get("set_by"),
                    "migrated_at": now,
                },
                merge=True,
            )
    except sqlite3.OperationalError:
        pass

    # rsvp (if table exists)
    try:
        for row in _read_rows(conn, "SELECT user_id, week_id, status FROM rsvp"):
            doc_id = f"{row['week_id']}_{row['user_id']}"
            db.collection("rsvp").document(doc_id).set(
                {
                    "user_id": row["user_id"],
                    "week_id": row["week_id"],
                    "status": row.get("status") or "unknown",
                    "migrated_at": now,
                },
                merge=True,
            )
    except sqlite3.OperationalError:
        pass

    # settings (if table exists)
    try:
        for row in _read_rows(conn, "SELECT key, value FROM bot_settings"):
            db.collection("settings").document(str(row["key"])).set(
                {
                    "key": row["key"],
                    "value": row.get("value"),
                    "migrated_at": now,
                },
                merge=True,
            )
    except sqlite3.OperationalError:
        pass

    conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Migrate legacy SQLite bot data into Firestore")
    parser.add_argument("--db", required=True, help="Path to SQLite DB file")
    parser.add_argument("--project-id", default="", help="Firebase project ID")
    args = parser.parse_args()

    migrate(args.db, args.project_id or None)
    print("Migration complete")


if __name__ == "__main__":
    main()
