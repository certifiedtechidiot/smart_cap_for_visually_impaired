"""Tests for GPIO pin finder, multi-pin button input (26/27/17), and STANDBY wake-on-button."""

from __future__ import annotations

import tempfile
import threading
import time
import unittest
from pathlib import Path

from smartcap.config import Settings
from smartcap.controller import SmartCapController
from smartcap.gpio_finder import detect_button_pin, save_detected_pin_to_env
from smartcap.gpio_input import RPiButtonDriver


class FakeGPIO:
    """Simulated RPi.GPIO module for testing pin discovery and multi-pin drivers."""

    BCM = 11
    IN = 1
    PUD_DOWN = 21
    PUD_UP = 22
    BOTH = 33

    def __init__(
        self,
        pressed_pins=None,
        active_low_pins=None,
        fail_edge_detect=False,
        trigger_after_reads=0,
    ) -> None:
        self.pressed_pins = set(pressed_pins or [])
        self.active_low_pins = set(active_low_pins or [])
        self.fail_edge_detect = fail_edge_detect
        self.trigger_after_reads = trigger_after_reads
        self.pulls = {}
        self.read_count = 0
        self.cleaned_up = False

    def setwarnings(self, _flag: bool) -> None:
        pass

    def setmode(self, _mode: int) -> None:
        pass

    def setup(self, pin: int, _direction: int, pull_up_down: int = 21) -> None:
        self.pulls[pin] = pull_up_down

    def remove_event_detect(self, _pin: int) -> None:
        pass

    def add_event_detect(self, _pin: int, _edge: int, callback=None, bouncetime=None) -> None:
        if self.fail_edge_detect:
            raise RuntimeError("Failed to add edge detection")

    def input(self, pin: int) -> int:
        self.read_count += 1
        active_now = self.read_count > self.trigger_after_reads

        if active_now and pin in self.pressed_pins:
            return 0 if pin in self.active_low_pins else 1

        # Unpressed pins follow internal pull resistor (floating) unless active-LOW idle
        pull = self.pulls.get(pin, self.PUD_DOWN)
        return 1 if pull == self.PUD_UP else 0

    def cleanup(self) -> None:
        self.cleaned_up = True


class TestGPIOFinderAndMultipin(unittest.TestCase):
    def test_detect_active_high_button_on_pin_26_and_27(self) -> None:
        for target_pin in (26, 27):
            # Trigger on pass after baseline capture (22 pins * 2 baseline reads = 44 reads)
            fake_gpio = FakeGPIO(pressed_pins={target_pin}, trigger_after_reads=46)
            result = detect_button_pin(
                gpio_module=fake_gpio,
                pins=(26, 27, 17, 7),
                timeout_seconds=2.0,
                settle_seconds=0.0,
                confirm_delay_seconds=0.0,
                speak_result=False,
            )
            self.assertEqual(result, (target_pin, False))
            self.assertTrue(fake_gpio.cleaned_up)

    def test_detect_active_low_button_on_pin_27(self) -> None:
        fake_gpio = FakeGPIO(
            pressed_pins={27},
            active_low_pins={27},
            trigger_after_reads=10,
        )
        result = detect_button_pin(
            gpio_module=fake_gpio,
            pins=(26, 27, 17),
            timeout_seconds=2.0,
            settle_seconds=0.0,
            confirm_delay_seconds=0.0,
            speak_result=False,
        )
        self.assertEqual(result, (27, True))

    def test_save_detected_pin_to_env_updates_existing_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / ".env"
            env_path.write_text(
                "BUTTON_PIN=17\nBUTTON_PINS=17,26,27\nAICREDITS_MODEL=google/gemini-flash-lite-latest\n",
                encoding="utf-8",
            )
            save_detected_pin_to_env(env_path, 26, active_low=False)
            content = env_path.read_text(encoding="utf-8")
            self.assertIn("BUTTON_PIN=26", content)
            self.assertIn("BUTTON_PINS=26", content)
            self.assertIn("BUTTON_ACTIVE_LOW=false", content)
            self.assertIn("AICREDITS_MODEL=google/gemini-flash-lite-latest", content)

    def test_multipin_rpi_driver_polling_fallback_triggers_on_pin_26_and_active_low_pin_27(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings = Settings(
                project_dir=Path(tmp),
                button_pin=17,
                button_pins=(26, 27, 17),
                button_active_low=False,
                debounce_ms=20,
            )
            stop_event = threading.Event()
            fake_gpio = FakeGPIO(fail_edge_detect=True)

            events = []
            driver = RPiButtonDriver(
                settings=settings,
                stop_event=stop_event,
                on_press=lambda: events.append("press"),
                on_release=lambda: events.append("release"),
                gpio_module=fake_gpio,
            )
            self.assertTrue(driver.start())
            try:
                fake_gpio.pressed_pins.add(26)
                time.sleep(0.15)
                fake_gpio.pressed_pins.discard(26)
                time.sleep(0.15)
            finally:
                stop_event.set()
                driver.cleanup()

            self.assertEqual(events, ["press", "release"])

            # Verify active-LOW (PUD_UP) on BCM 27
            settings_low = Settings(
                project_dir=Path(tmp),
                button_pin=27,
                button_pins=(27,),
                button_active_low=True,
                debounce_ms=20,
            )
            stop_low = threading.Event()
            fake_low = FakeGPIO(active_low_pins={27}, fail_edge_detect=True)
            events_low = []
            driver_low = RPiButtonDriver(
                settings=settings_low,
                stop_event=stop_low,
                on_press=lambda: events_low.append("press"),
                on_release=lambda: events_low.append("release"),
                gpio_module=fake_low,
            )
            self.assertTrue(driver_low.start())
            try:
                fake_low.pressed_pins.add(27)
                time.sleep(0.15)
                fake_low.pressed_pins.discard(27)
                time.sleep(0.15)
            finally:
                stop_low.set()
                driver_low.cleanup()

            self.assertEqual(events_low, ["press", "release"])

    def test_wait_for_wake_button_activates_immediately_on_press_without_skipping_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings = Settings(
                project_dir=Path(tmp),
                wait_for_wake_button=True,
                button_pin=27,
                button_pins=(27,),
                button_active_low=True,
            )
            controller = SmartCapController(settings)
            spoken = []
            controller.audio.speak = lambda text, pause_after=0.1: spoken.append(text)

            self.assertEqual(controller.device_state, "STANDBY")
            controller.handle_button_pressed()
            # Activates immediately on press without waiting for release
            self.assertEqual(controller.device_state, "MODE_SELECT")
            self.assertIn("SmartCap activated.", spoken)

            # Matching release must NOT cycle past mode 0 (Scene Describer)
            controller.handle_button_released()
            self.assertEqual(controller.current_mode_name(), "Scene Describer")

            # Subsequent normal tap DOES cycle mode
            controller.handle_button_pressed()
            controller.handle_button_released()
            self.assertEqual(controller.current_mode_name(), "Object Detector")


if __name__ == "__main__":
    unittest.main()
