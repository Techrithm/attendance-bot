import logging
from datetime import datetime
from typing import Set, Tuple

from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes

from bot.services.attendance_service import (
    get_lectures_ending_at,
    is_attendance_marked,
)
from bot.services.timetable_service import format_time_12h

logger = logging.getLogger(__name__)

# Tracks prompts already sent today: (user_id, lecture_id, lecture_date)
_sent_prompts: Set[Tuple[int, int, str]] = set()


async def check_and_send_attendance_prompts(
    context: ContextTypes.DEFAULT_TYPE,
) -> None:
    """Background job that checks for lectures ending right now and sends prompts."""
    now = datetime.now()
    day_name = now.strftime("%A")
    current_time = now.strftime("%H:%M")
    today_str = now.strftime("%Y-%m-%d")

    # Keep the in-memory tracker clean by discarding entries from previous days
    for entry in list(_sent_prompts):
        if entry[2] != today_str:
            _sent_prompts.discard(entry)

    ending_lectures = get_lectures_ending_at(day_name, current_time)

    for lec in ending_lectures:
        user_id = lec["user_id"]
        lecture_id = lec["lecture_id"]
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
            "Were you Present or Absent?"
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
            await context.bot.send_message(
                chat_id=lec["chat_id"],
                text=prompt_text,
                reply_markup=keyboard,
            )
            _sent_prompts.add(prompt_key)
            logger.info(
                "Sent attendance prompt to user %s for %s (%s)",
                user_id,
                lec["subject_name"],
                today_str,
            )
        except Exception as exc:
            logger.error(
                "Failed to send attendance prompt to user %s: %s",
                user_id,
                exc,
            )