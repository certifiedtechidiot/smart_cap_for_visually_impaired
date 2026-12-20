"""Tests for SmartCap online controller, mock GPIO, hazard warnings, and error reporting."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

import requests

from smartcap.config import Settings
from smartcap.controller import SmartCapController
from smartcap.gpio_input import MockKeyboardButtonDriver, create_button_driver
from smartcap.prompts import detect_hazard_keywords, format_live_scenario_speech


class TestControllerAndGPIO(unittest.TestCase):
    def test_hazard_keyword_warnings_and_boundary_safety(self) -> None:
        keywords = ("road", "vehicle", "traffic", "car", "bus", "bike")

        self.assertTrue(detect_hazard_keywords("A white car is approaching on the road.", keywords))
        self.assertTrue(detect_hazard_keywords("Two bikes parked ahead.", keywords))
        self.assertFalse(detect_hazard_keywords("A cardboard box is on the floor.", keywords))
        self.assertFalse(detect_hazard_keywords("Traveling abroad next week.", keywords))

        flagged, msg = format_live_scenario_speech("Red bus stopping ahead.", keywords)
        self.assertTrue(flagged)
        self.assertEqual(msg, "Warning. Red bus stopping ahead. Be careful.")

        safe, safe_msg = format_live_scenario_speech("Empty hallway ahead.", keywords)
        self.assertFalse(safe)
        self.assertEqual(safe_msg, "Empty hallway ahead.")

    def test_mock_gpio_driver_used_when_rpi_unavailable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings = Settings(project_dir=Path(tmp), gpio_mode="auto")
            controller = SmartCapController(settings)
            driver = create_button_driver(
                settings=settings,
                stop_event=controller.stop_event,
                on_press=controller.handle_button_pressed,
                on_release=controller.handle_button_released,
                interactive=False,
            )
            self.assertIsInstance(driver, MockKeyboardButtonDriver)

    def test_online_capture_speaks_answer_and_returns_to_ready(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings = Settings(
                project_dir=Path(tmp),
                output_dir=Path(tmp) / "output",
                tts_cache_dir=Path(tmp) / "cache",
                camera_backend="mock",
                gpio_mode="mock",
                aicredits_api_key="test-key",
            )
            controller = SmartCapController(settings)
            controller.set_state("READY")

            spoken = []
            controller.audio.speak = lambda text, pause_after=0.1: spoken.append(text)
            controller.online_vision.ask_for_mode = MagicMock(return_value="A wooden desk ahead.")

            token = controller.get_user_token()
            controller._handle_capture_task("Scene Describer", token)

            self.assertIn("A wooden desk ahead.", spoken)
            self.assertEqual(controller.device_state, "READY")

    def test_network_drop_speaks_no_internet_without_offline_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = MagicMock(spec=requests.Session)
            session.post.side_effect = requests.Timeout("timeout")
            session.get.side_effect = requests.ConnectionError("unreachable")

            settings = Settings(
                project_dir=Path(tmp),
                output_dir=Path(tmp) / "output",
                tts_cache_dir=Path(tmp) / "cache",
                camera_backend="mock",
                gpio_mode="mock",
                aicredits_api_key="test-key",
            )
            controller = SmartCapController(settings, http_session=session)
            controller.set_state("READY")

            spoken = []
            controller.audio.speak = lambda text, pause_after=0.1: spoken.append(text)

            token = controller.get_user_token()
            controller._handle_capture_task("Scene Describer", token)

            self.assertIn("No internet connection. Try again.", spoken)
            self.assertEqual(controller.device_state, "READY")

    def test_explicit_user_exit_mid_request_cancels_stale_result(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings = Settings(
                project_dir=Path(tmp),
                output_dir=Path(tmp) / "output",
                tts_cache_dir=Path(tmp) / "cache",
                camera_backend="mock",
                gpio_mode="mock",
            )
            controller = SmartCapController(settings)
            controller.set_state("READY")

            spoken = []
            controller.audio.speak = lambda text, pause_after=0.1: spoken.append(text)

            def slow_vision(_img_path, _mode):
                controller.exit_to_mode_select()
                return "Late vision response."

            controller.online_vision.ask_for_mode = slow_vision
            token = controller.get_user_token()
            controller._handle_capture_task("Scene Describer", token)

            self.assertEqual(controller.device_state, "MODE_SELECT")
            self.assertNotIn("Late vision response.", spoken)

    def test_live_scenario_speaks_hazard_warning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings = Settings(
                project_dir=Path(tmp),
                output_dir=Path(tmp) / "output",
                tts_cache_dir=Path(tmp) / "cache",
                camera_backend="mock",
                gpio_mode="mock",
            )
            controller = SmartCapController(settings)
            controller.current_mode_index = 3  # Live Scenario Teller
            controller.live_flag = True
            controller.set_state("LIVE")

            spoken = []
            controller.audio.speak = lambda text, pause_after=0.1: spoken.append(text)
            controller.online_vision.ask_for_mode = MagicMock(
                return_value="Busy road with a car approaching."
            )

            token = controller.get_user_token()
            controller._handle_capture_task("Live Scenario Teller", token)

            self.assertIn("Warning. Busy road with a car approaching. Be careful.", spoken)
            self.assertEqual(controller.device_state, "LIVE")

    def test_no_microphone_hides_or_blocks_visual_questions_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings = Settings(
                project_dir=Path(tmp),
                microphone_enabled="false",
                hide_vq_without_mic=True,
            )
            controller = SmartCapController(settings)
            self.assertFalse(controller.audio.is_microphone_available())
            self.assertFalse(controller.is_mode_selectable("Visual Questions"))

            settings.hide_vq_without_mic = False
            self.assertTrue(controller.is_mode_selectable("Visual Questions"))
            spoken = []
            controller.audio.speak = lambda text, pause_after=0.1: spoken.append(text)
            controller.current_mode_index = 4  # Visual Questions
            controller.enter_selected_mode()
            self.assertEqual(controller.device_state, "MODE_SELECT")
            self.assertIn("No microphone connected. Visual Questions is unavailable.", spoken)


if __name__ == "__main__":
    unittest.main()
