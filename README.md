# Telegram Media Downloader Bot

<img width="1983" height="793" alt="fd707dd6-ff66-40a1-a55c-60a15db30f6a" src="https://github.com/user-attachments/assets/5805a3ed-e341-4c64-8b00-3c86d0aed763" />



Production-ready async Telegram bot that downloads media and sends it back directly in Telegram.

## Features

- `/start` welcome and usage examples
- `/help` command list
- Send supported link directly to download video as MP4
- After selecting media, choose MP3 or MP4 from buttons
- Supported platforms: YouTube, SoundCloud, X/Twitter, Instagram, Facebook, TikTok
- Private bot mode with allow list and hidden registration phrase
- Type a title to get top 3 YouTube suggestions with choose/fetch another/cancel
- URL validation, user-friendly errors, and rate limiting
- Structured JSON logging to console and `logs/bot.log`
- Temporary file isolation and automatic cleanup
- Dockerfile and Render deploy config included

## Tech Stack

- Python 3.11+
- `python-telegram-bot` (async handlers)
- `yt-dlp` (download/extract)
- `ffmpeg` (media merge/conversion)
- `.env` via `python-dotenv`

## Project Structure

```text
project/
├── bot.py
├── handlers/
│   ├── __init__.py
│   └── commands.py
├── services/
│   ├── __init__.py
│   └── youtube_service.py
├── utils/
│   ├── __init__.py
│   ├── config.py
│   ├── file_utils.py
│   ├── logger.py
│   ├── rate_limiter.py
│   └── validators.py
├── downloads/
│   └── .gitkeep
├── logs/
│   └── .gitkeep
├── requirements.txt
├── .env.example
├── Dockerfile
├── render.yaml
└── README.md
```

## 1. Create Telegram Bot (BotFather)

1. Open Telegram and chat with `@BotFather`.
2. Run `/newbot` and follow the prompts.
3. Copy the token.

## 2. Install ffmpeg

### macOS

```bash
brew install ffmpeg
```

### Ubuntu/Debian

```bash
sudo apt update
sudo apt install -y ffmpeg
```

### Windows

Install ffmpeg and ensure it is available in `PATH`.

## 3. Local Setup

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Set values in `.env`:

```env
BOT_TOKEN=1234567890:YOUR_TELEGRAM_BOT_TOKEN
PRIVATE_BOT_ENABLED=true
ALLOWLIST_FILE=data/allowlist.json
DOWNLOAD_DIR=downloads
LOG_DIR=logs
MAX_FILE_SIZE_MB=49
TELEGRAM_UPLOAD_LIMIT_MB=49
RATE_LIMIT_PER_MINUTE=5
YT_DOWNLOAD_TIMEOUT_SECONDS=600
```

## 4. Run Bot

```bash
python bot.py
```

## Commands

- `/start` - intro and examples
- `/help` - command list
- `https://www.youtube.com/watch?v=VIDEO_ID` - returns MP4
- Send a link and choose MP3 or MP4 from inline buttons
- Works for links from YouTube, SoundCloud, X/Twitter, Instagram, Facebook, and TikTok
- `mango juice` - shows 3 YouTube suggestions with interactive buttons

## Private Access

- By default, the bot runs in private mode (`PRIVATE_BOT_ENABLED=true`).
- Users not in allow list get: `this is a private bot.`
- Hidden phrase `rg me` adds the sender to the allow list.
- Allow list is stored in `data/allowlist.json`.

## Error Handling

The bot handles:

- invalid URLs
- private/unavailable videos
- downloader errors
- timeout failures
- over-size files for Telegram uploads
- Telegram network/upload errors

## Security Notes

- Token is loaded from environment only.
- URL domain is validated against supported hosts.
- No shell execution from user input.
- In-memory per-user rate limiting is enabled.

## Logging

- JSON logs in stdout and `logs/bot.log`
- Includes events for command usage, download start/finish, upload status, and errors

## Deploy with Docker

```bash
docker build -t telegram-ytdlp-bot .
docker run --rm --env-file .env telegram-ytdlp-bot
```

## Deploy on Render

1. Push this repository to GitHub.
2. Create a new Render service using this repository.
3. Render will detect `render.yaml`.
4. Set `BOT_TOKEN` in Render dashboard.

## Railway (Quick Guide)

1. Create new project from GitHub repo.
2. Add environment variables from `.env.example`.
3. Use Docker deployment (Railway detects `Dockerfile`).

## Troubleshooting

- `BOT_TOKEN is not set`: ensure `.env` exists and includes token.
- ffmpeg errors: verify `ffmpeg -version` works in your runtime.
- upload failures: reduce file size limit or use shorter videos.
