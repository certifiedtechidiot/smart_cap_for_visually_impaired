"""Tests for the built-in Web Audio Relay server for phone/laptop speaker playback."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import requests

from smartcap.web_audio import WebAudioServer


class TestWebAudioServer(unittest.TestCase):
    def test_serves_html_status_audio_and_latest_image(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            clip = tmp_path / "reply.mp3"
            clip.write_bytes(b"ID3FAKEAUDIO")
            img = tmp_path / "frame.jpg"
            img.write_bytes(b"\xff\xd8\xff\xd9")

            server = WebAudioServer(host="127.0.0.1", port=0)
            self.assertTrue(server.start())
            base = f"http://127.0.0.1:{server.port}"
            try:
                server.set_status("READY", "Scene Describer")
                server.set_latest_image(img)
                seq = server.publish_speech("A wooden desk ahead.", clip)

                r_home = requests.get(f"{base}/", timeout=3)
                self.assertEqual(r_home.status_code, 200)
                self.assertIn("SmartCap Wireless Speaker", r_home.text)

                r_status = requests.get(f"{base}/status?since=0", timeout=3)
                self.assertEqual(r_status.status_code, 200)
                payload = r_status.json()
                self.assertEqual(payload["state"], "READY")
                self.assertEqual(payload["mode"], "Scene Describer")
                self.assertEqual(len(payload["events"]), 1)
                self.assertEqual(payload["events"][0]["seq"], seq)
                self.assertTrue(payload["events"][0]["has_audio"])

                r_audio = requests.get(f"{base}/audio/{seq}", timeout=3)
                self.assertEqual(r_audio.status_code, 200)
                self.assertEqual(r_audio.content, b"ID3FAKEAUDIO")

                r_img = requests.get(f"{base}/latest.jpg", timeout=3)
                self.assertEqual(r_img.status_code, 200)
                self.assertEqual(r_img.content, b"\xff\xd8\xff\xd9")
            finally:
                server.stop()


if __name__ == "__main__":
    unittest.main()
