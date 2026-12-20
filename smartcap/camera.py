"""Camera capture, resizing, encoding, and output retention helpers."""

from __future__ import annotations

import base64
import shutil
import sys
import time
from pathlib import Path
from typing import Callable, Optional

import cv2
import numpy as np

from smartcap.config import Settings
from smartcap.logger import log, timestamp


class CameraManager:
    """Handles camera capture across Raspberry Pi V4L2, desktop webcams, and mock inputs."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def _open_capture(self) -> Optional[cv2.VideoCapture]:
        backend = self.settings.camera_backend
        index = self.settings.camera_index

        log("Opening camera.")
        cam = None

        use_v4l2 = backend == "v4l2" or (backend == "auto" and sys.platform.startswith("linux"))
        if use_v4l2:
            try:
                cam = cv2.VideoCapture(index, cv2.CAP_V4L2)
            except Exception:
                cam = None

        if cam is None or not cam.isOpened():
            if cam is not None:
                cam.release()
            try:
                cam = cv2.VideoCapture(index)
            except Exception:
                cam = None

        if cam is None or not cam.isOpened():
            log("Camera failed to open.")
            if cam is not None:
                cam.release()
            return None

        cam.set(cv2.CAP_PROP_FRAME_WIDTH, self.settings.camera_width)
        cam.set(cv2.CAP_PROP_FRAME_HEIGHT, self.settings.camera_height)
        cam.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        return cam

    def _capture_mock_image(self, target_path: Path) -> Optional[Path]:
        mock_src = Path(self.settings.mock_image_path) if self.settings.mock_image_path else None
        if mock_src and mock_src.exists():
            shutil.copy2(mock_src, target_path)
            log(f"Mock camera copied image: {target_path}")
            return target_path

        width = max(320, self.settings.camera_width)
        height = max(240, self.settings.camera_height)
        frame = np.full((height, width, 3), 235, dtype=np.uint8)
        cv2.rectangle(frame, (40, 40), (width - 40, height - 40), (40, 90, 180), 4)
        cv2.putText(
            frame,
            "SMARTCAP TEST FRAME",
            (60, height // 2),
            cv2.FONT_HERSHEY_SIMPLEX,
            1.1,
            (20, 20, 20),
            2,
            cv2.LINE_AA,
        )
        cv2.imwrite(str(target_path), frame)
        log(f"Mock camera generated synthetic frame: {target_path}")
        return target_path

    def _prune_old_outputs(self) -> None:
        limit = self.settings.max_saved_files
        if limit <= 0:
            return

        output_dir = self.settings.resolve_path(self.settings.output_dir)
        if not output_dir.exists():
            return

        files = sorted(
            (p for p in output_dir.iterdir() if p.is_file()),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        for stale in files[limit:]:
            try:
                stale.unlink()
            except OSError:
                pass

    def capture_image(self, on_captured: Optional[Callable[[], None]] = None) -> Optional[Path]:
        """Capture a single frame and save it to output_dir."""
        self.settings.ensure_dirs()
        output_dir = self.settings.resolve_path(self.settings.output_dir)
        image_path = output_dir / f"image_{timestamp()}_{int(time.time() * 1000) % 1000:03d}.jpg"

        if self.settings.camera_backend == "mock":
            saved = self._capture_mock_image(image_path)
            if saved is not None:
                if on_captured is not None:
                    on_captured()
                self._prune_old_outputs()
            return saved

        cam = self._open_capture()
        if cam is None:
            return None

        try:
            frame = None
            ret = False
            for _ in range(max(0, self.settings.camera_warmup_frames)):
                ret, frame = cam.read()
                time.sleep(self.settings.camera_warmup_delay)

            ret, frame = cam.read()
            if not ret or frame is None:
                log("Failed to capture frame.")
                return None

            cv2.imwrite(str(image_path), frame)
            log(f"Image saved: {image_path}")
            if on_captured is not None:
                on_captured()
            self._prune_old_outputs()
            return image_path
        finally:
            cam.release()
            log("Camera released.")

    @staticmethod
    def resize_keep_aspect(image: np.ndarray, max_width: int) -> np.ndarray:
        """Downscale an image while preserving aspect ratio."""
        height, width = image.shape[:2]
        if width <= max_width or max_width <= 0:
            return image

        scale = max_width / float(width)
        new_height = max(1, int(height * scale))
        return cv2.resize(image, (max_width, new_height), interpolation=cv2.INTER_AREA)

    def compress_image_for_ai(self, original_path: Path, max_width: Optional[int] = None) -> Optional[Path]:
        """Resize and JPEG-compress an image for online or offline VLM inference."""
        self.settings.ensure_dirs()
        original_path = Path(original_path)
        image = cv2.imread(str(original_path))
        if image is None:
            log(f"Could not read image for compression: {original_path}")
            return None

        target_width = self.settings.image_max_width if max_width is None else int(max_width)
        resized = self.resize_keep_aspect(image, target_width)
        output_dir = self.settings.resolve_path(self.settings.output_dir)
        compressed_path = (
            output_dir / f"ai_{target_width}_{timestamp()}_{int(time.time() * 1000) % 1000:03d}.jpg"
        )

        cv2.imwrite(
            str(compressed_path),
            resized,
            [int(cv2.IMWRITE_JPEG_QUALITY), self.settings.jpeg_quality],
        )
        log(f"Compressed image saved ({target_width}px max): {compressed_path}")
        return compressed_path

    @staticmethod
    def encode_image_base64(image_path: Path) -> str:
        """Return base64-encoded bytes for a JPEG image."""
        return base64.b64encode(Path(image_path).read_bytes()).decode("utf-8")
