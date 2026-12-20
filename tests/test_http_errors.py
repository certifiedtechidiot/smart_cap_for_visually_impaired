"""Tests for non-2xx HTTP error handling across Vision, STT, and TTS providers."""

from __future__ import annotations

import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import MagicMock

import requests

from smartcap.audio import AudioManager
from smartcap.config import Settings
from smartcap.connectivity import ConnectivityChecker
from smartcap.http_utils import check_binary_response, check_json_response
from smartcap.stt import STTManager
from smartcap.vision_online import OnlineVisionClient


def _fake_response(status_code: int, json_body=None, text_body="", content=b"", headers=None):
    resp = MagicMock(spec=requests.Response)
    resp.status_code = status_code
    resp.text = text_body
    resp.content = content
    resp.headers = headers or {}
    if json_body is not None:
        resp.json.return_value = json_body
    else:
        resp.json.side_effect = ValueError("not json")
    return resp


class TestHttpErrorHandling(unittest.TestCase):
    def test_non_2xx_classification_and_malformed_json(self) -> None:
        r_401 = _fake_response(401, json_body={"error": {"message": "Invalid API key"}})
        res_401 = check_json_response(r_401)
        self.assertFalse(res_401.ok)
        self.assertEqual(res_401.error_kind, "auth")
        self.assertIn("Invalid API key", res_401.error_message)

        r_402 = _fake_response(402, json_body={"error": {"message": "Insufficient balance"}})
        res_402 = check_json_response(r_402)
        self.assertFalse(res_402.ok)
        self.assertEqual(res_402.error_kind, "billing")

        r_429 = _fake_response(429, text_body="Rate limit exceeded")
        res_429 = check_json_response(r_429)
        self.assertFalse(res_429.ok)
        self.assertEqual(res_429.error_kind, "rate_limit")

        r_302 = _fake_response(302, text_body="Redirect")
        res_302 = check_json_response(r_302)
        self.assertFalse(res_302.ok)
        self.assertEqual(res_302.error_kind, "http")

        r_bad_json = _fake_response(200, text_body="<html>oops</html>")
        res_bad = check_json_response(r_bad_json)
        self.assertFalse(res_bad.ok)
        self.assertEqual(res_bad.error_kind, "parse")

    def test_vision_provider_falls_back_on_non_2xx(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            img = tmp_path / "img.jpg"
            img.write_bytes(b"fakejpeg")

            settings = Settings(
                project_dir=tmp_path,
                gemini_api_key="gem-key",
                openrouter_api_key="or-key",
                vision_provider="gemini",
            )
            session = MagicMock(spec=requests.Session)
            connectivity = ConnectivityChecker(settings, session)
            client = OnlineVisionClient(settings, session, connectivity)

            gemini_429 = _fake_response(429, json_body={"error": {"message": "Quota exceeded"}})
            openrouter_200 = _fake_response(
                200,
                json_body={"choices": [{"message": {"content": "A blue mug on a desk."}}]},
            )
            session.post.side_effect = [gemini_429, openrouter_200]

            answer = client.ask_for_mode(img, "Scene Describer")
            self.assertEqual(answer, "A blue mug on a desk.")
            self.assertFalse(client.last_network_failed)
            self.assertEqual(session.post.call_count, 2)

    def test_aicredits_primary_and_backup_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            img = tmp_path / "img.jpg"
            img.write_bytes(b"fakejpeg")

            settings = Settings(
                project_dir=tmp_path,
                aicredits_api_key="test-aicredits-key",
                vision_provider="auto",
                aicredits_model="google/gemini-flash-lite-latest",
                aicredits_backup_model="openai/gpt-4o-mini",
            )
            session = MagicMock(spec=requests.Session)
            connectivity = ConnectivityChecker(settings, session)
            client = OnlineVisionClient(settings, session, connectivity)

            self.assertEqual(client.resolved_primary_provider(), "aicredits")

            primary_500 = _fake_response(500, json_body={"error": {"message": "Upstream busy"}})
            backup_200 = _fake_response(
                200,
                json_body={"choices": [{"message": {"content": "Wooden door straight ahead."}}]},
            )
            session.post.side_effect = [primary_500, backup_200]

            answer = client.ask_for_mode(img, "Scene Describer")
            self.assertEqual(answer, "Wooden door straight ahead.")
            self.assertEqual(session.post.call_count, 2)
            self.assertEqual(
                session.post.call_args_list[0][0][0],
                "https://api.aicredits.in/v1/chat/completions",
            )
            self.assertEqual(
                session.post.call_args_list[0][1]["json"]["model"],
                "google/gemini-flash-lite-latest",
            )
            self.assertEqual(
                session.post.call_args_list[1][1]["json"]["model"],
                "openai/gpt-4o-mini",
            )

    def test_groq_tts_rejects_500_and_html_payloads(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            settings = Settings(
                project_dir=tmp_path,
                tts_cache_dir=tmp_path / "cache",
                groq_api_key="groq-key",
            )
            session = MagicMock(spec=requests.Session)
            stop_event = threading.Event()
            connectivity = ConnectivityChecker(settings, session)
            audio = AudioManager(settings, session, connectivity, stop_event)

            wav_out = tmp_path / "out.wav"
            session.post.return_value = _fake_response(500, text_body="Internal error")
            self.assertFalse(audio.generate_groq_tts("hello", wav_out))
            self.assertFalse(wav_out.exists())

            html_resp = _fake_response(
                200, content=b"<html>error</html>", headers={"Content-Type": "text/html"}
            )
            bin_res = check_binary_response(
                html_resp, expected_content_prefix=("audio/", "application/octet-stream")
            )
            self.assertFalse(bin_res.ok)
            self.assertEqual(bin_res.error_kind, "parse")

    def test_elevenlabs_stt_success_and_groq_fallback_on_401(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            wav_file = tmp_path / "q.wav"
            wav_file.write_bytes(b"RIFF....")
            settings = Settings(
                project_dir=tmp_path,
                elevenlabs_api_key="el-key",
                groq_api_key="groq-key",
                stt_provider="auto",
            )
            session = MagicMock(spec=requests.Session)
            connectivity = ConnectivityChecker(settings, session)
            stt = STTManager(settings, session, connectivity)

            self.assertEqual(stt.resolved_primary_provider(), "elevenlabs")

            session.post.return_value = _fake_response(
                200, json_body={"text": "what is on the table"}
            )
            self.assertEqual(stt.transcribe(wav_file), "what is on the table")
            self.assertEqual(
                session.post.call_args[0][0],
                "https://api.elevenlabs.io/v1/speech-to-text",
            )
            self.assertEqual(
                session.post.call_args[1]["headers"]["xi-api-key"],
                "el-key",
            )
            self.assertEqual(session.post.call_args[1]["data"]["model_id"], "scribe_v2")

            # On 401 from ElevenLabs, falls back cleanly to Groq Whisper.
            el_401 = _fake_response(401, json_body={"detail": "Invalid key"})
            groq_200 = _fake_response(200, json_body={"text": "read that label"})
            session.post.side_effect = [el_401, groq_200]
            self.assertEqual(stt.transcribe(wav_file), "read that label")

    def test_groq_stt_handles_401_and_timeouts_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            wav_file = tmp_path / "q.wav"
            wav_file.write_bytes(b"RIFF....")
            settings = Settings(project_dir=tmp_path, groq_api_key="bad-key", stt_provider="groq")
            session = MagicMock(spec=requests.Session)
            connectivity = ConnectivityChecker(settings, session)
            stt = STTManager(settings, session, connectivity)

            session.post.return_value = _fake_response(
                401, json_body={"error": {"message": "Unauthorized"}}
            )
            self.assertIsNone(stt.transcribe(wav_file))
            self.assertFalse(stt.last_network_failed)

            session.post.side_effect = requests.Timeout("timed out")
            session.get.side_effect = requests.ConnectionError("unreachable")
            self.assertIsNone(stt.transcribe(wav_file))
            self.assertTrue(stt.last_network_failed)


if __name__ == "__main__":
    unittest.main()
