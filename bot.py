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

try:
    from PIL import Image
except ImportError:
    Image = None

logging.basicConfig(level=logging.INFO)
logging.getLogger("werkzeug").setLevel(logging.ERROR)

API_ID_RAW = os.environ.get("API_ID", "").strip()
API_HASH = os.environ.get("API_HASH", "").strip()
BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
PORT = int(os.environ.get("PORT", "10000"))

if not API_ID_RAW.isdigit() or not API_HASH or not BOT_TOKEN:
    raise RuntimeError("API_ID, API_HASH, ya BOT_TOKEN environment variables missing ya galat hain.")

API_ID = int(API_ID_RAW)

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


def prepare_thumbnail(out_dir: str) -> str | None:
    if not os.path.exists(THUMB_PATH):
        return None

    if Image is None:
        return THUMB_PATH

    os.makedirs(out_dir, exist_ok=True)
    temp_thumb = os.path.join(out_dir, f"thumb_{threading.get_ident()}_{int(time.time() * 1000)}.jpg")
    try:
        with Image.open(THUMB_PATH) as img:
            img = img.convert("RGB")
            img.thumbnail((320, 320))
            quality = 85
            img.save(temp_thumb, "JPEG", quality=quality, optimize=True)
            while os.path.getsize(temp_thumb) > 195 * 1024 and quality > 35:
                quality -= 10
                img.save(temp_thumb, "JPEG", quality=quality, optimize=True)
        return temp_thumb
    except Exception as e:
        logging.warning("Thumbnail process karne mein error: %s", e)
        return THUMB_PATH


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


@app.on_message(filters.command("start"))
async def start_cmd(client, message):
    user_name = message.from_user.first_name if message.from_user else "User"
    welcome_text = (
        f"👋 Namaste **{user_name}**!\n\n"
        "🎬 **Welcome to URL to Video Bot!**\n"
        "• Koi bhi **photo** bhejein — woh custom thumbnail set ho jayegi.\n"
        "• Koi bhi **direct video link** bhejein — main download karke thumbnail ke saath video bhej dunga.\n"
        "• `/delthumb` bhej kar custom thumbnail hata sakte hain."
    )
    await message.reply_text(welcome_text)


@app.on_message(filters.command("delthumb") & filters.private)
async def del_thumb_cmd(client, message):
    if os.path.exists(THUMB_PATH):
        try:
            os.remove(THUMB_PATH)
        except Exception:
            pass
    await message.reply_text("🗑️ Custom thumbnail hata di gayi hai.")


@app.on_message(filters.private & filters.photo)
async def set_thumb_photo(client, message):
    wait_msg = await message.reply_text("🖼️ Thumbnail set kiya ja raha hai...")
    raw_path = os.path.join(BASE_DIR, f"raw_thumb_{message.id}.jpg")
    try:
        await message.download(file_name=raw_path)
        if Image is not None:
            with Image.open(raw_path) as img:
                img = img.convert("RGB")
                img.save(THUMB_PATH, "JPEG", quality=90, optimize=True)
        else:
            with open(raw_path, "rb") as src, open(THUMB_PATH, "wb") as dst:
                dst.write(src.read())
        await wait_msg.edit_text("✅ **Custom thumbnail set ho gaya!** Ab jo bhi video bhejunga uspe yahi lagega.")
    except Exception as e:
        await wait_msg.edit_text(f"❌ Thumbnail set nahi ho saka: `{e}`")
    finally:
        if os.path.exists(raw_path):
            try:
                os.remove(raw_path)
            except Exception:
                pass


@app.on_callback_query(filters.regex(r"^cancel:(.+)$"))
async def cancel_callback(client, callback_query):
    task_id = callback_query.matches[0].group(1)
    if task_id in ACTIVE_TASKS:
        ACTIVE_TASKS[task_id]["cancelled"] = True
        await callback_query.answer("Process cancel kiya ja raha hai...", show_alert=False)
    else:
        await callback_query.answer("Yeh process pehle hi khatam ya cancel ho chuka hai.", show_alert=True)


async def download_single_stream(session, url, file_path, total_size, status_msg, filename, markup, is_cancelled):
    downloaded = 0
    dl_start = time.time()
    last_edit = 0.0

    async with session.get(url) as resp:
        if resp.status != 200:
            raise RuntimeError(f"File download nahi ho saki (HTTP {resp.status}).")

        with open(file_path, "wb", buffering=4 * 1024 * 1024) as f:
            async for chunk in resp.content.iter_chunked(4 * 1024 * 1024):
                if is_cancelled():
                    raise TaskCancelled()
                if not chunk:
                    continue
                f.write(chunk)
                downloaded += len(chunk)
                now = time.time()
                if now - last_edit >= 6:
                    last_edit = now
                    elapsed = max(now - dl_start, 0.1)
                    speed = format_size(int(downloaded / elapsed)) + "/s"
                    if total_size > 0:

                        
