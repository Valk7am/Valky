from __future__ import annotations

import asyncio
import logging
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError

from utils.config import Settings
from utils.file_utils import ensure_directory, sanitize_filename


logger = logging.getLogger(__name__)


class InvalidURLError(ValueError):
    """Raised when URL validation fails."""


class UnsupportedMediaError(RuntimeError):
    """Raised when media cannot be downloaded due to restrictions."""


class YouTubeDownloadError(RuntimeError):
    def __init__(self, user_message: str) -> None:
        super().__init__(user_message)
        self.user_message = user_message


class DownloadTooLargeError(RuntimeError):
    def __init__(self, size_mb: float) -> None:
        super().__init__(f"Downloaded file too large: {size_mb:.1f} MB")
        self.size_mb = size_mb


@dataclass
class DownloadResult:
    title: str
    author: str | None
    file_path: Path
    size_bytes: int
    duration_seconds: float | None
    temp_dir: Path


@dataclass
class MediaProbe:
    title: str
    estimated_size_bytes: int | None
    duration_seconds: float | None


@dataclass
class SearchResult:
    title: str
    url: str
    duration_seconds: float | None


class YoutubeService:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        ensure_directory(settings.download_dir)

    async def download_video(self, url: str) -> DownloadResult:
        temp_dir = self._create_request_dir()
        try:
            return await asyncio.wait_for(
                asyncio.to_thread(self._download_video_sync, url, temp_dir),
                timeout=self._settings.yt_download_timeout_seconds,
            )
        except asyncio.TimeoutError as exc:
            raise YouTubeDownloadError("Download timed out. Please try a shorter video.") from exc

    async def download_audio(self, url: str) -> DownloadResult:
        temp_dir = self._create_request_dir()
        try:
            return await asyncio.wait_for(
                asyncio.to_thread(self._download_audio_sync, url, temp_dir),
                timeout=self._settings.yt_download_timeout_seconds,
            )
        except asyncio.TimeoutError as exc:
            raise YouTubeDownloadError("Download timed out. Please try a shorter video.") from exc

    async def probe_video(self, url: str) -> MediaProbe:
        try:
            return await asyncio.wait_for(
                asyncio.to_thread(self._probe_video_sync, url),
                timeout=60,
            )
        except asyncio.TimeoutError as exc:
            raise YouTubeDownloadError("Could not inspect video size in time.") from exc

    async def search_youtube(self, query: str, *, start_index: int = 0, limit: int = 3) -> list[SearchResult]:
        try:
            return await asyncio.wait_for(
                asyncio.to_thread(self._search_youtube_sync, query, start_index, limit),
                timeout=60,
            )
        except asyncio.TimeoutError as exc:
            raise YouTubeDownloadError("Search timed out. Please try again.") from exc

    async def cleanup(self, temp_dir: Path) -> None:
        await asyncio.to_thread(self._cleanup_sync, temp_dir)

    def _create_request_dir(self) -> Path:
        request_dir = self._settings.download_dir / str(uuid.uuid4())
        ensure_directory(request_dir)
        return request_dir

    def _download_video_sync(self, url: str, temp_dir: Path) -> DownloadResult:
        output_template = str(temp_dir / "%(title).200B.%(ext)s")
        ydl_opts: dict[str, Any] = {
            "format": "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best",
            "merge_output_format": "mp4",
            "outtmpl": output_template,
            "noplaylist": True,
            "quiet": True,
            "no_warnings": True,
            "restrictfilenames": True,
            "geo_bypass": True,
            "cachedir": False,
        }
        return self._run_download(url=url, temp_dir=temp_dir, ydl_opts=ydl_opts, expected_ext=".mp4")

    def _download_audio_sync(self, url: str, temp_dir: Path) -> DownloadResult:
        output_template = str(temp_dir / "%(title).200B.%(ext)s")
        ydl_opts: dict[str, Any] = {
            "format": "bestaudio/best",
            "outtmpl": output_template,
            "noplaylist": True,
            "quiet": True,
            "no_warnings": True,
            "restrictfilenames": True,
            "geo_bypass": True,
            "cachedir": False,
            "postprocessors": [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": "192",
                },
                {
                    "key": "FFmpegMetadata",
                },
            ],
        }
        return self._run_download(url=url, temp_dir=temp_dir, ydl_opts=ydl_opts, expected_ext=".mp3")

    def _probe_video_sync(self, url: str) -> MediaProbe:
        ydl_opts: dict[str, Any] = {
            "format": "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best",
            "noplaylist": True,
            "quiet": True,
            "no_warnings": True,
            "restrictfilenames": True,
            "geo_bypass": True,
            "cachedir": False,
        }
        try:
            with YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=False)
        except DownloadError as exc:
            lowered = str(exc).lower()
            if "private" in lowered or "unavailable" in lowered or "members-only" in lowered:
                raise UnsupportedMediaError(str(exc)) from exc
            raise YouTubeDownloadError("Unable to inspect this video. Please verify the link.") from exc
        except Exception as exc:  # noqa: BLE001
            raise YouTubeDownloadError("Unexpected inspection error.") from exc

        title = self._normalize_display_title(str(info.get("title") or "video"))
        return MediaProbe(
            title=title,
            estimated_size_bytes=self._extract_estimated_size_bytes(info),
            duration_seconds=info.get("duration"),
        )

    def _search_youtube_sync(self, query: str, start_index: int, limit: int) -> list[SearchResult]:
        if start_index < 0:
            start_index = 0
        if limit <= 0:
            limit = 3

        fetch_count = start_index + limit
        ydl_opts: dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
            "extract_flat": "discard_in_playlist",
            "cachedir": False,
        }
        try:
            with YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(f"ytsearch{fetch_count}:{query}", download=False)
        except DownloadError as exc:
            raise YouTubeDownloadError("Search failed. Please try another title.") from exc
        except Exception as exc:  # noqa: BLE001
            raise YouTubeDownloadError("Unexpected search error.") from exc

        entries = info.get("entries") if isinstance(info, dict) else None
        if not isinstance(entries, list):
            return []

        sliced = entries[start_index : start_index + limit]
        results: list[SearchResult] = []
        for item in sliced:
            if not isinstance(item, dict):
                continue
            url = item.get("webpage_url") or item.get("url")
            if not isinstance(url, str) or not url:
                continue
            title = self._normalize_display_title(str(item.get("title") or "untitled"))
            duration_value = item.get("duration")
            duration = float(duration_value) if isinstance(duration_value, (int, float)) else None
            results.append(SearchResult(title=title, url=url, duration_seconds=duration))

        return results

    @staticmethod
    def _extract_estimated_size_bytes(info: dict[str, Any]) -> int | None:
        direct = info.get("filesize") or info.get("filesize_approx")
        if isinstance(direct, (int, float)) and direct > 0:
            return int(direct)

        requested_formats = info.get("requested_formats")
        if isinstance(requested_formats, list) and requested_formats:
            total = 0
            seen = False
            for item in requested_formats:
                if not isinstance(item, dict):
                    continue
                part_size = item.get("filesize") or item.get("filesize_approx")
                if isinstance(part_size, (int, float)) and part_size > 0:
                    total += int(part_size)
                    seen = True
            if seen:
                return total

        return None

    def _run_download(
        self,
        *,
        url: str,
        temp_dir: Path,
        ydl_opts: dict[str, Any],
        expected_ext: str,
    ) -> DownloadResult:
        logger.info("download_started", extra={"event": "download_started", "url": url})
        info: dict[str, Any]
        try:
            with YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=True)
        except DownloadError as exc:
            message = str(exc)
            lowered = message.lower()
            if "private" in lowered or "unavailable" in lowered or "members-only" in lowered:
                raise UnsupportedMediaError(message) from exc
            raise YouTubeDownloadError("Unable to download this video. Please verify the link.") from exc
        except Exception as exc:  # noqa: BLE001
            raise YouTubeDownloadError("Unexpected downloader error.") from exc

        file_path = self._find_downloaded_file(temp_dir=temp_dir, expected_ext=expected_ext)
        safe_file_path = self._sanitize_downloaded_file(file_path)
        size_bytes = safe_file_path.stat().st_size
        size_mb = size_bytes / (1024 * 1024)
        if size_mb > self._settings.effective_max_upload_mb:
            raise DownloadTooLargeError(size_mb=size_mb)

        title = self._normalize_display_title(str(info.get("title") or safe_file_path.stem))
        author = self._normalize_display_title(self._extract_author(info)) if self._extract_author(info) else None
        logger.info(
            "download_finished",
            extra={
                "event": "download_finished",
                "title": title,
                "author": author,
                "size_bytes": size_bytes,
            },
        )
        return DownloadResult(
            title=title,
            author=author,
            file_path=safe_file_path,
            size_bytes=size_bytes,
            duration_seconds=info.get("duration"),
            temp_dir=temp_dir,
        )

    @staticmethod
    def _extract_author(info: dict[str, Any]) -> str | None:
        candidates = [
            info.get("uploader"),
            info.get("channel"),
            info.get("artist"),
            info.get("creator"),
        ]
        for item in candidates:
            if isinstance(item, str) and item.strip():
                return item.strip()
        return None

    @staticmethod
    def _normalize_display_title(raw_title: str, max_length: int = 180) -> str:
        # Keep Unicode (including Arabic) for captions and search results.
        normalized = " ".join(raw_title.replace("\n", " ").replace("\r", " ").split())
        if not normalized:
            return "media"
        if len(normalized) > max_length:
            return normalized[:max_length].rstrip()
        return normalized

    def _sanitize_downloaded_file(self, file_path: Path) -> Path:
        safe_name = sanitize_filename(file_path.stem, max_length=120)
        safe_path = file_path.with_name(f"{safe_name}{file_path.suffix}")
        if safe_path == file_path:
            return file_path
        file_path.rename(safe_path)
        return safe_path

    @staticmethod
    def _find_downloaded_file(*, temp_dir: Path, expected_ext: str) -> Path:
        candidates = sorted(temp_dir.glob(f"*{expected_ext}"))
        if not candidates:
            raise YouTubeDownloadError(
                f"Download completed but no output file was found ({expected_ext})."
            )
        return candidates[0]

    @staticmethod
    def _cleanup_sync(temp_dir: Path) -> None:
        if temp_dir.exists():
            shutil.rmtree(temp_dir, ignore_errors=True)
