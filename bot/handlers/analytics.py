from datetime import datetime
from telegram import Update
from telegram.ext import ContextTypes

from bot.services.analytics_service import (
    get_monthly_analytics,
    get_overall_analytics,
    get_subject_wise_analytics,
)
from database.db import get_user_target_percentage, update_user_target_percentage

from bot.services.export_service import (
    cleanup_file,
    export_attendance_csv,
    export_attendance_excel,
    generate_attendance_chart,
)


def _format_guidance(stats: dict) -> str:
    """Format safe-miss or recovery guidance for a subject or overall stats."""
    if stats["conducted"] == 0:
        return "No classes conducted yet"

    if stats["below_target"]:
        needed = stats["classes_needed"]
        if needed is None:
            return "100% target cannot be recovered after an absence"
        return f"Below target! Attend next {needed} class(es) to recover"

    return f"On track | Can safely miss: {stats['safe_misses']} class(es)"


async def report_command(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Display overall and subject-wise attendance analytics."""
    user_id = update.effective_user.id
    target_pct = get_user_target_percentage(user_id)
    overall = get_overall_analytics(user_id, target_pct)
    subjects = get_subject_wise_analytics(user_id, target_pct)

    if not subjects:
        await update.message.reply_text(
            "No attendance records found yet.\n"
            "Once you respond to attendance prompts, your report will appear here."
        )
        return

    lines = [
        f"Attendance Report (Target: {target_pct:.1f}%)\n",
        "OVERALL SUMMARY:",
        f"Attended: {overall['present']} / {overall['conducted']} lectures "
        f"({overall['percentage']:.1f}%)",
    ]
    if overall["cancelled"] > 0:
        lines.append(f"Cancelled/Holidays: {overall['cancelled']}")
    lines.append(f"Status: {_format_guidance(overall)}\n")

    lines.append("SUBJECT-WISE BREAKDOWN:")
    low_subjects = []

    for sub in subjects:
        flag = "[LOW] " if sub["below_target"] else ""
        if sub["below_target"]:
            low_subjects.append(f"{sub['subject_name']} ({sub['percentage']:.1f}%)")

        lines.append(
            f"\n{flag}{sub['subject_name']} ({sub['subject_code']})\n"
            f"  Attended: {sub['present']} / {sub['conducted']} "
            f"({sub['percentage']:.1f}%)\n"
            f"  {_format_guidance(sub)}"
        )

    if low_subjects:
        lines.append(
            f"\nWarning - Below {target_pct:.1f}%: " + ", ".join(low_subjects)
        )

    await update.message.reply_text("\n".join(lines))


async def monthly_command(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Display attendance summary for the current or specified YYYY-MM month."""
    user_id = update.effective_user.id
    target_pct = get_user_target_percentage(user_id)

    if context.args:
        year_month = context.args[0].strip()
        try:
            month_dt = datetime.strptime(year_month, "%Y-%m")
        except ValueError:
            await update.message.reply_text(
                "Invalid month format. Use YYYY-MM (for example, /monthly 2026-12)."
            )
            return
    else:
        month_dt = datetime.now()
        year_month = month_dt.strftime("%Y-%m")

    month_label = month_dt.strftime("%B %Y")
    data = get_monthly_analytics(user_id, year_month, target_pct)
    overall = data["overall"]
    subjects = data["subjects"]

    if not subjects:
        await update.message.reply_text(
            f"No attendance records found for {month_label} ({year_month})."
        )
        return

    lines = [
        f"Monthly Attendance Summary - {month_label}\n",
        f"Overall: {overall['present']} / {overall['conducted']} "
        f"({overall['percentage']:.1f}%)",
    ]
    if overall["cancelled"] > 0:
        lines.append(f"Cancelled: {overall['cancelled']}")

    lines.append("\nBy Subject:")
    for sub in subjects:
        flag = "[LOW] " if sub["below_target"] else ""
        lines.append(
            f"- {flag}{sub['subject_name']} ({sub['subject_code']}): "
            f"{sub['present']}/{sub['conducted']} ({sub['percentage']:.1f}%)"
        )

    await update.message.reply_text("\n".join(lines))


async def set_target_command(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """View or update the required attendance target percentage."""
    user_id = update.effective_user.id

    if not context.args:
        current = get_user_target_percentage(user_id)
        await update.message.reply_text(
            f"Your current target attendance threshold is {current:.1f}%.\n\n"
            "To change it, send:\n"
            "/settarget 75"
        )
        return

    try:
        target = float(context.args[0].replace("%", ""))
    except ValueError:
        await update.message.reply_text(
            "Please enter a valid number (for example, /settarget 75 or /settarget 80)."
        )
        return

    if target < 1.0 or target > 100.0:
        await update.message.reply_text(
            "Please choose a target percentage between 1 and 100."
        )
        return

    update_user_target_percentage(user_id, round(target, 2))
    await update.message.reply_text(
        f"Target attendance threshold updated to {target:.1f}%."
    )

async def export_csv_command(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Generate and send the user's attendance history as a CSV file."""
    user_id = update.effective_user.id
    file_path = export_attendance_csv(user_id)

    if not file_path:
        await update.message.reply_text(
            "No attendance records found to export."
        )
        return

    try:
        with open(file_path, "rb") as csv_file:
            await update.message.reply_document(
                document=csv_file,
                filename="attendance_report.csv",
                caption="Here is your attendance history in CSV format.",
            )
    finally:
        cleanup_file(file_path)


async def export_excel_command(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Generate and send a multi-sheet Excel attendance report."""
    user_id = update.effective_user.id
    target_pct = get_user_target_percentage(user_id)
    file_path = export_attendance_excel(user_id, target_pct)

    if not file_path:
        await update.message.reply_text(
            "No attendance records found to export."
        )
        return

    try:
        with open(file_path, "rb") as excel_file:
            await update.message.reply_document(
                document=excel_file,
                filename="attendance_report.xlsx",
                caption="Here is your Excel attendance report (Log + Subject Summary).",
            )
    finally:
        cleanup_file(file_path)


async def chart_command(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Generate and send a subject-wise attendance bar chart."""
    user_id = update.effective_user.id
    target_pct = get_user_target_percentage(user_id)
    file_path = generate_attendance_chart(user_id, target_pct)

    if not file_path:
        await update.message.reply_text(
            "Not enough conducted lecture data to generate a chart yet."
        )
        return

    try:
        with open(file_path, "rb") as chart_file:
            await update.message.reply_photo(
                photo=chart_file,
                caption=f"Subject-wise attendance chart (Target: {target_pct:.1f}%).",
            )
    finally:
        cleanup_file(file_path)