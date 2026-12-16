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

API_ID = int(os.environ.get("API_ID", "0"))
API_HASH = os.environ.get("API_HASH", "")
BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
THUMB_URL = os.environ.get("THUMB_URL", "").strip()
MAX_BYTES = 2 * 1024 ** 3  # 2 GB limit (standard Telegram Bot API limit)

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
    return "Verified Video Bot is running!"


def run_web():
    port = int(os.environ.get("PORT", 8080))
    web_app.run(host="0.0.0.0", port=port)


async def safe_edit(msg, text: str):
    try:
        if msg.text != text:
            await msg.edit_text(text)
    except Exception:
        pass


def make_bar(pct: float) -> str:
    filled = int(pct // 10)
    filled = max(0, min(10, filled))
    return "■" * filled + "□" * (10 - filled)


def prepare_thumbnail(thumb_path: str):
    if os.path.exists("thumb.jpg"):
        return "thumb.jpg"

    if not THUMB_URL:
        return None

    try:
        resp = requests.get(THUMB_URL, timeout=30)
        resp.raise_for_status()
        if not resp.content:
            return None
        with open(thumb_path, "wb") as f:
            f.write(resp.content)
        return thumb_path
    except Exception:
        return None


def download_and_verify(url: str, output_path: str):
    downloaded = 0
    sha256 = hashlib.sha256()

    with requests.get(url, stream=True, timeout=60) as resp:
        resp.raise_for_status()
        content_type = (resp.headers.get("Content-Type") or "").lower()

        if "text/html" in content_type or "text/plain" in content_type:
            raise ValueError(f"Direct video file nahi mili (Content-Type: {content_type})")

        with open(output_path, "wb") as f:
            for chunk in resp.iter_content(chunk_size=1024 * 1024):
                if not chunk:
                    continue
                downloaded += len(chunk)
                if downloaded > MAX_BYTES:
                    raise ValueError("File size 2GB bot limit se zyada hai.")
                sha256.update(chunk)
                f.write(chunk)

    if downloaded == 0:
        raise ValueError("Downloaded file khali (0 bytes) hai.")

    return downloaded, sha256.hexdigest()


@app.on_message(filters.command("start") & filters.private)
async def start_cmd(client, message):
    await message.reply_text(
        "Mujhe direct video download link bhejein. "
        "Main file download karke uska size aur SHA-256 verify karunga, phir thumbnail ke saath Telegram par video bhejunga (2GB tak)."
    )


@app.on_message(filters.text & filters.private)
async def handle_link(client, message):
    url = message.text.strip()
    if not url.startswith(("http://", "https://")):
        return

    status = await message.reply_text("🔍 Link se file download aur verify ho rahi hai...")
    file_path = f"verified_{message.chat.id}_{message.id}.mp4"
    temp_thumb = f"thumb_{message.chat.id}_{message.id}.jpg"

    try:
        total_bytes, file_hash = download_and_verify(url, file_path)
        size_gb = total_bytes / (1
