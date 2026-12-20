"""TTS, safe audio playback, static prompt pre-caching, and microphone recording."""

from __future__ import annotations

import hashlib
import subprocess
import threading
import time
import wave
from pathlib import Path
from queue import Empty, Queue
from typing import Iterable, List, Optional, Tuple

import numpy as np
import requests

from smartcap.config import Settings
from smartcap.connectivity import ConnectivityManager
from smartcap.http_utils import check_binary_response
from smartcap.logger import log, timestamp
from smartcap.prompts import MODES

try:
    import sounddevice as sd
except Exception:
    sd = None

try:
    from scipy.io.wavfile import write as scipy_write_wav
except Exception:
    scipy_write_wav = None

try:
    from gtts import gTTS
except Exception:
    gTTS = None


STATIC_UI_PROMPTS: Tuple[str, ...] = (
    "SmartCap activated.",
    "E vision stick activated.",
    "Tap to change mode. Hold to enter selected mode.",
    "Capturing image.",
    "Camera error.",
    "Tap again to capture. Hold to exit.",
    "Exited mode.",
    "Entering offline fallback until internet returns.",
    "Internet restored. Online mode ready.",
    "No internet. Returning to main mode.",
    "This mode needs internet. Choose another mode.",
    "Image captured. Press and hold the button to ask your question. Release when done.",
    "Tap to capture image. Hold to exit this mode.",
    "Live scenario started.",
    "Visual Questions mode started.",
    "Image cancelled.",
    "Microphone error.",
    "Question recording failed.",
    "I could not understand the question.",
    "Online service did not respond. Try again.",
    *(f"Current mode is {mode}" for mode in MODES),
    *(f"{mode}" for mode in MODES),
    *(f"{mode} started. Tap to capture. Hold to exit." for mode in MODES[:3]),
    *(f"{mode} offline fallback started. Tap to capture. Hold to exit." for mode in MODES[:3]),
)


def write_wav_file(path: Path, sample_rate: int, data: np.ndarray) -> None:
    """Write PCM16 audio frames to a WAV file using scipy or stdlib wave."""
    if scipy_write_wav is not None:
        scipy_write_wav(str(path), sample_rate, data)
        return

    arr = np.asarray(data, dtype=np.int16)
    channels = 1 if arr.ndim == 1 else arr.shape[1]
    with wave.open(str(path), "wb") as wav_file:
        wav_file.setnchannels(channels)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(arr.tobytes())


def safe_hash(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


class AudioManager:
    """Thread-safe TTS queue, cached/offline voice output, playback, and mic capture."""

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

        self.speech_queue: Queue = Queue()
        self.speech_lock = threading.Lock()

        self._record_lock = threading.Lock()
        self._audio_frames: List[np.ndarray] = []
        self._audio_stream = None
        self._recording_start: Optional[float] = None
        self._is_recording = False

    def groq_tts_cache_path(self, text: str) -> Path:
        raw = f"{self.settings.groq_tts_model}|{self.settings.groq_tts_voice}|{text}"
        return self.settings.resolve_path(self.settings.tts_cache_dir) / f"groq_{safe_hash(raw)}.wav"

    def gtts_cache_path(self, text: str) -> Path:
        raw = f"gtts|en|{text}"
        return self.settings.resolve_path(self.settings.tts_cache_dir) / f"gtts_{safe_hash(raw)}.mp3"

    @staticmethod
    def play_audio_file(path: Path) -> bool:
        """Play MP3 or WAV audio using safe argument lists (no shell=True)."""
        path = Path(path)
        if not path.exists():
            log(f"Audio file missing: {path}")
            return False

        suffix = path.suffix.lower()
        if suffix == ".mp3":
            commands = [
                ["mpg123", "-q", str(path)],
                ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", str(path)],
                ["pw-play", str(path)],
                ["paplay", str(path)],
            ]
        else:
            commands = [
                ["pw-play", str(path)],
                ["paplay", str(path)],
                ["aplay", "-q", str(path)],
                ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", str(path)],
            ]

        for command in commands:
            try:
                result = subprocess.run(
                    command,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                )
                if result.returncode == 0:
                    return True
            except FileNotFoundError:
                continue
            except Exception as error:
                log(f"Playback command failed {command[0]}: {error}")

        log("All audio playback methods failed for cached/generated file.")
        return False

    def play_click_sound_once(self) -> None:
        click_path = self.settings.resolve_path(self.settings.click_sound_path)
        if click_path.exists():
            self.play_audio_file(click_path)

    def generate_groq_tts(self, text: str, wav_path: Path) -> bool:
        """Generate WAV audio via Groq TTS API with strict 2xx HTTP validation."""
        if not self.settings.groq_api_key:
            log("GROQ_API_KEY missing. Groq TTS unavailable.")
            return False

        if not self.connectivity.is_online_ready():
            log("Groq TTS skipped: offline.")
            return False

        url = "https://api.groq.com/openai/v1/audio/speech"
        headers = {
            "Authorization": f"Bearer {self.settings.groq_api_key}",
            "Content-Type": "application/json",
        }
        body = {
            "model": self.settings.groq_tts_model,
            "input": text,
            "voice": self.settings.groq_tts_voice,
            "response_format": "wav",
        }

        try:
            start = time.time()
            response = self.http.post(
                url,
                headers=headers,
                json=body,
                timeout=(self.settings.online_connect_timeout, self.settings.tts_http_timeout),
            )
            log(f"Groq TTS finished in {time.time() - start:.2f}s (status={response.status_code})")
        except requests.Timeout as error:
            log(f"API TIMEOUT: Groq TTS: {error}")
            self.connectivity.handle_online_failure("groq_tts_timeout")
            return False
        except Exception as error:
            log(f"Groq TTS request failed: {error}")
            self.connectivity.handle_online_failure("groq_tts_request_failed")
            return False

        result = check_binary_response(
            response, expected_content_prefix=("audio/", "application/octet-stream")
        )
        if not result.ok:
            log(
                f"Groq TTS HTTP error ({result.error_kind}, status={result.status_code}): "
                f"{result.error_message}"
            )
            return False

        try:
            self.settings.ensure_dirs()
            wav_path.write_bytes(result.raw_bytes)
            return True
        except Exception as error:
            log(f"Could not save Groq TTS file: {error}")
            return False

    def generate_gtts(self, text: str, mp3_path: Path) -> bool:
        """Generate MP3 audio via gTTS when online."""
        if gTTS is None:
            log("gTTS package unavailable.")
            return False

        if not self.connectivity.is_online_ready():
            log("gTTS skipped: offline.")
            return False

        try:
            self.settings.ensure_dirs()
            gTTS(text=text, lang="en").save(str(mp3_path))
            return True
        except Exception as error:
            log(f"gTTS failed: {error}")
            return False

    def speak_espeak(self, text: str) -> bool:
        """Speak text locally using espeak-ng or espeak (consistent offline voice)."""
        commands = [
            ["espeak-ng", "-s", str(self.settings.espeak_speed), "-v", self.settings.espeak_voice, text],
            ["espeak", "-s", str(self.settings.espeak_speed), "-v", self.settings.espeak_voice, text],
        ]

        for command in commands:
            try:
                result = subprocess.run(
                    command,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                )
                if result.returncode == 0:
                    log(f"LOCAL TTS USED: {command[0]}")
                    return True
            except FileNotFoundError:
                continue
            except Exception as error:
                log(f"Local TTS failed {command[0]}: {error}")

        return False

    def _effective_tts_provider(self) -> str:
        provider = self.settings.tts_provider
        if provider == "auto":
            return "groq" if self.settings.groq_api_key else "gtts"
        return provider

    def precache_static_prompts(self, prompts: Optional[Iterable[str]] = None) -> int:
        """Pre-generate TTS cache files for common UI prompts while online."""
        if not self.connectivity.is_online_ready():
            log("Prompt pre-cache skipped: offline.")
            return 0

        self.settings.ensure_dirs()
        phrase_list = list(prompts or STATIC_UI_PROMPTS)
        cached_count = 0
        provider = self._effective_tts_provider()

        for phrase in phrase_list:
            phrase = str(phrase).strip()
            if not phrase:
                continue

            if provider == "groq":
                wav_path = self.groq_tts_cache_path(phrase)
                if wav_path.exists() or self.generate_groq_tts(phrase, wav_path):
                    cached_count += 1
                    continue

            if provider in ("groq", "gtts"):
                mp3_path = self.gtts_cache_path(phrase)
                if mp3_path.exists() or self.generate_gtts(phrase, mp3_path):
                    cached_count += 1

        log(f"Static UI prompt pre-cache ready: {cached_count}/{len(phrase_list)} phrases cached.")
        return cached_count

    def speak_blocking(self, text: str, pause_after: float = 0.1) -> None:
        """Speak text using configured online/cached/consistent-offline TTS chain."""
        text = str(text or "").strip()
        if not text:
            return

        print("\n" + "=" * 70)
        print("SPEAK:", text)
        print("=" * 70 + "\n", flush=True)

        played = False
        online = self.connectivity.is_online_ready()
        provider = self._effective_tts_provider()

        with self.speech_lock:
            self.settings.ensure_dirs()
            groq_path = self.groq_tts_cache_path(text)
            gtts_path = self.gtts_cache_path(text)

            if (not online) and self.settings.offline_tts_policy == "consistent_local":
                played = self.speak_espeak(text)
            elif provider == "espeak":
                played = self.speak_espeak(text)
            else:
                # 1) Cached provider audio first.
                if provider == "groq" and groq_path.exists():
                    log("TTS CACHE HIT: Groq WAV.")
                    played = self.play_audio_file(groq_path)
                elif provider == "gtts" and gtts_path.exists():
                    log("TTS CACHE HIT: gTTS MP3.")
                    played = self.play_audio_file(gtts_path)

                # 2) Try selected online provider if online.
                if not played and online and provider == "groq":
                    if self.generate_groq_tts(text, groq_path) and groq_path.exists():
                        played = self.play_audio_file(groq_path)
                elif not played and online and provider == "gtts":
                    if self.generate_gtts(text, gtts_path) and gtts_path.exists():
                        played = self.play_audio_file(gtts_path)

                # 3) Secondary gTTS cache or online generation fallback.
                if not played:
                    if gtts_path.exists():
                        log("TTS CACHE HIT: fallback gTTS MP3.")
                        played = self.play_audio_file(gtts_path)
                    elif online and self.generate_gtts(text, gtts_path) and gtts_path.exists():
                        played = self.play_audio_file(gtts_path)

                # 4) Offline local voice fallback.
                if not played:
                    played = self.speak_espeak(text)

            if not played:
                log("TTS playback unavailable locally. Printed/logged text only.")

        if pause_after > 0:
            time.sleep(pause_after)

    def speech_worker(self) -> None:
        """Background speech consumer loop."""
        while not self.stop_event.is_set():
            try:
                item = self.speech_queue.get(timeout=0.5)
            except Empty:
                continue

            try:
                if isinstance(item, tuple):
                    text, pause_after = item
                else:
                    text, pause_after = item, 0.1
                self.speak_blocking(text, pause_after=pause_after)
            except Exception as error:
                log(f"SPEECH WORKER ERROR: {error}")
            finally:
                self.speech_queue.task_done()

    def speak(self, text: str, pause_after: float = 0.1) -> None:
        """Enqueue text to be spoken asynchronously."""
        log(f"QUEUE SPEAK -> {text}")
        self.speech_queue.put((text, pause_after))

    def drain_speech_queue(self, reason: str) -> int:
        """Clear pending queued announcements."""
        drained = 0
        while True:
            try:
                self.speech_queue.get_nowait()
                self.speech_queue.task_done()
                drained += 1
            except Empty:
                break
        if drained:
            log(f"SPEECH QUEUE DRAINED: {drained} item(s). reason={reason}")
        return drained

    def _audio_callback(self, indata, frames, time_info, status) -> None:
        if status:
            log(f"Audio input status: {status}")
        self._audio_frames.append(indata.copy())

    def is_microphone_available(self) -> bool:
        """Return True if microphone recording is enabled and an input device is present."""
        mode = self.settings.microphone_enabled
        if mode in ("false", "0", "no", "off"):
            return False
        if sd is None:
            return False
        if mode in ("true", "1", "yes", "on"):
            return True
        try:
            devices = sd.query_devices()
            if isinstance(devices, dict):
                return int(devices.get("max_input_channels", 0)) > 0
            return any(int(dev.get("max_input_channels", 0)) > 0 for dev in devices)
        except Exception:
            return False

    def start_recording(self) -> bool:
        """Start recording microphone audio for Visual Questions."""
        with self._record_lock:
            if sd is None:
                log("sounddevice package unavailable. Microphone recording disabled.")
                return False

            self._audio_frames = []
            self._recording_start = time.time()
            try:
                self._audio_stream = sd.InputStream(
                    samplerate=self.settings.sample_rate,
                    channels=self.settings.channels,
                    dtype="int16",
                    callback=self._audio_callback,
                )
                self._audio_stream.start()
                self._is_recording = True
                log("Question recording started.")
                return True
            except Exception as error:
                self._audio_stream = None
                self._is_recording = False
                log(f"Recording start error: {error}")
                return False

    def stop_recording(self) -> Optional[Path]:
        """Stop microphone recording and save captured WAV file."""
        with self._record_lock:
            if not self._is_recording and self._audio_stream is None:
                return None

            try:
                if self._audio_stream is not None:
                    self._audio_stream.stop()
                    self._audio_stream.close()
            except Exception as error:
                log(f"Recording stop error: {error}")
            finally:
                self._audio_stream = None
                self._is_recording = False

            duration = time.time() - self._recording_start if self._recording_start else 0.0
            log(f"Question recording stopped after {duration:.2f}s")

            if not self._audio_frames:
                log("Question recording produced zero frames.")
                return None

            self.settings.ensure_dirs()
            audio = np.concatenate(self._audio_frames, axis=0)
            audio_path = (
                self.settings.resolve_path(self.settings.output_dir)
                / f"question_{timestamp()}_{int(time.time() * 1000) % 1000:03d}.wav"
            )
            write_wav_file(audio_path, self.settings.sample_rate, audio)
            log(f"Question audio saved: {audio_path}")
            return audio_path
