"""Online Speech-to-Text manager via ElevenLabs Scribe and Groq Whisper APIs."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Dict, List, Optional

import requests

from smartcap.config import Settings
from smartcap.connectivity import ConnectivityChecker
from smartcap.http_utils import check_json_response
from smartcap.logger import log


class STTManager:
    """Transcribes Visual Questions audio online via ElevenLabs Scribe or Groq Whisper."""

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

    def resolved_primary_provider(self) -> str:
        """Select primary STT provider based on STT_PROVIDER and available keys."""
        pref = self.settings.stt_provider
        if pref in ("elevenlabs", "groq"):
            return pref
        if pref != "auto":
            log(f"Invalid STT_PROVIDER={pref}; selecting automatically.")

        if self.settings.elevenlabs_api_key:
            return "elevenlabs"
        if self.settings.groq_api_key:
            return "groq"
        return "elevenlabs"

    def _provider_order(self) -> List[str]:
        primary = self.resolved_primary_provider()
        candidates = [primary, "elevenlabs", "groq"]
        ordered: List[str] = []
        for item in candidates:
            if item in ordered:
                continue
            if item == "elevenlabs" and self.settings.elevenlabs_api_key:
                ordered.append(item)
            elif item == "groq" and self.settings.groq_api_key:
                ordered.append(item)
        return ordered or [primary]

    def _post_stt_multipart(
        self,
        provider_label: str,
        url: str,
        headers: Dict[str, str],
        data: Dict[str, str],
        audio_path: Path,
        failure_prefix: str,
    ) -> Optional[str]:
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
            log(f"{provider_label} STT finished in {time.time() - start:.2f}s (status={response.status_code})")
        except requests.Timeout as error:
            log(f"API TIMEOUT: {provider_label} STT: {error}")
            self.last_network_failed = not self.connectivity.check_after_failure(f"{failure_prefix}_timeout")
            return None
        except requests.RequestException as error:
            log(f"{provider_label} STT request failed: {error}")
            self.last_network_failed = not self.connectivity.check_after_failure(
                f"{failure_prefix}_request_failed"
            )
            return None

        self.last_network_failed = False
        result = check_json_response(response)
        if not result.ok:
            log(
                f"{provider_label} STT HTTP error ({result.error_kind}, status={result.status_code}): "
                f"{result.error_message}"
            )
            return None

        text = str((result.json_data or {}).get("text", "")).strip()
        if text:
            log(f"Question text ({provider_label}): {text}")
            return text
        return None

    def transcribe_elevenlabs(self, audio_path: Path) -> Optional[str]:
        """Transcribe WAV audio via ElevenLabs Speech-to-Text (Scribe) REST API."""
        if not self.settings.elevenlabs_api_key:
            log("ELEVENLABS_API_KEY missing. ElevenLabs STT unavailable.")
            return None

        data: Dict[str, str] = {"model_id": self.settings.elevenlabs_stt_model}
        if self.settings.elevenlabs_stt_language:
            data["language_code"] = self.settings.elevenlabs_stt_language

        return self._post_stt_multipart(
            provider_label="ElevenLabs",
            url="https://api.elevenlabs.io/v1/speech-to-text",
            headers={"xi-api-key": self.settings.elevenlabs_api_key},
            data=data,
            audio_path=audio_path,
            failure_prefix="elevenlabs_stt",
        )

    def transcribe_groq(self, audio_path: Path) -> Optional[str]:
        """Transcribe WAV audio via Groq Whisper API."""
        if not self.settings.groq_api_key:
            log("GROQ_API_KEY missing. Groq STT unavailable.")
            return None

        return self._post_stt_multipart(
            provider_label="Groq",
            url="https://api.groq.com/openai/v1/audio/transcriptions",
            headers={"Authorization": f"Bearer {self.settings.groq_api_key}"},
            data={
                "model": self.settings.stt_model,
                "response_format": "json",
                "temperature": "0",
                "language": "en",
            },
            audio_path=audio_path,
            failure_prefix="groq_stt",
        )

    def transcribe(self, audio_path: Path) -> Optional[str]:
        """Transcribe WAV audio with configured provider and automatic cross-provider fallback."""
        self.last_network_failed = False
        for provider in self._provider_order():
            if provider == "elevenlabs":
                text = self.transcribe_elevenlabs(audio_path)
            else:
                text = self.transcribe_groq(audio_path)

            if text:
                return text
            if self.last_network_failed:
                return None
        return None
