"""
🎵 Music Search Telegram Bot
Telegram Mini App + Chat Search + Inline Search powered by Deezer API
"""

import asyncio
import json
import logging
import os
import re
import sys
from typing import Optional
from urllib.parse import urlencode, urlparse, parse_qsl, urlunparse

import aiohttp
from aiogram import Bot, Dispatcher, F, types
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    BufferedInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InlineQueryResultAudio,
    KeyboardButton,
    MenuButtonWebApp,
    ReplyKeyboardMarkup,
    WebAppInfo,
)
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
WEBAPP_URL = os.getenv("WEBAPP_URL", "").strip()
PROXY_ENV = os.getenv("PROXY_URL", "").strip() or os.getenv("HTTPS_PROXY", "").strip() or os.getenv("HTTP_PROXY", "").strip()

if not BOT_TOKEN:
    raise ValueError("BOT_TOKEN is required! Set it in .env file")

logger = logging.getLogger(__name__)
dp = Dispatcher()

BOT_USERNAME: str = ""
BOT_SUPPORTS_INLINE: bool = False
ACTIVE_PROXY: Optional[str] = None


# ============================================
# Proxy Auto-Detection & Connectivity
# ============================================
def _normalize_proxy_url(raw: str) -> Optional[str]:
    raw = (raw or "").strip()
    if not raw:
        return None
    if "=" in raw:
        # Windows ProxyServer format can be "http=127.0.0.1:1080;https=127.0.0.1:1080"
        parts = {}
        for item in raw.split(";"):
            if "=" in item:
                k, v = item.split("=", 1)
                parts[k.strip().lower()] = v.strip()
        raw = parts.get("https") or parts.get("http") or parts.get("socks") or next(iter(parts.values()), "")
        if not raw:
            return None
    if "://" not in raw:
        raw = f"http://{raw}"
    return raw


def get_windows_system_proxy() -> Optional[str]:
    """Read enabled proxy from Windows Internet Settings registry."""
    if sys.platform != "win32":
        return None
    try:
        import winreg

        key_path = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            enabled, _ = winreg.QueryValueEx(key, "ProxyEnable")
            if not enabled:
                return None
            server, _ = winreg.QueryValueEx(key, "ProxyServer")
            return _normalize_proxy_url(server)
    except Exception:
        return None


async def _can_reach_telegram(proxy: Optional[str] = None, timeout_sec: float = 3.5) -> bool:
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/getMe"
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                url,
                proxy=proxy,
                timeout=aiohttp.ClientTimeout(total=timeout_sec),
            ) as resp:
                return resp.status == 200
    except Exception:
        return False


async def resolve_telegram_proxy() -> Optional[str]:
    """Pick the best working connection path (explicit env -> direct -> Windows system proxy)."""
    if PROXY_ENV:
        normalized = _normalize_proxy_url(PROXY_ENV)
        logger.info(f"Using configured proxy: {normalized}")
        return normalized

    sys_proxy = get_windows_system_proxy()

    # Fast check: if direct connection works, prefer direct
    if await _can_reach_telegram(proxy=None, timeout_sec=2.5):
        logger.info("Direct connection to Telegram API is working")
        return None

    if sys_proxy and await _can_reach_telegram(proxy=sys_proxy, timeout_sec=5.0):
        logger.info(f"Using Windows system proxy for Telegram API: {sys_proxy}")
        return sys_proxy

    if sys_proxy:
        logger.warning(f"Direct timed out; falling back to Windows system proxy: {sys_proxy}")
        return sys_proxy

    logger.warning("Direct connection to Telegram API timed out and no system proxy detected")
    return None


# ============================================
# Helpers
# ============================================
def escape_html(text: str) -> str:
    return (text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def build_webapp_url() -> str:
    if not WEBAPP_URL:
        return ""
    if not BOT_USERNAME:
        return WEBAPP_URL
    parsed = urlparse(WEBAPP_URL)
    query = dict(parse_qsl(parsed.query))
    query["bot"] = BOT_USERNAME
    return urlunparse(parsed._replace(query=urlencode(query)))


def sanitize_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|]+', "_", name or "track").strip()
    return (cleaned[:80] or "track") + ".mp3"


def format_duration(seconds: int) -> str:
    if not seconds:
        return "0:00"
    m, s = divmod(int(seconds), 60)
    return f"{m}:{s:02d}"


def build_reply_keyboard() -> Optional[ReplyKeyboardMarkup]:
    url = build_webapp_url()
    if not url:
        return None
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="🎵 Найти музыку (Mini App)", web_app=WebAppInfo(url=url))]],
        resize_keyboard=True,
    )


def build_start_inline_keyboard() -> Optional[InlineKeyboardMarkup]:
    rows = []
    url = build_webapp_url()
    if url:
        rows.append([InlineKeyboardButton(text="🎵 Открыть поиск (Mini App)", web_app=WebAppInfo(url=url))])
    if BOT_SUPPORTS_INLINE:
        rows.append([InlineKeyboardButton(text="🔍 Поиск в чате", switch_inline_query_current_chat="")])
    return InlineKeyboardMarkup(inline_keyboard=rows) if rows else None


# ============================================
# Deezer API & Media Download
# ============================================
async def _http_get_json(url: str, params: Optional[dict] = None, timeout_sec: float = 10.0) -> Optional[dict]:
    proxies = [None]
    if ACTIVE_PROXY:
        proxies.append(ACTIVE_PROXY)

    for proxy in proxies:
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(
                    url,
                    params=params,
                    proxy=proxy,
                    timeout=aiohttp.ClientTimeout(total=timeout_sec),
                ) as resp:
                    if resp.status == 200:
                        return await resp.json()
                    logger.warning(f"Deezer HTTP {resp.status} for {url}")
        except Exception as e:
            logger.debug(f"HTTP JSON error (proxy={proxy}): {e}")
    return None


async def _http_get_bytes(url: str, timeout_sec: float = 12.0) -> Optional[bytes]:
    if not url:
        return None
    proxies = [None]
    if ACTIVE_PROXY:
        proxies.append(ACTIVE_PROXY)

    for proxy in proxies:
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(
                    url,
                    proxy=proxy,
                    timeout=aiohttp.ClientTimeout(total=timeout_sec),
                ) as resp:
                    if resp.status == 200:
                        return await resp.read()
        except Exception as e:
            logger.debug(f"HTTP bytes error (proxy={proxy}): {e}")
    return None


async def search_deezer(query: str, limit: int = 10) -> list:
    data = await _http_get_json("https://api.deezer.com/search", params={"q": query, "limit": limit})
    return data.get("data", []) if data else []


async def get_deezer_track(track_id: str) -> Optional[dict]:
    if not str(track_id).isdigit():
        return None
    data = await _http_get_json(f"https://api.deezer.com/track/{track_id}")
    if data and not data.get("error"):
        return data
    return None


async def send_track_audio(
    message: types.Message,
    title: str,
    artist: str,
    album: str = "",
    cover: str = "",
    link: str = "",
    preview: str = "",
) -> None:
    """Download preview MP3 + cover and send as a native Telegram audio message."""
    caption = f"🎵 <b>{escape_html(title)}</b>\n👤 {escape_html(artist)}"
    if album:
        caption += f"\n💿 {escape_html(album)}"
    if link:
        caption += f"\n\n🔗 <a href='{escape_html(link)}'>Открыть на Deezer</a>"

    audio_bytes = await _http_get_bytes(preview, timeout_sec=15.0) if preview else None
    thumb_bytes = await _http_get_bytes(cover, timeout_sec=6.0) if cover else None

    try:
        if audio_bytes:
            thumb_file = BufferedInputFile(thumb_bytes, filename="cover.jpg") if thumb_bytes else None
            await message.answer_audio(
                audio=BufferedInputFile(audio_bytes, filename=sanitize_filename(f"{artist} - {title}")),
                title=title,
                performer=artist,
                duration=30,
                thumbnail=thumb_file,
                caption=caption,
            )
            return

        if preview:
            await message.answer_audio(
                audio=preview,
                title=title,
                performer=artist,
                caption=caption,
            )
            return

        if thumb_bytes:
            await message.answer_photo(
                photo=BufferedInputFile(thumb_bytes, filename="cover.jpg"),
                caption=caption,
            )
            return
    except Exception as e:
        logger.error(f"Error sending track audio: {e}")

    await message.answer(caption)


async def send_track_from_dict(message: types.Message, track: dict) -> None:
    await send_track_audio(
        message=message,
        title=track.get("title", "Unknown"),
        artist=track.get("artist", {}).get("name", "Unknown"),
        album=track.get("album", {}).get("title", ""),
        cover=track.get("album", {}).get("cover_big") or track.get("album", {}).get("cover_medium") or "",
        link=track.get("link", ""),
        preview=track.get("preview", ""),
    )


async def perform_chat_search(message: types.Message, query: str) -> None:
    tracks = await search_deezer(query, limit=8)
    if not tracks:
        await message.answer("😔 Ничего не найдено. Попробуй другой запрос.")
        return

    buttons = []
    lines = [f"🔍 Результаты по запросу <b>{escape_html(query)}</b>:\n"]
    for idx, track in enumerate(tracks, start=1):
        artist = track.get("artist", {}).get("name", "Unknown")
        title = track.get("title", "Unknown")
        dur = format_duration(track.get("duration", 0))
        lines.append(f"{idx}. <b>{escape_html(artist)}</b> — {escape_html(title)} <i>({dur})</i>")
        buttons.append([
            InlineKeyboardButton(
                text=f"🎵 {idx}. {artist} — {title}"[:60],
                callback_data=f"track:{track['id']}",
            )
        ])

    lines.append("\n👇 Нажми на трек, чтобы получить превью:")
    await message.answer(
        "\n".join(lines),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
    )


# ============================================
# Handlers
# ============================================
@dp.message(CommandStart())
async def cmd_start(message: types.Message):
    parts = (message.text or "").split(maxsplit=1)
    payload = parts[1].strip() if len(parts) > 1 else ""

    if payload.startswith("track_"):
        track_id = payload.removeprefix("track_")
        track = await get_deezer_track(track_id)
        if track:
            await send_track_from_dict(message, track)
            return

    inline_kb = build_start_inline_keyboard()
    reply_kb = build_reply_keyboard()

    await message.answer(
        "🎧 <b>Music Search</b>\n\n"
        "Ищи музыку прямо в Telegram!\n\n"
        "🎵 <b>Mini App</b> — красивый поиск с прослушиванием\n"
        "💬 <b>Поиск в чате</b> — просто напиши название трека или артиста",
        reply_markup=reply_kb,
    )
    if inline_kb:
        await message.answer(
            "👇 Или открой поиск кнопкой ниже:",
            reply_markup=inline_kb,
        )


@dp.message(Command("search"))
async def cmd_search(message: types.Message):
    query = (message.text or "").split(maxsplit=1)
    search_text = query[1].strip() if len(query) > 1 else ""
    if not search_text:
        await message.answer("🔍 Введи запрос: <code>/search название трека</code> или просто напиши текст в чат.")
        return
    await perform_chat_search(message, search_text)


@dp.callback_query(F.data.startswith("track:"))
async def cb_send_track(callback: types.CallbackQuery):
    track_id = callback.data.split(":", 1)[1]
    await callback.answer("Загружаю трек...")
    track = await get_deezer_track(track_id)
    if not track:
        if callback.message:
            await callback.message.answer("⚠️ Не удалось загрузить трек.")
        return
    if callback.message:
        await send_track_from_dict(callback.message, track)


@dp.message(F.web_app_data)
async def handle_webapp_data(message: types.Message):
    try:
        data = json.loads(message.web_app_data.data)
    except json.JSONDecodeError:
        await message.answer("⚠️ Ошибка данных")
        return

    track_id = data.get("id")
    # Refresh from Deezer when id is provided so preview URL is fresh
    if track_id:
        fresh_track = await get_deezer_track(str(track_id))
        if fresh_track:
            await send_track_from_dict(message, fresh_track)
            return

    await send_track_audio(
        message=message,
        title=data.get("title", "Unknown"),
        artist=data.get("artist", "Unknown"),
        album=data.get("album", ""),
        cover=data.get("cover", ""),
        link=data.get("link", ""),
        preview=data.get("preview", ""),
    )


@dp.inline_query()
async def inline_search(query: types.InlineQuery):
    search_text = query.query.strip()
    if not search_text:
        await query.answer(
            results=[],
            switch_pm_text="🎵 Введи название трека",
            switch_pm_parameter="inline_hint",
            cache_time=5,
        )
        return

    tracks = await search_deezer(search_text, limit=15)
    results = []
    for track in tracks:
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

    await query.answer(results, cache_time=60, is_personal=False)


@dp.message(F.text & ~F.text.startswith("/"))
async def handle_text_search(message: types.Message):
    query = (message.text or "").strip()
    if query:
        await perform_chat_search(message, query)


# ============================================
# Startup & Entrypoint
# ============================================
async def on_startup(bot: Bot):
    global BOT_USERNAME, BOT_SUPPORTS_INLINE

    me = await bot.get_me()
    BOT_USERNAME = me.username or ""
    BOT_SUPPORTS_INLINE = bool(me.supports_inline_queries)
    logger.info(f"Bot authorized: @{BOT_USERNAME} (inline={BOT_SUPPORTS_INLINE})")

    url = build_webapp_url()
    if url:
        try:
            await bot.set_chat_menu_button(
                menu_button=MenuButtonWebApp(
                    text="🎵 Музыка",
                    web_app=WebAppInfo(url=url),
                )
            )
            logger.info(f"Menu button set to: {url}")
        except Exception as e:
            logger.error(f"Failed to set menu button: {e}")


async def main():
    global ACTIVE_PROXY

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    ACTIVE_PROXY = await resolve_telegram_proxy()
    session = AiohttpSession(proxy=ACTIVE_PROXY) if ACTIVE_PROXY else AiohttpSession()

    bot = Bot(
        token=BOT_TOKEN,
        session=session,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )

    dp.startup.register(on_startup)
    try:
        await dp.start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
