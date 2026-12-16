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
STRING_SESSION = os.environ.get("STRING_SESSION", "").strip()
THUMB_URL = os.environ.get("THUMB_URL", "").strip()

MAX_BYTES = 3 * 1024 ** 3  # 3 GB limit (requires Telegram Premium user session)
CHUNK_SIZE = 2 * 1024 * 1024
DEFAULT_THUMB_FILE = "thumb.jpg"

app = Client(
    name="verified_video_bot",
    api_id=API_ID,
    api_hash=API_HASH,
    session_string=STRING_SESSION,
    in_memory=True,
)

web_app = Flask(__name__)


@web_app.route("/")
def home():
    return "Verified Video Bot (3GB + Thumbnail) is running!"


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
    # 1. Pehle saved/repo thumbnail check karein
    if os.path.exists(DEFAULT_THUMB_FILE) and os.path.getsize(DEFAULT_THUMB_FILE) > 0:
        return DEFAULT_THUMB_FILE

    # 2. Warna THUMB_URL se download karein
    if not THUMB_URL:
        return None

    try:
        resp = requests.get(THUMB_URL, timeout=30, headers={"User-Agent": "Mozilla/5.0"})
        resp.raise_for_status()
        if not resp.content:
            return None
        with open(thumb_path, "wb") as f:
            f.write(resp.content)
        return thumb_path if os.path.exists(thumb_path) and os.path.getsize(thumb_path) > 0 else None
    except Exception:
        return None


def download_and_verify(url: str, output_path: str, progress_cb=None):
    downloaded = 0
    sha256 = hashlib.sha256()

    headers = {"User-Agent": "Mozilla/5.0"}
    with requests.get(url, stream=True, timeout=60, headers=headers) as resp:
        resp.raise_for_status()
        content_type = (resp.headers.get("Content-Type") or "").lower()
        if "text/html" in content_type or "text/plain" in content_type:
            raise ValueError(f"Direct video file nahi mili (Content-Type: {content_type})")

        total_size = int(resp.headers.get("Content-Length") or 0)

        with open(output_path, "wb") as f:
            for chunk in resp.iter_content(chunk_size=CHUNK_SIZE):
                if not chunk:
                    continue
                downloaded += len(chunk)
                if downloaded > MAX_BYTES:
                    raise ValueError("File size 3GB limit se zyada hai.")
                sha256.update(chunk)
                f.write(chunk)
                if progress_cb and total_size > 0:
                    progress_cb(downloaded, total_size)

    if downloaded == 0:
        raise ValueError("Downloaded file khali (0 bytes) hai.")

    return downloaded, sha256.hexdigest()


@app.on_message(filters.command("start") & filters.private)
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

MAX_BYTES = 2 * 1024 ** 3  # 2 GB limit for Telegram Bot API
CHUNK_SIZE = 1024 * 1024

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
    return "Verified Video Bot (BOT_TOKEN) is running!"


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


def download_and_verify(url: str, output_path: str, progress_cb=None):
    downloaded = 0
    sha256 = hashlib.sha256()

    headers = {"User-Agent": "Mozilla/5.0"}
    with requests.get(url, stream=True, timeout=60, headers=headers) as resp:
        resp.raise_for_status()
        content_type = (resp.headers.get("Content-Type") or "").lower()
        if "text/html" in content_type or "text/plain" in content_type:
            raise ValueError(f"Direct video file nahi mili (Content-Type: {content_type})")

        total_size = int(resp.headers.get("Content-Length") or 0)

        with open(output_path, "wb") as f:
            for chunk in resp.iter_content(chunk_size=CHUNK_SIZE):
                if not chunk:
                    continue
                downloaded += len(chunk)
                if downloaded > MAX_BYTES:
                    raise ValueError("File size 2GB bot limit se zyada hai.")
                sha256.update(chunk)
                f.write(chunk)
                if progress_cb and total_size > 0:
                    progress_cb(downloaded, total_size)

    if downloaded == 0:
        raise ValueError("Downloaded file khali (0 bytes) hai.")

    return downloaded, sha256.hexdigest()


@app.on_message(filters.command("start") & filters.private)
async def start_cmd(client, message):
    await message.reply_text(
        "Mujhe direct video download link bhejein (2GB tak).\n"
        "Main file download karke SHA-256 verify karunga, aur thumbnail + live progress ke saath Telegram par video bhejunga."
    )


@app.on_message(filters.text & filters.private)
async def handle_link(client, message):
    url = message.text.strip()
    if not url.startswith(("http://", "https://")):
        return

    status = await message.reply_text("🔍 Link se file download aur verify ho rahi hai...")
    file_path = f"verified_{message.chat.id}_{message.id}.mp4"
    temp_thumb = f"thumb_{message.chat.id}_{message.id}.jpg"
    main_loop = asyncio.get_running_loop()

    dl_start = time.time()
    dl_last_edit = 0.0
    dl_last_pct = -1.0

    def dl_progress_sync(current, total):
        nonlocal dl_last_edit, dl_last_pct
        now = time.time()
        pct = (current / total) * 100
        if (now - dl_last_edit < 6 and pct - dl_last_pct < 8) and pct < 100:
            return
        dl_last_edit = now
        dl_last_pct = pct
        text = format_progress_text("⬇️ **Downloading & Verifying...**", current, total, dl_start)
        asyncio.run_coroutine_threadsafe(safe_edit(status, text), main_loop)

    try:
        total_bytes, file_hash = await asyncio.to_thread(
            download_and_verify, url, file_path, dl_progress_sync
        )
        size_gb = total_bytes / (1024 ** 3)
        thumb_to_use = await asyncio.to_thread(prepare_thumbnail, temp_thumb)

        await safe_edit(
            status,
            f"✅ File verify ho gayi ({size_gb:.2f} GB). Telegram par upload shuru ho raha hai...",
        )

        ul_start = time.time()
        ul_last_edit = 0.0
        ul_last_pct = -1.0

        async def upload_progress(current, total):
            nonlocal ul_last_edit, ul_last_pct
            if total <= 0:
                return
            now = time.time()
            pct = (current / total) * 100

            if (now - ul_last_edit < 6 and pct - ul_last_pct < 5) and pct < 100:
                return

            ul_last_edit = now
            ul_last_pct = pct

            text = format_progress_text("📤 **Uploading...**", current, total, ul_start)
            await safe_edit(status, text)

        caption = (
            f"🎬 **Verified Video File**\n"
            f"📦 **Size:** {total_bytes:,} bytes ({size_gb:.2f} GB)\n"
            f"🔐 **SHA-256:** `{file_hash[:16]}...`"
        )

        await client.send_video(
            chat_id=message.chat.id,
            video=file_path,
            thumb=thumb_to_use,
            caption=caption,
            supports_streaming=True,
            progress=upload_progress,
        )

        try:
            await status.delete()
        except Exception:
            pass

    except Exception as e:
        await safe_edit(status, f"❌ Verification/Upload failed: {str(e)[:200]}")

    finally:
        for path in (file_path, temp_thumb):
            if path and os.path.exists(path):
                try:
                    os.remove(path)
                except Exception:
                    pass


def main():
    threading.Thread(target=run_web, daemon=True).start()
    app.run()


if __name__ == "__main__":
    main()
