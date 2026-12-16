import asyncio
import hashlib
import json
import logging
import os
import threading
import time
from urllib.parse import unquote, urlparse
import aiohttp
from flask import Flask, Response, render_template_string, request

loop = asyncio.new_event_loop()
asyncio.set_event_loop(loop)

from pyrogram import Client, filters

logging.basicConfig(level=logging.INFO)
logging.getLogger("werkzeug").setLevel(logging.ERROR)

API_ID_RAW = os.environ.get("API_ID", "").strip()
API_HASH = os.environ.get("API_HASH", "").strip()
BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
PORT = int(os.environ.get("PORT", "10000"))

BASE_URL = (
    os.environ.get("BASE_URL")
    or os.environ.get("RENDER_EXTERNAL_URL")
    or "https://render-video-bot-4.onrender.com"
).rstrip("/")

if not API_ID_RAW.isdigit() or not API_HASH or not BOT_TOKEN:
    raise RuntimeError("API_ID, API_HASH, ya BOT_TOKEN environment variables missing ya galat hain.")

API_ID = int(API_ID_RAW)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "streams_db.json")
DB_LOCK = threading.Lock()

web_app = Flask(__name__)

WATCH_HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{{ filename }}</title>
  <style>
    body {
      margin: 0;
      background: #0d0f14;
      color: #ffffff;
      font-family: Arial, sans-serif;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      min-height: 100vh;
      padding: 16px;
      box-sizing: border-box;
    }
    .box {
      width: 100%;
      max-width: 900px;
    }
    video {
      width: 100%;
      max-height: 75vh;
      background: #000;
      border-radius: 10px;
    }
    .meta {
      margin-top: 12px;
      font-size: 14px;
      word-break: break-all;
      color: #cfd6e4;
    }
    a {
      color: #58a6ff;
    }
  </style>
</head>
<body>
  <div class="box">
    <video controls autoplay playsinline preload="metadata" src="{{ stream_url }}"></video>
    <div class="meta">
      <div><strong>File:</strong> {{ filename }}</div>
      <div style="margin-top:6px;"><strong>Direct Stream URL:</strong> <a href="{{ stream_url }}">{{ stream_url }}</a></div>
    </div>
  </div>
</body>
</html>
"""


def load_links_db() -> dict:
    with DB_LOCK:
        if not os.path.exists(DB_PATH):
            return {}
        try:
            with open(DB_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, dict) else {}
        except Exception:
            return {}


def save_links_db(data: dict):
    with DB_LOCK:
        tmp_path = f"{DB_PATH}.tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp_path, DB_PATH)


def create_stream_token(url: str, filename: str) -> str:
    db = load_links_db()
    raw = f"{url}|{time.time()}|{os.urandom(8).hex()}"
    token = hashlib.sha256(raw.encode()).hexdigest()[:18]
    db[token] = {
        "url": url,
        "filename": filename,
        "created_at": time.time(),
    }
    save_links_db(db)
    return token


def get_link_item(token: str) -> dict | None:
    db = load_links_db()
    return db.get(token)


def get_filename_from_url(url: str) -> str:
    parsed = urlparse(url)
    name = os.path.basename(unquote(parsed.path))
    if not name or "." not in name:
        return "video.mp4"
    return name


def guess_content_type(filename: str) -> str:
    lower = filename.lower()
    if lower.endswith(".mkv"):
        return "video/x-matroska"
    if lower.endswith(".webm"):
        return "video/webm"
    if lower.endswith(".avi"):
        return "video/x-msvideo"
    if lower.endswith(".mov"):
        return "video/quicktime"
    return "video/mp4"


@web_app.route("/")
def home():
    return "Stream Link Bot is running", 200


@web_app.route("/watch/<token>")
def watch_video(token: str):
    item = get_link_item(token)
    if not item:
        return "Stream link nahi mila ya server reset ho chuka hai.", 404

    filename = item["filename"]
    stream_url = f"{BASE_URL}/stream/{token}/{filename}"
    return render_template_string(WATCH_HTML, filename=filename, stream_url=stream_url)


@web_app.route("/stream/<token>", methods=["GET", "HEAD"])
@web_app.route("/stream/<token>/<path:subpath>", methods=["GET", "HEAD"])
def stream_video(token: str, subpath: str = ""):
    item = get_link_item(token)
    if not item:
        return "Stream link nahi mila ya server reset ho chuka hai.", 404

    target_url = item["url"]
    filename = item["filename"]
    content_type = guess_content_type(filename)

    req_headers = {"User-Agent": "Mozilla/5.0"}
    if "Range" in request.headers:
        req_headers["Range"] = request.headers["Range"]

    async def probe_and_prepare():
        timeout = aiohttp.ClientTimeout(total=None, sock_connect=20, sock_read=120)
        session = aiohttp.ClientSession(timeout=timeout)
        method = session.head if request.method == "HEAD" else session.get
        resp = await method(target_url, headers=req_headers, allow_redirects=True)
        out_headers = {"Content-Type": content_type}
        for h in ("Content-Length", "Content-Range", "Accept-Ranges"):
            if h in resp.headers:
                out_headers[h] = resp.headers[h]
        out_headers["Accept-Ranges"] = out_headers.get("Accept-Ranges", "bytes")
        out_headers["Content-Disposition"] = f'inline; filename="{filename}"'
        if request.method == "HEAD":
            status = resp.status
            resp.release()
            await session.close()
            return status, out_headers, None
        return resp.status, out_headers, (session, resp, resp.content.iter_chunked(512 * 1024))

    status_code, headers_out, stream_state = asyncio.run_coroutine_threadsafe(probe_and_prepare(), loop).result()

    if request.method == "HEAD" or stream_state is None:
        return Response(status=status_code, headers=headers_out)

    async def _next_chunk(state):
        session, resp, iterator = state
        try:
            return await iterator.__anext__()
        except StopAsyncIteration:
            try:
                resp.release()
                await session.close()
            except Exception:
                pass
            return None
        except Exception:
            try:
                resp.release()
                await session.close()
            except Exception:
                pass
            return None

    def generate_stream():
        while True:
            chunk = asyncio.run_coroutine_threadsafe(_next_chunk(stream_state), loop).result()
            if chunk is None:
                break
            yield chunk

    return Response(generate_stream(), status=status_code, headers=headers_out)


def run_web():
    web_app.run(host="0.0.0.0", port=PORT, threaded=True)


app = Client(
    "url_stream_bot",
    api_id=API_ID,
    api_hash=API_HASH,
    bot_token=BOT_TOKEN,
    workers=8,
)


@app.on_message(filters.command("start"))
async def start_cmd(client, message):
    user_name = message.from_user.first_name if message.from_user else "User"
    await message.reply_text(
        f"👋 Namaste **{user_name}**!\n\n"
        "🔗 **Download Link to Streaming Link Bot**\n"
        "Mujhe koi bhi direct download link bhejein, main uska **watch/streaming link** bana kar de dunga."
    )


@app.on_message(filters.private & filters.text & ~filters.command("start"))
async def handle_link(client, message):
    url = message.text.strip()
    if not url.startswith(("http://", "https://")):
        await message.reply_text("Kirpya sahi http/https download link bhejein.")
        return

    filename = get_filename_from_url(url)
    token = create_stream_token(url, filename)
    watch_url = f"{BASE_URL}/watch/{token}"
    stream_url = f"{BASE_URL}/stream/{token}/{filename}"

    await message.reply_text(
        f"🎬 **Streaming Link Taiyar Hai!**\n\n"
        f"📄 **File:** `{filename}`\n"
        f"▶️ **Watch in Browser:** `{watch_url}`\n"
        f"🔗 **Direct Stream (VLC/MX):** `{stream_url}`"
    )


if __name__ == "__main__":
    threading.Thread(target=run_web, daemon=True).start()
    app.run()
    
