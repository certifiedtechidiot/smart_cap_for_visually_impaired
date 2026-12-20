"""Tests for SmartCap button state machine, mock GPIO, hazard warnings, and offline Live/VQ."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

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

    def test_button_tap_cycles_offline_modes_and_skips_online_only_when_disabled(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings = Settings(
                project_dir=Path(tmp),
                gpio_mode="mock",
                offline_live_enabled=False,
                offline_vq_enabled=False,
            )
            controller = SmartCapController(settings)
            controller.connectivity.internet_online.clear()
            spoken = []
            controller.audio.speak = lambda text, pause_after=0.1: spoken.append(text)

            controller.cycle_mode()
            self.assertEqual(controller.current_mode_name(), "Object Detector")
            controller.cycle_mode()
            self.assertEqual(controller.current_mode_name(), "Text Reader")
            controller.cycle_mode()
            # Wraps back to Scene Describer because Live and VQ are hidden offline.
            self.assertEqual(controller.current_mode_name(), "Scene Describer")

    def test_offline_live_scenario_speaks_hazard_warning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings = Settings(
                project_dir=Path(tmp),
                output_dir=Path(tmp) / "output",
                tts_cache_dir=Path(tmp) / "cache",
                camera_backend="mock",
                gpio_mode="mock",
                offline_live_enabled=True,
                offline_vlm_cmd="/usr/bin/llama-mtmd-cli --image {image} -p {prompt}",
            )
            controller = SmartCapController(settings)
            controller.connectivity.internet_online.clear()
            controller.current_mode_index = 3  # Live Scenario Teller
            controller.live_flag = True
            controller.set_state("LIVE")

            spoken = []
            controller.audio.speak = lambda text, pause_after=0.1: spoken.append(text)
            controller.offline_vlm.ask_for_mode = MagicMock(
                return_value="Busy road with a car approaching."
            )

            token = controller.get_user_token()
            controller._handle_capture_task("Live Scenario Teller", token)

            self.assertIn("Warning. Busy road with a car approaching. Be careful.", spoken)
            self.assertEqual(controller.device_state, "LIVE")

    def test_offline_visual_questions_flow_when_offline_stt_available(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            settings = Settings(
                project_dir=tmp_path,
                output_dir=tmp_path / "output",
                tts_cache_dir=tmp_path / "cache",
                camera_backend="mock",
                gpio_mode="mock",
                offline_vq_enabled=True,
            )
            controller = SmartCapController(settings)
            controller.connectivity.internet_online.clear()

            img = tmp_path / "frame.jpg"
            img.write_bytes(b"img")
            wav = tmp_path / "q.wav"
            wav.write_bytes(b"wav")

            controller.stt.is_offline_stt_available = MagicMock(return_value=True)
            controller.stt.transcribe = MagicMock(return_value="what is on the table")
            controller.offline_vlm.ask_visual_question = MagicMock(return_value="A red cup.")

            self.assertTrue(controller.is_mode_selectable("Visual Questions"))

            spoken = []
            controller.audio.speak = lambda text, pause_after=0.1: spoken.append(text)
            controller.current_image_path = img
            controller.current_audio_path = wav
            controller.set_state("VQ_WAIT_QUESTION")

            token = controller.get_user_token()
            controller._handle_vq_answer_task(token)

            self.assertIn("A red cup.", spoken)
            self.assertEqual(controller.device_state, "VQ_READY")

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
