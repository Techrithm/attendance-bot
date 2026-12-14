import logging
import os
from dotenv import load_dotenv
from telegram import BotCommand
from telegram.ext import (
    Application,
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    filters,
)

from bot.handlers.basic import (
    help_command,
    start_command,
    status_command,
    unknown_command,
)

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
    ]
    await application.bot.set_my_commands(commands)
    logger.info("Telegram command menu registered.")


def main() -> None:
    """Load environment variables, wire up handlers, and start polling."""
    load_dotenv()
    bot_token = os.getenv("BOT_TOKEN")

    if not bot_token or bot_token == "your_telegram_bot_token_here":
        raise ValueError(
            "BOT_TOKEN is missing or still set to the placeholder in your .env file."
        )

    app = ApplicationBuilder().token(bot_token).post_init(post_init).build()

    # Register specific command handlers first
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("status", status_command))

    # Register fallback handler LAST so it only catches unrecognized commands
    app.add_handler(MessageHandler(filters.COMMAND, unknown_command))

    logger.info("Bot is starting... Press Ctrl+C to stop.")
    app.run_polling()


if __name__ == "__main__":
    main()