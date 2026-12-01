"""Configuration persistence (%APPDATA%\\LiveTranslateCloud), transcripts, and language metadata."""

from __future__ import annotations

import json
import logging
import os
import shutil
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

APP_NAME = "LiveTranslate Cloud"
APP_USER_MODEL_ID = "LiveTranslateCloud.App.1"


def get_app_data_dir() -> Path:
    """Return Windows installer-ready per-user data dir (`%APPDATA%\\LiveTranslateCloud`)."""
    appdata = os.environ.get("APPDATA")
    if appdata:
        base = Path(appdata)
    else:
        base = Path.home() / "AppData" / "Roaming"
    return base / "LiveTranslateCloud"


APP_DATA_DIR = get_app_data_dir()
CONFIG_PATH = APP_DATA_DIR / "config.json"
TRANSCRIPTS_DIR = APP_DATA_DIR / "transcripts"
LEGACY_CONFIG_PATH = Path(__file__).resolve().parent / "config.json"

DEFAULT_GEMINI_MODEL = "gemini-3.6-flash"
GEMINI_SUGGESTED_MODELS: tuple[str, ...] = (
    "gemini-3.6-flash",
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.0-flash",
    "auto",
)

CLOUD_PROVIDERS: dict[str, str] = {
    "gemini": "Google Gemini API (Default — Single-Request Audio)",
    "groq": "Groq API (Whisper + Google/LLM Translate)",
}

# Source languages include "auto" for automatic language detection.
SOURCE_LANGUAGES: dict[str, str] = {
    "auto": "Auto-Detect",
    "en": "English",
    "ar": "Arabic (العربية)",
    "fr": "French (Français)",
    "de": "German (Deutsch)",
    "es": "Spanish (Español)",
    "it": "Italian (Italiano)",
    "pt": "Portuguese (Português)",
    "tr": "Turkish (Türkçe)",
    "ru": "Russian (Русский)",
    "ja": "Japanese (日本語)",
    "ko": "Korean (한국어)",
    "zh": "Chinese (中文)",
    "hi": "Hindi (हिन्दी)",
    "nl": "Dutch (Nederlands)",
    "pl": "Polish (Polski)",
    "uk": "Ukrainian (Українська)",
    "sv": "Swedish (Svenska)",
}

# Target languages exclude "auto".
TARGET_LANGUAGES: dict[str, str] = {
    code: name for code, name in SOURCE_LANGUAGES.items() if code != "auto"
}

# Whisper verbose_json often returns full English language names (e.g. "arabic", "english").
WHISPER_LANGUAGE_MAP: dict[str, str] = {
    "english": "en",
    "arabic": "ar",
    "french": "fr",
    "german": "de",
    "spanish": "es",
    "italian": "it",
    "portuguese": "pt",
    "turkish": "tr",
    "russian": "ru",
    "japanese": "ja",
    "korean": "ko",
    "chinese": "zh",
    "mandarin": "zh",
    "hindi": "hi",
    "dutch": "nl",
    "polish": "pl",
    "ukrainian": "uk",
    "swedish": "sv",
}

# GoogleTranslator uses "zh-CN" for Simplified Chinese.
GOOGLE_LANG_CODE_MAP: dict[str, str] = {
    "zh": "zh-CN",
}

RTL_LANGUAGES: set[str] = {"ar", "he", "fa", "ur"}

TRANSLATION_ENGINES: dict[str, str] = {
    "google": "Google Translate (Fast & Free)",
    "groq_llm": "Groq LLM (llama-3.3-70b-versatile)",
}

DISPLAY_MODES: dict[str, str] = {
    "both": "Original + Translation",
    "translation_only": "Translation Only",
}


def contains_rtl(text: str) -> bool:
    """Return True if text contains Arabic, Hebrew, or other RTL characters."""
    for ch in text:
        code = ord(ch)
        if (
            0x0590 <= code <= 0x05FF  # Hebrew
            or 0x0600 <= code <= 0x06FF  # Arabic
            or 0x0750 <= code <= 0x077F  # Arabic Supplement
            or 0x08A0 <= code <= 0x08FF  # Arabic Extended-A
            or 0xFB50 <= code <= 0xFDFF  # Arabic Presentation Forms-A
            or 0xFE70 <= code <= 0xFEFF  # Arabic Presentation Forms-B
        ):
            return True
    return False


@dataclass
class AppConfig:
    """Persistent application configuration."""

    cloud_provider: str = "gemini"  # "gemini" | "groq"
    gemini_api_key: str = ""
    gemini_model: str = DEFAULT_GEMINI_MODEL
    groq_api_key: str = ""
    audio_device_index: Optional[int] = None
    audio_device_name: str = "System Default (WASAPI Loopback)"
    source_language: str = "auto"
    target_language: str = "ar"
    translation_engine: str = "google"  # Used when cloud_provider == "groq"
    display_mode: str = "both"  # "both" | "translation_only"
    show_floating_overlay: bool = True
    font_size: int = 20
    overlay_opacity: float = 0.85
    silence_threshold: float = 0.010
    pause_duration: float = 0.4
    max_chunk_duration: float = 2.6
    window_x: Optional[int] = None
    window_y: Optional[int] = None
    window_width: int = 860

    def active_api_key(self) -> str:
        """Return the API key for the currently selected cloud provider."""
        if self.cloud_provider == "groq":
            return self.groq_api_key.strip()
        return self.gemini_api_key.strip()

    def clamped(self) -> "AppConfig":
        """Ensure numeric and enum fields stay within safe bounds."""
        if self.cloud_provider not in CLOUD_PROVIDERS:
            self.cloud_provider = "gemini"
        self.gemini_model = (self.gemini_model or DEFAULT_GEMINI_MODEL).strip()
        if self.source_language not in SOURCE_LANGUAGES:
            self.source_language = "auto"
        if self.target_language not in TARGET_LANGUAGES:
            self.target_language = "ar"
        if self.translation_engine not in TRANSLATION_ENGINES:
            self.translation_engine = "google"
        if self.display_mode not in DISPLAY_MODES:
            self.display_mode = "both"
        self.show_floating_overlay = bool(self.show_floating_overlay)
        self.font_size = max(12, min(44, int(self.font_size)))
        self.overlay_opacity = max(0.25, min(1.0, float(self.overlay_opacity)))
        self.silence_threshold = max(0.001, min(0.2, float(self.silence_threshold)))
        self.pause_duration = max(0.2, min(2.5, float(self.pause_duration)))
        self.max_chunk_duration = max(1.5, min(10.0, float(self.max_chunk_duration)))
        self.window_width = max(420, min(2400, int(self.window_width)))
        return self


def _migrate_legacy_config_if_needed(target_path: Path) -> None:
    """One-time migration from legacy script-directory config.json into %APPDATA%."""
    if target_path != CONFIG_PATH:
        return
    if target_path.exists() or not LEGACY_CONFIG_PATH.exists():
        return
    try:
        target_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(LEGACY_CONFIG_PATH, target_path)
        logger.info("Migrated legacy config.json to %s", target_path)
    except Exception as exc:
        logger.warning("Could not migrate legacy config.json: %s", exc)


def load_config(path: Path = CONFIG_PATH) -> AppConfig:
    """Load AppConfig from JSON file in %APPDATA%\\LiveTranslateCloud, falling back to defaults."""
    _migrate_legacy_config_if_needed(path)
    if not path.exists():
        return AppConfig()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return AppConfig()
        valid_fields = {f for f in AppConfig.__dataclass_fields__}
        filtered = {k: v for k, v in raw.items() if k in valid_fields}
        return AppConfig(**filtered).clamped()
    except Exception as exc:
        logger.warning("Failed to load config from %s: %s", path, exc)
        return AppConfig()


def save_config(config: AppConfig, path: Path = CONFIG_PATH) -> None:
    """Persist AppConfig to JSON file in %APPDATA%\\LiveTranslateCloud."""
    config.clamped()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(asdict(config), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    except Exception as exc:
        logger.error("Failed to save config to %s: %s", path, exc)


# ----------------------------------------------------------------------
# Transcript History Storage (%APPDATA%\LiveTranslateCloud\transcripts)
# ----------------------------------------------------------------------
def ensure_transcripts_dir(base_dir: Path = TRANSCRIPTS_DIR) -> Path:
    base_dir.mkdir(parents=True, exist_ok=True)
    return base_dir


def format_transcript_as_text(entries: list[dict]) -> str:
    """Format transcript entries into clean UTF-8 plain text."""
    lines: list[str] = []
    for item in entries:
        ts = item.get("timestamp", "")
        orig = (item.get("original") or "").strip()
        trans = (item.get("translated") or "").strip()
        if orig:
            lines.append(f"[{ts}] {orig}")
        if trans and trans != orig:
            lines.append(f"           {trans}")
        lines.append("")
    return "\n".join(lines).strip() + ("\n" if lines else "")


def save_transcript_session(
    entries: list[dict],
    source_language: str,
    target_language: str,
    base_dir: Path = TRANSCRIPTS_DIR,
) -> Optional[Path]:
    """Save a non-empty transcript session as JSON in %APPDATA%\\LiveTranslateCloud\\transcripts."""
    if not entries:
        return None
    ensure_transcripts_dir(base_dir)
    now = datetime.now()
    filename = f"session_{now.strftime('%Y-%m-%d_%H-%M-%S')}.json"
    out_path = base_dir / filename
    payload = {
        "created_at": now.isoformat(timespec="seconds"),
        "source_language": source_language,
        "target_language": target_language,
        "entries": entries,
    }
    try:
        out_path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        return out_path
    except Exception as exc:
        logger.error("Failed to save transcript session to %s: %s", out_path, exc)
        return None


def list_transcript_sessions(base_dir: Path = TRANSCRIPTS_DIR) -> list[dict]:
    """Return metadata for saved transcript sessions, newest first."""
    if not base_dir.exists():
        return []
    sessions: list[dict] = []
    for path in sorted(base_dir.glob("session_*.json"), reverse=True):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            entries = data.get("entries") or []
            sessions.append(
                {
                    "path": path,
                    "filename": path.name,
                    "created_at": data.get("created_at", path.stem),
                    "source_language": data.get("source_language", "auto"),
                    "target_language": data.get("target_language", "ar"),
                    "count": len(entries),
                    "entries": entries,
                }
            )
        except Exception as exc:
            logger.warning("Skipping unreadable transcript %s: %s", path, exc)
    return sessions
