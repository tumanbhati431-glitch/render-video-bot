import asyncio
import hashlib
import logging
import os
import re
import threading
import time
from urllib.parse import unquote, urlparse
import aiohttp
from flask import Flask, Response, request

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
    or f"http://0.0.0.0:{PORT}"
).rstrip("/")

if not API_ID_RAW.isdigit() or not API_HASH or not BOT_TOKEN:
    raise RuntimeError("API_ID, API_HASH, ya BOT_TOKEN environment variables missing ya galat hain.")

API_ID = int(API_ID_RAW)

# token -> {"url": str, "filename": str, "created_at": float}
STREAM_LINKS = {}
LINK_TTL_SECONDS = 6 * 3600  # 6 hours

web_app = Flask(__name__)


def cleanup_expired_links():
    now = time.time()
    expired = [k for k, v in STREAM_LINKS.items() if now - v["created_at"] > LINK_TTL_SECONDS]
    for k in expired:
        STREAM_LINKS.pop(k, None)


def create_stream_token(url: str, filename: str) -> str:
    cleanup_expired_links()
    raw = f"{url}|{time.time()}|{os.urandom(8).hex()}"
    token = hashlib.sha256(raw.encode()).hexdigest()[:18]
    STREAM_LINKS[token] = {
        "url": url,
        "filename": filename,
        "created_at": time.time(),
    }
    return token


def get_filename_from_url(url: str) -> str:
    parsed = urlparse(url)
    name = os.path.basename(unquote(parsed.path))
    return name if name else "video_stream.mp4"


def guess_content_type(filename: str, fallback: str = "video/mp4") -> str:
    lower = filename.lower()
    if lower.endswith(".mkv"):
        return "video/x-matroska"
    if lower.endswith(".webm"):
        return "video/webm"
    if lower.endswith(".avi"):
        return "video/x-msvideo"
    if lower.endswith(".mov"):
        return "video/quicktime"
    if lower.endswith(".mp4"):
        return "video/mp4"
    return fallback if fallback else "application/octet-stream"


@web_app.route("/")
def home():
    return "Stream Link Bot is running", 200


@web_app.route("/stream/<token>", methods=["GET", "HEAD"])
def stream_video(token: str):
    cleanup_expired_links()
    item = STREAM_LINKS.get(token)
    if not item:
        return "Stream link invalid ya expire ho chuka hai.", 404

    target_url = item["url"]
    filename = item["filename"]

    req_headers = {"User-Agent": "Mozilla/5.0"}
    if "Range" in request.headers:
        req_headers["Range"] = request.headers["Range"]

    async def open_upstream(is_head: bool = False):
        timeout = aiohttp.ClientTimeout(total=None, sock_connect=20, sock_read=120)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            method_coro = session.head(target_url, headers=req_headers, allow_redirects=True) if is_head else session.get(target_url, headers=req_headers, allow_redirects=True)
            async with method_coro as resp:
                resp_headers = {}
                for h in ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges"):
                    if h in resp.headers:
                        resp_headers[h] = resp.headers[h]
                if "Content-Type" not in resp_headers:
                    resp_headers["Content-Type"] = guess_content_type(filename)
                resp_headers["Accept-Ranges"] = resp_headers.get("Accept-Ranges", "bytes")
                resp_headers["Content-Disposition"] = f'inline; filename="{filename}"'

                if is_head:
                    return resp.status, resp_headers, b""

                chunks = []
                async for chunk in resp.content.iter_chunked(512 * 1024):
                    if chunk:
                        chunks.append(chunk)
                return resp.status, resp_headers, b"".join(chunks)

    # Note: Buffering whole file in memory is avoided by streaming chunks via generator below.
    def generate_stream():
        fut = asyncio.run_coroutine_threadsafe(_stream_generator(), loop)
        gen = fut.result()
        while True:
            chunk = asyncio.run_coroutine_threadsafe(_next_chunk(gen), loop).result()
            if chunk is None:
                break
            yield chunk

    async def _stream_generator():
        timeout = aiohttp.ClientTimeout(total=None, sock_connect=20, sock_read=120)
        session = aiohttp.ClientSession(timeout=timeout)
        resp = await session.get(target_url, headers=req_headers, allow_redirects=True)
        return session, resp, resp.content.iter_chunked(512 * 1024)

    async def _next_chunk(state):
        session, resp, iterator = state
        try:
            chunk = await iterator.__anext__()
            return chunk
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

    if request.method == "HEAD":
        status, headers_out, _ = asyncio.run_coroutine_threadsafe(open_upstream(is_head=True), loop).result()
        return Response(status=status, headers=headers_out)

    # Probe initial headers quickly
    async def probe_headers():
        timeout = aiohttp.ClientTimeout(total=None, sock_connect=20, sock_read=60)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(target_url, headers=req_headers, allow_redirects=True) as resp:
                out = {}
                for h in ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges"):
                    if h in resp.headers:
                        out[h] = resp.headers[h]
                if "Content-Type" not in out:
                    out["Content-Type"] = guess_content_type(filename)
                out["Accept-Ranges"] = out.get("Accept-Ranges", "bytes")
                out["Content-Disposition"] = f'inline; filename="{filename}"'
                return resp.status, out

    status_code, headers_out = asyncio.run_coroutine_threadsafe(probe_headers(), loop).result()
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
        "Mujhe koi bhi direct download link bhejein, main uska **streaming link** bana kar de dunga."
    )


@app.on_message(filters.private & filters.text & ~filters.command("start"))
async def handle_link(client, message):
    url = message.text.strip()
    if not url.startswith(("http://", "https://")):
        await message.reply_text("Kirpya sahi http/https download link bhejein.")
        return

    filename = get_filename_from_url(url)
    token = create_stream_token(url, filename)
    stream_url = f"{BASE_URL}/stream/{token}"

    await message.reply_text(
        f"🎬 **Streaming Link Taiyar Hai!**\n\n"
        f"📄 **File:** `{filename}`\n"
        f"🔗 **Stream Link:** `{stream_url}`\n\n"
        "Is link ko browser ya VLC / MX Player (Network Stream) mein open karke chala sakte hain."
    )


if __name__ == "__main__":
    threading.Thread(target=run_web, daemon=True).start()
    app.run()
    
