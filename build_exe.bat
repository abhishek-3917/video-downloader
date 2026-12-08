@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

set "FFMPEG_BIN="
set "FFPROBE_BIN="

if exist "bin\ffmpeg.exe" (
  set "FFMPEG_BIN=%~dp0bin\ffmpeg.exe"
) else (
  for /f "delims=" %%I in ('where ffmpeg 2^>nul') do (
    if not defined FFMPEG_BIN set "FFMPEG_BIN=%%I"
  )
)

if not defined FFMPEG_BIN (
  echo ERROR: ffmpeg.exe not found on PATH or in bin\ffmpeg.exe.
  exit /b 1
)

for %%F in ("%FFMPEG_BIN%") do set "FFMPEG_DIR=%%~dpF"
if exist "%FFMPEG_DIR%ffprobe.exe" set "FFPROBE_BIN=%FFMPEG_DIR%ffprobe.exe"

echo Bundling FFmpeg from: %FFMPEG_BIN%
set "FFPROBE_ARG="
if defined FFPROBE_BIN (
  echo Bundling FFprobe from: %FFPROBE_BIN%
  set "FFPROBE_ARG=--add-binary "%FFPROBE_BIN%;.""
)

set "ICON_ARG="
if exist "assets\logo.ico" set "ICON_ARG=--icon "%~dp0assets\logo.ico""
set "ASSETS_ARG="
if exist "assets\logo.png" set "ASSETS_ARG=--add-data "%~dp0assets;assets""

echo Building VideoDownloader.exe...
python -m PyInstaller ^
  --noconfirm ^
  --clean ^
  --onefile ^
  --windowed ^
  --name VideoDownloader ^
  %ICON_ARG% ^
  %ASSETS_ARG% ^
  --add-binary "%FFMPEG_BIN%;." ^
  %FFPROBE_ARG% ^
  --collect-data certifi ^
  --exclude-module tkinter ^
  --exclude-module numpy ^
  --exclude-module cv2 ^
  --exclude-module PIL ^
  --exclude-module playwright ^
  --exclude-module fastapi ^
  --exclude-module uvicorn ^
  --exclude-module starlette ^
  --exclude-module pydantic ^
  --exclude-module sqlalchemy ^
  --exclude-module openpyxl ^
  --exclude-module pdfplumber ^
  --exclude-module pdfminer ^
  --exclude-module pypdfium2 ^
  --exclude-module PyPDF2 ^
  --exclude-module docx ^
  --exclude-module pptx ^
  --exclude-module pyautogui ^
  --exclude-module pywinauto ^
  --exclude-module sherpa_onnx ^
  --exclude-module sounddevice ^
  --exclude-module soundfile ^
  --exclude-module google ^
  --exclude-module lxml ^
  --exclude-module PyQt6.QtWebEngineCore ^
  --exclude-module PyQt6.QtWebEngineWidgets ^
  --exclude-module PyQt6.QtQuick ^
  --exclude-module PyQt6.QtQml ^
  --exclude-module PyQt6.QtMultimedia ^
  --exclude-module PyQt6.QtSql ^
  gui.py
if %ERRORLEVEL% NEQ 0 (
  echo Build failed!
  exit /b %ERRORLEVEL%
)
echo Build succeeded: dist\VideoDownloader.exe
