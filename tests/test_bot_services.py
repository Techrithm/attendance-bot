import gc
import shutil
import tempfile
import unittest
from pathlib import Path

import pandas as pd

import database.db as db
from bot.services.analytics_service import (
    calculate_classes_needed,
    calculate_percentage,
    calculate_safe_misses,
    get_monthly_analytics,
    get_overall_analytics,
    get_subject_wise_analytics,
)
from bot.services.attendance_service import (
    delete_attendance_record,
    get_attendance_history,
    get_today_schedule_with_status,
    is_attendance_marked,
    mark_attendance,
    mark_date_as_holiday,
    update_attendance_status,
    upsert_manual_attendance,
)
from bot.services.export_service import (
    cleanup_file,
    export_attendance_csv,
    export_attendance_excel,
    generate_attendance_chart,
)
from bot.services.timetable_service import (
    add_lecture,
    delete_lecture,
    get_user_timetable,
    update_lecture,
)


class BaseBotServiceTest(unittest.TestCase):
    """Isolates every test in its own temporary SQLite database."""

    def setUp(self) -> None:
        self.temp_dir = Path(tempfile.mkdtemp())
        self.original_db_path = db.DB_PATH
        db.DB_PATH = self.temp_dir / "test_attendance.db"
        db.init_db()
        db.upsert_user(user_id=101, chat_id=101, first_name="StudentA")
        db.upsert_user(user_id=202, chat_id=202, first_name="StudentB")

    def tearDown(self) -> None:
        db.DB_PATH = self.original_db_path
        gc.collect()
        shutil.rmtree(self.temp_dir, ignore_errors=True)


class TestAnalyticsMath(unittest.TestCase):
    """Pure math checks for percentages, safe misses, and recovery counts."""

    def test_zero_conducted_returns_zero(self) -> None:
        self.assertEqual(calculate_percentage(0, 0), 0.0)
        self.assertEqual(calculate_safe_misses(0, 0, 75.0), 0)
        self.assertEqual(calculate_classes_needed(0, 0, 75.0), 0)

    def test_safe_misses_uses_floor(self) -> None:
        # 16/20 = 80%, target 75% -> floor(16/0.75 - 20) = floor(1.33) = 1
        self.assertEqual(calculate_safe_misses(16, 20, 75.0), 1)
        self.assertEqual(calculate_classes_needed(16, 20, 75.0), 0)

    def test_classes_needed_uses_ceil(self) -> None:
        # 12/20 = 60%, target 75% -> ceil((15 - 12) / 0.25) = 12
        self.assertEqual(calculate_classes_needed(12, 20, 75.0), 12)
        self.assertEqual(calculate_safe_misses(12, 20, 75.0), 0)

    def test_hundred_percent_target_impossible_after_absence(self) -> None:
        self.assertIsNone(calculate_classes_needed(4, 5, 100.0))


class TestTimetableService(BaseBotServiceTest):
    """CRUD, validation, overlap detection, and multi-user isolation."""

    def test_rejects_invalid_and_overlapping_times(self) -> None:
        ok, _, _ = add_lecture(101, "Monday", "DBMS", "CS201", "11:00", "10:00")
        self.assertFalse(ok)

        ok, _, lec = add_lecture(101, "Monday", "DBMS", "CS201", "09:00", "10:00")
        self.assertTrue(ok)
        self.assertIsNotNone(lec)

        # Overlapping slot on the same weekday must fail
        ok, msg, _ = add_lecture(101, "Monday", "OS", "CS202", "09:30", "10:30")
        self.assertFalse(ok)
        self.assertIn("Time conflict", msg)

        # Same time on a different weekday must succeed
        ok, _, _ = add_lecture(101, "Tuesday", "OS", "CS202", "09:30", "10:30")
        self.assertTrue(ok)

    def test_multi_user_isolation_and_crud(self) -> None:
        _, _, lec_a = add_lecture(101, "Monday", "CN", "CS301", "10:00", "11:00")
        add_lecture(202, "Monday", "AI", "CS401", "10:00", "11:00")

        self.assertEqual(len(get_user_timetable(101)), 1)
        self.assertEqual(get_user_timetable(101)[0]["subject_name"], "CN")
        self.assertEqual(get_user_timetable(202)[0]["subject_name"], "AI")

        ok, _, updated = update_lecture(
            101, lec_a["id"], "Wednesday", "Computer Networks", "CS301", "11:00", "12:00"
        )
        self.assertTrue(ok)
        self.assertEqual(updated["day"], "Wednesday")

        self.assertTrue(delete_lecture(101, lec_a["id"]))
        self.assertEqual(len(get_user_timetable(101)), 0)


class TestAttendanceAndExports(BaseBotServiceTest):
    """Duplicate prevention, /mark UPSERT, /holiday, ON DELETE SET NULL, and exports."""

    def test_duplicate_prevention_and_manual_upsert(self) -> None:
        _, _, lec = add_lecture(101, "Monday", "DBMS", "CS201", "09:00", "10:00")

        ok, _, _ = mark_attendance(101, lec["id"], "2026-12-14", "Present", "user")
        self.assertTrue(ok)
        self.assertTrue(is_attendance_marked(101, lec["id"], "2026-12-14"))

        # Second insert for same lecture/date must be rejected by UNIQUE constraint
        ok_dup, _, _ = mark_attendance(101, lec["id"], "2026-12-14", "Absent", "user")
        self.assertFalse(ok_dup)

        # Manual /mark UPSERT updates the existing row cleanly without error
        ok_manual, _, _ = upsert_manual_attendance(
            101, lec["id"], "2026-12-14", "Absent"
        )
        self.assertTrue(ok_manual)

        history = get_attendance_history(101, limit=5)
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["status"], "Absent")
        self.assertEqual(history[0]["marked_by"], "manual")

    def test_holiday_cancelled_excluded_and_history_survives_lecture_delete(self) -> None:
        _, _, lec1 = add_lecture(101, "Monday", "DBMS", "CS201", "09:00", "10:00")
        _, _, lec2 = add_lecture(101, "Monday", "OS", "CS202", "10:00", "11:00")

        mark_attendance(101, lec1["id"], "2026-12-07", "Present", "user")
        mark_attendance(101, lec2["id"], "2026-12-07", "Absent", "auto")

        # Mark next Monday as a holiday -> both lectures become Cancelled
        cancelled = mark_date_as_holiday(101, "Monday", "2026-12-14")
        self.assertEqual(len(cancelled), 2)

        today_view = get_today_schedule_with_status(101, "Monday", "2026-12-14")
        self.assertTrue(all(item["status"] == "Cancelled" for item in today_view))

        # Overall percentage must ignore the 2 Cancelled classes (1 Present / 2 Conducted = 50%)
        overall = get_overall_analytics(101, target_pct=75.0)
        self.assertEqual(overall["conducted"], 2)
        self.assertEqual(overall["cancelled"], 2)
        self.assertAlmostEqual(overall["percentage"], 50.0)

        # Monthly analytics check
        monthly = get_monthly_analytics(101, "2026-12", target_pct=75.0)
        self.assertEqual(monthly["overall"]["conducted"], 2)

        # Deleting a lecture preserves its attendance history (ON DELETE SET NULL)
        self.assertTrue(delete_lecture(101, lec1["id"]))
        subjects = get_subject_wise_analytics(101, target_pct=75.0)
        subject_names = [s["subject_name"] for s in subjects]
        self.assertIn("DBMS", subject_names)

        # Edit and delete a single attendance record
        history = get_attendance_history(101, limit=10)
        updated = update_attendance_status(101, history[0]["id"], "Present")
        self.assertEqual(updated["status"], "Present")
        self.assertTrue(delete_attendance_record(101, history[0]["id"]))

    def test_csv_excel_and_chart_exports(self) -> None:
        _, _, lec = add_lecture(101, "Monday", "DBMS", "CS201", "09:00", "10:00")
        upsert_manual_attendance(101, lec["id"], "2026-12-14", "Present")

        csv_path = export_attendance_csv(101)
        excel_path = export_attendance_excel(101, target_pct=75.0)
        chart_path = generate_attendance_chart(101, target_pct=75.0)

        try:
            self.assertIsNotNone(csv_path)
            self.assertTrue(csv_path.exists())

            self.assertIsNotNone(excel_path)
            self.assertTrue(excel_path.exists())
            xls = pd.ExcelFile(excel_path)
            self.assertIn("Attendance Log", xls.sheet_names)
            self.assertIn("Subject Summary", xls.sheet_names)
            xls.close()

            self.assertIsNotNone(chart_path)
            self.assertTrue(chart_path.exists())
            self.assertGreater(chart_path.stat().st_size, 0)
        finally:
            cleanup_file(csv_path)
            cleanup_file(excel_path)
            cleanup_file(chart_path)

        self.assertFalse(csv_path.exists())
        self.assertFalse(excel_path.exists())
        self.assertFalse(chart_path.exists())


if __name__ == "__main__":
    unittest.main()