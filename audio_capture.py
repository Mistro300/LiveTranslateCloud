"""Real-time Windows WASAPI loopback audio capture with in-memory resampling and VAD."""

from __future__ import annotations

import io
import logging
import queue
import time
import wave
from collections import deque
from typing import Optional

import numpy as np
from PyQt6.QtCore import QThread, pyqtSignal

try:
    import pyaudiowpatch as pyaudio
except ImportError:  # pragma: no cover - handled gracefully on non-Windows or missing dep
    pyaudio = None

logger = logging.getLogger(__name__)

TARGET_SAMPLE_RATE = 16000
TARGET_CHANNELS = 1
TARGET_SAMPLE_WIDTH = 2  # 16-bit signed PCM


def list_loopback_devices() -> list[dict]:
    """Return available Windows WASAPI loopback audio devices.

    Each item contains: index, name, default_sample_rate, max_input_channels, is_default.
    """
    devices: list[dict] = []
    if pyaudio is None:
        return devices

    p = None
    try:
        p = pyaudio.PyAudio()
        default_index: Optional[int] = None
        try:
            default_loopback = p.get_default_wasapi_loopback()
            default_index = int(default_loopback["index"])
        except Exception:
            default_index = None

        for dev in p.get_loopback_device_info_generator():
            idx = int(dev["index"])
            devices.append(
                {
                    "index": idx,
                    "name": str(dev["name"]),
                    "default_sample_rate": int(dev["defaultSampleRate"]),
                    "max_input_channels": int(dev["maxInputChannels"]),
                    "is_default": idx == default_index,
                }
            )
    except Exception as exc:
        logger.error("Could not enumerate WASAPI loopback devices: %s", exc)
    finally:
        if p is not None:
            try:
                p.terminate()
            except Exception:
                pass
    return devices


def downsample_to_16k_mono(
    pcm_bytes: bytes,
    src_rate: int,
    channels: int,
    target_rate: int = TARGET_SAMPLE_RATE,
) -> np.ndarray:
    """Convert interleaved 16-bit PCM bytes to a 16 kHz mono int16 numpy array in memory.

    Applies a lightweight box/FIR anti-aliasing filter when decimating (e.g. 48 kHz -> 16 kHz)
    so high-frequency energy does not alias into the speech band.
    """
    if not pcm_bytes:
        return np.empty(0, dtype=np.int16)

    samples = np.frombuffer(pcm_bytes, dtype=np.int16)
    if samples.size == 0:
        return samples

    if channels > 1:
        usable = (samples.size // channels) * channels
        if usable == 0:
            return np.empty(0, dtype=np.int16)
        mono = samples[:usable].reshape(-1, channels).astype(np.float32).mean(axis=1)
    else:
        mono = samples.astype(np.float32)

    if src_rate <= 0 or src_rate == target_rate or mono.size < 2:
        return np.clip(mono, -32768.0, 32767.0).astype(np.int16)

    # Fast integer-ratio decimation with anti-aliasing averaging (e.g. 48000 -> 16000 is exact 3x)
    if src_rate > target_rate and (src_rate % target_rate == 0):
        factor = src_rate // target_rate
        usable_mono = (mono.size // factor) * factor
        if usable_mono >= factor:
            decimated = mono[:usable_mono].reshape(-1, factor).mean(axis=1)
            return np.clip(decimated, -32768.0, 32767.0).astype(np.int16)

    # General resampling with simple 3-tap low-pass smoothing when downsampling
    if src_rate > target_rate and mono.size >= 5:
        kernel = np.array([0.25, 0.5, 0.25], dtype=np.float32)
        mono = np.convolve(mono, kernel, mode="same")

    target_len = max(1, int(round(mono.size * (target_rate / float(src_rate)))))
    src_positions = np.linspace(0.0, mono.size - 1, num=target_len, dtype=np.float32)
    resampled = np.interp(src_positions, np.arange(mono.size, dtype=np.float32), mono)
    return np.clip(resampled, -32768.0, 32767.0).astype(np.int16)


def normalize_speech_pcm(samples: np.ndarray, target_peak: float = 22000.0, max_gain: float = 6.0) -> np.ndarray:
    """Gently peak-normalize quiet speech chunks in memory without amplifying pure noise."""
    if samples.size == 0:
        return samples
    peak = float(np.max(np.abs(samples.astype(np.float32))))
    if peak < 250.0 or peak >= target_peak:
        return samples
    gain = min(max_gain, target_peak / peak)
    boosted = samples.astype(np.float32) * gain
    return np.clip(boosted, -32768.0, 32767.0).astype(np.int16)


def compute_rms(samples: np.ndarray) -> float:
    """Compute normalized RMS energy in [0.0, 1.0] for int16 PCM samples."""
    if samples.size == 0:
        return 0.0
    norm = samples.astype(np.float32) / 32768.0
    return float(np.sqrt(np.mean(norm * norm)))


def pcm16_to_wav_bytes(
    samples: np.ndarray,
    sample_rate: int = TARGET_SAMPLE_RATE,
) -> bytes:
    """Encode a 1D int16 numpy array into a WAV byte buffer strictly in memory."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(TARGET_CHANNELS)
        wf.setsampwidth(TARGET_SAMPLE_WIDTH)
        wf.setframerate(sample_rate)
        wf.writeframes(np.ascontiguousarray(samples, dtype=np.int16).tobytes())
    return buf.getvalue()


class PhraseSegmenter:
    """Low-latency RMS VAD that slices natural phrases and ignores pure silence.

    - Retains a short pre-roll (~0.2s) so word onsets are never clipped.
    - Cuts immediately after `pause_duration` seconds (~0.4s) of silence.
    - Soft-cut: once speech passes 60% of `max_chunk_duration` (~1.6s), cuts on any
      natural micro-pause (~0.18s) so subtitles appear quickly without splitting words.
    - Hard-cut: forces a cut once continuous speech reaches `max_chunk_duration` (~2.6s).
    - Peak-normalizes quiet speech in memory before WAV encoding.
    """

    def __init__(
        self,
        sample_rate: int = TARGET_SAMPLE_RATE,
        silence_threshold: float = 0.010,
        pause_duration: float = 0.4,
        max_chunk_duration: float = 2.6,
        min_speech_duration: float = 0.30,
        pre_roll_duration: float = 0.20,
    ) -> None:
        self.sample_rate = sample_rate
        self.silence_threshold = silence_threshold
        self.pause_duration = pause_duration
        self.max_chunk_duration = max_chunk_duration
        self.min_speech_duration = min_speech_duration
        self.soft_cut_after = max(1.2, max_chunk_duration * 0.6)
        self.soft_pause_duration = min(pause_duration, 0.18)
        self.pre_roll_max_samples = int(pre_roll_duration * sample_rate)

        self._pre_roll: deque[np.ndarray] = deque()
        self._pre_roll_samples = 0
        self._speech_frames: list[np.ndarray] = []
        self._speech_total_samples = 0
        self._voiced_samples = 0
        self._silence_samples = 0
        self._in_speech = False

    def reset(self) -> None:
        self._pre_roll.clear()
        self._pre_roll_samples = 0
        self._speech_frames.clear()
        self._speech_total_samples = 0
        self._voiced_samples = 0
        self._silence_samples = 0
        self._in_speech = False

    @property
    def in_speech(self) -> bool:
        return self._in_speech

    def _append_pre_roll(self, chunk: np.ndarray) -> None:
        self._pre_roll.append(chunk)
        self._pre_roll_samples += chunk.size
        while self._pre_roll_samples > self.pre_roll_max_samples and len(self._pre_roll) > 1:
            removed = self._pre_roll.popleft()
            self._pre_roll_samples -= removed.size

    def _finalize_phrase(self) -> Optional[bytes]:
        if not self._speech_frames:
            self.reset()
            return None

        voiced_seconds = self._voiced_samples / float(self.sample_rate)
        if voiced_seconds < self.min_speech_duration:
            self.reset()
            return None

        combined = normalize_speech_pcm(np.concatenate(self._speech_frames))
        self.reset()
        return pcm16_to_wav_bytes(combined, self.sample_rate)

    def feed(self, samples_16k: np.ndarray) -> tuple[Optional[bytes], float]:
        """Feed a 16 kHz mono int16 chunk.

        Returns `(wav_bytes_or_none, rms_level)`.
        """
        if samples_16k.size == 0:
            return None, 0.0

        rms = compute_rms(samples_16k)
        is_voiced = rms >= self.silence_threshold

        if not self._in_speech:
            if is_voiced:
                self._in_speech = True
                if self._pre_roll:
                    self._speech_frames.extend(self._pre_roll)
                    self._speech_total_samples += self._pre_roll_samples
                    self._pre_roll.clear()
                    self._pre_roll_samples = 0
                self._speech_frames.append(samples_16k)
                self._speech_total_samples += samples_16k.size
                self._voiced_samples += samples_16k.size
                self._silence_samples = 0
            else:
                self._append_pre_roll(samples_16k)
            return None, rms

        # Currently inside an active speech phrase.
        self._speech_frames.append(samples_16k)
        self._speech_total_samples += samples_16k.size

        if is_voiced:
            self._voiced_samples += samples_16k.size
            self._silence_samples = 0
        else:
            self._silence_samples += samples_16k.size

        total_seconds = self._speech_total_samples / float(self.sample_rate)
        silence_seconds = self._silence_samples / float(self.sample_rate)

        soft_cut = (
            total_seconds >= self.soft_cut_after
            and silence_seconds >= self.soft_pause_duration
        )
        if (
            total_seconds >= self.max_chunk_duration
            or silence_seconds >= self.pause_duration
            or soft_cut
        ):
            return self._finalize_phrase(), rms

        return None, rms

    def flush(self) -> Optional[bytes]:
        """Flush any buffered speech phrase (e.g. on stream stop or WASAPI idle timeout)."""
        if not self._in_speech:
            self.reset()
            return None
        return self._finalize_phrase()


class AudioCaptureWorker(QThread):
    """Background QThread capturing Windows system audio via WASAPI loopback."""

    status_changed = pyqtSignal(str)
    error_occurred = pyqtSignal(str)
    audio_level = pyqtSignal(float)

    def __init__(
        self,
        audio_queue: queue.Queue[bytes],
        device_index: Optional[int] = None,
        silence_threshold: float = 0.012,
        pause_duration: float = 0.6,
        max_chunk_duration: float = 4.0,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.audio_queue = audio_queue
        self.device_index = device_index
        self.silence_threshold = silence_threshold
        self.pause_duration = pause_duration
        self.max_chunk_duration = max_chunk_duration
        self._stop_requested = False

    def stop(self) -> None:
        """Signal the capture loop to stop cleanly."""
        self._stop_requested = True

    def _enqueue_wav(self, wav_bytes: bytes) -> None:
        """Push WAV bytes onto the queue, dropping the oldest chunk if backlogged."""
        try:
            self.audio_queue.put_nowait(wav_bytes)
        except queue.Full:
            try:
                self.audio_queue.get_nowait()
            except queue.Empty:
                pass
            try:
                self.audio_queue.put_nowait(wav_bytes)
            except queue.Full:
                pass

    def _resolve_loopback_device(self, p: "pyaudio.PyAudio") -> dict:
        if self.device_index is not None:
            try:
                info = p.get_device_info_by_index(self.device_index)
                if info.get("isLoopbackDevice", False):
                    return info
                logger.warning(
                    "Configured device index %s is not a loopback device; falling back to default.",
                    self.device_index,
                )
            except Exception as exc:
                logger.warning("Configured device index %s unavailable: %s", self.device_index, exc)

        return p.get_default_wasapi_loopback()

    def run(self) -> None:
        self._stop_requested = False
        if pyaudio is None:
            self.error_occurred.emit(
                "pyaudiowpatch is not installed. Please install dependencies in .venv."
            )
            return

        p = None
        stream = None
        raw_queue: queue.Queue[bytes] = queue.Queue(maxsize=64)

        try:
            p = pyaudio.PyAudio()
            device_info = self._resolve_loopback_device(p)
            src_rate = int(device_info["defaultSampleRate"])
            channels = max(1, int(device_info["maxInputChannels"]))
            dev_index = int(device_info["index"])
            dev_name = str(device_info["name"])

            frames_per_buffer = max(256, int(src_rate * 0.06))  # ~60ms chunks for snappier VAD

            def _stream_callback(in_data, frame_count, time_info, status):
                if in_data and not self._stop_requested:
                    try:
                        raw_queue.put_nowait(in_data)
                    except queue.Full:
                        pass
                flag = pyaudio.paComplete if self._stop_requested else pyaudio.paContinue
                return (None, flag)

            stream = p.open(
                format=pyaudio.paInt16,
                channels=channels,
                rate=src_rate,
                frames_per_buffer=frames_per_buffer,
                input=True,
                input_device_index=dev_index,
                stream_callback=_stream_callback,
            )
            stream.start_stream()

            self.status_changed.emit(f"Listening: {dev_name}")

            segmenter = PhraseSegmenter(
                sample_rate=TARGET_SAMPLE_RATE,
                silence_threshold=self.silence_threshold,
                pause_duration=self.pause_duration,
                max_chunk_duration=self.max_chunk_duration,
            )

            last_packet_time = time.monotonic()

            while not self._stop_requested:
                try:
                    raw_bytes = raw_queue.get(timeout=0.1)
                    last_packet_time = time.monotonic()
                except queue.Empty:
                    self.audio_level.emit(0.0)
                    # WASAPI loopback pauses callbacks when Windows audio is completely silent.
                    # Flush any active phrase once the pause duration has elapsed.
                    if (
                        segmenter.in_speech
                        and (time.monotonic() - last_packet_time) >= self.pause_duration
                    ):
                        wav_bytes = segmenter.flush()
                        if wav_bytes:
                            self._enqueue_wav(wav_bytes)
                    continue

                samples_16k = downsample_to_16k_mono(raw_bytes, src_rate, channels)
                wav_bytes, rms = segmenter.feed(samples_16k)
                self.audio_level.emit(min(1.0, rms * 8.0))
                if wav_bytes:
                    self._enqueue_wav(wav_bytes)

            # Flush any trailing speech when stopped.
            trailing = segmenter.flush()
            if trailing:
                self._enqueue_wav(trailing)

        except Exception as exc:
            logger.exception("Audio capture error")
            self.error_occurred.emit(f"Audio capture failed: {exc}")
        finally:
            if stream is not None:
                try:
                    stream.stop_stream()
                    stream.close()
                except Exception:
                    pass
            if p is not None:
                try:
                    p.terminate()
                except Exception:
                    pass
            self.audio_level.emit(0.0)
            self.status_changed.emit("Stopped")
