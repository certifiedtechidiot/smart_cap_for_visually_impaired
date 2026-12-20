"""Tests for connectivity monitor, /tmp flag, and non-cancelling mid-request offline fallback."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import requests

from smartcap.config import Settings
from smartcap.controller import SmartCapController


def make_test_settings(tmp_dir: Path) -> Settings:
    return Settings(
        project_dir=tmp_dir,
        output_dir=tmp_dir / "output",
        tts_cache_dir=tmp_dir / "tts_cache",
        fake_offline_flag=tmp_dir / "force_offline.flag",
        gemini_api_key="test-gemini-key",
        openrouter_api_key="test-or-key",
        groq_api_key="test-groq-key",
        camera_backend="mock",
        gpio_mode="mock",
        offline_vlm_cmd="/usr/local/bin/llama-mtmd-cli --image {image} -p {prompt}",
        offline_tts_policy="consistent_local",
        tts_provider="espeak",
        image_max_width=768,
        offline_image_max_width=448,
    )


class TestConnectivityAndMidRequestFallback(unittest.TestCase):
    def test_force_offline_flag_file_blocks_online_ready(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings = make_test_settings(Path(tmp))
            controller = SmartCapController(settings)

            self.assertTrue(controller.connectivity.is_online_ready())
            settings.fake_offline_flag.write_text("1", encoding="utf-8")
            self.assertFalse(controller.connectivity.is_online_ready())
            self.assertFalse(controller.connectivity.probe_once())
            settings.fake_offline_flag.unlink()

    def test_probe_rejects_captive_portal_redirects_and_accepts_204(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings = make_test_settings(Path(tmp))
            session = MagicMock(spec=requests.Session)
            controller = SmartCapController(settings, http_session=session)

            redirect_resp = MagicMock()
            redirect_resp.status_code = 302
            session.get.return_value = redirect_resp
            self.assertFalse(controller.connectivity.probe_once())

            ok_resp = MagicMock()
            ok_resp.status_code = 204
            session.get.return_value = ok_resp
            self.assertTrue(controller.connectivity.probe_once())

    def test_mid_request_internet_drop_falls_back_to_offline_vlm_without_cancelling(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            settings = make_test_settings(tmp_path)
            session = MagicMock(spec=requests.Session)
            controller = SmartCapController(settings, http_session=session)

            # Put controller in Scene Describer READY state.
            controller.current_mode_index = 0  # Scene Describer
            controller.set_state("READY")

            # Simulate Gemini timing out due to internet drop, and connectivity probe failing.
            def fake_post(url, **kwargs):
                raise requests.Timeout("simulated mid-request drop")

            offline_probe = MagicMock()
            offline_probe.status_code = 503
            session.post.side_effect = fake_post
            session.get.side_effect = requests.ConnectionError("network unreachable")

            spoken_messages = []
            controller.audio.speak = lambda text, pause_after=0.1: spoken_messages.append(text)
            controller.offline_vlm.ask_for_mode = MagicMock(
                return_value="Wooden table ahead, chair on left."
            )

            with patch.object(controller.offline_vlm, "start_server_async"):
                token = controller.get_user_token()
                controller._handle_capture_task("Scene Describer", token)

            self.assertFalse(controller.connectivity.is_online_ready())
            self.assertEqual(controller.device_state, "READY")
            controller.offline_vlm.ask_for_mode.assert_called_once()
            offline_img_arg, mode_arg = controller.offline_vlm.ask_for_mode.call_args[0]
            self.assertEqual(mode_arg, "Scene Describer")
            self.assertIn("ai_448_", offline_img_arg.name)
            self.assertIn("Wooden table ahead, chair on left.", spoken_messages)
            self.assertNotIn("No internet. Returning to main mode.", spoken_messages)

    def test_background_monitor_internet_lost_while_busy_preserves_object_detector(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings = make_test_settings(Path(tmp))
            controller = SmartCapController(settings)

            controller.current_mode_index = 1  # Object Detector
            controller.set_state("BUSY")
            controller._in_flight_mode = "Object Detector"
            token_before = controller.get_user_token()

            with patch.object(controller.offline_vlm, "start_server_async") as start_async:
                controller._on_internet_lost("monitor", "connectivity_lost")

            start_async.assert_called_once()
            self.assertEqual(controller.device_state, "BUSY")
            self.assertEqual(controller.get_user_token(), token_before)

    def test_explicit_user_exit_mid_request_cancels_stale_result(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings = make_test_settings(Path(tmp))
            controller = SmartCapController(settings)
            controller.current_mode_index = 0
            controller.set_state("READY")

            spoken_messages = []
            controller.audio.speak = lambda text, pause_after=0.1: spoken_messages.append(text)

            def slow_vision(img_path, mode):
                # User holds button to exit while vision call is running.
                controller.exit_to_mode_select()
                return "Late vision response."

            controller.online_vision.ask_for_mode = slow_vision
            token = controller.get_user_token()
            controller._handle_capture_task("Scene Describer", token)

            self.assertEqual(controller.device_state, "MODE_SELECT")
            self.assertNotIn("Late vision response.", spoken_messages)


if __name__ == "__main__":
    unittest.main()
