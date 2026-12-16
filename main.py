import logging
import os
from datetime import datetime, time as dt_time
from dotenv import load_dotenv
from telegram import BotCommand
from telegram.ext import (
    Application,
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    MessageHandler,
    filters,
)

from bot.handlers.analytics import (
    chart_command,
    export_csv_command,
    export_excel_command,
    monthly_command,
    report_command,
    set_target_command,
)
from bot.handlers.attendance import (
    attendance_button_callback,
    edit_attendance_callback,
    edit_attendance_command,
    history_command,
    holiday_command,
    mark_button_callback,
    mark_command,
    set_deadline_command,
    today_command,
)

from bot.handlers.basic import (
    help_command,
    start_command,
    status_command,
    unknown_command,
)
from bot.handlers.timetable import (
    delete_lecture_callback,
    delete_lecture_command,
    get_add_lecture_handler,
    get_edit_lecture_handler,
    view_timetable,
)
from bot.scheduler.attendance_scheduler import (
    check_and_send_attendance_prompts,
    send_daily_summaries,
)
from database.db import init_db

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)


async def post_init(application: Application) -> None:
    """Register the clickable '/' command menu in Telegram on startup."""
    commands = [
        BotCommand("start", "Start the bot and view your ID"),
        BotCommand("help", "Show available commands"),
        BotCommand("status", "Check bot status and local time"),
        BotCommand("timetable", "View your weekly timetable"),
        BotCommand("addlecture", "Add a new lecture"),
        BotCommand("editlecture", "Edit an existing lecture"),
        BotCommand("deletelecture", "Delete a lecture"),
        BotCommand("today", "View today's lectures and attendance"),
        BotCommand("mark", "Manually mark attendance for today or a date"),
        BotCommand("history", "View recent attendance history"),
        BotCommand("editattendance", "Edit or delete a past attendance record"),
        BotCommand("holiday", "Mark today or a date as holiday/cancelled"),
        BotCommand("report", "View attendance percentages and analytics"),
        BotCommand("monthly", "View monthly attendance summary"),
        BotCommand("setdeadline", "Set auto-absent deadline in minutes"),
        BotCommand("settarget", "Set required attendance percentage"),
        BotCommand("cancel", "Cancel current action"),
        BotCommand("chart", "View visual subject-wise attendance chart"),
        BotCommand("exportcsv", "Export attendance records as CSV"),
        BotCommand("exportexcel", "Export attendance report as Excel"),
    ]
    await application.bot.set_my_commands(commands)
    logger.info("Telegram command menu registered.")


def main() -> None:
    """Load environment variables, initialize DB, wire handlers, and start polling."""
    load_dotenv()
    bot_token = os.getenv("BOT_TOKEN")

    if not bot_token or bot_token == "your_telegram_bot_token_here":
        raise ValueError(
            "BOT_TOKEN is missing or still set to the placeholder in your .env file."
        )

    init_db()
    logger.info("SQLite database initialized.")

    app = ApplicationBuilder().token(bot_token).post_init(post_init).build()

    # Basic commands
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("status", status_command))

    # Timetable handlers
    app.add_handler(get_add_lecture_handler())
    app.add_handler(get_edit_lecture_handler())
    app.add_handler(CommandHandler("timetable", view_timetable))
    app.add_handler(CommandHandler("deletelecture", delete_lecture_command))
    app.add_handler(
        CallbackQueryHandler(
            delete_lecture_callback, pattern=r"^(del_lec_\d+|del_cancel)$"
        )
    )

    # Attendance, history, and holiday handlers
    app.add_handler(CommandHandler("today", today_command))
    app.add_handler(CommandHandler("history", history_command))
    app.add_handler(CommandHandler("editattendance", edit_attendance_command))
    app.add_handler(CommandHandler("holiday", holiday_command))
    app.add_handler(CommandHandler("setdeadline", set_deadline_command))
    app.add_handler(
        CallbackQueryHandler(
            attendance_button_callback,
            pattern=r"^att\|(Present|Absent)\|\d+\|\d{4}-\d{2}-\d{2}$",
        )
    )
    app.add_handler(
        CallbackQueryHandler(
            edit_attendance_callback,
            pattern=r"^(hist_pick_\d+|hist_set_\d+_(Present|Absent|Cancelled)|hist_del_\d+|hist_cancel)$",
        )
    )

    app.add_handler(CommandHandler("mark", mark_command))
    app.add_handler(
    CallbackQueryHandler(
        mark_button_callback,
        pattern=r"^(mark_pick\|\d+\|\d{4}-\d{2}-\d{2}|mark_set\|(Present|Absent|Cancelled)\|\d+\|\d{4}-\d{2}-\d{2}|mark_cancel)$",
    )
)

    # Analytics handlers
    app.add_handler(CommandHandler("report", report_command))
    app.add_handler(CommandHandler("monthly", monthly_command))
    app.add_handler(CommandHandler("settarget", set_target_command))
    app.add_handler(CommandHandler("chart", chart_command))
    app.add_handler(CommandHandler("exportcsv", export_csv_command))
    app.add_handler(CommandHandler("exportexcel", export_excel_command))

    # Background scheduler jobs (using local system timezone)
    local_tz = datetime.now().astimezone().tzinfo
    app.job_queue.run_repeating(
        check_and_send_attendance_prompts,
        interval=30,
        first=5,
    )
    app.job_queue.run_daily(
        send_daily_summaries,
        time=dt_time(hour=21, minute=0, tzinfo=local_tz),
    )
    logger.info("Automated attendance scheduler and daily summary job started.")

    # Fallback handler MUST remain last
    app.add_handler(MessageHandler(filters.COMMAND, unknown_command))

    logger.info("Bot is starting... Press Ctrl+C to stop.")
    app.run_polling()

# Suppresses routine HTTPX request logs that display Telegram API URLs.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

if __name__ == "__main__":
    main()