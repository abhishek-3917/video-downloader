"""Native Desktop GUI for Video Downloader (PyQt6)."""

import io
import os
import sys
import uuid
import ctypes
import subprocess

# Ensure stdout/stderr exist when running as a windowed (--noconsole) executable
if sys.stdout is None:
    sys.stdout = io.StringIO()
if sys.stderr is None:
    sys.stderr = io.StringIO()

from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLineEdit, QPushButton, QLabel, QTableWidget, QTableWidgetItem,
    QHeaderView, QComboBox, QProgressBar, QTabWidget, QFileDialog,
    QMessageBox, QCheckBox, QFrame, QAbstractItemView, QButtonGroup,
    QStackedWidget
)
from PyQt6.QtCore import Qt, QThread, pyqtSignal, QRectF, QSettings
from PyQt6.QtGui import QIcon, QPixmap, QPainter, QColor, QLinearGradient, QPainterPath

import core_downloader

DARK_STYLESHEET = """
QMainWindow, QWidget { background-color: #1b1b1e; color: #d8dbe2; font-family: 'Segoe UI', 'Inter', sans-serif; font-size: 13px; }
QFrame#card { background-color: #23262e; border: 1px solid #373f51; border-radius: 12px; }
QLabel#sectionTitle { color: #58a4b0; font-size: 11px; font-weight: 700; letter-spacing: 0.8px; background: transparent; }
QLabel#pillOk { background-color: #213438; color: #58a4b0; border: 1px solid #58a4b0; border-radius: 11px; padding: 4px 10px; font-size: 11px; font-weight: 600; }
QLabel#pillWarn { background-color: #373f51; color: #d8dbe2; border: 1px solid #a9bcd0; border-radius: 11px; padding: 4px 10px; font-size: 11px; font-weight: 600; }
QLabel#pillMuted { background-color: #262932; color: #a9bcd0; border: 1px solid #373f51; border-radius: 11px; padding: 4px 10px; font-size: 11px; font-weight: 600; }
QLabel#thumbBox { background-color: #1b1b1e; border: 1px solid #373f51; border-radius: 8px; color: #a9bcd0; font-size: 12px; }
QLineEdit { background-color: #1b1b1e; border: 1px solid #373f51; border-radius: 8px; padding: 9px 14px; color: #d8dbe2; selection-background-color: #58a4b0; selection-color: #1b1b1e; }
QLineEdit:focus { border: 1px solid #58a4b0; background-color: #202228; }
QPushButton { background-color: #58a4b0; color: #1b1b1e; font-weight: 700; border-radius: 8px; padding: 8px 14px; border: 1px solid #58a4b0; }
QPushButton:hover { background-color: #6ab3be; border-color: #a9bcd0; }
QPushButton:pressed { background-color: #488b96; }
QPushButton#secondaryBtn { background-color: #373f51; color: #d8dbe2; font-weight: 600; border: 1px solid #49546b; }
QPushButton#secondaryBtn:hover { background-color: #434d63; border-color: #a9bcd0; }
QPushButton#accentBtn { background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #58a4b0, stop:1 #a9bcd0); color: #1b1b1e; font-weight: 700; border: 1px solid #a9bcd0; }
QPushButton#accentBtn:hover { background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #69b2bd, stop:1 #d8dbe2); }
QPushButton:disabled, QPushButton#secondaryBtn:disabled, QPushButton#accentBtn:disabled { background-color: #23262e; color: #667085; border: 1px solid #373f51; }
QPushButton#sectionTab { background-color: #23262e; color: #a9bcd0; font-weight: 700; border: 1px solid #373f51; border-radius: 9px; padding: 8px 20px; font-size: 13px; }
QPushButton#sectionTab:hover { background-color: #2c313d; color: #d8dbe2; border-color: #49546b; }
QPushButton#sectionTab:checked { background-color: #213438; color: #58a4b0; border: 1px solid #58a4b0; }
QPushButton#pinterestTab { background-color: #23262e; color: #a9bcd0; font-weight: 700; border: 1px solid #373f51; border-radius: 9px; padding: 8px 20px; font-size: 13px; }
QPushButton#pinterestTab:hover { background-color: #2c313d; color: #d8dbe2; border-color: #49546b; }
QPushButton#pinterestTab:checked { background-color: #3a2328; color: #f08a94; border: 1px solid #e07a84; }
QPushButton#instagramTab { background-color: #23262e; color: #a9bcd0; font-weight: 700; border: 1px solid #373f51; border-radius: 9px; padding: 8px 20px; font-size: 13px; }
QPushButton#instagramTab:hover { background-color: #2c313d; color: #d8dbe2; border-color: #49546b; }
QPushButton#instagramTab:checked { background-color: #34233b; color: #e293f2; border: 1px solid #c96fe0; }
QWidget#tableCell, QWidget#transparentBox { background: transparent; }
QTableWidget { background-color: #1b1b1e; alternate-background-color: #21242b; border: 1px solid #373f51; border-radius: 8px; gridline-color: transparent; outline: none; color: #d8dbe2; }
QTableWidget::item { padding: 6px 10px; border-bottom: 1px solid #2b303c; }
QTableWidget::item:selected { background-color: #373f51; color: #d8dbe2; }
QHeaderView::section { background-color: #2a2f3b; color: #a9bcd0; padding: 8px 10px; border: none; border-bottom: 1px solid #373f51; font-weight: 700; font-size: 12px; }
QTabWidget::pane { border: 1px solid #373f51; background-color: #23262e; border-radius: 10px; top: -1px; }
QTabBar::tab { background-color: #1b1b1e; color: #a9bcd0; padding: 9px 18px; border: 1px solid #373f51; border-bottom: none; border-top-left-radius: 8px; border-top-right-radius: 8px; margin-right: 6px; font-weight: 600; }
QTabBar::tab:hover { color: #d8dbe2; background-color: #2c313d; }
QTabBar::tab:selected { background-color: #23262e; color: #58a4b0; border: 1px solid #373f51; border-bottom: 1px solid #23262e; }
QComboBox { background-color: #1b1b1e; border: 1px solid #373f51; border-radius: 8px; padding: 6px 12px; color: #d8dbe2; }
QComboBox::drop-down { border: none; width: 22px; }
QComboBox QAbstractItemView { background-color: #23262e; border: 1px solid #373f51; selection-background-color: #58a4b0; selection-color: #1b1b1e; color: #d8dbe2; }
QCheckBox { spacing: 8px; color: #d8dbe2; background: transparent; }
QCheckBox::indicator { width: 16px; height: 16px; border-radius: 4px; border: 1px solid #373f51; background-color: #1b1b1e; }
QCheckBox::indicator:checked { background-color: #58a4b0; border-color: #a9bcd0; }
QProgressBar { border: none; border-radius: 5px; background-color: #373f51; max-height: 10px; min-height: 10px; }
QProgressBar::chunk { background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #58a4b0, stop:1 #a9bcd0); border-radius: 5px; }
QScrollBar:vertical { background: #1b1b1e; width: 10px; border-radius: 5px; }
QScrollBar::handle:vertical { background: #373f51; min-height: 24px; border-radius: 5px; }
QScrollBar::handle:vertical:hover { background: #58a4b0; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
"""

BTN_TEAL = (
    "QPushButton { background-color: #58a4b0; color: #1b1b1e; border: 1px solid #58a4b0; "
    "border-radius: 6px; padding: 4px 10px; font-size: 12px; font-weight: 700; }"
    "QPushButton:hover { background-color: #a9bcd0; border-color: #d8dbe2; }"
    "QPushButton:disabled { background-color: #23262e; color: #667085; border-color: #373f51; }"
)
BTN_SLATE = (
    "QPushButton { background-color: #373f51; color: #d8dbe2; border: 1px solid #49546b; "
    "border-radius: 6px; padding: 4px 10px; font-size: 12px; font-weight: 600; }"
    "QPushButton:hover { background-color: #434d63; border-color: #a9bcd0; }"
    "QPushButton:disabled { background-color: #23262e; color: #667085; border-color: #373f51; }"
)
BTN_DANGER = (
    "QPushButton { background-color: #7f2d36; color: #d8dbe2; border: 1px solid #a3434e; "
    "border-radius: 6px; padding: 4px 9px; font-size: 12px; font-weight: 700; }"
    "QPushButton:hover { background-color: #963742; }"
)


def get_asset_path(rel_path: str) -> str:
    """Resolve asset file path across PyInstaller bundle and source checkout."""
    meipass = getattr(sys, "_MEIPASS", None)
    for base_dir in (meipass, core_downloader.APP_DIR):
        if base_dir:
            cand = os.path.join(base_dir, rel_path)
            if os.path.isfile(cand):
                return cand
    return ""


def create_app_icon() -> QIcon:
    for rel in (os.path.join("assets", "logo.ico"), os.path.join("assets", "logo.png")):
        if path := get_asset_path(rel):
            icon = QIcon(path)
            if not icon.isNull():
                return icon

    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    grad = QLinearGradient(0, 0, 64, 64)
    grad.setColorAt(0.0, QColor("#373f51"))
    grad.setColorAt(1.0, QColor("#58a4b0"))
    p.setBrush(grad)
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(QRectF(2, 2, 60, 60), 14, 14)

    glyph = QPainterPath()
    glyph.moveTo(24, 19)
    glyph.lineTo(47, 32)
    glyph.lineTo(24, 45)
    glyph.closeSubpath()
    p.setBrush(QColor("#d8dbe2"))
    p.drawPath(glyph)
    p.end()
    return QIcon(pixmap)


PLATFORM_CONFIGS = {
    "youtube": {
        "label": "YouTube",
        "placeholder": "Paste YouTube video or playlist URL (e.g. https://youtu.be/...)",
        "inspect_text": "Inspect Formats",
        "meta_header": "YOUTUBE VIDEO METADATA",
        "empty_title": "Paste a YouTube link above to inspect all available resolutions and audio formats.",
        "quick_primary": "Queue Best Video + Audio",
        "quick_secondary": "Queue Best Untouched Audio",
        "video_tab": "Video Streams (All Qualities)",
        "audio_tab": "Audio Formats",
    },
    "pinterest": {
        "label": "Pinterest",
        "placeholder": "Paste Pinterest pin, carousel, or short link (e.g. https://www.pinterest.com/pin/... or https://pin.it/...)",
        "inspect_text": "Inspect Pin",
        "meta_header": "PINTEREST PIN METADATA",
        "empty_title": "Paste a Pinterest pin or carousel link above to inspect video qualities, pin images, and carousel slides.",
        "quick_primary": "Queue Best Video",
        "quick_secondary": "Download Pin Image",
        "quick_carousel": "Download Carousel (All)",
        "video_tab": "Pin Media (Video && Image)",
        "carousel_tab": "Carousel Slides",
        "audio_tab": "Audio Formats (Video Pins)",
    },
    "instagram": {
        "label": "Instagram",
        "placeholder": "Paste Instagram reel, post, or carousel URL (e.g. https://www.instagram.com/reel/... or /p/...)",
        "inspect_text": "Inspect Post",
        "meta_header": "INSTAGRAM MEDIA METADATA",
        "empty_title": "Paste an Instagram reel, post, or carousel link above to inspect videos, photos, and slides.",
        "quick_primary": "Queue Best Video",
        "quick_secondary": "Download Post Image",
        "quick_carousel": "Download Carousel (All)",
        "video_tab": "Post / Reel Media (Video && Image)",
        "carousel_tab": "Carousel Slides",
        "audio_tab": "Audio Formats (Reels / Video)",
    },
}


class BadgedTabButton(QWidget):
    """Section tab button with an ongoing-count badge anchored to its top-right corner."""

    def __init__(self, text: str, obj_name: str = "sectionTab"):
        super().__init__()
        self.setObjectName("transparentBox")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 6, 8, 0)
        lay.setSpacing(0)

        self.button = QPushButton(text)
        self.button.setObjectName(obj_name)
        self.button.setCheckable(True)
        self.button.setCursor(Qt.CursorShape.PointingHandCursor)
        lay.addWidget(self.button)

        self.badge = QLabel("0", self)
        self.badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.set_count(0)

    def set_count(self, count: int):
        self.badge.setText(str(count))
        if count > 0:
            self.badge.setStyleSheet(
                "background-color: #e05a67; color: #ffffff; border: 2px solid #1b1b1e; "
                "border-radius: 10px; font-size: 11px; font-weight: 800; padding: 0px 4px;"
            )
        else:
            self.badge.setStyleSheet(
                "background-color: #373f51; color: #a9bcd0; border: 2px solid #1b1b1e; "
                "border-radius: 10px; font-size: 11px; font-weight: 700; padding: 0px 4px;"
            )
        self._position_badge()

    def _position_badge(self):
        bw = max(20, self.badge.sizeHint().width() + 6)
        self.badge.setFixedSize(bw, 20)
        g = self.button.geometry()
        if g.width() > 0:
            self.badge.move(g.right() - bw + 7, max(0, g.top() - 6))
            self.badge.raise_()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._position_badge()


class InfoWorker(QThread):
    finished_signal = pyqtSignal(str, dict)
    error_signal = pyqtSignal(str, str)

    def __init__(self, platform: str, url: str, cookiefile: str = None, browser: str = None):
        super().__init__()
        self.platform, self.url, self.cookiefile, self.browser = platform, url, cookiefile, browser

    def run(self):
        try:
            info = core_downloader.fetch_video_info(
                self.url, self.cookiefile, self.browser, platform=self.platform
            )
            if thumb := info.get("thumbnail"):
                try:
                    with core_downloader.open_url(thumb, timeout=6) as resp:
                        info["_thumb_bytes"] = resp.read()
                except Exception:
                    pass
            self.finished_signal.emit(self.platform, info)
        except Exception as e:
            self.error_signal.emit(self.platform, str(e))


class DownloadWorker(QThread):
    update_signal = pyqtSignal(dict)

    def __init__(self, task: core_downloader.DownloadTask):
        super().__init__()
        self.task = task

    def run(self):
        try:
            core_downloader.execute_download(self.task, self.update_signal.emit)
        except Exception as e:
            self.task.status = "error"
            self.task.error_message = str(e)
            self.update_signal.emit(self.task.to_dict())


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Video Downloader")
        self.setWindowIcon(create_app_icon())
        self.resize(1080, 900)
        self.setMinimumSize(900, 740)
        self.setStyleSheet(DARK_STYLESHEET)

        self.platform_info: dict[str, dict | None] = {"youtube": None, "pinterest": None, "instagram": None}
        self.info_workers: dict[str, InfoWorker | None] = {"youtube": None, "pinterest": None, "instagram": None}
        self.sections: dict[str, dict] = {}
        self.settings = QSettings("VideoDownloader", "VideoDownloader")
        saved_dir = (self.settings.value("download_dir", "", type=str) or "").strip()
        self.download_dir = os.path.normpath(saved_dir) if saved_dir else core_downloader.DEFAULT_DOWNLOAD_DIR
        self.tasks: dict[str, core_downloader.DownloadTask] = {}
        self.task_order: list[str] = []
        self.workers: dict[str, DownloadWorker] = {}
        self.row_widgets: dict[str, dict] = {}

        self._build_ui()
        self.refresh_status_pills()

    def _make_card(self, padding: int = 14) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(padding, padding, padding, padding)
        lay.setSpacing(10)
        return card, lay

    def _make_button(self, text: str, slot, obj_name: str = None, enabled: bool = True, width: int = None) -> QPushButton:
        btn = QPushButton(text)
        if obj_name:
            btn.setObjectName(obj_name)
        btn.setEnabled(enabled)
        if width:
            btn.setFixedWidth(width)
        btn.clicked.connect(slot)
        return btn

    def _create_table(self, headers: list[str], resize_modes: list, row_height: int, last_width: int) -> QTableWidget:
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.verticalHeader().setVisible(False)
        table.verticalHeader().setDefaultSectionSize(row_height)
        table.setAlternatingRowColors(True)
        table.setShowGrid(False)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        hdr = table.horizontalHeader()
        for col, mode in enumerate(resize_modes):
            hdr.setSectionResizeMode(col, mode)
        table.setColumnWidth(len(headers) - 1, last_width)
        return table

    def _make_table_button(self, text: str, handler) -> QWidget:
        cell = QWidget()
        cell.setObjectName("tableCell")
        cell.setAutoFillBackground(False)
        lay = QHBoxLayout(cell)
        lay.setContentsMargins(8, 5, 8, 5)
        btn = QPushButton(text)
        btn.setStyleSheet(BTN_TEAL)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(handler)
        lay.addWidget(btn)
        return cell

    def _add_setting_row(self, parent_layout: QVBoxLayout, label: str, *widgets):
        row = QHBoxLayout()
        lbl = QLabel(label)
        lbl.setFixedWidth(165)
        row.addWidget(lbl)
        for w in widgets:
            row.addWidget(w)
        parent_layout.addLayout(row)

    def _build_platform_section(self, platform: str) -> QWidget:
        cfg = PLATFORM_CONFIGS[platform]
        page = QWidget()
        page.setObjectName("transparentBox")
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        # URL Search Card
        search_card, search_lay = self._make_card(12)
        url_row = QHBoxLayout()
        url_row.setSpacing(8)
        url_input = QLineEdit()
        url_input.setPlaceholderText(cfg["placeholder"])
        url_input.returnPressed.connect(lambda p=platform: self.fetch_info(p))
        inspect_btn = self._make_button(cfg["inspect_text"], lambda _=False, p=platform: self.fetch_info(p), width=150)
        url_row.addWidget(url_input, stretch=1)
        url_row.addWidget(self._make_button("Paste", lambda _=False, p=platform: self.paste_url(p), "secondaryBtn", width=84))
        url_row.addWidget(inspect_btn)
        search_lay.addLayout(url_row)
        lay.addWidget(search_card)

        # Metadata Card
        meta_card, meta_lay = self._make_card(14)
        meta_row = QHBoxLayout()
        meta_row.setSpacing(14)
        thumb_lbl = QLabel("No Preview")
        thumb_lbl.setObjectName("thumbBox")
        thumb_lbl.setFixedSize(192, 108)
        thumb_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)

        meta_right = QVBoxLayout()
        meta_right.setSpacing(6)
        meta_hdr = QLabel(cfg["meta_header"])
        meta_hdr.setObjectName("sectionTitle")
        title_lbl = QLabel(cfg["empty_title"])
        title_lbl.setWordWrap(True)
        title_lbl.setStyleSheet("font-size: 15px; font-weight: 700; color: #d8dbe2; background: transparent;")
        sub_lbl = QLabel("Waiting for URL...")
        sub_lbl.setStyleSheet("color: #a9bcd0; font-size: 12px; background: transparent;")

        is_social = platform in ("pinterest", "instagram")
        quick_row = QHBoxLayout()
        quick_row.setSpacing(8)
        quick_primary = self._make_button(
            cfg["quick_primary"],
            lambda _=False, p=platform: self._download_video(p),
            "accentBtn",
            False,
        )
        secondary_slot = (
            (lambda _=False, p=platform: self._download_best_image(p))
            if is_social
            else (lambda _=False, p=platform: self.download_audio_preset(p, "best_audio_original"))
        )
        quick_secondary = self._make_button(cfg["quick_secondary"], secondary_slot, "secondaryBtn", False)
        quick_row.addWidget(quick_primary)
        quick_row.addWidget(quick_secondary)

        quick_carousel = None
        if is_social:
            quick_carousel = self._make_button(
                cfg["quick_carousel"],
                lambda _=False, p=platform: self._download_carousel(p),
                "secondaryBtn",
                False,
            )
            quick_row.addWidget(quick_carousel)

        meta_right.addWidget(meta_hdr)
        meta_right.addWidget(title_lbl)
        meta_right.addWidget(sub_lbl)
        meta_right.addStretch()
        meta_right.addLayout(quick_row)
        meta_row.addWidget(thumb_lbl)
        meta_row.addLayout(meta_right, stretch=1)
        meta_lay.addLayout(meta_row)
        lay.addWidget(meta_card)

        # Format Tabs
        tabs = QTabWidget()
        S, R, F = QHeaderView.ResizeMode.Stretch, QHeaderView.ResizeMode.ResizeToContents, QHeaderView.ResizeMode.Fixed

        tab_video = QWidget()
        tab_video.setObjectName("transparentBox")
        tv_lay = QVBoxLayout(tab_video)
        tv_lay.setContentsMargins(14, 14, 14, 14)
        tv_lay.setSpacing(10)

        ctrl_row = QHBoxLayout()
        c_lbl = QLabel("Target Container:")
        c_lbl.setStyleSheet("color: #d8dbe2; font-weight: 600;")
        container_combo = QComboBox()
        container_combo.setMinimumWidth(200)
        container_combo.addItems(["MP4 (Stream-copy)", "MKV (Lossless Matroska)", "WebM"])
        hint = QLabel("Stream-copy (-c copy): zero quality loss")
        hint.setStyleSheet("color: #58a4b0; font-size: 12px;")
        ctrl_row.addWidget(c_lbl)
        ctrl_row.addWidget(container_combo)
        ctrl_row.addStretch()
        ctrl_row.addWidget(hint)

        video_headers = (
            ["Quality / Media", "Details", "Format / Codec", "Est. Size", "Action"]
            if is_social
            else ["Quality", "Framerate", "Codec", "Est. Total Size", "Action"]
        )
        video_table = self._create_table(video_headers, [S, R, S, R, F], 44, 175)
        tv_lay.addLayout(ctrl_row)
        tv_lay.addWidget(video_table)
        tabs.addTab(tab_video, cfg["video_tab"])

        carousel_table = None
        carousel_summary_lbl = None
        download_all_btn = None
        carousel_tab_idx = None
        if is_social:
            tab_carousel = QWidget()
            tab_carousel.setObjectName("transparentBox")
            tc_lay = QVBoxLayout(tab_carousel)
            tc_lay.setContentsMargins(14, 14, 14, 14)
            tc_lay.setSpacing(10)

            c_top = QHBoxLayout()
            carousel_summary_lbl = QLabel("No carousel slides loaded. Inspect a carousel URL to view all slides.")
            carousel_summary_lbl.setStyleSheet("color: #a9bcd0; font-size: 12px; font-weight: 600;")
            download_all_btn = self._make_button(
                "Download All Slides",
                lambda _=False, p=platform: self._download_carousel(p),
                "accentBtn",
                False,
            )
            c_top.addWidget(carousel_summary_lbl, stretch=1)
            c_top.addWidget(download_all_btn)

            carousel_table = self._create_table(
                ["Slide", "Type", "Quality / Dimensions", "Format / Size", "Action"],
                [R, R, S, R, F],
                44,
                175,
            )
            tc_lay.addLayout(c_top)
            tc_lay.addWidget(carousel_table)
            carousel_tab_idx = tabs.addTab(tab_carousel, cfg["carousel_tab"])

        tab_audio = QWidget()
        tab_audio.setObjectName("transparentBox")
        ta_lay = QVBoxLayout(tab_audio)
        ta_lay.setContentsMargins(14, 14, 14, 14)
        audio_table = self._create_table(["Format / Preset", "Quality Tier", "Description", "Action"], [S, R, S, F], 44, 190)
        ta_lay.addWidget(audio_table)
        tabs.addTab(tab_audio, cfg["audio_tab"])
        lay.addWidget(tabs, stretch=1)

        self.sections[platform] = {
            "url_input": url_input,
            "inspect_btn": inspect_btn,
            "thumb_lbl": thumb_lbl,
            "title_lbl": title_lbl,
            "sub_lbl": sub_lbl,
            "quick_primary": quick_primary,
            "quick_secondary": quick_secondary,
            "quick_carousel": quick_carousel,
            "tabs": tabs,
            "carousel_tab_idx": carousel_tab_idx,
            "carousel_summary_lbl": carousel_summary_lbl,
            "download_all_btn": download_all_btn,
            "carousel_table": carousel_table,
            "container_combo": container_combo,
            "video_table": video_table,
            "audio_table": audio_table,
        }
        return page

    def _build_queue_section(self) -> QWidget:
        page = QWidget()
        page.setObjectName("transparentBox")
        page_lay = QVBoxLayout(page)
        page_lay.setContentsMargins(0, 0, 0, 0)

        S, R, F = QHeaderView.ResizeMode.Stretch, QHeaderView.ResizeMode.ResizeToContents, QHeaderView.ResizeMode.Fixed
        queue_card, queue_lay = self._make_card(14)
        q_top = QHBoxLayout()
        q_top.setSpacing(10)
        q_hdr = QLabel("DOWNLOAD QUEUE")
        q_hdr.setObjectName("sectionTitle")
        self.queue_summary_lbl = QLabel("No active or queued downloads.")
        self.queue_summary_lbl.setStyleSheet("color: #a9bcd0; font-weight: 600; background: transparent;")

        par_lbl = QLabel("Parallel:")
        par_lbl.setStyleSheet("color: #a9bcd0; font-weight: 600; background: transparent;")
        self.concurrency_combo = QComboBox()
        self.concurrency_combo.addItems(["1 file", "2 files", "3 files"])
        self.concurrency_combo.setCurrentIndex(1)  # Default: 2 concurrent downloads
        self.concurrency_combo.currentIndexChanged.connect(self._dispatch_queue)

        q_top.addWidget(q_hdr)
        q_top.addWidget(self.queue_summary_lbl, stretch=1)
        q_top.addWidget(par_lbl)
        q_top.addWidget(self.concurrency_combo)
        q_top.addWidget(self._make_button("Open Folder", self.open_download_folder, "secondaryBtn"))
        q_top.addWidget(self._make_button("Clear Done", self.clear_completed, "secondaryBtn"))

        self.queue_table = self._create_table(
            ["File / Status", "Progress", "Speed / ETA", "Controls"],
            [S, F, R, F],
            56,
            235,
        )
        self.queue_table.setColumnWidth(1, 210)

        queue_lay.addLayout(q_top)
        queue_lay.addWidget(self.queue_table, stretch=1)
        page_lay.addWidget(queue_card)
        return page

    def _build_settings_section(self) -> QWidget:
        page = QWidget()
        page.setObjectName("transparentBox")
        page_lay = QVBoxLayout(page)
        page_lay.setContentsMargins(0, 0, 0, 0)

        card, ts_lay = self._make_card(18)
        hdr = QLabel("GLOBAL DOWNLOAD & AUTHENTICATION SETTINGS")
        hdr.setObjectName("sectionTitle")
        ts_lay.addWidget(hdr)

        self.dir_input = QLineEdit(self.download_dir)
        self.dir_input.editingFinished.connect(self._on_download_dir_edited)
        self._add_setting_row(
            ts_lay, "Download Folder:", self.dir_input,
            self._make_button("Browse...", self.browse_folder, "secondaryBtn"),
            self._make_button("Reset", self.reset_download_folder, "secondaryBtn"),
        )

        default_cookie = core_downloader.DEFAULT_COOKIE_FILE if os.path.exists(core_downloader.DEFAULT_COOKIE_FILE) else ""
        self.cookie_input = QLineEdit(default_cookie)
        self.cookie_input.setPlaceholderText("Select cookies.txt if YouTube, Pinterest, or Instagram requires authentication")
        self.cookie_input.textChanged.connect(self.refresh_status_pills)
        self._add_setting_row(
            ts_lay, "Cookies File (Optional):", self.cookie_input,
            self._make_button("Select cookies.txt...", self.browse_cookies, "secondaryBtn"),
            self._make_button("Clear", self.cookie_input.clear, "secondaryBtn"),
        )

        self.browser_combo = QComboBox()
        self.browser_combo.setMinimumWidth(190)
        self.browser_combo.addItems(["None", "Chrome", "Edge", "Firefox", "Brave"])
        browser_row = QHBoxLayout()
        b_lbl = QLabel("Browser Cookies:")
        b_lbl.setFixedWidth(165)
        browser_row.addWidget(b_lbl)
        browser_row.addWidget(self.browser_combo)
        browser_row.addStretch()
        ts_lay.addLayout(browser_row)

        self.embed_thumb_cb = QCheckBox("Embed Video Thumbnail / Cover Art")
        self.embed_sub_cb = QCheckBox("Embed English Subtitles (if available)")
        ts_lay.addWidget(self.embed_thumb_cb)
        ts_lay.addWidget(self.embed_sub_cb)

        note = QLabel("These settings apply to YouTube, Pinterest, and Instagram downloads.")
        note.setStyleSheet("color: #a9bcd0; font-size: 12px; background: transparent;")
        ts_lay.addWidget(note)
        ts_lay.addStretch()
        page_lay.addWidget(card)
        return page

    def _switch_section(self, index: int):
        self.section_stack.setCurrentIndex(index)

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setSpacing(12)
        root.setContentsMargins(18, 16, 18, 16)

        # Header
        header = QHBoxLayout()
        header.setSpacing(10)

        if logo_path := get_asset_path(os.path.join("assets", "logo.png")):
            logo_lbl = QLabel()
            logo_lbl.setObjectName("transparentBox")
            logo_lbl.setFixedSize(42, 42)
            logo_pix = QPixmap(logo_path).scaled(
                42, 42, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
            )
            logo_lbl.setPixmap(logo_pix)
            header.addWidget(logo_lbl, alignment=Qt.AlignmentFlag.AlignVCenter)

        header_left = QVBoxLayout()
        header_left.setSpacing(2)
        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        title_lbl = QLabel("Video Downloader")
        title_lbl.setStyleSheet("font-size: 20px; font-weight: 700; color: #d8dbe2;")
        title_row.addWidget(title_lbl)
        title_row.addStretch()

        sub_lbl = QLabel("Bit-for-bit lossless muxing  •  YouTube, Pinterest & Instagram  •  Multi-file queue & pause/resume")
        sub_lbl.setStyleSheet("font-size: 12px; color: #a9bcd0;")
        header_left.addLayout(title_row)
        header_left.addWidget(sub_lbl)

        self.ffmpeg_pill = QLabel("Checking FFmpeg...")
        self.cookie_pill = QLabel("Anonymous Mode")
        header.addLayout(header_left)
        header.addStretch()
        header.addWidget(self.ffmpeg_pill, alignment=Qt.AlignmentFlag.AlignVCenter)
        header.addWidget(self.cookie_pill, alignment=Qt.AlignmentFlag.AlignVCenter)
        root.addLayout(header)

        # Section Tab Switcher Bar
        switcher_row = QHBoxLayout()
        switcher_row.setSpacing(8)
        self.section_group = QButtonGroup(self)
        self.section_group.setExclusive(True)

        self.yt_tab_btn = QPushButton("YouTube")
        self.yt_tab_btn.setObjectName("sectionTab")
        self.yt_tab_btn.setCheckable(True)
        self.yt_tab_btn.setChecked(True)
        self.yt_tab_btn.setCursor(Qt.CursorShape.PointingHandCursor)

        self.pin_tab_btn = QPushButton("Pinterest")
        self.pin_tab_btn.setObjectName("pinterestTab")
        self.pin_tab_btn.setCheckable(True)
        self.pin_tab_btn.setCursor(Qt.CursorShape.PointingHandCursor)

        self.ig_tab_btn = QPushButton("Instagram")
        self.ig_tab_btn.setObjectName("instagramTab")
        self.ig_tab_btn.setCheckable(True)
        self.ig_tab_btn.setCursor(Qt.CursorShape.PointingHandCursor)

        self.queue_tab_wrap = BadgedTabButton("Download Queue", "sectionTab")
        self.queue_tab_btn = self.queue_tab_wrap.button

        self.settings_tab_btn = QPushButton("Settings")
        self.settings_tab_btn.setObjectName("sectionTab")
        self.settings_tab_btn.setCheckable(True)
        self.settings_tab_btn.setCursor(Qt.CursorShape.PointingHandCursor)

        for idx, btn in enumerate((self.yt_tab_btn, self.pin_tab_btn, self.ig_tab_btn, self.queue_tab_btn, self.settings_tab_btn)):
            self.section_group.addButton(btn, idx)
            btn.clicked.connect(lambda _=False, i=idx: self._switch_section(i))

        switcher_row.addWidget(self.yt_tab_btn, alignment=Qt.AlignmentFlag.AlignBottom)
        switcher_row.addWidget(self.pin_tab_btn, alignment=Qt.AlignmentFlag.AlignBottom)
        switcher_row.addWidget(self.ig_tab_btn, alignment=Qt.AlignmentFlag.AlignBottom)
        switcher_row.addStretch()
        switcher_row.addWidget(self.queue_tab_wrap, alignment=Qt.AlignmentFlag.AlignBottom)
        switcher_row.addWidget(self.settings_tab_btn, alignment=Qt.AlignmentFlag.AlignBottom)
        root.addLayout(switcher_row)

        # Stacked Platform, Download Queue, & Settings Sections
        self.section_stack = QStackedWidget()
        self.section_stack.addWidget(self._build_platform_section("youtube"))
        self.section_stack.addWidget(self._build_platform_section("pinterest"))
        self.section_stack.addWidget(self._build_platform_section("instagram"))
        self.section_stack.addWidget(self._build_queue_section())
        self.section_stack.addWidget(self._build_settings_section())
        root.addWidget(self.section_stack, stretch=1)

        # Compact Bottom Status Strip
        status_bar, sb_lay = self._make_card(10)
        sb_row = QHBoxLayout()
        sb_row.setSpacing(10)
        self.status_lbl = QLabel("Ready. Paste a YouTube, Pinterest, or Instagram link to begin.")
        self.status_lbl.setStyleSheet("color: #58a4b0; font-weight: 600; background: transparent;")
        sb_row.addWidget(self.status_lbl, stretch=1)
        sb_row.addWidget(self._make_button("Open Folder", self.open_download_folder, "secondaryBtn"))
        sb_lay.addLayout(sb_row)
        root.addWidget(status_bar)

    def refresh_status_pills(self):
        if core_downloader.find_ffmpeg():
            self.ffmpeg_pill.setText("FFmpeg Ready")
            self.ffmpeg_pill.setObjectName("pillOk")
        else:
            self.ffmpeg_pill.setText("FFmpeg Missing")
            self.ffmpeg_pill.setObjectName("pillWarn")
            self.status_lbl.setText("Warning: ffmpeg not found on PATH or next to app.")

        cookie_path = self.cookie_input.text().strip() if hasattr(self, "cookie_input") else ""
        if cookie_path and os.path.exists(cookie_path):
            self.cookie_pill.setText("Cookies Active")
            self.cookie_pill.setObjectName("pillOk")
        else:
            self.cookie_pill.setText("Anonymous Mode")
            self.cookie_pill.setObjectName("pillMuted")

        for pill in (self.ffmpeg_pill, self.cookie_pill):
            pill.style().unpolish(pill)
            pill.style().polish(pill)

    def _active_download_dir(self) -> str:
        if folder := self.dir_input.text().strip():
            return os.path.normpath(folder)
        return self.download_dir

    def _save_download_dir(self, folder: str):
        norm = os.path.normpath(folder)
        self.download_dir = norm
        self.settings.setValue("download_dir", norm)
        self.settings.sync()

    def _on_download_dir_edited(self):
        if folder := self.dir_input.text().strip():
            self._save_download_dir(folder)
        else:
            self.dir_input.setText(self.download_dir)

    def _selected_browser(self) -> str | None:
        b = self.browser_combo.currentText().lower()
        return None if b == "none" else b

    def _max_concurrent(self) -> int:
        return self.concurrency_combo.currentIndex() + 1

    def paste_url(self, platform: str = "youtube"):
        if text := QApplication.clipboard().text().strip():
            self.sections[platform]["url_input"].setText(text)
            self.fetch_info(platform)

    def browse_folder(self):
        start_dir = self._active_download_dir()
        if not os.path.isdir(start_dir):
            start_dir = core_downloader.DEFAULT_DOWNLOAD_DIR if os.path.isdir(core_downloader.DEFAULT_DOWNLOAD_DIR) else core_downloader.APP_DIR
        if folder := QFileDialog.getExistingDirectory(self, "Select Download Folder", start_dir):
            self._save_download_dir(folder)
            self.dir_input.setText(self.download_dir)

    def reset_download_folder(self):
        self._save_download_dir(core_downloader.DEFAULT_DOWNLOAD_DIR)
        self.dir_input.setText(self.download_dir)

    def browse_cookies(self):
        if file := QFileDialog.getOpenFileName(self, "Select cookies.txt", "", "Text Files (*.txt);;All Files (*)")[0]:
            self.cookie_input.setText(file)

    def fetch_info(self, platform: str = "youtube"):
        prev = self.info_workers.get(platform)
        if prev and prev.isRunning():
            return
        sec = self.sections[platform]
        cfg = PLATFORM_CONFIGS[platform]
        url = sec["url_input"].text().strip()
        if not url:
            QMessageBox.warning(self, "Warning", f"Please enter a {cfg['label']} URL.")
            return
        sec["inspect_btn"].setEnabled(False)
        sec["inspect_btn"].setText("Inspecting...")
        self.status_lbl.setText(f"Extracting {cfg['label']} metadata & available formats...")

        worker = InfoWorker(platform, url, self.cookie_input.text().strip() or None, self._selected_browser())
        worker.finished_signal.connect(self.on_info_loaded)
        worker.error_signal.connect(self.on_info_error)
        self.info_workers[platform] = worker
        worker.start()

    def on_info_loaded(self, platform: str, info: dict):
        sec = self.sections[platform]
        cfg = PLATFORM_CONFIGS[platform]
        sec["inspect_btn"].setEnabled(True)
        sec["inspect_btn"].setText(cfg["inspect_text"])
        self.platform_info[platform] = info

        is_social = platform in ("pinterest", "instagram")
        sec["title_lbl"].setText(info.get("title", "Untitled"))
        stat_text = (
            f"{info.get('channel')}  •  {info.get('formatted_duration')}"
            if is_social and info.get("view_count") == "Unknown"
            else f"{info.get('channel')}  •  {info.get('formatted_duration')}  •  {info.get('view_count')}"
        )
        sec["sub_lbl"].setText(stat_text)

        pix = QPixmap()
        if info.get("_thumb_bytes") and pix.loadFromData(info["_thumb_bytes"]):
            sec["thumb_lbl"].setPixmap(
                pix.scaled(sec["thumb_lbl"].size(), Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
            )
        else:
            sec["thumb_lbl"].setPixmap(QPixmap())
            sec["thumb_lbl"].setText("Preview N/A")

        streams = info.get("video_streams", [])
        images = info.get("image_streams", []) if is_social else []
        carousel = info.get("carousel_items", []) if is_social else []
        sec["quick_primary"].setEnabled(bool(streams))
        sec["quick_secondary"].setEnabled(bool(images) if is_social else True)

        if is_social:
            if sec["quick_carousel"]:
                sec["quick_carousel"].setEnabled(bool(carousel))
                sec["quick_carousel"].setText(
                    f"Download Carousel ({len(carousel)})" if carousel else cfg["quick_carousel"]
                )
            self._populate_carousel_tab(platform, carousel)

            parts = [f"{len(streams)} video stream(s)", f"{len(images)} image option(s)"]
            if carousel:
                parts.append(f"{len(carousel)} carousel slide(s)")
            self.status_lbl.setText(f"Loaded {cfg['label']} media ({', '.join(parts)}).")
        else:
            self.status_lbl.setText(f"Loaded {len(streams)} video qualities. Click any format to add to queue.")

        vtable = sec["video_table"]
        total_rows = len(streams) + len(images)
        vtable.setRowCount(total_rows)

        for row, s in enumerate(streams):
            q_item = QTableWidgetItem(s.get("quality_label", ""))
            font = q_item.font()
            font.setBold(True)
            q_item.setFont(font)
            if s.get("height", 0) >= 2160:
                q_item.setForeground(QColor("#58a4b0"))
            elif s.get("height", 0) >= 1080:
                q_item.setForeground(QColor("#a9bcd0"))

            vtable.setItem(row, 0, q_item)
            vtable.setItem(row, 1, QTableWidgetItem(f"{s.get('fps', 30)} fps"))
            vtable.setItem(row, 2, QTableWidgetItem(s.get("vcodec", "")))
            vtable.setItem(row, 3, QTableWidgetItem(s.get("formatted_size", "")))

            fid, sz = s.get("format_id"), s.get("total_estimated_size", 0)
            lbl = s.get("quality_label", "Video")
            is_vo = s.get("is_video_only", True)
            btn_lbl = f"Download {s.get('height')}p" if s.get("height") else "Download Video"
            vtable.setCellWidget(
                row, 4,
                self._make_table_button(
                    btn_lbl,
                    lambda _=False, p=platform, f=fid, z=sz, ql=lbl, vo=is_vo: self._download_video(p, f, z, ql, vo),
                ),
            )

        for idx, img in enumerate(images):
            row = len(streams) + idx
            q_item = QTableWidgetItem(img.get("quality_label", "Image"))
            font = q_item.font()
            font.setBold(True)
            q_item.setFont(font)
            q_item.setForeground(QColor("#e293f2" if platform == "instagram" else "#f08a94"))

            vtable.setItem(row, 0, q_item)
            vtable.setItem(row, 1, QTableWidgetItem(img.get("dimensions", "Image")))
            vtable.setItem(row, 2, QTableWidgetItem(img.get("ext", "jpg").upper()))
            vtable.setItem(row, 3, QTableWidgetItem("Direct Image"))
            vtable.setCellWidget(
                row, 4,
                self._make_table_button(
                    "Download Image",
                    lambda _=False, p=platform, im=img: self._download_image(p, im),
                ),
            )

        atable = sec["audio_table"]
        if is_social and not streams:
            atable.setRowCount(0)
        else:
            presets = info.get("audio_presets", [])
            atable.setRowCount(len(presets))
            for row, pr in enumerate(presets):
                name_item = QTableWidgetItem(pr.get("name", ""))
                font = name_item.font()
                font.setBold(True)
                name_item.setFont(font)

                tier_item = QTableWidgetItem("Lossless" if pr.get("lossless") else "High Quality")
                tier_item.setForeground(QColor("#58a4b0" if pr.get("lossless") else "#a9bcd0"))

                atable.setItem(row, 0, name_item)
                atable.setItem(row, 1, tier_item)
                atable.setItem(row, 2, QTableWidgetItem(pr.get("description", "")))

                pid = pr.get("id")
                atable.setCellWidget(
                    row, 3,
                    self._make_table_button(
                        f"Download {pr.get('ext', '').upper()}",
                        lambda _=False, p=platform, i=pid: self.download_audio_preset(p, i),
                    ),
                )

    def on_info_error(self, platform: str, err_msg: str):
        sec = self.sections[platform]
        cfg = PLATFORM_CONFIGS[platform]
        sec["inspect_btn"].setEnabled(True)
        sec["inspect_btn"].setText(cfg["inspect_text"])
        self.status_lbl.setText(f"{cfg['label']} error: {err_msg}")
        QMessageBox.critical(self, f"Error Fetching {cfg['label']} Media", err_msg)

    def _selected_container(self, platform: str) -> str:
        text = self.sections[platform]["container_combo"].currentText().lower()
        return "mkv" if "mkv" in text else ("webm" if "webm" in text else "mp4")

    def _download_video(
        self,
        platform: str = "youtube",
        format_id: str = None,
        expected_size: int = 0,
        quality_label: str = "Best",
        is_video_only: bool = True,
    ):
        info = self.platform_info.get(platform)
        if not info:
            return
        if not format_id:
            streams = info.get("video_streams") or []
            if streams:
                format_id = streams[0].get("format_id")
                expected_size = streams[0].get("total_estimated_size", 0)
                quality_label = streams[0].get("quality_label", "Best")
                is_video_only = streams[0].get("is_video_only", True)
        tag = PLATFORM_CONFIGS[platform]["label"]
        title = f"{info.get('title', 'Video')} [{tag} • {quality_label}]"
        self.enqueue_download(platform, {
            "mode": "video",
            "format_id": format_id,
            "is_video_only": is_video_only,
            "container": self._selected_container(platform),
            "download_dir": self._active_download_dir(),
            "embed_thumbnail": self.embed_thumb_cb.isChecked(),
            "embed_subtitles": self.embed_sub_cb.isChecked(),
            "expected_size": expected_size,
        }, title)

    def _download_best_image(self, platform: str = "pinterest"):
        info = self.platform_info.get(platform)
        if not info:
            return
        images = info.get("image_streams") or []
        if images:
            self._download_image(platform, images[0])

    def _populate_carousel_tab(self, platform: str, carousel: list[dict]):
        sec = self.sections[platform]
        cfg = PLATFORM_CONFIGS[platform]
        ctable = sec.get("carousel_table")
        if ctable is None:
            return

        tab_idx = sec.get("carousel_tab_idx")
        tabs = sec.get("tabs")
        if tabs is not None and tab_idx is not None:
            tabs.setTabText(
                tab_idx,
                f"{cfg['carousel_tab']} ({len(carousel)})" if carousel else cfg["carousel_tab"],
            )
            tabs.setCurrentIndex(tab_idx if carousel else 0)

        sec["download_all_btn"].setEnabled(bool(carousel))
        if not carousel:
            sec["carousel_summary_lbl"].setText("No carousel slides found for this URL.")
            ctable.setRowCount(0)
            return

        n_img = sum(1 for item in carousel if item.get("media_type") == "image")
        n_vid = sum(1 for item in carousel if item.get("media_type") == "video")
        sec["carousel_summary_lbl"].setText(
            f"{len(carousel)} carousel slide(s) found ({n_vid} video, {n_img} image)."
        )
        ctable.setRowCount(len(carousel))
        for row, slide in enumerate(carousel):
            idx = slide.get("slide_index", row + 1)
            mtype = slide.get("media_type", "image")
            slide_item = QTableWidgetItem(f"Slide {idx}")
            font = slide_item.font()
            font.setBold(True)
            slide_item.setFont(font)

            type_item = QTableWidgetItem("Video" if mtype == "video" else "Image")
            type_item.setForeground(QColor("#58a4b0" if mtype == "video" else "#f08a94"))

            fmt_size = f"{slide.get('format_label', 'MEDIA')}  •  {slide.get('formatted_size', '')}"
            ctable.setItem(row, 0, slide_item)
            ctable.setItem(row, 1, type_item)
            ctable.setItem(row, 2, QTableWidgetItem(f"{slide.get('quality_label', '')}  ({slide.get('details', '')})"))
            ctable.setItem(row, 3, QTableWidgetItem(fmt_size))
            ctable.setCellWidget(
                row, 4,
                self._make_table_button(
                    "Download Slide",
                    lambda _=False, p=platform, sl=slide: self._download_carousel_slide(p, sl),
                ),
            )

    def _download_image(self, platform: str, img: dict, slide_index: int | None = None, item_id: str = ""):
        info = self.platform_info.get(platform)
        if not info or not img.get("url"):
            return
        tag = PLATFORM_CONFIGS[platform]["label"]
        raw_title = info.get("title") or f"{tag} Media"
        label = f"Slide {slide_index}" if slide_index else (img.get("quality_label") or "Image")
        opts = {
            "mode": "image",
            "image_url": img["url"],
            "image_ext": img.get("ext", "jpg"),
            "raw_title": raw_title,
            "item_id": item_id or info.get("pin_id") or "",
            "download_dir": self._active_download_dir(),
        }
        if slide_index:
            opts["slide_index"] = slide_index
        if platform == "instagram":
            opts["http_headers"] = {"Referer": "https://www.instagram.com/"}
        self.enqueue_download(platform, opts, f"{raw_title} [{tag} • {label}]")

    def _download_carousel_slide(self, platform: str, slide: dict):
        info = self.platform_info.get(platform)
        if not info:
            return
        slide_idx = slide.get("slide_index", 1)
        if slide.get("media_type") == "image":
            images = slide.get("image_streams") or []
            if images:
                self._download_image(platform, images[0], slide_index=slide_idx, item_id=slide.get("item_id") or "")
            return

        tag = PLATFORM_CONFIGS[platform]["label"]
        raw_title = slide.get("title") or info.get("title") or f"{tag} Carousel"
        q_lbl = slide.get("quality_label") or "Video"
        opts = {
            "mode": "video",
            "format_id": slide.get("format_id"),
            "is_video_only": slide.get("is_video_only", False),
            "container": self._selected_container(platform),
            "download_dir": self._active_download_dir(),
            "embed_thumbnail": self.embed_thumb_cb.isChecked(),
            "embed_subtitles": self.embed_sub_cb.isChecked(),
            "expected_size": slide.get("expected_size", 0),
            "raw_title": raw_title,
            "item_id": slide.get("item_id") or info.get("pin_id") or "",
            "slide_index": slide_idx,
        }
        if slide.get("direct_video_url"):
            opts["direct_video_url"] = slide["direct_video_url"]
        else:
            opts["playlist_index"] = slide_idx
        if slide.get("http_headers"):
            opts["http_headers"] = slide["http_headers"]
        self.enqueue_download(
            platform,
            opts,
            f"{raw_title} [{tag} • Slide {slide_idx} • {q_lbl}]",
            override_url=slide.get("webpage_url") or info.get("webpage_url"),
        )

    def _download_carousel(self, platform: str):
        info = self.platform_info.get(platform)
        if not info:
            return
        carousel = info.get("carousel_items") or []
        if not carousel:
            return
        for slide in carousel:
            self._download_carousel_slide(platform, slide)
        self.status_lbl.setText(f"Queued {len(carousel)} carousel slide(s) for download.")

    def download_audio_preset(self, platform: str, preset_id: str):
        info = self.platform_info.get(platform)
        if not info:
            return
        preset = core_downloader.AUDIO_PRESET_MAP.get(preset_id, {})
        ext = preset.get("ext", "audio").upper()
        tag = PLATFORM_CONFIGS[platform]["label"]
        title = f"{info.get('title', 'Audio')} [{tag} • {ext}]"
        self.enqueue_download(platform, {
            "mode": "audio",
            "audio_preset": preset_id,
            "download_dir": self._active_download_dir(),
            "expected_size": info.get("best_audio_size", 0),
        }, title)

    def enqueue_download(self, platform: str, options: dict, display_title: str, override_url: str = None):
        info = self.platform_info.get(platform) or {}
        url = override_url or info.get("webpage_url") or self.sections[platform]["url_input"].text().strip()
        options["cookiefile"] = self.cookie_input.text().strip() or None
        options["browser"] = self._selected_browser()

        task_id = uuid.uuid4().hex[:8]
        task = core_downloader.DownloadTask(url, options, task_id=task_id, title=display_title)
        self.tasks[task_id] = task
        self.task_order.insert(0, task_id)
        self._rebuild_queue_rows()
        self._dispatch_queue()

    def _rebuild_queue_rows(self):
        """Render queue rows in newest-first order while preserving task controls."""
        self.queue_table.setRowCount(len(self.task_order))
        self.row_widgets.clear()
        for row, tid in enumerate(self.task_order):
            task = self.tasks[tid]
            self._populate_queue_row(row, task)
            self._update_queue_row(task.to_dict())

    def _populate_queue_row(self, row: int, task: core_downloader.DownloadTask):
        tid = task.task_id

        # Col 0: Title + Status
        info_cell = QWidget()
        info_cell.setObjectName("tableCell")
        info_cell.setAutoFillBackground(False)
        info_lay = QVBoxLayout(info_cell)
        info_lay.setContentsMargins(6, 4, 6, 4)
        info_lay.setSpacing(2)
        title_lbl = QLabel(task.title)
        title_lbl.setStyleSheet("color: #d8dbe2; font-weight: 700; font-size: 12px; background: transparent;")
        status_lbl = QLabel("Queued")
        status_lbl.setStyleSheet("color: #a9bcd0; font-size: 11px; background: transparent;")
        info_lay.addWidget(title_lbl)
        info_lay.addWidget(status_lbl)
        self.queue_table.setCellWidget(row, 0, info_cell)

        # Col 1: Progress bar + size text
        prog_cell = QWidget()
        prog_cell.setObjectName("tableCell")
        prog_cell.setAutoFillBackground(False)
        prog_lay = QVBoxLayout(prog_cell)
        prog_lay.setContentsMargins(8, 8, 8, 6)
        prog_lay.setSpacing(4)
        pbar = QProgressBar()
        pbar.setTextVisible(False)
        pbar.setValue(int(task.progress))
        meta_lbl = QLabel("0%")
        meta_lbl.setStyleSheet("color: #a9bcd0; font-size: 11px; background: transparent;")
        prog_lay.addWidget(pbar)
        prog_lay.addWidget(meta_lbl)
        self.queue_table.setCellWidget(row, 1, prog_cell)

        # Col 2: Speed / ETA
        speed_item = QTableWidgetItem("--")
        speed_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        self.queue_table.setItem(row, 2, speed_item)

        # Col 3: Controls (Pause/Resume, Open, Cancel/Remove)
        ctrl_cell = QWidget()
        ctrl_cell.setObjectName("tableCell")
        ctrl_cell.setAutoFillBackground(False)
        ctrl_lay = QHBoxLayout(ctrl_cell)
        ctrl_lay.setContentsMargins(6, 8, 6, 8)
        ctrl_lay.setSpacing(6)

        pause_btn = QPushButton("Pause")
        pause_btn.setStyleSheet(BTN_SLATE)
        pause_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        pause_btn.clicked.connect(lambda _=False, t=tid: self.toggle_pause_resume(t))

        open_btn = QPushButton("Open")
        open_btn.setStyleSheet(BTN_TEAL)
        open_btn.setEnabled(False)
        open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        open_btn.clicked.connect(lambda _=False, t=tid: self.open_task_file(t))

        cancel_btn = QPushButton("✕")
        cancel_btn.setFixedWidth(34)
        cancel_btn.setToolTip("Cancel or remove from queue")
        cancel_btn.setStyleSheet(BTN_DANGER)
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.clicked.connect(lambda _=False, t=tid: self.cancel_or_remove_task(t))

        ctrl_lay.addWidget(pause_btn)
        ctrl_lay.addWidget(open_btn)
        ctrl_lay.addWidget(cancel_btn)
        self.queue_table.setCellWidget(row, 3, ctrl_cell)

        self.row_widgets[tid] = {
            "row": row,
            "title_lbl": title_lbl,
            "status_lbl": status_lbl,
            "pbar": pbar,
            "meta_lbl": meta_lbl,
            "speed_item": speed_item,
            "pause_btn": pause_btn,
            "open_btn": open_btn,
            "cancel_btn": cancel_btn,
        }

    def _dispatch_queue(self):
        """Start queued tasks up to the selected concurrency limit (1-3)."""
        limit = self._max_concurrent()
        active = sum(1 for t in self.tasks.values() if t.status in ("downloading", "merging") or t.task_id in self.workers)

        # Start oldest queued task first (reverse of task_order)
        for tid in reversed(self.task_order):
            if active >= limit:
                break
            task = self.tasks[tid]
            if task.status == "queued" and tid not in self.workers:
                worker = DownloadWorker(task)
                worker.update_signal.connect(self._on_task_update)
                worker.finished.connect(lambda t=tid: self._on_worker_finished(t))
                self.workers[tid] = worker
                task.status = "downloading"
                active += 1
                self._update_queue_row(task.to_dict())
                worker.start()

        self._refresh_queue_summary()

    def _on_task_update(self, data: dict):
        self._update_queue_row(data)
        self._refresh_queue_summary()

    def _on_worker_finished(self, tid: str):
        worker = self.workers.pop(tid, None)
        if worker:
            worker.deleteLater()
        if tid in self.tasks:
            self._update_queue_row(self.tasks[tid].to_dict())
        self._dispatch_queue()

    def _update_queue_row(self, data: dict):
        tid = data.get("task_id")
        w = self.row_widgets.get(tid)
        if not w:
            return

        status = data.get("status", "queued")
        prog = data.get("progress", 0.0)
        w["pbar"].setValue(int(prog))

        dl_fmt, tot_fmt = data.get("downloaded_formatted", "--"), data.get("total_formatted", "--")
        w["meta_lbl"].setText(f"{prog}%  •  {dl_fmt} / {tot_fmt}" if tot_fmt != "Unknown size" else f"{prog}%")

        if status == "queued":
            w["status_lbl"].setText("Queued — waiting for parallel slot")
            w["status_lbl"].setStyleSheet("color: #a9bcd0; font-size: 11px; background: transparent;")
            w["speed_item"].setText("Queued")
            w["pause_btn"].setText("Pause")
            w["pause_btn"].setEnabled(True)
            w["open_btn"].setEnabled(False)
        elif status == "downloading":
            w["status_lbl"].setText(f"Downloading: {data.get('filename') or 'stream'}")
            w["status_lbl"].setStyleSheet("color: #58a4b0; font-size: 11px; background: transparent;")
            w["speed_item"].setText(f"{data.get('speed', '--')}\nETA {data.get('eta', '--:--')}")
            w["pause_btn"].setText("Pause")
            w["pause_btn"].setEnabled(True)
            w["open_btn"].setEnabled(False)
        elif status == "merging":
            w["status_lbl"].setText("Muxing streams with ffmpeg -c copy...")
            w["status_lbl"].setStyleSheet("color: #58a4b0; font-size: 11px; background: transparent;")
            w["speed_item"].setText("Muxing")
            w["pause_btn"].setText("Pause")
            w["pause_btn"].setEnabled(False)
            w["open_btn"].setEnabled(False)
        elif status == "paused":
            w["status_lbl"].setText("Paused — .part progress preserved")
            w["status_lbl"].setStyleSheet("color: #d8dbe2; font-size: 11px; background: transparent;")
            w["speed_item"].setText("Paused")
            w["pause_btn"].setText("Resume")
            w["pause_btn"].setStyleSheet(BTN_TEAL)
            w["pause_btn"].setEnabled(True)
            w["open_btn"].setEnabled(False)
        elif status == "finished":
            w["pbar"].setValue(100)
            w["status_lbl"].setText(f"Completed: {data.get('filename') or 'Saved'}")
            w["status_lbl"].setStyleSheet("color: #58a4b0; font-size: 11px; font-weight: 600; background: transparent;")
            w["speed_item"].setText("Saved")
            w["pause_btn"].setText("Done")
            w["pause_btn"].setStyleSheet(BTN_SLATE)
            w["pause_btn"].setEnabled(False)
            w["open_btn"].setEnabled(True)
        elif status == "cancelled":
            w["status_lbl"].setText("Cancelled")
            w["status_lbl"].setStyleSheet("color: #a9bcd0; font-size: 11px; background: transparent;")
            w["speed_item"].setText("Cancelled")
            w["pause_btn"].setText("Retry")
            w["pause_btn"].setStyleSheet(BTN_TEAL)
            w["pause_btn"].setEnabled(True)
            w["open_btn"].setEnabled(False)
        elif status == "error":
            err = data.get("error_message", "Failed")
            w["status_lbl"].setText(f"Error: {err.splitlines()[0]}")
            w["status_lbl"].setToolTip(err)
            w["status_lbl"].setStyleSheet("color: #e07a84; font-size: 11px; background: transparent;")
            w["speed_item"].setText("Error")
            w["pause_btn"].setText("Retry")
            w["pause_btn"].setStyleSheet(BTN_TEAL)
            w["pause_btn"].setEnabled(True)
            w["open_btn"].setEnabled(False)

        if status != "paused" and status not in ("cancelled", "error"):
            w["pause_btn"].setStyleSheet(BTN_SLATE)

    def _refresh_queue_summary(self):
        if not self.tasks:
            self.queue_tab_wrap.set_count(0)
            self.queue_summary_lbl.setText("No active or queued downloads.")
            self.status_lbl.setText("Ready. Paste a YouTube, Pinterest, or Instagram link to begin.")
            return
        active = sum(1 for t in self.tasks.values() if t.status in ("downloading", "merging"))
        queued = sum(1 for t in self.tasks.values() if t.status == "queued")
        paused = sum(1 for t in self.tasks.values() if t.status == "paused")
        done = sum(1 for t in self.tasks.values() if t.status == "finished")
        ongoing = active + queued
        self.queue_tab_wrap.set_count(ongoing)
        summary = f"Active: {active}/{self._max_concurrent()}  •  Queued: {queued}  •  Paused: {paused}  •  Completed: {done}"
        self.queue_summary_lbl.setText(summary)
        self.status_lbl.setText(summary)

    def toggle_pause_resume(self, tid: str):
        task = self.tasks.get(tid)
        if not task:
            return
        if task.status == "downloading":
            task.pause()
            if w := self.row_widgets.get(tid):
                w["status_lbl"].setText("Pausing...")
                w["pause_btn"].setEnabled(False)
        elif task.status == "queued":
            task.status = "paused"
            self._update_queue_row(task.to_dict())
            self._refresh_queue_summary()
        elif task.status in ("paused", "cancelled", "error"):
            task.prepare_resume()
            self._update_queue_row(task.to_dict())
            self._dispatch_queue()

    def cancel_or_remove_task(self, tid: str):
        task = self.tasks.get(tid)
        if not task:
            return
        if task.status in ("downloading", "merging", "queued") or tid in self.workers:
            task.cancel()
            self._update_queue_row(task.to_dict())
            self._dispatch_queue()
        else:
            self.tasks.pop(tid, None)
            if tid in self.task_order:
                self.task_order.remove(tid)
            self._rebuild_queue_rows()
            self._refresh_queue_summary()

    def clear_completed(self):
        to_remove = [tid for tid, t in self.tasks.items() if t.status in ("finished", "cancelled", "error") and tid not in self.workers]
        for tid in to_remove:
            self.tasks.pop(tid, None)
            if tid in self.task_order:
                self.task_order.remove(tid)
        self._rebuild_queue_rows()
        self._refresh_queue_summary()

    def open_task_file(self, tid: str):
        task = self.tasks.get(tid)
        if not task:
            return
        dl_dir = task.options.get("download_dir") or self._active_download_dir()
        f = core_downloader.resolve_filepath(task.filepath, dl_dir) or task.filepath
        if f and os.path.exists(f) and sys.platform == "win32":
            os.startfile(os.path.normpath(f))

    def open_download_folder(self):
        dl_dir = os.path.normpath(self._active_download_dir())
        try:
            os.makedirs(dl_dir, exist_ok=True)
            if sys.platform == "win32":
                os.startfile(dl_dir)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", dl_dir])
            else:
                subprocess.Popen(["xdg-open", dl_dir])
        except Exception as e:
            QMessageBox.warning(self, "Open Folder Failed", f"Could not open download folder:\n{dl_dir}\n\n{e}")

    def closeEvent(self, event):
        if folder := self.dir_input.text().strip():
            self._save_download_dir(folder)
        for task in self.tasks.values():
            if task.status in ("downloading", "queued"):
                task.cancel()
        for worker in list(self.workers.values()):
            if worker.isRunning():
                worker.wait(1500)
        event.accept()


def main():
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("VideoDownloader.Desktop.App")
        except Exception:
            pass
    app = QApplication(sys.argv)
    app.setWindowIcon(create_app_icon())
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
