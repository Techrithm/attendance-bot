from datetime import datetime
from telegram import Update
from telegram.ext import ContextTypes

from bot.services.attendance_service import (
    get_today_schedule_with_status,
    mark_attendance,
)
from bot.services.timetable_service import format_time_12h


async def attendance_button_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Handle Present/Absent inline button clicks from automated prompts."""
    query = update.callback_query
    await query.answer()

    # Callback format: att|<status>|<lecture_id>|<YYYY-MM-DD>
    parts = query.data.split("|")
    if len(parts) != 4:
        await query.edit_message_text("Invalid attendance response data.")
        return

    _, status, lecture_id_str, lecture_date = parts
    lecture_id = int(lecture_id_str)
    user_id = update.effective_user.id

    success, message, lec = mark_attendance(
        user_id=user_id,
        lecture_id=lecture_id,
        lecture_date=lecture_date,
        status=status,
        marked_by="user",
    )

    if not success:
        await query.edit_message_text(message)
        return

    await query.edit_message_text(
        f"Attendance Recorded: {status}\n\n"
        f"Subject: {lec['subject_name']} ({lec['subject_code']})\n"
        f"Date: {lecture_date}"
    )


async def today_command(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Show today's scheduled lectures along with their attendance status."""
    now = datetime.now()
    day_name = now.strftime("%A")
    today_str = now.strftime("%Y-%m-%d")
    user_id = update.effective_user.id

    lectures = get_today_schedule_with_status(user_id, day_name, today_str)

    if not lectures:
        await update.message.reply_text(
            f"No lectures scheduled for {day_name} ({today_str})."
        )
        return

    lines = [f"Today's Schedule ({day_name}, {today_str}):\n"]
    for lec in lectures:
        start_12 = format_time_12h(lec["start_time"])
        end_12 = format_time_12h(lec["end_time"])
        lines.append(
            f"- {start_12} - {end_12} | {lec['subject_name']} "
            f"({lec['subject_code']}) -> [{lec['status']}]"
        )

    await update.message.reply_text("\n".join(lines))