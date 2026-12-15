import sqlite3
from typing import Dict, List, Optional, Tuple

from bot.services.timetable_service import get_lecture_by_id
from database.db import get_connection


def get_lectures_ending_at(day: str, end_time: str) -> List[Dict]:
    """Fetch all lectures ending at the given weekday and HH:MM time, with user chat_id."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT
                l.id AS lecture_id,
                l.user_id,
                l.day,
                l.subject_name,
                l.subject_code,
                l.start_time,
                l.end_time,
                u.chat_id,
                u.deadline_minutes
            FROM lectures l
            JOIN users u ON l.user_id = u.user_id
            WHERE l.day = ? AND l.end_time = ?;
            """,
            (day, end_time),
        ).fetchall()

    return [dict(row) for row in rows]


def is_attendance_marked(user_id: int, lecture_id: int, lecture_date: str) -> bool:
    """Return True if an attendance record already exists for this lecture on this date."""
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT id FROM attendance
            WHERE user_id = ? AND lecture_id = ? AND lecture_date = ?;
            """,
            (user_id, lecture_id, lecture_date),
        ).fetchone()

    return row is not None


def mark_attendance(
    user_id: int,
    lecture_id: int,
    lecture_date: str,
    status: str,
    marked_by: str = "user",
) -> Tuple[bool, str, Optional[Dict]]:
    """Insert a new attendance record into SQLite while preventing duplicates."""
    lecture = get_lecture_by_id(user_id, lecture_id)
    if not lecture:
        return False, "Lecture not found in your timetable.", None

    try:
        with get_connection() as conn:
            conn.execute(
                """
                INSERT INTO attendance (
                    user_id,
                    lecture_id,
                    lecture_date,
                    subject_name,
                    subject_code,
                    status,
                    marked_by
                )
                VALUES (?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    user_id,
                    lecture_id,
                    lecture_date,
                    lecture["subject_name"],
                    lecture["subject_code"],
                    status,
                    marked_by,
                ),
            )
    except sqlite3.IntegrityError:
        return False, "Attendance is already recorded for this lecture today.", None

    return True, "Attendance saved.", lecture


def get_today_schedule_with_status(
    user_id: int, day: str, lecture_date: str
) -> List[Dict]:
    """Return all lectures scheduled for the given day along with their attendance status."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT
                l.id,
                l.subject_name,
                l.subject_code,
                l.start_time,
                l.end_time,
                COALESCE(a.status, 'Pending') AS status
            FROM lectures l
            LEFT JOIN attendance a
                ON l.id = a.lecture_id
               AND a.user_id = l.user_id
               AND a.lecture_date = ?
            WHERE l.user_id = ? AND l.day = ?
            ORDER BY l.start_time ASC;
            """,
            (lecture_date, user_id, day),
        ).fetchall()

    return [dict(row) for row in rows]