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


def format_progress_text(title: str, current: int, total: int, start_ts: float) -> str:
    pct = min(100.0, (current / total) * 100) if total > 0 else 0.0
    elapsed = max(time.time() - start_ts, 0.1)
    speed_kbps = (current / 1024) / elapsed
    remaining_bytes = max(total - current, 0)
    eta_sec = int(remaining_bytes / max(current / elapsed, 1))
    mins, secs = divmod(eta_sec, 60)

    cur_mb = current / (1024 ** 2)
    tot_mb = total / (1024 ** 2)
    bar = make_bar(pct)

    return (
        f"{title}\n\n"
        f"`[{bar}]` **{pct:.2f}%**\n"
        f"⇨ **{cur_mb:.1f} MB** of **{tot_mb:.1f} MB**\n"
        f"⇨ **Speed:** {speed_kbps:.1f} KB/s\n"
        f"⇨ **Time Left:** {mins}m, {secs}s"
    )


def prepare_thumbnail(thumb_path: str):
    if os.path.exists(DEFAULT_THUMB_FILE) and os.path.getsize(DEFAULT_THUMB_FILE) > 0:
        return DEFAULT_THUMB_FILE

    if not THUMB_URL:
        return None

    try:
        resp = requests.get(THUMB_URL, timeout=30, headers={"
                                                            
