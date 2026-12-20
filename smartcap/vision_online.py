"""Multi-provider online vision client (AICredits, Gemini, OpenRouter) with clean HTTP handling."""

from __future__ import annotations

import base64
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests

from smartcap.config import Settings
from smartcap.connectivity import ConnectivityManager
from smartcap.http_utils import check_json_response
from smartcap.logger import log
from smartcap.prompts import build_short_vision_prompt, get_online_prompt


def _encode_image_b64(image_path: Path) -> str:
    return base64.b64encode(Path(image_path).read_bytes()).decode("utf-8")


def _extract_chat_completions_text(payload: Dict[str, Any]) -> Optional[str]:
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
    """Calls AICredits, Gemini, and OpenRouter vision endpoints with automatic cross-provider fallback."""

    def __init__(
        self,
        settings: Settings,
        http_session: requests.Session,
        connectivity: ConnectivityManager,
    ) -> None:
        self.settings = settings
        self.http = http_session
        self.connectivity = connectivity

    def _ask_openai_compatible_image(
        self,
        provider_label: str,
        endpoint_url: str,
        api_key: str,
        env_key_name: str,
        image_path: Path,
        prompt: str,
        model: str,
        max_tokens: int,
        failure_prefix: str,
    ) -> Optional[str]:
        if not api_key:
            log(f"{env_key_name} missing.")
            return None

        if not self.connectivity.is_online_ready():
            log(f"{provider_label} skipped: offline.")
            return None

        encoded = _encode_image_b64(image_path)
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        body = {
            "model": model,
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
                endpoint_url,
                headers=headers,
                json=body,
                timeout=self.settings.http_timeout,
            )
            log(
                f"{provider_label} ({model}) finished in {time.time() - start:.2f}s "
                f"(status={response.status_code})"
            )
        except requests.Timeout as error:
            log(f"API TIMEOUT: {provider_label} vision: {error}")
            self.connectivity.handle_online_failure(f"{failure_prefix}_timeout")
            return None
        except requests.RequestException as error:
            log(f"{provider_label} request failed: {error}")
            self.connectivity.handle_online_failure(f"{failure_prefix}_request_failed")
            return None

        result = check_json_response(response)
        if not result.ok:
            log(
                f"{provider_label} HTTP error ({result.error_kind}, status={result.status_code}): "
                f"{result.error_message}"
            )
            return None

        answer = _extract_chat_completions_text(result.json_data or {})
        if not answer:
            log(f"{provider_label} ({model}) returned empty vision content.")
        return answer

    def ask_aicredits_image(
        self,
        image_path: Path,
        prompt: str,
        model: Optional[str] = None,
        max_tokens: int = 180,
    ) -> Optional[str]:
        """Call AICredits OpenAI-compatible vision completions endpoint."""
        selected_model = model or self.settings.aicredits_model
        endpoint = f"{self.settings.aicredits_base_url}/chat/completions"
        return self._ask_openai_compatible_image(
            provider_label="AICredits",
            endpoint_url=endpoint,
            api_key=self.settings.aicredits_api_key,
            env_key_name="AICREDITS_API_KEY",
            image_path=image_path,
            prompt=prompt,
            model=selected_model,
            max_tokens=max_tokens,
            failure_prefix="aicredits",
        )

    def ask_openrouter_image(
        self,
        image_path: Path,
        prompt: str,
        model: Optional[str] = None,
        max_tokens: int = 250,
    ) -> Optional[str]:
        """Call OpenRouter vision completions endpoint."""
        selected_model = model or self.settings.openrouter_model
        return self._ask_openai_compatible_image(
            provider_label="OpenRouter",
            endpoint_url="https://openrouter.ai/api/v1/chat/completions",
            api_key=self.settings.openrouter_api_key,
            env_key_name="OPENROUTER_API_KEY",
            image_path=image_path,
            prompt=prompt,
            model=selected_model,
            max_tokens=max_tokens,
            failure_prefix="openrouter",
        )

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

    def resolved_primary_provider(self) -> str:
        """Determine the primary online vision provider based on config and available keys."""
        pref = self.settings.vision_provider
        if pref in ("aicredits", "gemini", "openrouter"):
            return pref
        if pref != "auto":
            log(f"Invalid VISION_PROVIDER={pref}; selecting automatically.")

        if self.settings.aicredits_api_key:
            return "aicredits"
        if self.settings.gemini_api_key:
            return "gemini"
        if self.settings.openrouter_api_key:
            return "openrouter"
        return "aicredits"

    def _provider_order(self) -> List[str]:
        primary = self.resolved_primary_provider()
        candidates = [primary, "aicredits", "gemini", "openrouter"]
        ordered: List[str] = []
        for item in candidates:
            if item in ordered:
                continue
            if item == "aicredits" and self.settings.aicredits_api_key:
                ordered.append(item)
            elif item == "gemini" and self.settings.gemini_api_key:
                ordered.append(item)
            elif item == "openrouter" and self.settings.openrouter_api_key:
                ordered.append(item)
        return ordered or [primary]

    def _ask_with_provider_fallback(
        self,
        image_path: Path,
        prompt: str,
        gemini_tokens: int,
        openrouter_model: str,
        openrouter_tokens: int,
        aicredits_tokens: int,
    ) -> Optional[str]:
        for provider in self._provider_order():
            if not self.connectivity.is_online_ready():
                return None

            if provider == "aicredits":
                answer = self.ask_aicredits_image(
                    image_path,
                    prompt,
                    model=self.settings.aicredits_model,
                    max_tokens=aicredits_tokens,
                )
                if answer:
                    return answer
                if not self.connectivity.is_online_ready():
                    return None
                backup = self.settings.aicredits_backup_model
                if backup and backup != self.settings.aicredits_model:
                    log(f"AICredits primary failed while online. Trying backup model {backup}.")
                    answer = self.ask_aicredits_image(
                        image_path,
                        prompt,
                        model=backup,
                        max_tokens=aicredits_tokens,
                    )
                    if answer:
                        return answer
                    if not self.connectivity.is_online_ready():
                        return None

            elif provider == "gemini":
                answer = self.ask_gemini_image(image_path, prompt, max_tokens=gemini_tokens)
                if answer:
                    return answer
                if not self.connectivity.is_online_ready():
                    return None

            elif provider == "openrouter":
                answer = self.ask_openrouter_image(
                    image_path, prompt, model=openrouter_model, max_tokens=openrouter_tokens
                )
                if answer:
                    return answer
                if not self.connectivity.is_online_ready():
                    return None

        return None

    def ask_for_mode(self, image_path: Path, mode: str) -> Optional[str]:
        """Run online vision for a standard or live mode with provider fallback."""
        prompt = get_online_prompt(mode)
        return self._ask_with_provider_fallback(
            image_path=image_path,
            prompt=prompt,
            gemini_tokens=150,
            openrouter_model=self.settings.openrouter_model,
            openrouter_tokens=180,
            aicredits_tokens=160,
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
            aicredits_tokens=80,
        )
