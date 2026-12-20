#!/usr/bin/env python3
"""SmartCap entrypoint for Raspberry Pi and local mock/keyboard testing."""

from __future__ import annotations

import argparse
import sys
from typing import Sequence

from smartcap.config import load_settings
from smartcap.controller import SmartCapController
from smartcap.gpio_finder import run_pin_finder_cli


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="SmartCap - Hybrid online/offline wearable assistive vision system"
    )
    parser.add_argument(
        "--mock-gpio",
        action="store_true",
        help="Force keyboard/mock GPIO input mode (great for Windows/desktop testing).",
    )
    parser.add_argument(
        "--mock-camera",
        action="store_true",
        help="Use synthetic/mock camera frames instead of hardware video capture.",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Start with simulated offline mode enabled.",
    )
    parser.add_argument(
        "--precache-prompts",
        action="store_true",
        help="Pre-cache static UI prompts via online TTS and exit.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Print startup diagnostics and exit without starting GPIO or workers.",
    )
    parser.add_argument(
        "--find-button",
        action="store_true",
        help="Scan Raspberry Pi GPIO pins to identify which pin your button is wired to.",
    )
    parser.add_argument(
        "--save-pin",
        action="store_true",
        help="With --find-button, save the detected pin to .env automatically.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    settings = load_settings()

    if args.find_button:
        env_path = settings.project_dir / ".env" if args.save_pin else None
        return run_pin_finder_cli(save_env_path=env_path)

    if args.mock_gpio:
        settings.gpio_mode = "mock"
    if args.mock_camera:
        settings.camera_backend = "mock"

    controller = SmartCapController(settings=settings)
    if args.offline:
        controller.connectivity.set_simulated_offline(True)

    if args.check:
        controller.print_startup_info()
        return 0

    if args.precache_prompts:
        controller.print_startup_info()
        if not controller.connectivity.probe_once():
            print("Cannot pre-cache prompts while offline.", file=sys.stderr)
            return 1
        count = controller.audio.precache_static_prompts()
        print(f"Pre-cached {count} static prompts into {settings.tts_cache_dir}.")
        return 0

    return controller.run()


if __name__ == "__main__":
    raise SystemExit(main())
