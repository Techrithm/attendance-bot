import logging
from datetime import datetime
from typing import Set, Tuple

from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes

from bot.services.attendance_service import (
    get_lectures_ending_at,
    get_today_schedule_with_status,
    is_attendance_marked,
    mark_attendance,
)
from bot.services.timetable_service import format_time_12h
from database.db import get_all_users

logger = logging.getLogger(__name__)

# Tracks prompts already sent today: (user_id, lecture_id, lecture_date)
_sent_prompts: Set[Tuple[int, int, str]] = set()


def build_deadline_job_name(
    user_id: int, lecture_id: int, lecture_date: str
) -> str:
    """Return a predictable unique job name for a lecture's auto-absent timer."""
    return f"auto_absent_{user_id}_{lecture_id}_{lecture_date}"


async def auto_mark_absent(context: ContextTypes.DEFAULT_TYPE) -> None:
    """One-shot job that marks a lecture Absent if the user missed the deadline."""
    data = context.job.data
    user_id = data["user_id"]
    chat_id = data["chat_id"]
    lecture_id = data["lecture_id"]
    lecture_date = data["lecture_date"]
    subject_name = data["subject_name"]
    subject_code = data["subject_code"]
    message_id = data["message_id"]
    deadline_minutes = data["deadline_minutes"]

    # Safety check: do nothing if the user already responded
    if is_attendance_marked(user_id, lecture_id, lecture_date):
        return

    success, _, _ = mark_attendance(
        user_id=user_id,
        lecture_id=lecture_id,
        lecture_date=lecture_date,
        status="Absent",
        marked_by="auto",
    )

    if not success:
        return

    # Remove expired buttons from the original prompt message
    try:
        await context.bot.edit_message_text(
            chat_id=chat_id,
            message_id=message_id,
            text=(
                "Attendance Auto-Marked: Absent\n\n"
                f"Subject: {subject_name} ({subject_code})\n"
                f"Date: {lecture_date}\n"
                f"Reason: No response within {deadline_minutes} minute(s)."
            ),
        )
    except Exception as exc:
        logger.warning("Could not edit expired prompt message: %s", exc)

    # Send a fresh alert so the user knows the lecture was auto-marked Absent
    try:
        await context.bot.send_message(
            chat_id=chat_id,
            text=(
                f"Deadline expired ({deadline_minutes} min). "
                f"{subject_name} ({subject_code}) on {lecture_date} "
                "was automatically marked as Absent."
            ),
        )
        logger.info(
            "Auto-marked Absent for user %s: %s (%s)",
            user_id,
            subject_name,
            lecture_date,
        )
    except Exception as exc:
        logger.error("Failed to send auto-absent notice to user %s: %s", user_id, exc)


async def check_and_send_attendance_prompts(
    context: ContextTypes.DEFAULT_TYPE,
) -> None:
    """Background job that checks for lectures ending now and schedules deadline timers."""
    now = datetime.now()
    day_name = now.strftime("%A")
    current_time = now.strftime("%H:%M")
    today_str = now.strftime("%Y-%m-%d")

    for entry in list(_sent_prompts):
        if entry[2] != today_str:
            _sent_prompts.discard(entry)

    ending_lectures = get_lectures_ending_at(day_name, current_time)

    for lec in ending_lectures:
        user_id = lec["user_id"]
        lecture_id = lec["lecture_id"]
        deadline_minutes = lec["deadline_minutes"]
        prompt_key = (user_id, lecture_id, today_str)

        if prompt_key in _sent_prompts:
            continue

        if is_attendance_marked(user_id, lecture_id, today_str):
            _sent_prompts.add(prompt_key)
            continue

        start_12 = format_time_12h(lec["start_time"])
        end_12 = format_time_12h(lec["end_time"])

        prompt_text = (
            "Attendance Check\n\n"
            f"Subject: {lec['subject_name']} ({lec['subject_code']})\n"
            f"Time: {start_12} - {end_12}\n"
            f"Date: {today_str}\n\n"
            f"Were you Present or Absent?\n"
            f"(Auto-marked Absent if no response within {deadline_minutes} min.)"
        )

        keyboard = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton(
                        "Present",
                        callback_data=f"att|Present|{lecture_id}|{today_str}",
                    ),
                    InlineKeyboardButton(
                        "Absent",
                        callback_data=f"att|Absent|{lecture_id}|{today_str}",
                    ),
                ]
            ]
        )

        try:
            sent_message = await context.bot.send_message(
                chat_id=lec["chat_id"],
                text=prompt_text,
                reply_markup=keyboard,
            )
            _sent_prompts.add(prompt_key)

            # Schedule the one-shot auto-absent timer for this specific lecture
            job_name = build_deadline_job_name(user_id, lecture_id, today_str)
            context.job_queue.run_once(
                auto_mark_absent,
                when=deadline_minutes * 60,
                name=job_name,
                data={
                    "user_id": user_id,
                    "chat_id": lec["chat_id"],
                    "lecture_id": lecture_id,
                    "lecture_date": today_str,
                    "subject_name": lec["subject_name"],
                    "subject_code": lec["subject_code"],
                    "message_id": sent_message.message_id,
                    "deadline_minutes": deadline_minutes,
                },
            )

            logger.info(
                "Sent prompt and scheduled %s-min timer for user %s (%s)",
                deadline_minutes,
                user_id,
                lec["subject_name"],
            )
        except Exception as exc:
            logger.error(
                "Failed to send attendance prompt to user %s: %s",
                user_id,
                exc,
            )


async def send_daily_summaries(context: ContextTypes.DEFAULT_TYPE) -> None:
    """Scheduled end-of-day job that sends each user a summary of today's attendance."""
    now = datetime.now()
    day_name = now.strftime("%A")
    today_str = now.strftime("%Y-%m-%d")

    for user in get_all_users():
        lectures = get_today_schedule_with_status(
            user["user_id"], day_name, today_str
        )

        # Stay quiet on days with no scheduled lectures
        if not lectures:
            continue

        present_count = sum(1 for lec in lectures if lec["status"] == "Present")
        absent_count = sum(1 for lec in lectures if lec["status"] == "Absent")
        cancelled_count = sum(1 for lec in lectures if lec["status"] == "Cancelled")
        pending_count = sum(1 for lec in lectures if lec["status"] == "Pending")

        conducted = present_count + absent_count
        daily_pct = (present_count / conducted * 100) if conducted > 0 else 0.0

        lines = [f"Daily Attendance Summary ({day_name}, {today_str})\n"]
        for lec in lectures:
            start_12 = format_time_12h(lec["start_time"])
            end_12 = format_time_12h(lec["end_time"])
            lines.append(
                f"- {start_12} - {end_12} | {lec['subject_name']} -> [{lec['status']}]"
            )

        lines.append(
            f"\nPresent: {present_count} | Absent: {absent_count} | "
            f"Cancelled: {cancelled_count} | Pending: {pending_count}"
        )
        if conducted > 0:
            lines.append(f"Today's Attendance: {daily_pct:.1f}%")

        try:
            await context.bot.send_message(
                chat_id=user["chat_id"],
                text="\n".join(lines),
            )
            logger.info("Sent daily summary to user %s", user["user_id"])
        except Exception as exc:
            logger.error(
                "Failed to send daily summary to user %s: %s",
                user["user_id"],
                exc,
            )