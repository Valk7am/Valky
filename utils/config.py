from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv


load_dotenv()


@dataclass(frozen=True)
class Settings:
    bot_token: str
    private_bot_enabled: bool
    allowlist_file: Path
    download_dir: Path
    log_dir: Path
    max_file_size_mb: int
    telegram_upload_limit_mb: int
    effective_max_upload_mb: int
    rate_limit_per_minute: int
    yt_download_timeout_seconds: int


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("BOT_TOKEN is not set. Add it to your .env file.")

    private_bot_enabled = os.getenv("PRIVATE_BOT_ENABLED", "true").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    allowlist_file = Path(os.getenv("ALLOWLIST_FILE", "data/allowlist.json")).resolve()

    download_dir = Path(os.getenv("DOWNLOAD_DIR", "downloads")).resolve()
    log_dir = Path(os.getenv("LOG_DIR", "logs")).resolve()
    max_file_size_mb = int(os.getenv("MAX_FILE_SIZE_MB", "49"))
    telegram_upload_limit_mb = int(os.getenv("TELEGRAM_UPLOAD_LIMIT_MB", "49"))
    effective_max_upload_mb = min(max_file_size_mb, telegram_upload_limit_mb)
    rate_limit_per_minute = int(os.getenv("RATE_LIMIT_PER_MINUTE", "5"))
    yt_download_timeout_seconds = int(os.getenv("YT_DOWNLOAD_TIMEOUT_SECONDS", "600"))

    return Settings(
        bot_token=token,
        private_bot_enabled=private_bot_enabled,
        allowlist_file=allowlist_file,
        download_dir=download_dir,
        log_dir=log_dir,
        max_file_size_mb=max_file_size_mb,
        telegram_upload_limit_mb=telegram_upload_limit_mb,
        effective_max_upload_mb=effective_max_upload_mb,
        rate_limit_per_minute=rate_limit_per_minute,
        yt_download_timeout_seconds=yt_download_timeout_seconds,
    )
