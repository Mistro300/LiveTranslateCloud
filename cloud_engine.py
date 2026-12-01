"""Cloud Speech-to-Text and Translation workers for Google Gemini (default) and Groq."""

from __future__ import annotations

import concurrent.futures
import json
import logging
import queue
import re
import threading
import time
from typing import Callable, Optional

from deep_translator import GoogleTranslator
from google import genai
from google.genai import errors as genai_errors
from google.genai import types as genai_types
from groq import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AuthenticationError,
    Groq,
    RateLimitError,
)
from pydantic import BaseModel
from PyQt6.QtCore import QThread, pyqtSignal

from config import (
    DEFAULT_GEMINI_MODEL,
    GOOGLE_LANG_CODE_MAP,
    SOURCE_LANGUAGES,
    TARGET_LANGUAGES,
    WHISPER_LANGUAGE_MAP,
)

logger = logging.getLogger(__name__)

WHISPER_MODEL = "whisper-large-v3-turbo"
GROQ_LLM_MODEL = "llama-3.3-70b-versatile"

# Common STT hallucinations produced on silence, ambient noise, or music.
HALLUCINATION_EXACT: set[str] = {
    "",
    "thank you",
    "thank you very much",
    "thank you so much",
    "thanks",
    "thanks for watching",
    "thank you for watching",
    "thanks for listening",
    "thank you for listening",
    "please subscribe",
    "subscribe",
    "like and subscribe",
    "see you next time",
    "see you in the next video",
    "bye",
    "bye bye",
    "goodbye",
    "you",
    "mbc",
    "mbc news",
    "mbc 뉴스",
    "mbc 뉴스 이덕영입니다",
    "sbs",
    "kbs",
    "music",
    "applause",
    "laughter",
    "silence",
    "subtitles by",
    "amara.org",
    "ترجمة",
    "شكراً للمشاهدة",
    "شكرا للمشاهدة",
    "اشترك في القناة",
    "اشتركوا في القناة",
    "sous-titres",
    "merci d'avoir regardé",
    "untertitel",
    "vielen dank fürs zuschauen",
    "gracias por ver",
    "ご視聴ありがとうございました",
    "시청해주셔서 감사합니다",
}

HALLUCINATION_SUBSTRINGS: tuple[str, ...] = (
    "amara.org",
    "subtitles by",
    "subtitle by",
    "translated by",
    "transcribed by",
    "captions by",
    "captioned by",
    "mbc 뉴스",
    "mbc news",
    "thanks for watching",
    "thank you for watching",
    "subscribe to my channel",
    "don't forget to subscribe",
    "copyright",
    "www.",
    "http://",
    "https://",
)

_PUNCT_RE = re.compile(r"[^\w\s]", flags=re.UNICODE)
_SPACE_RE = re.compile(r"\s+")
_GEMINI_VER_RE = re.compile(r"gemini-(\d+)(?:\.(\d+))?")
_GEMINI_EXCLUDED_TOKENS = (
    "embedding",
    "imagen",
    "veo",
    "lyria",
    "tts",
    "image",
    "audio-dialog",
    "native-audio",
    "aqa",
    "live",
)


class SubtitlePayload(BaseModel):
    """Structured JSON schema returned by Gemini for single-request audio STT + translation."""

    original: str = ""
    translated: str = ""


class TranslationOnlyPayload(BaseModel):
    """Minimal JSON schema when display_mode == 'translation_only' (faster output)."""

    translated: str = ""


def _normalize_text(text: str) -> str:
    cleaned = _PUNCT_RE.sub(" ", text.lower())
    return _SPACE_RE.sub(" ", cleaned).strip()


def is_hallucination(text: str, avg_no_speech_prob: Optional[float] = None) -> bool:
    """Detect common silence hallucinations and garbage outputs."""
    if not text or not text.strip():
        return True

    stripped = text.strip()
    if avg_no_speech_prob is not None and avg_no_speech_prob >= 0.80:
        return True

    # Pure musical notes, brackets, or punctuation like "[Music]" or "♪♪"
    if re.fullmatch(r"[\s\[\]\(\)\.\,\!\?\-\—\–\♪\♫\*\_\~\"\'`]+", stripped):
        return True
    if re.fullmatch(
        r"[\[\(](music|applause|laughter|silence|noise|blank_audio|no speech)[\]\)]",
        stripped.lower(),
    ):
        return True

    norm = _normalize_text(stripped)
    if not norm:
        return True

    if norm in HALLUCINATION_EXACT:
        return True

    for sub in HALLUCINATION_SUBSTRINGS:
        if sub in stripped.lower() or sub in norm:
            return True

    # Detect repetitive hallucination loops like "thank you thank you thank you"
    words = norm.split()
    if len(words) >= 4 and len(set(words)) == 1:
        return True
    if len(words) >= 6:
        pairs = [f"{words[i]} {words[i + 1]}" for i in range(0, len(words) - 1, 2)]
        if len(pairs) >= 3 and len(set(pairs)) == 1:
            return True

    return False


def _normalize_lang_code(lang: Optional[str]) -> Optional[str]:
    if not lang:
        return None
    low = lang.strip().lower()
    if low in WHISPER_LANGUAGE_MAP:
        return WHISPER_LANGUAGE_MAP[low]
    if low in TARGET_LANGUAGES:
        return low
    if "-" in low:
        prefix = low.split("-", 1)[0]
        if prefix in TARGET_LANGUAGES:
            return prefix
    return low


def _gemini_flash_sort_key(model_name: str) -> tuple:
    """Rank fast Gemini Flash audio-capable models newest-first."""
    low = model_name.lower()
    m = _GEMINI_VER_RE.search(low)
    major = int(m.group(1)) if m else 0
    minor = int(m.group(2)) if (m and m.group(2)) else 0

    # Prefer full flash over lite at the same version, and stable over preview/exp.
    is_not_lite = 0 if "lite" in low else 1
    if "exp" in low:
        stability = 0
    elif "preview" in low:
        stability = 1
    else:
        stability = 2

    is_alias = 0 if re.search(r"-\d{2,4}$", low) else 1
    return (major, minor, is_not_lite, stability, is_alias, -len(low))


def discover_gemini_flash_models(client: genai.Client) -> list[str]:
    """Query `client.models.list()` and return fast audio-capable Gemini Flash models newest-first."""
    candidates: list[str] = []
    seen: set[str] = set()

    for model in client.models.list():
        raw_name = getattr(model, "name", "") or ""
        short_name = raw_name.removeprefix("models/").strip()
        if not short_name or short_name in seen:
            continue

        low = short_name.lower()
        if "gemini" not in low or "flash" not in low:
            continue
        if any(tok in low for tok in _GEMINI_EXCLUDED_TOKENS):
            continue

        actions = getattr(model, "supported_actions", None) or []
        if actions and "generateContent" not in actions:
            continue

        seen.add(short_name)
        candidates.append(short_name)

    candidates.sort(key=_gemini_flash_sort_key, reverse=True)
    return candidates


def parse_subtitle_json(raw_text: str) -> tuple[str, str]:
    """Safely parse `{"original": "...", "translated": "..."}` from model output."""
    text = (raw_text or "").strip()
    if not text:
        return "", ""

    # Strip optional markdown code fences if present
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)

    data = None
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if match:
            try:
                data = json.loads(match.group(0))
            except json.JSONDecodeError:
                data = None

    if not isinstance(data, dict):
        return "", ""

    original = str(data.get("original") or "").strip()
    translated = str(data.get("translated") or "").strip()
    return original, translated


def _format_genai_error(exc: Exception) -> str:
    """Return a concise, human-readable error message from a google-genai exception."""
    code = getattr(exc, "code", None)
    msg = getattr(exc, "message", None)
    if not msg:
        raw = str(exc)
        match = re.search(r"'message':\s*'([^']+)'", raw)
        msg = match.group(1) if match else raw
    msg = _SPACE_RE.sub(" ", str(msg)).strip()
    if len(msg) > 140:
        msg = msg[:137].rstrip() + "..."
    return f"{code}: {msg}" if code else msg


def _is_model_failover_error(exc: Exception) -> bool:
    """Return True if switching to another Gemini Flash model may recover from `exc`."""
    if isinstance(exc, genai_errors.ServerError):
        return True
    if isinstance(exc, genai_errors.ClientError):
        code = getattr(exc, "code", None)
        if code in (404, 429):
            return True
    return False


def _make_gemini_client(
    api_key: str,
    timeout_ms: int = 15_000,
    attempts: int = 1,
) -> genai.Client:
    """Create a fast-failing Gemini client without long SDK exponential backoff stalls."""
    # Gemini API rejects deadlines shorter than 10s (10_000 ms).
    safe_timeout_ms = max(12_000, int(timeout_ms))
    return genai.Client(
        api_key=api_key,
        http_options=genai_types.HttpOptions(
            timeout=safe_timeout_ms,
            retry_options=genai_types.HttpRetryOptions(attempts=attempts),
        ),
    )


def _thinking_config_for_model(model_name: str) -> Optional[genai_types.ThinkingConfig]:
    """Minimize or disable thinking tokens on Flash 2.5/3.x models for low-latency subtitles."""
    low = model_name.lower()
    m = _GEMINI_VER_RE.search(low)
    if not m:
        return None
    major = int(m.group(1))
    minor = int(m.group(2)) if m.group(2) else 0
    if major >= 3:
        return genai_types.ThinkingConfig(thinking_level=genai_types.ThinkingLevel.MINIMAL)
    if major == 2 and minor >= 5:
        return genai_types.ThinkingConfig(thinking_budget=0)
    return None


def _prioritize_diverse_models(models: list[str], exclude: str = "") -> list[str]:
    """Order fallback models so distinct version families (e.g. 3.x, 2.5, 2.0) are tried first."""
    filtered = [m for m in models if m != exclude]
    primary: list[str] = []
    secondary: list[str] = []
    seen_families: set[tuple[int, int, bool]] = set()

    for mdl in filtered:
        low = mdl.lower()
        m = _GEMINI_VER_RE.search(low)
        fam = (int(m.group(1)), int(m.group(2) or 0), "lite" in low) if m else (0, 0, False)
        if fam not in seen_families:
            seen_families.add(fam)
            primary.append(mdl)
        else:
            secondary.append(mdl)

    return primary + secondary


def test_gemini_api_key(
    api_key: str,
    preferred_model: str = "",
    on_progress: Optional[Callable[[str], None]] = None,
) -> tuple[bool, str, list[str], str]:
    """Validate a Gemini API key, discover available Flash models, and probe them in parallel.

    Probes discovered Flash models concurrently so a single busy/503/504 model never blocks
    finding a fast, healthy Flash model on the user's account.

    Returns `(ok, message, flash_models, recommended_model)`.
    """
    key = api_key.strip()
    if not key:
        return False, "Please enter a Gemini API key first.", [], preferred_model

    if on_progress:
        on_progress("Listing available Gemini Flash models...")

    try:
        client = _make_gemini_client(key, timeout_ms=15_000, attempts=1)
        flash_models = discover_gemini_flash_models(client)
    except Exception as exc:
        return False, f"Gemini API key check failed: {_format_genai_error(exc)}", [], preferred_model

    # Build ordered, deduplicated list of all discovered Flash candidates.
    candidates: list[str] = []
    pref = preferred_model.strip()
    if pref and pref.lower() != "auto":
        candidates.append(pref)
    for mdl in flash_models:
        if mdl not in candidates:
            candidates.append(mdl)
    if not candidates:
        candidates.append(DEFAULT_GEMINI_MODEL)

    to_try = candidates[:10]
    if on_progress:
        on_progress(f"Found {len(flash_models)} Flash models — testing them in parallel...")

    def _probe(model_name: str) -> tuple[str, bool, float, str, bool]:
        start = time.monotonic()
        probe_client = _make_gemini_client(key, timeout_ms=15_000, attempts=1)
        t_cfg = _thinking_config_for_model(model_name)
        cfg = genai_types.GenerateContentConfig(temperature=0.0, thinking_config=t_cfg)
        try:
            probe_client.models.generate_content(
                model=model_name,
                contents="Reply with OK.",
                config=cfg,
            )
            return model_name, True, time.monotonic() - start, "", False
        except Exception as exc:
            # If a model rejects thinking_config with 400, retry once cleanly without it.
            if t_cfg is not None and isinstance(exc, genai_errors.ClientError) and getattr(exc, "code", None) == 400:
                try:
                    probe_client.models.generate_content(
                        model=model_name,
                        contents="Reply with OK.",
                        config=genai_types.GenerateContentConfig(temperature=0.0),
                    )
                    return model_name, True, time.monotonic() - start, "", False
                except Exception as retry_exc:
                    exc = retry_exc
            is_auth = (
                isinstance(exc, genai_errors.ClientError)
                and (
                    getattr(exc, "code", None) in (401, 403)
                    or "api_key_invalid" in str(exc).lower()
                    or "api key not valid" in str(exc).lower()
                )
            )
            return model_name, False, time.monotonic() - start, _format_genai_error(exc), is_auth

    rank_index = {m: i for i, m in enumerate(to_try)}
    successes: list[tuple[str, float]] = []
    failures: dict[str, str] = {}

    executor = concurrent.futures.ThreadPoolExecutor(max_workers=min(6, len(to_try)))
    futures = {executor.submit(_probe, mdl): mdl for mdl in to_try}
    try:
        pending = set(futures.keys())
        while pending:
            # Once we have at least one healthy model, wait briefly (1.5s) in case a higher-ranked
            # model is also fast, then immediately return without waiting for slow/504 models.
            wait_timeout = 1.5 if successes else 16.0
            done, pending = concurrent.futures.wait(
                pending,
                timeout=wait_timeout,
                return_when=concurrent.futures.FIRST_COMPLETED,
            )
            if not done:
                break

            for fut in done:
                mdl, ok, elapsed, err_msg, is_auth = fut.result()
                if is_auth:
                    return False, f"Invalid Gemini API key: {err_msg}", flash_models, to_try[0]
                if ok:
                    successes.append((mdl, elapsed))
                    if on_progress:
                        on_progress(f"Verified {mdl} ({elapsed:.1f}s) — finalizing...")
                    # If the #1 preferred model succeeded, return immediately!
                    if rank_index.get(mdl, 99) == 0:
                        pending.clear()
                        break
                else:
                    failures[mdl] = err_msg
    finally:
        executor.shutdown(wait=False, cancel_futures=True)

    if successes:
        # Pick highest-ranked healthy model (tie-break by latency).
        successes.sort(key=lambda item: (rank_index.get(item[0], 99), item[1]))
        chosen, latency = successes[0]
        if chosen == to_try[0]:
            return (
                True,
                f"Connected! Verified {chosen} in {latency:.1f}s ({len(flash_models)} Flash models found)",
                flash_models,
                chosen,
            )
        return (
            True,
            f"Connected! {to_try[0]} was busy — selected healthy {chosen} ({latency:.1f}s, {len(flash_models)} Flash models)",
            flash_models,
            chosen,
        )

    last_error = next(iter(failures.values()), "Request timed out")
    fallback_pick = flash_models[0] if flash_models else to_try[0]
    return (
        False,
        f"Key is valid ({len(flash_models)} Flash models found), but all tested models are currently busy ({last_error}).",
        flash_models,
        fallback_pick,
    )


def test_groq_api_key(api_key: str) -> tuple[bool, str]:
    """Validate a Groq API key by listing available models."""
    key = api_key.strip()
    if not key:
        return False, "Please enter a Groq API key first."
    try:
        client = Groq(api_key=key, timeout=12.0, max_retries=0)
        models = client.models.list()
        count = len(getattr(models, "data", []) or [])
        return True, f"Connected! Groq API key is valid ({count} models available)."
    except Exception as exc:
        return False, f"Groq API key check failed: {exc}"


class GeminiEngine:
    """Single-request Google Gemini audio transcription + translation engine."""

    def __init__(self, api_key: str, model_name: str = DEFAULT_GEMINI_MODEL) -> None:
        self._api_key = api_key.strip()
        self._configured_model = (model_name or DEFAULT_GEMINI_MODEL).strip()
        self._resolved_model: Optional[str] = None
        self._discovered_models: list[str] = []
        self._client: Optional[genai.Client] = (
            _make_gemini_client(self._api_key, timeout_ms=15_000, attempts=1)
            if self._api_key
            else None
        )

    @property
    def active_model(self) -> str:
        return self._resolved_model or self._configured_model

    def update(self, api_key: str, model_name: str) -> None:
        key = api_key.strip()
        mdl = (model_name or DEFAULT_GEMINI_MODEL).strip()
        if key != self._api_key:
            self._api_key = key
            self._client = (
                _make_gemini_client(key, timeout_ms=15_000, attempts=1) if key else None
            )
            self._resolved_model = None
            self._discovered_models = []
        if mdl != self._configured_model:
            self._configured_model = mdl
            self._resolved_model = None

    def _discover_models(self) -> list[str]:
        if not self._discovered_models and self._client is not None:
            self._discovered_models = discover_gemini_flash_models(self._client)
        return self._discovered_models

    def _ensure_model(self, force_discover: bool = False) -> str:
        if not self._client:
            raise ValueError(
                "Gemini API key is missing. Open Settings to add a key from aistudio.google.com/apikey."
            )

        if not force_discover and self._resolved_model:
            return self._resolved_model

        if not force_discover and self._configured_model.lower() != "auto":
            self._resolved_model = self._configured_model
            return self._resolved_model

        discovered = self._discover_models()
        if discovered:
            self._resolved_model = discovered[0]
            logger.info("Auto-selected latest Gemini Flash model: %s", self._resolved_model)
            return self._resolved_model

        self._resolved_model = DEFAULT_GEMINI_MODEL
        return self._resolved_model

    def _call_generate(
        self,
        model_name: str,
        wav_bytes: bytes,
        source_language: str,
        target_language: str,
        translation_only: bool = False,
    ):
        assert self._client is not None
        src_hint = (
            ""
            if source_language == "auto"
            else f"Spoken language: {SOURCE_LANGUAGES.get(source_language, source_language)}. "
        )
        target_name = TARGET_LANGUAGES.get(target_language, target_language)

        if translation_only:
            prompt = (
                f"{src_hint}Translate speech in this audio naturally into {target_name} subtitles. "
                f'Silence/noise -> {{"translated":""}}.'
            )
            schema = TranslationOnlyPayload
        else:
            prompt = (
                f"{src_hint}Transcribe speech into `original` and translate naturally into "
                f'{target_name} in `translated`. Silence/noise -> {{"original":"","translated":""}}.'
            )
            schema = SubtitlePayload

        audio_part = genai_types.Part.from_bytes(data=wav_bytes, mime_type="audio/wav")
        t_cfg = _thinking_config_for_model(model_name)

        try:
            return self._client.models.generate_content(
                model=model_name,
                contents=[audio_part, prompt],
                config=genai_types.GenerateContentConfig(
                    temperature=0.0,
                    thinking_config=t_cfg,
                    response_mime_type="application/json",
                    response_schema=schema,
                ),
            )
        except genai_errors.ClientError as exc:
            if t_cfg is not None and getattr(exc, "code", None) == 400:
                return self._client.models.generate_content(
                    model=model_name,
                    contents=[audio_part, prompt],
                    config=genai_types.GenerateContentConfig(
                        temperature=0.0,
                        response_mime_type="application/json",
                        response_schema=schema,
                    ),
                )
            raise

    def transcribe_and_translate(
        self,
        wav_bytes: bytes,
        source_language: str = "auto",
        target_language: str = "ar",
        translation_only: bool = False,
    ) -> tuple[str, str]:
        """Send in-memory 16kHz WAV bytes directly to Gemini and return `(original, translated)`.

        Automatically fails over across distinct Flash model families on 404, 429, or 503/504.
        """
        model_name = self._ensure_model()

        try:
            resp = self._call_generate(
                model_name,
                wav_bytes,
                source_language,
                target_language,
                translation_only=translation_only,
            )
        except Exception as exc:
            if not _is_model_failover_error(exc):
                raise

            alternatives = _prioritize_diverse_models(
                self._discover_models(), exclude=model_name
            )[:4]
            if not alternatives:
                raise

            resp = None
            last_exc: Exception = exc
            for alt in alternatives:
                logger.warning(
                    "Gemini model '%s' failed (%s); failing over to '%s'",
                    model_name,
                    _format_genai_error(last_exc),
                    alt,
                )
                try:
                    resp = self._call_generate(
                        alt,
                        wav_bytes,
                        source_language,
                        target_language,
                        translation_only=translation_only,
                    )
                    self._resolved_model = alt
                    break
                except Exception as alt_exc:
                    last_exc = alt_exc
                    if not _is_model_failover_error(alt_exc):
                        raise
            if resp is None:
                raise last_exc

        original = ""
        translated = ""

        parsed = getattr(resp, "parsed", None)
        if isinstance(parsed, SubtitlePayload):
            original = (parsed.original or "").strip()
            translated = (parsed.translated or "").strip()
        elif isinstance(parsed, TranslationOnlyPayload):
            translated = (parsed.translated or "").strip()
        elif isinstance(parsed, dict):
            original = str(parsed.get("original") or "").strip()
            translated = str(parsed.get("translated") or "").strip()
        else:
            original, translated = parse_subtitle_json(getattr(resp, "text", "") or "")

        if not original and not translated:
            return "", ""

        check_text = original or translated
        if check_text and is_hallucination(check_text):
            return "", ""

        if not translated:
            translated = original
        if not original and not translation_only:
            original = translated

        return original, translated


class CloudEngine:
    """Groq Whisper STT + Google Translate / Groq LLM translation engine."""

    def __init__(self, api_key: str) -> None:
        self._api_key = api_key.strip()
        self._client: Optional[Groq] = None
        if self._api_key:
            self._client = Groq(api_key=self._api_key, timeout=15.0, max_retries=1)

    def update_api_key(self, api_key: str) -> None:
        key = api_key.strip()
        if key != self._api_key:
            self._api_key = key
            self._client = Groq(api_key=key, timeout=15.0, max_retries=1) if key else None

    def transcribe(
        self,
        wav_bytes: bytes,
        source_language: str = "auto",
    ) -> tuple[str, Optional[str]]:
        """Transcribe in-memory WAV bytes using Groq whisper-large-v3-turbo."""
        if not self._client:
            raise ValueError("Groq API key is missing. Open Settings to add your key.")

        kwargs: dict = {
            "file": ("audio.wav", wav_bytes, "audio/wav"),
            "model": WHISPER_MODEL,
            "response_format": "verbose_json",
            "temperature": 0.0,
        }
        if source_language and source_language != "auto":
            kwargs["language"] = source_language

        resp = self._client.audio.transcriptions.create(**kwargs)

        text = (getattr(resp, "text", "") or "").strip()
        detected_lang = _normalize_lang_code(getattr(resp, "language", None))

        avg_no_speech: Optional[float] = None
        segments = getattr(resp, "segments", None)
        if segments:
            probs = []
            for seg in segments:
                val = (
                    seg.get("no_speech_prob")
                    if isinstance(seg, dict)
                    else getattr(seg, "no_speech_prob", None)
                )
                if val is not None:
                    probs.append(float(val))
            if probs:
                avg_no_speech = sum(probs) / len(probs)

        if is_hallucination(text, avg_no_speech_prob=avg_no_speech):
            return "", detected_lang

        return text, detected_lang

    def translate(
        self,
        text: str,
        target_language: str,
        source_language: str = "auto",
        detected_language: Optional[str] = None,
        engine: str = "google",
    ) -> str:
        """Translate text into `target_language` via deep-translator or Groq LLM."""
        if not text.strip():
            return ""

        effective_source = detected_language if source_language == "auto" else source_language
        if effective_source and effective_source == target_language:
            return text

        if engine == "groq_llm":
            return self._translate_groq_llm(text, target_language)

        return self._translate_google(text, target_language, source_language)

    def _translate_google(
        self,
        text: str,
        target_language: str,
        source_language: str = "auto",
    ) -> str:
        src = (
            "auto"
            if source_language == "auto"
            else GOOGLE_LANG_CODE_MAP.get(source_language, source_language)
        )
        tgt = GOOGLE_LANG_CODE_MAP.get(target_language, target_language)
        translated = GoogleTranslator(source=src, target=tgt).translate(text)
        return (translated or text).strip()

    def _translate_groq_llm(self, text: str, target_language: str) -> str:
        if not self._client:
            return self._translate_google(text, target_language)

        target_name = TARGET_LANGUAGES.get(target_language, target_language)
        completion = self._client.chat.completions.create(
            model=GROQ_LLM_MODEL,
            temperature=0.2,
            max_tokens=256,
            messages=[
                {
                    "role": "system",
                    "content": (
                        f"You are a real-time subtitle translator. Translate the user's spoken "
                        f"utterance naturally and concisely into {target_name}. "
                        f"Output ONLY the translation—no quotes, no notes, no explanations."
                    ),
                },
                {"role": "user", "content": text},
            ],
        )
        content = completion.choices[0].message.content if completion.choices else ""
        return (content or text).strip()


class CloudWorker(QThread):
    """Background QThread consuming WAV chunks with 2-way pipelining for low-latency subtitles."""

    subtitle_ready = pyqtSignal(str, str)  # (original_text, translated_text)
    status_changed = pyqtSignal(str)
    error_occurred = pyqtSignal(str)
    processing_changed = pyqtSignal(bool)

    def __init__(
        self,
        audio_queue: queue.Queue[bytes],
        cloud_provider: str = "gemini",
        gemini_api_key: str = "",
        gemini_model: str = DEFAULT_GEMINI_MODEL,
        groq_api_key: str = "",
        source_language: str = "auto",
        target_language: str = "ar",
        translation_engine: str = "google",
        display_mode: str = "both",
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.audio_queue = audio_queue
        self.cloud_provider = cloud_provider
        self.gemini_engine = GeminiEngine(gemini_api_key, gemini_model)
        self.groq_engine = CloudEngine(groq_api_key)
        self.source_language = source_language
        self.target_language = target_language
        self.translation_engine = translation_engine
        self.display_mode = display_mode
        self._stop_requested = False
        self._emit_lock = threading.Lock()
        self._last_emitted_seq = 0
        self._backoff_until = 0.0

    def stop(self) -> None:
        self._stop_requested = True

    def update_settings(
        self,
        cloud_provider: str,
        gemini_api_key: str,
        gemini_model: str,
        groq_api_key: str,
        source_language: str,
        target_language: str,
        translation_engine: str,
        display_mode: str = "both",
    ) -> None:
        self.cloud_provider = cloud_provider
        self.gemini_engine.update(gemini_api_key, gemini_model)
        self.groq_engine.update_api_key(groq_api_key)
        self.source_language = source_language
        self.target_language = target_language
        self.translation_engine = translation_engine
        self.display_mode = display_mode

    def _emit_ordered(self, seq_id: int, original_text: str, translated_text: str) -> None:
        if self._stop_requested or (not original_text and not translated_text):
            return
        with self._emit_lock:
            if seq_id > self._last_emitted_seq:
                self._last_emitted_seq = seq_id
                self.subtitle_ready.emit(original_text, translated_text)

    def _process_gemini(self, seq_id: int, wav_bytes: bytes) -> None:
        original_text, translated_text = self.gemini_engine.transcribe_and_translate(
            wav_bytes,
            source_language=self.source_language,
            target_language=self.target_language,
            translation_only=(self.display_mode == "translation_only"),
        )
        self._emit_ordered(seq_id, original_text, translated_text)

    def _process_groq(self, seq_id: int, wav_bytes: bytes) -> None:
        original_text, detected_lang = self.groq_engine.transcribe(
            wav_bytes,
            source_language=self.source_language,
        )
        if not original_text:
            return

        try:
            translated_text = self.groq_engine.translate(
                original_text,
                target_language=self.target_language,
                source_language=self.source_language,
                detected_language=detected_lang,
                engine=self.translation_engine,
            )
        except RateLimitError:
            self.status_changed.emit("Groq LLM rate-limited; using Google Translate")
            try:
                translated_text = self.groq_engine._translate_google(
                    original_text,
                    self.target_language,
                    self.source_language,
                )
            except Exception:
                translated_text = original_text
        except Exception as trans_exc:
            logger.warning("Translation hiccup (%s): %s", self.translation_engine, trans_exc)
            if self.translation_engine == "google":
                try:
                    self.status_changed.emit("Google Translate throttled; using Groq LLM")
                    translated_text = self.groq_engine._translate_groq_llm(
                        original_text,
                        self.target_language,
                    )
                except Exception as llm_exc:
                    logger.warning("Groq LLM fallback failed: %s", llm_exc)
                    self.status_changed.emit("Translation hiccup — retrying on next phrase")
                    translated_text = original_text
            else:
                self.status_changed.emit("Translation hiccup — retrying on next phrase")
                translated_text = original_text

        self._emit_ordered(seq_id, original_text, translated_text)

    def _handle_chunk(self, seq_id: int, wav_bytes: bytes) -> None:
        self.processing_changed.emit(True)
        try:
            if self.cloud_provider == "groq":
                self._process_groq(seq_id, wav_bytes)
            else:
                self._process_gemini(seq_id, wav_bytes)

        except genai_errors.ClientError as g_exc:
            code = getattr(g_exc, "code", None)
            msg_low = str(g_exc).lower()
            if code in (401, 403) or "api_key_invalid" in msg_low or "api key not valid" in msg_low:
                self.error_occurred.emit(
                    "Invalid Gemini API key. Check your key from aistudio.google.com/apikey in Settings."
                )
                self._stop_requested = True
            elif code == 429 or "resource_exhausted" in msg_low or "quota" in msg_low:
                logger.warning("Gemini rate limit hit; backing off 2s")
                self.status_changed.emit("Gemini rate limit — pausing briefly...")
                self._backoff_until = time.monotonic() + 2.0
            else:
                logger.warning("Gemini client error (%s): %s", code, g_exc)
                self.status_changed.emit(f"Gemini error ({code}) — retrying...")
                self._backoff_until = time.monotonic() + 1.0
        except genai_errors.ServerError as gs_exc:
            logger.warning("Gemini server hiccup: %s", gs_exc)
            self.status_changed.emit("Gemini server busy — retrying...")
            self._backoff_until = time.monotonic() + 1.0
        except genai_errors.APIError as ga_exc:
            logger.warning("Gemini API error: %s", ga_exc)
            self.status_changed.emit("Gemini connection hiccup — retrying...")
            self._backoff_until = time.monotonic() + 1.0
        except AuthenticationError:
            self.error_occurred.emit(
                "Invalid Groq API key. Please check your key in Settings."
            )
            self._stop_requested = True
        except ValueError as val_exc:
            self.error_occurred.emit(str(val_exc))
            self._stop_requested = True
        except RateLimitError:
            logger.warning("Groq API rate limit hit; backing off 2s")
            self.status_changed.emit("Rate limit reached — pausing briefly...")
            self._backoff_until = time.monotonic() + 2.0
        except (APIConnectionError, APITimeoutError) as net_exc:
            logger.warning("Network hiccup: %s", net_exc)
            self.status_changed.emit("Network hiccup — waiting for connection...")
            self._backoff_until = time.monotonic() + 1.5
        except APIStatusError as api_exc:
            logger.warning("Groq API status error (%s): %s", api_exc.status_code, api_exc)
            self.status_changed.emit(f"Groq API busy ({api_exc.status_code}) — retrying...")
            self._backoff_until = time.monotonic() + 1.0
        except Exception as exc:
            logger.exception("Unexpected cloud worker error")
            self.status_changed.emit(f"Temporary error: {exc}")
            self._backoff_until = time.monotonic() + 1.0
        finally:
            self.processing_changed.emit(False)

    def run(self) -> None:
        self._stop_requested = False
        self._last_emitted_seq = 0
        self._backoff_until = 0.0
        seq_counter = 0

        in_flight: set[concurrent.futures.Future] = set()
        executor = concurrent.futures.ThreadPoolExecutor(max_workers=2)

        try:
            while not self._stop_requested:
                # Reap completed futures
                in_flight = {f for f in in_flight if not f.done()}

                now = time.monotonic()
                if now < self._backoff_until:
                    time.sleep(min(0.15, self._backoff_until - now))
                    continue

                # Cap to 2 concurrent in-flight cloud requests so order stays fresh & quota safe
                if len(in_flight) >= 2:
                    concurrent.futures.wait(
                        in_flight,
                        timeout=0.1,
                        return_when=concurrent.futures.FIRST_COMPLETED,
                    )
                    continue

                try:
                    wav_bytes = self.audio_queue.get(timeout=0.15)
                except queue.Empty:
                    continue

                # Keep live subtitles current by skipping stale queued chunks if backlogged
                while self.audio_queue.qsize() > 1:
                    try:
                        wav_bytes = self.audio_queue.get_nowait()
                    except queue.Empty:
                        break

                seq_counter += 1
                fut = executor.submit(self._handle_chunk, seq_counter, wav_bytes)
                in_flight.add(fut)
        finally:
            executor.shutdown(wait=False, cancel_futures=True)
