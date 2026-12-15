from datetime import datetime
from typing import Dict, List, Optional, Tuple

from database.db import ensure_user_exists, get_connection

WEEKDAYS = [
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
]


def parse_time_24h(time_str: str) -> Optional[datetime]:
    """Validate and parse a 24-hour HH:MM time string."""
    try:
        return datetime.strptime(time_str.strip(), "%H:%M")
    except ValueError:
        return None


def format_time_12h(time_str: str) -> str:
    """Convert 24-hour HH:MM string to readable 12-hour AM/PM format."""
    parsed = parse_time_24h(time_str)
    if not parsed:
        return time_str
    return parsed.strftime("%I:%M %p").lstrip("0")


def validate_time_range(start_time: str, end_time: str) -> Tuple[bool, str]:
    """Ensure both times are valid HH:MM values and end_time is after start_time."""
    start_dt = parse_time_24h(start_time)
    end_dt = parse_time_24h(end_time)

    if not start_dt or not end_dt:
        return False, "Please use 24-hour HH:MM format (for example, 09:00 or 14:30)."

    if end_dt <= start_dt:
        return False, "End time must be strictly after start time."

    return True, ""


def find_overlapping_lecture(
    user_id: int,
    day: str,
    start_time: str,
    end_time: str,
    exclude_lecture_id: Optional[int] = None,
) -> Optional[Dict]:
    """Return an existing lecture from SQLite if the time slot overlaps."""
    with get_connection() as conn:
        if exclude_lecture_id is not None:
            row = conn.execute(
                """
                SELECT * FROM lectures
                WHERE user_id = ?
                  AND day = ?
                  AND id != ?
                  AND start_time < ?
                  AND end_time > ?
                LIMIT 1;
                """,
                (user_id, day, exclude_lecture_id, end_time, start_time),
            ).fetchone()
        else:
            row = conn.execute(
                """
                SELECT * FROM lectures
                WHERE user_id = ?
                  AND day = ?
                  AND start_time < ?
                  AND end_time > ?
                LIMIT 1;
                """,
                (user_id, day, end_time, start_time),
            ).fetchone()

    return dict(row) if row else None


def add_lecture(
    user_id: int,
    day: str,
    subject_name: str,
    subject_code: str,
    start_time: str,
    end_time: str,
) -> Tuple[bool, str, Optional[Dict]]:
    """Validate and insert a new lecture into SQLite."""
    is_valid, error_msg = validate_time_range(start_time, end_time)
    if not is_valid:
        return False, error_msg, None

    norm_start = parse_time_24h(start_time).strftime("%H:%M")
    norm_end = parse_time_24h(end_time).strftime("%H:%M")

    overlap = find_overlapping_lecture(user_id, day, norm_start, norm_end)
    if overlap:
        return (
            False,
            (
                f"Time conflict with {overlap['subject_name']} "
                f"({format_time_12h(overlap['start_time'])} - "
                f"{format_time_12h(overlap['end_time'])}) on {day}."
            ),
            None,
        )

    ensure_user_exists(user_id)

    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO lectures (user_id, day, subject_name, subject_code, start_time, end_time)
            VALUES (?, ?, ?, ?, ?, ?);
            """,
            (
                user_id,
                day,
                subject_name.strip(),
                subject_code.strip().upper(),
                norm_start,
                norm_end,
            ),
        )
        lecture_id = cursor.lastrowid

    saved_lecture = get_lecture_by_id(user_id, lecture_id)
    return True, "Lecture added successfully.", saved_lecture


def get_user_timetable(user_id: int) -> List[Dict]:
    """Fetch all lectures for a user from SQLite, sorted by weekday and time."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT * FROM lectures
            WHERE user_id = ?
            ORDER BY start_time ASC;
            """,
            (user_id,),
        ).fetchall()

    lectures = [dict(row) for row in rows]
    return sorted(
        lectures,
        key=lambda lec: (WEEKDAYS.index(lec["day"]), lec["start_time"]),
    )


def get_lecture_by_id(user_id: int, lecture_id: int) -> Optional[Dict]:
    """Fetch a single lecture by ID belonging to the user."""
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT * FROM lectures
            WHERE user_id = ? AND id = ?;
            """,
            (user_id, lecture_id),
        ).fetchone()

    return dict(row) if row else None


def update_lecture(
    user_id: int,
    lecture_id: int,
    day: str,
    subject_name: str,
    subject_code: str,
    start_time: str,
    end_time: str,
) -> Tuple[bool, str, Optional[Dict]]:
    """Validate and update an existing lecture in SQLite."""
    existing = get_lecture_by_id(user_id, lecture_id)
    if not existing:
        return False, "Lecture not found.", None

    is_valid, error_msg = validate_time_range(start_time, end_time)
    if not is_valid:
        return False, error_msg, None

    norm_start = parse_time_24h(start_time).strftime("%H:%M")
    norm_end = parse_time_24h(end_time).strftime("%H:%M")

    overlap = find_overlapping_lecture(
        user_id, day, norm_start, norm_end, exclude_lecture_id=lecture_id
    )
    if overlap:
        return (
            False,
            (
                f"Time conflict with {overlap['subject_name']} "
                f"({format_time_12h(overlap['start_time'])} - "
                f"{format_time_12h(overlap['end_time'])}) on {day}."
            ),
            None,
        )

    with get_connection() as conn:
        conn.execute(
            """
            UPDATE lectures
            SET day = ?, subject_name = ?, subject_code = ?, start_time = ?, end_time = ?
            WHERE user_id = ? AND id = ?;
            """,
            (
                day,
                subject_name.strip(),
                subject_code.strip().upper(),
                norm_start,
                norm_end,
                user_id,
                lecture_id,
            ),
        )

    updated = get_lecture_by_id(user_id, lecture_id)
    return True, "Lecture updated successfully.", updated


def delete_lecture(user_id: int, lecture_id: int) -> bool:
    """Delete a lecture by ID from SQLite. Returns True if a row was deleted."""
    with get_connection() as conn:
        cursor = conn.execute(
            """
            DELETE FROM lectures
            WHERE user_id = ? AND id = ?;
            """,
            (user_id, lecture_id),
        )
        return cursor.rowcount > 0