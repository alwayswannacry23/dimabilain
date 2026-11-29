"""
🎵 Music Search Telegram Bot
Telegram Mini App + Inline Search powered by Deezer API
"""

import asyncio
import json
import os
import logging

from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.types import (
    WebAppInfo,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    InlineQueryResultAudio,
    InlineQueryResultArticle,
    InputTextMessageContent,
    MenuButtonWebApp,
)
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from dotenv import load_dotenv
import aiohttp

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
WEBAPP_URL = os.getenv("WEBAPP_URL", "")

if not BOT_TOKEN:
    raise ValueError("BOT_TOKEN is required! Set it in .env file")

bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()

logger = logging.getLogger(__name__)


# ============================================
# /start command
# ============================================
@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text="🎵 Найти музыку",
            web_app=WebAppInfo(url=WEBAPP_URL)
        )],
        [InlineKeyboardButton(
            text="🔍 Поиск в чате",
            switch_inline_query_current_chat=""
        )],
    ])

    await message.answer(
        "🎧 <b>Music Search</b>\n\n"
        "Ищи музыку прямо в Telegram!\n\n"
        "🎵 <b>Mini App</b> — красивый поиск с превью\n"
        "🔍 <b>Inline</b> — быстрый поиск в любом чате\n\n"
        "Нажми кнопку ниже 👇",
        reply_markup=keyboard,
    )


# ============================================
# /search command
# ============================================
@dp.message(Command("search"))
async def cmd_search(message: types.Message):
    query = message.text.replace("/search", "").strip()
    if not query:
        await message.answer("🔍 Введи запрос: <code>/search название трека</code>")
        return

    tracks = await search_deezer(query, limit=5)
    if not tracks:
        await message.answer("😔 Ничего не найдено. Попробуй другой запрос.")
        return

    for track in tracks[:3]:
        caption = (
            f"🎵 <b>{escape_html(track['title'])}</b>\n"
            f"👤 {escape_html(track['artist']['name'])}\n"
            f"💿 {escape_html(track.get('album', {}).get('title', ''))}\n"
        )
        if track.get("link"):
            caption += f"\n🔗 <a href='{track['link']}'>Слушать на Deezer</a>"

        cover = track.get("album", {}).get("cover_big", "")
        try:
            if track.get("preview"):
                await message.answer_audio(
                    audio=track["preview"],
                    title=track["title"],
                    performer=track["artist"]["name"],
                    thumbnail=types.URLInputFile(cover) if cover else None,
                    caption=caption,
                )
            elif cover:
                await message.answer_photo(photo=cover, caption=caption)
            else:
                await message.answer(caption)
        except Exception as e:
            logger.error(f"Error sending track: {e}")
            await message.answer(caption)


# ============================================
# Web App Data handler
# ============================================
@dp.message(F.web_app_data)
async def handle_webapp_data(message: types.Message):
    try:
        data = json.loads(message.web_app_data.data)
    except json.JSONDecodeError:
        await message.answer("⚠️ Ошибка данных")
        return

    title = data.get("title", "Unknown")
    artist = data.get("artist", "Unknown")
    album = data.get("album", "")
    cover = data.get("cover", "")
    link = data.get("link", "")
    preview = data.get("preview", "")

    caption = f"🎵 <b>{escape_html(title)}</b>\n👤 {escape_html(artist)}"
    if album:
        caption += f"\n💿 {escape_html(album)}"
    if link:
        caption += f"\n\n🔗 <a href='{link}'>Слушать на Deezer</a>"

    try:
        if preview:
            await message.answer_audio(
                audio=preview,
                title=title,
                performer=artist,
                thumbnail=types.URLInputFile(cover) if cover else None,
                caption=caption,
            )
        elif cover:
            await message.answer_photo(photo=cover, caption=caption)
        else:
            await message.answer(caption)
    except Exception as e:
        logger.error(f"Error handling webapp data: {e}")
        await message.answer(caption)


# ============================================
# Inline mode
# ============================================
@dp.inline_query()
async def inline_search(query: types.InlineQuery):
    search_text = query.query.strip()
    if not search_text:
        # Show hint
        await query.answer(
            results=[],
            switch_pm_text="🎵 Введи название трека",
            switch_pm_parameter="inline_hint",
            cache_time=5,
        )
        return

    tracks = await search_deezer(search_text, limit=15)
    results = []

    for i, track in enumerate(tracks):
        preview_url = track.get("preview", "")
        if not preview_url:
            continue

        try:
            results.append(
                InlineQueryResultAudio(
                    id=str(track["id"]),
                    audio_url=preview_url,
                    title=track["title"],
                    performer=track["artist"]["name"],
                    audio_duration=track.get("duration", 30),
                )
            )
        except Exception as e:
            logger.error(f"Error creating inline result: {e}")
            continue

    await query.answer(results, cache_time=60, is_personal=False)


# ============================================
# Deezer API
# ============================================
async def search_deezer(query: str, limit: int = 10) -> list:
    url = "https://api.deezer.com/search"
    params = {"q": query, "limit": limit}

    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url, params=params, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    return data.get("data", [])
                else:
                    logger.error(f"Deezer API error: {resp.status}")
                    return []
    except Exception as e:
        logger.error(f"Deezer API request failed: {e}")
        return []


# ============================================
# Helpers
# ============================================
def escape_html(text: str) -> str:
    return (text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# ============================================
# Setup
# ============================================
async def on_startup():
    """Set bot menu button to WebApp"""
    if WEBAPP_URL:
        try:
            await bot.set_chat_menu_button(
                menu_button=MenuButtonWebApp(
                    text="🎵 Музыка",
                    web_app=WebAppInfo(url=WEBAPP_URL),
                )
            )
            logger.info(f"Menu button set to: {WEBAPP_URL}")
        except Exception as e:
            logger.error(f"Failed to set menu button: {e}")

    me = await bot.get_me()
    logger.info(f"Bot started: @{me.username}")


async def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    dp.startup.register(on_startup)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
