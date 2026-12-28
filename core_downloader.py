"""Core YouTube downloader engine powered by yt-dlp and ffmpeg."""

import os
import re
import ssl
import sys
import glob
import json
import shutil
import subprocess
import http.client
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, List, Optional
import yt_dlp

APP_DIR = (
    os.path.dirname(os.path.abspath(sys.executable))
    if getattr(sys, "frozen", False)
    else os.path.dirname(os.path.abspath(__file__))
)
def _get_default_download_dir() -> str:
    """Resolve the user's system Downloads folder (with Windows Known Folder support)."""
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            class _GUID(ctypes.Structure):
                _fields_ = [
                    ("Data1", wintypes.DWORD),
                    ("Data2", wintypes.WORD),
                    ("Data3", wintypes.WORD),
                    ("Data4", wintypes.BYTE * 8),
                ]

            fid = _GUID(
                0x374DE290, 0x123F, 0x4565,
                (ctypes.c_ubyte * 8)(0x91, 0x64, 0x39, 0xC4, 0x92, 0x5E, 0x46, 0x7B),
            )
            ctypes.windll.ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
            path_ptr = ctypes.c_void_p()
            hr = ctypes.windll.shell32.SHGetKnownFolderPath(
                ctypes.byref(fid), 0, None, ctypes.byref(path_ptr)
            )
            try:
                if hr == 0 and path_ptr.value:
                    return os.path.normpath(ctypes.wstring_at(path_ptr.value))
            finally:
                if path_ptr.value:
                    ctypes.windll.ole32.CoTaskMemFree(path_ptr)
        except Exception:
            pass
    return os.path.normpath(os.path.join(os.path.expanduser("~"), "Downloads"))


DEFAULT_DOWNLOAD_DIR = _get_default_download_dir()
DEFAULT_COOKIE_FILE = os.path.join(APP_DIR, "cookies.txt")

_PRESET_DEFS = (
    ("best_audio_original", "Original Source Stream (Best Quality Untouched)", "Direct original audio stream (M4A/AAC or Opus), zero re-encoding.", "original", None, None, True),
    ("wav_lossless", "Lossless WAV (Uncompressed PCM Audio)", "Uncompressed 16/24-bit PCM WAV with zero loss of fidelity.", "wav", "wav", None, True),
    ("flac_lossless", "Lossless FLAC (Highest Studio Compression)", "Lossless FLAC container with bit-perfect audio reproduction.", "flac", "flac", "0", True),
    ("mp3_320", "MP3 (320 kbps Maximum Quality CBR/V0)", "Universal compatibility at maximum MP3 bitrate.", "mp3", "mp3", "0", False),
    ("m4a_aac", "M4A (Apple AAC High Quality)", "Apple-compatible AAC audio stream.", "m4a", "m4a", None, False),
    ("opus_native", "OPUS (High-Efficiency Native YouTube Stream)", "Modern Opus codec direct extract.", "opus", "opus", None, True),
)
AUDIO_PRESETS: List[Dict[str, Any]] = [
    {
        "id": pid, "name": name, "description": desc,
        "ext": ext, "codec": codec, "quality": qual, "lossless": lossless,
    }
    for pid, name, desc, ext, codec, qual, lossless in _PRESET_DEFS
]
AUDIO_PRESET_MAP: Dict[str, Dict[str, Any]] = {p["id"]: p for p in AUDIO_PRESETS}


class DownloadPaused(Exception):
    """Raised internally to pause an active download while preserving .part files."""


class DownloadCancelled(Exception):
    """Raised internally when a user cancels an active download."""


def _find_tool(name: str) -> Optional[str]:
    """Locate a CLI binary inside PyInstaller bundle, next to app, or on PATH."""
    exe_name = f"{name}.exe" if sys.platform == "win32" else name
    meipass = getattr(sys, "_MEIPASS", None)
    for base_dir in (meipass, APP_DIR):
        if base_dir:
            cand = os.path.join(base_dir, exe_name)
            if os.path.isfile(cand):
                return cand
    return shutil.which(name)


def find_ffmpeg() -> Optional[str]:
    """Locate ffmpeg inside PyInstaller bundle, next to app, or on system PATH."""
    return _find_tool("ffmpeg")


def find_ffprobe() -> Optional[str]:
    """Locate ffprobe inside PyInstaller bundle, next to app, or on system PATH."""
    return _find_tool("ffprobe")


def format_bytes(size_bytes: Optional[int]) -> str:
    if not size_bytes or size_bytes <= 0:
        return "Unknown size"
    size = float(size_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024.0:
            return f"{size:.2f} {unit}"
        size /= 1024.0
    return f"{size:.2f} TB"


def format_duration(seconds: Optional[int]) -> str:
    if not seconds:
        return "Unknown"
    h, rem = divmod(int(seconds), 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def resolve_filepath(path_str: Optional[str], fallback_dir: str = DEFAULT_DOWNLOAD_DIR) -> Optional[str]:
    """Resolve downloaded filepath across Windows character sanitization and video IDs."""
    if not path_str:
        return None
    clean = path_str.strip("\"'")
    norm = os.path.normpath(clean)
    subs = (("|", "｜"), ("｜", "|"), ("|", "_"), (":", "_"), ("?", "_"))

    candidates = [norm] + [norm.replace(a, b) for a, b in subs]
    base = os.path.basename(clean)
    candidates.append(os.path.join(fallback_dir, base))
    candidates.extend(os.path.join(fallback_dir, base.replace(a, b)) for a, b in subs[:3])

    for cand in candidates:
        if os.path.exists(cand):
            return os.path.abspath(cand)

    match = re.search(r"\[([a-zA-Z0-9_-]{6,32})\]", clean)
    if match and os.path.isdir(fallback_dir):
        vid_id = match.group(1)
        for fname in os.listdir(fallback_dir):
            if vid_id in fname and not fname.endswith((".part", ".ytdl")):
                return os.path.abspath(os.path.join(fallback_dir, fname))
    return None


class _IPv4HTTPHandler(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(http.client.HTTPConnection, req, source_address=("0.0.0.0", 0))


class _IPv4HTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(
            http.client.HTTPSConnection,
            req,
            context=self._context,
            source_address=("0.0.0.0", 0),
        )


_IPV4_OPENER = urllib.request.build_opener(
    _IPv4HTTPHandler(),
    _IPv4HTTPSHandler(context=ssl._create_unverified_context()),
)


def open_url(url: str, timeout: int = 10, headers: Optional[Dict[str, str]] = None):
    """Open URL preferring IPv4 to avoid Windows IPv6 socket stalls."""
    req_headers = {"User-Agent": "Mozilla/5.0"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers)
    return _IPV4_OPENER.open(req, timeout=timeout)


def resolve_pinterest_url(url: str) -> str:
    """Expand short pin.it links to canonical pinterest.com pin URLs."""
    try:
        parsed = urllib.parse.urlparse(url)
        host = (parsed.netloc or "").lower()
        if host == "pin.it" or host.endswith(".pin.it"):
            with open_url(url, timeout=8) as resp:
                final_url = resp.geturl() or url
                if "pinterest." in final_url.lower() and "/pin/" in final_url.lower():
                    return final_url
                body = resp.read(65536).decode("utf-8", errors="ignore")
                m = re.search(r'https?://(?:[^/"\']+\.)?pinterest\.[^/"\']+/pin/[^"\'\s<>]+', body)
                if m:
                    return m.group(0)
                return final_url
    except Exception:
        pass
    return url


def resolve_instagram_url(url: str) -> str:
    """Expand Instagram share links (/share/...) and instagr.am short links to canonical post/reel URLs."""
    try:
        parsed = urllib.parse.urlparse(url)
        host = (parsed.netloc or "").lower()
        path = (parsed.path or "").lower()
        if host in ("instagr.am", "www.instagr.am") or ("instagram.com" in host and "/share/" in path):
            with open_url(url, timeout=8) as resp:
                final_url = resp.geturl() or url
                if re.search(r"instagram\.com/(?:[^/]+/)?(?:p|tv|reels?)/", final_url, re.I):
                    return final_url
                body = resp.read(65536).decode("utf-8", errors="ignore")
                m = re.search(
                    r'https?://(?:www\.)?instagram\.com/(?:[^/"\']+/)?(?:p|tv|reels?)/[A-Za-z0-9_-]+/?',
                    body,
                )
                if m:
                    return m.group(0)
                return final_url
    except Exception:
        pass
    return url


def _sanitize_filename(name: str, fallback: str = "media") -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", (name or "").strip())
    cleaned = cleaned.rstrip(". ").strip()
    return (cleaned[:120] or fallback)


def format_yt_error(err: Exception) -> str:
    msg = str(err)
    bot_markers = (
        "Failed to extract any player response",
        "The page needs to be reloaded",
        "confirm you’re not a bot",
        "confirm you're not a bot",
    )
    if any(m in msg for m in bot_markers):
        return (
            "YouTube Bot Verification Triggered.\n"
            "Export cookies.txt with 'Get cookies.txt LOCALLY' and select it under "
            "Settings -> Cookies File (or place cookies.txt next to the app)."
        )
    if "Could not copy Chrome cookie database" in msg:
        return "Chrome locks its cookies while running. Close all Chrome windows or use a cookies.txt file."
    if "Sign in to confirm your age" in msg:
        return "Age-restricted video: provide cookies.txt from a verified account."
    ig_auth_markers = (
        "empty media response",
        "redirected to the login page",
        "You need to log in",
        "Restricted Video",
        "rate-limit for accessing posts anonymously",
    )
    if any(m.lower() in msg.lower() for m in ig_auth_markers):
        return (
            f"{msg}\n\n"
            "Tip: Instagram may require login for this post or carousel. "
            "Provide cookies.txt or select Browser Cookies in Settings."
        )
    return msg


def get_base_ydl_opts(cookiefile: Optional[str] = None, browser: Optional[str] = None) -> Dict[str, Any]:
    opts: Dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "nocheckcertificate": True,
        "ignoreerrors": False,
        "logtostderr": False,
        "js_runtimes": {"node": {}, "deno": {}},
        "remote_components": {"ejs:github"},
        "source_address": "0.0.0.0",
        "socket_timeout": 15,
        "buffersize": 1024 * 1024,
        "retries": 10,
        "fragment_retries": 10,
        "extractor_retries": 2,
        "continuedl": True,
        "concurrent_fragment_downloads": 8,
    }
    ffmpeg_path = find_ffmpeg()
    if ffmpeg_path:
        ffmpeg_dir = os.path.dirname(ffmpeg_path)
        opts["ffmpeg_location"] = ffmpeg_dir
        if ffmpeg_dir not in os.environ.get("PATH", ""):
            os.environ["PATH"] = ffmpeg_dir + os.pathsep + os.environ.get("PATH", "")

    effective_cookie = cookiefile or (DEFAULT_COOKIE_FILE if os.path.exists(DEFAULT_COOKIE_FILE) else None)
    if effective_cookie and os.path.exists(effective_cookie):
        opts["cookiefile"] = effective_cookie
    elif browser and browser.lower() != "none":
        opts["cookiesfrombrowser"] = (browser.lower(),)
    return opts


def calculate_format_size(f: Dict[str, Any], duration: Optional[int]) -> int:
    if not isinstance(f, dict):
        return 0
    fs = f.get("filesize") or f.get("filesize_approx")
    if fs and fs > 0:
        return int(fs)
    tbr = f.get("tbr") or ((f.get("vbr") or 0) + (f.get("abr") or 0))
    return int((tbr * 1000 / 8) * duration) if (tbr and duration and duration > 0) else 0


def _extract_image_streams(info: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Collect deduplicated image/thumbnail options ordered largest-first."""
    raw_thumbs = list(info.get("thumbnails") or [])
    if not raw_thumbs and info.get("thumbnail"):
        raw_thumbs = [{"url": info["thumbnail"]}]

    seen_urls: set[str] = set()
    items: List[Dict[str, Any]] = []
    for t in raw_thumbs:
        if not isinstance(t, dict):
            continue
        t_url = t.get("url")
        if not t_url or t_url in seen_urls:
            continue
        seen_urls.add(t_url)
        w, h = int(t.get("width") or 0), int(t.get("height") or 0)
        ext = os.path.splitext(urllib.parse.urlparse(t_url).path)[1].lstrip(".").lower()
        if ext not in ("jpg", "jpeg", "png", "webp", "gif"):
            ext = "jpg"
        items.append({
            "url": t_url,
            "width": w,
            "height": h,
            "ext": ext,
            "area": w * h,
        })

    items.sort(key=lambda x: (x["area"], x["width"], x["height"]), reverse=True)
    for idx, item in enumerate(items):
        w, h = item["width"], item["height"]
        dims = f"{w}×{h}" if (w and h) else "Auto"
        item["dimensions"] = dims
        if idx == 0:
            item["quality_label"] = f"Original ({dims})" if (w and h) else "Original Image"
        else:
            item["quality_label"] = f"Image ({dims})" if (w and h) else f"Image Variant {idx + 1}"
    return items


def _extract_video_streams(info: Dict[str, Any], platform: str) -> tuple[List[Dict[str, Any]], int]:
    """Extract sorted video stream dicts and best audio byte estimate from a yt-dlp info dict."""
    duration = info.get("duration") or 0
    formats = info.get("formats") or []

    has_audio_only = False
    best_audio_tbr, best_audio_size = -1, 0
    for f in formats:
        fmt_id = str(f.get("format_id") or "")
        is_audio_fmt = f.get("vcodec") == "none" and (
            f.get("acodec") != "none" or "audio" in fmt_id.lower()
        )
        if is_audio_fmt:
            has_audio_only = True
            tbr = f.get("tbr") or f.get("abr") or 0
            if tbr > best_audio_tbr:
                best_audio_tbr = tbr
                best_audio_size = calculate_format_size(f, duration)

    video_map: Dict[tuple, Dict[str, Any]] = {}
    for f in formats:
        vcodec = f.get("vcodec")
        acodec = f.get("acodec")
        fmt_id = str(f.get("format_id") or "")
        height = f.get("height")
        width = f.get("width")
        if vcodec == "none" or ("audio" in fmt_id.lower() and not height and not width):
            continue

        ext = (f.get("ext") or "mp4").lower()

        if not height:
            m = re.search(r"(\d{3,4})[pP]", fmt_id or str(f.get("resolution") or ""))
            if m:
                height = int(m.group(1))
            elif platform in ("pinterest", "instagram") and ext in ("mp4", "mov", "webm", "mkv", "m3u8"):
                height = 0
            else:
                continue

        raw_fps = f.get("fps") or 30
        fps = int(raw_fps) if float(raw_fps).is_integer() else raw_fps
        filesize = calculate_format_size(f, duration)
        tbr = f.get("tbr") or 0
        is_video_only = (acodec == "none") and has_audio_only
        dyn = f.get("dynamic_range", "SDR") if is_video_only else "SDR"

        label = f"{height}p" if height else (fmt_id or "Best Video")
        if is_video_only:
            if fps > 30:
                label += f"{fps}"
            if dyn and dyn.upper() != "SDR":
                label += f" {dyn}"

        total_size = (filesize + best_audio_size) if (is_video_only and (filesize or best_audio_size)) else filesize
        codec_display = vcodec if (vcodec and vcodec != "none") else ext.upper()
        entry = {
            "format_id": fmt_id or f.get("format_id"),
            "height": height or 0,
            "width": width or 0,
            "fps": fps,
            "ext": ext,
            "url": f.get("url") or "",
            "quality_label": label,
            "vcodec": codec_display,
            "is_video_only": is_video_only,
            "total_estimated_size": total_size,
            "formatted_size": format_bytes(total_size),
            "tbr": tbr or (f.get("vbr") or 0),
        }
        key = (height or 0, fps, dyn, fmt_id if not height else "")
        if key not in video_map or (tbr > (video_map[key].get("tbr") or 0)):
            video_map[key] = entry

    streams = sorted(
        video_map.values(),
        key=lambda x: (x.get("height") or 0, x.get("fps") or 0, x.get("tbr") or 0),
        reverse=True,
    )
    return streams, best_audio_size


def _pick_pinterest_image(images_dict: Any) -> Optional[Dict[str, Any]]:
    """Select the highest-resolution image entry from a Pinterest images dictionary."""
    if not isinstance(images_dict, dict):
        return None
    best: Optional[Dict[str, Any]] = None
    best_score = (-1, -1)
    for key, item in images_dict.items():
        if not isinstance(item, dict) or not item.get("url"):
            continue
        w, h = int(item.get("width") or 0), int(item.get("height") or 0)
        score = (1 if key == "orig" else 0, w * h)
        if score > best_score:
            best_score = score
            img_url = item["url"]
            ext = os.path.splitext(urllib.parse.urlparse(img_url).path)[1].lstrip(".").lower()
            if ext not in ("jpg", "jpeg", "png", "webp", "gif"):
                ext = "jpg"
            dims = f"{w}×{h}" if (w and h) else "Auto"
            best = {
                "url": img_url,
                "width": w,
                "height": h,
                "ext": ext,
                "dimensions": dims,
                "quality_label": f"Original ({dims})" if (w and h) else "Original Image",
            }
    return best


def _extract_pinterest_video_list(video_list: Any) -> List[Dict[str, Any]]:
    """Normalize a Pinterest video_list dict into sorted stream entries."""
    if not isinstance(video_list, dict):
        return []
    streams: List[Dict[str, Any]] = []
    seen: set[str] = set()
    for fid, fdict in video_list.items():
        if not isinstance(fdict, dict):
            continue
        v_url = fdict.get("url")
        if not v_url or v_url in seen:
            continue
        seen.add(v_url)
        w, h = int(fdict.get("width") or 0), int(fdict.get("height") or 0)
        dur = (fdict.get("duration") or 0) / 1000.0 if fdict.get("duration") else 0
        ext = os.path.splitext(urllib.parse.urlparse(v_url).path)[1].lstrip(".").lower() or "mp4"
        is_hls = "hls" in str(fid).lower() or ext == "m3u8"
        streams.append({
            "format_id": str(fid),
            "height": h,
            "width": w,
            "fps": 30,
            "ext": "mp4" if is_hls else ext,
            "url": v_url,
            "duration": dur,
            "quality_label": f"{h}p" if h else str(fid),
            "vcodec": "HLS" if is_hls else ext.upper(),
            "is_video_only": False,
            "total_estimated_size": 0,
            "formatted_size": "Stream",
            "tbr": 1 if not is_hls else 0,
        })
    streams.sort(key=lambda x: (x.get("height") or 0, x.get("tbr") or 0), reverse=True)
    return streams


def _parse_pinterest_carousel_data(pin_data: Dict[str, Any], pin_id: str, title: str) -> List[Dict[str, Any]]:
    """Extract carousel slides from Pinterest PinResource data (carousel_data or story_pin_data)."""
    if not isinstance(pin_data, dict):
        return []

    slides: List[Dict[str, Any]] = []
    webpage_url = f"https://www.pinterest.com/pin/{pin_id}/" if pin_id else ""

    def _add_slide(
        v_streams: List[Dict[str, Any]],
        img: Optional[Dict[str, Any]],
        slide_title: str = "",
        slide_id: str = "",
    ):
        idx = len(slides) + 1
        if v_streams:
            best_v = v_streams[0]
            dur = best_v.get("duration") or 0
            details = f"{best_v.get('fps', 30)} fps"
            if dur:
                details += f" • {format_duration(int(round(dur)))}"
            slides.append({
                "slide_index": idx,
                "media_type": "video",
                "title": slide_title or title,
                "item_id": slide_id or pin_id,
                "quality_label": best_v.get("quality_label") or "Video",
                "details": details,
                "format_label": (best_v.get("ext") or "mp4").upper(),
                "formatted_size": best_v.get("formatted_size") or "Stream",
                "expected_size": best_v.get("total_estimated_size") or 0,
                "thumbnail": img["url"] if img else None,
                "video_streams": v_streams,
                "image_streams": [img] if img else [],
                "direct_video_url": best_v.get("url") or "",
                "is_video_only": False,
                "format_id": best_v.get("format_id"),
                "http_headers": None,
                "webpage_url": webpage_url,
            })
        elif img:
            slides.append({
                "slide_index": idx,
                "media_type": "image",
                "title": slide_title or title,
                "item_id": slide_id or pin_id,
                "quality_label": img.get("quality_label") or "Image",
                "details": img.get("dimensions") or "Auto",
                "format_label": (img.get("ext") or "jpg").upper(),
                "formatted_size": "Direct Image",
                "expected_size": 0,
                "thumbnail": img["url"],
                "video_streams": [],
                "image_streams": [img],
                "direct_video_url": "",
                "is_video_only": False,
                "format_id": None,
                "http_headers": None,
                "webpage_url": webpage_url,
            })

    carousel_slots = (pin_data.get("carousel_data") or {}).get("carousel_slots") or []
    for slot in carousel_slots:
        if not isinstance(slot, dict):
            continue
        v_streams = _extract_pinterest_video_list((slot.get("videos") or {}).get("video_list"))
        img = _pick_pinterest_image(slot.get("images"))
        slot_title = (slot.get("title") or "").strip()
        slot_id = str(slot.get("id") or "")
        _add_slide(v_streams, img, slot_title, slot_id)

    if len(slides) < 2:
        slides.clear()
        pages = (pin_data.get("story_pin_data") or {}).get("pages") or []
        for page in pages:
            if not isinstance(page, dict):
                continue
            page_img = _pick_pinterest_image((page.get("image") or {}).get("images"))
            page_videos: List[Dict[str, Any]] = []
            page_images: List[Dict[str, Any]] = []
            for block in (page.get("blocks") or []):
                if not isinstance(block, dict):
                    continue
                v_list = (block.get("video") or {}).get("video_list")
                if v_list:
                    page_videos.extend(_extract_pinterest_video_list(v_list))
                blk_img = _pick_pinterest_image(
                    (block.get("image") or {}).get("images") or block.get("images")
                )
                if blk_img:
                    page_images.append(blk_img)

            if page_videos:
                _add_slide(page_videos, page_images[0] if page_images else page_img)
            elif page_images:
                seen_urls: set[str] = set()
                for b_img in page_images:
                    if b_img["url"] not in seen_urls:
                        seen_urls.add(b_img["url"])
                        _add_slide([], b_img)
            elif page_img:
                _add_slide([], page_img)

    return slides if len(slides) >= 2 else []


def _fetch_pinterest_carousel_items(pin_id: str, title: str) -> List[Dict[str, Any]]:
    """Fetch PinResource JSON for a Pinterest pin and extract multi-slide carousel items."""
    if not pin_id:
        return []
    try:
        query_data = urllib.parse.quote(
            json.dumps({"options": {"field_set_key": "unauth_react_main_pin", "id": str(pin_id)}}, separators=(",", ":"))
        )
        api_url = f"https://www.pinterest.com/resource/PinResource/get/?data={query_data}"
        with open_url(api_url, timeout=10, headers={"X-Pinterest-PWS-Handler": "www/[username].js"}) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="ignore"))
        pin_data = (payload.get("resource_response") or {}).get("data") or {}
        return _parse_pinterest_carousel_data(pin_data, str(pin_id), title)
    except Exception:
        return []


def _build_carousel_items_from_entries(
    entries: List[Dict[str, Any]],
    platform: str,
    parent_title: str,
    parent_id: str,
    webpage_url: str,
) -> List[Dict[str, Any]]:
    """Build normalized carousel slide metadata from yt-dlp playlist entries."""
    slides: List[Dict[str, Any]] = []
    for idx, entry in enumerate(entries, start=1):
        if not isinstance(entry, dict):
            continue
        streams, _ = _extract_video_streams(entry, platform)
        images = _extract_image_streams(entry)
        entry_title = entry.get("title") or parent_title
        entry_id = entry.get("id") or parent_id
        entry_headers = entry.get("http_headers") or (
            {"Referer": "https://www.instagram.com/"} if platform == "instagram" else None
        )
        if streams:
            best = streams[0]
            best_url = best.get("url") or ""
            is_direct = bool(best_url) and not best.get("is_video_only") and ".mpd" not in best_url.lower()
            dur = entry.get("duration") or 0
            details = f"{best.get('fps', 30)} fps"
            if dur:
                details += f" • {format_duration(int(round(dur)))}"
            slides.append({
                "slide_index": idx,
                "media_type": "video",
                "title": entry_title,
                "item_id": entry_id,
                "quality_label": best.get("quality_label") or "Video",
                "details": details,
                "format_label": (best.get("ext") or "mp4").upper(),
                "formatted_size": best.get("formatted_size") or "Unknown size",
                "expected_size": best.get("total_estimated_size") or 0,
                "thumbnail": entry.get("thumbnail") or (images[0]["url"] if images else None),
                "video_streams": streams,
                "image_streams": images,
                "direct_video_url": best_url if is_direct else "",
                "is_video_only": bool(best.get("is_video_only")),
                "format_id": best.get("format_id"),
                "http_headers": entry_headers,
                "webpage_url": entry.get("webpage_url") or webpage_url,
            })
        elif images:
            best_img = images[0]
            slides.append({
                "slide_index": idx,
                "media_type": "image",
                "title": entry_title,
                "item_id": entry_id,
                "quality_label": best_img.get("quality_label") or "Image",
                "details": best_img.get("dimensions") or "Auto",
                "format_label": (best_img.get("ext") or "jpg").upper(),
                "formatted_size": "Direct Image",
                "expected_size": 0,
                "thumbnail": best_img["url"],
                "video_streams": [],
                "image_streams": images,
                "direct_video_url": "",
                "is_video_only": False,
                "format_id": None,
                "http_headers": entry_headers,
                "webpage_url": entry.get("webpage_url") or webpage_url,
            })
    return slides


def fetch_video_info(
    url: str,
    cookiefile: Optional[str] = None,
    browser: Optional[str] = None,
    platform: str = "youtube",
) -> Dict[str, Any]:
    """Extract metadata and available video/audio/image/carousel options for YouTube, Pinterest, or Instagram."""
    if platform == "pinterest":
        target_url = resolve_pinterest_url(url)
    elif platform == "instagram":
        target_url = resolve_instagram_url(url)
    else:
        target_url = url

    opts = get_base_ydl_opts(cookiefile=cookiefile, browser=browser)
    opts["extract_flat"] = False
    opts["check_formats"] = False
    opts["socket_timeout"] = 12
    opts["retries"] = 2
    opts["extractor_retries"] = 2
    if platform in ("pinterest", "instagram"):
        opts["ignore_no_formats_error"] = True

    playlist_info: Optional[Dict[str, Any]] = None
    playlist_entries: List[Dict[str, Any]] = []
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(target_url, download=False)
            if not info:
                raise ValueError("Could not retrieve media information.")
            if info.get("_type") == "playlist":
                entries = [e for e in (info.get("entries") or []) if e]
                if not entries:
                    raise ValueError("The provided link contains no media items.")
                playlist_info = info
                playlist_entries = entries
                info = entries[0]
    except Exception as e:
        raise ValueError(format_yt_error(e))

    streams, best_audio_size = _extract_video_streams(info, platform)
    image_streams = _extract_image_streams(info)
    src_meta = playlist_info or info
    duration = info.get("duration") or 0
    item_id = src_meta.get("id") or info.get("id") or ""
    webpage_url = src_meta.get("webpage_url") or info.get("webpage_url") or target_url

    default_title = (
        f"Pinterest Pin {item_id}" if platform == "pinterest" and item_id
        else (f"Instagram Post {item_id}" if platform == "instagram" and item_id else "Untitled")
    )
    title = src_meta.get("title") or info.get("title") or default_title
    default_channel = "Pinterest" if platform == "pinterest" else ("Instagram" if platform == "instagram" else "Unknown")
    channel = (
        src_meta.get("uploader") or src_meta.get("channel")
        or info.get("uploader") or info.get("channel") or default_channel
    )

    carousel_items: List[Dict[str, Any]] = []
    if platform in ("instagram", "pinterest") and len(playlist_entries) >= 2:
        carousel_items = _build_carousel_items_from_entries(
            playlist_entries, platform, title, item_id, webpage_url
        )
    elif platform == "pinterest":
        carousel_items = _fetch_pinterest_carousel_items(item_id, title)

    if carousel_items:
        formatted_duration = f"Carousel ({len(carousel_items)} items)"
    elif duration:
        formatted_duration = format_duration(duration)
    elif platform == "pinterest" and not streams:
        formatted_duration = "Image Pin"
    elif platform == "instagram" and not streams:
        formatted_duration = "Photo Post"
    else:
        formatted_duration = "Unknown"

    views = src_meta.get("view_count") or info.get("view_count")
    likes = src_meta.get("like_count") or info.get("like_count")
    reposts = src_meta.get("repost_count") or info.get("repost_count")
    if views:
        view_str = f"{views:,}"
    elif reposts:
        view_str = f"{reposts:,} saves"
    elif likes:
        view_str = f"{likes:,} likes"
    else:
        view_str = "Unknown"

    thumb = src_meta.get("thumbnail") or info.get("thumbnail") or (image_streams[0]["url"] if image_streams else None)
    if not thumb and carousel_items:
        thumb = carousel_items[0].get("thumbnail")

    return {
        "platform": platform,
        "pin_id": item_id,
        "title": title,
        "channel": channel,
        "formatted_duration": formatted_duration,
        "view_count": view_str,
        "thumbnail": thumb,
        "video_streams": streams,
        "image_streams": image_streams,
        "carousel_items": carousel_items,
        "best_audio_size": best_audio_size,
        "audio_presets": AUDIO_PRESETS,
        "webpage_url": webpage_url,
    }


class DownloadTask:
    """Tracks download state, progress, pause/resume, and cancellation."""

    def __init__(self, url: str, options: Dict[str, Any], task_id: str = "", title: str = ""):
        self.task_id = task_id
        self.url = url
        self.options = options
        self.title = title or url
        self.status = "queued"
        self.progress = 0.0
        self.speed_str = "--"
        self.downloaded_bytes = 0
        self.total_bytes = int(options.get("expected_size") or 0)
        self.eta_str = "--:--"
        self.filename = ""
        self.filepath = ""
        self.error_message = ""
        self._cancel_requested = False
        self._pause_requested = False

    def pause(self):
        self._pause_requested = True

    def cancel(self):
        self._cancel_requested = True
        self._pause_requested = False
        if self.status in ("queued", "paused"):
            self.status = "cancelled"

    def prepare_resume(self):
        self._pause_requested = False
        self._cancel_requested = False
        self.error_message = ""
        self.status = "queued"
        self.speed_str = "--"
        self.eta_str = "--:--"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_id": self.task_id,
            "title": self.title,
            "status": self.status,
            "progress": round(self.progress, 1),
            "speed": self.speed_str,
            "downloaded_formatted": format_bytes(self.downloaded_bytes),
            "total_formatted": format_bytes(self.total_bytes),
            "eta": self.eta_str,
            "filename": self.filename,
            "filepath": self.filepath,
            "error_message": self.error_message,
        }


def _download_direct_image(
    task: DownloadTask,
    download_dir: str,
    progress_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
):
    """Download a direct image asset (e.g. Pinterest pin image) with progress and cancel support."""
    import time

    image_url = task.options.get("image_url") or task.url
    ext = (task.options.get("image_ext") or "jpg").lstrip(".").lower()
    raw_title = task.options.get("raw_title") or task.title or "media_image"
    item_id = task.options.get("item_id") or task.task_id
    slide_index = task.options.get("slide_index")
    safe_name = _sanitize_filename(raw_title, "media_image")
    slide_tag = f" - Slide {slide_index}" if slide_index else ""
    suffix = f" [{item_id}]" if item_id else ""
    filename = f"{safe_name}{slide_tag}{suffix}.{ext}"
    dest_path = os.path.join(download_dir, filename)
    part_path = f"{dest_path}.part"

    task.filename = filename
    task.filepath = dest_path

    with open_url(image_url, timeout=20, headers=task.options.get("http_headers")) as resp:
        total = int(resp.headers.get("Content-Length") or 0)
        if total > 0:
            task.total_bytes = total
        downloaded = 0
        start_t = time.monotonic()

        with open(part_path, "wb") as fh:
            while True:
                if task._cancel_requested:
                    raise DownloadCancelled("Download cancelled by user.")
                if task._pause_requested:
                    raise DownloadPaused("Download paused by user.")
                chunk = resp.read(65536)
                if not chunk:
                    break
                fh.write(chunk)
                downloaded += len(chunk)
                elapsed = max(0.001, time.monotonic() - start_t)
                speed = downloaded / elapsed
                task.downloaded_bytes = downloaded
                if total > 0:
                    task.total_bytes = total
                    task.progress = min(99.9, (downloaded / total) * 100.0)
                    rem = max(0, total - downloaded)
                    task.eta_str = format_duration(int(rem / speed)) if speed > 0 else "--:--"
                else:
                    task.total_bytes = downloaded
                    task.progress = 50.0
                    task.eta_str = "--:--"
                task.speed_str = f"{format_bytes(int(speed))}/s"
                if progress_callback:
                    progress_callback(task.to_dict())

    if os.path.exists(dest_path):
        os.remove(dest_path)
    os.replace(part_path, dest_path)
    final_size = os.path.getsize(dest_path)
    task.downloaded_bytes = task.total_bytes = final_size
    task.status = "finished"
    task.progress = 100.0
    if progress_callback:
        progress_callback(task.to_dict())


def _subprocess_kwargs() -> Dict[str, Any]:
    if sys.platform == "win32":
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {}


def _has_audio_stream(filepath: str) -> bool:
    """Return True if media file has an audio stream (or if ffprobe is unavailable)."""
    ffprobe_bin = find_ffprobe()
    if not ffprobe_bin or not filepath or not os.path.isfile(filepath):
        return True
    try:
        res = subprocess.run(
            [
                ffprobe_bin, "-v", "error", "-select_streams", "a",
                "-show_entries", "stream=index", "-of", "csv=p=0", filepath,
            ],
            capture_output=True, text=True, timeout=15, **_subprocess_kwargs(),
        )
        return res.returncode != 0 or bool(res.stdout.strip())
    except Exception:
        return True


def _pick_fallback_audio_format(formats: List[Dict[str, Any]], current_format_id: Optional[str]) -> Optional[str]:
    """Select an audio-only format or a known muxed fallback format containing audio."""
    audio_only = [
        f for f in formats
        if f.get("format_id") and f.get("vcodec") == "none"
        and (f.get("acodec") != "none" or "audio" in str(f.get("format_id")).lower())
    ]
    if audio_only:
        audio_only.sort(key=lambda f: f.get("tbr") or f.get("abr") or 0, reverse=True)
        return str(audio_only[0]["format_id"])

    muxed = [
        f for f in formats
        if f.get("format_id")
        and str(f.get("format_id")) != str(current_format_id or "")
        and f.get("acodec") not in (None, "none")
    ]
    if muxed:
        muxed.sort(key=lambda f: f.get("tbr") or 0)
        return str(muxed[0]["format_id"])
    return None


def _ensure_audio_if_silent(
    task: DownloadTask,
    info: Dict[str, Any],
    download_dir: str,
):
    """If a downloaded video has no audio stream, fetch & mux audio from available pin/video formats."""
    filepath = task.filepath
    if not filepath or not os.path.isfile(filepath) or _has_audio_stream(filepath):
        return

    ffmpeg_bin = find_ffmpeg()
    if not ffmpeg_bin:
        return

    audio_fid = _pick_fallback_audio_format(info.get("formats") or [], task.options.get("format_id"))
    if not audio_fid:
        return

    temp_prefix = os.path.join(download_dir, f"._aud_{task.task_id}")
    base_name, ext = os.path.splitext(filepath)
    merged_temp = f"{base_name}._muxtmp_{task.task_id}{ext}"
    aud_opts = get_base_ydl_opts(task.options.get("cookiefile"), task.options.get("browser"))
    aud_opts["format"] = audio_fid
    aud_opts["outtmpl"] = f"{temp_prefix}.%(ext)s"

    try:
        with yt_dlp.YoutubeDL(aud_opts) as ydl:
            ydl.download([task.url])

        candidates = [p for p in glob.glob(f"{temp_prefix}.*") if not p.endswith((".part", ".ytdl"))]
        if not candidates or not _has_audio_stream(candidates[0]):
            return

        aud_file = candidates[0]
        cmd_copy = [
            ffmpeg_bin, "-y", "-i", filepath, "-i", aud_file,
            "-map", "0", "-map", "1:a:0", "-c", "copy", merged_temp,
        ]
        res = subprocess.run(cmd_copy, capture_output=True, timeout=120, **_subprocess_kwargs())
        if res.returncode != 0 or not os.path.isfile(merged_temp) or os.path.getsize(merged_temp) == 0:
            acodec = "libopus" if ext.lower() == ".webm" else "aac"
            cmd_enc = [
                ffmpeg_bin, "-y", "-i", filepath, "-i", aud_file,
                "-map", "0", "-map", "1:a:0", "-c:v", "copy", "-c:a", acodec, merged_temp,
            ]
            res = subprocess.run(cmd_enc, capture_output=True, timeout=120, **_subprocess_kwargs())

        if res.returncode == 0 and os.path.isfile(merged_temp) and os.path.getsize(merged_temp) > 0:
            os.replace(merged_temp, filepath)
    except Exception:
        pass
    finally:
        for leftover in glob.glob(f"{temp_prefix}.*") + ([merged_temp] if os.path.exists(merged_temp) else []):
            try:
                os.remove(leftover)
            except OSError:
                pass


def execute_download(
    task: DownloadTask,
    progress_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
):
    """Execute download using stream-copy muxing (-c copy) and resumable .part files."""
    if task._cancel_requested:
        task.status = "cancelled"
        task.error_message = "Download cancelled by user."
        if progress_callback:
            progress_callback(task.to_dict())
        return
    if task._pause_requested:
        task.status = "paused"
        task.speed_str = "Paused"
        task.eta_str = "--:--"
        if progress_callback:
            progress_callback(task.to_dict())
        return

    task.error_message = ""
    task.status = "downloading"

    download_dir = task.options.get("download_dir") or DEFAULT_DOWNLOAD_DIR
    os.makedirs(download_dir, exist_ok=True)
    mode = task.options.get("mode", "video")

    if mode == "image":
        try:
            _download_direct_image(task, download_dir, progress_callback)
        except DownloadPaused:
            task.status = "paused"
            task.speed_str = "Paused"
            task.eta_str = "--:--"
            if progress_callback:
                progress_callback(task.to_dict())
        except DownloadCancelled:
            task.status = "cancelled"
            task.error_message = "Download cancelled by user."
            if progress_callback:
                progress_callback(task.to_dict())
        except Exception as e:
            task.status = "error"
            task.error_message = format_yt_error(e)
            if progress_callback:
                progress_callback(task.to_dict())
        return

    direct_video_url = task.options.get("direct_video_url") or ""
    playlist_index = task.options.get("playlist_index")
    target_download_url = direct_video_url or task.url

    opts = get_base_ydl_opts(task.options.get("cookiefile"), task.options.get("browser"))
    if task.options.get("http_headers"):
        opts["http_headers"] = dict(task.options["http_headers"])

    if direct_video_url:
        raw_title = task.options.get("raw_title") or task.title or "video"
        item_id = task.options.get("item_id") or task.task_id
        slide_index = task.options.get("slide_index")
        safe_name = _sanitize_filename(raw_title, "video").replace("%", "%%")
        slide_tag = f" - Slide {slide_index}" if slide_index else ""
        suffix = f" [{str(item_id).replace('%', '%%')}]" if item_id else ""
        opts["outtmpl"] = os.path.join(download_dir, f"{safe_name}{slide_tag}{suffix}.%(ext)s")
    elif playlist_index:
        opts["playlist_items"] = str(playlist_index)
        opts["outtmpl"] = os.path.join(download_dir, f"%(title).110s - Slide {int(playlist_index)} [%(id)s].%(ext)s")
    else:
        opts["outtmpl"] = os.path.join(download_dir, "%(title).120s [%(id)s].%(ext)s")

    container = task.options.get("container", "mp4").lower()
    format_id = None if direct_video_url else task.options.get("format_id")
    is_video_only = False if direct_video_url else task.options.get("is_video_only", True)
    audio_preset = task.options.get("audio_preset", "best_audio_original")
    postprocessors: List[Dict[str, Any]] = []

    if mode == "video":
        # MP4 requires AAC (m4a) audio for broad Windows/Apple/TV playback; parenthesize so '+' binds to the group
        audio_sel = "(ba[ext=m4a]/bestaudio[ext=m4a]/bestaudio)" if container == "mp4" else "bestaudio"
        if direct_video_url:
            opts["format"] = "bestvideo+bestaudio/best"
        elif format_id:
            opts["format"] = f"{format_id}+{audio_sel}/{format_id}" if is_video_only else format_id
        elif container == "mp4":
            opts["format"] = f"bestvideo[ext=mp4]+{audio_sel}/bestvideo+{audio_sel}/best"
        else:
            opts["format"] = f"bestvideo+{audio_sel}/best"
        if container in ("mp4", "mkv", "webm"):
            opts["merge_output_format"] = container
        opts["postprocessor_args"] = {"ffmpeg": ["-c", "copy"]}
    elif mode == "audio":
        opts["format"] = "bestaudio/best"
        preset = AUDIO_PRESET_MAP.get(audio_preset)
        if preset and preset["codec"]:
            postprocessors.append({
                "key": "FFmpegExtractAudio",
                "preferredcodec": preset["codec"],
                "preferredquality": preset["quality"],
                "nopostoverwrites": False,
            })

    if task.options.get("embed_thumbnail") and mode != "audio":
        opts["writethumbnail"] = True
        postprocessors.append({"key": "EmbedThumbnail"})
    if task.options.get("embed_subtitles"):
        opts["writesubtitles"] = True
        opts["writeautomaticsub"] = True
        postprocessors.append({"key": "FFmpegEmbedSubtitle"})
    if postprocessors:
        opts["postprocessors"] = postprocessors

    stream_dl: Dict[str, int] = {}
    stream_tot: Dict[str, int] = {}
    locked_total = int(task.options.get("expected_size") or 0)

    def progress_hook(d: Dict[str, Any]):
        nonlocal locked_total
        if task._cancel_requested:
            raise DownloadCancelled("Download cancelled by user.")
        if task._pause_requested:
            raise DownloadPaused("Download paused by user.")

        st = d.get("status")
        fn = d.get("filename") or ""
        if st == "downloading":
            fn = fn or "downloading_stream"
            dl = d.get("downloaded_bytes", 0)
            stream_dl[fn] = dl

            raw_tot, raw_est = d.get("total_bytes"), d.get("total_bytes_estimate")
            if raw_tot:
                stream_tot[fn] = raw_tot
            elif fn not in stream_tot and raw_est and raw_est > 0:
                stream_tot[fn] = raw_est
            elif fn in stream_tot and dl > stream_tot[fn]:
                stream_tot[fn] = dl

            cur_dl = sum(stream_dl.values())
            if locked_total <= 0:
                locked_total = sum(stream_tot.values())

            final_tot = max(locked_total, cur_dl)
            task.status = "downloading"
            task.downloaded_bytes, task.total_bytes = cur_dl, final_tot
            task.filename, task.filepath = os.path.basename(fn), fn
            task.progress = max(task.progress, min(99.9, (cur_dl / final_tot) * 100.0)) if final_tot > 0 else task.progress

            speed = d.get("speed") or 0
            if speed > 0:
                task.speed_str = f"{format_bytes(int(speed))}/s"
                rem = max(0, final_tot - cur_dl)
                task.eta_str = format_duration(int(rem / speed)) if rem > 0 else "00:01"
            else:
                task.speed_str, task.eta_str = "Calculating...", "--:--"

        elif st == "finished":
            if fn:
                tot = stream_tot.get(fn) or d.get("total_bytes") or d.get("downloaded_bytes", 0)
                stream_dl[fn] = stream_tot[fn] = tot
                task.filename, task.filepath = os.path.basename(fn), fn
            task.downloaded_bytes = sum(stream_dl.values())
            task.total_bytes = max(locked_total, task.downloaded_bytes) if locked_total > 0 else task.downloaded_bytes
            task.status, task.speed_str, task.eta_str = "merging", "Finalizing", "00:00"

        if progress_callback:
            progress_callback(task.to_dict())

    opts["progress_hooks"] = [progress_hook]

    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(target_download_url, download=False)
            if not info:
                raise ValueError("Could not extract video metadata.")
            if info.get("_type") == "playlist":
                entries = [e for e in (info.get("entries") or []) if e]
                if not entries:
                    raise ValueError("Could not extract media item from playlist/carousel.")
                info = entries[0]
            if task._cancel_requested:
                raise DownloadCancelled("Download cancelled by user.")
            if task._pause_requested:
                raise DownloadPaused("Download paused by user.")

            duration = info.get("duration") or 0
            req_fmts = info.get("requested_formats")
            calc_tot = (
                sum(calculate_format_size(f, duration) for f in req_fmts)
                if req_fmts else calculate_format_size(info, duration)
            )
            if calc_tot > 0 and locked_total <= 0:
                locked_total = task.total_bytes = calc_tot
                if progress_callback:
                    progress_callback(task.to_dict())

            ydl.process_ie_result(info, download=True)

            prepared = ydl.prepare_filename(info)
            base, _ = os.path.splitext(prepared)
            expected = prepared
            if mode == "audio":
                preset = AUDIO_PRESET_MAP.get(audio_preset)
                if preset and preset["codec"]:
                    expected = f"{base}.{preset['ext']}"
            elif mode == "video" and container:
                expected = f"{base}.{container}"

            resolved = resolve_filepath(expected, download_dir) or resolve_filepath(prepared, download_dir)
            if resolved:
                task.filepath, task.filename = resolved, os.path.basename(resolved)

            if mode == "video" and not task._cancel_requested and not task._pause_requested:
                _ensure_audio_if_silent(task, info, download_dir)

        task.status, task.progress = "finished", 100.0
        if task.filepath and os.path.exists(task.filepath) and locked_total <= 0:
            locked_total = os.path.getsize(task.filepath)
        task.downloaded_bytes = task.total_bytes = locked_total if locked_total > 0 else task.total_bytes
        if progress_callback:
            progress_callback(task.to_dict())

    except DownloadPaused:
        task.status = "paused"
        task.speed_str = "Paused"
        task.eta_str = "--:--"
        if progress_callback:
            progress_callback(task.to_dict())

    except DownloadCancelled:
        task.status = "cancelled"
        task.error_message = "Download cancelled by user."
        if progress_callback:
            progress_callback(task.to_dict())

    except Exception as e:
        if task._cancel_requested:
            task.status = "cancelled"
            task.error_message = "Download cancelled by user."
        elif task._pause_requested:
            task.status = "paused"
            task.speed_str = "Paused"
            task.eta_str = "--:--"
        else:
            task.status = "error"
            task.error_message = format_yt_error(e)
        if progress_callback:
            progress_callback(task.to_dict())
