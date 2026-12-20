"""Tests for offline VLM server/CLI safety, output cleanup, and local OCR fallback."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import requests

from smartcap.config import Settings
from smartcap.connectivity import ConnectivityManager
from smartcap.ocr import extract_text_local
from smartcap.vision_offline import (
    OfflineVLMManager,
    clean_vlm_output,
    enforce_offline_answer_limit,
)


class TestOfflineVLMAndOCR(unittest.TestCase):
    def test_cold_cli_uses_safe_argv_without_shell_true(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            img = tmp_path / "scene.jpg"
            img.write_bytes(b"jpg")

            settings = Settings(
                project_dir=tmp_path,
                offline_vlm_cmd=(
                    "/opt/llama/llama-mtmd-cli -hf org/SmolVLM --offline "
                    "--image {image} -p {prompt} -n 24"
                ),
            )
            session = MagicMock(spec=requests.Session)
            stop_event = threading.Event()
            connectivity = ConnectivityManager(settings, session, stop_event)
            vlm = OfflineVLMManager(settings, session, connectivity, stop_event)

            evil_prompt = "Describe; rm -rf / && echo pwned"
            argv = vlm.build_cold_cli_argv(img, evil_prompt, "Scene Describer")
            self.assertEqual(argv[0], "/opt/llama/llama-mtmd-cli")
            self.assertIn(evil_prompt, argv)
            self.assertIn(str(img), argv)

            completed = MagicMock()
            completed.returncode = 0
            completed.stdout = "assistant: A closed wooden door ahead."
            completed.stderr = ""

            with patch("smartcap.vision_offline.subprocess.run", return_value=completed) as mock_run:
                answer = vlm._run_cold_cli(img, evil_prompt, "Scene Describer")

            self.assertEqual(answer, "A closed wooden door ahead.")
            _, kwargs = mock_run.call_args
            self.assertIs(kwargs["shell"], False)

    def test_build_server_argv_auto_derives_from_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bin_dir = Path(tmp) / "bin"
            bin_dir.mkdir()
            cli_bin = bin_dir / "llama-mtmd-cli"
            srv_bin = bin_dir / "llama-server"
            cli_bin.write_text("", encoding="utf-8")
            srv_bin.write_text("", encoding="utf-8")

            settings = Settings(
                project_dir=Path(tmp),
                offline_vlm_cmd=(
                    f"{cli_bin} -hf ggml-org/SmolVLM-256M-Instruct-GGUF:Q8_0 "
                    "--offline --image {image} -p {prompt} -t 4 -c 2048 -n 45 --log-disable"
                ),
                offline_vlm_server_host="127.0.0.1",
                offline_vlm_server_port=8091,
            )
            session = MagicMock(spec=requests.Session)
            stop_event = threading.Event()
            vlm = OfflineVLMManager(
                settings, session, ConnectivityManager(settings, session, stop_event), stop_event
            )

            argv = vlm.build_server_argv()
            self.assertEqual(argv[0], str(srv_bin))
            self.assertNotIn("--image", argv)
            self.assertNotIn("-p", argv)
            self.assertNotIn("-n", argv)
            self.assertNotIn("--offline", argv)
            self.assertNotIn("--log-disable", argv)
            self.assertIn("--host", argv)
            self.assertIn("--port", argv)

    def test_clean_and_limit_vlm_output(self) -> None:
        raw = (
            "\x1b[32mllama_model_loader: loaded meta\x1b[0m\n"
            "clip_image_encode: 45 ms\n"
            "<|im_start|>assistant\n"
            "The image shows a blue backpack on the chair next to a brown desk. Extra second sentence."
        )
        cleaned = clean_vlm_output(raw)
        limited = enforce_offline_answer_limit(cleaned, "Scene Describer")
        self.assertEqual(limited, "A blue backpack on the chair next to a brown desk.")

        obj_limited = enforce_offline_answer_limit(
            "One two three four five six seven eight nine ten eleven twelve thirteen fourteen",
            "Object Detector",
        )
        self.assertLessEqual(len(obj_limited.split()), 12)
        self.assertTrue(obj_limited.endswith("."))

    def test_ocr_falls_back_to_tesseract_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            img = Path(tmp) / "sign.jpg"
            img.write_bytes(b"fake")

            cli_res = MagicMock()
            cli_res.returncode = 0
            cli_res.stdout = "EXIT\nONLY"
            cli_res.stderr = ""

            with patch.dict(sys.modules, {"pytesseract": None}):
                with patch("smartcap.ocr.subprocess.run", return_value=cli_res) as mock_run:
                    text = extract_text_local(img)

            self.assertEqual(text, "EXIT ONLY")
            args, _ = mock_run.call_args
            self.assertEqual(args[0][:2], ["tesseract", str(img)])


if __name__ == "__main__":
    unittest.main()
