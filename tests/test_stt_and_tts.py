"""Tests for offline STT fallback, TTS policy consistency, precaching, and safe playback."""

from __future__ import annotations

import sys
import tempfile
import threading
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import requests

from smartcap.audio import AudioManager
from smartcap.config import Settings
from smartcap.connectivity import ConnectivityManager
from smartcap.stt import STTManager


def write_dummy_wav(path: Path) -> None:
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"\x00\x00" * 4000)


class TestSTTAndTTS(unittest.TestCase):
    def test_offline_vosk_stt_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            model_dir = tmp_path / "vosk-model"
            model_dir.mkdir()
            wav_path = tmp_path / "q.wav"
            write_dummy_wav(wav_path)

            settings = Settings(
                project_dir=tmp_path,
                offline_stt_provider="vosk",
                vosk_model_path=str(model_dir),
            )
            session = MagicMock(spec=requests.Session)
            stop_event = threading.Event()
            connectivity = ConnectivityManager(settings, session, stop_event)
            connectivity.internet_online.clear()

            fake_recognizer = MagicMock()
            fake_recognizer.FinalResult.return_value = '{"text": "is the path clear"}'
            fake_vosk = SimpleNamespace(
                Model=MagicMock(return_value="loaded-model"),
                KaldiRecognizer=MagicMock(return_value=fake_recognizer),
            )

            with patch("smartcap.stt.vosk", fake_vosk):
                stt = STTManager(settings, session, connectivity)
                self.assertTrue(stt.is_offline_stt_available())
                self.assertEqual(stt.active_offline_backend(), "vosk")
                self.assertEqual(stt.transcribe(wav_path), "is the path clear")

    def test_offline_faster_whisper_uses_local_files_only_when_offline(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            wav_path = tmp_path / "q.wav"
            write_dummy_wav(wav_path)

            settings = Settings(
                project_dir=tmp_path,
                offline_stt_provider="faster-whisper",
                faster_whisper_model="tiny.en",
            )
            session = MagicMock(spec=requests.Session)
            stop_event = threading.Event()
            connectivity = ConnectivityManager(settings, session, stop_event)
            connectivity.internet_online.clear()

            fake_instance = MagicMock()
            fake_instance.transcribe.return_value = ([SimpleNamespace(text="read that sign")], None)
            fake_cls = MagicMock(return_value=fake_instance)

            with patch("smartcap.stt.WhisperModel", fake_cls):
                stt = STTManager(settings, session, connectivity)
                self.assertTrue(stt.is_offline_stt_available())
                self.assertEqual(stt.transcribe(wav_path), "read that sign")

            _, kwargs = fake_cls.call_args
            self.assertTrue(kwargs["local_files_only"])

    def test_consistent_offline_tts_policy_bypasses_mixed_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            settings = Settings(
                project_dir=tmp_path,
                tts_cache_dir=tmp_path / "tts_cache",
                tts_provider="groq",
                offline_tts_policy="consistent_local",
            )
            session = MagicMock(spec=requests.Session)
            stop_event = threading.Event()
            connectivity = ConnectivityManager(settings, session, stop_event)
            connectivity.internet_online.clear()

            audio = AudioManager(settings, session, connectivity, stop_event)
            settings.ensure_dirs()
            audio.groq_tts_cache_path("Hello world").write_bytes(b"cached-wav")

            audio.play_audio_file = MagicMock(return_value=True)
            audio.speak_espeak = MagicMock(return_value=True)

            audio.speak_blocking("Hello world", pause_after=0)
            audio.play_audio_file.assert_not_called()
            audio.speak_espeak.assert_called_once_with("Hello world")

            # Switching policy to cache_first uses cached file offline.
            settings.offline_tts_policy = "cache_first"
            audio.speak_espeak.reset_mock()
            audio.speak_blocking("Hello world", pause_after=0)
            audio.play_audio_file.assert_called_once()
            audio.speak_espeak.assert_not_called()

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
            connectivity = ConnectivityManager(settings, session, stop_event)
            audio = AudioManager(settings, session, connectivity, stop_event)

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


if __name__ == "__main__":
    unittest.main()
