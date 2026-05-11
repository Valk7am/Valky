from __future__ import annotations

import time
from collections import defaultdict, deque
from functools import wraps
from typing import Any, Awaitable, Callable, Deque, TypeVar

from telegram import Update
from telegram.ext import ContextTypes

from utils.config import get_settings


F = TypeVar("F", bound=Callable[..., Awaitable[Any]])
_WINDOW_SECONDS = 60
_REQUESTS_BY_USER: dict[int, Deque[float]] = defaultdict(deque)


def rate_limited(func: F) -> F:
    @wraps(func)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE, *args: Any, **kwargs: Any) -> Any:
        message = update.effective_message
        user = update.effective_user
        if not message or not user:
            return await func(update, context, *args, **kwargs)

        settings = get_settings()
        now = time.monotonic()
        user_events = _REQUESTS_BY_USER[user.id]

        while user_events and (now - user_events[0]) > _WINDOW_SECONDS:
            user_events.popleft()

        if len(user_events) >= settings.rate_limit_per_minute:
            await message.reply_text("Rate limit reached. Please wait a minute and try again.")
            return None

        user_events.append(now)
        return await func(update, context, *args, **kwargs)

    return wrapper  # type: ignore[return-value]
