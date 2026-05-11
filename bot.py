from __future__ import annotations

import asyncio
import logging
import warnings

from telegram import Update
from telegram.error import Conflict
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)
from telegram.warnings import PTBUserWarning

from handlers.commands import (
    AWAITING_LARGE_VIDEO_CONFIRMATION,
    AWAITING_FORMAT_SELECTION,
    AWAITING_SEARCH_SELECTION,
    confirm_large_download,
    format_selection_callback,
    help_command,
    media_link_handler,
    mp3_command,
    register_me_handler,
    search_selection_callback,
    start_command,
    yt_command,
)
from utils.config import Settings, get_settings
from utils.file_utils import ensure_directory
from utils.logger import configure_logging


logger = logging.getLogger(__name__)

warnings.filterwarnings(
    "ignore",
    category=PTBUserWarning,
    message=r"If 'per_message=False'.*",
)


async def on_startup(app: Application) -> None:
    logger.info("bot_startup", extra={"event": "bot_startup"})


async def on_shutdown(app: Application) -> None:
    logger.info("bot_shutdown", extra={"event": "bot_shutdown"})


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    err = context.error
    if isinstance(err, Conflict):
        logger.warning(
            "polling_conflict",
            extra={
                "event": "polling_conflict",
                "error": str(err),
                "chat_id": getattr(getattr(update, "effective_chat", None), "id", None),
                "user_id": getattr(getattr(update, "effective_user", None), "id", None),
            },
        )
        return

    logger.error(
        "unhandled_exception",
        exc_info=err,
        extra={
            "event": "unhandled_exception",
            "chat_id": getattr(getattr(update, "effective_chat", None), "id", None),
            "user_id": getattr(getattr(update, "effective_user", None), "id", None),
            "error": str(err) if err else None,
        },
    )
    if isinstance(update, Update) and update.effective_message:
        await update.effective_message.reply_text(
            "An unexpected error occurred. Please try again in a minute."
        )


def build_application(settings: Settings) -> Application:
    app = Application.builder().token(settings.bot_token).build()

    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("yt", yt_command))
    app.add_handler(CommandHandler("mp3", mp3_command))
    app.add_handler(MessageHandler(filters.Regex(r"(?i)^\s*rg\s+me\s*$"), register_me_handler))
    app.add_handler(
        ConversationHandler(
            entry_points=[MessageHandler(filters.TEXT & ~filters.COMMAND, media_link_handler)],
            states={
                AWAITING_LARGE_VIDEO_CONFIRMATION: [
                    MessageHandler(filters.TEXT & ~filters.COMMAND, confirm_large_download)
                ],
                AWAITING_SEARCH_SELECTION: [
                    CallbackQueryHandler(search_selection_callback, pattern=r"^(ytpick:\d+|ytnext|ytcancel)$")
                ],
                AWAITING_FORMAT_SELECTION: [
                    CallbackQueryHandler(format_selection_callback, pattern=r"^(fmt:mp3|fmt:mp4|fmt:cancel)$")
                ],
            },
            fallbacks=[],
            allow_reentry=True,
        )
    )
    app.add_error_handler(error_handler)
    app.post_init = on_startup
    app.post_shutdown = on_shutdown
    return app


def main() -> None:
    settings = get_settings()
    ensure_directory(settings.download_dir)
    ensure_directory(settings.log_dir)
    configure_logging(settings.log_dir)

    # Python 3.14 no longer creates a default loop automatically.
    asyncio.set_event_loop(asyncio.new_event_loop())

    application = build_application(settings)
    logger.info("bot_run_polling", extra={"event": "bot_run_polling"})
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
