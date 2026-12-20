"""Speech-to-text manager with Groq Whisper online and optional Vosk / faster-whisper offline fallback."""

from __future__ import annotations

import json
import threading
import time
import wave
from pathlib import Path
from typing import Optional

import requests

from smartcap.config import Settings
from smartcap.connectivity import ConnectivityManager
from smartcap.http_utils import check_json_response
from smartcap.logger import log

try:
    import vosk
except Exception:
    vosk = None

try:
    from faster_whisper import WhisperModel
except Exception:
    WhisperModel = None


class STTManager:
    """Transcribes Visual Questions audio online via Groq and optionally offline via Vosk/faster-whisper."""

    def __init__(
        self,
        settings: Settings,
        http_session: requests.Session,
        connectivity: ConnectivityManager,
    ) -> None:
        self.settings = settings
        self.http = http_session
        self.connectivity = connectivity
        self._model_lock = threading.Lock()
        self._vosk_model = None
        self._whisper_model = None

    def _has_vosk(self) -> bool:
        if vosk is None or not self.settings.vosk_model_path:
            return False
        return Path(self.settings.vosk_model_path).is_dir()

    def _has_faster_whisper(self) -> bool:
        return WhisperModel is not None

    def active_offline_backend(self) -> Optional[str]:
        """Return the available offline STT backend name, or None if unavailable/disabled."""
        pref = self.settings.offline_stt_provider
        if pref == "none":
            return None
        if pref == "vosk":
            return "vosk" if self._has_vosk() else None
        if pref == "faster-whisper":
            return "faster-whisper" if self._has_faster_whisper() else None
        if self._has_vosk():
            return "vosk"
        if self._has_faster_whisper():
            return "faster-whisper"
        return None

    def is_offline_stt_available(self) -> bool:
        """Return True if an offline STT backend is configured and ready."""
        return self.active_offline_backend() is not None

    def transcribe_online_groq(self, audio_path: Path) -> Optional[str]:
        """Transcribe WAV audio via Groq Whisper API with strict 2xx HTTP checking."""
        if not self.settings.groq_api_key:
            log("GROQ_API_KEY missing. Groq STT unavailable.")
            return None

        if not self.connectivity.is_online_ready():
            log("Groq STT skipped: offline.")
            return None

        url = "https://api.groq.com/openai/v1/audio/transcriptions"
        headers = {"Authorization": f"Bearer {self.settings.groq_api_key}"}
        data = {
            "model": self.settings.stt_model,
            "response_format": "json",
            "temperature": "0",
            "language": "en",
        }

        try:
            start = time.time()
            with open(audio_path, "rb") as audio_file:
                files = {"file": ("question.wav", audio_file, "audio/wav")}
                response = self.http.post(
                    url,
                    headers=headers,
                    data=data,
                    files=files,
                    timeout=(self.settings.online_connect_timeout, self.settings.stt_http_timeout),
                )
            log(f"Groq STT finished in {time.time() - start:.2f}s (status={response.status_code})")
        except requests.Timeout as error:
            log(f"API TIMEOUT: Groq STT: {error}")
            self.connectivity.handle_online_failure("groq_stt_timeout")
            return None
        except requests.RequestException as error:
            log(f"Groq STT request failed: {error}")
            self.connectivity.handle_online_failure("groq_stt_request_failed")
            return None

        result = check_json_response(response)
        if not result.ok:
            log(
                f"Groq STT HTTP error ({result.error_kind}, status={result.status_code}): "
                f"{result.error_message}"
            )
            return None

        text = str((result.json_data or {}).get("text", "")).strip()
        if text:
            log(f"Question text (online): {text}")
            return text
        return None

    def _transcribe_vosk(self, audio_path: Path) -> Optional[str]:
        if not self._has_vosk():
            return None

        with self._model_lock:
            if self._vosk_model is None:
                log(f"Loading offline Vosk STT model from {self.settings.vosk_model_path}...")
                self._vosk_model = vosk.Model(self.settings.vosk_model_path)

        try:
            with wave.open(str(audio_path), "rb") as wf:
                recognizer = vosk.KaldiRecognizer(self._vosk_model, wf.getframerate())
                while True:
                    chunk = wf.readframes(4000)
                    if not chunk:
                        break
                    recognizer.AcceptWaveform(chunk)
                final_payload = json.loads(recognizer.FinalResult() or "{}")
                text = str(final_payload.get("text", "")).strip()
                if text:
                    log(f"FALLBACK USED: offline Vosk STT -> {text}")
                    return text
        except Exception as error:
            log(f"Offline Vosk STT failed: {error}")

        return None

    def _transcribe_faster_whisper(self, audio_path: Path) -> Optional[str]:
        if not self._has_faster_whisper():
            return None

        try:
            with self._model_lock:
                if self._whisper_model is None:
                    local_only = not self.connectivity.is_online_ready()
                    log(
                        f"Loading offline faster-whisper ({self.settings.faster_whisper_model}, "
                        f"local_files_only={local_only})..."
                    )
                    self._whisper_model = WhisperModel(
                        self.settings.faster_whisper_model,
                        device="cpu",
                        compute_type=self.settings.faster_whisper_compute_type,
                        local_files_only=local_only,
                    )

            segments, _ = self._whisper_model.transcribe(
                str(audio_path),
                language="en",
                beam_size=1,
            )
            text = " ".join(seg.text.strip() for seg in segments if getattr(seg, "text", "").strip()).strip()
            if text:
                log(f"FALLBACK USED: offline faster-whisper STT -> {text}")
                return text
        except Exception as error:
            log(f"Offline faster-whisper STT failed: {error}")

        return None

    def transcribe_offline(self, audio_path: Path) -> Optional[str]:
        """Transcribe WAV audio locally using Vosk or faster-whisper."""
        backend = self.active_offline_backend()
        if backend == "vosk":
            return self._transcribe_vosk(audio_path)
        if backend == "faster-whisper":
            return self._transcribe_faster_whisper(audio_path)
        return None

    def transcribe(self, audio_path: Path) -> Optional[str]:
        """Transcribe question audio using online Groq first, then local offline STT fallback."""
        if self.connectivity.is_online_ready():
            text = self.transcribe_online_groq(audio_path)
            if text:
                return text

        return self.transcribe_offline(audio_path)
