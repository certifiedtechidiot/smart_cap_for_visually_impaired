"""Local-first OCR using pytesseract with tesseract CLI fallback."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Optional

import cv2

from smartcap.logger import log


def extract_text_local(image_path: Path, timeout_seconds: float = 8.0) -> Optional[str]:
    """
    Extract clear English text locally using pytesseract first, then tesseract CLI.
    """
    image_path = Path(image_path)
    if not image_path.exists():
        log(f"OCR skipped: image missing at {image_path}")
        return None

    # 1) Try pytesseract with grayscale preprocessing.
    try:
        import pytesseract

        image = cv2.imread(str(image_path))
        if image is not None:
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
            text = pytesseract.image_to_string(gray).strip()
            if text:
                log("FALLBACK USED: local OCR via pytesseract.")
                return " ".join(text.split())[:600]
    except ImportError:
        log("pytesseract not installed; trying tesseract CLI.")
    except Exception as error:
        log(f"pytesseract OCR failed: {error}")

    # 2) Fall back to direct tesseract CLI execution (shell=False).
    try:
        result = subprocess.run(
            ["tesseract", str(image_path), "stdout", "-l", "eng"],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout_seconds,
            check=False,
        )
        text = (result.stdout or "").strip()
        if result.returncode == 0 and text:
            log("FALLBACK USED: local OCR via tesseract CLI.")
            return " ".join(text.split())[:600]
        if result.stderr and result.stderr.strip():
            log(f"tesseract stderr: {result.stderr.strip()[:300]}")
    except FileNotFoundError:
        log("tesseract CLI not installed.")
    except subprocess.TimeoutExpired:
        log("Local OCR timed out.")
    except Exception as error:
        log(f"tesseract CLI OCR failed: {error}")

    return None
