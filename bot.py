import asyncio
import hashlib
import os
import threading
import time
import requests
from flask import Flask

loop = asyncio.new_event_loop()
asyncio.set_event_loop(loop)

from pyrogram import Client, filters
from pyrogram.errors import FloodWait

API_ID = int(os.environ.get("API_ID", "0"))
API_HASH = os.environ.get("API_HASH", "")
BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
THUMB_URL = os.environ.get("THUMB_URL", "").strip()

if not API_ID or not API_HASH:
    raise ValueError("API_ID aur API_HASH environment variables set karein.")

if not BOT_TOKEN:
    raise ValueError("BOT_TOKEN environment variable set karein.")

MAX_BYTES = 2 * 1024 ** 3  # 2 GB limit for Telegram Bot API
CHUNK_SIZE = 2 * 1024 * 1024
DEFAULT_THUMB_FILE = "thumb.jpg"

app = Client(
    name="verified_video_bot",
    api_id=API_ID,
    api_hash=API_HASH,
    bot_token=BOT_TOKEN,
    in_memory=True,
)

web_app = Flask(__name__)


@web_app.route("/")
def home():
    return "Verified Video Bot (2GB | BOT_TOKEN) is running!"


def run_web():
    port = int(os.environ.get("PORT", 8080))
    web_app.run(host="0.0.0.0", port=port)


async def safe_edit(msg, text: str):
    try:
        if msg.text != text:
            await msg.edit_text(text)
    except FloodWait as e:
        await asyncio.sleep(min(e.value, 10))
    except Exception:
        pass


def make_bar(pct: float) -> str:
    filled = max(0, min(10, int(pct // 10)))
    return "■" * filled + "□" * (10 - filled)


def format_progress_text(title: str, current: int, total: int, start_ts:
