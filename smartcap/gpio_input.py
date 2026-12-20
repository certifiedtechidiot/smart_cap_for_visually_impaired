"""GPIO button driver with edge detection, polling fallback, and Windows/local mock keyboard mode."""

from __future__ import annotations

import sys
import threading
import time
from typing import Callable, Optional

from smartcap.config import Settings
from smartcap.logger import log

try:
    import RPi.GPIO as GPIO
except Exception:
    GPIO = None


class ButtonDriver:
    """Common interface for hardware GPIO and mock/keyboard button input."""

    def start(self) -> bool:
        raise NotImplementedError

    def cleanup(self) -> None:
        pass


class RPiButtonDriver(ButtonDriver):
    """Raspberry Pi GPIO driver using edge detection with automatic polling fallback."""

    def __init__(
        self,
        settings: Settings,
        stop_event: threading.Event,
        on_press: Callable[[], None],
        on_release: Callable[[], None],
    ) -> None:
        self.settings = settings
        self.stop_event = stop_event
        self.on_press = on_press
        self.on_release = on_release
        self._active_level = 0 if settings.button_active_low else 1

    def _is_pressed_raw(self, raw_value: int) -> bool:
        return int(raw_value) == self._active_level

    def _gpio_callback(self, _channel: int) -> None:
        if GPIO is None:
            return
        try:
            raw = GPIO.input(self.settings.button_pin)
            if self._is_pressed_raw(raw):
                self.on_press()
            else:
                self.on_release()
        except Exception as error:
            log(f"GPIO callback error: {error}")

    def _poll_loop(self) -> None:
        log(f"GPIO polling fallback active on BCM {self.settings.button_pin}.")
        try:
            last_raw = GPIO.input(self.settings.button_pin)
            stable_raw = last_raw
            last_change = time.time()
        except Exception as error:
            log(f"GPIO polling could not read pin: {error}")
            return

        debounce_seconds = max(self.settings.debounce_ms / 1000.0, 0.05)

        while not self.stop_event.is_set():
            try:
                raw = GPIO.input(self.settings.button_pin)
            except Exception as error:
                log(f"GPIO polling read error: {error}")
                time.sleep(0.2)
                continue

            now = time.time()
            if raw != last_raw:
                last_raw = raw
                last_change = now

            if raw != stable_raw and now - last_change >= debounce_seconds:
                stable_raw = raw
                if self._is_pressed_raw(stable_raw):
                    self.on_press()
                else:
                    self.on_release()

            time.sleep(0.02)

    def start(self) -> bool:
        if GPIO is None:
            return False

        pull_mode = GPIO.PUD_UP if self.settings.button_active_low else GPIO.PUD_DOWN
        try:
            GPIO.setwarnings(False)
            GPIO.setmode(GPIO.BCM)
            try:
                GPIO.remove_event_detect(self.settings.button_pin)
            except Exception:
                pass
            GPIO.setup(self.settings.button_pin, GPIO.IN, pull_up_down=pull_mode)
        except Exception as error:
            log(f"GPIO setup failed on BCM {self.settings.button_pin}: {error}")
            return False

        try:
            GPIO.add_event_detect(
                self.settings.button_pin,
                GPIO.BOTH,
                callback=self._gpio_callback,
                bouncetime=self.settings.debounce_ms,
            )
            log(
                f"GPIO button ready on BCM {self.settings.button_pin} using edge detection "
                f"(active_low={self.settings.button_active_low})."
            )
            return True
        except Exception as error:
            log(f"GPIO edge detection unavailable ({error}); starting polling fallback.")
            threading.Thread(target=self._poll_loop, daemon=True).start()
            return True

    def cleanup(self) -> None:
        if GPIO is None:
            return
        try:
            GPIO.cleanup()
        except Exception:
            pass


class MockKeyboardButtonDriver(ButtonDriver):
    """
    Software/keyboard button simulator used when RPi.GPIO is unavailable (Windows/macOS/CI)
    or when GPIO_MODE=mock is selected.
    """

    def __init__(
        self,
        settings: Settings,
        stop_event: threading.Event,
        on_press: Callable[[], None],
        on_release: Callable[[], None],
        on_toggle_offline: Optional[Callable[[], None]] = None,
        on_quit: Optional[Callable[[], None]] = None,
        interactive: bool = True,
    ) -> None:
        self.settings = settings
        self.stop_event = stop_event
        self.on_press = on_press
        self.on_release = on_release
        self.on_toggle_offline = on_toggle_offline
        self.on_quit = on_quit
        self.interactive = interactive

    def press(self) -> None:
        self.on_press()

    def release(self) -> None:
        self.on_release()

    def tap(self, duration: float = 0.05) -> None:
        self.on_press()
        time.sleep(max(0.01, duration))
        self.on_release()

    def hold(self, duration: Optional[float] = None) -> None:
        hold_time = (
            duration if duration is not None else self.settings.long_hold_seconds + 0.15
        )
        self.on_press()
        time.sleep(max(0.05, hold_time))
        self.on_release()

    def _keyboard_loop(self) -> None:
        log(
            "Mock/Keyboard GPIO active: "
            "[t/Enter]=tap, [h]=hold, [p]=press, [r]=release, [o]=toggle offline, [q]=quit"
        )
        while not self.stop_event.is_set():
            try:
                line = sys.stdin.readline()
            except Exception:
                break

            if not line:
                # EOF reached
                break

            cmd = line.strip().lower()
            if cmd in ("", "t", "tap"):
                self.tap()
            elif cmd in ("h", "hold"):
                self.hold()
            elif cmd in ("p", "press"):
                self.press()
            elif cmd in ("r", "release"):
                self.release()
            elif cmd in ("o", "offline"):
                if self.on_toggle_offline is not None:
                    self.on_toggle_offline()
            elif cmd in ("q", "quit", "exit"):
                if self.on_quit is not None:
                    self.on_quit()
                self.stop_event.set()
                break

    def start(self) -> bool:
        log("Starting Mock/Keyboard GPIO mode (RPi.GPIO unavailable or mock mode selected).")
        if self.interactive and sys.stdin is not None and sys.stdin.isatty():
            threading.Thread(target=self._keyboard_loop, daemon=True).start()
        return True


def create_button_driver(
    settings: Settings,
    stop_event: threading.Event,
    on_press: Callable[[], None],
    on_release: Callable[[], None],
    on_toggle_offline: Optional[Callable[[], None]] = None,
    on_quit: Optional[Callable[[], None]] = None,
    interactive: bool = True,
) -> ButtonDriver:
    """Create RPiButtonDriver when available, or MockKeyboardButtonDriver otherwise."""
    if settings.gpio_mode == "mock" or GPIO is None:
        return MockKeyboardButtonDriver(
            settings=settings,
            stop_event=stop_event,
            on_press=on_press,
            on_release=on_release,
            on_toggle_offline=on_toggle_offline,
            on_quit=on_quit,
            interactive=interactive,
        )

    return RPiButtonDriver(
        settings=settings,
        stop_event=stop_event,
        on_press=on_press,
        on_release=on_release,
    )
