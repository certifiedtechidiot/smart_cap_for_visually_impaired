#!/usr/bin/env python3
"""Quick helper script to detect which Raspberry Pi GPIO pin the SmartCap button uses."""

from __future__ import annotations

import argparse
from pathlib import Path

from smartcap.gpio_finder import run_pin_finder_cli


def main() -> int:
    parser = argparse.ArgumentParser(description="Detect SmartCap GPIO button pin.")
    parser.add_argument(
        "--timeout",
        type=float,
        default=30.0,
        help="Seconds to wait for a button press (default: 30).",
    )
    parser.add_argument(
        "--save",
        action="store_true",
        help="Automatically save detected BUTTON_PIN/BUTTON_PINS into .env.",
    )
    args = parser.parse_args()

    env_path = Path(__file__).resolve().parent / ".env" if args.save else None
    return run_pin_finder_cli(timeout_seconds=args.timeout, save_env_path=env_path)


if __name__ == "__main__":
    raise SystemExit(main())
