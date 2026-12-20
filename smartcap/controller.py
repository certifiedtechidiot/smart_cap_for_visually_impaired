"""SmartCap core state machine and online vision/audio task controller."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from queue import Empty, Queue
from typing import List, Optional

import requests

from smartcap.audio import AudioManager
from smartcap.camera import CameraManager
from smartcap.config import Settings
from smartcap.connectivity import ConnectivityChecker
from smartcap.gpio_input import ButtonDriver, create_button_driver
from smartcap.logger import log
from smartcap.prompts import MODES, format_live_scenario_speech
from smartcap.stt import STTManager
from smartcap.vision_online import OnlineVisionClient
from smartcap.web_audio import WebAudioServer


class SmartCapController:
    """Coordinates button inputs, camera capture, online vision/STT, and audio speech."""

    def __init__(
        self,
        settings: Settings,
        http_session: Optional[requests.Session] = None,
    ) -> None:
        self.settings = settings
        self.http = http_session or requests.Session()
        self.stop_event = threading.Event()
        self.state_lock = threading.RLock()

        self.device_state = "STANDBY" if settings.wait_for_wake_button else "MODE_SELECT"
        self.current_mode_index = 0
        self.live_flag = False

        self.press_start = 0.0
        self.hold_triggered = False
        self.button_is_down = False
        self._waking_from_standby = False

        self.current_image_path: Optional[Path] = None
        self.current_audio_path: Optional[Path] = None

        self.user_session_token = 0
        self.task_queue: Queue = Queue()

        self.connectivity = ConnectivityChecker(settings=settings, http_session=self.http)
        self.web_audio: Optional[WebAudioServer] = (
            WebAudioServer(host=settings.web_audio_host, port=settings.web_audio_port)
            if settings.web_audio_enabled
            else None
        )
        self.audio = AudioManager(
            settings=settings,
            http_session=self.http,
            connectivity=self.connectivity,
            stop_event=self.stop_event,
            web_audio=self.web_audio,
        )
        self.camera = CameraManager(settings=settings)
        self.online_vision = OnlineVisionClient(
            settings=settings,
            http_session=self.http,
            connectivity=self.connectivity,
        )
        self.stt = STTManager(
            settings=settings,
            http_session=self.http,
            connectivity=self.connectivity,
        )
        self.button_driver: Optional[ButtonDriver] = None

    # ------------------------------------------------------------------
    # Mode & State Helpers
    # ------------------------------------------------------------------

    def current_mode_name(self) -> str:
        with self.state_lock:
            return MODES[self.current_mode_index]

    def is_mode_selectable(self, mode: str) -> bool:
        if mode == "Visual Questions" and self.settings.hide_vq_without_mic:
            return self.audio.is_microphone_available()
        return True

    def selectable_mode_indexes(self) -> List[int]:
        return [idx for idx, mode in enumerate(MODES) if self.is_mode_selectable(mode)]

    def set_state(self, new_state: str) -> None:
        with self.state_lock:
            self.device_state = new_state
            mode_name = MODES[self.current_mode_index]
        if self.web_audio is not None:
            self.web_audio.set_status(new_state, mode_name)
        log(f"STATE -> {new_state}")

    def get_user_token(self) -> int:
        with self.state_lock:
            return self.user_session_token

    def is_user_token_current(self, token: Optional[int]) -> bool:
        if token is None:
            return True
        with self.state_lock:
            return token == self.user_session_token

    def drain_task_queue(self, reason: str) -> int:
        drained = 0
        while True:
            try:
                item = self.task_queue.get_nowait()
                if len(item) >= 4 and item[3] is not None:
                    item[3].set()
                self.task_queue.task_done()
                drained += 1
            except Empty:
                break
        if drained:
            log(f"TASK QUEUE DRAINED: {drained} pending task(s). reason={reason}")
        return drained

    def reset_to_mode_select(
        self,
        reason: str,
        announce: Optional[str] = None,
        reset_mode: bool = False,
        drain_tasks: bool = True,
    ) -> None:
        """Reset cleanly to MODE_SELECT (used on user exit or unavailable mode)."""
        with self.state_lock:
            self.user_session_token += 1
            self.live_flag = False
            self.current_image_path = None
            self.current_audio_path = None
            if reset_mode:
                selectable = self.selectable_mode_indexes()
                self.current_mode_index = selectable[0] if selectable else 0
            self.device_state = "MODE_SELECT"
            active_mode = MODES[self.current_mode_index]
            token = self.user_session_token

        if drain_tasks:
            self.drain_task_queue(reason)
            self.audio.drain_speech_queue(reason)

        if self.web_audio is not None:
            self.web_audio.set_status("MODE_SELECT", active_mode)
        log(f"MODE RESET: MODE_SELECT. reason={reason}. token={token}")
        if announce:
            self.audio.speak(announce)
            self.audio.speak(f"Current mode is {active_mode}")

    def enqueue_task(
        self,
        task_name: str,
        mode_index: Optional[int] = None,
        done_event: Optional[threading.Event] = None,
    ) -> None:
        with self.state_lock:
            token = self.user_session_token
            idx = self.current_mode_index if mode_index is None else mode_index
            self.task_queue.put((task_name, token, idx, done_event))
        log(f"TASK QUEUED: {task_name}, token={token}, mode={MODES[idx]}")

    # ------------------------------------------------------------------
    # Vision & Worker Tasks
    # ------------------------------------------------------------------

    def process_image_for_mode(
        self, original_image_path: Path, mode: str, token: Optional[int] = None
    ) -> Optional[str]:
        """Compress image and run online vision inference for the requested mode."""
        online_img = (
            self.camera.compress_image_for_ai(
                original_image_path, max_width=self.settings.image_max_width
            )
            or original_image_path
        )
        answer = self.online_vision.ask_for_mode(online_img, mode)
        if not self.is_user_token_current(token):
            return None
        return answer

    def _speak_mode_entry_prompt(self, mode: str) -> None:
        if mode == "Visual Questions":
            self.audio.speak("Visual Questions mode started.")
            self.audio.speak("Tap to capture image. Hold to exit this mode.")
        elif mode == "Live Scenario Teller":
            self.audio.speak("Live scenario started.")
        else:
            self.audio.speak(f"{mode} started. Tap to capture. Hold to exit.")

    def _return_to_vq_ready(self, token: Optional[int]) -> None:
        if not self.is_user_token_current(token):
            return
        self.set_state("VQ_READY")
        self.audio.speak("Tap to capture image. Hold to exit this mode.")

    def _handle_capture_task(self, selected_mode: str, token: int) -> None:
        self.set_state("BUSY")
        self.audio.speak("Capturing image.")
        self.audio.speech_queue.join()

        if not self.is_user_token_current(token):
            return

        image_path = self.camera.capture_image(on_captured=self.audio.play_click_sound_once)
        if image_path is None:
            if self.is_user_token_current(token):
                self.audio.speak("Camera error.")
                self.set_state("LIVE" if self.live_flag else "READY")
            return

        if self.web_audio is not None:
            self.web_audio.set_latest_image(image_path)

        if not self.is_user_token_current(token):
            return

        answer = self.process_image_for_mode(image_path, selected_mode, token=token)
        if not self.is_user_token_current(token):
            return

        if answer:
            if selected_mode == "Live Scenario Teller":
                _, spoken_answer = format_live_scenario_speech(
                    answer, self.settings.hazard_keywords
                )
                self.audio.speak(spoken_answer)
            else:
                self.audio.speak(answer)
        elif self.online_vision.last_network_failed:
            self.audio.speak("No internet connection. Try again.")
        else:
            self.audio.speak("Online service did not respond. Try again.")

        if not self.is_user_token_current(token):
            return

        with self.state_lock:
            still_live = self.live_flag and selected_mode == "Live Scenario Teller"

        if still_live:
            self.set_state("LIVE")
        else:
            self.set_state("READY")
            self.audio.speak("Tap again to capture. Hold to exit.")

    def _handle_vq_capture_task(self, token: int) -> None:
        self.set_state("BUSY")
        self.audio.speak("Capturing image.")
        self.audio.speech_queue.join()

        if not self.is_user_token_current(token):
            return

        image_path = self.camera.capture_image(on_captured=self.audio.play_click_sound_once)
        if image_path is None:
            self.audio.speak("Camera error.")
            self._return_to_vq_ready(token=token)
            return

        if not self.is_user_token_current(token):
            return

        if self.web_audio is not None:
            self.web_audio.set_latest_image(image_path)

        with self.state_lock:
            self.current_image_path = image_path

        self.audio.speak("Image captured. Press and hold the button to ask your question. Release when done.")
        self.set_state("VQ_WAIT_QUESTION")

    def _handle_vq_answer_task(self, token: int) -> None:
        with self.state_lock:
            image_path = self.current_image_path
            audio_path = self.current_audio_path

        self.set_state("BUSY")

        if image_path is None or audio_path is None:
            self.audio.speak("Missing image or question.")
            self._return_to_vq_ready(token=token)
            return

        question = self.stt.transcribe(audio_path)
        if not self.is_user_token_current(token):
            return

        if not question:
            if self.stt.last_network_failed:
                self.audio.speak("No internet connection. Try again.")
            else:
                self.audio.speak("I could not understand the question.")
            self._return_to_vq_ready(token=token)
            return

        online_img = (
            self.camera.compress_image_for_ai(
                image_path, max_width=self.settings.image_max_width
            )
            or image_path
        )
        answer = self.online_vision.ask_visual_question(online_img, question)
        if not self.is_user_token_current(token):
            return

        if not answer:
            if self.online_vision.last_network_failed:
                answer = "No internet connection. Try again."
            else:
                answer = "I could not get a visual answer."

        self.audio.speak(answer, pause_after=0.6)
        self._return_to_vq_ready(token=token)

    def task_worker(self) -> None:
        """Main background worker processing image capture, online inference, and VQ tasks."""
        while not self.stop_event.is_set():
            try:
                task_name, token, queued_mode_index, done_event = self.task_queue.get(timeout=0.5)
            except Empty:
                continue

            try:
                if not self.is_user_token_current(token):
                    log(f"Skipping stale task: {task_name}, token={token}")
                    continue

                selected_mode = MODES[queued_mode_index]
                if task_name == "capture":
                    self._handle_capture_task(selected_mode, token)
                elif task_name == "vq_capture":
                    self._handle_vq_capture_task(token)
                elif task_name == "vq_answer":
                    self._handle_vq_answer_task(token)
            except Exception as error:
                log(f"WORKER ERROR: {error}")
                self.audio.speak("System error.")
                self.set_state("READY")
            finally:
                if done_event is not None:
                    done_event.set()
                self.task_queue.task_done()

    def live_worker(self, mode_index: int, token: int) -> None:
        """Continuous capture loop for Live Scenario Teller."""
        self.audio.speak("Live scenario started.")

        while not self.stop_event.is_set():
            if not self.is_user_token_current(token):
                break

            with self.state_lock:
                should_continue = self.live_flag and self.device_state == "LIVE"

            if not should_continue:
                break

            self.audio.speech_queue.join()
            if not self.is_user_token_current(token):
                break

            done_event = threading.Event()
            self.enqueue_task("capture", mode_index=mode_index, done_event=done_event)

            while not self.stop_event.is_set() and self.is_user_token_current(token):
                with self.state_lock:
                    if not self.live_flag:
                        break
                if done_event.wait(timeout=0.1):
                    break

            start = time.time()
            while time.time() - start < self.settings.live_gap_seconds:
                if self.stop_event.is_set() or not self.is_user_token_current(token):
                    break
                with self.state_lock:
                    if not self.live_flag:
                        break
                time.sleep(0.2)

        log("Live worker ended.")

    # ------------------------------------------------------------------
    # Button / UI State Machine
    # ------------------------------------------------------------------

    def enter_selected_mode(self) -> None:
        with self.state_lock:
            selected = MODES[self.current_mode_index]
            mode_idx = self.current_mode_index

        log(f"Entering mode: {selected}")
        if selected == "Live Scenario Teller":
            with self.state_lock:
                self.live_flag = True
                self.device_state = "LIVE"
                token = self.user_session_token
            log("STATE -> LIVE")
            threading.Thread(target=self.live_worker, args=(mode_idx, token), daemon=True).start()
        elif selected == "Visual Questions":
            if not self.audio.is_microphone_available():
                self.reset_to_mode_select(
                    reason="vq_no_microphone",
                    announce="No microphone connected. Visual Questions is unavailable.",
                    reset_mode=False,
                    drain_tasks=False,
                )
                return
            self.set_state("VQ_READY")
            self._speak_mode_entry_prompt(selected)
        else:
            self.set_state("READY")
            self._speak_mode_entry_prompt(selected)

    def exit_to_mode_select(self) -> None:
        self.reset_to_mode_select(
            reason="user_exit",
            announce=None,
            reset_mode=False,
            drain_tasks=True,
        )
        self.audio.speak("Exited mode.")
        self.audio.speak(f"Current mode is {self.current_mode_name()}")

    def cycle_mode(self) -> None:
        selectable = self.selectable_mode_indexes()
        if not selectable:
            with self.state_lock:
                self.current_mode_index = 0
            return

        with self.state_lock:
            for _ in range(len(MODES)):
                self.current_mode_index = (self.current_mode_index + 1) % len(MODES)
                if self.current_mode_index in selectable:
                    selected = MODES[self.current_mode_index]
                    state_now = self.device_state
                    log(f"Mode selected: {selected}")
                    if self.web_audio is not None:
                        self.web_audio.set_status(state_now, selected)
                    self.audio.speak(selected)
                    return

            self.current_mode_index = selectable[0]
            selected = MODES[self.current_mode_index]
            state_now = self.device_state
        if self.web_audio is not None:
            self.web_audio.set_status(state_now, selected)
        log(f"Mode selected: {selected}")
        self.audio.speak(selected)

    def _start_question_recording(self) -> None:
        with self.state_lock:
            if self.device_state != "VQ_WAIT_QUESTION":
                return

        if not self.audio.is_microphone_available():
            self.audio.speak("Microphone package missing. Visual Questions unavailable.")
            self.set_state("VQ_WAIT_QUESTION")
            return

        if self.audio.start_recording():
            self.set_state("VQ_RECORDING")
        else:
            self.audio.speak("Microphone error.")
            self.set_state("VQ_WAIT_QUESTION")

    def _stop_question_recording(self) -> Optional[Path]:
        with self.state_lock:
            if self.device_state != "VQ_RECORDING":
                return None

        audio_path = self.audio.stop_recording()
        if audio_path is None:
            self.audio.speak("Question recording failed.")
            self.set_state("VQ_WAIT_QUESTION")
            return None

        with self.state_lock:
            self.current_audio_path = audio_path
            self.device_state = "BUSY"
        log("STATE -> BUSY")
        return audio_path

    def _start_general_hold_checker(self, start_state: str) -> None:
        def _checker() -> None:
            while self.button_is_down and not self.stop_event.is_set():
                with self.state_lock:
                    if self.device_state != start_state:
                        return
                    elapsed = time.time() - self.press_start
                    already = self.hold_triggered

                if not already and elapsed >= self.settings.long_hold_seconds:
                    with self.state_lock:
                        self.hold_triggered = True
                    if start_state == "MODE_SELECT":
                        self.enter_selected_mode()
                    elif start_state in ("READY", "LIVE", "VQ_READY"):
                        self.exit_to_mode_select()
                    return

                time.sleep(0.05)

        threading.Thread(target=_checker, daemon=True).start()

    def _start_vq_record_hold_checker(self) -> None:
        def _checker() -> None:
            while self.button_is_down and not self.stop_event.is_set():
                with self.state_lock:
                    if self.device_state != "VQ_WAIT_QUESTION":
                        return
                    elapsed = time.time() - self.press_start
                    already = self.hold_triggered

                if not already and elapsed >= self.settings.vq_record_hold_seconds:
                    with self.state_lock:
                        self.hold_triggered = True
                    self._start_question_recording()
                    return

                time.sleep(0.05)

        threading.Thread(target=_checker, daemon=True).start()

    def activate_from_standby(self) -> None:
        """Wake SmartCap from STANDBY into MODE_SELECT when the button is triggered."""
        with self.state_lock:
            if self.device_state != "STANDBY":
                return
            self.device_state = "MODE_SELECT"
            selectable = self.selectable_mode_indexes()
            self.current_mode_index = selectable[0] if selectable else 0
            mode_name = MODES[self.current_mode_index]

        if self.web_audio is not None:
            self.web_audio.set_status("MODE_SELECT", mode_name)
        log("STATE -> MODE_SELECT (woken by button)")
        self.audio.speak(f"{self.settings.device_name} activated.")
        self.audio.speak(f"Current mode is {mode_name}")
        self.audio.speak("Tap to change mode. Hold to enter selected mode.")

    def handle_button_pressed(self) -> None:
        with self.state_lock:
            if self.button_is_down:
                return
            self.button_is_down = True
            self.press_start = time.time()
            self.hold_triggered = False
            start_state = self.device_state

        log(f"Button pressed in {start_state}")
        if start_state == "STANDBY":
            with self.state_lock:
                self._waking_from_standby = True
            self.activate_from_standby()
            return
        if start_state in ("MODE_SELECT", "READY", "LIVE", "VQ_READY"):
            self._start_general_hold_checker(start_state)
        elif start_state == "VQ_WAIT_QUESTION":
            self._start_vq_record_hold_checker()

    def handle_button_released(self) -> None:
        with self.state_lock:
            if not self.button_is_down:
                return
            self.button_is_down = False
            if self._waking_from_standby:
                self._waking_from_standby = False
                log("Wake button released; SmartCap is active in MODE_SELECT.")
                return
            release_state = self.device_state
            was_hold = self.hold_triggered
            mode_index = self.current_mode_index

        log(f"Button released in {release_state}. hold={was_hold}")

        if release_state == "VQ_RECORDING":
            audio_path = self._stop_question_recording()
            if audio_path is not None:
                self.enqueue_task("vq_answer", mode_index=mode_index)
            return

        if was_hold:
            return

        if release_state == "MODE_SELECT":
            self.cycle_mode()
        elif release_state == "READY":
            self.set_state("BUSY")
            self.enqueue_task("capture", mode_index=mode_index)
        elif release_state == "VQ_READY":
            self.set_state("BUSY")
            self.enqueue_task("vq_capture", mode_index=mode_index)
        elif release_state == "VQ_WAIT_QUESTION":
            with self.state_lock:
                self.current_image_path = None
            self.set_state("VQ_READY")
            self.audio.speak("Image cancelled.")
            self.audio.speak("Tap to capture image. Hold to exit this mode.")

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def print_startup_info(self) -> None:
        active_modes = [m for m in MODES if self.is_mode_selectable(m)]
        primary_vision = self.online_vision.resolved_primary_provider()
        primary_stt = self.stt.resolved_primary_provider()
        effective_tts = self.audio.effective_tts_provider()
        mic_ready = self.audio.is_microphone_available()
        pins_str = ", ".join(str(p) for p in self.settings.resolved_button_pins())

        print(f"\n{self.settings.device_name.upper()} - ONLINE ASSISTIVE VISION BUILD")
        print("-" * 62)
        print(f"Project dir: {self.settings.project_dir}")
        print(
            f"Button BCM pin(s): {pins_str} "
            f"(active_low={self.settings.button_active_low}, mode={self.settings.gpio_mode}, "
            f"wake_on_button={self.settings.wait_for_wake_button})"
        )
        print(f"TTS provider: {self.settings.tts_provider} -> {effective_tts}")
        print(f"STT provider: {self.settings.stt_provider} -> {primary_stt} (mic_available={mic_ready})")
        if self.settings.web_audio_enabled:
            print(f"Web audio relay: http://{self.settings.web_audio_host}:{self.settings.web_audio_port}")
        print(f"Active modes: {', '.join(active_modes)}")
        print(f"Vision provider: {self.settings.vision_provider} -> {primary_vision}")
        if primary_vision == "aicredits" or self.settings.aicredits_api_key:
            print(
                f"AICredits models: {self.settings.aicredits_model} "
                f"(backup={self.settings.aicredits_backup_model})"
            )
        if self.settings.gemini_api_key or primary_vision == "gemini":
            print(f"Gemini model: {self.settings.gemini_model}")
        if self.settings.openrouter_api_key or primary_vision == "openrouter":
            print(f"OpenRouter model: {self.settings.openrouter_model}")
        print("", flush=True)

        has_any_vision_key = bool(
            self.settings.aicredits_api_key
            or self.settings.gemini_api_key
            or self.settings.openrouter_api_key
        )
        if not has_any_vision_key:
            log(
                "WARNING: No online vision API key configured "
                "(AICREDITS_API_KEY / GEMINI_API_KEY / OPENROUTER_API_KEY). Online vision will fail."
            )
        if self.settings.tts_provider == "groq" and not self.settings.groq_api_key:
            log("WARNING: GROQ_API_KEY missing; falling back to gTTS/espeak-ng.")
        if not self.audio.is_microphone_available():
            log(
                "WARNING: No microphone input detected or MICROPHONE_ENABLED=false. "
                "Visual Questions voice input disabled."
            )

    def start_background_services(self, start_gpio: bool = True, interactive_gpio: bool = True) -> bool:
        """Start audio, capture worker, and button input threads."""
        self.settings.ensure_dirs()
        if start_gpio:
            self.button_driver = create_button_driver(
                settings=self.settings,
                stop_event=self.stop_event,
                on_press=self.handle_button_pressed,
                on_release=self.handle_button_released,
                on_quit=self.shutdown,
                interactive=interactive_gpio,
            )
            if not self.button_driver.start():
                return False

        threading.Thread(target=self.audio.speech_worker, daemon=True).start()
        threading.Thread(target=self.task_worker, daemon=True).start()

        if self.web_audio is not None:
            self.web_audio.set_status(self.device_state, self.current_mode_name())
            self.web_audio.start()

        if self.settings.precache_static_prompts and self.connectivity.probe_once(timeout=1.2):
            threading.Thread(target=self.audio.precache_static_prompts, daemon=True).start()

        return True

    def run(self) -> int:
        """Run SmartCap foreground loop until KeyboardInterrupt or quit."""
        self.print_startup_info()
        if not self.start_background_services(start_gpio=True, interactive_gpio=True):
            return 1

        if self.settings.wait_for_wake_button:
            log("STANDBY: waiting for button trigger to activate SmartCap.")
        else:
            self.audio.speak(f"{self.settings.device_name} activated.")
            self.audio.speak(f"Current mode is {self.current_mode_name()}")
            self.audio.speak("Tap to change mode. Hold to enter selected mode.")

        try:
            while not self.stop_event.is_set():
                self.stop_event.wait(0.5)
        except KeyboardInterrupt:
            log("Keyboard interrupt received.")
        finally:
            self.shutdown()
        return 0

    def shutdown(self) -> None:
        """Stop threads and release GPIO cleanly."""
        self.stop_event.set()
        if self.web_audio is not None:
            self.web_audio.stop()
        if self.button_driver is not None:
            self.button_driver.cleanup()
        log("Program closed.")
