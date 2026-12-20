"""Offline local VLM via warm llama-server with safe cold llama-mtmd-cli fallback."""

from __future__ import annotations

import base64
import os
import re
import shlex
import subprocess
import threading
import time
from pathlib import Path
from typing import List, Optional

import requests

from smartcap.config import Settings
from smartcap.connectivity import ConnectivityManager
from smartcap.http_utils import check_json_response
from smartcap.logger import log
from smartcap.prompts import build_short_vision_prompt, get_offline_prompt


def _split_cmd(cmd: str) -> List[str]:
    """Split a command string safely on both POSIX (Pi/Linux) and Windows paths."""
    is_posix = os.name != "nt"
    tokens = shlex.split(cmd, posix=is_posix)
    if not is_posix:
        cleaned: List[str] = []
        for tok in tokens:
            if len(tok) >= 2 and tok[0] == tok[-1] and tok[0] in ('"', "'"):
                cleaned.append(tok[1:-1])
            else:
                cleaned.append(tok)
        return cleaned
    return tokens


def offline_token_limit(mode: str) -> int:
    """Keep generated token budget tight for Raspberry Pi latency."""
    if mode == "Object Detector":
        return 18
    if mode == "Scene Describer":
        return 24
    if mode == "Visual Questions":
        return 24
    if mode == "Live Scenario Teller":
        return 30
    return 60


def clean_vlm_output(raw_text: str, prompt: Optional[str] = None) -> str:
    """Extract a clean, speakable answer from llama.cpp server or mtmd-cli output."""
    text = str(raw_text or "").replace("\r", "\n").strip()
    if not text:
        return ""

    # Strip ANSI escape codes and llama.cpp engine diagnostic lines.
    text = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", text)
    noisy_prefixes = (
        "main:",
        "llama_",
        "ggml_",
        "clip_",
        "encode_",
        "load_",
        "sampling:",
        "system_info:",
        "build:",
        "print_timings:",
        "llama_print_timings",
        "mtmd_",
        "common_",
        "slot ",
    )

    lines = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        low = line.lower()
        if low.startswith(noisy_prefixes):
            continue
        if "tokens per second" in low or "prompt eval" in low or "eval time" in low:
            continue
        lines.append(line)

    text = "\n".join(lines).strip()
    if not text:
        return ""

    markers = ("assistant:", "assistant\n", "<|im_start|>assistant", "### assistant")
    lower_text = text.lower()
    for marker in markers:
        idx = lower_text.rfind(marker)
        if idx != -1:
            text = text[idx + len(marker) :].strip()
            break

    if prompt:
        text = text.replace(prompt, "").strip()

    text = re.sub(r"<\|[^>]+\|>", " ", text)
    text = re.sub(r"\s+", " ", text).strip(" -:\n\t")
    return text[:500]


def enforce_offline_answer_limit(text: str, mode: str) -> str:
    """Trim filler phrases and enforce concise speech limits for local VLM responses."""
    text = str(text or "").strip()
    if not text:
        return ""

    text = re.sub(r"\s+", " ", text).strip()

    replacements = (
        (r"^the image shows\s+", ""),
        (r"^this image shows\s+", ""),
        (r"^the scene shows\s+", ""),
        (r"^in this image,?\s*", ""),
        (r"^in the image,?\s*", ""),
        (r"^i can see\s+", ""),
        (r"\bwe can see\b", ""),
        (r"\bthere is\b", ""),
        (r"\bthere are\b", ""),
    )
    for pattern, repl in replacements:
        text = re.sub(pattern, repl, text, flags=re.IGNORECASE).strip()

    text = re.sub(r"\s+", " ", text).strip(" ,;:-")

    endings = [pos for pos in (text.find("."), text.find("!"), text.find("?")) if pos != -1]
    if endings:
        first_end = min(endings)
        if first_end >= 8:
            text = text[: first_end + 1].strip()

    if mode in ("Object Detector", "Visual Questions"):
        max_words = 12
    elif mode == "Live Scenario Teller":
        max_words = 18
    else:
        max_words = 15

    words = text.split()
    if len(words) > max_words:
        text = " ".join(words[:max_words]).rstrip(" ,;:-")
        if not text.endswith((".", "!", "?")):
            text += "."

    if text:
        text = text[0].upper() + text[1:]

    return text.strip()


class OfflineVLMManager:
    """Manages warm llama-server lifecycle and safe cold llama-mtmd-cli execution."""

    def __init__(
        self,
        settings: Settings,
        http_session: requests.Session,
        connectivity: ConnectivityManager,
        stop_event: threading.Event,
    ) -> None:
        self.settings = settings
        self.http = http_session
        self.connectivity = connectivity
        self.stop_event = stop_event

        self._logged_missing = False
        self._server_process: Optional[subprocess.Popen] = None
        self._server_model_id = ""
        self._server_ready = threading.Event()
        self._server_lock = threading.RLock()
        self._server_starting = False
        self._server_start_deadline = 0.0
        self._server_last_log = ""

    def server_base_url(self) -> str:
        return f"http://{self.settings.offline_vlm_server_host}:{self.settings.offline_vlm_server_port}"

    def build_server_argv(self) -> List[str]:
        """Build argument list for warm llama-server without shell=True."""
        if self.settings.offline_vlm_server_cmd:
            try:
                return _split_cmd(self.settings.offline_vlm_server_cmd)
            except Exception as error:
                log(f"Could not parse OFFLINE_VLM_SERVER_CMD: {error}")
                return []

        if not self.settings.offline_vlm_cmd:
            return []

        try:
            words = _split_cmd(self.settings.offline_vlm_cmd)
        except Exception as error:
            log(f"Could not parse OFFLINE_VLM_CMD for server auto-derive: {error}")
            return []

        if not words:
            return []

        cli_path = Path(words[0])
        server_name = "llama-server.exe" if cli_path.suffix.lower() == ".exe" else "llama-server"
        server_path = cli_path.with_name(server_name)
        if cli_path.stem != "llama-mtmd-cli" or not server_path.exists():
            return []

        argv = [str(server_path)]
        skip_value_flags = {"--image", "-p", "-n"}
        skip_single_flags = {"--offline", "--log-disable"}

        i = 1
        while i < len(words):
            token = words[i]
            if token in skip_single_flags:
                i += 1
                continue
            if token in skip_value_flags:
                i += 2
                continue
            if token.startswith("--image=") or token.startswith("-p=") or token.startswith("-n="):
                i += 1
                continue
            argv.append(token)
            i += 1

        if "--host" not in argv:
            argv.extend(["--host", self.settings.offline_vlm_server_host])
        if "--port" not in argv:
            argv.extend(["--port", str(self.settings.offline_vlm_server_port)])
        return argv

    def build_cold_cli_argv(self, image_path: Path, prompt: str, mode: str) -> List[str]:
        """
        Safely build an argument list from OFFLINE_VLM_CMD without shell=True.
        Placeholders {image}, {prompt}, {mode} are substituted directly inside tokens.
        """
        if not self.settings.offline_vlm_cmd:
            return []

        try:
            tokens = _split_cmd(self.settings.offline_vlm_cmd)
        except Exception as error:
            log(f"Could not parse OFFLINE_VLM_CMD: {error}")
            return []

        argv: List[str] = []
        for token in tokens:
            replaced = (
                token.replace("{image}", str(image_path))
                .replace("{prompt}", prompt)
                .replace("{mode}", mode)
            )
            argv.append(replaced)
        return argv

    def _log_reader(self, proc: subprocess.Popen) -> None:
        try:
            if proc.stdout is None:
                return
            for line in proc.stdout:
                if self.stop_event.is_set():
                    break
                line = line.strip()
                if not line:
                    continue
                self._server_last_log = line[:500]
                low = line.lower()
                if any(key in low for key in ("listen", "loading", "loaded", "slot", "server", "model")):
                    log(f"VLM SERVER: {line[:300]}")
        except Exception as error:
            log(f"VLM SERVER LOG READER ERROR: {error}")

    def _query_server_model_id(self, timeout: float = 3.0) -> Optional[str]:
        try:
            response = self.http.get(f"{self.server_base_url()}/v1/models", timeout=(1.5, timeout))
            result = check_json_response(response)
            if not result.ok:
                return None
            items = (result.json_data or {}).get("data") or []
            if not items:
                return None
            model_id = items[0].get("id") or "local-vlm"
            self._server_model_id = model_id
            return model_id
        except Exception:
            return None

    def _wait_for_server_ready(self, timeout: float) -> bool:
        deadline = time.time() + max(timeout, 1.0)
        while time.time() < deadline and not self.stop_event.is_set():
            with self._server_lock:
                proc = self._server_process

            if proc is None or proc.poll() is not None:
                return False

            if self._query_server_model_id(timeout=2.0):
                self._server_ready.set()
                log(f"Offline VLM warm server ready. model={self._server_model_id}")
                return True

            try:
                response = self.http.get(f"{self.server_base_url()}/health", timeout=(1.0, 2.0))
                if 200 <= response.status_code < 300:
                    self._server_ready.set()
                    log("Offline VLM warm server health check OK.")
                    return True
            except Exception:
                pass

            self.stop_event.wait(0.5)

        return False

    def start_server(self) -> bool:
        """Start warm llama-server if configured, or wait for an in-progress startup."""
        with self._server_lock:
            if self._server_process is not None and self._server_process.poll() is None:
                if self._server_ready.is_set():
                    return True
                remaining = max(5.0, self._server_start_deadline - time.time())
                starting_already = True
            elif self._server_starting:
                remaining = max(5.0, self._server_start_deadline - time.time())
                starting_already = True
            else:
                starting_already = False
                remaining = self.settings.offline_vlm_server_start_timeout

        if starting_already:
            return self._wait_for_server_ready(timeout=remaining)

        with self._server_lock:
            argv = self.build_server_argv()
            if not argv:
                return False

            self._server_starting = True
            self._server_start_deadline = time.time() + self.settings.offline_vlm_server_start_timeout
            self._server_ready.clear()
            log("Starting offline VLM warm server.")
            log("Offline VLM server command: " + " ".join(argv))

            try:
                self._server_process = subprocess.Popen(
                    argv,
                    shell=False,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    bufsize=1,
                )
                threading.Thread(
                    target=self._log_reader,
                    args=(self._server_process,),
                    daemon=True,
                ).start()
            except Exception as error:
                self._server_process = None
                self._server_starting = False
                log(f"Could not start offline VLM warm server: {error}")
                return False

        ready = self._wait_for_server_ready(timeout=self.settings.offline_vlm_server_start_timeout)
        with self._server_lock:
            self._server_starting = False

        if ready:
            return True

        log("Offline VLM warm server did not become ready. Falling back to cold-start CLI mode.")
        if self._server_last_log:
            log(f"Offline VLM warm server last log: {self._server_last_log}")
        self.stop_server(reason="start_failed")
        return False

    def start_server_async(self) -> None:
        """Start warm llama-server in the background when offline."""
        if self.connectivity.is_online_ready():
            return
        if not self.settings.offline_vlm_cmd and not self.settings.offline_vlm_server_cmd:
            return

        def _runner() -> None:
            try:
                self.start_server()
            except Exception as error:
                log(f"Offline VLM warm server async start failed: {error}")

        threading.Thread(target=_runner, daemon=True).start()

    def stop_server(self, reason: str = "") -> None:
        """Terminate warm llama-server and free RAM when returning online or exiting."""
        with self._server_lock:
            proc = self._server_process
            self._server_process = None
            self._server_model_id = ""
            self._server_starting = False
            self._server_start_deadline = 0.0
            self._server_ready.clear()

        if proc is None:
            return

        try:
            if proc.poll() is None:
                log(f"Stopping offline VLM warm server. reason={reason}")
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=3)
        except Exception as error:
            log(f"Error stopping offline VLM warm server: {error}")

    def _ask_server(self, image_path: Path, prompt: str, mode: str) -> Optional[str]:
        if not self._server_ready.is_set():
            return None

        model_id = self._server_model_id or self._query_server_model_id(timeout=2.0) or "local-vlm"
        encoded = base64.b64encode(Path(image_path).read_bytes()).decode("utf-8")

        body = {
            "model": model_id,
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
            "max_tokens": offline_token_limit(mode),
            "temperature": 0.1,
        }

        try:
            start = time.time()
            response = self.http.post(
                f"{self.server_base_url()}/v1/chat/completions",
                json=body,
                timeout=(3.0, self.settings.offline_vlm_server_http_timeout),
            )
            log(
                f"Offline VLM warm server finished in {time.time() - start:.2f}s, "
                f"status={response.status_code}"
            )
        except requests.Timeout:
            log("Offline VLM warm server timed out.")
            return None
        except requests.RequestException as error:
            log(f"Offline VLM warm server request failed: {error}")
            return None

        result = check_json_response(response)
        if not result.ok:
            log(
                f"Offline VLM warm server HTTP error ({result.error_kind}, "
                f"status={result.status_code}): {result.error_message}"
            )
            return None

        payload = result.json_data or {}
        answer = ""
        choices = payload.get("choices") or []
        if choices:
            message = choices[0].get("message") or {}
            content = message.get("content")
            if isinstance(content, str):
                answer = content.strip()
            elif isinstance(content, list):
                parts = [
                    str(item.get("text", "")).strip()
                    for item in content
                    if isinstance(item, dict)
                ]
                answer = " ".join(p for p in parts if p).strip()

        answer = enforce_offline_answer_limit(clean_vlm_output(answer, prompt=prompt), mode)
        if answer:
            log("FALLBACK USED: offline VLM warm server.")
            return answer

        log("Offline VLM warm server returned no clean generated text.")
        return None

    def _run_cold_cli(self, image_path: Path, prompt: str, mode: str) -> Optional[str]:
        argv = self.build_cold_cli_argv(image_path=image_path, prompt=prompt, mode=mode)
        if not argv:
            return None

        try:
            start = time.time()
            result = subprocess.run(
                argv,
                shell=False,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=self.settings.offline_vlm_timeout,
                check=False,
            )
            log(f"Offline VLM cold command finished in {time.time() - start:.2f}s, rc={result.returncode}")

            stdout_raw = result.stdout or ""
            stderr_raw = result.stderr or ""
            if stdout_raw.strip():
                log(f"Offline VLM stdout preview: {stdout_raw.strip()[:300]}")
            if stderr_raw.strip():
                log(f"Offline VLM stderr preview: {stderr_raw.strip()[:300]}")

            answer = clean_vlm_output(stdout_raw, prompt=prompt)
            if not answer:
                answer = clean_vlm_output(stderr_raw, prompt=prompt)

            answer = enforce_offline_answer_limit(answer, mode)
            if result.returncode == 0 and answer:
                log("FALLBACK USED: offline VLM cold command.")
                return answer

            log("Offline VLM returned no clean generated text.")
        except subprocess.TimeoutExpired:
            log("Offline VLM cold command timeout.")
        except FileNotFoundError:
            log(f"Offline VLM executable not found: {argv[0]}")
        except Exception as error:
            log(f"Offline VLM cold command failed: {error}")

        return None

    def _run_prompt(self, image_path: Path, prompt: str, mode: str) -> Optional[str]:
        if not self.settings.offline_vlm_cmd and not self.settings.offline_vlm_server_cmd:
            if not self._logged_missing:
                log("Offline VLM unavailable: OFFLINE_VLM_CMD is not configured.")
                self._logged_missing = True
            return None

        if self.start_server():
            answer = self._ask_server(image_path=image_path, prompt=prompt, mode=mode)
            if answer:
                return answer
            log("Offline VLM warm server gave no answer. Falling back to one-shot CLI run.")

        return self._run_cold_cli(image_path=image_path, prompt=prompt, mode=mode)

    def ask_for_mode(self, image_path: Path, mode: str) -> Optional[str]:
        """Run local VLM inference for Scene Describer, Object Detector, or Live Scenario."""
        return self._run_prompt(image_path=image_path, prompt=get_offline_prompt(mode), mode=mode)

    def ask_visual_question(self, image_path: Path, question: str) -> Optional[str]:
        """Run local VLM inference for Visual Questions."""
        prompt = build_short_vision_prompt(question)
        return self._run_prompt(image_path=image_path, prompt=prompt, mode="Visual Questions")
