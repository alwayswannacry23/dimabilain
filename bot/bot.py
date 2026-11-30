"""
Дима Билайн — Full-Track Music Telegram Bot & Mini App Backend
Supports Private Chats, Group Chats, Inline Mode, and Full-Track Streaming/MP3 Delivery.
"""

import asyncio
import hashlib
import hmac
import json
import logging
import os
import re
import shutil
import subprocess
import sys
from typing import Dict, Optional
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import aiohttp
from aiohttp import web
from aiogram import Bot, Dispatcher, F, types
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.enums import ChatAction, ParseMode
from aiogram.filters import ChatMemberUpdatedFilter, Command, CommandStart, IS_MEMBER, IS_NOT_MEMBER
from aiogram.types import (
    BotCommand,
    BotCommandScopeAllGroupChats,
    BotCommandScopeAllPrivateChats,
    BufferedInputFile,
    ChatMemberUpdated,
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InlineQueryResultAudio,
    InlineQueryResultCachedAudio,
    KeyboardButton,
    MenuButtonWebApp,
    ReplyKeyboardMarkup,
    WebAppInfo,
)
from dotenv import load_dotenv

from music_service import MusicService, PRESET_QUERIES, format_duration

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
WEBAPP_URL = os.getenv("WEBAPP_URL", "").strip()
API_PORT = int(os.getenv("API_PORT", "8787"))
GIST_ID = os.getenv("GIST_ID", "").strip()
PROXY_ENV = (
    os.getenv("PROXY_URL", "").strip()
    or os.getenv("HTTPS_PROXY", "").strip()
    or os.getenv("HTTP_PROXY", "").strip()
)

if not BOT_TOKEN:
    raise ValueError("BOT_TOKEN is required! Set it in .env file")

logger = logging.getLogger(__name__)
dp = Dispatcher()
music = MusicService()

BOT_USERNAME: str = ""
BOT_SUPPORTS_INLINE: bool = False
ACTIVE_PROXY: Optional[str] = None
ACTIVE_API_URL: str = ""
DIRECT_HTTP_OK: bool = True

# Short-lived in-memory lookup for chart/search callback payloads if needed
PENDING_TRACKS: Dict[str, dict] = {}


# ============================================
# Proxy Auto-Detection & Connectivity
# ============================================
def _normalize_proxy_url(raw: str) -> Optional[str]:
    raw = (raw or "").strip()
    if not raw:
        return None
    if "=" in raw:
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


async def _can_reach_url(url: str, proxy: Optional[str] = None, timeout_sec: float = 3.0) -> bool:
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                url,
                proxy=proxy,
                timeout=aiohttp.ClientTimeout(total=timeout_sec),
            ) as resp:
                return resp.status < 500
    except Exception:
        return False


async def resolve_telegram_proxy() -> Optional[str]:
    if PROXY_ENV:
        normalized = _normalize_proxy_url(PROXY_ENV)
        logger.info(f"Using configured proxy: {normalized}")
        return normalized

    sys_proxy = get_windows_system_proxy()
    tg_url = f"https://api.telegram.org/bot{BOT_TOKEN}/getMe"

    if await _can_reach_url(tg_url, proxy=None, timeout_sec=2.5):
        logger.info("Direct connection to Telegram API is working")
        return None

    if sys_proxy and await _can_reach_url(tg_url, proxy=sys_proxy, timeout_sec=5.0):
        logger.info(f"Using Windows system proxy for Telegram API: {sys_proxy}")
        return sys_proxy

    if sys_proxy:
        logger.warning(f"Direct timed out; falling back to Windows system proxy: {sys_proxy}")
        return sys_proxy

    logger.warning("Direct connection to Telegram API timed out and no system proxy detected")
    return None


# ============================================
# Helpers & Security
# ============================================
def escape_html(text: str) -> str:
    return (text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def sanitize_filename(artist: str, title: str) -> str:
    raw = f"{artist} - {title}".strip(" -") or "track"
    cleaned = re.sub(r'[\\/:*?"<>|]+', "_", raw).strip()
    return (cleaned[:90] or "track") + ".mp3"


def build_webapp_url() -> str:
    if not WEBAPP_URL:
        return ""
    parsed = urlparse(WEBAPP_URL)
    query = dict(parse_qsl(parsed.query))
    if BOT_USERNAME:
        query["bot"] = BOT_USERNAME
    if BOT_SUPPORTS_INLINE:
        query["inline"] = "1"
    if ACTIVE_API_URL:
        query["api"] = ACTIVE_API_URL
    if GIST_ID:
        query["gist"] = GIST_ID
    return urlunparse(parsed._replace(query=urlencode(query)))


def verify_telegram_init_data(init_data: str) -> Optional[dict]:
    """Validate Telegram Mini App initData HMAC-SHA256 signature."""
    if not init_data:
        return None
    try:
        pairs = dict(parse_qsl(init_data, keep_blank_values=True))
        received_hash = pairs.pop("hash", None)
        if not received_hash:
            return None
        data_check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
        secret_key = hmac.new(b"WebAppData", BOT_TOKEN.encode("utf-8"), hashlib.sha256).digest()
        expected_hash = hmac.new(secret_key, data_check.encode("utf-8"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(received_hash, expected_hash):
            return None
        if "user" in pairs:
            return json.loads(pairs["user"])
    except Exception as e:
        logger.warning(f"initData verification error: {e}")
    return None


async def fetch_cover_bytes(url: str) -> Optional[bytes]:
    if not url:
        return None
    proxies = [None, ACTIVE_PROXY] if DIRECT_HTTP_OK else [ACTIVE_PROXY, None]
    for proxy in proxies:
        if proxy is None and not DIRECT_HTTP_OK and ACTIVE_PROXY:
            continue
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(url, proxy=proxy, timeout=aiohttp.ClientTimeout(total=6)) as resp:
                    if resp.status == 200:
                        return await resp.read()
        except Exception:
            pass
    return None


def build_private_reply_keyboard() -> Optional[ReplyKeyboardMarkup]:
    url = build_webapp_url()
    if not url:
        return None
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="🎵 Открыть Дима Билайн", web_app=WebAppInfo(url=url))]],
        resize_keyboard=True,
    )


def build_private_inline_keyboard() -> Optional[InlineKeyboardMarkup]:
    rows = []
    url = build_webapp_url()
    if url:
        rows.append([InlineKeyboardButton(text="🎧 Запустить поиск (Mini App)", web_app=WebAppInfo(url=url))])
    if BOT_SUPPORTS_INLINE:
        rows.append([InlineKeyboardButton(text="🔍 Быстрый поиск в чате", switch_inline_query_current_chat="")])
    if BOT_USERNAME:
        rows.append([
            InlineKeyboardButton(
                text="➕ Добавить бота в группу",
                url=f"https://t.me/{BOT_USERNAME}?startgroup=music",
            )
        ])
    return InlineKeyboardMarkup(inline_keyboard=rows) if rows else None


def build_group_inline_keyboard() -> Optional[InlineKeyboardMarkup]:
    rows = []
    if BOT_USERNAME:
        rows.append([InlineKeyboardButton(text="🎧 Открыть Mini App в ЛС", url=f"https://t.me/{BOT_USERNAME}")])
    if BOT_SUPPORTS_INLINE:
        rows.append([InlineKeyboardButton(text="🔍 Поиск через inline", switch_inline_query_current_chat="")])
    return InlineKeyboardMarkup(inline_keyboard=rows) if rows else None


# ============================================
# Full-Track Telegram Delivery
# ============================================
async def send_full_track_to_chat(
    bot: Bot,
    chat_id: int,
    video_id: str = "",
    query: str = "",
    title: str = "",
    artist: str = "",
    album: str = "",
    cover: str = "",
    duration: int = 0,
    reply_to_message_id: Optional[int] = None,
) -> bool:
    """Resolve, download full MP3 (or reuse Telegram file_id), and send to chat."""
    if not video_id and query:
        resolved = await music.resolve_track(query=query)
        if resolved:
            video_id = resolved.get("id", "")
            title = title or resolved.get("title", "")
            artist = artist or resolved.get("artist", "")
            album = album or resolved.get("album", "")
            cover = cover or resolved.get("cover", "")
            duration = duration or int(resolved.get("duration") or 0)

    if not video_id:
        await bot.send_message(chat_id, "Не удалось найти этот трек для загрузки.")
        return False

    cached_file_id = music.get_cached_file_id(video_id)
    if cached_file_id:
        try:
            await bot.send_audio(
                chat_id=chat_id,
                audio=cached_file_id,
                caption=f"🎵 <b>{escape_html(title or 'Трек')}</b> — {escape_html(artist or '')}".strip(" —"),
                reply_to_message_id=reply_to_message_id,
            )
            return True
        except Exception:
            pass

    try:
        await bot.send_chat_action(chat_id=chat_id, action=ChatAction.UPLOAD_AUDIO)
    except Exception:
        pass

    result = await music.download_full_mp3(video_id)
    if not result:
        await bot.send_message(chat_id, "Не удалось скачать полный трек. Попробуй другой вариант.")
        return False

    file_path, meta = result
    final_title = title or meta.get("title", "Трек")
    final_artist = artist or meta.get("artist", "Unknown")
    final_album = album or meta.get("album", "")
    final_duration = duration or int(meta.get("duration") or 0)
    final_cover = cover or meta.get("cover", "")

    caption = f"🎵 <b>{escape_html(final_title)}</b>\n👤 {escape_html(final_artist)}"
    if final_album:
        caption += f"\n💿 {escape_html(final_album)}"

    thumb_bytes = await fetch_cover_bytes(final_cover)
    thumb_file = BufferedInputFile(thumb_bytes, filename="cover.jpg") if thumb_bytes else None

    try:
        sent = await bot.send_audio(
            chat_id=chat_id,
            audio=FSInputFile(str(file_path), filename=sanitize_filename(final_artist, final_title)),
            title=final_title,
            performer=final_artist,
            duration=final_duration if final_duration > 0 else None,
            thumbnail=thumb_file,
            caption=caption,
            reply_to_message_id=reply_to_message_id,
        )
        if sent.audio and sent.audio.file_id:
            music.save_cached_file_id(video_id, sent.audio.file_id)
        return True
    except Exception as e:
        logger.error(f"Failed to send audio to chat {chat_id}: {e}")
        await bot.send_message(chat_id, "Ошибка при отправке аудиофайла в Telegram.")
        return False
    finally:
        try:
            file_path.unlink(missing_ok=True)
        except Exception:
            pass


# ============================================
# Chat Search Formatting
# ============================================
async def send_track_list(message: types.Message, header: str, tracks: list) -> None:
    if not tracks:
        await message.answer("Ничего не нашлось. Попробуй другое название или артиста.")
        return

    buttons = []
    lines = [header, ""]
    for idx, track in enumerate(tracks[:8], start=1):
        artist = track.get("artist", "Unknown")
        title = track.get("title", "Unknown")
        dur = track.get("durationText") or format_duration(track.get("duration", 0))
        vid = track.get("id", "")

        dur_label = f" <i>({dur})</i>" if dur else ""
        lines.append(f"{idx}. <b>{escape_html(artist)}</b> — {escape_html(title)}{dur_label}")

        if vid:
            cb = f"vid:{vid}"
            PENDING_TRACKS[vid] = track
        else:
            # Chart item without videoId yet -> short lookup key
            key = f"q{abs(hash(track.get('query', title))) % 10**8}"
            PENDING_TRACKS[key] = track
            cb = f"qry:{key}"

        buttons.append([
            InlineKeyboardButton(
                text=f"▶ {idx}. {artist} — {title}"[:60],
                callback_data=cb,
            )
        ])

    if len(PENDING_TRACKS) > 500:
        for k in list(PENDING_TRACKS.keys())[:250]:
            PENDING_TRACKS.pop(k, None)

    lines.append("\nНажми на трек — скину полный MP3 в чат:")
    await message.answer(
        "\n".join(lines),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
    )


async def perform_chat_search(message: types.Message, query: str) -> None:
    try:
        await message.bot.send_chat_action(message.chat.id, ChatAction.TYPING)
    except Exception:
        pass
    tracks = await music.search(query, limit=10)
    await send_track_list(message, f"🔍 <b>{escape_html(query)}</b>", tracks)


def _group_help_text() -> str:
    mention = f"@{BOT_USERNAME}" if BOT_USERNAME else "бота"
    return (
        "🎧 <b>Дима Билайн — полный поиск музыки в группе</b>\n\n"
        "• <code>/search название</code> или <code>/m название</code> — найти и скачать полный трек\n"
        "• <code>/chart</code> — свежий топ чарт\n"
        f"• <code>{mention} название</code> — быстрый поиск по упоминанию"
    )


# ============================================
# Bot Handlers
# ============================================
@dp.my_chat_member(ChatMemberUpdatedFilter(IS_NOT_MEMBER >> IS_MEMBER))
async def on_added_to_group(event: ChatMemberUpdated):
    if event.chat.type in {"group", "supergroup"}:
        await event.answer(_group_help_text(), reply_markup=build_group_inline_keyboard())


@dp.message(CommandStart())
async def cmd_start(message: types.Message):
    parts = (message.text or "").split(maxsplit=1)
    payload = parts[1].strip() if len(parts) > 1 else ""

    if payload.startswith("vid_"):
        vid = payload.removeprefix("vid_")
        wait_msg = await message.answer("⏳ Загружаю полный трек...")
        meta = PENDING_TRACKS.get(vid, {})
        await send_full_track_to_chat(
            message.bot,
            message.chat.id,
            video_id=vid,
            title=meta.get("title", ""),
            artist=meta.get("artist", ""),
            album=meta.get("album", ""),
            cover=meta.get("cover", ""),
            duration=int(meta.get("duration") or 0),
        )
        try:
            await wait_msg.delete()
        except Exception:
            pass
        return

    if message.chat.type == "private":
        reply_kb = build_private_reply_keyboard()
        inline_kb = build_private_inline_keyboard()
        await message.answer(
            "🎧 <b>Дима Билайн — музыка целиком</b>\n\n"
            "• Открывай <b>Mini App</b> — слушай полные треки без 30-сек обрезков и кидай MP3 прямо в чат\n"
            "• Или просто пиши название трека/артиста сюда\n"
            "• Добавляй бота в группы — там тоже работают <code>/search</code>, <code>/m</code> и <code>/chart</code>",
            reply_markup=reply_kb,
        )
        if inline_kb:
            await message.answer("Быстрый запуск:", reply_markup=inline_kb)
    else:
        await message.answer(_group_help_text(), reply_markup=build_group_inline_keyboard())


@dp.message(Command("help"))
async def cmd_help(message: types.Message):
    if message.chat.type == "private":
        await message.answer(
            "🎧 <b>Дима Билайн — команды</b>\n\n"
            "• Напиши любое название трека или артиста\n"
            "• <code>/search запрос</code> или <code>/m запрос</code>\n"
            "• <code>/chart</code> — топ-чарт России сейчас\n"
            "• В группах: <code>/m трек</code> или <code>@{} трек</code>".format(BOT_USERNAME or "bot"),
            reply_markup=build_private_inline_keyboard(),
        )
    else:
        await message.answer(_group_help_text(), reply_markup=build_group_inline_keyboard())


@dp.message(Command("chart"))
async def cmd_chart(message: types.Message):
    tracks = await music.get_ru_chart(limit=8, proxy=ACTIVE_PROXY)
    await send_track_list(message, "🔥 <b>Топ чарт сейчас</b>", tracks)


@dp.message(Command("search", "m", "music"))
async def cmd_search(message: types.Message):
    parts = re.split(r"\s+", (message.text or "").strip(), maxsplit=1)
    search_text = parts[1].strip() if len(parts) > 1 else ""
    if not search_text:
        await message.answer("Напиши запрос, например: <code>/m MACAN Asphalt 8</code>")
        return
    await perform_chat_search(message, search_text)


@dp.callback_query(F.data.startswith(("vid:", "qry:")))
async def cb_send_track(callback: types.CallbackQuery):
    if not callback.message:
        await callback.answer()
        return

    kind, key = callback.data.split(":", 1)
    meta = PENDING_TRACKS.get(key, {})
    await callback.answer("Скачиваю полный MP3...")

    wait_msg = await callback.message.answer(
        f"⏳ Скачиваю: <b>{escape_html(meta.get('artist', ''))} — {escape_html(meta.get('title', 'трек'))}</b>..."
        if meta else "⏳ Скачиваю полный трек..."
    )

    try:
        await send_full_track_to_chat(
            callback.bot,
            callback.message.chat.id,
            video_id=key if kind == "vid" else meta.get("id", ""),
            query=meta.get("query", "") if kind == "qry" else "",
            title=meta.get("title", ""),
            artist=meta.get("artist", ""),
            album=meta.get("album", ""),
            cover=meta.get("cover", ""),
            duration=int(meta.get("duration") or 0),
        )
    finally:
        try:
            await wait_msg.delete()
        except Exception:
            pass


@dp.message(F.web_app_data)
async def handle_webapp_data(message: types.Message):
    try:
        data = json.loads(message.web_app_data.data)
    except json.JSONDecodeError:
        await message.answer("Ошибка данных от Mini App.")
        return

    wait_msg = await message.answer("⏳ Скачиваю полный трек...")
    try:
        await send_full_track_to_chat(
            message.bot,
            message.chat.id,
            video_id=data.get("id", ""),
            query=data.get("query", "") or f"{data.get('artist', '')} {data.get('title', '')}".strip(),
            title=data.get("title", ""),
            artist=data.get("artist", ""),
            album=data.get("album", ""),
            cover=data.get("cover", ""),
            duration=int(data.get("duration") or 0),
        )
    finally:
        try:
            await wait_msg.delete()
        except Exception:
            pass


@dp.inline_query()
async def inline_search(query: types.InlineQuery):
    search_text = query.query.strip()
    tracks = await music.search(search_text or "MACAN Дима Билан хиты", limit=15)

    results = []
    for track in tracks:
        vid = track.get("id", "")
        if not vid:
            continue
        cached_id = music.get_cached_file_id(vid)
        try:
            if cached_id:
                results.append(
                    InlineQueryResultCachedAudio(
                        id=vid,
                        audio_file_id=cached_id,
                    )
                )
            elif ACTIVE_API_URL:
                results.append(
                    InlineQueryResultAudio(
                        id=vid,
                        audio_url=f"{ACTIVE_API_URL}/api/stream?id={vid}",
                        title=track.get("title", "Track"),
                        performer=track.get("artist", ""),
                        audio_duration=int(track.get("duration") or 180),
                    )
                )
        except Exception as e:
            logger.debug(f"Inline result skip {vid}: {e}")

    await query.answer(results, cache_time=30, is_personal=False)


@dp.message(F.chat.type.in_({"group", "supergroup"}) & F.text & ~F.text.startswith("/"))
async def handle_group_mention(message: types.Message):
    text = (message.text or "").strip()
    if not text or not BOT_USERNAME:
        return

    mention_re = re.compile(rf"@{re.escape(BOT_USERNAME)}\b", re.IGNORECASE)
    is_mention = bool(mention_re.search(text))
    is_reply_to_bot = bool(
        message.reply_to_message
        and message.reply_to_message.from_user
        and message.reply_to_message.from_user.id == message.bot.id
    )
    if not is_mention and not is_reply_to_bot:
        return

    cleaned = mention_re.sub("", text).strip()
    if cleaned:
        await perform_chat_search(message, cleaned)
    else:
        await message.reply(f"Напиши трек после упоминания: <code>@{BOT_USERNAME} ASPHALT 8</code>")


@dp.message(F.chat.type == "private", F.text & ~F.text.startswith("/"))
async def handle_private_text_search(message: types.Message):
    query = (message.text or "").strip()
    if query:
        await perform_chat_search(message, query)


# ============================================
# Built-in HTTP API Server for TMA Full Streaming
# ============================================
CORS_HEADERS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type, Range, Authorization",
    "Access-Control-Expose-Headers": "Content-Range, Content-Length, Accept-Ranges",
}


@web.middleware
async def cors_middleware(request: web.Request, handler):
    if request.method == "OPTIONS":
        return web.Response(status=204, headers=CORS_HEADERS)
    resp = await handler(request)
    for k, v in CORS_HEADERS.items():
        resp.headers.setdefault(k, v)
    return resp


async def api_ping(request: web.Request) -> web.Response:
    return web.json_response({
        "ok": True,
        "bot": BOT_USERNAME,
        "inline": BOT_SUPPORTS_INLINE,
    })


async def api_chart(request: web.Request) -> web.Response:
    preset = request.query.get("preset", "chart").strip()
    if preset in PRESET_QUERIES:
        label, tracks = await music.get_preset(preset, limit=25)
        return web.json_response({"ok": True, "label": label, "tracks": tracks})

    tracks = await music.get_ru_chart(limit=25, proxy=ACTIVE_PROXY)
    return web.json_response({"ok": True, "label": "Топ Чарт РФ", "tracks": tracks})


async def api_search(request: web.Request) -> web.Response:
    q = request.query.get("q", "").strip()
    if not q:
        return web.json_response({"ok": True, "tracks": []})
    tracks = await music.search(q, limit=25)
    return web.json_response({"ok": True, "tracks": tracks})


async def api_stream(request: web.Request) -> web.StreamResponse:
    video_id = request.query.get("id", "").strip()
    query = request.query.get("q", "").strip()

    if not video_id and query:
        resolved = await music.resolve_track(query=query)
        if resolved:
            video_id = resolved.get("id", "")

    if not video_id:
        raise web.HTTPNotFound(text="Track not found")

    info = await music.get_stream_info(video_id)
    if not info or not info.get("url"):
        raise web.HTTPBadGateway(text="Stream unavailable")

    upstream_headers = dict(info.get("http_headers") or {})
    range_hdr = request.headers.get("Range")
    if range_hdr:
        upstream_headers["Range"] = range_hdr

    content_type = "audio/mp4" if info.get("ext") in ("m4a", "mp4") else "audio/webm"

    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                info["url"],
                headers=upstream_headers,
                timeout=aiohttp.ClientTimeout(total=None, sock_connect=10, sock_read=30),
            ) as upstream:
                resp_headers = {
                    **CORS_HEADERS,
                    "Content-Type": upstream.headers.get("Content-Type", content_type),
                    "Accept-Ranges": "bytes",
                    "Cache-Control": "public, max-age=1800",
                }
                for h in ("Content-Length", "Content-Range"):
                    if h in upstream.headers:
                        resp_headers[h] = upstream.headers[h]

                response = web.StreamResponse(status=upstream.status, headers=resp_headers)
                await response.prepare(request)

                async for chunk in upstream.content.iter_chunked(64 * 1024):
                    try:
                        await response.write(chunk)
                    except (ConnectionResetError, asyncio.CancelledError):
                        break
                await response.write_eof()
                return response
    except Exception as e:
        logger.debug(f"Stream proxy interrupted for {video_id}: {e}")
        raise web.HTTPBadGateway(text="Stream interrupted")


async def api_send_to_chat(request: web.Request) -> web.Response:
    bot: Bot = request.app["bot"]
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"ok": False, "error": "Invalid JSON"}, status=400)

    init_data = body.get("initData", "")
    user = verify_telegram_init_data(init_data)
    if not user or not user.get("id"):
        return web.json_response({"ok": False, "error": "Invalid initData"}, status=401)

    chat_id = int(user["id"])
    ok = await send_full_track_to_chat(
        bot=bot,
        chat_id=chat_id,
        video_id=str(body.get("id", "")),
        query=str(body.get("query", "") or f"{body.get('artist', '')} {body.get('title', '')}".strip()),
        title=str(body.get("title", "")),
        artist=str(body.get("artist", "")),
        album=str(body.get("album", "")),
        cover=str(body.get("cover", "")),
        duration=int(body.get("duration") or 0),
    )
    return web.json_response({"ok": ok})


async def start_api_server(bot: Bot) -> web.AppRunner:
    app = web.Application(middlewares=[cors_middleware])
    app["bot"] = bot
    app.router.add_get("/api/ping", api_ping)
    app.router.add_get("/api/chart", api_chart)
    app.router.add_get("/api/search", api_search)
    app.router.add_get("/api/stream", api_stream)
    app.router.add_post("/api/send", api_send_to_chat)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", API_PORT)
    await site.start()
    logger.info(f"Local music API server listening on http://127.0.0.1:{API_PORT}")
    return runner


# ============================================
# Menu Button Sync & SSH HTTPS Tunnel Watchdog
# ============================================
async def sync_menu_button(bot: Bot) -> None:
    url = build_webapp_url()
    if not url:
        return
    try:
        await bot.set_chat_menu_button(
            menu_button=MenuButtonWebApp(
                text="🎵 Дима Билайн",
                web_app=WebAppInfo(url=url),
            )
        )
        logger.info(f"Menu button synced: {url}")
    except Exception as e:
        logger.error(f"Failed to set menu button: {e}")


async def publish_tunnel_to_gist(api_url: str) -> None:
    if not GIST_ID:
        return
    gh_bin = shutil.which("gh")
    if not gh_bin:
        return
    try:
        payload = json.dumps({
            "files": {
                "dimabilain-api.json": {
                    "content": json.dumps({"api": api_url}),
                }
            }
        })
        proc = await asyncio.create_subprocess_exec(
            gh_bin, "api", f"gists/{GIST_ID}", "-X", "PATCH", "--input", "-",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await proc.communicate(payload.encode("utf-8"))
        if proc.returncode == 0:
            logger.info(f"Updated discovery Gist {GIST_ID} with {api_url}")
    except Exception as e:
        logger.debug(f"Gist update skipped: {e}")


async def tunnel_watchdog(bot: Bot) -> None:
    """Keep a free HTTPS tunnel (localhost.run via built-in ssh) alive for TMA full streaming."""
    global ACTIVE_API_URL
    ssh_bin = shutil.which("ssh")
    if not ssh_bin:
        logger.warning("ssh not found; TMA will run in fallback catalog mode")
        return

    while True:
        proc = None
        try:
            proc = await asyncio.create_subprocess_exec(
                ssh_bin,
                "-o", "StrictHostKeyChecking=no",
                "-o", "ServerAliveInterval=25",
                "-o", "ServerAliveCountMax=3",
                "-R", f"80:127.0.0.1:{API_PORT}",
                "nokey@localhost.run",
                "--", "--output", "json",
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )
            assert proc.stdout is not None
            while True:
                raw_line = await proc.stdout.readline()
                if not raw_line:
                    break
                line = raw_line.decode("utf-8", errors="ignore").strip()
                if line.startswith("{"):
                    try:
                        event = json.loads(line)
                        addr = event.get("data", {}).get("address") or event.get("address")
                        if addr:
                            new_url = f"https://{addr}"
                            if new_url != ACTIVE_API_URL:
                                ACTIVE_API_URL = new_url
                                logger.info(f"HTTPS TMA API tunnel live: {ACTIVE_API_URL}")
                                asyncio.create_task(publish_tunnel_to_gist(new_url))
                                await sync_menu_button(bot)
                    except json.JSONDecodeError:
                        pass
            await proc.wait()
        except asyncio.CancelledError:
            if proc and proc.returncode is None:
                proc.terminate()
            raise
        except Exception as e:
            logger.warning(f"Tunnel error: {e}")
        finally:
            if proc and proc.returncode is None:
                proc.terminate()

        await asyncio.sleep(3)


# ============================================
# Startup & Entrypoint
# ============================================
async def on_startup(bot: Bot):
    global BOT_USERNAME, BOT_SUPPORTS_INLINE

    me = await bot.get_me()
    BOT_USERNAME = me.username or ""
    BOT_SUPPORTS_INLINE = bool(me.supports_inline_queries)
    logger.info(f"Bot authorized: @{BOT_USERNAME} (inline={BOT_SUPPORTS_INLINE})")

    await sync_menu_button(bot)

    try:
        await bot.set_my_commands(
            [
                BotCommand(command="start", description="Открыть главное меню и Mini App"),
                BotCommand(command="search", description="Найти полный трек в чате"),
                BotCommand(command="chart", description="Свежий топ чарт"),
                BotCommand(command="help", description="Справка по командам"),
            ],
            scope=BotCommandScopeAllPrivateChats(),
        )
        await bot.set_my_commands(
            [
                BotCommand(command="search", description="Найти полный трек в группу"),
                BotCommand(command="m", description="Быстрый поиск трека"),
                BotCommand(command="chart", description="Топ чарт"),
                BotCommand(command="help", description="Как пользоваться в группе"),
            ],
            scope=BotCommandScopeAllGroupChats(),
        )
        logger.info("Bot commands registered for private and group chats")
    except Exception as e:
        logger.error(f"Failed to register commands: {e}")


async def main():
    global ACTIVE_PROXY, DIRECT_HTTP_OK

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    ACTIVE_PROXY = await resolve_telegram_proxy()
    DIRECT_HTTP_OK = await _can_reach_url("https://music.youtube.com", proxy=None, timeout_sec=3.0)
    logger.info(f"Direct media HTTP ok: {DIRECT_HTTP_OK}")

    session = AiohttpSession(proxy=ACTIVE_PROXY) if ACTIVE_PROXY else AiohttpSession()
    bot = Bot(
        token=BOT_TOKEN,
        session=session,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )

    runner = await start_api_server(bot)
    tunnel_task = asyncio.create_task(tunnel_watchdog(bot))

    # Give the SSH tunnel up to 5 seconds to register before initial menu button sync
    for _ in range(10):
        if ACTIVE_API_URL:
            break
        await asyncio.sleep(0.5)

    dp.startup.register(on_startup)
    try:
        await dp.start_polling(bot)
    finally:
        tunnel_task.cancel()
        try:
            await tunnel_task
        except asyncio.CancelledError:
            pass
        await runner.cleanup()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
