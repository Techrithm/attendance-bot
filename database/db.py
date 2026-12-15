import sqlite3
from pathlib import Path
from typing import Dict, List

# Always store the SQLite file inside the database/ folder
DB_PATH = Path(__file__).resolve().parent / "attendance.db"


def get_connection() -> sqlite3.Connection:
    """Open a SQLite connection with dict-like rows and foreign keys enabled."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db() -> None:
    """Create the users, lectures, and attendance tables if they do not exist."""
    with get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                chat_id INTEGER NOT NULL,
                first_name TEXT,
                deadline_minutes INTEGER NOT NULL DEFAULT 30,
                target_percentage REAL NOT NULL DEFAULT 75.0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS lectures (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                day TEXT NOT NULL,
                subject_name TEXT NOT NULL,
                subject_code TEXT NOT NULL,
                start_time TEXT NOT NULL,
                end_time TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
            );
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS attendance (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                lecture_id INTEGER,
                lecture_date TEXT NOT NULL,
                subject_name TEXT NOT NULL,
                subject_code TEXT NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('Present', 'Absent', 'Cancelled')),
                marked_by TEXT NOT NULL CHECK(marked_by IN ('user', 'auto', 'manual')),
                marked_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(user_id, lecture_id, lecture_date),
                FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE,
                FOREIGN KEY (lecture_id) REFERENCES lectures(id) ON DELETE SET NULL
            );
            """
        )


def upsert_user(user_id: int, chat_id: int, first_name: str = "") -> None:
    """Insert a new user or update their chat_id and first_name if they exist."""
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO users (user_id, chat_id, first_name)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                chat_id = excluded.chat_id,
                first_name = excluded.first_name;
            """,
            (user_id, chat_id, first_name),
        )


def ensure_user_exists(user_id: int) -> None:
    """Safeguard so foreign keys never fail if a user skips /start."""
    with get_connection() as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO users (user_id, chat_id, first_name)
            VALUES (?, ?, ?);
            """,
            (user_id, user_id, ""),
        )
        
def update_user_deadline(user_id: int, minutes: int) -> None:
    """Update a user's attendance response deadline in minutes."""
    ensure_user_exists(user_id)
    with get_connection() as conn:
        conn.execute(
            """
            UPDATE users
            SET deadline_minutes = ?
            WHERE user_id = ?;
            """,
            (minutes, user_id),
        )


def get_user_deadline(user_id: int) -> int:
    """Return a user's configured response deadline in minutes (default 30)."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT deadline_minutes FROM users WHERE user_id = ?;",
            (user_id,),
        ).fetchone()
    return row["deadline_minutes"] if row else 30


def get_all_users() -> List[Dict]:
    """Return all registered users so scheduled jobs can notify each user."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT user_id, chat_id, first_name, deadline_minutes, target_percentage
            FROM users;
            """
        ).fetchall()
    return [dict(row) for row in rows]        

def get_user_target_percentage(user_id: int) -> float:
    """Return a user's required attendance target percentage (default 75.0)."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT target_percentage FROM users WHERE user_id = ?;",
            (user_id,),
        ).fetchone()
    return float(row["target_percentage"]) if row else 75.0


def update_user_target_percentage(user_id: int, percentage: float) -> None:
    """Update a user's required attendance target percentage."""
    ensure_user_exists(user_id)
    with get_connection() as conn:
        conn.execute(
            """
            UPDATE users
            SET target_percentage = ?
            WHERE user_id = ?;
            """,
            (percentage, user_id),
        )