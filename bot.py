import asyncio
import os
import threading
from flask import Flask

loop = asyncio.new_event_loop()
asyncio.set_event_loop(loop)

from pyrogram import Client, filters

API_ID = int(os.environ.get("API_ID", "0"))
API_HASH = os.environ.get("API_HASH", "")
BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
PORT = int(os.environ.get("PORT", "10000"))

web_app = Flask(__name__)

@web_app.route("/")
def home():
    return "Bot is running", 200

def run_web():
    web_app.run(host="0.0.0.0", port=PORT)

app = Client("url_video_bot", api_id=API_ID, api_hash=API_HASH, bot_token=BOT_TOKEN)

@app.on_message(filters.command("start"))
async def start_cmd(client, message):
    await message.reply_text("डायरेक्ट फ़ाइल/वीडियो लिंक भेजें।")

@app.on_message(filters.private & filters.text & ~filters.command("start"))
async def handle_link(client, message):
    url = message.text.strip()
    if not url.startswith(("http://", "https://")):
        await message.reply_text("कृपया मान्य http/https लिंक भेजें।")
        return

    status_msg = await message.reply_text("लिंक प्रोसेस हो रहा है...")
    # यहाँ लिंक से फ़ाइल डाउनलोड करने, प्रोग्रेस अपडेट करने
    # और send_video / send_document से अपलोड करने का लॉजिक जोड़ें
    await status_msg.edit_text(f"लिंक प्राप्त हुआ:\n{url}")

if __name__ == "__main__":
    threading.Thread(target=run_web, daemon=True).start()
    app.run()
