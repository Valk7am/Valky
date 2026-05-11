from __future__ import annotations

from urllib.parse import urlparse


_YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "youtu.be",
    "www.youtu.be",
}

_SOUNDCLOUD_HOSTS = {
    "soundcloud.com",
    "www.soundcloud.com",
    "m.soundcloud.com",
    "on.soundcloud.com",
}

_TWITTER_HOSTS = {
    "twitter.com",
    "www.twitter.com",
    "x.com",
    "www.x.com",
    "mobile.x.com",
    "mobile.twitter.com",
}

_INSTAGRAM_HOSTS = {
    "instagram.com",
    "www.instagram.com",
    "m.instagram.com",
    "instagr.am",
    "www.instagr.am",
}

_FACEBOOK_HOSTS = {
    "facebook.com",
    "www.facebook.com",
    "m.facebook.com",
    "fb.watch",
    "www.fb.watch",
}

_TIKTOK_HOSTS = {
    "tiktok.com",
    "www.tiktok.com",
    "m.tiktok.com",
    "vm.tiktok.com",
    "vt.tiktok.com",
}

_SUPPORTED_HOSTS = (
    _YOUTUBE_HOSTS
    | _SOUNDCLOUD_HOSTS
    | _TWITTER_HOSTS
    | _INSTAGRAM_HOSTS
    | _FACEBOOK_HOSTS
    | _TIKTOK_HOSTS
)


def is_supported_media_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    if parsed.scheme not in {"http", "https"}:
        return False
    if parsed.netloc.lower() not in _SUPPORTED_HOSTS:
        return False
    return bool(parsed.path)


def is_soundcloud_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    return parsed.netloc.lower() in _SOUNDCLOUD_HOSTS


def is_valid_youtube_url(url: str) -> bool:
    """Backward-compatible alias kept for existing imports."""
    return is_supported_media_url(url)
