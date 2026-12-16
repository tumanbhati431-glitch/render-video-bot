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
                        pct = min((downloaded / total_size) * 100, 100.0)
                        text = (
                            f"⬇️ **Downloading (1x)...**\n"
                            f"📄 `{filename}`\n"
                            f"[{make_bar(pct)}] **{pct:.1f}%**\n"
                            f"📦 {format_size(downloaded)} / {format_size(total_size)} | ⚡ {speed}"
                        )
                    else:
                        text = (
                            f"⬇️ **Downloading (1x)...**\n"
                            f"📄 `{filename}`\n"
                            f"📦 {format_size(downloaded)} downloaded | ⚡ {speed}"
                        )
                    try:
                        await status_msg.edit_text(text, reply_markup=markup)
                    except Exception:
                        pass


async def download_parallel(session, url, file_path, total_size, status_msg, filename, markup, is_cancelled, parts=4):
    part_size = total_size // parts
    ranges = []
    for i in range(parts):
        start = i * part_size
        end = (total_size - 1) if i == parts - 1 else ((i + 1) * part_size - 1)
        ranges.append((i, start, end))

    part_files = [f"{file_path}.part{i}" for i in range(parts)]
    downloaded_parts = [0] * parts
    dl_start = time.time()
    last_edit = 0.0
    lock = asyncio.Lock()

    async def fetch_part(idx, start, end, p_path):
        headers = {"Range": f"bytes={start}-{end}"}
        async with session.get(url, headers=headers) as resp:
            if resp.status not in (200, 206):
                raise RuntimeError(f"Part {idx} download fail (HTTP {resp.status}).")
            with open(p_path, "wb", buffering=2 * 1024 * 1024) as pf:
                async for chunk in resp.content.iter_chunked(2 * 1024 * 1024):
                    if is_cancelled():
                        raise TaskCancelled()
                    if not chunk:
                        continue
                    pf.write(chunk)
                    downloaded_parts[idx] += len(chunk)

    async def progress_reporter():
        nonlocal last_edit
        while True:
            await asyncio.sleep(6)
            if is_cancelled():
                return
            async with lock:
                done = sum(downloaded_parts)
                now = time.time()
                if now - last_edit >= 5:
                    last_edit = now
                    elapsed = max(now - dl_start, 0.1)
                    speed = format_size(int(done / elapsed)) + "/s"
                    pct = min((done / total_size) * 100, 100.0)
                    text = (
                        f"⬇️ **Downloading ({parts}x Fast)...**\n"
                        f"📄 `{filename}`\n"
                        f"[{make_bar(pct)}] **{pct:.1f}%**\n"
                        f"📦 {format_size(done)} / {format_size(total_size)} | ⚡ {speed}"
                    )
                    try:
                        await status_msg.edit_text(text, reply_markup=markup)
                    except Exception:
                        pass

    reporter_task = asyncio.create_task(progress_reporter())
    try:
        await asyncio.gather(*(fetch_part(idx, s, e, p) for (idx, s, e), p in zip(ranges, part_files)))
        if is_cancelled():
            raise TaskCancelled()

        with open(file_path, "wb", buffering=4 * 1024 * 1024) as out_f:
            for p_path in part_files:
                if is_cancelled():
                    raise TaskCancelled()
                with open(p_path, "rb", buffering=4 * 1024 * 1024) as in_f:
                    while True:
                        buf = in_f.read(4 * 1024 * 1024)
                        if not buf:
                            break
                        out_f.write(buf)
    finally:
        reporter_task.cancel()
        try:
            await reporter_task
        except asyncio.CancelledError:
            pass
        for p_path in part_files:
            if os.path.exists(p_path):
                try:
                    os.remove(p_path)
                except Exception:
                    pass


@app.on_message(filters.private & filters.text & ~filters.command(["start", "delthumb"]))
async def handle_link(client, message):
    url = message.text.strip()
    if not url.startswith(("http://", "https://")):
        await message.reply_text("Kirpya sahi http/https video link bhejein.")
        return

    task_id = f"{message.chat.id}_{message.id}"
    ACTIVE_TASKS[task_id] = {"cancelled": False}
    markup = get_cancel_markup(task_id)

    status_msg = await message.reply_text(
        "⬇️ Link check karke download shuru ho raha hai...",
        reply_markup=markup,
    )
    file_path = None
    active_thumb = None

    def is_cancelled() -> bool:
        return ACTIVE_TASKS.get(task_id, {}).get("cancelled", False)

    try:
        timeout = aiohttp.ClientTimeout(total=None, sock_connect=30, sock_read=180)
        connector = aiohttp.TCPConnector(limit=0, ttl_dns_cache=300)
        headers = {"User-Agent": "Mozilla/5.0"}

        async with aiohttp.ClientSession(timeout=timeout, connector=connector, headers=headers) as session:
            cd = ""
            total_size = 0
            accept_ranges = False

            try:
                async with session.head(url, allow_redirects=True) as h_resp:
                    if h_resp.status == 200:
                        cd = h_resp.headers.get("Content-Disposition", "")
                        total_size = int(h_resp.headers.get("Content-Length", "0") or 0)
                        accept_ranges = "bytes" in h_resp.headers.get("Accept-Ranges", "").lower()
            except Exception:
                pass

            if total_size == 0:
                async with session.get(url, allow_redirects=True) as g_resp:
                    cd = cd or g_resp.headers.get("Content-Disposition", "")
                    total_size = int(g_resp.headers.get("Content-Length", "0") or 0)
                    accept_ranges = accept_ranges or ("bytes" in g_resp.headers.get("Accept-Ranges", "").lower())

            filename = get_filename_from_url_or_header(url, cd)
            os.makedirs("downloads", exist_ok=True)
            file_path = os.path.join("downloads", filename)

            if accept_ranges and total_size >= 10 * 1024 * 1024:
                await download_parallel(
                    session, url, file_path, total_size, status_msg, filename, markup, is_cancelled, parts=4
                )
            else:
                await download_single_stream(
                    session, url, file_path, total_size, status_msg, filename, markup, is_cancelled
                )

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
            if now - up_last_edit >= 6 and total > 0:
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

        active_thumb = prepare_thumbnail("downloads")
        caption = f"🎬 **{filename}**"

        is_video = filename.lower().endswith((".mp4", ".mkv", ".avi", ".mov", ".webm", ".flv", ".ts"))
        if is_video:
            await client.send_video(
                chat_id=message.chat.id,
                video=file_path,
                caption=caption,
                thumb=active_thumb,
                supports_streaming=True,
                progress=upload_progress,
            )
        else:
            await client.send_document(
                chat_id=message.chat.id,
                document=file_path,
                caption=caption,
                thumb=active_thumb,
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
        if active_thumb and active_thumb != THUMB_PATH and os.path.exists(active_thumb):
            try:
                os.remove(active_thumb)
            except Exception:
                pass
        if file_path:
            for p in [file_path] + [f"{file_path}.part{i}" for i in range(8)]:
                if os.path.exists(p):
                    try:
                        os.remove(p)
                    except Exception:
                        pass


if __name__ == "__main__":
    threading.Thread(target=run_web, daemon=True).start()
    app.run()
                       
