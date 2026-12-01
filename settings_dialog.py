"""Settings dialog for LiveTranslate Cloud."""

from __future__ import annotations

from dataclasses import replace
from typing import Optional

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from audio_capture import list_loopback_devices
from cloud_engine import test_gemini_api_key, test_groq_api_key
from config import (
    APP_NAME,
    CLOUD_PROVIDERS,
    DEFAULT_GEMINI_MODEL,
    DISPLAY_MODES,
    GEMINI_SUGGESTED_MODELS,
    SOURCE_LANGUAGES,
    TARGET_LANGUAGES,
    TRANSLATION_ENGINES,
    AppConfig,
)


DIALOG_STYLESHEET = """
QDialog {
    background-color: #16181f;
    color: #f1f5f9;
    font-family: "Segoe UI", Tahoma, Arial, sans-serif;
    font-size: 13px;
}
QGroupBox {
    border: 1px solid #2b3040;
    border-radius: 8px;
    margin-top: 10px;
    padding: 12px 10px 10px 10px;
    font-weight: 600;
    color: #93c5fd;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 6px;
}
QLabel {
    color: #cbd5e1;
}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background-color: #202430;
    color: #f8fafc;
    border: 1px solid #333a4d;
    border-radius: 6px;
    padding: 5px 8px;
    min-height: 22px;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {
    border: 1px solid #38bdf8;
}
QComboBox QAbstractItemView {
    background-color: #202430;
    color: #f8fafc;
    selection-background-color: #0284c7;
}
QPushButton {
    background-color: #262c3a;
    color: #f8fafc;
    border: 1px solid #3b4459;
    border-radius: 6px;
    padding: 6px 12px;
}
QPushButton:hover {
    background-color: #333c4f;
}
QPushButton:pressed {
    background-color: #1e2430;
}
QPushButton:disabled {
    color: #64748b;
    background-color: #1d212c;
}
QPushButton#testBtn {
    background-color: #0369a1;
    border: 1px solid #38bdf8;
    color: #ffffff;
    font-weight: 600;
}
QPushButton#testBtn:hover {
    background-color: #0284c7;
}
QPushButton#testBtn:disabled {
    background-color: #1e293b;
    border: 1px solid #334155;
    color: #94a3b8;
}
QSlider::groove:horizontal {
    height: 6px;
    background: #2b3040;
    border-radius: 3px;
}
QSlider::handle:horizontal {
    background: #38bdf8;
    width: 14px;
    height: 14px;
    margin: -4px 0;
    border-radius: 7px;
}
"""


class ApiKeyTestWorker(QThread):
    """Background thread for non-blocking API key verification and Gemini model discovery."""

    progress_changed = pyqtSignal(str)
    finished_test = pyqtSignal(bool, str, list, str)  # (ok, message, models, recommended)

    def __init__(
        self,
        provider: str,
        api_key: str,
        preferred_model: str = "",
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.provider = provider
        self.api_key = api_key
        self.preferred_model = preferred_model

    def run(self) -> None:
        if self.provider == "groq":
            ok, msg = test_groq_api_key(self.api_key)
            self.finished_test.emit(ok, msg, [], "")
        else:
            ok, msg, models, rec = test_gemini_api_key(
                self.api_key,
                self.preferred_model,
                on_progress=self.progress_changed.emit,
            )
            self.finished_test.emit(ok, msg, models, rec)


class SettingsDialog(QDialog):
    """Modal configuration dialog for LiveTranslate Cloud."""

    def __init__(self, config: AppConfig, parent=None) -> None:
        super().__init__(parent)
        self._config = replace(config)
        self._test_worker: Optional[ApiKeyTestWorker] = None

        self.setWindowTitle(f"{APP_NAME} — Settings")
        self.setMinimumWidth(560)
        self.setStyleSheet(DIALOG_STYLESHEET)

        self._build_ui()
        self._populate_values()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setSpacing(10)

        # --- Cloud Provider & Translation Group ---
        cloud_group = QGroupBox("Cloud Provider && Translation")
        cloud_layout = QVBoxLayout(cloud_group)
        cloud_layout.setSpacing(8)

        provider_form = QFormLayout()
        provider_form.setSpacing(8)
        self.provider_combo = QComboBox()
        for code, label in CLOUD_PROVIDERS.items():
            self.provider_combo.addItem(label, code)
        self.provider_combo.currentIndexChanged.connect(self._on_provider_changed)
        provider_form.addRow("Cloud Provider:", self.provider_combo)
        cloud_layout.addLayout(provider_form)

        # Stacked provider-specific panels (index 0 = Gemini, index 1 = Groq)
        self.provider_stack = QStackedWidget()

        # --- Page 0: Google Gemini ---
        gemini_page = QWidget()
        gemini_form = QFormLayout(gemini_page)
        gemini_form.setContentsMargins(0, 4, 0, 0)
        gemini_form.setSpacing(8)

        g_key_row = QHBoxLayout()
        self.gemini_key_edit = QLineEdit()
        self.gemini_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.gemini_key_edit.setPlaceholderText("AIza... (aistudio.google.com/apikey)")
        self.toggle_gemini_key_btn = QPushButton("Show")
        self.toggle_gemini_key_btn.setFixedWidth(58)
        self.toggle_gemini_key_btn.clicked.connect(
            lambda: self._toggle_key_visibility(self.gemini_key_edit, self.toggle_gemini_key_btn)
        )
        self.test_gemini_btn = QPushButton("Test Key")
        self.test_gemini_btn.setObjectName("testBtn")
        self.test_gemini_btn.setFixedWidth(84)
        self.test_gemini_btn.setToolTip(
            "Verify Gemini API key and detect the latest available Flash models"
        )
        self.test_gemini_btn.clicked.connect(lambda: self._run_api_key_test("gemini"))
        g_key_row.addWidget(self.gemini_key_edit, 1)
        g_key_row.addWidget(self.toggle_gemini_key_btn)
        g_key_row.addWidget(self.test_gemini_btn)
        gemini_form.addRow("Gemini API Key:", g_key_row)

        gemini_hint = QLabel(
            'Get a free API key at <a href="https://aistudio.google.com/apikey" '
            'style="color:#38bdf8;">aistudio.google.com/apikey</a>'
        )
        gemini_hint.setOpenExternalLinks(True)
        gemini_hint.setStyleSheet("font-size: 11px; color: #94a3b8;")
        gemini_form.addRow("", gemini_hint)

        self.gemini_model_combo = QComboBox()
        self.gemini_model_combo.setEditable(True)
        self.gemini_model_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        for mdl in GEMINI_SUGGESTED_MODELS:
            self.gemini_model_combo.addItem(mdl)
        self.gemini_model_combo.setToolTip(
            "Type any Gemini Flash model name or click 'Test Key' to populate live models from your account. "
            "Use 'auto' to automatically select the newest Flash model."
        )
        gemini_form.addRow("Gemini Model:", self.gemini_model_combo)

        self.gemini_test_status = QLabel("")
        self.gemini_test_status.setWordWrap(True)
        self.gemini_test_status.setMinimumHeight(34)
        self.gemini_test_status.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.gemini_test_status.setStyleSheet("font-size: 12px; color: #94a3b8;")
        gemini_form.addRow("", self.gemini_test_status)

        self.provider_stack.addWidget(gemini_page)

        # --- Page 1: Groq ---
        groq_page = QWidget()
        groq_form = QFormLayout(groq_page)
        groq_form.setContentsMargins(0, 4, 0, 0)
        groq_form.setSpacing(8)

        q_key_row = QHBoxLayout()
        self.groq_key_edit = QLineEdit()
        self.groq_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.groq_key_edit.setPlaceholderText("gsk_... (console.groq.com)")
        self.toggle_groq_key_btn = QPushButton("Show")
        self.toggle_groq_key_btn.setFixedWidth(58)
        self.toggle_groq_key_btn.clicked.connect(
            lambda: self._toggle_key_visibility(self.groq_key_edit, self.toggle_groq_key_btn)
        )
        self.test_groq_btn = QPushButton("Test Key")
        self.test_groq_btn.setObjectName("testBtn")
        self.test_groq_btn.setFixedWidth(84)
        self.test_groq_btn.clicked.connect(lambda: self._run_api_key_test("groq"))
        q_key_row.addWidget(self.groq_key_edit, 1)
        q_key_row.addWidget(self.toggle_groq_key_btn)
        q_key_row.addWidget(self.test_groq_btn)
        groq_form.addRow("Groq API Key:", q_key_row)

        self.engine_combo = QComboBox()
        for code, label in TRANSLATION_ENGINES.items():
            self.engine_combo.addItem(label, code)
        groq_form.addRow("Translation Engine:", self.engine_combo)

        self.groq_test_status = QLabel("")
        self.groq_test_status.setWordWrap(True)
        self.groq_test_status.setMinimumHeight(34)
        self.groq_test_status.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.groq_test_status.setStyleSheet("font-size: 12px; color: #94a3b8;")
        groq_form.addRow("", self.groq_test_status)

        self.provider_stack.addWidget(groq_page)
        cloud_layout.addWidget(self.provider_stack)

        # Shared language selectors
        lang_form = QFormLayout()
        lang_form.setSpacing(8)
        self.source_lang_combo = QComboBox()
        for code, label in SOURCE_LANGUAGES.items():
            self.source_lang_combo.addItem(label, code)
        lang_form.addRow("Source Language:", self.source_lang_combo)

        self.target_lang_combo = QComboBox()
        for code, label in TARGET_LANGUAGES.items():
            self.target_lang_combo.addItem(label, code)
        lang_form.addRow("Target Language:", self.target_lang_combo)
        cloud_layout.addLayout(lang_form)

        root.addWidget(cloud_group)

        # --- Audio Capture Group ---
        audio_group = QGroupBox("System Audio Capture (WASAPI Loopback)")
        audio_form = QFormLayout(audio_group)
        audio_form.setSpacing(8)

        dev_row = QHBoxLayout()
        self.device_combo = QComboBox()
        self.refresh_dev_btn = QPushButton("Refresh")
        self.refresh_dev_btn.setFixedWidth(74)
        self.refresh_dev_btn.clicked.connect(self._load_audio_devices)
        dev_row.addWidget(self.device_combo, 1)
        dev_row.addWidget(self.refresh_dev_btn)
        audio_form.addRow("Output Device:", dev_row)

        vad_row = QHBoxLayout()
        self.silence_spin = QDoubleSpinBox()
        self.silence_spin.setRange(0.002, 0.15)
        self.silence_spin.setSingleStep(0.002)
        self.silence_spin.setDecimals(3)
        self.silence_spin.setToolTip("Lower = more sensitive to quiet voices (default 0.010)")

        self.pause_spin = QDoubleSpinBox()
        self.pause_spin.setRange(0.2, 2.0)
        self.pause_spin.setSingleStep(0.1)
        self.pause_spin.setDecimals(1)
        self.pause_spin.setSuffix(" s")
        self.pause_spin.setToolTip("Silence duration before finalizing a phrase (default 0.4 s)")

        self.max_chunk_spin = QDoubleSpinBox()
        self.max_chunk_spin.setRange(1.5, 8.0)
        self.max_chunk_spin.setSingleStep(0.2)
        self.max_chunk_spin.setDecimals(1)
        self.max_chunk_spin.setSuffix(" s")
        self.max_chunk_spin.setToolTip("Max continuous speech length per request (default 2.6 s)")

        vad_row.addWidget(QLabel("RMS:"))
        vad_row.addWidget(self.silence_spin)
        vad_row.addWidget(QLabel("Pause:"))
        vad_row.addWidget(self.pause_spin)
        vad_row.addWidget(QLabel("Max:"))
        vad_row.addWidget(self.max_chunk_spin)
        audio_form.addRow("Speech Detection:", vad_row)

        root.addWidget(audio_group)

        # --- Appearance Group ---
        ui_group = QGroupBox("Subtitle Overlay Appearance")
        ui_form = QFormLayout(ui_group)
        ui_form.setSpacing(8)

        self.display_mode_combo = QComboBox()
        for code, label in DISPLAY_MODES.items():
            self.display_mode_combo.addItem(label, code)
        ui_form.addRow("Display Mode:", self.display_mode_combo)

        self.font_size_spin = QSpinBox()
        self.font_size_spin.setRange(12, 44)
        self.font_size_spin.setSuffix(" px")
        ui_form.addRow("Font Size:", self.font_size_spin)

        opacity_row = QHBoxLayout()
        self.opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.opacity_slider.setRange(30, 100)
        self.opacity_value_lbl = QLabel("85%")
        self.opacity_value_lbl.setFixedWidth(40)
        self.opacity_slider.valueChanged.connect(
            lambda val: self.opacity_value_lbl.setText(f"{val}%")
        )
        opacity_row.addWidget(self.opacity_slider, 1)
        opacity_row.addWidget(self.opacity_value_lbl)
        ui_form.addRow("Overlay Opacity:", opacity_row)

        root.addWidget(ui_group)

        # --- Dialog Buttons ---
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    @staticmethod
    def _toggle_key_visibility(edit: QLineEdit, button: QPushButton) -> None:
        if edit.echoMode() == QLineEdit.EchoMode.Password:
            edit.setEchoMode(QLineEdit.EchoMode.Normal)
            button.setText("Hide")
        else:
            edit.setEchoMode(QLineEdit.EchoMode.Password)
            button.setText("Show")

    def _on_provider_changed(self) -> None:
        provider = self.provider_combo.currentData()
        self.provider_stack.setCurrentIndex(1 if provider == "groq" else 0)

    def _run_api_key_test(self, provider: str) -> None:
        if self._test_worker is not None and self._test_worker.isRunning():
            return

        if provider == "groq":
            api_key = self.groq_key_edit.text().strip()
            preferred_model = ""
            self.test_groq_btn.setEnabled(False)
            self.test_groq_btn.setText("Testing...")
            self.groq_test_status.setStyleSheet("font-size: 12px; color: #38bdf8;")
            self.groq_test_status.setText("Testing Groq API key...")
        else:
            api_key = self.gemini_key_edit.text().strip()
            preferred_model = self.gemini_model_combo.currentText().strip()
            self.test_gemini_btn.setEnabled(False)
            self.test_gemini_btn.setText("Testing...")
            self.gemini_test_status.setStyleSheet("font-size: 12px; color: #38bdf8;")
            self.gemini_test_status.setText("Listing available Gemini Flash models...")

        self._test_worker = ApiKeyTestWorker(
            provider=provider,
            api_key=api_key,
            preferred_model=preferred_model,
            parent=self,
        )
        if provider == "gemini":
            self._test_worker.progress_changed.connect(self.gemini_test_status.setText)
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
            self.test_groq_btn.setEnabled(True)
            self.test_groq_btn.setText("Test Key")
            self.groq_test_status.setStyleSheet(f"font-size: 12px; color: {color};")
            self.groq_test_status.setText(prefix + message)
            return

        self.test_gemini_btn.setEnabled(True)
        self.test_gemini_btn.setText("Test Key")
        self.gemini_test_status.setStyleSheet(f"font-size: 12px; color: {color};")
        self.gemini_test_status.setText(prefix + message)

        if models:
            current_text = recommended or self.gemini_model_combo.currentText().strip()
            self.gemini_model_combo.blockSignals(True)
            self.gemini_model_combo.clear()
            for mdl in models:
                self.gemini_model_combo.addItem(mdl)
            if "auto" not in models:
                self.gemini_model_combo.addItem("auto")
            self.gemini_model_combo.setCurrentText(current_text or models[0])
            self.gemini_model_combo.blockSignals(False)

    def _load_audio_devices(self, selected_index: Optional[int] = None) -> None:
        current_selection = (
            selected_index
            if selected_index is not None
            else self.device_combo.currentData()
        )
        self.device_combo.clear()
        self.device_combo.addItem("System Default (WASAPI Loopback)", None)

        for dev in list_loopback_devices():
            suffix = " [Default]" if dev["is_default"] else ""
            label = f"{dev['name']}{suffix}"
            self.device_combo.addItem(label, dev["index"])

        idx = self.device_combo.findData(current_selection)
        if idx >= 0:
            self.device_combo.setCurrentIndex(idx)

    def _populate_values(self) -> None:
        self._select_combo_data(self.provider_combo, self._config.cloud_provider)
        self._on_provider_changed()

        self.gemini_key_edit.setText(self._config.gemini_api_key)
        self.gemini_model_combo.setCurrentText(
            self._config.gemini_model or DEFAULT_GEMINI_MODEL
        )
        self.groq_key_edit.setText(self._config.groq_api_key)

        self._select_combo_data(self.source_lang_combo, self._config.source_language)
        self._select_combo_data(self.target_lang_combo, self._config.target_language)
        self._select_combo_data(self.engine_combo, self._config.translation_engine)
        self._select_combo_data(self.display_mode_combo, self._config.display_mode)

        self._load_audio_devices(selected_index=self._config.audio_device_index)

        self.silence_spin.setValue(self._config.silence_threshold)
        self.pause_spin.setValue(self._config.pause_duration)
        self.max_chunk_spin.setValue(self._config.max_chunk_duration)

        self.font_size_spin.setValue(self._config.font_size)
        pct = int(round(self._config.overlay_opacity * 100))
        self.opacity_slider.setValue(pct)
        self.opacity_value_lbl.setText(f"{pct}%")

    @staticmethod
    def _select_combo_data(combo: QComboBox, value) -> None:
        idx = combo.findData(value)
        if idx >= 0:
            combo.setCurrentIndex(idx)

    def get_config(self) -> AppConfig:
        """Return updated AppConfig reflecting the user's selections."""
        self._config.cloud_provider = str(self.provider_combo.currentData())
        self._config.gemini_api_key = self.gemini_key_edit.text().strip()
        self._config.gemini_model = (
            self.gemini_model_combo.currentText().strip() or DEFAULT_GEMINI_MODEL
        )
        self._config.groq_api_key = self.groq_key_edit.text().strip()
        self._config.source_language = str(self.source_lang_combo.currentData())
        self._config.target_language = str(self.target_lang_combo.currentData())
        self._config.translation_engine = str(self.engine_combo.currentData())
        self._config.display_mode = str(self.display_mode_combo.currentData())
        self._config.audio_device_index = self.device_combo.currentData()
        self._config.audio_device_name = self.device_combo.currentText()
        self._config.silence_threshold = float(self.silence_spin.value())
        self._config.pause_duration = float(self.pause_spin.value())
        self._config.max_chunk_duration = float(self.max_chunk_spin.value())
        self._config.font_size = int(self.font_size_spin.value())
        self._config.overlay_opacity = self.opacity_slider.value() / 100.0
        return self._config.clamped()

    def closeEvent(self, event) -> None:
        if self._test_worker is not None and self._test_worker.isRunning():
            self._test_worker.wait(1500)
        super().closeEvent(event)
