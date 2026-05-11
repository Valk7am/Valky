from __future__ import annotations

import logging
from typing import Optional

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Message, Update
from telegram.constants import ChatAction
from telegram.error import BadRequest, NetworkError, TimedOut
from telegram.ext import ContextTypes

from services.youtube_service import (
    DownloadResult,
    DownloadTooLargeError,
    InvalidURLError,
    SearchResult,
    UnsupportedMediaError,
    YoutubeService,
    YouTubeDownloadError,
)
from utils.config import get_settings
from utils.rate_limiter import rate_limited
from utils.access_control import AllowlistStore
from utils.validators import is_soundcloud_url, is_supported_media_url


logger = logging.getLogger(__name__)
settings = get_settings()
youtube_service = YoutubeService(settings=settings)
allowlist_store = AllowlistStore(settings.allowlist_file)
AWAITING_LARGE_VIDEO_CONFIRMATION = 1
AWAITING_SEARCH_SELECTION = 2
AWAITING_FORMAT_SELECTION = 3
LARGE_VIDEO_CONFIRM_MB = 100
PRIVATE_BOT_MESSAGE = "this is a private bot."
SEARCH_CONTEXT_KEY = "search_context"
FORMAT_CONTEXT_KEY = "format_context"


def _usage_text() -> str:
    return (
        "Available commands:\n"
        "/start - Welcome and quick examples\n"
        "/help - Show all commands\n"
        "Send a media link to download MP4\n"
        "Or type a title to search YouTube and pick from top 3 results\n"
        "After selecting media, choose MP3 or MP4 from buttons\n"
        "Supported: YouTube, SoundCloud, X/Twitter, Instagram, Facebook, TikTok\n"
        "Example: https://youtube.com/watch?v=xxxxx"
    )


async def _safe_get_message(update: Update) -> Optional[Message]:
    return update.effective_message


async def _is_allowed_user(update: Update) -> bool:
    if not settings.private_bot_enabled:
        return True

    message = await _safe_get_message(update)
    user = update.effective_user
    if not user:
        return False

    if allowlist_store.is_allowed(user.id):
        return True

    if message:
        await message.reply_text(PRIVATE_BOT_MESSAGE)
    return False


@rate_limited
async def register_me_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = await _safe_get_message(update)
    user = update.effective_user
    if not message or not user:
        return

    created = allowlist_store.add_user(user.id)
    if created:
        await message.reply_text("Access granted.")
    else:
        await message.reply_text("You are already in the allow list.")


@rate_limited
async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _is_allowed_user(update):
        return

    message = await _safe_get_message(update)
    if not message:
        return
    await message.reply_text(
        "Welcome. Send a supported media URL directly to download MP4.\n\n"
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ\n"
        "Then choose MP3 or MP4 from the buttons.\n\n"
        "Also supported: SoundCloud, X/Twitter, Instagram, Facebook, TikTok\n\n"
        "Use /help for full command details."
    )


@rate_limited
async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _is_allowed_user(update):
        return

    message = await _safe_get_message(update)
    if not message:
        return
    await message.reply_text(_usage_text())


async def _extract_url(update: Update, context: ContextTypes.DEFAULT_TYPE) -> Optional[str]:
    message = await _safe_get_message(update)
    if not message:
        return None

    if not context.args:
        await message.reply_text(
            "Please provide a supported media link. Example: /yt https://youtube.com/watch?v=..."
        )
        return None

    url = ""
    for token in context.args:
        candidate = token.strip().strip("()[]{}<>\"'.,;!?")
        if is_supported_media_url(candidate):
            url = candidate
            break

    if not url:
        await message.reply_text(
            "That does not look like a supported URL. Supported: YouTube, SoundCloud, X/Twitter, "
            "Instagram, Facebook, TikTok"
        )
        return None
    return url


def _parse_search_request(text: str) -> str | None:
    tokens = text.split()
    if not tokens:
        return None

    query = " ".join(tokens).strip()
    if not query:
        return None
    return query


def _parse_text_media_request(text: str) -> str | None:
    tokens = text.split()
    if not tokens:
        return None

    for token in tokens:
        candidate = token.strip().strip("()[]{}<>\"'.,;!?")
        if is_supported_media_url(candidate):
            return candidate
    return None


def _format_duration(duration_seconds: float | None) -> str:
    if duration_seconds is None:
        return "--:--"
    total_seconds = int(duration_seconds)
    minutes = total_seconds // 60
    seconds = total_seconds % 60
    return f"{minutes:02d}:{seconds:02d}"


def _render_search_text(query: str, start_index: int, results: list[SearchResult]) -> str:
    lines = [f"Top matches for: {query}"]
    for i, result in enumerate(results, start=1):
        lines.append(f"{i}. {result.title} ({_format_duration(result.duration_seconds)})")
    lines.append("")
    lines.append("Choose one result, fetch another, or cancel.")
    return "\n".join(lines)


def _build_search_keyboard(results: list[SearchResult]) -> InlineKeyboardMarkup:
    first_row: list[InlineKeyboardButton] = []
    for idx, _result in enumerate(results):
        first_row.append(InlineKeyboardButton(str(idx + 1), callback_data=f"ytpick:{idx}"))

    rows: list[list[InlineKeyboardButton]] = []
    if first_row:
        rows.append(first_row)
    rows.append(
        [
            InlineKeyboardButton("Fetch another", callback_data="ytnext"),
            InlineKeyboardButton("Cancel", callback_data="ytcancel"),
        ]
    )
    return InlineKeyboardMarkup(rows)


def _build_format_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("MP3", callback_data="fmt:mp3"),
                InlineKeyboardButton("MP4", callback_data="fmt:mp4"),
            ],
            [InlineKeyboardButton("Cancel", callback_data="fmt:cancel")],
        ]
    )


def _get_search_context(context: ContextTypes.DEFAULT_TYPE) -> dict[str, object] | None:
    raw = context.user_data.get(SEARCH_CONTEXT_KEY)
    if isinstance(raw, dict):
        return raw
    return None


def _set_search_context(
    context: ContextTypes.DEFAULT_TYPE,
    *,
    query: str,
    start_index: int,
    results: list[SearchResult],
) -> None:
    context.user_data[SEARCH_CONTEXT_KEY] = {
        "query": query,
        "start_index": start_index,
        "results": [
            {
                "title": item.title,
                "url": item.url,
                "duration_seconds": item.duration_seconds,
            }
            for item in results
        ],
    }


def _clear_search_context(context: ContextTypes.DEFAULT_TYPE) -> None:
    context.user_data.pop(SEARCH_CONTEXT_KEY, None)


def _set_format_context(
    context: ContextTypes.DEFAULT_TYPE,
    *,
    url: str,
    title: str | None,
) -> None:
    context.user_data[FORMAT_CONTEXT_KEY] = {
        "url": url,
        "title": title,
    }


def _get_format_context(context: ContextTypes.DEFAULT_TYPE) -> dict[str, object] | None:
    raw = context.user_data.get(FORMAT_CONTEXT_KEY)
    if isinstance(raw, dict):
        return raw
    return None


def _clear_format_context(context: ContextTypes.DEFAULT_TYPE) -> None:
    context.user_data.pop(FORMAT_CONTEXT_KEY, None)


async def _prompt_format_selection(
    *,
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    url: str,
    title: str | None,
    edit_existing_message: bool,
) -> int:
    message = await _safe_get_message(update)
    if not message:
        return -1

    _set_format_context(context, url=url, title=title)
    keyboard = _build_format_keyboard()
    base_text = "Choose output format: MP3 or MP4."
    if title:
        base_text = f"Selected: {title}\n{base_text}"

    if edit_existing_message:
        await message.edit_text(base_text, reply_markup=keyboard)
    else:
        await message.reply_text(base_text, reply_markup=keyboard)
    return AWAITING_FORMAT_SELECTION


async def _show_search_results(
    *,
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    query: str,
    start_index: int,
    edit_existing_message: bool,
) -> int:
    message = await _safe_get_message(update)
    if not message:
        return -1

    results = await youtube_service.search_youtube(query=query, start_index=start_index, limit=3)
    if not results:
        if edit_existing_message:
            await message.edit_text("No results found. Try another title.")
        else:
            await message.reply_text("No results found. Try another title.")
        _clear_search_context(context)
        return -1

    _set_search_context(
        context,
        query=query,
        start_index=start_index,
        results=results,
    )

    text = _render_search_text(query, start_index, results)
    keyboard = _build_search_keyboard(results)

    if edit_existing_message:
        await message.edit_text(text, reply_markup=keyboard)
    else:
        await message.reply_text(text, reply_markup=keyboard)
    return AWAITING_SEARCH_SELECTION


def _format_caption(result: DownloadResult) -> str:
    size_mb = result.size_bytes / (1024 * 1024)
    duration_part = ""
    if result.duration_seconds:
        minutes = int(result.duration_seconds // 60)
        seconds = int(result.duration_seconds % 60)
        duration_part = f" | Duration: {minutes:02d}:{seconds:02d}"
    return f"{result.title}\nSize: {size_mb:.1f} MB{duration_part}"


async def _run_media_flow(
    *,
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    mode: str,
    provided_url: str | None = None,
) -> None:
    if not await _is_allowed_user(update):
        return

    message = await _safe_get_message(update)
    if not message:
        return

    url = provided_url or await _extract_url(update, context)
    if not url:
        return

    status_message = await message.reply_text("Please wait a sec, starting download...")
    result: Optional[DownloadResult] = None

    try:
        await context.bot.send_chat_action(chat_id=message.chat_id, action=ChatAction.TYPING)
        if mode == "video":
            result = await youtube_service.download_video(url=url)
        else:
            result = await youtube_service.download_audio(url=url)

        await status_message.edit_text("Upload in progress...")
        if mode == "video":
            await context.bot.send_chat_action(chat_id=message.chat_id, action=ChatAction.UPLOAD_VIDEO)
            with result.file_path.open("rb") as media_file:
                await message.reply_video(video=media_file, caption=_format_caption(result))
        else:
            await context.bot.send_chat_action(chat_id=message.chat_id, action=ChatAction.UPLOAD_DOCUMENT)
            with result.file_path.open("rb") as media_file:
                await message.reply_audio(
                    audio=media_file,
                    title=result.title,
                    performer=result.author,
                    caption=_format_caption(result),
                )

        await status_message.edit_text("Done.")
        logger.info(
            "media_flow_success",
            extra={
                "event": "media_flow_success",
                "mode": mode,
                "chat_id": message.chat_id,
                "user_id": message.from_user.id if message.from_user else None,
                "size_bytes": result.size_bytes,
            },
        )
    except InvalidURLError:
        await status_message.edit_text("Invalid URL. Please send a valid YouTube link.")
    except UnsupportedMediaError:
        await status_message.edit_text("This video is unavailable, private, or unsupported.")
    except DownloadTooLargeError as exc:
        await status_message.edit_text(
            f"The file is too large for Telegram upload ({exc.size_mb:.1f} MB)."
        )
    except YouTubeDownloadError as exc:
        await status_message.edit_text(f"Download failed: {exc.user_message}")
    except (TimedOut, NetworkError):
        await status_message.edit_text("Network issue while uploading. Please try again shortly.")
    except BadRequest:
        await status_message.edit_text("Telegram rejected the upload. The media might be too large or incompatible.")
    finally:
        if result is not None:
            await youtube_service.cleanup(result.temp_dir)


@rate_limited
async def yt_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await _run_media_flow(update=update, context=context, mode="video")


@rate_limited
async def mp3_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await _run_media_flow(update=update, context=context, mode="audio")


@rate_limited
async def media_link_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not await _is_allowed_user(update):
        return -1

    message = await _safe_get_message(update)
    if not message or not message.text:
        return -1

    parsed = _parse_text_media_request(message.text)
    if not parsed:
        query = _parse_search_request(message.text)
        if not query:
            return -1
        waiting_message = await message.reply_text("Please wait a sec, searching...")
        try:
            state = await _show_search_results(
                update=update,
                context=context,
                query=query,
                start_index=0,
                edit_existing_message=False,
            )
            try:
                await waiting_message.delete()
            except BadRequest:
                pass
            return state
        except YouTubeDownloadError as exc:
            try:
                await waiting_message.delete()
            except BadRequest:
                pass
            await message.reply_text(f"Search failed: {exc.user_message}")
            return -1

    url = parsed
    guessed_title = ""
    if is_soundcloud_url(url):
        guessed_title = "SoundCloud media"
    return await _prompt_format_selection(
        update=update,
        context=context,
        url=url,
        title=guessed_title or None,
        edit_existing_message=False,
    )


@rate_limited
async def search_selection_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not await _is_allowed_user(update):
        return -1

    callback = update.callback_query
    if not callback or not callback.message:
        return -1

    await callback.answer()

    search_context = _get_search_context(context)
    if not search_context:
        await callback.message.edit_text("Search session expired. Send a new title.")
        return -1

    data = callback.data or ""
    query = str(search_context.get("query", ""))
    start_index = int(search_context.get("start_index", 0))
    results = search_context.get("results", [])

    if data == "ytcancel":
        _clear_search_context(context)
        await callback.message.edit_text("Canceled.")
        return -1

    if data == "ytnext":
        try:
            return await _show_search_results(
                update=update,
                context=context,
                query=query,
                start_index=start_index + 3,
                edit_existing_message=True,
            )
        except YouTubeDownloadError as exc:
            await callback.message.edit_text(f"Search failed: {exc.user_message}")
            _clear_search_context(context)
            return -1

    if data.startswith("ytpick:"):
        index_part = data.split(":", maxsplit=1)[1]
        try:
            selected_index = int(index_part)
        except ValueError:
            await callback.message.edit_text("Invalid selection. Send a new title.")
            _clear_search_context(context)
            return -1

        if not isinstance(results, list) or selected_index < 0 or selected_index >= len(results):
            await callback.message.edit_text("Selection expired. Send a new title.")
            _clear_search_context(context)
            return -1

        item = results[selected_index]
        if not isinstance(item, dict) or not isinstance(item.get("url"), str):
            await callback.message.edit_text("Selection is invalid. Send a new title.")
            _clear_search_context(context)
            return -1

        selected_title = str(item.get("title") or "")
        selected_url = str(item["url"])
        _clear_search_context(context)
        return await _prompt_format_selection(
            update=update,
            context=context,
            url=selected_url,
            title=selected_title,
            edit_existing_message=True,
        )

    return AWAITING_SEARCH_SELECTION


@rate_limited
async def format_selection_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not await _is_allowed_user(update):
        return -1

    callback = update.callback_query
    if not callback or not callback.message:
        return -1

    await callback.answer()

    format_context = _get_format_context(context)
    if not format_context:
        await callback.message.edit_text("Selection expired. Send a link or title again.")
        return -1

    data = callback.data or ""
    if data == "fmt:cancel":
        _clear_format_context(context)
        await callback.message.edit_text("Canceled.")
        return -1

    selected_mode = "audio" if data == "fmt:mp3" else "video" if data == "fmt:mp4" else ""
    if not selected_mode:
        return AWAITING_FORMAT_SELECTION

    url_value = format_context.get("url")
    if not isinstance(url_value, str) or not url_value:
        _clear_format_context(context)
        await callback.message.edit_text("Selection is invalid. Send a link or title again.")
        return -1

    _clear_format_context(context)

    if selected_mode == "video":
        await callback.message.edit_text("Please wait a sec, checking video size...")
        try:
            probe = await youtube_service.probe_video(url_value)
        except YouTubeDownloadError as exc:
            await callback.message.edit_text(f"Could not inspect video: {exc.user_message}")
            return -1
        except UnsupportedMediaError:
            await callback.message.edit_text("This media is unavailable, private, or unsupported.")
            return -1

        if probe.estimated_size_bytes is not None:
            threshold_bytes = LARGE_VIDEO_CONFIRM_MB * 1024 * 1024
            if probe.estimated_size_bytes > threshold_bytes:
                size_mb = probe.estimated_size_bytes / (1024 * 1024)
                context.user_data["pending_download"] = {"url": url_value, "mode": selected_mode}
                await callback.message.edit_text(
                    f"This video is about {size_mb:.1f} MB (> {LARGE_VIDEO_CONFIRM_MB} MB). "
                    "Reply with yes to continue or no to cancel."
                )
                return AWAITING_LARGE_VIDEO_CONFIRMATION

    await callback.message.edit_text("Please wait a sec, starting selected download...")
    await _run_media_flow(
        update=update,
        context=context,
        mode=selected_mode,
        provided_url=url_value,
    )
    return -1


@rate_limited
async def confirm_large_download(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not await _is_allowed_user(update):
        return -1

    message = await _safe_get_message(update)
    if not message or not message.text:
        return AWAITING_LARGE_VIDEO_CONFIRMATION

    pending = context.user_data.get("pending_download")
    if not pending:
        await message.reply_text("No pending large download request.")
        return -1

    answer = message.text.strip().lower()
    if answer in {"yes", "y"}:
        await _run_media_flow(
            update=update,
            context=context,
            mode=str(pending["mode"]),
            provided_url=str(pending["url"]),
        )
        context.user_data.pop("pending_download", None)
        return -1

    if answer in {"no", "n"}:
        context.user_data.pop("pending_download", None)
        await message.reply_text("Canceled.")
        return -1

    await message.reply_text("Please reply with yes or no.")
    return AWAITING_LARGE_VIDEO_CONFIRMATION
