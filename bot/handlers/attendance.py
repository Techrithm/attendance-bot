from datetime import datetime
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from bot.scheduler.attendance_scheduler import build_deadline_job_name
from bot.services.attendance_service import (
    delete_attendance_record,
    get_attendance_history,
    get_attendance_record_by_id,
    get_today_schedule_with_status,
    mark_attendance,
    mark_date_as_holiday,
    update_attendance_status,
    upsert_manual_attendance,
)
from bot.services.timetable_service import format_time_12h, get_lecture_by_id
from database.db import get_user_deadline, update_user_deadline


async def attendance_button_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Handle Present/Absent clicks and cancel the pending auto-absent timer."""
    query = update.callback_query
    await query.answer()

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

    # Cancel the pending auto-absent timer if one is still waiting
    job_name = build_deadline_job_name(user_id, lecture_id, lecture_date)
    for job in context.job_queue.get_jobs_by_name(job_name):
        job.schedule_removal()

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


async def set_deadline_command(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """View or update the auto-absent response deadline in minutes."""
    user_id = update.effective_user.id

    if not context.args:
        current = get_user_deadline(user_id)
        await update.message.reply_text(
            f"Your current response deadline is {current} minute(s).\n\n"
            "To change it, send:\n"
            "/setdeadline 30"
        )
        return

    try:
        minutes = int(context.args[0])
    except ValueError:
        await update.message.reply_text(
            "Please enter a whole number of minutes (e.g., /setdeadline 30)."
        )
        return

    if minutes < 1 or minutes > 240:
        await update.message.reply_text(
            "Please choose a deadline between 1 and 240 minutes."
        )
        return

    update_user_deadline(user_id, minutes)
    await update.message.reply_text(
        f"Response deadline updated to {minutes} minute(s).\n"
        "Unanswered attendance prompts will be auto-marked Absent after this time."
    )


async def history_command(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Show recent attendance records (default 10, max 50)."""
    user_id = update.effective_user.id
    limit = 10

    if context.args:
        try:
            limit = int(context.args[0])
            limit = max(1, min(limit, 50))
        except ValueError:
            await update.message.reply_text(
                "Please enter a valid number (for example, /history 20)."
            )
            return

    records = get_attendance_history(user_id, limit=limit)
    if not records:
        await update.message.reply_text("No attendance history found yet.")
        return

    lines = [f"Recent Attendance History (Last {len(records)}):\n"]
    for rec in records:
        lines.append(
            f"#{rec['id']} | {rec['lecture_date']} | "
            f"{rec['subject_name']} ({rec['subject_code']}) -> "
            f"[{rec['status']}] ({rec['marked_by']})"
        )

    lines.append("\nUse /editattendance to update or delete a record.")
    await update.message.reply_text("\n".join(lines))


async def edit_attendance_command(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Display recent attendance records as inline buttons to edit or delete."""
    user_id = update.effective_user.id
    records = get_attendance_history(user_id, limit=10)

    if not records:
        await update.message.reply_text("No attendance records to edit yet.")
        return

    buttons = [
        [
            InlineKeyboardButton(
                f"#{rec['id']} | {rec['lecture_date']} | "
                f"{rec['subject_name']} [{rec['status']}]",
                callback_data=f"hist_pick_{rec['id']}",
            )
        ]
        for rec in records
    ]
    buttons.append([InlineKeyboardButton("Cancel", callback_data="hist_cancel")])

    await update.message.reply_text(
        "Select an attendance record to edit or delete:",
        reply_markup=InlineKeyboardMarkup(buttons),
    )


async def edit_attendance_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Handle record selection, status updates, and deletions from /editattendance."""
    query = update.callback_query
    await query.answer()

    data = query.data
    user_id = update.effective_user.id

    if data == "hist_cancel":
        await query.edit_message_text("Action cancelled.")
        return

    # Step 1: User picked a record -> show Present / Absent / Cancelled / Delete buttons
    if data.startswith("hist_pick_"):
        record_id = int(data.replace("hist_pick_", ""))
        rec = get_attendance_record_by_id(user_id, record_id)
        if not rec:
            await query.edit_message_text("That attendance record no longer exists.")
            return

        keyboard = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton(
                        "Present", callback_data=f"hist_set_{record_id}_Present"
                    ),
                    InlineKeyboardButton(
                        "Absent", callback_data=f"hist_set_{record_id}_Absent"
                    ),
                ],
                [
                    InlineKeyboardButton(
                        "Cancelled",
                        callback_data=f"hist_set_{record_id}_Cancelled",
                    ),
                    InlineKeyboardButton(
                        "Delete Record", callback_data=f"hist_del_{record_id}"
                    ),
                ],
                [InlineKeyboardButton("Cancel", callback_data="hist_cancel")],
            ]
        )

        await query.edit_message_text(
            f"Editing Record #{rec['id']}\n"
            f"Subject: {rec['subject_name']} ({rec['subject_code']})\n"
            f"Date: {rec['lecture_date']}\n"
            f"Current Status: {rec['status']} ({rec['marked_by']})\n\n"
            "Choose a new status or delete this record:",
            reply_markup=keyboard,
        )
        return

    # Step 2a: User chose a new status
    if data.startswith("hist_set_"):
        _, _, record_id_str, new_status = data.split("_")
        record_id = int(record_id_str)
        updated = update_attendance_status(user_id, record_id, new_status)

        if not updated:
            await query.edit_message_text("Could not update: record not found.")
            return

        await query.edit_message_text(
            f"Updated Record #{updated['id']}\n"
            f"Subject: {updated['subject_name']} ({updated['subject_code']})\n"
            f"Date: {updated['lecture_date']}\n"
            f"New Status: {updated['status']} (manual)"
        )
        return

    # Step 2b: User chose to permanently delete the record
    if data.startswith("hist_del_"):
        record_id = int(data.replace("hist_del_", ""))
        deleted = delete_attendance_record(user_id, record_id)

        if deleted:
            await query.edit_message_text(
                f"Attendance record #{record_id} has been permanently deleted."
            )
        else:
            await query.edit_message_text("Record not found or already deleted.")


async def holiday_command(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Mark all lectures for today (or a specified YYYY-MM-DD date) as Cancelled."""
    user_id = update.effective_user.id

    if context.args:
        date_str = context.args[0].strip()
        try:
            target_dt = datetime.strptime(date_str, "%Y-%m-%d")
        except ValueError:
            await update.message.reply_text(
                "Invalid date format. Use YYYY-MM-DD (for example, /holiday 2026-12-25)."
            )
            return
    else:
        target_dt = datetime.now()
        date_str = target_dt.strftime("%Y-%m-%d")

    day_name = target_dt.strftime("%A")
    cancelled_lectures = mark_date_as_holiday(user_id, day_name, date_str)

    if not cancelled_lectures:
        await update.message.reply_text(
            f"No lectures are scheduled on {day_name} ({date_str})."
        )
        return

    # Cancel any pending auto-absent timers for that date
    for lec in cancelled_lectures:
        job_name = build_deadline_job_name(user_id, lec["id"], date_str)
        for job in context.job_queue.get_jobs_by_name(job_name):
            job.schedule_removal()

    lines = [
        f"Holiday Recorded ({day_name}, {date_str})\n",
        "Marked as Cancelled:",
    ]
    for lec in cancelled_lectures:
        lines.append(f"- {lec['subject_name']} ({lec['subject_code']})")

    lines.append("\nCancelled classes do not affect your attendance percentage.")
    await update.message.reply_text("\n".join(lines))

async def mark_command(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Show scheduled lectures for today (or YYYY-MM-DD) to mark attendance manually."""
    user_id = update.effective_user.id

    if context.args:
        date_str = context.args[0].strip()
        try:
            target_dt = datetime.strptime(date_str, "%Y-%m-%d")
        except ValueError:
            await update.message.reply_text(
                "Invalid date format. Use YYYY-MM-DD (for example, /mark 2026-12-14)."
            )
            return
    else:
        target_dt = datetime.now()
        date_str = target_dt.strftime("%Y-%m-%d")

    day_name = target_dt.strftime("%A")
    lectures = get_today_schedule_with_status(user_id, day_name, date_str)

    if not lectures:
        await update.message.reply_text(
            f"No lectures are scheduled on {day_name} ({date_str})."
        )
        return

    buttons = [
        [
            InlineKeyboardButton(
                f"{format_time_12h(lec['start_time'])} - "
                f"{lec['subject_name']} [{lec['status']}]",
                callback_data=f"mark_pick|{lec['id']}|{date_str}",
            )
        ]
        for lec in lectures
    ]
    buttons.append([InlineKeyboardButton("Cancel", callback_data="mark_cancel")])

    await update.message.reply_text(
        f"Select a lecture on {day_name} ({date_str}) to mark attendance:",
        reply_markup=InlineKeyboardMarkup(buttons),
    )


async def mark_button_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Handle lecture selection and Present/Absent/Cancelled buttons for /mark."""
    query = update.callback_query
    await query.answer()

    data = query.data
    user_id = update.effective_user.id

    if data == "mark_cancel":
        await query.edit_message_text("Manual marking cancelled.")
        return

    # Step 1: User picked a lecture -> show Present / Absent / Cancelled buttons
    if data.startswith("mark_pick|"):
        _, lecture_id_str, date_str = data.split("|")
        lecture_id = int(lecture_id_str)
        lec = get_lecture_by_id(user_id, lecture_id)

        if not lec:
            await query.edit_message_text("That lecture no longer exists.")
            return

        keyboard = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton(
                        "Present",
                        callback_data=f"mark_set|Present|{lecture_id}|{date_str}",
                    ),
                    InlineKeyboardButton(
                        "Absent",
                        callback_data=f"mark_set|Absent|{lecture_id}|{date_str}",
                    ),
                ],
                [
                    InlineKeyboardButton(
                        "Cancelled",
                        callback_data=f"mark_set|Cancelled|{lecture_id}|{date_str}",
                    ),
                    InlineKeyboardButton("Cancel", callback_data="mark_cancel"),
                ],
            ]
        )

        await query.edit_message_text(
            f"Mark Attendance\n\n"
            f"Subject: {lec['subject_name']} ({lec['subject_code']})\n"
            f"Time: {format_time_12h(lec['start_time'])} - "
            f"{format_time_12h(lec['end_time'])}\n"
            f"Date: {date_str}\n\n"
            "Select status:",
            reply_markup=keyboard,
        )
        return

    # Step 2: User selected Present, Absent, or Cancelled -> save via UPSERT
    if data.startswith("mark_set|"):
        _, status, lecture_id_str, date_str = data.split("|")
        lecture_id = int(lecture_id_str)

        success, message, lec = upsert_manual_attendance(
            user_id=user_id,
            lecture_id=lecture_id,
            lecture_date=date_str,
            status=status,
        )

        if not success:
            await query.edit_message_text(message)
            return

        # Cancel any pending auto-absent timer for this lecture and date
        job_name = build_deadline_job_name(user_id, lecture_id, date_str)
        for job in context.job_queue.get_jobs_by_name(job_name):
            job.schedule_removal()

        await query.edit_message_text(
            f"Manual Attendance Saved: {status}\n\n"
            f"Subject: {lec['subject_name']} ({lec['subject_code']})\n"
            f"Date: {date_str}"
        )