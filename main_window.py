"""Modern dark-slate Windows dashboard window for LiveTranslate Cloud."""

from __future__ import annotations

import os
import queue
from datetime import datetime
from pathlib import Path
from typing import Optional

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PyQt6.QtGui import (
    QAction,
    QColor,
    QFont,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from audio_capture import AudioCaptureWorker, list_loopback_devices
from cloud_engine import CloudWorker
from config import (
    APP_NAME,
    CLOUD_PROVIDERS,
    CONFIG_PATH,
    DEFAULT_GEMINI_MODEL,
    DISPLAY_MODES,
    GEMINI_SUGGESTED_MODELS,
    RTL_LANGUAGES,
    SOURCE_LANGUAGES,
    TARGET_LANGUAGES,
    TRANSCRIPTS_DIR,
    TRANSLATION_ENGINES,
    AppConfig,
    contains_rtl,
    ensure_transcripts_dir,
    format_transcript_as_text,
    list_transcript_sessions,
    save_config,
    save_transcript_session,
)
from icon_gen import ARABIC_FONT_FAMILY, ICON_PNG_PATH, load_app_icon, render_icon_image
from overlay_ui import SubtitleOverlay
from settings_dialog import ApiKeyTestWorker
from updater import UpdateChecker, UpdateDownloader, launch_installer
from version import APP_VERSION, GITHUB_REPO, GITHUB_REPO_URL


APP_STYLESHEET = """
QMainWindow, QWidget#centralRoot {
    background-color: #0d1018;
    color: #e2e8f0;
    font-family: "Segoe UI", "Zain", Tahoma, Arial, sans-serif;
    font-size: 13px;
}
QLabel {
    color: #cbd5e1;
    background: transparent;
}
QFrame#sidebar {
    background-color: #131722;
    border-right: 1px solid rgba(148, 163, 184, 24);
}
QLabel#brandTitle {
    color: #f8fafc;
    font-size: 15px;
    font-weight: 700;
}
QPushButton.navBtn {
    background-color: transparent;
    color: #94a3b8;
    border: 1px solid transparent;
    border-radius: 10px;
    padding: 10px 14px;
    text-align: left;
    font-size: 13.5px;
    font-weight: 500;
}
QPushButton.navBtn:hover {
    background-color: rgba(56, 189, 248, 18);
    color: #e2e8f0;
}
QPushButton.navBtn:checked {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 rgba(37, 99, 235, 165), stop:1 rgba(79, 70, 229, 185));
    color: #ffffff;
    border: 1px solid rgba(129, 140, 248, 175);
    font-weight: 600;
}
QFrame.card {
    background-color: #151a27;
    border: 1px solid rgba(148, 163, 184, 34);
    border-radius: 14px;
}
QLabel.cardTitle {
    color: #f8fafc;
    font-size: 16px;
    font-weight: 600;
}
QLabel.sectionTitle {
    color: #93c5fd;
    font-size: 14px;
    font-weight: 600;
}
QLabel.muted {
    color: #94a3b8;
    font-size: 12.5px;
}
QPushButton#startListeningBtn {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #34d399, stop:0.55 #38bdf8, stop:1 #3b82f6);
    color: #0b1120;
    border: 1px solid rgba(125, 211, 252, 180);
    border-radius: 10px;
    padding: 9px 18px;
    font-size: 14px;
    font-weight: 700;
}
QPushButton#startListeningBtn:hover {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #6ee7b7, stop:0.55 #7dd3fc, stop:1 #60a5fa);
}
QPushButton#stopListeningBtn {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #ef4444, stop:1 #e11d48);
    color: #ffffff;
    border: 1px solid rgba(251, 113, 133, 210);
    border-radius: 10px;
    padding: 9px 18px;
    font-size: 14px;
    font-weight: 700;
}
QPushButton#stopListeningBtn:hover {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #f87171, stop:1 #f43f5e);
}
QPushButton.actionBtn {
    background-color: #1b2234;
    color: #e2e8f0;
    border: 1px solid rgba(148, 163, 184, 46);
    border-radius: 8px;
    padding: 6px 12px;
    font-size: 12.5px;
    font-weight: 500;
}
QPushButton.actionBtn:hover {
    background-color: #242e47;
    border: 1px solid rgba(96, 165, 250, 120);
}
QPushButton.actionBtn:disabled {
    color: #475569;
    background-color: #151a27;
}
QPushButton#primarySaveBtn {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0284c7, stop:1 #4f46e5);
    color: #ffffff;
    border: 1px solid rgba(129, 140, 248, 180);
    border-radius: 9px;
    padding: 9px 20px;
    font-size: 13.5px;
    font-weight: 600;
}
QPushButton#primarySaveBtn:hover {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0ea5e9, stop:1 #6366f1);
}
QPushButton#testKeyBtn {
    background-color: #0369a1;
    border: 1px solid #38bdf8;
    color: #ffffff;
    border-radius: 8px;
    padding: 6px 14px;
    font-weight: 600;
}
QPushButton#testKeyBtn:hover {
    background-color: #0284c7;
}
QPushButton#testKeyBtn:disabled {
    background-color: #1e293b;
    border: 1px solid #334155;
    color: #94a3b8;
}
QLineEdit, QComboBox {
    background-color: #1a2030;
    color: #f8fafc;
    border: 1px solid rgba(148, 163, 184, 52);
    border-radius: 8px;
    padding: 6px 10px;
    min-height: 22px;
}
QLineEdit:focus, QComboBox:focus {
    border: 1px solid #38bdf8;
}
QComboBox QAbstractItemView {
    background-color: #151a27;
    color: #f8fafc;
    selection-background-color: #2563eb;
    border: 1px solid rgba(148, 163, 184, 50);
}
QScrollArea {
    background: transparent;
    border: none;
}
QScrollArea > QWidget > QWidget {
    background: transparent;
}
QScrollBar:vertical {
    background: transparent;
    width: 8px;
    margin: 2px 0;
}
QScrollBar::handle:vertical {
    background: rgba(148, 163, 184, 70);
    border-radius: 4px;
    min-height: 28px;
}
QScrollBar::handle:vertical:hover {
    background: rgba(56, 189, 248, 130);
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
QListWidget {
    background-color: #111520;
    color: #e2e8f0;
    border: 1px solid rgba(148, 163, 184, 28);
    border-radius: 10px;
    padding: 6px;
    outline: none;
}
QListWidget::item {
    padding: 10px 10px;
    border-radius: 8px;
    margin-bottom: 4px;
}
QListWidget::item:hover {
    background-color: rgba(56, 189, 248, 20);
}
QListWidget::item:selected {
    background-color: rgba(59, 130, 246, 85);
    color: #ffffff;
}
QSlider::groove:horizontal {
    height: 6px;
    background: #232b3e;
    border-radius: 3px;
}
QSlider::sub-page:horizontal {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #22d3ee, stop:1 #6366f1);
    border-radius: 3px;
}
QSlider::handle:horizontal {
    background: #f8fafc;
    border: 2px solid #38bdf8;
    width: 14px;
    height: 14px;
    margin: -5px 0;
    border-radius: 8px;
}
QFrame#updateBanner {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 rgba(29, 78, 216, 72), stop:1 rgba(79, 70, 229, 78));
    border: 1px solid rgba(56, 189, 248, 150);
    border-radius: 12px;
}
QPushButton#updateNowBtn {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0ea5e9, stop:1 #6366f1);
    color: #ffffff;
    border: 1px solid rgba(125, 211, 252, 200);
    border-radius: 8px;
    padding: 5px 14px;
    font-size: 12.5px;
    font-weight: 600;
}
QPushButton#updateNowBtn:hover {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #38bdf8, stop:1 #818cf8);
}
QProgressBar#updateProgress {
    background-color: rgba(15, 23, 42, 180);
    border: 1px solid rgba(148, 163, 184, 55);
    border-radius: 5px;
    text-align: center;
    color: #f8fafc;
    font-size: 11px;
    min-height: 14px;
    max-height: 14px;
}
QProgressBar#updateProgress::chunk {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #22d3ee, stop:1 #6366f1);
    border-radius: 4px;
}
"""


def _make_nav_icon(kind: str) -> QIcon:
    """Render crisp HiDPI vector icons for sidebar navigation items."""
    pix = QPixmap(22, 22)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor("#cbd5e1"), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)

    if kind == "live":
        p.drawRoundedRect(QRectF(2.5, 3.5, 17, 12), 3.5, 3.5)
        p.drawLine(QPointF(7, 15.5), QPointF(5, 19))
        p.drawLine(QPointF(5, 19), QPointF(10.5, 15.5))
        p.drawLine(QPointF(6.5, 9.5), QPointF(15.5, 9.5))
    elif kind == "history":
        p.drawArc(QRectF(3.5, 3.5, 15, 15), 40 * 16, 290 * 16)
        p.drawLine(QPointF(11, 7), QPointF(11, 11.5))
        p.drawLine(QPointF(11, 11.5), QPointF(14.5, 13))
        p.drawLine(QPointF(3.5, 4.5), QPointF(3.5, 8.2))
        p.drawLine(QPointF(3.5, 8.2), QPointF(7.2, 8.2))
    else:  # settings
        p.drawEllipse(QPointF(11, 11), 3.2, 3.2)
        p.drawEllipse(QPointF(11, 11), 7.2, 7.2)
        for dx, dy in ((0, -8.8), (0, 8.8), (-8.8, 0), (8.8, 0)):
            p.drawLine(QPointF(11 + dx * 0.72, 11 + dy * 0.72), QPointF(11 + dx, 11 + dy))

    p.end()
    return QIcon(pix)


class SegmentedVUMeter(QWidget):
    """Animated segmented glowing cyan-to-indigo audio VU meter bar."""

    def __init__(self, segments: int = 26, parent=None) -> None:
        super().__init__(parent)
        self._segments = segments
        self._target_level = 0.0
        self._display_level = 0.0
        self._active = False
        self.setMinimumSize(170, 32)
        self.setMaximumHeight(36)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(40)
        self._anim_timer.timeout.connect(self._tick)
        self._anim_timer.start()

    def set_active(self, active: bool) -> None:
        self._active = active
        if not active:
            self._target_level = 0.0

    def set_level(self, level: float) -> None:
        clamped = max(0.0, min(1.0, float(level)))
        # Non-linear curve so normal speech lights up ~45-85% of the bar visually
        self._target_level = clamped ** 0.65

    def _tick(self) -> None:
        if self._target_level > self._display_level:
            self._display_level += (self._target_level - self._display_level) * 0.48
        else:
            self._display_level *= 0.80
        if self._display_level < 0.005:
            self._display_level = 0.0
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        w = self.width()
        h = self.height()
        gap = 4.0
        seg_w = max(3.0, min(7.0, (w - gap * (self._segments - 1)) / float(self._segments)))
        total_w = seg_w * self._segments + gap * (self._segments - 1)
        start_x = max(0.0, (w - total_w) / 2.0)
        bar_h = min(22.0, h - 6.0)
        y = (h - bar_h) / 2.0

        lit_count = int(round(self._display_level * self._segments))

        for i in range(self._segments):
            x = start_x + i * (seg_w + gap)
            rect = QRectF(x, y, seg_w, bar_h)
            if i < lit_count and self._active:
                t = i / max(1, self._segments - 1)
                # Cyan (#22d3ee) -> Sky (#38bdf8) -> Indigo (#6366f1)
                if t < 0.55:
                    u = t / 0.55
                    r = int(34 + (56 - 34) * u)
                    g = int(211 + (189 - 211) * u)
                    b = int(238 + (248 - 238) * u)
                else:
                    u = (t - 0.55) / 0.45
                    r = int(56 + (99 - 56) * u)
                    g = int(189 + (102 - 189) * u)
                    b = int(248 + (241 - 248) * u)

                # Subtle outer glow
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(r, g, b, 62))
                p.drawRoundedRect(rect.adjusted(-1.5, -1.5, 1.5, 1.5), seg_w / 2.0 + 1, seg_w / 2.0 + 1)

                p.setBrush(QColor(r, g, b, 245))
                p.drawRoundedRect(rect, seg_w / 2.0, seg_w / 2.0)
            else:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(35, 44, 64, 195))
                p.drawRoundedRect(rect, seg_w / 2.0, seg_w / 2.0)

        p.end()


class ToggleSwitch(QCheckBox):
    """Sleek pill toggle switch matching the glowing blue accent aesthetic."""

    def __init__(self, checked: bool = True, parent=None) -> None:
        super().__init__(parent)
        self.setChecked(checked)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(46, 24)

    def hitButton(self, pos) -> bool:
        return self.rect().contains(pos)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)
        radius = rect.height() / 2.0

        if self.isChecked():
            grad = QLinearGradient(rect.left(), 0, rect.right(), 0)
            grad.setColorAt(0.0, QColor("#0ea5e9"))
            grad.setColorAt(1.0, QColor("#3b82f6"))
            p.setPen(QPen(QColor(125, 211, 252, 160), 1.0))
            p.setBrush(grad)
        else:
            p.setPen(QPen(QColor(148, 163, 184, 70), 1.0))
            p.setBrush(QColor("#252d40"))

        p.drawRoundedRect(rect, radius, radius)

        thumb_d = rect.height() - 6.0
        thumb_x = rect.right() - thumb_d - 3.0 if self.isChecked() else rect.left() + 3.0
        thumb_y = rect.top() + 3.0
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(QRectF(thumb_x, thumb_y, thumb_d, thumb_d))
        p.end()


class TranscriptRowWidget(QFrame):
    """Single conversation entry with timestamp, original text, RTL translation, and copy button."""

    def __init__(
        self,
        timestamp: str,
        original_text: str,
        translated_text: str,
        target_language: str = "ar",
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._original = original_text
        self._translated = translated_text

        self.setStyleSheet(
            "TranscriptRowWidget { background: transparent; border: none; "
            "border-bottom: 1px solid rgba(148, 163, 184, 24); }"
        )

        outer = QHBoxLayout(self)
        outer.setContentsMargins(6, 10, 6, 12)
        outer.setSpacing(10)

        body = QVBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(6)

        # Top line: [HH:MM:SS] + original text
        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(10)

        ts_lbl = QLabel(f"[{timestamp}]")
        ts_lbl.setStyleSheet(
            'color: #64748b; font-family: Consolas, "Cascadia Mono", monospace; font-size: 12px;'
        )
        ts_lbl.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        ts_lbl.setFixedWidth(74)
        top_row.addWidget(ts_lbl)

        if original_text:
            orig_lbl = QLabel(original_text)
            orig_lbl.setWordWrap(True)
            orig_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            if contains_rtl(original_text):
                orig_lbl.setStyleSheet(
                    f'color: #cbd5e1; font-family: "{ARABIC_FONT_FAMILY}", "Segoe UI", Tahoma; font-size: 16px;'
                )
                orig_lbl.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
                orig_lbl.setAlignment(
                    Qt.AlignmentFlag.AlignRight
                    | Qt.AlignmentFlag.AlignAbsolute
                    | Qt.AlignmentFlag.AlignTop
                )
            else:
                orig_lbl.setStyleSheet("color: #cbd5e1; font-size: 13.5px;")
                orig_lbl.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
                orig_lbl.setAlignment(
                    Qt.AlignmentFlag.AlignLeft
                    | Qt.AlignmentFlag.AlignAbsolute
                    | Qt.AlignmentFlag.AlignTop
                )
            top_row.addWidget(orig_lbl, 1)
        else:
            top_row.addStretch(1)

        body.addLayout(top_row)

        # Bottom line: Translated text (right-aligned Zain font for Arabic/RTL)
        is_rtl = (target_language in RTL_LANGUAGES) or contains_rtl(translated_text)
        display_trans = (
            f"\u202b{translated_text}\u202c"
            if is_rtl and translated_text and not translated_text.startswith("\u202b")
            else translated_text
        )
        trans_lbl = QLabel(display_trans)
        trans_lbl.setWordWrap(True)
        trans_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        if is_rtl:
            trans_lbl.setStyleSheet(
                f'color: #f8fafc; font-family: "{ARABIC_FONT_FAMILY}", "Segoe UI", Tahoma; '
                f"font-size: 18px; font-weight: 700; padding-right: 4px;"
            )
            trans_lbl.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
            trans_lbl.setAlignment(
                Qt.AlignmentFlag.AlignRight
                | Qt.AlignmentFlag.AlignAbsolute
                | Qt.AlignmentFlag.AlignVCenter
            )
        else:
            trans_lbl.setStyleSheet(
                "color: #f8fafc; font-size: 15px; font-weight: 500; padding-right: 4px;"
            )
            trans_lbl.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
            trans_lbl.setAlignment(
                Qt.AlignmentFlag.AlignLeft
                | Qt.AlignmentFlag.AlignAbsolute
                | Qt.AlignmentFlag.AlignVCenter
            )
        body.addWidget(trans_lbl)

        outer.addLayout(body, 1)

        # Compact copy button
        copy_btn = QPushButton("⧉")
        copy_btn.setToolTip("Copy this phrase")
        copy_btn.setFixedSize(28, 28)
        copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        copy_btn.setStyleSheet(
            "QPushButton { background: transparent; color: #64748b; border: 1px solid transparent; "
            "border-radius: 6px; font-size: 14px; }"
            "QPushButton:hover { color: #e2e8f0; background: rgba(148, 163, 184, 30); }"
        )
        copy_btn.clicked.connect(self._copy_row)
        outer.addWidget(copy_btn, 0, Qt.AlignmentFlag.AlignVCenter)

    def _copy_row(self) -> None:
        parts = [p for p in (self._original, self._translated) if p]
        QApplication.clipboard().setText("\n".join(parts))


class MainWindow(QMainWindow):
    """Main modern dark-mode dashboard window for LiveTranslate Cloud."""

    def __init__(self, config: AppConfig, parent=None) -> None:
        super().__init__(parent)
        self.config = config
        self._is_running = False
        self._is_quitting = False
        self._audio_queue: queue.Queue[bytes] = queue.Queue(maxsize=16)
        self._capture_worker: Optional[AudioCaptureWorker] = None
        self._cloud_worker: Optional[CloudWorker] = None
        self._test_worker: Optional[ApiKeyTestWorker] = None
        self._update_checker: Optional[UpdateChecker] = None
        self._update_downloader: Optional[UpdateDownloader] = None
        self._pending_update_version: str = ""
        self._pending_update_url: str = ""
        self._session_entries: list[dict] = []
        self._session_saved = True

        self._app_icon = load_app_icon()
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(self._app_icon)
        self.setMinimumSize(920, 620)
        self.resize(1080, 680)
        self.setStyleSheet(APP_STYLESHEET)

        # Floating Subtitles Overlay (synced with toggle switch & tray)
        self.overlay = SubtitleOverlay(self.config)
        self._connect_overlay_signals()

        self._build_ui()
        self._setup_tray()
        self._sync_ui_from_config()

        if self.config.show_floating_overlay:
            self.overlay.show()

        # Non-blocking background update check shortly after launch
        QTimer.singleShot(2500, lambda: self.check_for_updates(silent=True))

    # ------------------------------------------------------------------
    # UI Layout
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        central = QWidget()
        central.setObjectName("centralRoot")
        self.setCentralWidget(central)

        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._build_sidebar())

        # Right content stack (with optional non-intrusive update banner on top)
        content_wrap = QWidget()
        content_layout = QVBoxLayout(content_wrap)
        content_layout.setContentsMargins(20, 18, 20, 18)
        content_layout.setSpacing(12)

        self.update_banner = self._build_update_banner()
        self.update_banner.hide()
        content_layout.addWidget(self.update_banner)

        self.pages = QStackedWidget()
        self.pages.addWidget(self._build_live_page())      # 0
        self.pages.addWidget(self._build_history_page())   # 1
        self.pages.addWidget(self._build_settings_page())  # 2
        content_layout.addWidget(self.pages, 1)

        root.addWidget(content_wrap, 1)

    def _build_update_banner(self) -> QFrame:
        banner = QFrame()
        banner.setObjectName("updateBanner")
        b_lay = QVBoxLayout(banner)
        b_lay.setContentsMargins(14, 10, 12, 10)
        b_lay.setSpacing(6)

        top = QHBoxLayout()
        top.setSpacing(10)

        self.update_banner_lbl = QLabel("Update available")
        self.update_banner_lbl.setStyleSheet("color: #f8fafc; font-size: 13px; font-weight: 600;")
        top.addWidget(self.update_banner_lbl, 1)

        self.update_progress_lbl = QLabel("")
        self.update_progress_lbl.setStyleSheet("color: #bae6fd; font-size: 12px;")
        self.update_progress_lbl.hide()
        top.addWidget(self.update_progress_lbl)

        self.update_now_btn = QPushButton("Update Now")
        self.update_now_btn.setObjectName("updateNowBtn")
        self.update_now_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.update_now_btn.clicked.connect(self._on_update_now_clicked)
        top.addWidget(self.update_now_btn)

        self.update_dismiss_btn = QPushButton("✕")
        self.update_dismiss_btn.setFixedSize(26, 26)
        self.update_dismiss_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.update_dismiss_btn.setToolTip("Dismiss update notification")
        self.update_dismiss_btn.setStyleSheet(
            "QPushButton { background: transparent; color: #94a3b8; border: none; border-radius: 6px; }"
            "QPushButton:hover { color: #ffffff; background: rgba(255, 255, 255, 24); }"
        )
        self.update_dismiss_btn.clicked.connect(self._dismiss_update_banner)
        top.addWidget(self.update_dismiss_btn)
        b_lay.addLayout(top)

        self.update_progress_bar = QProgressBar()
        self.update_progress_bar.setObjectName("updateProgress")
        self.update_progress_bar.setRange(0, 100)
        self.update_progress_bar.setValue(0)
        self.update_progress_bar.hide()
        b_lay.addWidget(self.update_progress_bar)

        return banner

    def _build_sidebar(self) -> QFrame:
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(236)

        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(14, 18, 14, 16)
        layout.setSpacing(8)

        # Brand Header
        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)
        logo_lbl = QLabel()
        logo_pix = (
            QPixmap(str(ICON_PNG_PATH))
            if ICON_PNG_PATH.exists()
            else QPixmap.fromImage(render_icon_image(128))
        )
        logo_lbl.setPixmap(
            logo_pix.scaled(
                38, 38, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
            )
        )
        logo_lbl.setFixedSize(40, 40)
        brand_title = QLabel(APP_NAME)
        brand_title.setObjectName("brandTitle")
        brand_row.addWidget(logo_lbl)
        brand_row.addWidget(brand_title, 1)
        layout.addLayout(brand_row)

        layout.addSpacing(14)

        # Navigation Buttons
        self.nav_buttons: list[QPushButton] = []
        nav_specs = [
            ("Live Translator", "live", 0),
            ("Transcript History", "history", 1),
            ("Settings", "settings", 2),
        ]
        for label, icon_kind, page_idx in nav_specs:
            btn = QPushButton(f"  {label}")
            btn.setProperty("class", "navBtn")
            btn.setIcon(_make_nav_icon(icon_kind))
            btn.setIconSize(QSize(18, 18))
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda checked, idx=page_idx: self.switch_page(idx))
            layout.addWidget(btn)
            self.nav_buttons.append(btn)

        self.nav_buttons[0].setChecked(True)
        layout.addStretch(1)

        # Bottom Live Status Indicator
        status_row = QHBoxLayout()
        status_row.setContentsMargins(8, 6, 8, 2)
        status_row.setSpacing(8)

        self.sidebar_status_dot = QLabel("●")
        self.sidebar_status_dot.setStyleSheet("color: #22c55e; font-size: 13px;")
        self.sidebar_status_lbl = QLabel("Ready")
        self.sidebar_status_lbl.setStyleSheet("color: #cbd5e1; font-size: 12.5px; font-weight: 500;")
        ver_lbl = QLabel(f"v{APP_VERSION}")
        ver_lbl.setStyleSheet("color: #64748b; font-size: 11px;")
        status_row.addWidget(self.sidebar_status_dot)
        status_row.addWidget(self.sidebar_status_lbl, 1)
        status_row.addWidget(ver_lbl)
        layout.addLayout(status_row)

        return sidebar

    # ------------------------------------------------------------------
    # Page 0: Live Translator
    # ------------------------------------------------------------------
    def _build_live_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)

        # --- Top Control Card ---
        ctrl_card = QFrame()
        ctrl_card.setProperty("class", "card")
        ctrl_layout = QVBoxLayout(ctrl_card)
        ctrl_layout.setContentsMargins(18, 16, 18, 14)
        ctrl_layout.setSpacing(12)

        row1 = QHBoxLayout()
        row1.setSpacing(14)

        self.start_btn = QPushButton("Start Listening")
        self.start_btn.setObjectName("startListeningBtn")
        self.start_btn.setMinimumWidth(164)
        self.start_btn.setFixedHeight(42)
        self.start_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.start_btn.clicked.connect(self.toggle_capture)
        row1.addWidget(self.start_btn)

        self.vu_meter = SegmentedVUMeter(segments=26)
        row1.addWidget(self.vu_meter, 1)

        self.quick_source_combo = QComboBox()
        self.quick_source_combo.setMinimumWidth(128)
        for code, label in SOURCE_LANGUAGES.items():
            self.quick_source_combo.addItem(label, code)
        self.quick_source_combo.currentIndexChanged.connect(self._on_quick_language_changed)
        row1.addWidget(self.quick_source_combo)

        arrow_lbl = QLabel("→")
        arrow_lbl.setStyleSheet("color: #64748b; font-size: 15px; font-weight: 600;")
        row1.addWidget(arrow_lbl)

        self.quick_target_combo = QComboBox()
        self.quick_target_combo.setMinimumWidth(148)
        for code, label in TARGET_LANGUAGES.items():
            self.quick_target_combo.addItem(label, code)
        self.quick_target_combo.currentIndexChanged.connect(self._on_quick_language_changed)
        row1.addWidget(self.quick_target_combo)

        swap_btn = QPushButton("⇄")
        swap_btn.setProperty("class", "actionBtn")
        swap_btn.setToolTip("Swap source and target languages")
        swap_btn.setFixedWidth(36)
        swap_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        swap_btn.clicked.connect(self._swap_languages)
        row1.addWidget(swap_btn)

        ctrl_layout.addLayout(row1)

        # Row 2: Status badge + Show Floating Subtitles toggle switch
        row2 = QHBoxLayout()
        row2.setSpacing(10)

        self.live_badge = QLabel("● Idle")
        self.live_badge.setStyleSheet(
            "background-color: rgba(34, 197, 94, 24); color: #4ade80; "
            "border: 1px solid rgba(34, 197, 94, 70); border-radius: 11px; "
            "padding: 3px 11px; font-size: 12px; font-weight: 600;"
        )
        row2.addWidget(self.live_badge)

        self.provider_badge = QLabel("")
        self.provider_badge.setProperty("class", "muted")
        row2.addWidget(self.provider_badge)

        row2.addStretch(1)

        float_lbl = QLabel("Show Floating Subtitles Bar")
        float_lbl.setStyleSheet("color: #cbd5e1; font-size: 13px; font-weight: 500;")
        row2.addWidget(float_lbl)

        self.floating_toggle = ToggleSwitch(checked=self.config.show_floating_overlay)
        self.floating_toggle.toggled.connect(self._on_floating_toggled)
        row2.addWidget(self.floating_toggle)

        ctrl_layout.addLayout(row2)
        layout.addWidget(ctrl_card)

        # --- Live Transcript Feed Card ---
        feed_card = QFrame()
        feed_card.setProperty("class", "card")
        feed_layout = QVBoxLayout(feed_card)
        feed_layout.setContentsMargins(18, 16, 18, 14)
        feed_layout.setSpacing(10)

        hdr = QHBoxLayout()
        hdr_title = QLabel("Live Transcript")
        hdr_title.setProperty("class", "cardTitle")
        hdr.addWidget(hdr_title)
        hdr.addStretch(1)

        self.clear_btn = QPushButton("Clear")
        self.clear_btn.setProperty("class", "actionBtn")
        self.clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_btn.clicked.connect(self._clear_live_transcript)
        hdr.addWidget(self.clear_btn)

        self.copy_all_btn = QPushButton("⧉ Copy All")
        self.copy_all_btn.setProperty("class", "actionBtn")
        self.copy_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_all_btn.clicked.connect(self._copy_all_live)
        hdr.addWidget(self.copy_all_btn)

        self.export_txt_btn = QPushButton("↓ Export .txt")
        self.export_txt_btn.setProperty("class", "actionBtn")
        self.export_txt_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.export_txt_btn.clicked.connect(self._export_live_txt)
        hdr.addWidget(self.export_txt_btn)

        feed_layout.addLayout(hdr)

        divider = QFrame()
        divider.setFixedHeight(1)
        divider.setStyleSheet("background-color: rgba(148, 163, 184, 30);")
        feed_layout.addWidget(divider)

        self.feed_scroll = QScrollArea()
        self.feed_scroll.setWidgetResizable(True)
        self.feed_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.feed_container = QWidget()
        self.feed_rows_layout = QVBoxLayout(self.feed_container)
        self.feed_rows_layout.setContentsMargins(2, 4, 6, 4)
        self.feed_rows_layout.setSpacing(2)

        self.empty_feed_lbl = QLabel(
            "Click Start Listening and play any call, meeting, or video.\n"
            "Real-time transcriptions and translations will appear here."
        )
        self.empty_feed_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_feed_lbl.setStyleSheet("color: #64748b; font-size: 13.5px; padding: 48px;")
        self.feed_rows_layout.addWidget(self.empty_feed_lbl)
        self.feed_rows_layout.addStretch(1)

        self.feed_scroll.setWidget(self.feed_container)
        feed_layout.addWidget(self.feed_scroll, 1)

        layout.addWidget(feed_card, 1)
        return page

    # ------------------------------------------------------------------
    # Page 1: Transcript History
    # ------------------------------------------------------------------
    def _build_history_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        # Header card
        hdr_card = QFrame()
        hdr_card.setProperty("class", "card")
        hdr_row = QHBoxLayout(hdr_card)
        hdr_row.setContentsMargins(18, 14, 18, 14)

        title_col = QVBoxLayout()
        t_lbl = QLabel("Transcript History")
        t_lbl.setProperty("class", "cardTitle")
        sub_lbl = QLabel(f"Saved automatically in {TRANSCRIPTS_DIR}")
        sub_lbl.setProperty("class", "muted")
        title_col.addWidget(t_lbl)
        title_col.addWidget(sub_lbl)
        hdr_row.addLayout(title_col, 1)

        refresh_btn = QPushButton("Refresh")
        refresh_btn.setProperty("class", "actionBtn")
        refresh_btn.clicked.connect(self._refresh_history_list)
        hdr_row.addWidget(refresh_btn)

        open_dir_btn = QPushButton("Open Folder")
        open_dir_btn.setProperty("class", "actionBtn")
        open_dir_btn.clicked.connect(self._open_transcripts_folder)
        hdr_row.addWidget(open_dir_btn)

        self.hist_copy_btn = QPushButton("⧉ Copy")
        self.hist_copy_btn.setProperty("class", "actionBtn")
        self.hist_copy_btn.clicked.connect(self._copy_selected_history)
        hdr_row.addWidget(self.hist_copy_btn)

        self.hist_export_btn = QPushButton("↓ Export .txt")
        self.hist_export_btn.setProperty("class", "actionBtn")
        self.hist_export_btn.clicked.connect(self._export_selected_history)
        hdr_row.addWidget(self.hist_export_btn)

        self.hist_delete_btn = QPushButton("Delete")
        self.hist_delete_btn.setProperty("class", "actionBtn")
        self.hist_delete_btn.clicked.connect(self._delete_selected_history)
        hdr_row.addWidget(self.hist_delete_btn)

        layout.addWidget(hdr_card)

        # Split area: Sessions list + Preview
        body = QHBoxLayout()
        body.setSpacing(14)

        list_card = QFrame()
        list_card.setProperty("class", "card")
        list_card.setFixedWidth(260)
        lc_lay = QVBoxLayout(list_card)
        lc_lay.setContentsMargins(12, 12, 12, 12)
        self.history_list = QListWidget()
        self.history_list.currentRowChanged.connect(self._on_history_selected)
        lc_lay.addWidget(self.history_list)
        body.addWidget(list_card)

        preview_card = QFrame()
        preview_card.setProperty("class", "card")
        pc_lay = QVBoxLayout(preview_card)
        pc_lay.setContentsMargins(14, 14, 14, 14)

        self.history_scroll = QScrollArea()
        self.history_scroll.setWidgetResizable(True)
        self.history_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.history_preview_container = QWidget()
        self.history_preview_layout = QVBoxLayout(self.history_preview_container)
        self.history_preview_layout.setContentsMargins(2, 2, 6, 2)
        self.history_preview_layout.setSpacing(2)
        self.history_preview_layout.addStretch(1)
        self.history_scroll.setWidget(self.history_preview_container)
        pc_lay.addWidget(self.history_scroll)

        body.addWidget(preview_card, 1)
        layout.addLayout(body, 1)

        self._history_sessions: list[dict] = []
        return page

    # ------------------------------------------------------------------
    # Page 2: Embedded Settings Page
    # ------------------------------------------------------------------
    def _build_settings_page(self) -> QWidget:
        outer = QWidget()
        outer_lay = QVBoxLayout(outer)
        outer_lay.setContentsMargins(0, 0, 0, 0)
        outer_lay.setSpacing(12)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        lay = QVBoxLayout(content)
        lay.setContentsMargins(0, 0, 10, 8)
        lay.setSpacing(14)

        # --- Card 1: Cloud Provider & API Key ---
        cloud_card = QFrame()
        cloud_card.setProperty("class", "card")
        cc = QVBoxLayout(cloud_card)
        cc.setContentsMargins(18, 16, 18, 16)
        cc.setSpacing(10)

        c_title = QLabel("Cloud Provider && API Key")
        c_title.setProperty("class", "sectionTitle")
        cc.addWidget(c_title)

        p_form = QFormLayout()
        p_form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        p_form.setSpacing(10)
        self.set_provider_combo = QComboBox()
        self.set_provider_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.set_provider_combo.setMinimumContentsLength(22)
        for code, label in CLOUD_PROVIDERS.items():
            self.set_provider_combo.addItem(label, code)
        self.set_provider_combo.currentIndexChanged.connect(self._on_settings_provider_changed)
        p_form.addRow("Cloud Provider:", self.set_provider_combo)
        cc.addLayout(p_form)

        self.set_provider_stack = QStackedWidget()

        # Gemini sub-panel
        g_page = QWidget()
        g_form = QFormLayout(g_page)
        g_form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        g_form.setContentsMargins(0, 4, 0, 0)
        g_form.setSpacing(10)

        g_key_row = QHBoxLayout()
        self.set_gemini_key_edit = QLineEdit()
        self.set_gemini_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.set_gemini_key_edit.setPlaceholderText("AIza... (from aistudio.google.com/apikey)")
        self.set_gemini_show_btn = QPushButton("Show")
        self.set_gemini_show_btn.setProperty("class", "actionBtn")
        self.set_gemini_show_btn.setFixedWidth(60)
        self.set_gemini_show_btn.clicked.connect(
            lambda: self._toggle_echo(self.set_gemini_key_edit, self.set_gemini_show_btn)
        )
        self.set_gemini_test_btn = QPushButton("Test Key")
        self.set_gemini_test_btn.setObjectName("testKeyBtn")
        self.set_gemini_test_btn.setFixedWidth(90)
        self.set_gemini_test_btn.clicked.connect(lambda: self._run_api_key_test("gemini"))
        g_key_row.addWidget(self.set_gemini_key_edit, 1)
        g_key_row.addWidget(self.set_gemini_show_btn)
        g_key_row.addWidget(self.set_gemini_test_btn)
        g_form.addRow("Gemini API Key:", g_key_row)

        g_hint = QLabel(
            'Get a free API key at <a href="https://aistudio.google.com/apikey" '
            'style="color:#38bdf8;">aistudio.google.com/apikey</a>'
        )
        g_hint.setOpenExternalLinks(True)
        g_hint.setStyleSheet("font-size: 11.5px; color: #94a3b8;")
        g_form.addRow("", g_hint)

        self.set_gemini_model_combo = QComboBox()
        self.set_gemini_model_combo.setEditable(True)
        self.set_gemini_model_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        for mdl in GEMINI_SUGGESTED_MODELS:
            self.set_gemini_model_combo.addItem(mdl)
        g_form.addRow("Gemini Model:", self.set_gemini_model_combo)

        self.set_gemini_status = QLabel("")
        self.set_gemini_status.setWordWrap(True)
        self.set_gemini_status.setMinimumHeight(28)
        self.set_gemini_status.setStyleSheet("font-size: 12px; color: #94a3b8;")
        g_form.addRow("", self.set_gemini_status)

        self.set_provider_stack.addWidget(g_page)

        # Groq sub-panel
        q_page = QWidget()
        q_form = QFormLayout(q_page)
        q_form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        q_form.setContentsMargins(0, 4, 0, 0)
        q_form.setSpacing(10)

        q_key_row = QHBoxLayout()
        self.set_groq_key_edit = QLineEdit()
        self.set_groq_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.set_groq_key_edit.setPlaceholderText("gsk_... (from console.groq.com)")
        self.set_groq_show_btn = QPushButton("Show")
        self.set_groq_show_btn.setProperty("class", "actionBtn")
        self.set_groq_show_btn.setFixedWidth(60)
        self.set_groq_show_btn.clicked.connect(
            lambda: self._toggle_echo(self.set_groq_key_edit, self.set_groq_show_btn)
        )
        self.set_groq_test_btn = QPushButton("Test Key")
        self.set_groq_test_btn.setObjectName("testKeyBtn")
        self.set_groq_test_btn.setFixedWidth(90)
        self.set_groq_test_btn.clicked.connect(lambda: self._run_api_key_test("groq"))
        q_key_row.addWidget(self.set_groq_key_edit, 1)
        q_key_row.addWidget(self.set_groq_show_btn)
        q_key_row.addWidget(self.set_groq_test_btn)
        q_form.addRow("Groq API Key:", q_key_row)

        self.set_groq_engine_combo = QComboBox()
        for code, label in TRANSLATION_ENGINES.items():
            self.set_groq_engine_combo.addItem(label, code)
        q_form.addRow("Translation Engine:", self.set_groq_engine_combo)

        self.set_groq_status = QLabel("")
        self.set_groq_status.setWordWrap(True)
        self.set_groq_status.setMinimumHeight(28)
        self.set_groq_status.setStyleSheet("font-size: 12px; color: #94a3b8;")
        q_form.addRow("", self.set_groq_status)

        self.set_provider_stack.addWidget(q_page)
        cc.addWidget(self.set_provider_stack)
        lay.addWidget(cloud_card)

        # --- Card 2: Audio Device & Speech Detection ---
        audio_card = QFrame()
        audio_card.setProperty("class", "card")
        ac = QVBoxLayout(audio_card)
        ac.setContentsMargins(18, 16, 18, 16)
        ac.setSpacing(10)

        a_title = QLabel("Audio Capture && Speech Detection (WASAPI Loopback)")
        a_title.setProperty("class", "sectionTitle")
        ac.addWidget(a_title)

        a_form = QFormLayout()
        a_form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        a_form.setSpacing(10)

        dev_row = QHBoxLayout()
        self.set_device_combo = QComboBox()
        self.set_device_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.set_device_combo.setMinimumContentsLength(22)
        refresh_dev_btn = QPushButton("Refresh")
        refresh_dev_btn.setProperty("class", "actionBtn")
        refresh_dev_btn.setFixedWidth(82)
        refresh_dev_btn.clicked.connect(self._load_audio_devices)
        dev_row.addWidget(self.set_device_combo, 1)
        dev_row.addWidget(refresh_dev_btn)
        a_form.addRow("Output Device:", dev_row)

        # RMS Sensitivity Slider (2..100 -> 0.002..0.100)
        rms_row = QHBoxLayout()
        self.set_rms_slider = QSlider(Qt.Orientation.Horizontal)
        self.set_rms_slider.setRange(2, 100)
        self.set_rms_val_lbl = QLabel("0.010")
        self.set_rms_val_lbl.setFixedWidth(52)
        self.set_rms_slider.valueChanged.connect(
            lambda v: self.set_rms_val_lbl.setText(f"{v / 1000.0:.3f}")
        )
        rms_row.addWidget(self.set_rms_slider, 1)
        rms_row.addWidget(self.set_rms_val_lbl)
        a_form.addRow("RMS Threshold:", rms_row)

        # Pause Cut Slider (2..20 -> 0.2s..2.0s)
        pause_row = QHBoxLayout()
        self.set_pause_slider = QSlider(Qt.Orientation.Horizontal)
        self.set_pause_slider.setRange(2, 20)
        self.set_pause_val_lbl = QLabel("0.4 s")
        self.set_pause_val_lbl.setFixedWidth(52)
        self.set_pause_slider.valueChanged.connect(
            lambda v: self.set_pause_val_lbl.setText(f"{v / 10.0:.1f} s")
        )
        pause_row.addWidget(self.set_pause_slider, 1)
        pause_row.addWidget(self.set_pause_val_lbl)
        a_form.addRow("Pause Cut:", pause_row)

        # Max Chunk Slider (15..80 -> 1.5s..8.0s)
        max_row = QHBoxLayout()
        self.set_max_slider = QSlider(Qt.Orientation.Horizontal)
        self.set_max_slider.setRange(15, 80)
        self.set_max_val_lbl = QLabel("2.6 s")
        self.set_max_val_lbl.setFixedWidth(52)
        self.set_max_slider.valueChanged.connect(
            lambda v: self.set_max_val_lbl.setText(f"{v / 10.0:.1f} s")
        )
        max_row.addWidget(self.set_max_slider, 1)
        max_row.addWidget(self.set_max_val_lbl)
        a_form.addRow("Max Chunk Length:", max_row)

        ac.addLayout(a_form)
        lay.addWidget(audio_card)

        # --- Card 3: Floating Overlay Appearance ---
        ov_card = QFrame()
        ov_card.setProperty("class", "card")
        oc = QVBoxLayout(ov_card)
        oc.setContentsMargins(18, 16, 18, 16)
        oc.setSpacing(10)

        o_title = QLabel("Floating Subtitles Bar Appearance")
        o_title.setProperty("class", "sectionTitle")
        oc.addWidget(o_title)

        o_form = QFormLayout()
        o_form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        o_form.setSpacing(10)

        self.set_display_mode_combo = QComboBox()
        for code, label in DISPLAY_MODES.items():
            self.set_display_mode_combo.addItem(label, code)
        o_form.addRow("Display Mode:", self.set_display_mode_combo)

        font_row = QHBoxLayout()
        self.set_font_slider = QSlider(Qt.Orientation.Horizontal)
        self.set_font_slider.setRange(12, 44)
        self.set_font_val_lbl = QLabel("20 px")
        self.set_font_val_lbl.setFixedWidth(52)
        self.set_font_slider.valueChanged.connect(
            lambda v: self.set_font_val_lbl.setText(f"{v} px")
        )
        font_row.addWidget(self.set_font_slider, 1)
        font_row.addWidget(self.set_font_val_lbl)
        o_form.addRow("Font Size:", font_row)

        op_row = QHBoxLayout()
        self.set_opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.set_opacity_slider.setRange(30, 100)
        self.set_opacity_val_lbl = QLabel("85%")
        self.set_opacity_val_lbl.setFixedWidth(52)
        self.set_opacity_slider.valueChanged.connect(
            lambda v: self.set_opacity_val_lbl.setText(f"{v}%")
        )
        op_row.addWidget(self.set_opacity_slider, 1)
        op_row.addWidget(self.set_opacity_val_lbl)
        o_form.addRow("Overlay Opacity:", op_row)

        oc.addLayout(o_form)
        lay.addWidget(ov_card)

        # --- Card 4: Updates & About ---
        upd_card = QFrame()
        upd_card.setProperty("class", "card")
        uc = QVBoxLayout(upd_card)
        uc.setContentsMargins(18, 16, 18, 16)
        uc.setSpacing(10)

        u_title = QLabel("Updates && About")
        u_title.setProperty("class", "sectionTitle")
        uc.addWidget(u_title)

        u_row = QHBoxLayout()
        u_row.setSpacing(12)

        ver_info = QVBoxLayout()
        ver_info.setSpacing(2)
        self.settings_version_lbl = QLabel(f"{APP_NAME}  v{APP_VERSION}")
        self.settings_version_lbl.setStyleSheet("color: #f8fafc; font-size: 13.5px; font-weight: 600;")
        repo_lbl = QLabel(
            f'Releases: <a href="{GITHUB_REPO_URL}/releases" '
            f'style="color:#38bdf8;">github.com/{GITHUB_REPO}</a>'
        )
        repo_lbl.setOpenExternalLinks(True)
        repo_lbl.setStyleSheet("font-size: 12px; color: #94a3b8;")
        ver_info.addWidget(self.settings_version_lbl)
        ver_info.addWidget(repo_lbl)
        u_row.addLayout(ver_info, 1)

        self.check_updates_btn = QPushButton("Check for Updates")
        self.check_updates_btn.setProperty("class", "actionBtn")
        self.check_updates_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.check_updates_btn.clicked.connect(lambda: self.check_for_updates(silent=False))
        u_row.addWidget(self.check_updates_btn)
        uc.addLayout(u_row)

        self.settings_update_status = QLabel("")
        self.settings_update_status.setWordWrap(True)
        self.settings_update_status.setStyleSheet("font-size: 12px; color: #94a3b8;")
        uc.addWidget(self.settings_update_status)

        lay.addWidget(upd_card)
        lay.addStretch(1)

        scroll.setWidget(content)
        outer_lay.addWidget(scroll, 1)

        # Sticky Save Footer Bar
        footer = QHBoxLayout()
        self.settings_saved_lbl = QLabel(f"Config stored in {CONFIG_PATH}")
        self.settings_saved_lbl.setProperty("class", "muted")
        footer.addWidget(self.settings_saved_lbl, 1)

        save_btn = QPushButton("Save && Apply Settings")
        save_btn.setObjectName("primarySaveBtn")
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.clicked.connect(self._save_embedded_settings)
        footer.addWidget(save_btn)

        outer_lay.addLayout(footer)
        return outer

    # ------------------------------------------------------------------
    # System Tray & Overlay Wiring
    # ------------------------------------------------------------------
    def _setup_tray(self) -> None:
        self.tray_icon = QSystemTrayIcon(self._app_icon, self)
        self.tray_icon.setToolTip(APP_NAME)

        menu = QMenu()
        open_act = QAction("Open LiveTranslate Cloud", self)
        open_act.triggered.connect(self.restore_from_tray)
        menu.addAction(open_act)

        self.tray_float_action = QAction("Toggle Floating Subtitles Bar", self)
        self.tray_float_action.triggered.connect(self._toggle_floating_from_tray)
        menu.addAction(self.tray_float_action)

        self.tray_listen_action = QAction("Start Listening", self)
        self.tray_listen_action.triggered.connect(self.toggle_capture)
        menu.addAction(self.tray_listen_action)

        menu.addSeparator()

        quit_act = QAction("Quit", self)
        quit_act.triggered.connect(self.quit_app)
        menu.addAction(quit_act)

        self.tray_icon.setContextMenu(menu)
        self.tray_icon.activated.connect(self._on_tray_activated)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray_icon.show()

    def _connect_overlay_signals(self) -> None:
        self.overlay.start_stop_requested.connect(self.toggle_capture)
        self.overlay.open_app_requested.connect(self.restore_from_tray)
        self.overlay.settings_requested.connect(self._open_settings_from_overlay)
        self.overlay.hide_requested.connect(lambda: self.floating_toggle.setChecked(False))
        self.overlay.swap_requested.connect(self._swap_languages)
        self.overlay.target_language_changed.connect(self._set_target_language)
        self.overlay.display_mode_changed.connect(self._set_display_mode)
        self.overlay.font_size_changed.connect(self._set_font_size)

    def _open_settings_from_overlay(self) -> None:
        self.restore_from_tray()
        self.switch_page(2)

    def switch_page(self, index: int) -> None:
        self.pages.setCurrentIndex(index)
        for i, btn in enumerate(self.nav_buttons):
            btn.setChecked(i == index)
        if index == 1:
            self._refresh_history_list()
        elif index == 2:
            self._populate_settings_controls()

    # ------------------------------------------------------------------
    # Config Synchronization
    # ------------------------------------------------------------------
    def _sync_ui_from_config(self) -> None:
        self.quick_source_combo.blockSignals(True)
        idx = self.quick_source_combo.findData(self.config.source_language)
        if idx >= 0:
            self.quick_source_combo.setCurrentIndex(idx)
        self.quick_source_combo.blockSignals(False)

        self.quick_target_combo.blockSignals(True)
        idx = self.quick_target_combo.findData(self.config.target_language)
        if idx >= 0:
            self.quick_target_combo.setCurrentIndex(idx)
        self.quick_target_combo.blockSignals(False)

        self.floating_toggle.blockSignals(True)
        self.floating_toggle.setChecked(self.config.show_floating_overlay)
        self.floating_toggle.blockSignals(False)

        if self.config.cloud_provider == "groq":
            self.provider_badge.setText(f"Provider: Groq ({self.config.translation_engine})")
        else:
            self.provider_badge.setText(f"Provider: Gemini ({self.config.gemini_model})")

        self._populate_settings_controls()
        self.overlay.apply_config(self.config)

        if self._cloud_worker is not None and self._cloud_worker.isRunning():
            self._cloud_worker.update_settings(
                cloud_provider=self.config.cloud_provider,
                gemini_api_key=self.config.gemini_api_key,
                gemini_model=self.config.gemini_model,
                groq_api_key=self.config.groq_api_key,
                source_language=self.config.source_language,
                target_language=self.config.target_language,
                translation_engine=self.config.translation_engine,
                display_mode=self.config.display_mode,
            )

    def _populate_settings_controls(self) -> None:
        idx = self.set_provider_combo.findData(self.config.cloud_provider)
        if idx >= 0:
            self.set_provider_combo.setCurrentIndex(idx)
        self._on_settings_provider_changed()

        self.set_gemini_key_edit.setText(self.config.gemini_api_key)
        self.set_gemini_model_combo.setCurrentText(
            self.config.gemini_model or DEFAULT_GEMINI_MODEL
        )
        self.set_groq_key_edit.setText(self.config.groq_api_key)
        e_idx = self.set_groq_engine_combo.findData(self.config.translation_engine)
        if e_idx >= 0:
            self.set_groq_engine_combo.setCurrentIndex(e_idx)

        self._load_audio_devices(selected_index=self.config.audio_device_index)

        self.set_rms_slider.setValue(int(round(self.config.silence_threshold * 1000)))
        self.set_pause_slider.setValue(int(round(self.config.pause_duration * 10)))
        self.set_max_slider.setValue(int(round(self.config.max_chunk_duration * 10)))

        d_idx = self.set_display_mode_combo.findData(self.config.display_mode)
        if d_idx >= 0:
            self.set_display_mode_combo.setCurrentIndex(d_idx)
        self.set_font_slider.setValue(self.config.font_size)
        self.set_opacity_slider.setValue(int(round(self.config.overlay_opacity * 100)))

    def _save_embedded_settings(self) -> None:
        was_running = self._is_running
        old_device = self.config.audio_device_index
        old_vad = (
            self.config.silence_threshold,
            self.config.pause_duration,
            self.config.max_chunk_duration,
        )

        self.config.cloud_provider = str(self.set_provider_combo.currentData())
        self.config.gemini_api_key = self.set_gemini_key_edit.text().strip()
        self.config.gemini_model = (
            self.set_gemini_model_combo.currentText().strip() or DEFAULT_GEMINI_MODEL
        )
        self.config.groq_api_key = self.set_groq_key_edit.text().strip()
        self.config.translation_engine = str(self.set_groq_engine_combo.currentData())
        self.config.audio_device_index = self.set_device_combo.currentData()
        self.config.audio_device_name = self.set_device_combo.currentText()
        self.config.silence_threshold = self.set_rms_slider.value() / 1000.0
        self.config.pause_duration = self.set_pause_slider.value() / 10.0
        self.config.max_chunk_duration = self.set_max_slider.value() / 10.0
        self.config.display_mode = str(self.set_display_mode_combo.currentData())
        self.config.font_size = self.set_font_slider.value()
        self.config.overlay_opacity = self.set_opacity_slider.value() / 100.0

        save_config(self.config)
        self._sync_ui_from_config()

        self.settings_saved_lbl.setStyleSheet("color: #34d399; font-size: 12.5px; font-weight: 500;")
        self.settings_saved_lbl.setText(f"✓ Settings saved to {CONFIG_PATH}")

        new_vad = (
            self.config.silence_threshold,
            self.config.pause_duration,
            self.config.max_chunk_duration,
        )
        if was_running and (
            self.config.audio_device_index != old_device or new_vad != old_vad
        ):
            self.stop_capture(save_session=False)
            self.start_capture()

    @staticmethod
    def _toggle_echo(edit: QLineEdit, btn: QPushButton) -> None:
        if edit.echoMode() == QLineEdit.EchoMode.Password:
            edit.setEchoMode(QLineEdit.EchoMode.Normal)
            btn.setText("Hide")
        else:
            edit.setEchoMode(QLineEdit.EchoMode.Password)
            btn.setText("Show")

    def _on_settings_provider_changed(self) -> None:
        provider = self.set_provider_combo.currentData()
        self.set_provider_stack.setCurrentIndex(1 if provider == "groq" else 0)

    def _load_audio_devices(self, selected_index: Optional[int] = None) -> None:
        current_sel = (
            selected_index
            if selected_index is not None
            else self.set_device_combo.currentData()
        )
        self.set_device_combo.clear()
        self.set_device_combo.addItem("System Default (WASAPI Loopback)", None)
        for dev in list_loopback_devices():
            suffix = " [Default]" if dev["is_default"] else ""
            self.set_device_combo.addItem(f"{dev['name']}{suffix}", dev["index"])
        idx = self.set_device_combo.findData(current_sel)
        if idx >= 0:
            self.set_device_combo.setCurrentIndex(idx)

    # ------------------------------------------------------------------
    # Non-Blocking API Key Test
    # ------------------------------------------------------------------
    def _run_api_key_test(self, provider: str) -> None:
        if self._test_worker is not None and self._test_worker.isRunning():
            return

        if provider == "groq":
            api_key = self.set_groq_key_edit.text().strip()
            preferred = ""
            self.set_groq_test_btn.setEnabled(False)
            self.set_groq_test_btn.setText("Testing...")
            self.set_groq_status.setStyleSheet("font-size: 12px; color: #38bdf8;")
            self.set_groq_status.setText("Testing Groq API key...")
        else:
            api_key = self.set_gemini_key_edit.text().strip()
            preferred = self.set_gemini_model_combo.currentText().strip()
            self.set_gemini_test_btn.setEnabled(False)
            self.set_gemini_test_btn.setText("Testing...")
            self.set_gemini_status.setStyleSheet("font-size: 12px; color: #38bdf8;")
            self.set_gemini_status.setText("Listing available Gemini Flash models...")

        self._test_worker = ApiKeyTestWorker(
            provider=provider,
            api_key=api_key,
            preferred_model=preferred,
            parent=self,
        )
        if provider == "gemini":
            self._test_worker.progress_changed.connect(self.set_gemini_status.setText)
        self._test_worker.finished_test.connect(
            lambda ok, msg, models, rec, p=provider: self._on_api_key_test_done(
                p, ok, msg, models, rec
            )
        )
        self._test_worker.start()

    def _on_api_key_test_done(
        self,
        provider: str,
        ok: bool,
        message: str,
        models: list[str],
        recommended: str,
    ) -> None:
        color = "#34d399" if ok else "#f87171"
        prefix = "✓ " if ok else "✕ "

        if provider == "groq":
            self.set_groq_test_btn.setEnabled(True)
            self.set_groq_test_btn.setText("Test Key")
            self.set_groq_status.setStyleSheet(f"font-size: 12px; color: {color};")
            self.set_groq_status.setText(prefix + message)
            return

        self.set_gemini_test_btn.setEnabled(True)
        self.set_gemini_test_btn.setText("Test Key")
        self.set_gemini_status.setStyleSheet(f"font-size: 12px; color: {color};")
        self.set_gemini_status.setText(prefix + message)

        if models:
            target_text = recommended or self.set_gemini_model_combo.currentText().strip()
            self.set_gemini_model_combo.blockSignals(True)
            self.set_gemini_model_combo.clear()
            for mdl in models:
                self.set_gemini_model_combo.addItem(mdl)
            if "auto" not in models:
                self.set_gemini_model_combo.addItem("auto")
            self.set_gemini_model_combo.setCurrentText(target_text or models[0])
            self.set_gemini_model_combo.blockSignals(False)

    # ------------------------------------------------------------------
    # Quick Controls & Floating Toggle
    # ------------------------------------------------------------------
    def _on_quick_language_changed(self) -> None:
        src = str(self.quick_source_combo.currentData())
        tgt = str(self.quick_target_combo.currentData())
        if src != self.config.source_language or tgt != self.config.target_language:
            self.config.source_language = src
            self.config.target_language = tgt
            save_config(self.config)
            self._sync_ui_from_config()

    def _set_target_language(self, code: str) -> None:
        if code in TARGET_LANGUAGES and code != self.config.target_language:
            self.config.target_language = code
            save_config(self.config)
            self._sync_ui_from_config()

    def _swap_languages(self) -> None:
        if self.config.source_language == "auto":
            self.config.target_language = "en" if self.config.target_language == "ar" else "ar"
        else:
            self.config.source_language, self.config.target_language = (
                self.config.target_language,
                self.config.source_language,
            )
        save_config(self.config)
        self._sync_ui_from_config()

    def _set_display_mode(self, mode: str) -> None:
        if mode in DISPLAY_MODES:
            self.config.display_mode = mode
            save_config(self.config)
            self._sync_ui_from_config()

    def _set_font_size(self, size: int) -> None:
        self.config.font_size = max(12, min(44, int(size)))
        save_config(self.config)
        self._sync_ui_from_config()

    def _on_floating_toggled(self, checked: bool) -> None:
        self.config.show_floating_overlay = checked
        save_config(self.config)
        if checked:
            self.overlay.show()
            self.overlay.raise_()
        else:
            self.overlay.hide()

    def _toggle_floating_from_tray(self) -> None:
        self.floating_toggle.setChecked(not self.floating_toggle.isChecked())

    # ------------------------------------------------------------------
    # Audio Capture & Cloud Pipeline Lifecycle
    # ------------------------------------------------------------------
    def _set_status_badge(self, state: str, detail: str = "") -> None:
        styles = {
            "idle": (
                "#22c55e",
                "● Idle",
                "background-color: rgba(34, 197, 94, 24); color: #4ade80; "
                "border: 1px solid rgba(34, 197, 94, 70);",
            ),
            "listening": (
                "#38bdf8",
                "● Listening",
                "background-color: rgba(56, 189, 248, 28); color: #38bdf8; "
                "border: 1px solid rgba(56, 189, 248, 90);",
            ),
            "translating": (
                "#a855f7",
                "● Translating",
                "background-color: rgba(168, 85, 247, 30); color: #c084fc; "
                "border: 1px solid rgba(168, 85, 247, 100);",
            ),
            "error": (
                "#ef4444",
                "● Error",
                "background-color: rgba(239, 68, 68, 28); color: #f87171; "
                "border: 1px solid rgba(239, 68, 68, 90);",
            ),
        }
        dot_color, badge_text, badge_css = styles.get(state, styles["idle"])
        self.sidebar_status_dot.setStyleSheet(f"color: {dot_color}; font-size: 13px;")
        self.sidebar_status_lbl.setText(detail or badge_text.replace("● ", ""))
        self.live_badge.setText(badge_text)
        self.live_badge.setStyleSheet(
            f"{badge_css} border-radius: 11px; padding: 3px 11px; font-size: 12px; font-weight: 600;"
        )

    def toggle_capture(self) -> None:
        if self._is_running:
            self.stop_capture()
        else:
            self.start_capture()

    def start_capture(self) -> None:
        if self._is_running:
            return

        if not self.config.active_api_key():
            provider_name = "Groq" if self.config.cloud_provider == "groq" else "Gemini"
            self._set_status_badge("error", f"{provider_name} API key required")
            self.overlay.display_notice(
                f"Please add your {provider_name} API key in Settings to start."
            )
            self.restore_from_tray()
            self.switch_page(2)
            return

        while not self._audio_queue.empty():
            try:
                self._audio_queue.get_nowait()
            except queue.Empty:
                break

        self._capture_worker = AudioCaptureWorker(
            audio_queue=self._audio_queue,
            device_index=self.config.audio_device_index,
            silence_threshold=self.config.silence_threshold,
            pause_duration=self.config.pause_duration,
            max_chunk_duration=self.config.max_chunk_duration,
        )
        self._capture_worker.audio_level.connect(self.vu_meter.set_level)
        self._capture_worker.status_changed.connect(self._on_worker_status)
        self._capture_worker.error_occurred.connect(self._on_worker_error)

        self._cloud_worker = CloudWorker(
            audio_queue=self._audio_queue,
            cloud_provider=self.config.cloud_provider,
            gemini_api_key=self.config.gemini_api_key,
            gemini_model=self.config.gemini_model,
            groq_api_key=self.config.groq_api_key,
            source_language=self.config.source_language,
            target_language=self.config.target_language,
            translation_engine=self.config.translation_engine,
            display_mode=self.config.display_mode,
        )
        self._cloud_worker.subtitle_ready.connect(self._on_subtitle_ready)
        self._cloud_worker.processing_changed.connect(self._on_processing_changed)
        self._cloud_worker.status_changed.connect(self._on_worker_status)
        self._cloud_worker.error_occurred.connect(self._on_worker_error)

        self._capture_worker.start()
        self._cloud_worker.start()

        self._is_running = True
        self.vu_meter.set_active(True)
        self._update_running_controls(True)
        self._set_status_badge("listening", "Listening")
        self.overlay.set_status_text("Listening...")

    def stop_capture(self, save_session: bool = True) -> None:
        if not self._is_running:
            return

        self._is_running = False
        if self._capture_worker is not None:
            self._capture_worker.stop()
            self._capture_worker.wait(2500)
            self._capture_worker = None

        if self._cloud_worker is not None:
            self._cloud_worker.stop()
            self._cloud_worker.wait(2500)
            self._cloud_worker = None

        self.vu_meter.set_active(False)
        self._update_running_controls(False)
        self._set_status_badge("idle", "Ready")
        self.overlay.set_status_text("Stopped")

        if save_session and self._session_entries and not self._session_saved:
            save_transcript_session(
                self._session_entries,
                self.config.source_language,
                self.config.target_language,
            )
            self._session_saved = True

    def _update_running_controls(self, running: bool) -> None:
        if running:
            self.start_btn.setText("Stop Listening")
            self.start_btn.setObjectName("stopListeningBtn")
            self.tray_listen_action.setText("Stop Listening")
        else:
            self.start_btn.setText("Start Listening")
            self.start_btn.setObjectName("startListeningBtn")
            self.tray_listen_action.setText("Start Listening")
        self.start_btn.style().unpolish(self.start_btn)
        self.start_btn.style().polish(self.start_btn)
        self.overlay.set_running_state(running)

    def _on_processing_changed(self, busy: bool) -> None:
        if not self._is_running:
            return
        if busy:
            self._set_status_badge("translating", "Translating...")
            self.overlay.set_status_text("Translating...")
        else:
            self._set_status_badge("listening", "Listening")
            self.overlay.set_status_text("Live")

    def _on_worker_status(self, message: str) -> None:
        self.overlay.set_status_text(message)
        if self._is_running:
            self.sidebar_status_lbl.setText(message[:28])

    def _on_worker_error(self, message: str) -> None:
        self._set_status_badge("error", "Error")
        self.overlay.display_notice(message)
        self.stop_capture(save_session=True)

    def _on_subtitle_ready(self, original_text: str, translated_text: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        self._session_entries.append(
            {
                "timestamp": ts,
                "original": original_text,
                "translated": translated_text,
            }
        )
        self._session_saved = False

        # Update floating bar
        self.overlay.display_subtitle(original_text, translated_text)

        # Append row to Live Transcript feed
        if self.empty_feed_lbl.isVisible():
            self.empty_feed_lbl.hide()

        row = TranscriptRowWidget(
            timestamp=ts,
            original_text=original_text,
            translated_text=translated_text,
            target_language=self.config.target_language,
        )
        # Insert before trailing stretch
        insert_idx = max(0, self.feed_rows_layout.count() - 1)
        self.feed_rows_layout.insertWidget(insert_idx, row)

        QTimer.singleShot(
            20,
            lambda: self.feed_scroll.verticalScrollBar().setValue(
                self.feed_scroll.verticalScrollBar().maximum()
            ),
        )

    # ------------------------------------------------------------------
    # Live Transcript Actions (Clear, Copy All, Export .txt)
    # ------------------------------------------------------------------
    def _clear_live_transcript(self) -> None:
        if self._session_entries and not self._session_saved:
            save_transcript_session(
                self._session_entries,
                self.config.source_language,
                self.config.target_language,
            )
            self._session_saved = True
        self._session_entries.clear()

        while self.feed_rows_layout.count() > 2:
            item = self.feed_rows_layout.takeAt(1)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        self.empty_feed_lbl.show()

    def _copy_all_live(self) -> None:
        text = format_transcript_as_text(self._session_entries)
        if text:
            QApplication.clipboard().setText(text)
            self.sidebar_status_lbl.setText("Copied transcript")

    def _export_live_txt(self) -> None:
        if not self._session_entries:
            return
        ensure_transcripts_dir()
        default_name = f"transcript_{datetime.now().strftime('%Y-%m-%d_%H-%M-%S')}.txt"
        out_file, _ = QFileDialog.getSaveFileName(
            self,
            "Export Transcript",
            str(TRANSCRIPTS_DIR / default_name),
            "Text Files (*.txt)",
        )
        if out_file:
            Path(out_file).write_text(
                format_transcript_as_text(self._session_entries),
                encoding="utf-8",
            )
            self.sidebar_status_lbl.setText("Exported .txt")

    # ------------------------------------------------------------------
    # Transcript History Page Actions
    # ------------------------------------------------------------------
    def _refresh_history_list(self) -> None:
        if self._session_entries and not self._session_saved:
            save_transcript_session(
                self._session_entries,
                self.config.source_language,
                self.config.target_language,
            )
            self._session_saved = True

        self._history_sessions = list_transcript_sessions()
        self.history_list.clear()

        for sess in self._history_sessions:
            created = str(sess["created_at"]).replace("T", " ")
            src = str(sess["source_language"]).upper()
            tgt = str(sess["target_language"]).upper()
            count = sess["count"]
            item = QListWidgetItem(f"{created}\n{src} → {tgt}  •  {count} phrases")
            self.history_list.addItem(item)

        if self._history_sessions:
            self.history_list.setCurrentRow(0)
        else:
            self._clear_history_preview("No saved sessions yet. Stop a listening session to save it here.")

    def _clear_history_preview(self, empty_msg: str = "") -> None:
        while self.history_preview_layout.count() > 1:
            item = self.history_preview_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        if empty_msg:
            lbl = QLabel(empty_msg)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setStyleSheet("color: #64748b; padding: 36px;")
            self.history_preview_layout.insertWidget(0, lbl)

    def _on_history_selected(self, row_idx: int) -> None:
        if row_idx < 0 or row_idx >= len(self._history_sessions):
            self._clear_history_preview("Select a transcript session on the left.")
            return
        sess = self._history_sessions[row_idx]
        self._clear_history_preview()
        tgt = sess.get("target_language", "ar")
        for entry in sess.get("entries", []):
            row = TranscriptRowWidget(
                timestamp=entry.get("timestamp", ""),
                original_text=entry.get("original", ""),
                translated_text=entry.get("translated", ""),
                target_language=tgt,
            )
            self.history_preview_layout.insertWidget(
                max(0, self.history_preview_layout.count() - 1), row
            )

    def _selected_history_session(self) -> Optional[dict]:
        idx = self.history_list.currentRow()
        if 0 <= idx < len(self._history_sessions):
            return self._history_sessions[idx]
        return None

    def _copy_selected_history(self) -> None:
        sess = self._selected_history_session()
        if sess:
            QApplication.clipboard().setText(format_transcript_as_text(sess["entries"]))
            self.sidebar_status_lbl.setText("Copied session")

    def _export_selected_history(self) -> None:
        sess = self._selected_history_session()
        if not sess:
            return
        ensure_transcripts_dir()
        default_path = TRANSCRIPTS_DIR / f"{Path(sess['filename']).stem}.txt"
        out_file, _ = QFileDialog.getSaveFileName(
            self,
            "Export Saved Session",
            str(default_path),
            "Text Files (*.txt)",
        )
        if out_file:
            Path(out_file).write_text(
                format_transcript_as_text(sess["entries"]),
                encoding="utf-8",
            )

    def _delete_selected_history(self) -> None:
        sess = self._selected_history_session()
        if not sess:
            return
        try:
            Path(sess["path"]).unlink(missing_ok=True)
        except Exception:
            pass
        self._refresh_history_list()

    @staticmethod
    def _open_transcripts_folder() -> None:
        folder = ensure_transcripts_dir()
        if hasattr(os, "startfile"):
            os.startfile(str(folder))

    # ------------------------------------------------------------------
    # GitHub Releases Auto-Updater
    # ------------------------------------------------------------------
    def check_for_updates(self, silent: bool = True) -> None:
        if self._update_checker is not None and self._update_checker.isRunning():
            return
        if self._update_downloader is not None and self._update_downloader.isRunning():
            return

        if not silent:
            self.check_updates_btn.setEnabled(False)
            self.check_updates_btn.setText("Checking...")
            self.settings_update_status.setStyleSheet("font-size: 12px; color: #38bdf8;")
            self.settings_update_status.setText("Checking GitHub Releases for updates...")

        self._update_checker = UpdateChecker(current_version=APP_VERSION, silent=silent, parent=self)
        self._update_checker.update_available.connect(self._on_update_available)
        self._update_checker.up_to_date.connect(self._on_update_up_to_date)
        self._update_checker.check_failed.connect(self._on_update_check_failed)
        self._update_checker.finished.connect(self._on_update_check_finished)
        self._update_checker.start()

    def _on_update_check_finished(self) -> None:
        self.check_updates_btn.setEnabled(True)
        self.check_updates_btn.setText("Check for Updates")

    def _on_update_available(self, version: str, release_notes: str, download_url: str) -> None:
        self._pending_update_version = version
        self._pending_update_url = download_url

        first_line = ""
        for line in (release_notes or "").splitlines():
            cleaned = line.strip().lstrip("#*-• ").strip()
            if cleaned:
                first_line = cleaned
                break
        if len(first_line) > 72:
            first_line = first_line[:69].rstrip() + "..."

        banner_text = f"New update available: v{version}"
        if first_line:
            banner_text += f"  —  {first_line}"
        self.update_banner_lbl.setText(banner_text)
        if release_notes:
            self.update_banner_lbl.setToolTip(release_notes[:1200])

        self.update_now_btn.setText("Update Now")
        self.update_now_btn.setEnabled(True)
        self.update_progress_bar.setValue(0)
        self.update_progress_bar.hide()
        self.update_progress_lbl.hide()
        self.update_banner.show()

        self.settings_update_status.setStyleSheet("font-size: 12px; color: #34d399;")
        self.settings_update_status.setText(
            f"✓ Update v{version} is available! Click 'Update Now' in the top banner to install."
        )

    def _on_update_up_to_date(self, current_version: str) -> None:
        self.settings_update_status.setStyleSheet("font-size: 12px; color: #34d399;")
        self.settings_update_status.setText(f"✓ You are up to date (v{current_version}).")

    def _on_update_check_failed(self, message: str) -> None:
        self.settings_update_status.setStyleSheet("font-size: 12px; color: #f87171;")
        self.settings_update_status.setText(f"✕ {message}")

    def _on_update_now_clicked(self) -> None:
        if self._update_downloader is not None and self._update_downloader.isRunning():
            self._update_downloader.cancel()
            self.update_now_btn.setEnabled(False)
            self.update_progress_lbl.setText("Cancelling...")
            return

        if not self._pending_update_url:
            return

        self.update_now_btn.setText("Cancel")
        self.update_dismiss_btn.setEnabled(False)
        self.update_progress_bar.setValue(0)
        self.update_progress_bar.show()
        self.update_progress_lbl.setText("Starting download...")
        self.update_progress_lbl.show()

        self._update_downloader = UpdateDownloader(
            download_url=self._pending_update_url,
            target_version=self._pending_update_version,
            parent=self,
        )
        self._update_downloader.progress_changed.connect(self._on_download_progress)
        self._update_downloader.download_finished.connect(self._on_download_finished)
        self._update_downloader.download_failed.connect(self._on_download_failed)
        self._update_downloader.start()

    def _on_download_progress(self, percent: int, status_text: str) -> None:
        self.update_progress_bar.setValue(percent)
        self.update_progress_lbl.setText(f"{percent}%  ({status_text})")

    def _on_download_finished(self, installer_path: str) -> None:
        self.update_progress_bar.setValue(100)
        self.update_progress_lbl.setText("Launching installer...")
        try:
            launch_installer(installer_path)
            self.quit_app()
        except Exception as exc:
            self._on_download_failed(f"Could not launch installer: {exc}")

    def _on_download_failed(self, message: str) -> None:
        self.update_now_btn.setText("Update Now")
        self.update_now_btn.setEnabled(True)
        self.update_dismiss_btn.setEnabled(True)
        self.update_progress_bar.hide()
        self.update_progress_lbl.setText(message)
        self.update_progress_lbl.show()

    def _dismiss_update_banner(self) -> None:
        if self._update_downloader is not None and self._update_downloader.isRunning():
            return
        self.update_banner.hide()

    # ------------------------------------------------------------------
    # Tray & Close Lifecycle
    # ------------------------------------------------------------------
    def restore_from_tray(self) -> None:
        self.showNormal()
        self.show()
        self.raise_()
        self.activateWindow()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            if self.isVisible() and not self.isMinimized():
                self.hide()
            else:
                self.restore_from_tray()

    def closeEvent(self, event) -> None:
        if not self._is_quitting:
            event.ignore()
            self.hide()
            if QSystemTrayIcon.isSystemTrayAvailable():
                self.tray_icon.showMessage(
                    APP_NAME,
                    "Minimized to System Tray. Floating subtitles stay active when enabled.",
                    QSystemTrayIcon.MessageIcon.Information,
                    2200,
                )
            return

        self.stop_capture(save_session=True)
        self.overlay.save_geometry()
        self.overlay.close()
        self.tray_icon.hide()
        event.accept()

    def quit_app(self) -> None:
        self._is_quitting = True
        if self._update_downloader is not None and self._update_downloader.isRunning():
            self._update_downloader.cancel()
            self._update_downloader.wait(1000)
        if self._update_checker is not None and self._update_checker.isRunning():
            self._update_checker.wait(1000)
        self.stop_capture(save_session=True)
        self.overlay.save_geometry()
        self.overlay.close()
        self.tray_icon.hide()
        QApplication.quit()
