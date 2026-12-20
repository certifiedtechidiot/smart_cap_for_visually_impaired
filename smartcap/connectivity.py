"""Background internet monitor, reactive probe, and offline flag handling."""

from __future__ import annotations

import threading
import time
from typing import Callable, Optional

import requests

from smartcap.config import Settings
from smartcap.http_utils import is_2xx
from smartcap.logger import log

TransitionCallback = Callable[[str, str], None]


class ConnectivityManager:
    """Monitors internet availability with hysteresis and force-offline flag support."""

    def __init__(
        self,
        settings: Settings,
        http_session: requests.Session,
        stop_event: threading.Event,
        on_offline: Optional[TransitionCallback] = None,
        on_online: Optional[TransitionCallback] = None,
    ) -> None:
        self.settings = settings
        self.http = http_session
        self.stop_event = stop_event
        self.on_offline = on_offline
        self.on_online = on_online

        self.internet_online = threading.Event()
        self.internet_online.set()
        self._lock = threading.Lock()
        self._simulated_offline = False

    def is_forced_offline(self) -> bool:
        """Return True if the temporary offline flag file or simulated toggle is active."""
        return self._simulated_offline or self.settings.fake_offline_flag.exists()

    def set_simulated_offline(self, offline: bool) -> None:
        """Toggle an in-memory offline override (useful for local interactive testing)."""
        self._simulated_offline = bool(offline)
        if offline:
            self._transition_to_offline(source="simulated_flag", context="manual_toggle")
        else:
            if self.probe_once(timeout=1.2):
                self._transition_to_online(source="simulated_flag", context="manual_toggle")

    def is_online_ready(self) -> bool:
        """Return True when internet is confirmed reachable and no offline flag is active."""
        return self.internet_online.is_set() and not self.is_forced_offline()

    def probe_once(self, timeout: Optional[float] = None) -> bool:
        """Perform a single lightweight connectivity check without following redirects."""
        if self.is_forced_offline():
            return False

        probe_timeout = self.settings.connectivity_check_timeout if timeout is None else timeout
        try:
            response = self.http.get(
                self.settings.connectivity_check_url,
                timeout=probe_timeout,
                allow_redirects=False,
                headers={"Cache-Control": "no-cache"},
            )
            return is_2xx(response.status_code)
        except Exception:
            return False

    def fast_recheck(self) -> bool:
        """Quickly verify connectivity after an online API request fails."""
        return self.probe_once(timeout=1.2)

    def _transition_to_offline(self, source: str, context: str) -> bool:
        """Clear online flag atomically and invoke on_offline once per transition."""
        with self._lock:
            was_online = self.internet_online.is_set()
            self.internet_online.clear()

        if was_online and self.on_offline is not None:
            self.on_offline(source, context)
        return was_online

    def _transition_to_online(self, source: str, context: str) -> bool:
        """Set online flag atomically and invoke on_online once per transition."""
        with self._lock:
            was_offline = not self.internet_online.is_set()
            if self.is_forced_offline():
                return False
            self.internet_online.set()

        if was_offline and self.on_online is not None:
            self.on_online(source, context)
        return was_offline

    def handle_online_failure(self, context: str) -> bool:
        """
        Check connectivity after an API network failure/timeout.

        Returns True if internet appears OK (transient/provider error),
        or False if offline is confirmed (and transitions state to offline).
        """
        if self.fast_recheck():
            log(f"{context}: API request failed but connectivity probe succeeded.")
            return True

        log(f"{context}: offline confirmed after API failure/timeout.")
        self._transition_to_offline(source="request", context=context)
        return False

    def initial_probe(self) -> bool:
        """Run an immediate probe during startup before entering the main loop."""
        ok = self.probe_once(timeout=1.2)
        if not ok:
            self._transition_to_offline(source="startup", context="initial_probe")
        return ok

    def monitor_loop(self) -> None:
        """Continuously monitor connectivity with configurable fail/restore hysteresis."""
        fail_count = 0
        restore_count = 0

        log(
            "Internet monitor started. "
            f"url={self.settings.connectivity_check_url}, flag={self.settings.fake_offline_flag}"
        )

        while not self.stop_event.is_set():
            ok = self.probe_once()

            if ok:
                restore_count += 1
                fail_count = 0
            else:
                fail_count += 1
                restore_count = 0

            currently_online = self.internet_online.is_set()

            if currently_online and fail_count >= max(1, self.settings.connectivity_fails_before_offline):
                log("INTERNET LOST: switching to offline fallback.")
                self._transition_to_offline(source="monitor", context="connectivity_lost")

            elif (not currently_online) and restore_count >= max(
                1, self.settings.connectivity_restores_before_online
            ):
                log("INTERNET RESTORED: online mode ready.")
                self._transition_to_online(source="monitor", context="connectivity_restored")

            self.stop_event.wait(self.settings.connectivity_check_seconds)
