"""Frameless, always-on-top floating subtitle overlay bar synced with MainWindow."""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import QPoint, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizeGrip,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from config import (
    APP_NAME,
    RTL_LANGUAGES,
    TARGET_LANGUAGES,
    AppConfig,
    contains_rtl,
    save_config,
)
from icon_gen import ARABIC_FONT_FAMILY, load_app_icon


TOOLBAR_STYLE = """
QWidget#toolbar {
    background-color: rgba(255, 255, 255, 14);
    border-radius: 8px;
}
QPushButton {
    background-color: rgba(255, 255, 255, 16);
    color: #f8fafc;
    border: 1px solid rgba(255, 255, 255, 26);
    border-radius: 6px;
    padding: 3px 9px;
    font-family: "Segoe UI", Tahoma, Arial, sans-serif;
    font-size: 12px;
    font-weight: 500;
}
QPushButton:hover {
    background-color: rgba(255, 255, 255, 34);
}
QPushButton#startBtn {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #10b981, stop:1 #3b82f6);
    border: 1px solid rgba(96, 165, 250, 180);
    color: #ffffff;
    font-weight: 600;
}
QPushButton#startBtn:hover {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #34d399, stop:1 #60a5fa);
}
QPushButton#stopBtn {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #ef4444, stop:1 #e11d48);
    border: 1px solid rgba(251, 113, 133, 200);
    color: #ffffff;
    font-weight: 600;
}
QPushButton#stopBtn:hover {
    background-color: rgba(239, 68, 68, 240);
}
QComboBox {
    background-color: rgba(22, 28, 44, 225);
    color: #f8fafc;
    border: 1px solid rgba(148, 163, 184, 55);
    border-radius: 6px;
    padding: 2px 8px;
    font-family: "Segoe UI", Tahoma, Arial, sans-serif;
    font-size: 12px;
}
QComboBox QAbstractItemView {
    background-color: #151926;
    color: #f8fafc;
    selection-background-color: #2563eb;
}
"""


class SubtitleOverlay(QWidget):
    """Floating, draggable, semi-transparent subtitle bar with RTL support."""

    start_stop_requested = pyqtSignal()
    settings_requested = pyqtSignal()
    open_app_requested = pyqtSignal()
    hide_requested = pyqtSignal()
    target_language_changed = pyqtSignal(str)
    swap_requested = pyqtSignal()
    display_mode_changed = pyqtSignal(str)
    font_size_changed = pyqtSignal(int)

    def __init__(self, config: AppConfig, parent=None) -> None:
        super().__init__(parent)
        self.config = config
        self._is_running = False
        self._drag_offset: Optional[QPoint] = None

        self.setWindowTitle(f"{APP_NAME} — Subtitles")
        self.setWindowIcon(load_app_icon())

        # Frameless, always-on-top, translucent background; Tool keeps taskbar focused on MainWindow
        self.setWindowFlags(
            Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setMouseTracking(True)

        self._build_ui()
        self.apply_config(self.config)
        self._restore_geometry()

        self._hide_toolbar_timer = QTimer(self)
        self._hide_toolbar_timer.setSingleShot(True)
        self._hide_toolbar_timer.setInterval(450)
        self._hide_toolbar_timer.timeout.connect(self._maybe_hide_toolbar)

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        self.setMinimumWidth(460)
        self.setMinimumHeight(96)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 12, 18, 10)
        outer.setSpacing(6)

        # --- Compact Hover Toolbar ---
        self.toolbar = QWidget(self)
        self.toolbar.setObjectName("toolbar")
        self.toolbar.setStyleSheet(TOOLBAR_STYLE)
        tb = QHBoxLayout(self.toolbar)
        tb.setContentsMargins(8, 4, 8, 4)
        tb.setSpacing(6)

        self.start_stop_btn = QPushButton("▶ Start")
        self.start_stop_btn.setObjectName("startBtn")
        self.start_stop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.start_stop_btn.clicked.connect(self.start_stop_requested.emit)
        tb.addWidget(self.start_stop_btn)

        self.swap_btn = QPushButton("⇄")
        self.swap_btn.setToolTip("Swap source and target languages")
        self.swap_btn.setFixedWidth(30)
        self.swap_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.swap_btn.clicked.connect(self.swap_requested.emit)
        tb.addWidget(self.swap_btn)

        self.target_combo = QComboBox()
        self.target_combo.setToolTip("Target subtitle language")
        for code, label in TARGET_LANGUAGES.items():
            self.target_combo.addItem(label, code)
        self.target_combo.currentIndexChanged.connect(self._on_target_combo_changed)
        tb.addWidget(self.target_combo)

        self.mode_btn = QPushButton("Both")
        self.mode_btn.setToolTip("Toggle: Original + Translation vs. Translation Only")
        self.mode_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mode_btn.clicked.connect(self._toggle_display_mode)
        tb.addWidget(self.mode_btn)

        self.font_minus_btn = QPushButton("A-")
        self.font_minus_btn.setFixedWidth(30)
        self.font_minus_btn.setToolTip("Decrease subtitle font size")
        self.font_minus_btn.clicked.connect(lambda: self._adjust_font_size(-2))
        tb.addWidget(self.font_minus_btn)

        self.font_plus_btn = QPushButton("A+")
        self.font_plus_btn.setFixedWidth(30)
        self.font_plus_btn.setToolTip("Increase subtitle font size")
        self.font_plus_btn.clicked.connect(lambda: self._adjust_font_size(+2))
        tb.addWidget(self.font_plus_btn)

        tb.addStretch(1)

        self.status_label = QLabel("Ready")
        self.status_label.setStyleSheet(
            "color: #94a3b8; font-size: 11px; background: transparent; padding: 0 4px;"
        )
        tb.addWidget(self.status_label)

        self.open_app_btn = QPushButton("Dashboard")
        self.open_app_btn.setToolTip("Open LiveTranslate Cloud main window")
        self.open_app_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_app_btn.clicked.connect(self.open_app_requested.emit)
        tb.addWidget(self.open_app_btn)

        self.settings_btn = QPushButton("⚙")
        self.settings_btn.setFixedWidth(28)
        self.settings_btn.setToolTip("Open Settings")
        self.settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.settings_btn.clicked.connect(self.settings_requested.emit)
        tb.addWidget(self.settings_btn)

        self.hide_btn = QPushButton("✕")
        self.hide_btn.setFixedWidth(28)
        self.hide_btn.setToolTip("Hide floating subtitle bar")
        self.hide_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.hide_btn.clicked.connect(self.hide_requested.emit)
        tb.addWidget(self.hide_btn)

        outer.addWidget(self.toolbar)

        # --- Original Subtitle Label ---
        self.original_label = QLabel("")
        self.original_label.setWordWrap(True)
        self.original_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.original_label.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        self.original_label.setStyleSheet("color: #94a3b8; background: transparent;")
        outer.addWidget(self.original_label)

        # --- Translated Subtitle Label ---
        self.translated_label = QLabel(
            "LiveTranslate Cloud — Floating Subtitles Ready"
        )
        self.translated_label.setWordWrap(True)
        self.translated_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.translated_label.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        self.translated_label.setStyleSheet("color: #f8fafc; background: transparent;")
        outer.addWidget(self.translated_label)

        # --- Bottom-right subtle resize grip ---
        grip_row = QHBoxLayout()
        grip_row.setContentsMargins(0, 0, 0, 0)
        grip_row.addStretch(1)
        self.size_grip = QSizeGrip(self)
        self.size_grip.setFixedSize(14, 14)
        self.size_grip.setStyleSheet("background: transparent;")
        grip_row.addWidget(self.size_grip)
        outer.addLayout(grip_row)

    def _restore_geometry(self) -> None:
        width = self.config.window_width
        self.resize(width, 128)

        if self.config.window_x is not None and self.config.window_y is not None:
            self.move(self.config.window_x, self.config.window_y)
            return

        screen = QApplication.primaryScreen()
        if screen is not None:
            geom = screen.availableGeometry()
            x = geom.x() + (geom.width() - width) // 2
            y = geom.y() + geom.height() - 172
            self.move(x, y)

    # ------------------------------------------------------------------
    # Public Sync API (called by MainWindow)
    # ------------------------------------------------------------------
    def apply_config(self, config: AppConfig) -> None:
        self.config = config

        self.target_combo.blockSignals(True)
        idx = self.target_combo.findData(self.config.target_language)
        if idx >= 0:
            self.target_combo.setCurrentIndex(idx)
        self.target_combo.blockSignals(False)

        show_original = self.config.display_mode == "both"
        self.original_label.setVisible(show_original)
        self.mode_btn.setText("Both" if show_original else "Trans Only")

        base_size = self.config.font_size
        orig_size = max(11, int(round(base_size * 0.72)))

        orig_rtl = (self.config.source_language in RTL_LANGUAGES) or contains_rtl(
            self.original_label.text()
        )
        trans_rtl = (self.config.target_language in RTL_LANGUAGES) or contains_rtl(
            self.translated_label.text()
        )

        self._apply_label_font(self.original_label, orig_size, QFont.Weight.Normal, orig_rtl)
        self._apply_label_font(self.translated_label, base_size, QFont.Weight.Bold if trans_rtl else QFont.Weight.DemiBold, trans_rtl)

        self._apply_text_direction(
            self.translated_label,
            self.translated_label.text(),
            force_rtl=(self.config.target_language in RTL_LANGUAGES),
        )
        self._apply_text_direction(
            self.original_label,
            self.original_label.text(),
            force_rtl=(self.config.source_language in RTL_LANGUAGES),
        )
        self.update()

    @staticmethod
    def _apply_label_font(label: QLabel, base_size: int, weight: QFont.Weight, is_rtl: bool) -> None:
        if is_rtl:
            font = QFont(ARABIC_FONT_FAMILY, base_size + 2)
        else:
            font = QFont("Segoe UI", base_size)
        font.setWeight(weight)
        label.setFont(font)

    def set_running_state(self, running: bool) -> None:
        self._is_running = running
        if running:
            self.start_stop_btn.setText("■ Stop")
            self.start_stop_btn.setObjectName("stopBtn")
        else:
            self.start_stop_btn.setText("▶ Start")
            self.start_stop_btn.setObjectName("startBtn")
            self.toolbar.setVisible(True)
        self.start_stop_btn.style().unpolish(self.start_stop_btn)
        self.start_stop_btn.style().polish(self.start_stop_btn)

    def set_status_text(self, message: str) -> None:
        self.status_label.setText(message)

    def display_subtitle(self, original_text: str, translated_text: str) -> None:
        base_size = self.config.font_size
        orig_size = max(11, int(round(base_size * 0.72)))

        orig_rtl = contains_rtl(original_text)
        self.original_label.setText(original_text)
        self._apply_label_font(self.original_label, orig_size, QFont.Weight.Normal, orig_rtl)
        self._apply_text_direction(self.original_label, original_text, force_rtl=orig_rtl)

        display_translated = translated_text
        is_rtl = (self.config.target_language in RTL_LANGUAGES) or contains_rtl(translated_text)
        if is_rtl and not display_translated.startswith("\u202b"):
            display_translated = f"\u202b{display_translated}\u202c"

        self.translated_label.setText(display_translated)
        self._apply_label_font(
            self.translated_label,
            base_size,
            QFont.Weight.Bold if is_rtl else QFont.Weight.DemiBold,
            is_rtl,
        )
        self._apply_text_direction(self.translated_label, translated_text, force_rtl=is_rtl)
        self.status_label.setText("Live")

    def display_notice(self, message: str) -> None:
        self.translated_label.setText(message)
        self._apply_text_direction(self.translated_label, message, force_rtl=False)

    # ------------------------------------------------------------------
    # Internal Helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _apply_text_direction(label: QLabel, text: str, force_rtl: bool = False) -> None:
        is_rtl = force_rtl or contains_rtl(text)
        if is_rtl:
            label.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter)
        else:
            label.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter)

    def _on_target_combo_changed(self) -> None:
        code = self.target_combo.currentData()
        if code and code != self.config.target_language:
            self.target_language_changed.emit(str(code))

    def _toggle_display_mode(self) -> None:
        new_mode = (
            "translation_only" if self.config.display_mode == "both" else "both"
        )
        self.display_mode_changed.emit(new_mode)

    def _adjust_font_size(self, delta: int) -> None:
        new_size = max(12, min(44, self.config.font_size + delta))
        self.font_size_changed.emit(new_size)

    def save_geometry(self) -> None:
        pos = self.pos()
        self.config.window_x = pos.x()
        self.config.window_y = pos.y()
        self.config.window_width = self.width()
        save_config(self.config)

    # ------------------------------------------------------------------
    # Hover Toolbar, Glass Painting, Dragging & Wheel Zoom
    # ------------------------------------------------------------------
    def enterEvent(self, event) -> None:
        self._hide_toolbar_timer.stop()
        self.toolbar.setVisible(True)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        if self._is_running:
            self._hide_toolbar_timer.start()
        super().leaveEvent(event)

    def _maybe_hide_toolbar(self) -> None:
        if not self._is_running:
            return
        if self.target_combo.view().isVisible():
            return
        if not self.underMouse():
            self.toolbar.setVisible(False)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        alpha = int(round(self.config.overlay_opacity * 255))
        rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)

        path = QPainterPath()
        path.addRoundedRect(rect, 16.0, 16.0)

        painter.fillPath(path, QColor(15, 19, 30, alpha))
        painter.setPen(QPen(QColor(148, 163, 184, 58), 1.2))
        painter.drawPath(path)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._drag_offset is not None:
            self._drag_offset = None
            self.save_geometry()
            event.accept()
        else:
            super().mouseReleaseEvent(event)

    def wheelEvent(self, event) -> None:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            delta = 2 if event.angleDelta().y() > 0 else -2
            self._adjust_font_size(delta)
            event.accept()
        else:
            super().wheelEvent(event)
