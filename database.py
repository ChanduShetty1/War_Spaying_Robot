"""Tiny SQLite layer shared by the Flask app and the detector processes."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT    NOT NULL,
    email         TEXT    NOT NULL UNIQUE,
    password_hash TEXT    NOT NULL,
    created_at    TEXT    NOT NULL
);
CREATE TABLE IF NOT EXISTS detections (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id          INTEGER,
    mode             TEXT    NOT NULL,
    label            TEXT    NOT NULL,
    count            INTEGER NOT NULL DEFAULT 1,
    confidence       REAL,
    image_file       TEXT,
    telegram_status  TEXT    NOT NULL DEFAULT 'pending',
    created_at       TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_det_user_mode ON detections (user_id, mode, id DESC);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def connect():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with connect() as db:
        db.executescript(SCHEMA)


# ---- users --------------------------------------------------------------------
def create_user(name: str, email: str, password_hash: str):
    with connect() as db:
        cur = db.execute(
            "INSERT INTO users (name, email, password_hash, created_at) VALUES (?, ?, ?, ?)",
            (name, email, password_hash, _now()),
        )
        return cur.lastrowid


def get_user_by_email(email: str):
    with connect() as db:
        return db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()


def get_user(user_id: int):
    with connect() as db:
        return db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


# ---- detections ---------------------------------------------------------------
def add_detection(user_id, mode, label, count, confidence, image_file) -> int:
    with connect() as db:
        cur = db.execute(
            "INSERT INTO detections (user_id, mode, label, count, confidence, image_file, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (user_id, mode, label, count, confidence, image_file, _now()),
        )
        return cur.lastrowid


def set_telegram_status(detection_id: int, status: str) -> None:
    with connect() as db:
        db.execute("UPDATE detections SET telegram_status = ? WHERE id = ?", (status, detection_id))


def recent_detections(user_id: int, mode: str | None = None, limit: int = 12):
    sql = "SELECT * FROM detections WHERE user_id = ?"
    args = [user_id]
    if mode:
        sql += " AND mode = ?"
        args.append(mode)
    sql += " ORDER BY id DESC LIMIT ?"
    args.append(limit)
    with connect() as db:
        return [dict(r) for r in db.execute(sql, args).fetchall()]


def detection_counts(user_id: int) -> dict:
    with connect() as db:
        rows = db.execute(
            "SELECT mode, COUNT(*) AS n FROM detections WHERE user_id = ? GROUP BY mode", (user_id,)
        ).fetchall()
    return {r["mode"]: r["n"] for r in rows}


def user_owns_image(user_id: int, image_file: str) -> bool:
    with connect() as db:
        row = db.execute(
            "SELECT 1 FROM detections WHERE user_id = ? AND image_file = ? LIMIT 1", (user_id, image_file)
        ).fetchone()
    return row is not None
