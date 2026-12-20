"""Online Speech-to-Text manager via Groq Whisper API."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Optional

import requests

from smartcap.config import Settings
from smartcap.connectivity import ConnectivityChecker
from smartcap.http_utils import check_json_response
from smartcap.logger import log


class STTManager:
    """Transcribes Visual Questions audio online via Groq Whisper."""

    def __init__(
        self,
        settings: Settings,
        http_session: requests.Session,
        connectivity: ConnectivityChecker,
    ) -> None:
        self.settings = settings
        self.http = http_session
        self.connectivity = connectivity
        self.last_network_failed = False

    def transcribe(self, audio_path: Path) -> Optional[str]:
        """Transcribe WAV audio via Groq Whisper API with strict 2xx HTTP checking."""
        self.last_network_failed = False
        if not self.settings.groq_api_key:
            log("GROQ_API_KEY missing. Groq STT unavailable.")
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
            self.last_network_failed = not self.connectivity.check_after_failure("groq_stt_timeout")
            return None
        except requests.RequestException as error:
            log(f"Groq STT request failed: {error}")
            self.last_network_failed = not self.connectivity.check_after_failure("groq_stt_request_failed")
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
            log(f"Question text: {text}")
            return text
        return None
