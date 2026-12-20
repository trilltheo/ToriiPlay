from __future__ import annotations

from collections import OrderedDict
import concurrent.futures
import importlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx


APP_DIR = (
    Path(sys.executable).resolve().parent
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parent
)
DATA_FILE = APP_DIR / "toriiplay_data.json"
LOCAL_MPV_DIR = APP_DIR / "bin" / "mpv"

# Sources ordered by current reliability
SOURCES_META = [
    {"id": "anilibria", "label": "AniLibria", "module": "anilibria", "default_multi": True},
    {"id": "animevost", "label": "AnimeVost", "module": "animevost", "default_multi": True},
    {"id": "yummy-anime", "label": "YummyAnime", "module": "yummy_anime", "default_multi": False},
    {"id": "hdrezka", "label": "HDRezka", "module": "hdrezka", "default_multi": False},
    {"id": "dreamcast", "label": "DreamCast", "module": "dreamcast", "default_multi": False},
    {"id": "animego", "label": "AnimeGO", "module": "animego", "default_multi": False},
    {"id": "anilibme", "label": "AniLib.me", "module": "anilibme", "default_multi": False},
    {"id": "sameband", "label": "SameBand", "module": "sameband", "default_multi": False},
]

SOURCE_MAP = {s["id"]: s for s in SOURCES_META}


def normalize_thumbnail(thumb: str | None, base_url: str | None) -> str:
    if not thumb:
        return ""
    thumb = str(thumb).strip()
    if thumb.startswith("http://") or thumb.startswith("https://"):
        return thumb
    if thumb.startswith("//"):
        return "https:" + thumb
    if thumb.startswith("/") and base_url:
        parsed = urlparse(base_url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        return urljoin(origin, thumb)
    return thumb


def extract_best_thumbnail(obj: Any, base_url: str | None, fallback_obj: Any = None) -> str:
    """Pick the highest-quality poster URL available (fixes 18x25 blur thumbnails in AniLibria)."""
    for candidate_obj in (obj, fallback_obj):
        if candidate_obj is None:
            continue
        data = getattr(candidate_obj, "data", None)
        if isinstance(data, dict):
            poster = data.get("poster")
            if isinstance(poster, dict):
                opt = poster.get("optimized") if isinstance(poster.get("optimized"), dict) else {}
                for url in (
                    opt.get("preview"),
                    poster.get("preview"),
                    opt.get("src"),
                    poster.get("src"),
                ):
                    if url:
                        return normalize_thumbnail(url, base_url)
        thumb = getattr(candidate_obj, "thumbnail", None)
        if thumb:
            return normalize_thumbnail(thumb, base_url)
    return ""


class ToriiPlayAPI:
    """Backend API for ToriiPlay."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._extractors: dict[str, Any] = {}
        # In-memory object cache keyed by token so JS can reference live anicli-api objects
        self._search_cache: dict[str, tuple[str, Any]] = {}
        self._anime_cache: dict[str, tuple[str, Any]] = {}
        self._episodes_cache: dict[str, tuple[str, list[Any]]] = {}
        self._sources_cache: dict[str, tuple[str, list[Any]]] = {}
        self._poster_cache: OrderedDict[str, bytes] = OrderedDict()
        self._poster_http = httpx.Client(
            timeout=10.0,
            follow_redirects=True,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
        )
        self._state = self._load_state()
        self._mpv_path = self._find_mpv()

    def _find_mpv(self) -> str | None:
        # 1. Local portable install inside app folder
        local_exe = LOCAL_MPV_DIR / "mpv.exe"
        if local_exe.is_file():
            return str(local_exe)
        # 2. PATH
        for name in ("mpv", "mpv.exe", "mpv.com"):
            found = shutil.which(name)
            if found:
                return found
        # 3. Common Windows locations
        home = Path.home()
        local_app = Path(os.environ.get("LOCALAPPDATA", ""))
        candidates = [
            home / "scoop" / "shims" / "mpv.exe",
            home / "scoop" / "shims" / "mpv.com",
            local_app / "Microsoft" / "WinGet" / "Links" / "mpv.exe",
            Path(r"C:\Program Files\mpv\mpv.exe"),
        ]
        for c in candidates:
            if c.is_file():
                return str(c)
        return None

    def refresh_mpv(self) -> dict[str, Any]:
        self._mpv_path = self._find_mpv()
        return {"has_mpv": bool(self._mpv_path), "mpv_path": self._mpv_path or ""}

    def install_mpv(self, progress_cb: Any = None) -> dict[str, Any]:
        """Download and install portable MPV directly in-app (no browser, no admin needed)."""
        def report(pct: int, msg: str) -> None:
            if progress_cb:
                try:
                    progress_cb(pct, msg)
                except Exception:
                    pass

        archive_path: Path | None = None
        try:
            report(2, "Поиск последней версии MPV на GitHub...")
            api_url = "https://api.github.com/repos/shinchiro/mpv-winbuild-cmake/releases/latest"
            resp = httpx.get(
                api_url,
                timeout=20.0,
                follow_redirects=True,
                headers={"User-Agent": "ToriiPlay/1.0"},
            )
            resp.raise_for_status()
            rel = resp.json()

            asset = None
            for a in rel.get("assets", []):
                name = a.get("name", "")
                if (
                    name.startswith("mpv-x86_64-")
                    and name.endswith(".7z")
                    and "-v3-" not in name
                    and "dev" not in name
                ):
                    asset = a
                    break
            if not asset:
                for a in rel.get("assets", []):
                    name = a.get("name", "")
                    if name.startswith("mpv-x86_64") and name.endswith(".7z") and "dev" not in name:
                        asset = a
                        break
            if not asset:
                return {"ok": False, "error": "Не найден релиз MPV для Windows x64."}

            dl_url = asset["browser_download_url"]
            total_bytes = int(asset.get("size") or 0)
            archive_path = Path(tempfile.gettempdir()) / f"toriiplay_{asset['name']}"

            report(5, f"Скачивание {asset['name']}...")
            downloaded = 0
            with httpx.stream(
                "GET",
                dl_url,
                timeout=120.0,
                follow_redirects=True,
                headers={"User-Agent": "ToriiPlay/1.0"},
            ) as stream:
                stream.raise_for_status()
                if not total_bytes:
                    total_bytes = int(stream.headers.get("content-length") or 0)
                with open(archive_path, "wb") as f:
                    for chunk in stream.iter_bytes(chunk_size=131072):
                        if not chunk:
                            continue
                        f.write(chunk)
                        downloaded += len(chunk)
                        if total_bytes > 0:
                            pct = 5 + int((downloaded / total_bytes) * 78)
                            mb_done = downloaded / 1048576
                            mb_tot = total_bytes / 1048576
                            report(pct, f"Скачивание MPV: {mb_done:.1f} / {mb_tot:.1f} МБ")

            report(86, "Распаковка MPV...")
            LOCAL_MPV_DIR.mkdir(parents=True, exist_ok=True)
            extracted = False
            creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0

            # Try built-in Windows tar.exe (bsdtar supports .7z) first, then 7z.exe
            tar_exe = shutil.which("tar")
            seven_z = shutil.which("7z")
            if tar_exe:
                r = subprocess.run(
                    [tar_exe, "-xf", str(archive_path), "-C", str(LOCAL_MPV_DIR)],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    creationflags=creationflags,
                )
                extracted = r.returncode == 0
            if not extracted and seven_z:
                r = subprocess.run(
                    [seven_z, "x", str(archive_path), f"-o{LOCAL_MPV_DIR}", "-y"],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    creationflags=creationflags,
                )
                extracted = r.returncode == 0

            # Fallback to winget if archive extraction failed on older Windows
            if not extracted:
                winget = shutil.which("winget")
                if winget:
                    report(90, "Установка MPV через winget...")
                    subprocess.run(
                        [
                            winget,
                            "install",
                            "--id",
                            "shinchiro.mpv",
                            "-e",
                            "--silent",
                            "--accept-source-agreements",
                            "--accept-package-agreements",
                        ],
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        creationflags=creationflags,
                    )

            # Locate mpv.exe (in case archive unpacked into a nested subfolder)
            exe_path = LOCAL_MPV_DIR / "mpv.exe"
            if not exe_path.is_file():
                for found in LOCAL_MPV_DIR.rglob("mpv.exe"):
                    exe_path = found
                    break

            if exe_path.is_file():
                self._mpv_path = str(exe_path)
            else:
                self._mpv_path = self._find_mpv()

            if self._mpv_path:
                report(100, "MPV успешно установлен!")
                return {"ok": True, "mpv_path": self._mpv_path}
            return {"ok": False, "error": "Архив скачан, но mpv.exe не найден после распаковки."}
        except Exception as e:
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}
        finally:
            if archive_path and archive_path.exists():
                try:
                    archive_path.unlink()
                except Exception:
                    pass

    def fetch_poster_bytes(self, url: str) -> bytes | None:
        if not url:
            return None
        with self._lock:
            cached = self._poster_cache.get(url)
            if cached is not None:
                self._poster_cache.move_to_end(url)
                return cached
        try:
            resp = self._poster_http.get(url)
            if resp.status_code == 200 and resp.content:
                data = resp.content
                with self._lock:
                    self._poster_cache[url] = data
                    self._poster_cache.move_to_end(url)
                    while len(self._poster_cache) > 48:
                        self._poster_cache.popitem(last=False)
                return data
        except Exception:
            pass
        return None

    # ---------------- Persistence ----------------

    def _load_state(self) -> dict[str, Any]:
        if DATA_FILE.exists():
            try:
                return json.loads(DATA_FILE.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {
            "favorites": [],
            "history": [],
            "watched": {},
            "settings": {
                "player_mode": "mpv",
                "default_source": "all",
                "default_quality": "Авто",
            },
        }

    def get_settings(self) -> dict[str, Any]:
        defaults = {
            "player_mode": "mpv",
            "default_source": "all",
            "default_quality": "Авто",
        }
        stored = self._state.get("settings") or {}
        return {**defaults, **stored}

    def save_settings(self, **kwargs: Any) -> dict[str, Any]:
        cur = self.get_settings()
        cur.update(kwargs)
        self._state["settings"] = cur
        self._save_state()
        return cur

    def _save_state(self) -> None:
        try:
            DATA_FILE.write_text(
                json.dumps(self._state, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass

    # ---------------- Extractor helpers ----------------

    def _get_extractor(self, source_id: str) -> Any:
        with self._lock:
            if source_id in self._extractors:
                return self._extractors[source_id]
        meta = SOURCE_MAP.get(source_id)
        if not meta:
            raise ValueError(f"Unknown source: {source_id}")
        mod = importlib.import_module(f"anicli_api.source.{meta['module']}")
        ext = mod.Extractor()
        if hasattr(ext, "http") and ext.http is not None:
            ext.http.timeout = 15.0
        with self._lock:
            self._extractors[source_id] = ext
        return ext

    def _base_url(self, ext: Any) -> str:
        return str(getattr(ext, "BASE_URL", "") or "")

    # ---------------- Public API for JS ----------------

    def get_config(self) -> dict[str, Any]:
        return {
            "sources": SOURCES_META,
            "has_mpv": bool(self._mpv_path),
            "mpv_path": self._mpv_path or "",
        }

    def get_state(self) -> dict[str, Any]:
        return {
            "favorites": self._state.get("favorites", []),
            "history": self._state.get("history", [])[:30],
            "watched": self._state.get("watched", {}),
        }

    def get_ongoing(self, source_id: str = "anilibria") -> dict[str, Any]:
        try:
            ext = self._get_extractor(source_id)
            base_url = self._base_url(ext)
            items = ext.ongoing()
            results = []
            for item in items[:30]:
                token = str(uuid.uuid4())
                with self._lock:
                    self._search_cache[token] = (source_id, item)
                results.append(
                    {
                        "token": token,
                        "source_id": source_id,
                        "source_label": SOURCE_MAP[source_id]["label"],
                        "title": getattr(item, "title", "Без названия"),
                        "thumbnail": extract_best_thumbnail(item, base_url),
                        "url": getattr(item, "url", ""),
                        "episode": getattr(item, "episode", None),
                    }
                )
            return {"ok": True, "items": results}
        except Exception as e:
            return {"ok": False, "error": f"{type(e).__name__}: {e}", "items": []}

    def _search_single(self, source_id: str, query: str) -> tuple[list[dict[str, Any]], str | None]:
        try:
            ext = self._get_extractor(source_id)
            base_url = self._base_url(ext)
            raw_items = ext.search(query)
            items = []
            for item in raw_items[:20]:
                token = str(uuid.uuid4())
                with self._lock:
                    self._search_cache[token] = (source_id, item)
                items.append(
                    {
                        "token": token,
                        "source_id": source_id,
                        "source_label": SOURCE_MAP[source_id]["label"],
                        "title": getattr(item, "title", "Без названия"),
                        "thumbnail": extract_best_thumbnail(item, base_url),
                        "url": getattr(item, "url", ""),
                    }
                )
            return items, None
        except Exception as e:
            return [], f"{SOURCE_MAP[source_id]['label']}: {type(e).__name__}: {e}"

    def search(self, query: str, source_id: str = "all") -> dict[str, Any]:
        query = (query or "").strip()
        if not query:
            return {"ok": True, "items": [], "errors": []}

        if source_id == "all":
            target_sources = [s["id"] for s in SOURCES_META if s["default_multi"]]
        else:
            target_sources = [source_id]

        all_items: list[dict[str, Any]] = []
        errors: list[str] = []

        with concurrent.futures.ThreadPoolExecutor(max_workers=len(target_sources)) as pool:
            futures = {
                pool.submit(self._search_single, sid, query): sid for sid in target_sources
            }
            for fut in concurrent.futures.as_completed(futures):
                items, err = fut.result()
                all_items.extend(items)
                if err:
                    errors.append(err)

        return {"ok": True, "items": all_items, "errors": errors}

    def get_anime_details(self, token: str) -> dict[str, Any]:
        with self._lock:
            entry = self._search_cache.get(token)
        if not entry:
            return {"ok": False, "error": "Элемент устарел, повторите поиск."}

        source_id, search_obj = entry
        try:
            ext = self._get_extractor(source_id)
            base_url = self._base_url(ext)
            anime = search_obj.get_anime()
            episodes = anime.get_episodes()

            anime_token = str(uuid.uuid4())
            with self._lock:
                self._anime_cache[anime_token] = (source_id, anime)
                self._episodes_cache[anime_token] = (source_id, list(episodes))

            ep_list = []
            for idx, ep in enumerate(episodes):
                ordinal = getattr(ep, "ordinal", idx + 1)
                ep_title = getattr(ep, "title", "") or ""
                if ep_title.lower() == "episode":
                    ep_title = ""
                ep_list.append(
                    {
                        "index": idx,
                        "ordinal": str(ordinal),
                        "title": ep_title,
                    }
                )

            thumb = extract_best_thumbnail(anime, base_url, fallback_obj=search_obj)
            title = getattr(anime, "title", "") or getattr(search_obj, "title", "Без названия")
            description = getattr(anime, "description", "") or ""
            anime_key = f"{source_id}:{title}"

            return {
                "ok": True,
                "anime": {
                    "anime_token": anime_token,
                    "anime_key": anime_key,
                    "source_id": source_id,
                    "source_label": SOURCE_MAP[source_id]["label"],
                    "title": title,
                    "thumbnail": thumb,
                    "description": description,
                    "episodes": ep_list,
                    "watched": self._state.get("watched", {}).get(anime_key, []),
                },
            }
        except Exception as e:
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    def open_saved_anime(self, source_id: str, title: str) -> dict[str, Any]:
        """Re-search a saved favorite/history anime and open its details."""
        res = self.search(title, source_id=source_id)
        items = res.get("items", [])
        if not items:
            return {"ok": False, "error": f"Не удалось найти «{title}» в {source_id}."}
        # Prefer exact title match
        best = items[0]
        for it in items:
            if it["title"].strip().lower() == title.strip().lower():
                best = it
                break
        return self.get_anime_details(best["token"])

    def get_episode_sources(self, anime_token: str, ep_index: int) -> dict[str, Any]:
        with self._lock:
            entry = self._episodes_cache.get(anime_token)
        if not entry:
            return {"ok": False, "error": "Список серий устарел."}
        source_id, episodes = entry
        if ep_index < 0 or ep_index >= len(episodes):
            return {"ok": False, "error": "Неверный номер серии."}

        try:
            ep = episodes[ep_index]
            sources = ep.get_sources()
            sources_token = str(uuid.uuid4())
            with self._lock:
                self._sources_cache[sources_token] = (source_id, list(sources))

            src_list = []
            for idx, src in enumerate(sources):
                src_list.append(
                    {
                        "index": idx,
                        "title": getattr(src, "title", None) or f"Плеер {idx + 1}",
                        "url": getattr(src, "url", ""),
                    }
                )
            return {"ok": True, "sources_token": sources_token, "sources": src_list}
        except Exception as e:
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    def get_source_videos(self, sources_token: str, src_index: int) -> dict[str, Any]:
        with self._lock:
            entry = self._sources_cache.get(sources_token)
        if not entry:
            return {"ok": False, "error": "Источники устарели."}
        _, sources = entry
        if src_index < 0 or src_index >= len(sources):
            return {"ok": False, "error": "Неверный индекс озвучки."}

        try:
            videos = sources[src_index].get_videos()
            vid_list = []
            for v in videos:
                headers = getattr(v, "headers", None) or {}
                if not isinstance(headers, dict):
                    headers = dict(headers)
                vid_list.append(
                    {
                        "quality": int(getattr(v, "quality", 0) or 0),
                        "type": str(getattr(v, "type", "") or ""),
                        "url": str(getattr(v, "url", "") or ""),
                        "headers": headers,
                    }
                )
            # Sort highest quality first
            vid_list.sort(key=lambda x: x["quality"], reverse=True)
            return {"ok": True, "videos": vid_list}
        except Exception as e:
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    def play_in_mpv(
        self,
        url: str,
        title: str = "ToriiPlay",
        headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        if not self._mpv_path:
            return {"ok": False, "error": "Плеер mpv не найден в PATH."}
        if not url:
            return {"ok": False, "error": "Пустая ссылка на видео."}

        cmd = [
            self._mpv_path,
            f"--force-media-title={title}",
            "--save-position-on-quit",
        ]
        if headers:
            hdr_parts = []
            for k, v in headers.items():
                if k.lower() == "user-agent":
                    cmd.append(f"--user-agent={v}")
                elif k.lower() == "referer":
                    cmd.append(f"--referrer={v}")
                else:
                    hdr_parts.append(f"{k}: {v}")
            if hdr_parts:
                cmd.append("--http-header-fields=" + ",".join(hdr_parts))
        cmd.append(url)

        try:
            creationflags = 0
            if os.name == "nt":
                creationflags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
            subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=creationflags,
            )
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": f"Не удалось запустить mpv: {e}"}

    def play_playlist_in_mpv(
        self,
        anime_token: str,
        anime_title: str,
        start_index: int,
        end_index: int,
        preferred_quality: int | None = None,
        preferred_voice: str | None = None,
        progress_cb: Any = None,
    ) -> dict[str, Any]:
        """Resolve a range of episodes in parallel and launch them as a single M3U playlist in mpv."""
        if not self._mpv_path:
            return {"ok": False, "error": "Плеер mpv не найден в PATH."}

        with self._lock:
            entry = self._episodes_cache.get(anime_token)
        if not entry:
            return {"ok": False, "error": "Список серий устарел."}

        _, episodes = entry
        total_eps = len(episodes)
        if total_eps == 0:
            return {"ok": False, "error": "Нет серий для воспроизведения."}

        start_index = max(0, min(start_index, total_eps - 1))
        end_index = max(start_index, min(end_index, total_eps - 1))
        indices = list(range(start_index, end_index + 1))
        total_target = len(indices)

        resolved: dict[int, tuple[str, str, dict[str, str]]] = {}
        done_count = 0
        count_lock = threading.Lock()

        def resolve_one(idx: int) -> None:
            nonlocal done_count
            ep = episodes[idx]
            ordinal = str(getattr(ep, "ordinal", idx + 1))
            try:
                sources = ep.get_sources()
                if not sources:
                    return
                chosen_src = sources[0]
                if preferred_voice:
                    for s in sources:
                        if (getattr(s, "title", "") or "").strip().lower() == preferred_voice.strip().lower():
                            chosen_src = s
                            break
                videos = chosen_src.get_videos()
                if not videos:
                    return
                videos_sorted = sorted(
                    videos, key=lambda v: int(getattr(v, "quality", 0) or 0), reverse=True
                )
                chosen_vid = videos_sorted[0]
                if preferred_quality:
                    for v in videos_sorted:
                        if int(getattr(v, "quality", 0) or 0) == preferred_quality:
                            chosen_vid = v
                            break
                url = str(getattr(chosen_vid, "url", "") or "")
                hdrs = getattr(chosen_vid, "headers", None) or {}
                if not isinstance(hdrs, dict):
                    hdrs = dict(hdrs)
                if url:
                    resolved[idx] = (ordinal, url, hdrs)
            except Exception:
                pass
            finally:
                with count_lock:
                    done_count += 1
                    cur = done_count
                if progress_cb:
                    try:
                        progress_cb(cur, total_target)
                    except Exception:
                        pass

        with concurrent.futures.ThreadPoolExecutor(max_workers=min(6, total_target)) as pool:
            futs = [pool.submit(resolve_one, idx) for idx in indices]
            for f in futs:
                f.result()

        ordered_items = [resolved[i] for i in indices if i in resolved]
        if not ordered_items:
            return {"ok": False, "error": "Не удалось получить ссылки ни на одну серию."}

        # Write temporary UTF-8 M3U8 playlist
        m3u_lines = ["#EXTM3U"]
        common_headers: dict[str, str] = {}
        for ordinal, url, hdrs in ordered_items:
            if not common_headers and hdrs:
                common_headers = hdrs
            m3u_lines.append(f"#EXTINF:-1,{anime_title} — Серия {ordinal}")
            m3u_lines.append(url)

        playlist_path = Path(tempfile.gettempdir()) / f"toriiplay_playlist_{uuid.uuid4().hex[:8]}.m3u8"
        playlist_path.write_text("\n".join(m3u_lines) + "\n", encoding="utf-8")

        cmd = [
            self._mpv_path,
            "--save-position-on-quit",
            "--force-window=immediate",
            f"--playlist={playlist_path}",
        ]
        if common_headers:
            hdr_parts = []
            for k, v in common_headers.items():
                if k.lower() == "user-agent":
                    cmd.append(f"--user-agent={v}")
                elif k.lower() == "referer":
                    cmd.append(f"--referrer={v}")
                else:
                    hdr_parts.append(f"{k}: {v}")
            if hdr_parts:
                cmd.append("--http-header-fields=" + ",".join(hdr_parts))

        try:
            creationflags = 0
            if os.name == "nt":
                creationflags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
            subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=creationflags,
            )
            return {
                "ok": True,
                "count": len(ordered_items),
                "total": total_target,
                "first_ordinal": ordered_items[0][0],
            }
        except Exception as e:
            return {"ok": False, "error": f"Не удалось запустить mpv: {e}"}

    def mark_watched(
        self,
        anime_key: str,
        source_id: str,
        source_label: str,
        title: str,
        thumbnail: str,
        ep_ordinal: str,
    ) -> dict[str, Any]:
        watched = self._state.setdefault("watched", {})
        ep_list = watched.setdefault(anime_key, [])
        if ep_ordinal not in ep_list:
            ep_list.append(ep_ordinal)

        # Update history (move to top)
        history = self._state.setdefault("history", [])
        history = [h for h in history if h.get("anime_key") != anime_key]
        history.insert(
            0,
            {
                "anime_key": anime_key,
                "source_id": source_id,
                "source_label": source_label,
                "title": title,
                "thumbnail": thumbnail,
                "last_episode": ep_ordinal,
                "updated_at": int(time.time()),
            },
        )
        self._state["history"] = history[:40]
        self._save_state()
        return {"ok": True, "watched": ep_list}

    def toggle_favorite(
        self,
        anime_key: str,
        source_id: str,
        source_label: str,
        title: str,
        thumbnail: str,
    ) -> dict[str, Any]:
        favs = self._state.setdefault("favorites", [])
        exists = any(f.get("anime_key") == anime_key for f in favs)
        if exists:
            favs = [f for f in favs if f.get("anime_key") != anime_key]
            is_fav = False
        else:
            favs.insert(
                0,
                {
                    "anime_key": anime_key,
                    "source_id": source_id,
                    "source_label": source_label,
                    "title": title,
                    "thumbnail": thumbnail,
                },
            )
            is_fav = True
        self._state["favorites"] = favs
        self._save_state()
        return {"ok": True, "is_favorite": is_fav, "favorites": favs}
