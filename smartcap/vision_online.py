"""Multi-provider online vision client (Gemini <-> OpenRouter) with clean HTTP handling."""

from __future__ import annotations

import base64
import time
from pathlib import Path
from typing import Any, Dict, Optional

import requests

from smartcap.config import Settings
from smartcap.connectivity import ConnectivityManager
from smartcap.http_utils import check_json_response
from smartcap.logger import log
from smartcap.prompts import build_short_vision_prompt, get_online_prompt


def _encode_image_b64(image_path: Path) -> str:
    return base64.b64encode(Path(image_path).read_bytes()).decode("utf-8")


def _extract_openrouter_text(payload: Dict[str, Any]) -> Optional[str]:
    choices = payload.get("choices") or []
    if not choices:
        return None
    message = choices[0].get("message") or {}
    content = message.get("content")
    if isinstance(content, str):
        return content.strip() or None
    if isinstance(content, list):
        parts = [str(item.get("text", "")).strip() for item in content if isinstance(item, dict)]
        joined = " ".join(p for p in parts if p).strip()
        return joined or None
    return None


def _extract_gemini_text(payload: Dict[str, Any]) -> Optional[str]:
    candidates = payload.get("candidates") or []
    if not candidates:
        return None
    content = candidates[0].get("content") or {}
    parts = content.get("parts") or []
    text_parts = [str(part.get("text", "")).strip() for part in parts if isinstance(part, dict) and "text" in part]
    answer = " ".join(p for p in text_parts if p).strip()
    return answer or None


class OnlineVisionClient:
    """Calls Gemini and OpenRouter vision endpoints with automatic cross-provider fallback."""

    def __init__(
        self,
        settings: Settings,
        http_session: requests.Session,
        connectivity: ConnectivityManager,
    ) -> None:
        self.settings = settings
        self.http = http_session
        self.connectivity = connectivity

    def ask_openrouter_image(
        self,
        image_path: Path,
        prompt: str,
        model: Optional[str] = None,
        max_tokens: int = 250,
    ) -> Optional[str]:
        if not self.settings.openrouter_api_key:
            log("OPENROUTER_API_KEY missing.")
            return None

        if not self.connectivity.is_online_ready():
            log("OpenRouter skipped: offline.")
            return None

        selected_model = model or self.settings.openrouter_model
        encoded = _encode_image_b64(image_path)

        headers = {
            "Authorization": f"Bearer {self.settings.openrouter_api_key}",
            "Content-Type": "application/json",
        }
        body = {
            "model": selected_model,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/jpeg;base64,{encoded}"},
                        },
                    ],
                }
            ],
            "max_tokens": max_tokens,
            "temperature": 0.1,
        }

        try:
            start = time.time()
            response = self.http.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers=headers,
                json=body,
                timeout=self.settings.http_timeout,
            )
            log(f"OpenRouter vision finished in {time.time() - start:.2f}s (status={response.status_code})")
        except requests.Timeout as error:
            log(f"API TIMEOUT: OpenRouter vision: {error}")
            self.connectivity.handle_online_failure("openrouter_timeout")
            return None
        except requests.RequestException as error:
            log(f"OpenRouter request failed: {error}")
            self.connectivity.handle_online_failure("openrouter_request_failed")
            return None

        result = check_json_response(response)
        if not result.ok:
            log(
                f"OpenRouter HTTP error ({result.error_kind}, status={result.status_code}): "
                f"{result.error_message}"
            )
            return None

        answer = _extract_openrouter_text(result.json_data or {})
        if not answer:
            log("OpenRouter returned empty vision content.")
        return answer

    def ask_gemini_image(
        self,
        image_path: Path,
        prompt: str,
        max_tokens: int = 150,
    ) -> Optional[str]:
        if not self.settings.gemini_api_key:
            log("GEMINI_API_KEY missing.")
            return None

        if not self.connectivity.is_online_ready():
            log("Gemini skipped: offline.")
            return None

        encoded = _encode_image_b64(image_path)
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.settings.gemini_model}:generateContent"
        )
        headers = {
            "x-goog-api-key": self.settings.gemini_api_key,
            "Content-Type": "application/json",
        }

        generation_config: Dict[str, Any] = {
            "temperature": 0.1,
            "topP": 0.8,
            "topK": 16,
            "maxOutputTokens": max_tokens,
        }
        if self.settings.gemini_model.startswith("gemini-2.5"):
            generation_config["thinkingConfig"] = {"thinkingBudget": 0}
        elif self.settings.gemini_model.startswith("gemini-3"):
            generation_config["thinkingConfig"] = {"thinkingLevel": "minimal"}

        body = {
            "contents": [
                {
                    "parts": [
                        {"inline_data": {"mime_type": "image/jpeg", "data": encoded}},
                        {"text": prompt},
                    ]
                }
            ],
            "generationConfig": generation_config,
        }

        try:
            start = time.time()
            response = self.http.post(
                url,
                headers=headers,
                json=body,
                timeout=self.settings.http_timeout,
            )
            log(f"Gemini vision finished in {time.time() - start:.2f}s (status={response.status_code})")
        except requests.Timeout as error:
            log(f"API TIMEOUT: Gemini vision: {error}")
            self.connectivity.handle_online_failure("gemini_timeout")
            return None
        except requests.RequestException as error:
            log(f"Gemini request failed: {error}")
            self.connectivity.handle_online_failure("gemini_request_failed")
            return None

        result = check_json_response(response)
        if not result.ok:
            log(
                f"Gemini HTTP error ({result.error_kind}, status={result.status_code}): "
                f"{result.error_message}"
            )
            return None

        answer = _extract_gemini_text(result.json_data or {})
        if not answer:
            log("Gemini returned empty vision content.")
        return answer

    def _ask_with_provider_fallback(
        self,
        image_path: Path,
        prompt: str,
        gemini_tokens: int,
        openrouter_model: str,
        openrouter_tokens: int,
    ) -> Optional[str]:
        provider = self.settings.vision_provider
        if provider not in ("gemini", "openrouter"):
            log(f"Invalid VISION_PROVIDER={provider}; defaulting to gemini first.")
            provider = "gemini"

        if provider == "gemini":
            answer = self.ask_gemini_image(image_path, prompt, max_tokens=gemini_tokens)
            if answer:
                return answer
            if not self.connectivity.is_online_ready():
                return None
            log("Gemini failed while online. Trying OpenRouter fallback.")
            return self.ask_openrouter_image(
                image_path, prompt, model=openrouter_model, max_tokens=openrouter_tokens
            )

        answer = self.ask_openrouter_image(
            image_path, prompt, model=openrouter_model, max_tokens=openrouter_tokens
        )
        if answer:
            return answer
        if not self.connectivity.is_online_ready():
            return None
        log("OpenRouter failed while online. Trying Gemini fallback.")
        return self.ask_gemini_image(image_path, prompt, max_tokens=gemini_tokens)

    def ask_for_mode(self, image_path: Path, mode: str) -> Optional[str]:
        """Run online vision for a standard or live mode with provider fallback."""
        prompt = get_online_prompt(mode)
        return self._ask_with_provider_fallback(
            image_path=image_path,
            prompt=prompt,
            gemini_tokens=150,
            openrouter_model=self.settings.openrouter_model,
            openrouter_tokens=180,
        )

    def ask_visual_question(self, image_path: Path, question: str) -> Optional[str]:
        """Run online vision for a spoken visual question."""
        prompt = build_short_vision_prompt(question)
        return self._ask_with_provider_fallback(
            image_path=image_path,
            prompt=prompt,
            gemini_tokens=60,
            openrouter_model=self.settings.openrouter_backup_model,
            openrouter_tokens=60,
        )
