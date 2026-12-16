import asyncio
import logging
import os
import re
import threading
import time
from urllib.parse import unquote, urlparse
import aiohttp
from flask import Flask

loop = asyncio.new_event_loop()
asyncio.set_event_loop(loop)

from pyrogram import Client, filters
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup

logging.getLogger("werkzeug").setLevel(logging.ERROR)

API_ID = int(os.environ.get("API_ID", "0"))
API_HASH = os.environ.get("API_HASH", "")
BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
PORT = int(os.environ.get("PORT", "10000"))

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
THUMB_PATH = os.path.join(BASE_DIR, "thumb.jpg")

web_app = Flask(__name__)
ACTIVE_TASKS = {}


@web_app.route("/")
def home():
    return "Bot is running", 200


def run_web():
    web_app.run(host="0.0.0.0", port=PORT, threaded=True)


app = Client(
    "url_video_bot",
    api_id=API_ID,
    api_hash=API_HASH,
    bot_token=BOT_TOKEN,
    workers=8,
)


def get_cancel_markup(task_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("❌ Cancel", callback_data=f"cancel:{task_id}")]]
    )


def get_filename_from_url_or_header(url: str, content_disposition: str = "") -> str:
    if content_disposition:
        match = re.search(r"filename\*?=(?:UTF-8'')?\"?([^\";]+)\"?", content_disposition)
        if match:
            clean_name = os.path.basename(unquote(match.group(1)))
            if clean_name:
                return clean_name
    parsed = urlparse(url)
    name = os.path.basename(unquote(parsed.path))
    return name if name else "video_file.mkv"


def format_size(size_bytes: int) -> str:
    if size_bytes >= 1024**3:
        return f"{size_bytes / (1024**3):.2f} GB"
    return f"{size_bytes / (1024**2):.1f} MB"


def make_bar(percent: float) -> str:
    filled = max(0, min(10, int(percent // 10)))
    return "■" * filled + "□" * (10 - filled)


class TaskCancelled(Exception):
    pass


async def download_single_stream(session, url, file_path, total_size, status_msg, filename, markup, is_cancelled):
    downloaded = 0
    dl_start = time.time()
    last_edit = 0.0

    async with session.get(url) as resp:
        if resp.status != 200:
            raise RuntimeError(f"File download nahi ho saki (HTTP {resp.status}).")

        with open(file_path, "wb", buffering=4 * 1024 * 1024) as f:
            async for chunk in resp.content.iter_chunked(4 * 1024 * 1024):
                
