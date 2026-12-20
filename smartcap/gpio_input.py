"""GPIO button driver with multi-pin support, edge/polling fallback, and desktop mock mode."""

from __future__ import annotations

import sys
import threading
import time
from typing import Callable, Dict, Optional, Tuple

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
    """Raspberry Pi GPIO driver supporting one or more BCM pins with edge + polling fallback."""

    def __init__(
        self,
        settings: Settings,
        stop_event: threading.Event,
        on_press: Callable[[], None],
        on_release: Callable[[], None],
        gpio_module=None,
    ) -> None:
        self.settings = settings
        self.stop_event = stop_event
        self.on_press = on_press
        self.on_release = on_release
        self._gpio = gpio_module if gpio_module is not None else GPIO
        self._pins: Tuple[int, ...] = settings.resolved_button_pins()
        self._active_level = 0 if settings.button_active_low else 1
        self._lock = threading.Lock()
        self._active_pin: Optional[int] = None

    def _is_pressed_raw(self, raw_value: int) -> bool:
        return int(raw_value) == self._active_level

    def _handle_pin_level(self, pin: int, raw_value: int) -> None:
        pressed = self._is_pressed_raw(raw_value)
        should_press = False
        should_release = False

        with self._lock:
            if pressed:
                if self._active_pin is None:
                    self._active_pin = pin
                    should_press = True
            else:
                if self._active_pin == pin:
                    self._active_pin = None
                    should_release = True

        if should_press:
            log(f"Button pressed on BCM {pin}")
            self.on_press()
        elif should_release:
            log(f"Button released on BCM {pin}")
            self.on_release()

    def _gpio_callback(self, channel: int) -> None:
        if self._gpio is None:
            return
        try:
            raw = self._gpio.input(channel)
            self._handle_pin_level(channel, raw)
        except Exception as error:
            log(f"GPIO callback error on BCM {channel}: {error}")

    def _poll_loop(
        self,
        pins_to_poll: Tuple[int, ...],
        ready_event: Optional[threading.Event] = None,
    ) -> None:
        log(f"GPIO polling fallback active on BCM {pins_to_poll}.")
        last_raw: Dict[int, int] = {}
        stable_raw: Dict[int, int] = {}
        last_change: Dict[int, float] = {}
        now = time.time()

        for pin in pins_to_poll:
            try:
                val = int(self._gpio.input(pin))
            except Exception as error:
                log(f"GPIO polling could not read BCM {pin}: {error}")
                val = 1 - self._active_level
            last_raw[pin] = val
            stable_raw[pin] = val
            last_change[pin] = now

        if ready_event is not None:
            ready_event.set()

        debounce_seconds = max(self.settings.debounce_ms / 1000.0, 0.05)

        while not self.stop_event.is_set():
            now = time.time()
            for pin in pins_to_poll:
                try:
                    raw = int(self._gpio.input(pin))
                except Exception as error:
                    log(f"GPIO polling read error on BCM {pin}: {error}")
                    continue

                if raw != last_raw[pin]:
                    last_raw[pin] = raw
                    last_change[pin] = now

                if raw != stable_raw[pin] and now - last_change[pin] >= debounce_seconds:
                    stable_raw[pin] = raw
                    self._handle_pin_level(pin, stable_raw[pin])

            time.sleep(0.02)

    def start(self) -> bool:
        if self._gpio is None:
            return False

        pull_mode = self._gpio.PUD_UP if self.settings.button_active_low else self._gpio.PUD_DOWN
        try:
            self._gpio.setwarnings(False)
            self._gpio.setmode(self._gpio.BCM)
        except Exception as error:
            log(f"GPIO initialization failed: {error}")
            return False

        ready_pins = []
        poll_pins = []

        for pin in self._pins:
            try:
                try:
                    self._gpio.remove_event_detect(pin)
                except Exception:
                    pass
                self._gpio.setup(pin, self._gpio.IN, pull_up_down=pull_mode)
                ready_pins.append(pin)
            except Exception as error:
                log(f"GPIO setup failed on BCM {pin}: {error}")

        if not ready_pins:
            return False

        for pin in ready_pins:
            try:
                self._gpio.add_event_detect(
                    pin,
                    self._gpio.BOTH,
                    callback=self._gpio_callback,
                    bouncetime=self.settings.debounce_ms,
                )
                log(
                    f"GPIO button ready on BCM {pin} using edge detection "
                    f"(active_low={self.settings.button_active_low})."
                )
            except Exception as error:
                log(f"GPIO edge detection unavailable on BCM {pin} ({error}); using polling fallback.")
                poll_pins.append(pin)

        if poll_pins:
            ready_event = threading.Event()
            threading.Thread(
                target=self._poll_loop,
                args=(tuple(poll_pins), ready_event),
                daemon=True,
            ).start()
            ready_event.wait(timeout=1.0)

        return True

    def cleanup(self) -> None:
        if self._gpio is None:
            return
        try:
            self._gpio.cleanup()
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
        hold_time = duration if duration is not None else self.settings.long_hold_seconds + 0.15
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
