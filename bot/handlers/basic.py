from datetime import datetime
from telegram import Update
from telegram.ext import ContextTypes
from database.db import upsert_user


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Welcome the user and display their Telegram ID."""
    user = update.effective_user
    chat_id = update.effective_chat.id

    upsert_user(
        user_id=user.id,
        chat_id=chat_id,
        first_name=user.first_name or "",
    )

    welcome_text = (
        f"Hello {user.first_name}! Welcome to Smart Attendance Tracker Bot.\n\n"
        "I will help you manage your college timetable, prompt you for attendance "
        "after each lecture, and track your attendance percentages.\n\n"
        f"Your Telegram User ID: {user.id}\n"
        f"Your Chat ID: {chat_id}\n\n"
        "Send /help to see available commands."
    )
    await update.message.reply_text(welcome_text)


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """List all currently available bot commands."""
    help_text = (
        "Available Commands:\n\n"
        "General:\n"
        "/start - Start the bot and view your Telegram ID\n"
        "/help - Show this list of commands\n"
        "/status - Check if the bot is running and verify its local clock\n\n"
        "Timetable Management:\n"
        "/timetable - View your weekly timetable\n"
        "/addlecture - Add a new lecture step by step\n"
        "/editlecture - Edit an existing lecture\n"
        "/deletelecture - Remove a lecture from your timetable\n"
        "/cancel - Cancel an ongoing add/edit action\n\n"
        "Attendance & History:\n"
        "/today - View today's lectures and attendance status\n"
        "/mark - Manually mark attendance for today or a date (e.g., /mark 2026-12-14)\n"
        "/history - View recent attendance records (e.g., /history 20)\n"
        "/editattendance - Update or delete a past attendance record\n"
        "/holiday - Mark today (or YYYY-MM-DD) as a holiday / cancelled\n"
        "/setdeadline - Set auto-absent deadline in minutes\n\n"
        "Analytics & Exports:\n"
        "/report - View overall and subject-wise attendance analytics\n"
        "/monthly - View monthly summary (e.g., /monthly or /monthly 2026-12)\n"
        "/chart - Generate a visual subject-wise attendance bar chart\n"
        "/exportcsv - Download your attendance log as a CSV file\n"
        "/exportexcel - Download a multi-sheet Excel attendance report\n"
        "/settarget - Set required attendance percentage (default 75%)"
    )
    await update.message.reply_text(help_text)


async def status_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Confirm the bot is active and show the current system date and time."""
    now = datetime.now()
    formatted_time = now.strftime("%A, %d %b %Y | %I:%M %p")

    status_text = (
        "Bot Status: Running\n"
        f"Current Local Time: {formatted_time}\n\n"
        "Make sure this time matches your actual local clock before we set up scheduled lectures."
    )
    await update.message.reply_text(status_text)


async def unknown_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle unrecognized slash commands gracefully."""
    await update.message.reply_text(
        "Sorry, I did not recognize that command. Send /help to see what I can do."
    )