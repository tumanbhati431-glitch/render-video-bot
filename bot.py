import hashlib
import os
import threading
import requests
from flask import Flask
from pyrogram import Client, filters

API_ID = int(os.environ.get("API_ID", "0"))
API_HASH = os.environ.get("API_HASH", "")
STRING_SESSION = os.environ.get("STRING_SESSION", "")
MAX_BYTES = 4 * 1024 ** 3  # 4 GB limit (Telegram Premium account required)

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
    return "Verified Video Bot is running!"


def run_web():
    port = int(os.environ.get("PORT", 8080))
    web_app.run(host="0.0.0.0", port=port)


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
                    raise ValueError("File size 4GB limit se zyada hai.")
                sha256.update(chunk)
                f.write(chunk)

    if downloaded == 0:
        raise ValueError("Downloaded file khali (0 bytes) hai.")

    return downloaded, sha256.hexdigest()


@app.on_message(filters.command("start") & filters.private)
async def start_cmd(client, message):
    await message.reply_text(
        "Mujhe direct video download link bhejein. "
        "Main file download karke uska size aur SHA-256 verify karunga, phir Telegram par video bhejunga (4GB tak)."
    )


@app.on_message(filters.text & filters.private)
async def handle_link(client, message):
    url = message.text.strip()
    if not url.startswith(("http://", "https://")):
        return

    status = await message.reply_text("🔍 Link se file download aur verify ho rahi hai...")
    file_path = f"verified_{message.chat.id}_{message.id}.mp4"

    try:
        total_bytes, file_hash = download_and_verify(url, file_path)
        size_gb = total_bytes / (1024 ** 3)

        await status.edit_text(
            f"✅ File verify ho gayi ({size_gb:.2f} GB). Telegram par upload ho raha hai..."
        )

        caption = (
            f"🎬 **Verified Video File**\n"
            f"📦 **Size:** {total_bytes:,} bytes ({size_gb:.2f} GB)\n"
            f"🔐 **SHA-256:** `{file_hash[:16]}...`"
        )

        await client.send_video(
            chat_id=message.chat.id,
            video=file_path,
            caption=caption,
            supports_streaming=True,
        )
        await status.delete()

    except Exception as e:
        await status.edit_text(f"❌ Verification/Upload failed: {str(e)[:200]}")

    finally:
        if os.path.exists(file_path):
            os.remove(file_path)


def main():
    threading.Thread(target=run_web, daemon=True).start()
    app.run()


if __name__ == "__main__":
    main()
  
