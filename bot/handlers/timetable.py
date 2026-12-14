from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)

from bot.services.timetable_service import (
    WEEKDAYS,
    add_lecture,
    delete_lecture,
    format_time_12h,
    get_lecture_by_id,
    get_user_timetable,
    parse_time_24h,
    update_lecture,
)

# Conversation states for /addlecture
ADD_DAY, ADD_SUBJECT, ADD_CODE, ADD_START, ADD_END = range(5)

# Conversation states for /editlecture
EDIT_SELECT, EDIT_DAY, EDIT_SUBJECT, EDIT_CODE, EDIT_START, EDIT_END = range(6)


def _build_weekday_keyboard(
    prefix: str, keep_current: str | None = None
) -> InlineKeyboardMarkup:
    """Build a 2-column inline keyboard of weekdays."""
    rows = []
    for i in range(0, len(WEEKDAYS), 2):
        row = [
            InlineKeyboardButton(day, callback_data=f"{prefix}{day}")
            for day in WEEKDAYS[i : i + 2]
        ]
        rows.append(row)

    if keep_current:
        rows.append(
            [
                InlineKeyboardButton(
                    f"Keep current ({keep_current})",
                    callback_data=f"{prefix}KEEP",
                )
            ]
        )
    return InlineKeyboardMarkup(rows)


# ==================== /timetable ====================


async def view_timetable(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Display the user's weekly timetable grouped by weekday."""
    user_id = update.effective_user.id
    lectures = get_user_timetable(user_id)

    if not lectures:
        await update.message.reply_text(
            "Your timetable is empty.\nUse /addlecture to add your first lecture."
        )
        return

    lines = ["Your Weekly Timetable:\n"]
    current_day = None

    for lec in lectures:
        if lec["day"] != current_day:
            current_day = lec["day"]
            lines.append(f"\n{current_day}:")

        start_12 = format_time_12h(lec["start_time"])
        end_12 = format_time_12h(lec["end_time"])
        lines.append(
            f"  #{lec['id']} | {start_12} - {end_12} | "
            f"{lec['subject_name']} ({lec['subject_code']})"
        )

    await update.message.reply_text("\n".join(lines))


# ==================== /addlecture ====================


async def add_lecture_start(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    """Start the /addlecture conversation by asking for the weekday."""
    context.user_data.clear()
    await update.message.reply_text(
        "Let's add a lecture. Select the weekday (or send /cancel anytime):",
        reply_markup=_build_weekday_keyboard("add_day_"),
    )
    return ADD_DAY


async def add_lecture_day(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    """Save selected weekday and ask for subject name."""
    query = update.callback_query
    await query.answer()

    day = query.data.replace("add_day_", "")
    context.user_data["day"] = day

    await query.edit_message_text(
        f"Weekday: {day}\n\nEnter the subject name (e.g., DBMS or Data Structures):"
    )
    return ADD_SUBJECT


async def add_lecture_subject(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    """Save subject name and ask for subject code."""
    context.user_data["subject_name"] = update.message.text.strip()
    await update.message.reply_text(
        "Enter the subject code (e.g., CS301, or type N/A if none):"
    )
    return ADD_CODE


async def add_lecture_code(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    """Save subject code and ask for start time."""
    context.user_data["subject_code"] = update.message.text.strip()
    await update.message.reply_text(
        "Enter the start time in 24-hour HH:MM format (e.g., 09:00 or 13:30):"
    )
    return ADD_START


async def add_lecture_start_time(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    """Validate start time and ask for end time."""
    start_text = update.message.text.strip()
    if not parse_time_24h(start_text):
        await update.message.reply_text(
            "Invalid time format. Please enter start time as HH:MM (e.g., 09:00):"
        )
        return ADD_START

    context.user_data["start_time"] = start_text
    await update.message.reply_text(
        "Enter the end time in 24-hour HH:MM format (e.g., 10:00 or 14:30):"
    )
    return ADD_END


async def add_lecture_end_time(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    """Validate end time, save the lecture, and end the conversation."""
    end_text = update.message.text.strip()
    user_id = update.effective_user.id

    success, message, lec = add_lecture(
        user_id=user_id,
        day=context.user_data["day"],
        subject_name=context.user_data["subject_name"],
        subject_code=context.user_data["subject_code"],
        start_time=context.user_data["start_time"],
        end_time=end_text,
    )

    if not success:
        await update.message.reply_text(
            f"{message}\n\nPlease enter a valid end time (HH:MM), or send /cancel:"
        )
        return ADD_END

    await update.message.reply_text(
        f"Saved! #{lec['id']}\n"
        f"{lec['day']} | {format_time_12h(lec['start_time'])} - "
        f"{format_time_12h(lec['end_time'])}\n"
        f"{lec['subject_name']} ({lec['subject_code']})"
    )
    context.user_data.clear()
    return ConversationHandler.END


# ==================== /editlecture ====================


async def edit_lecture_start(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    """Show existing lectures as inline buttons to pick one to edit."""
    user_id = update.effective_user.id
    lectures = get_user_timetable(user_id)

    if not lectures:
        await update.message.reply_text(
            "No lectures to edit yet. Use /addlecture first."
        )
        return ConversationHandler.END

    context.user_data.clear()
    buttons = [
        [
            InlineKeyboardButton(
                f"#{lec['id']} {lec['day'][:3]} "
                f"{format_time_12h(lec['start_time'])} - {lec['subject_name']}",
                callback_data=f"edit_pick_{lec['id']}",
            )
        ]
        for lec in lectures
    ]
    buttons.append(
        [InlineKeyboardButton("Cancel", callback_data="edit_cancel")]
    )

    await update.message.reply_text(
        "Select the lecture you want to edit:",
        reply_markup=InlineKeyboardMarkup(buttons),
    )
    return EDIT_SELECT


async def edit_lecture_pick(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    """Load the chosen lecture and ask for the updated weekday."""
    query = update.callback_query
    await query.answer()

    if query.data == "edit_cancel":
        await query.edit_message_text("Edit cancelled.")
        return ConversationHandler.END

    lecture_id = int(query.data.replace("edit_pick_", ""))
    lec = get_lecture_by_id(update.effective_user.id, lecture_id)

    if not lec:
        await query.edit_message_text("That lecture no longer exists.")
        return ConversationHandler.END

    context.user_data["edit_id"] = lecture_id
    context.user_data["current"] = lec.copy()

    await query.edit_message_text(
        f"Editing #{lec['id']}: {lec['subject_name']} ({lec['day']})\n\n"
        "Select the new weekday:",
        reply_markup=_build_weekday_keyboard("edit_day_", keep_current=lec["day"]),
    )
    return EDIT_DAY


async def edit_lecture_day(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    """Save updated weekday and ask for subject name."""
    query = update.callback_query
    await query.answer()

    choice = query.data.replace("edit_day_", "")
    current = context.user_data["current"]
    context.user_data["day"] = current["day"] if choice == "KEEP" else choice

    await query.edit_message_text(
        f"Weekday: {context.user_data['day']}\n\n"
        f"Current subject: {current['subject_name']}\n"
        "Enter the new subject name, or type 'skip' to keep it:"
    )
    return EDIT_SUBJECT


async def edit_lecture_subject(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    """Save updated subject name and ask for subject code."""
    text = update.message.text.strip()
    current = context.user_data["current"]
    context.user_data["subject_name"] = (
        current["subject_name"] if text.lower() == "skip" else text
    )

    await update.message.reply_text(
        f"Current subject code: {current['subject_code']}\n"
        "Enter the new subject code, or type 'skip' to keep it:"
    )
    return EDIT_CODE


async def edit_lecture_code(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    """Save updated subject code and ask for start time."""
    text = update.message.text.strip()
    current = context.user_data["current"]
    context.user_data["subject_code"] = (
        current["subject_code"] if text.lower() == "skip" else text
    )

    await update.message.reply_text(
        f"Current start time: {current['start_time']}\n"
        "Enter the new start time (HH:MM), or type 'skip' to keep it:"
    )
    return EDIT_START


async def edit_lecture_start_time(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    """Validate updated start time and ask for end time."""
    text = update.message.text.strip()
    current = context.user_data["current"]

    if text.lower() == "skip":
        context.user_data["start_time"] = current["start_time"]
    else:
        if not parse_time_24h(text):
            await update.message.reply_text(
                "Invalid format. Enter start time as HH:MM, or type 'skip':"
            )
            return EDIT_START
        context.user_data["start_time"] = text

    await update.message.reply_text(
        f"Current end time: {current['end_time']}\n"
        "Enter the new end time (HH:MM), or type 'skip' to keep it:"
    )
    return EDIT_END


async def edit_lecture_end_time(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    """Validate and save all edits to the lecture."""
    text = update.message.text.strip()
    current = context.user_data["current"]
    end_time = current["end_time"] if text.lower() == "skip" else text

    success, message, lec = update_lecture(
        user_id=update.effective_user.id,
        lecture_id=context.user_data["edit_id"],
        day=context.user_data["day"],
        subject_name=context.user_data["subject_name"],
        subject_code=context.user_data["subject_code"],
        start_time=context.user_data["start_time"],
        end_time=end_time,
    )

    if not success:
        await update.message.reply_text(
            f"{message}\n\nEnter a valid end time (HH:MM), type 'skip', or send /cancel:"
        )
        return EDIT_END

    await update.message.reply_text(
        f"Updated! #{lec['id']}\n"
        f"{lec['day']} | {format_time_12h(lec['start_time'])} - "
        f"{format_time_12h(lec['end_time'])}\n"
        f"{lec['subject_name']} ({lec['subject_code']})"
    )
    context.user_data.clear()
    return ConversationHandler.END


# ==================== /deletelecture ====================


async def delete_lecture_command(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Show inline buttons to delete a lecture."""
    lectures = get_user_timetable(update.effective_user.id)

    if not lectures:
        await update.message.reply_text("Your timetable is already empty.")
        return

    buttons = [
        [
            InlineKeyboardButton(
                f"Delete #{lec['id']}: {lec['day'][:3]} "
                f"{format_time_12h(lec['start_time'])} - {lec['subject_name']}",
                callback_data=f"del_lec_{lec['id']}",
            )
        ]
        for lec in lectures
    ]
    buttons.append([InlineKeyboardButton("Cancel", callback_data="del_cancel")])

    await update.message.reply_text(
        "Select a lecture to delete:",
        reply_markup=InlineKeyboardMarkup(buttons),
    )


async def delete_lecture_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Handle button clicks from /deletelecture."""
    query = update.callback_query
    await query.answer()

    if query.data == "del_cancel":
        await query.edit_message_text("Deletion cancelled.")
        return

    lecture_id = int(query.data.replace("del_lec_", ""))
    deleted = delete_lecture(update.effective_user.id, lecture_id)

    if deleted:
        await query.edit_message_text(f"Lecture #{lecture_id} has been deleted.")
    else:
        await query.edit_message_text("Lecture not found or already deleted.")


# ==================== /cancel & Conversation Builders ====================


async def cancel_conversation(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    """Exit any active timetable conversation cleanly."""
    context.user_data.clear()
    await update.message.reply_text("Action cancelled.")
    return ConversationHandler.END


def get_add_lecture_handler() -> ConversationHandler:
    return ConversationHandler(
        entry_points=[CommandHandler("addlecture", add_lecture_start)],
        states={
            ADD_DAY: [CallbackQueryHandler(add_lecture_day, pattern=r"^add_day_")],
            ADD_SUBJECT: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, add_lecture_subject)
            ],
            ADD_CODE: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, add_lecture_code)
            ],
            ADD_START: [
                MessageHandler(
                    filters.TEXT & ~filters.COMMAND, add_lecture_start_time
                )
            ],
            ADD_END: [
                MessageHandler(
                    filters.TEXT & ~filters.COMMAND, add_lecture_end_time
                )
            ],
        },
        fallbacks=[CommandHandler("cancel", cancel_conversation)],
    )


def get_edit_lecture_handler() -> ConversationHandler:
    return ConversationHandler(
        entry_points=[CommandHandler("editlecture", edit_lecture_start)],
        states={
            EDIT_SELECT: [
                CallbackQueryHandler(
                    edit_lecture_pick, pattern=r"^(edit_pick_\d+|edit_cancel)$"
                )
            ],
            EDIT_DAY: [
                CallbackQueryHandler(edit_lecture_day, pattern=r"^edit_day_")
            ],
            EDIT_SUBJECT: [
                MessageHandler(
                    filters.TEXT & ~filters.COMMAND, edit_lecture_subject
                )
            ],
            EDIT_CODE: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, edit_lecture_code)
            ],
            EDIT_START: [
                MessageHandler(
                    filters.TEXT & ~filters.COMMAND, edit_lecture_start_time
                )
            ],
            EDIT_END: [
                MessageHandler(
                    filters.TEXT & ~filters.COMMAND, edit_lecture_end_time
                )
            ],
        },
        fallbacks=[CommandHandler("cancel", cancel_conversation)],
    )