"""Core YouTube downloader engine powered by yt-dlp and ffmpeg."""

import os
import re
import ssl
import sys
import glob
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
DEFAULT_DOWNLOAD_DIR = os.path.join(APP_DIR, "downloads")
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


def open_url(url: str, timeout: int = 10):
    """Open URL preferring IPv4 to avoid Windows IPv6 socket stalls."""
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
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


def fetch_video_info(
    url: str,
    cookiefile: Optional[str] = None,
    browser: Optional[str] = None,
    platform: str = "youtube",
) -> Dict[str, Any]:
    """Extract metadata and available video/audio/image options for YouTube or Pinterest."""
    target_url = resolve_pinterest_url(url) if platform == "pinterest" else url
    opts = get_base_ydl_opts(cookiefile=cookiefile, browser=browser)
    opts["extract_flat"] = False
    opts["check_formats"] = False
    opts["socket_timeout"] = 12
    opts["retries"] = 2
    opts["extractor_retries"] = 2
    if platform == "pinterest":
        opts["ignore_no_formats_error"] = True

    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(target_url, download=False)
            if not info:
                raise ValueError("Could not retrieve media information.")
            if info.get("_type") == "playlist":
                entries = list(info.get("entries") or [])
                if not entries:
                    raise ValueError("The provided link contains no media items.")
                info = entries[0]
    except Exception as e:
        raise ValueError(format_yt_error(e))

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
            elif platform == "pinterest" and ext in ("mp4", "mov", "webm", "mkv", "m3u8"):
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
    image_streams = _extract_image_streams(info)
    views = info.get("view_count")
    reposts = info.get("repost_count")
    return {
        "platform": platform,
        "pin_id": info.get("id") or "",
        "title": info.get("title") or (f"Pinterest Pin {info.get('id')}" if platform == "pinterest" and info.get("id") else "Untitled"),
        "channel": info.get("uploader") or info.get("channel") or ("Pinterest" if platform == "pinterest" else "Unknown"),
        "formatted_duration": format_duration(duration) if duration else ("Image Pin" if (platform == "pinterest" and not streams) else "Unknown"),
        "view_count": f"{views:,}" if views else (f"{reposts:,} saves" if reposts else "Unknown"),
        "thumbnail": info.get("thumbnail") or (image_streams[0]["url"] if image_streams else None),
        "video_streams": streams,
        "image_streams": image_streams,
        "best_audio_size": best_audio_size,
        "audio_presets": AUDIO_PRESETS,
        "webpage_url": info.get("webpage_url") or target_url,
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
    raw_title = task.options.get("raw_title") or task.title or "pinterest_image"
    item_id = task.options.get("item_id") or task.task_id
    safe_name = _sanitize_filename(raw_title, "pinterest_image")
    suffix = f" [{item_id}]" if item_id else ""
    filename = f"{safe_name}{suffix}.{ext}"
    dest_path = os.path.join(download_dir, filename)
    part_path = f"{dest_path}.part"

    task.filename = filename
    task.filepath = dest_path

    with open_url(image_url, timeout=20) as resp:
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

    opts = get_base_ydl_opts(task.options.get("cookiefile"), task.options.get("browser"))
    opts["outtmpl"] = os.path.join(download_dir, "%(title).120s [%(id)s].%(ext)s")

    container = task.options.get("container", "mp4").lower()
    format_id = task.options.get("format_id")
    is_video_only = task.options.get("is_video_only", True)
    audio_preset = task.options.get("audio_preset", "best_audio_original")
    postprocessors: List[Dict[str, Any]] = []

    if mode == "video":
        # MP4 requires AAC (m4a) audio for broad Windows/Apple/TV playback; parenthesize so '+' binds to the group
        audio_sel = "(ba[ext=m4a]/bestaudio[ext=m4a]/bestaudio)" if container == "mp4" else "bestaudio"
        if format_id:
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
            info = ydl.extract_info(task.url, download=False)
            if not info:
                raise ValueError("Could not extract video metadata.")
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
