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

def get_attendance_history(user_id: int, limit: int = 10) -> List[Dict]:
    """Fetch the most recent attendance records for a user, newest first."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT
                id,
                lecture_id,
                lecture_date,
                subject_name,
                subject_code,
                status,
                marked_by
            FROM attendance
            WHERE user_id = ?
            ORDER BY lecture_date DESC, id DESC
            LIMIT ?;
            """,
            (user_id, limit),
        ).fetchall()

    return [dict(row) for row in rows]


def get_attendance_record_by_id(
    user_id: int, record_id: int
) -> Optional[Dict]:
    """Fetch a single attendance record by its ID for the given user."""
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT
                id,
                lecture_id,
                lecture_date,
                subject_name,
                subject_code,
                status,
                marked_by
            FROM attendance
            WHERE user_id = ? AND id = ?;
            """,
            (user_id, record_id),
        ).fetchone()

    return dict(row) if row else None


def update_attendance_status(
    user_id: int, record_id: int, new_status: str
) -> Optional[Dict]:
    """Update an existing attendance record's status and mark it as manual."""
    with get_connection() as conn:
        cursor = conn.execute(
            """
            UPDATE attendance
            SET status = ?, marked_by = 'manual', marked_at = CURRENT_TIMESTAMP
            WHERE user_id = ? AND id = ?;
            """,
            (new_status, user_id, record_id),
        )
        if cursor.rowcount == 0:
            return None

    return get_attendance_record_by_id(user_id, record_id)


def delete_attendance_record(user_id: int, record_id: int) -> bool:
    """Permanently delete a single attendance record by ID."""
    with get_connection() as conn:
        cursor = conn.execute(
            """
            DELETE FROM attendance
            WHERE user_id = ? AND id = ?;
            """,
            (user_id, record_id),
        )
        return cursor.rowcount > 0


def mark_date_as_holiday(
    user_id: int, day_name: str, lecture_date: str
) -> List[Dict]:
    """Mark all lectures scheduled on a given weekday/date as Cancelled."""
    with get_connection() as conn:
        lectures = conn.execute(
            """
            SELECT id, subject_name, subject_code, start_time, end_time
            FROM lectures
            WHERE user_id = ? AND day = ?
            ORDER BY start_time ASC;
            """,
            (user_id, day_name),
        ).fetchall()

        if not lectures:
            return []

        for lec in lectures:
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
                VALUES (?, ?, ?, ?, ?, 'Cancelled', 'manual')
                ON CONFLICT(user_id, lecture_id, lecture_date) DO UPDATE SET
                    status = 'Cancelled',
                    marked_by = 'manual',
                    marked_at = CURRENT_TIMESTAMP;
                """,
                (
                    user_id,
                    lec["id"],
                    lecture_date,
                    lec["subject_name"],
                    lec["subject_code"],
                ),
            )

    return [dict(lec) for lec in lectures]

def upsert_manual_attendance(
    user_id: int,
    lecture_id: int,
    lecture_date: str,
    status: str,
) -> Tuple[bool, str, Optional[Dict]]:
    """Insert or update a manual attendance record for a scheduled lecture."""
    lecture = get_lecture_by_id(user_id, lecture_id)
    if not lecture:
        return False, "Lecture not found in your timetable.", None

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
            VALUES (?, ?, ?, ?, ?, ?, 'manual')
            ON CONFLICT(user_id, lecture_id, lecture_date) DO UPDATE SET
                status = excluded.status,
                marked_by = 'manual',
                marked_at = CURRENT_TIMESTAMP;
            """,
            (
                user_id,
                lecture_id,
                lecture_date,
                lecture["subject_name"],
                lecture["subject_code"],
                status,
            ),
        )

    return True, "Manual attendance saved.", lecture