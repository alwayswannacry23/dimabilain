"""
Full-track music search, chart discovery, stream extraction, and MP3 download
powered by YouTube Music (ytmusicapi), Apple Music RU Charts, yt-dlp, and ffmpeg.
"""

import asyncio
import json
import logging
import re
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import aiohttp
import yt_dlp
from ytmusicapi import YTMusic

logger = logging.getLogger(__name__)

CACHE_DIR = Path(tempfile.gettempdir()) / "dimabilain_cache"
CACHE_DIR.mkdir(parents=True, exist_ok=True)
FILE_ID_CACHE_PATH = Path(__file__).parent / "track_cache.json"

# (queries_list, display_label)
PRESET_QUERIES: Dict[str, Tuple[List[str], str]] = {
    "bilan": (["Дима Билан"], "Дима Билан"),
    "rap": (["MACAN", "ICEGERGERT", "FRIENDLY THUG 52 NGG"], "Русский рэп"),
    "phonk": (["phonk", "drift phonk"], "Фонк"),
    "trap": (["Big Baby Tape", "OG Buda", "Playboi Carti"], "Трэп / Хип-хоп"),
    "electro": (["house music", "Fred again"], "Электроника"),
    "rock": (["Три дня дождя", "Кишлак"], "Альтернатива"),
}


def find_ffmpeg() -> Optional[str]:
    found = shutil.which("ffmpeg")
    if found:
        return found
    winget_glob = Path.home() / "AppData/Local/Microsoft/WinGet/Packages"
    if winget_glob.exists():
        for exe in winget_glob.glob("Gyan.FFmpeg*/*/bin/ffmpeg.exe"):
            return str(exe)
    return None


FFMPEG_PATH = find_ffmpeg()


def parse_duration_seconds(val: Any) -> int:
    if isinstance(val, (int, float)):
        return max(0, int(val))
    if isinstance(val, str) and ":" in val:
        parts = val.strip().split(":")
        try:
            if len(parts) == 2:
                return int(parts[0]) * 60 + int(parts[1])
            if len(parts) == 3:
                return int(parts[0]) * 3600 + int(parts[1]) * 60 + int(parts[2])
        except ValueError:
            return 0
    return 0


def format_duration(seconds: int) -> str:
    if not seconds or seconds <= 0:
        return "0:00"
    m, s = divmod(int(seconds), 60)
    h, m = divmod(m, 60)
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


def upscale_ytm_cover(url: str) -> str:
    if not url:
        return ""
    if "googleusercontent.com" in url or "ggpht.com" in url:
        return re.sub(r"w\d+-h\d+", "w544-h544", url)
    return url


def _item_to_track(item: dict) -> Optional[dict]:
    video_id = item.get("videoId")
    if not video_id:
        return None
    result_type = item.get("resultType", "")
    if result_type not in ("", "song", "video"):
        return None

    dur_sec = item.get("duration_seconds")
    if dur_sec is None:
        dur_sec = parse_duration_seconds(item.get("duration", ""))
    dur_sec = int(dur_sec or 0)

    if dur_sec > 900:
        return None

    artists = [a.get("name", "") for a in (item.get("artists") or []) if a.get("name")]
    title = item.get("title") or "Без названия"
    artist_str = ", ".join(artists)

    if not artist_str:
        # Try common fallbacks on video items or "Artist - Title" format
        if isinstance(item.get("author"), str):
            artist_str = item["author"]
        elif " - " in title:
            parts = title.split(" - ", 1)
            artist_str, title = parts[0].strip(), parts[1].strip()
        else:
            artist_str = "YouTube Music"

    album = (item.get("album") or {}).get("name", "") if isinstance(item.get("album"), dict) else ""
    thumbs = item.get("thumbnails") or []
    cover = upscale_ytm_cover(thumbs[-1].get("url", "") if thumbs else "")
    if not cover:
        cover = f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"

    return {
        "id": video_id,
        "title": title,
        "artist": artist_str,
        "album": album,
        "duration": dur_sec,
        "durationText": format_duration(dur_sec) if dur_sec else (item.get("duration") or ""),
        "cover": cover,
        "link": f"https://music.youtube.com/watch?v={video_id}",
        "source": "ytm",
    }


class MusicService:
    def __init__(self) -> None:
        # Default English locale ensures ytmusicapi parses Songs/Videos/Artists accurately
        self._ytm = YTMusic()
        self._chart_cache: Tuple[float, List[dict]] = (0.0, [])
        self._preset_cache: Dict[str, Tuple[float, List[dict]]] = {}
        self._search_cache: Dict[str, Tuple[float, List[dict]]] = {}
        self._resolve_cache: Dict[str, dict] = {}
        self._stream_cache: Dict[str, Tuple[float, dict]] = {}
        self._stream_locks: Dict[str, asyncio.Lock] = {}
        self._dl_locks: Dict[str, asyncio.Lock] = {}
        self._file_ids: Dict[str, str] = self._load_file_ids()

    def _load_file_ids(self) -> Dict[str, str]:
        try:
            if FILE_ID_CACHE_PATH.exists():
                return json.loads(FILE_ID_CACHE_PATH.read_text(encoding="utf-8"))
        except Exception as e:
            logger.warning(f"Failed to read track_cache.json: {e}")
        return {}

    def _save_file_ids(self) -> None:
        try:
            if len(self._file_ids) > 2000:
                keys = list(self._file_ids.keys())[-1500:]
                self._file_ids = {k: self._file_ids[k] for k in keys}
            FILE_ID_CACHE_PATH.write_text(
                json.dumps(self._file_ids, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception as e:
            logger.warning(f"Failed to save track_cache.json: {e}")

    def get_cached_file_id(self, video_id: str) -> Optional[str]:
        return self._file_ids.get(video_id)

    def save_cached_file_id(self, video_id: str, file_id: str) -> None:
        if video_id and file_id:
            self._file_ids[video_id] = file_id
            self._save_file_ids()

    def _sync_search(self, query: str, limit: int) -> List[dict]:
        seen: set[str] = set()
        results: List[dict] = []

        try:
            songs = self._ytm.search(query, filter="songs", limit=limit)
            for item in songs:
                track = _item_to_track(item)
                if track and track["id"] not in seen:
                    seen.add(track["id"])
                    results.append(track)
        except Exception as e:
            logger.warning(f"YTM songs search error for '{query}': {e}")

        if len(results) < 8:
            try:
                general = self._ytm.search(query, limit=limit)
                for item in general:
                    track = _item_to_track(item)
                    if track and track["id"] not in seen:
                        seen.add(track["id"])
                        results.append(track)
            except Exception as e:
                logger.warning(f"YTM general search error for '{query}': {e}")

        if len(results) < 5:
            try:
                videos = self._ytm.search(query, filter="videos", limit=15)
                for item in videos:
                    track = _item_to_track(item)
                    if track and track["id"] not in seen:
                        seen.add(track["id"])
                        results.append(track)
            except Exception as e:
                logger.warning(f"YTM videos search error for '{query}': {e}")

        if not results:
            try:
                opts = {
                    "quiet": True,
                    "no_warnings": True,
                    "extract_flat": True,
                    "skip_download": True,
                }
                with yt_dlp.YoutubeDL(opts) as ydl:
                    info = ydl.extract_info(f"ytsearch{min(limit, 12)}:{query}", download=False)
                for entry in (info or {}).get("entries", []):
                    vid = entry.get("id")
                    dur = int(entry.get("duration") or 0)
                    if not vid or vid in seen or dur > 900:
                        continue
                    seen.add(vid)
                    results.append({
                        "id": vid,
                        "title": entry.get("title") or query,
                        "artist": entry.get("uploader") or entry.get("channel") or "YouTube",
                        "album": "",
                        "duration": dur,
                        "durationText": format_duration(dur),
                        "cover": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
                        "link": f"https://music.youtube.com/watch?v={vid}",
                        "source": "yt",
                    })
            except Exception as e:
                logger.error(f"yt-dlp fallback search failed: {e}")

        return results[:limit]

    async def search(self, query: str, limit: int = 25) -> List[dict]:
        key = f"{query.strip().lower()}::{limit}"
        cached_at, cached_items = self._search_cache.get(key, (0.0, []))
        if cached_items and time.time() - cached_at < 600:
            return cached_items

        tracks = await asyncio.to_thread(self._sync_search, query.strip(), limit)
        if tracks:
            self._search_cache[key] = (time.time(), tracks)
        return tracks

    async def get_preset(self, preset: str, limit: int = 25) -> Tuple[str, List[dict]]:
        queries, label = PRESET_QUERIES.get(preset, (["хиты 2026"], "Подборка"))
        cached_at, cached_items = self._preset_cache.get(preset, (0.0, []))
        if cached_items and time.time() - cached_at < 900:
            return label, cached_items[:limit]

        if len(queries) == 1:
            tracks = await self.search(queries[0], limit=limit)
        else:
            batches = await asyncio.gather(*(self.search(q, limit=10) for q in queries))
            seen: set[str] = set()
            tracks = []
            max_len = max((len(b) for b in batches), default=0)
            for i in range(max_len):
                for batch in batches:
                    if i < len(batch):
                        t = batch[i]
                        if t["id"] not in seen:
                            seen.add(t["id"])
                            tracks.append(t)
                            if len(tracks) >= limit:
                                break
                if len(tracks) >= limit:
                    break

        if tracks:
            self._preset_cache[preset] = (time.time(), tracks)
        return label, tracks[:limit]

    async def _enrich_chart_entry(self, sem: asyncio.Semaphore, entry: dict) -> dict:
        artist = entry.get("artistName", "Unknown")
        title = entry.get("name", "Unknown")
        art = (entry.get("artworkUrl100") or "").replace("100x100bb", "544x544bb")
        q = f"{artist} - {title}"

        vid = ""
        dur = 0
        dur_text = ""

        async with sem:
            try:
                found = await self.search(q, limit=3)
                if found:
                    vid = found[0]["id"]
                    dur = found[0]["duration"]
                    dur_text = found[0]["durationText"]
                    self._resolve_cache[q.lower()] = found[0]
            except Exception:
                pass

        return {
            "id": vid,
            "query": q,
            "title": title,
            "artist": artist,
            "album": entry.get("collectionName", ""),
            "duration": dur,
            "durationText": dur_text,
            "cover": art,
            "link": f"https://music.youtube.com/watch?v={vid}" if vid else entry.get("url", ""),
            "source": "chart",
        }

    async def get_ru_chart(self, limit: int = 25, proxy: Optional[str] = None) -> List[dict]:
        cached_at, cached_items = self._chart_cache
        if cached_items and time.time() - cached_at < 1800:
            return cached_items[:limit]

        url = "https://rss.applemarketingtools.com/api/v2/ru/music/most-played/25/songs.json"
        raw_entries: List[dict] = []
        proxies_to_try = [None, proxy] if proxy else [None]

        for p in proxies_to_try:
            try:
                async with aiohttp.ClientSession() as session:
                    async with session.get(
                        url,
                        proxy=p,
                        timeout=aiohttp.ClientTimeout(total=8),
                    ) as resp:
                        if resp.status == 200:
                            payload = await resp.json()
                            raw_entries = payload.get("feed", {}).get("results", [])
                            break
            except Exception as e:
                logger.debug(f"Apple Music RU chart fetch error (proxy={p}): {e}")

        items: List[dict] = []
        if raw_entries:
            sem = asyncio.Semaphore(8)
            items = list(await asyncio.gather(*(self._enrich_chart_entry(sem, e) for e in raw_entries[:limit])))

        if not items:
            items = await self.search("новинки музыки 2026 хиты", limit=limit)

        if items:
            self._chart_cache = (time.time(), items)
        return items[:limit]

    async def resolve_track(self, video_id: str = "", query: str = "") -> Optional[dict]:
        if video_id and re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
            cached = self._stream_cache.get(video_id)
            if cached and cached[1].get("meta"):
                return cached[1]["meta"]

        if query:
            q_key = query.strip().lower()
            if q_key in self._resolve_cache:
                return self._resolve_cache[q_key]
            tracks = await self.search(query, limit=3)
            if tracks:
                self._resolve_cache[q_key] = tracks[0]
                return tracks[0]

        if video_id:
            return {"id": video_id}
        return None

    def _sync_extract_stream(self, video_id: str) -> Optional[dict]:
        opts = {
            "format": "bestaudio[ext=m4a]/bestaudio[acodec^=mp4a]/bestaudio/best",
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
        }
        url = f"https://music.youtube.com/watch?v={video_id}"
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
        if not info or not info.get("url"):
            return None
        return {
            "url": info["url"],
            "http_headers": info.get("http_headers") or {},
            "ext": info.get("ext") or "m4a",
            "filesize": info.get("filesize") or info.get("filesize_approx") or 0,
            "meta": {
                "id": video_id,
                "title": info.get("track") or info.get("title") or "Track",
                "artist": info.get("artist") or info.get("uploader") or "Unknown",
                "album": info.get("album") or "",
                "duration": int(info.get("duration") or 0),
                "cover": info.get("thumbnail") or f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
                "link": f"https://music.youtube.com/watch?v={video_id}",
            },
        }

    async def get_stream_info(self, video_id: str) -> Optional[dict]:
        if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id or ""):
            return None

        cached_at, cached = self._stream_cache.get(video_id, (0.0, {}))
        if cached and time.time() - cached_at < 2400:
            return cached

        lock = self._stream_locks.setdefault(video_id, asyncio.Lock())
        async with lock:
            cached_at, cached = self._stream_cache.get(video_id, (0.0, {}))
            if cached and time.time() - cached_at < 2400:
                return cached
            try:
                data = await asyncio.to_thread(self._sync_extract_stream, video_id)
            except Exception as e:
                logger.error(f"yt-dlp stream extraction failed for {video_id}: {e}")
                return None
            if data:
                self._stream_cache[video_id] = (time.time(), data)
            return data

    def _sync_download_mp3(self, video_id: str) -> Optional[Tuple[Path, dict]]:
        base_path = CACHE_DIR / f"{video_id}_{int(time.time() * 1000)}"
        out_tmpl = f"{base_path}.%(ext)s"
        mp3_path = Path(f"{base_path}.mp3")

        opts = {
            "format": "bestaudio[ext=m4a]/bestaudio/best",
            "quiet": True,
            "no_warnings": True,
            "outtmpl": out_tmpl,
            "max_filesize": 48 * 1024 * 1024,
        }
        url = f"https://music.youtube.com/watch?v={video_id}"
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            src_path = Path(ydl.prepare_filename(info))

        if not src_path.exists():
            return None

        dur = int(info.get("duration") or 0)
        if dur > 900:
            src_path.unlink(missing_ok=True)
            raise ValueError("Track exceeds 15 minute limit")

        final_path = src_path
        if src_path.suffix.lower() != ".mp3" and FFMPEG_PATH:
            import subprocess

            subprocess.run(
                [
                    FFMPEG_PATH,
                    "-y",
                    "-i",
                    str(src_path),
                    "-vn",
                    "-c:a",
                    "libmp3lame",
                    "-b:a",
                    "192k",
                    str(mp3_path),
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=True,
            )
            src_path.unlink(missing_ok=True)
            final_path = mp3_path

        if final_path.stat().st_size > 48 * 1024 * 1024:
            final_path.unlink(missing_ok=True)
            raise ValueError("File exceeds Telegram 50MB limit")

        meta = {
            "id": video_id,
            "title": info.get("track") or info.get("title") or "Track",
            "artist": info.get("artist") or info.get("uploader") or "Unknown",
            "album": info.get("album") or "",
            "duration": dur,
            "cover": info.get("thumbnail") or f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
            "link": f"https://music.youtube.com/watch?v={video_id}",
        }
        return final_path, meta

    async def download_full_mp3(self, video_id: str) -> Optional[Tuple[Path, dict]]:
        if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id or ""):
            return None
        lock = self._dl_locks.setdefault(video_id, asyncio.Lock())
        async with lock:
            return await asyncio.to_thread(self._sync_download_mp3, video_id)
