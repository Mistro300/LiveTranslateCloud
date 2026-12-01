# LiveTranslate Cloud

Ultra-lightweight, cloud-only Windows desktop application that captures Windows system audio in real time (Zoom, Google Meet, Discord, YouTube, videos) via WASAPI Loopback and displays live translated subtitles in a modern dark-slate dashboard and an always-on-top floating subtitle bar.

## Features

- **Zero Local ML Bloat:** No PyTorch, Whisper, or multi-gigabyte local models — audio chunks are processed strictly in memory (`io.BytesIO`, 16 kHz mono WAV).
- **Direct Windows Audio Capture:** Uses `pyaudiowpatch` (WASAPI Loopback) with no virtual audio cable required, plus anti-aliasing decimation, quiet-speech peak normalization, and low-latency soft-cut VAD.
- **Cloud Providers:**
  - **Google Gemini API (Default):** Single-request audio transcription + translation (`types.Part.from_bytes`) with automatic Flash model discovery and `503`/`429`/`404` failover.
  - **Groq API (Optional):** `whisper-large-v3-turbo` STT + `deep-translator` (`GoogleTranslator`) or `llama-3.3-70b-versatile` LLM translation.
- **Modern Windows 11 UI:** Dark-slate sidebar dashboard, animated segmented VU meter, Arabic RTL support with bundled **Zain** font, live transcript feed + saved history, floating always-on-top subtitle bar toggle, and System Tray integration.
- **Installer-Ready & Auto-Updating:** Stores settings and transcripts in `%APPDATA%\LiveTranslateCloud\` and checks GitHub Releases automatically for new installers.

## Run from Source

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

## Build Standalone App & Windows Installer

```powershell
.\build_app.bat
```

Outputs:
- Standalone bundle: `dist\LiveTranslateCloud\LiveTranslateCloud.exe`
- Windows installer: `dist\installer\LiveTranslateCloud_Setup.exe`
