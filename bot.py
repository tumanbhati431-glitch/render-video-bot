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
        [[InlineKeyboardButton("❌ Cancel", callback_data=f"cancel
        
