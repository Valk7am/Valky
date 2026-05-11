from __future__ import annotations

import re
from pathlib import Path


_FILENAME_SANITIZE_PATTERN = re.compile(r"[^A-Za-z0-9._ -]+")


def ensure_directory(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def sanitize_filename(value: str, max_length: int = 120) -> str:
    cleaned = _FILENAME_SANITIZE_PATTERN.sub("_", value).strip(" ._")
    if not cleaned:
        cleaned = "media"
    if len(cleaned) > max_length:
        cleaned = cleaned[:max_length].rstrip(" ._")
    return cleaned or "media"
