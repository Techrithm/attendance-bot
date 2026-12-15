import math
from typing import Dict, List, Optional

from database.db import get_connection


def calculate_percentage(present: int, conducted: int) -> float:
    """Return attendance percentage (0.0 if no lectures conducted yet)."""
    if conducted <= 0:
        return 0.0
    return (present / conducted) * 100.0


def calculate_safe_misses(present: int, conducted: int, target_pct: float) -> int:
    """Calculate how many future lectures can be missed while staying at/above target."""
    if conducted <= 0 or target_pct <= 0:
        return 0
    ratio = target_pct / 100.0
    if (present / conducted) < ratio:
        return 0
    return max(0, math.floor((present / ratio) - conducted))


def calculate_classes_needed(
    present: int, conducted: int, target_pct: float
) -> Optional[int]:
    """Calculate consecutive lectures needed to reach target (None if impossible at 100%)."""
    if conducted <= 0:
        return 0
    ratio = target_pct / 100.0
    if (present / conducted) >= ratio:
        return 0
    if ratio >= 1.0:
        return None
    needed = math.ceil(((ratio * conducted) - present) / (1.0 - ratio))
    return max(0, needed)


def _enrich_stats(
    present: int, absent: int, cancelled: int, target_pct: float
) -> Dict:
    """Compute percentages, warning flags, and safe-miss/recovery counts."""
    conducted = present + absent
    pct = calculate_percentage(present, conducted)
    below_target = conducted > 0 and pct < target_pct

    return {
        "present": present,
        "absent": absent,
        "cancelled": cancelled,
        "conducted": conducted,
        "percentage": pct,
        "below_target": below_target,
        "safe_misses": calculate_safe_misses(present, conducted, target_pct),
        "classes_needed": calculate_classes_needed(present, conducted, target_pct),
    }


def get_subject_wise_analytics(user_id: int, target_pct: float) -> List[Dict]:
    """Aggregate attendance counts and calculations grouped by subject."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT
                subject_name,
                subject_code,
                SUM(CASE WHEN status = 'Present' THEN 1 ELSE 0 END) AS present_count,
                SUM(CASE WHEN status = 'Absent' THEN 1 ELSE 0 END) AS absent_count,
                SUM(CASE WHEN status = 'Cancelled' THEN 1 ELSE 0 END) AS cancelled_count
            FROM attendance
            WHERE user_id = ?
            GROUP BY subject_name, subject_code
            ORDER BY subject_name ASC;
            """,
            (user_id,),
        ).fetchall()

    results = []
    for row in rows:
        stats = _enrich_stats(
            present=row["present_count"] or 0,
            absent=row["absent_count"] or 0,
            cancelled=row["cancelled_count"] or 0,
            target_pct=target_pct,
        )
        results.append(
            {
                "subject_name": row["subject_name"],
                "subject_code": row["subject_code"],
                **stats,
            }
        )
    return results


def get_overall_analytics(user_id: int, target_pct: float) -> Dict:
    """Aggregate overall attendance across all subjects for a user."""
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT
                SUM(CASE WHEN status = 'Present' THEN 1 ELSE 0 END) AS present_count,
                SUM(CASE WHEN status = 'Absent' THEN 1 ELSE 0 END) AS absent_count,
                SUM(CASE WHEN status = 'Cancelled' THEN 1 ELSE 0 END) AS cancelled_count
            FROM attendance
            WHERE user_id = ?;
            """,
            (user_id,),
        ).fetchone()

    return _enrich_stats(
        present=(row["present_count"] or 0) if row else 0,
        absent=(row["absent_count"] or 0) if row else 0,
        cancelled=(row["cancelled_count"] or 0) if row else 0,
        target_pct=target_pct,
    )


def get_monthly_analytics(
    user_id: int, year_month: str, target_pct: float
) -> Dict:
    """Return overall and subject-wise attendance stats for a given YYYY-MM month."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT
                subject_name,
                subject_code,
                SUM(CASE WHEN status = 'Present' THEN 1 ELSE 0 END) AS present_count,
                SUM(CASE WHEN status = 'Absent' THEN 1 ELSE 0 END) AS absent_count,
                SUM(CASE WHEN status = 'Cancelled' THEN 1 ELSE 0 END) AS cancelled_count
            FROM attendance
            WHERE user_id = ? AND substr(lecture_date, 1, 7) = ?
            GROUP BY subject_name, subject_code
            ORDER BY subject_name ASC;
            """,
            (user_id, year_month),
        ).fetchall()

    subjects = []
    total_present = 0
    total_absent = 0
    total_cancelled = 0

    for row in rows:
        p = row["present_count"] or 0
        a = row["absent_count"] or 0
        c = row["cancelled_count"] or 0
        total_present += p
        total_absent += a
        total_cancelled += c

        stats = _enrich_stats(p, a, c, target_pct)
        subjects.append(
            {
                "subject_name": row["subject_name"],
                "subject_code": row["subject_code"],
                **stats,
            }
        )

    overall = _enrich_stats(total_present, total_absent, total_cancelled, target_pct)
    return {
        "year_month": year_month,
        "overall": overall,
        "subjects": subjects,
    }