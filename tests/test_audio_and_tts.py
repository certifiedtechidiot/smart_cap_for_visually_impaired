"""Tests for online TTS provider auto-selection, precaching, and safe playback."""

from __future__ import annotations

import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import requests

from smartcap.audio import AudioManager
from smartcap.config import Settings
from smartcap.connectivity import ConnectivityChecker


class TestAudioAndTTS(unittest.TestCase):
    def test_auto_tts_provider_selects_groq_only_when_key_present(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            session = MagicMock(spec=requests.Session)
            stop_event = threading.Event()

            s_no_groq = Settings(project_dir=tmp_path, tts_provider="auto")
            a_no_groq = AudioManager(s_no_groq, session, ConnectivityChecker(s_no_groq, session), stop_event)
            self.assertEqual(a_no_groq.effective_tts_provider(), "gtts")

            s_with_groq = Settings(project_dir=tmp_path, tts_provider="auto", groq_api_key="g-key")
            a_with_groq = AudioManager(
                s_with_groq, session, ConnectivityChecker(s_with_groq, session), stop_event
            )
            self.assertEqual(a_with_groq.effective_tts_provider(), "groq")

    def test_precache_static_prompts_and_playback_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            settings = Settings(
                project_dir=tmp_path,
                tts_cache_dir=tmp_path / "tts_cache",
                tts_provider="groq",
                groq_api_key="test-key",
            )
            session = MagicMock(spec=requests.Session)
            stop_event = threading.Event()
            audio = AudioManager(settings, session, ConnectivityChecker(settings, session), stop_event)

            wav_resp = MagicMock()
            wav_resp.status_code = 200
            wav_resp.content = b"RIFF1234"
            wav_resp.headers = {"Content-Type": "audio/wav"}
            session.post.return_value = wav_resp

            count = audio.precache_static_prompts(["Capturing image.", "Exited mode."])
            self.assertEqual(count, 2)
            self.assertTrue(audio.groq_tts_cache_path("Capturing image.").exists())

            mp3_file = tmp_path / "sample.mp3"
            mp3_file.write_bytes(b"ID3")
            ffplay_ok = MagicMock(returncode=0)

            with patch(
                "smartcap.audio.subprocess.run",
                side_effect=[FileNotFoundError("no mpg123"), ffplay_ok],
            ) as mock_run:
                self.assertTrue(audio.play_audio_file(mp3_file))
            self.assertEqual(mock_run.call_args_list[0][0][0][0], "mpg123")
            self.assertEqual(mock_run.call_args_list[1][0][0][0], "ffplay")

            wav_file = tmp_path / "sample.wav"
            wav_file.write_bytes(b"RIFF")
            pw_ok = MagicMock(returncode=0)
            with patch("smartcap.audio.subprocess.run", return_value=pw_ok) as wav_run:
                self.assertTrue(audio.play_audio_file(wav_file))
            self.assertEqual(wav_run.call_args[0][0][0], "pw-play")

    def test_espeak_fallback_used_when_online_tts_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            settings = Settings(
                project_dir=tmp_path,
                tts_cache_dir=tmp_path / "tts_cache",
                tts_provider="gtts",
            )
            session = MagicMock(spec=requests.Session)
            stop_event = threading.Event()
            audio = AudioManager(settings, session, ConnectivityChecker(settings, session), stop_event)
            audio.generate_gtts = MagicMock(return_value=False)
            audio.speak_espeak = MagicMock(return_value=True)

            audio.speak_blocking("No internet connection. Try again.", pause_after=0)
            audio.speak_espeak.assert_called_once_with("No internet connection. Try again.")


if __name__ == "__main__":
    unittest.main()
