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

# Har active task ke liye cancel flag store karne ke liye dictionary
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


@app.on_message(filters.command("start"))
async def start_cmd(client, message):
    user_name = message.from_user.first_name if message.from_user else "User"
    welcome_text = (
        f"👋 Namaste **{user_name}**!\n\n"
        "🎬 **Welcome to URL to Video Bot!**\n"
        "Mujhe koi bhi direct video link bhejein, main use download karke thumbnail ke saath Telegram par video file bhej dunga."
    )
    await message.reply_text(welcome_text)


@app.on_callback_query(filters.regex(r"^cancel:(.+)$"))
async def cancel_callback(client, callback_query):
    task_id = callback_query.matches[0].group(1)
    if task_id in ACTIVE_TASKS:
        ACTIVE_TASKS[task_id]["cancelled"] = True
        await callback_query.answer("Process cancel kiya ja raha hai...", show_alert=False)
    else:
        await callback_query.answer("Yeh process pehle hi khatam ya cancel ho chuka hai.", show_alert=True)


@app.on_message(filters.private & filters.text & ~filters.command("start"))
async def handle_link(client, message):
    url = message.text.strip()
    if not url.startswith(("http://", "https://")):
        await message.reply_text("Kirpya sahi http/https video link bhejein.")
        return

    task_id = f"{message.chat.id}_{message.id}"
    ACTIVE_TASKS[task_id] = {"cancelled": False}
    markup = get_cancel_markup(task_id)

    status_msg = await message.reply_text(
        "⬇️ Video download shuru ho raha hai...",
        reply_markup=markup,
    )
    file_path = None

    def is_cancelled() -> bool:
        return ACTIVE_TASKS.get(task_id, {}).get("cancelled", False)

    try:
        timeout = aiohttp.ClientTimeout(total=None, sock_connect=30, sock_read=180)
        connector = aiohttp.TCPConnector(limit=0, ttl_dns_cache=300)
        headers = {"User-Agent": "Mozilla/5.0"}

        async with aiohttp.ClientSession(timeout=timeout, connector=connector, headers=headers) as session:
            async with session.get(url) as resp:
                if resp.status != 200:
                    await status_msg.edit_text(f"❌ File download nahi ho saki (HTTP {resp.status}).")
                    return

                cd = resp.headers.get("Content-Disposition", "")
                filename = get_filename_from_url_or_header(url, cd)
                os.makedirs("downloads", exist_ok=True)
                file_path = os.path.join("downloads", filename)

                total_size = int(resp.headers.get("Content-Length", "0") or 0)
                downloaded = 0
                dl_start = time.time()
                last_edit = 0.0

                with open(file_path, "wb", buffering=4 * 1024 * 1024) as f:
                    async for chunk in resp.content.iter_chunked(4 * 1024 * 1024):
                        if is_cancelled():
                            raise TaskCancelled()
                        if not chunk:
                            continue
                        f.write(chunk)
                        downloaded += len(chunk)
                        now = time.time()
                        if now - last_edit >= 8:
                            last_edit = now
                            elapsed = max(now - dl_start, 0.1)
                            speed = format_size(int(downloaded / elapsed)) + "/s"
                            if total_size > 0:
                                pct = min((downloaded / total_size) * 100, 100.0)
                                text = (
                                    f"⬇️ **Downloading...**\n"
                                    f"📄 `{filename}`\n"
                                    f"[{make_bar(pct)}] **{pct:.1f}%**\n"
                                    f"📦 {format_size(downloaded)} / {format_size(total_size)} | ⚡ {speed}"
                                )
                            else:
                                text = (
                                    f"⬇️ **Downloading...**\n"
                                    f"📄 `{filename}`\n"
                                    f"📦 {format_size(downloaded)} downloaded | ⚡ {speed}"
                                )
                            try:
                                await status_msg.edit_text(text, reply_markup=markup)
                            except Exception:
                                pass

        if is_cancelled():
            raise TaskCancelled()

        await status_msg.edit_text(
            f"⬆️ **Telegram par upload shuru ho raha hai...**\n📄 `{filename}`",
            reply_markup=markup,
        )

        up_start = time.time()
        up_last_edit = 0.0

        async def upload_progress(current, total):
            nonlocal up_last_edit
            if is_cancelled():
                raise TaskCancelled()
            now = time.time()
            if now - up_last_edit >= 8 and total > 0:
                up_last_edit = now
                pct = min((current / total) * 100, 100.0)
                elapsed = max(now - up_start, 0.1)
                speed = format_size(int(current / elapsed)) + "/s"
                try:
                    await status_msg.edit_text(
                        f"⬆️ **Uploading Video...**\n"
                        f"📄 `{filename}`\n"
                        f"[{make_bar(pct)}] **{pct:.1f}%**\n"
                        f"✅ Upload hua: **{format_size(current)}** / **{format_size(total)}**\n"
                        f"⚡ Speed: {speed}",
                        reply_markup=markup,
                    )
                except TaskCancelled:
                    raise
                except Exception:
                    pass

        thumb = THUMB_PATH if os.path.exists(THUMB_PATH) else None
        caption = f"🎬 **{filename}**"

        is_video = filename.lower().endswith((".mp4", ".mkv", ".avi", ".mov", ".webm", ".flv", ".ts"))
        if is_video:
            await client.send_video(
                chat_id=message.chat.id,
                video=file_path,
                caption=caption,
                thumb=thumb,
                supports_streaming=True,
                progress=upload_progress,
            )
        else:
            await client.send_document(
                chat_id=message.chat.id,
                document=file_path,
                caption=caption,
                thumb=thumb,
                progress=upload_progress,
            )

        await status_msg.delete()

    except TaskCancelled:
        try:
            await status_msg.edit_text("🛑 **Process cancel kar diya gaya hai.**")
        except Exception:
            pass
    except Exception as e:
        try:
            await status_msg.edit_text(f"❌ Error aaya: `{e}`")
        except Exception:
            pass
    finally:
        ACTIVE_TASKS.pop(task_id, None)
        if file_path and os.path.exists(file_path):
            try:
                os.remove(file_path)
            except Exception:
                pass


if __name__ == "__main__":
    threading.Thread(target=run_web, daemon=True).start()
    app.run()
                    
