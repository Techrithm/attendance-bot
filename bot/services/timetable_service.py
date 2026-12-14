from datetime import datetime
from typing import Dict, List, Optional, Tuple

WEEKDAYS = [
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
]

# Temporary in-memory storage for Step 5 (will be replaced by SQLite in Step 6)
_timetable_store: Dict[int, List[Dict]] = {}
_next_lecture_id: int = 1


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
    """Return an existing lecture if the given time slot overlaps with it."""
    new_start = parse_time_24h(start_time)
    new_end = parse_time_24h(end_time)

    for lec in _timetable_store.get(user_id, []):
        if lec["id"] == exclude_lecture_id or lec["day"] != day:
            continue

        existing_start = parse_time_24h(lec["start_time"])
        existing_end = parse_time_24h(lec["end_time"])

        # Two time ranges overlap if one starts before the other ends
        if new_start < existing_end and new_end > existing_start:
            return lec

    return None


def add_lecture(
    user_id: int,
    day: str,
    subject_name: str,
    subject_code: str,
    start_time: str,
    end_time: str,
) -> Tuple[bool, str, Optional[Dict]]:
    """Validate and add a new lecture to the user's timetable."""
    global _next_lecture_id

    is_valid, error_msg = validate_time_range(start_time, end_time)
    if not is_valid:
        return False, error_msg, None

    # Normalize to padded HH:MM (e.g., 9:00 -> 09:00) for accurate sorting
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

    lecture = {
        "id": _next_lecture_id,
        "user_id": user_id,
        "day": day,
        "subject_name": subject_name.strip(),
        "subject_code": subject_code.strip().upper(),
        "start_time": norm_start,
        "end_time": norm_end,
    }
    _next_lecture_id += 1

    _timetable_store.setdefault(user_id, []).append(lecture)
    return True, "Lecture added successfully.", lecture


def get_user_timetable(user_id: int) -> List[Dict]:
    """Return all lectures for a user, sorted by weekday and start time."""
    lectures = _timetable_store.get(user_id, [])
    return sorted(
        lectures,
        key=lambda lec: (WEEKDAYS.index(lec["day"]), lec["start_time"]),
    )


def get_lecture_by_id(user_id: int, lecture_id: int) -> Optional[Dict]:
    """Find a specific lecture belonging to the user."""
    for lec in _timetable_store.get(user_id, []):
        if lec["id"] == lecture_id:
            return lec
    return None


def update_lecture(
    user_id: int,
    lecture_id: int,
    day: str,
    subject_name: str,
    subject_code: str,
    start_time: str,
    end_time: str,
) -> Tuple[bool, str, Optional[Dict]]:
    """Validate and update an existing lecture."""
    lecture = get_lecture_by_id(user_id, lecture_id)
    if not lecture:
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

    lecture["day"] = day
    lecture["subject_name"] = subject_name.strip()
    lecture["subject_code"] = subject_code.strip().upper()
    lecture["start_time"] = norm_start
    lecture["end_time"] = norm_end
    return True, "Lecture updated successfully.", lecture


def delete_lecture(user_id: int, lecture_id: int) -> bool:
    """Delete a lecture by ID. Returns True if deleted."""
    lectures = _timetable_store.get(user_id, [])
    for index, lec in enumerate(lectures):
        if lec["id"] == lecture_id:
            lectures.pop(index)
            return True
    return False