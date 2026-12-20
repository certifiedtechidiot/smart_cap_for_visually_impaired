"""Interactive Raspberry Pi GPIO button/touch-sensor pin detector."""

from __future__ import annotations

import subprocess
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from smartcap.logger import log

try:
    import RPi.GPIO as _DEFAULT_GPIO
except Exception:
    _DEFAULT_GPIO = None

# Safe general-purpose BCM pins mapped to 40-pin Raspberry Pi physical header pin numbers.
# Excludes BCM 0/1 (HAT EEPROM), BCM 2/3 (hardwired I2C pull-ups), and BCM 14/15 (UART console).
BCM_TO_PHYSICAL_PIN: Dict[int, int] = {
    4: 7,
    5: 29,
    6: 31,
    7: 26,   # Physical pin 26 (SPI0 CE1)
    8: 24,
    9: 21,
    10: 19,
    11: 23,
    12: 32,
    13: 33,
    16: 36,
    17: 11,
    18: 12,
    19: 35,
    20: 38,
    21: 40,
    22: 15,
    23: 16,
    24: 18,
    25: 22,
    26: 37,
    27: 13,
}

DEFAULT_SCAN_PINS: Tuple[int, ...] = (
    26,
    27,
    17,
    7,
    4,
    5,
    6,
    8,
    9,
    10,
    11,
    12,
    13,
    16,
    18,
    19,
    20,
    21,
    22,
    23,
    24,
    25,
)


def _speak_brief(text: str) -> None:
    for cmd in (["espeak-ng", "-s", "155", text], ["espeak", "-s", "155", text]):
        try:
            res = subprocess.run(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
            if res.returncode == 0:
                return
        except FileNotFoundError:
            continue
        except Exception:
            return


def save_detected_pin_to_env(env_path: Path, bcm_pin: int, active_low: bool) -> None:
    """Update or append BUTTON_PIN, BUTTON_PINS, and BUTTON_ACTIVE_LOW in a .env file."""
    env_path = Path(env_path)
    existing = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
    managed = ("BUTTON_PIN=", "BUTTON_PINS=", "BUTTON_ACTIVE_LOW=")
    filtered = [line for line in existing if not line.startswith(managed)]
    filtered.extend(
        [
            f"BUTTON_PIN={bcm_pin}",
            f"BUTTON_PINS={bcm_pin}",
            f"BUTTON_ACTIVE_LOW={'true' if active_low else 'false'}",
        ]
    )
    env_path.write_text("\n".join(filtered) + "\n", encoding="utf-8")


def detect_button_pin(
    gpio_module: Any = None,
    pins: Optional[Sequence[int]] = None,
    timeout_seconds: float = 30.0,
    settle_seconds: float = 0.004,
    confirm_delay_seconds: float = 0.02,
    speak_result: bool = True,
) -> Optional[Tuple[int, bool]]:
    """
    Scan Raspberry Pi GPIO pins to detect which BCM pin a button or touch sensor is wired to.

    Tests both active-HIGH (PUD_DOWN -> reads 1 when pressed) and active-LOW (PUD_UP -> reads 0
    when pressed). Returns (bcm_pin, active_low) on detection, or None on timeout/unavailable GPIO.
    """
    gpio = gpio_module if gpio_module is not None else _DEFAULT_GPIO
    if gpio is None:
        log("RPi.GPIO is not available on this machine. Run --find-button on your Raspberry Pi.")
        return None

    scan_pins: List[int] = [int(p) for p in (pins or DEFAULT_SCAN_PINS)]
    gpio.setwarnings(False)
    gpio.setmode(gpio.BCM)

    def _read_all_with_pull(pull_mode: int) -> Dict[int, int]:
        active: List[int] = []
        for pin in scan_pins:
            try:
                gpio.setup(pin, gpio.IN, pull_up_down=pull_mode)
                active.append(pin)
            except Exception as exc:
                log(f"Skipping busy/unavailable BCM {pin}: {exc}")
        if settle_seconds > 0:
            time.sleep(settle_seconds)
        readings: Dict[int, int] = {}
        for pin in active:
            try:
                readings[pin] = int(gpio.input(pin))
            except Exception:
                pass
        return readings

    print("\n=== SmartCap GPIO Button Pin Finder ===")
    print("Note: Stop smartcap.service first if running (sudo systemctl stop smartcap).")
    print(f"Scanning BCM pins: {', '.join(str(p) for p in scan_pins)}")
    print("1) Keep your hands OFF the button for 1 second while capturing baseline...")

    base_down = _read_all_with_pull(gpio.PUD_DOWN)
    base_up = _read_all_with_pull(gpio.PUD_UP)

    high_at_rest = [pin for pin, val in base_down.items() if val == 1]
    if high_at_rest:
        print(f"   Note: Pins already HIGH at rest (PUD_DOWN=1): {high_at_rest}")

    print("2) Now PRESS and HOLD (or tap) your button/touch sensor...\n", flush=True)
    if speak_result:
        _speak_brief("Press your button now to detect the pin.")

    deadline = time.time() + max(1.0, timeout_seconds)
    try:
        while time.time() < deadline:
            # Pass A: Check active-HIGH transitions (0 -> 1 with PUD_DOWN)
            cur_down = _read_all_with_pull(gpio.PUD_DOWN)
            for pin, val in cur_down.items():
                if base_down.get(pin, 0) == 0 and val == 1:
                    if confirm_delay_seconds > 0:
                        time.sleep(confirm_delay_seconds)
                    if int(gpio.input(pin)) == 1:
                        return pin, False
                if base_down.get(pin, 0) == 1 and val == 0:
                    if confirm_delay_seconds > 0:
                        time.sleep(confirm_delay_seconds)
                    if int(gpio.input(pin)) == 0:
                        # Resting HIGH -> LOW on press (inverted active-LOW sensor)
                        return pin, True

            # Pass B: Check active-LOW transitions (1 -> 0 with PUD_UP)
            cur_up = _read_all_with_pull(gpio.PUD_UP)
            for pin, val in cur_up.items():
                if base_up.get(pin, 1) == 1 and val == 0:
                    if confirm_delay_seconds > 0:
                        time.sleep(confirm_delay_seconds)
                    if int(gpio.input(pin)) == 0:
                        return pin, True

            time.sleep(0.02)
    finally:
        try:
            gpio.cleanup()
        except Exception:
            pass

    print("Timed out waiting for a button press. Check wiring (VCC/GND/OUT) and try again.")
    return None


def run_pin_finder_cli(
    timeout_seconds: float = 30.0,
    save_env_path: Optional[Path] = None,
) -> int:
    """Interactive CLI entrypoint for detecting and optionally saving the button pin."""
    result = detect_button_pin(timeout_seconds=timeout_seconds)
    if result is None:
        return 1

    bcm_pin, active_low = result
    phys = BCM_TO_PHYSICAL_PIN.get(bcm_pin)
    phys_str = str(phys) if phys is not None else "unknown"
    polarity = "active-LOW (PUD_UP)" if active_low else "active-HIGH (PUD_DOWN)"

    print("\n==================================================")
    print("BUTTON DETECTED!")
    print(f"  BCM Pin      : {bcm_pin}")
    print(f"  Physical Pin : {phys_str}")
    print(f"  Polarity     : {polarity}")
    print(
        f"  .env config  : BUTTON_PIN={bcm_pin}  BUTTON_PINS={bcm_pin}  "
        f"BUTTON_ACTIVE_LOW={'true' if active_low else 'false'}"
    )
    print("==================================================\n", flush=True)

    _speak_brief(f"Button detected on GPIO {bcm_pin}")

    if save_env_path is not None:
        save_detected_pin_to_env(save_env_path, bcm_pin, active_low)
        print(f"Saved detected pin settings to {save_env_path}")

    return 0
