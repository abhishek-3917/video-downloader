<p align="left">
  <img src="assets/logo.png" width="72" alt="Video Downloader Logo" />
</p>

# Video Downloader

A lightweight native Windows desktop YouTube and Pinterest video/media downloader engineered for maximum quality preservation, zero compression, and unlimited download sizes.

## Key Features

- **Dedicated YouTube & Pinterest Sections**: Switch cleanly between YouTube and Pinterest via top-level tab buttons while sharing a unified download queue and global settings.
- **Zero-Compression Stream Copy**: Uses `ffmpeg -c copy` to mux untouched video and audio streams into `.mp4`, `.mkv`, or `.webm` without re-encoding.
- **Standalone Windows Executable**: `dist\VideoDownloader.exe` bundles Python, PyQt6, `yt-dlp`, and `ffmpeg`/`ffprobe` — no separate installation required.
- **Parallel Queue & Pause/Resume**: Download 1–3 files simultaneously with per-item Pause, Resume, and Cancel controls.
- **All Video Qualities & Framerates**: Up to 8K/4K/1440p/1080p, 60fps, and HDR.
- **Studio Audio Presets**: Original source stream, Lossless WAV, Lossless FLAC, MP3 320 kbps, M4A (AAC), and OPUS.
- **Bot-Check Bypass**: Supports `cookies.txt` (auto-loaded from the app folder or chosen in **Settings**) and direct browser cookie reading.

## Run from Source

Running directly from Python source requires `ffmpeg` on `PATH` (e.g. `winget install Gyan.FFmpeg.Essentials`):

```powershell
pip install -r requirements.txt
python gui.py
```

## Build Standalone `.exe`

```powershell
pip install pyinstaller
.\build_exe.bat
```

`build_exe.bat` automatically bundles `ffmpeg.exe` and `ffprobe.exe` into `dist\VideoDownloader.exe`.
