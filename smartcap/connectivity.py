"""Lightweight online connectivity probe helper."""

from __future__ import annotations

from typing import Optional

import requests

from smartcap.config import Settings
from smartcap.http_utils import is_2xx
from smartcap.logger import log


class ConnectivityChecker:
    """Verifies internet reachability when checking or diagnosing failed requests."""

    def __init__(self, settings: Settings, http_session: requests.Session) -> None:
        self.settings = settings
        self.http = http_session
        self.last_probe_ok = True

    def probe_once(self, timeout: Optional[float] = None) -> bool:
        """Perform a lightweight connectivity check without following redirects."""
        probe_timeout = self.settings.connectivity_check_timeout if timeout is None else timeout
        try:
            response = self.http.get(
                self.settings.connectivity_check_url,
                timeout=probe_timeout,
                allow_redirects=False,
                headers={"Cache-Control": "no-cache"},
            )
            ok = is_2xx(response.status_code)
        except Exception:
            ok = False

        self.last_probe_ok = ok
        return ok

    def check_after_failure(self, context: str) -> bool:
        """Return True if internet is reachable (provider error), False if internet is down."""
        ok = self.probe_once(timeout=1.2)
        if not ok:
            log(f"{context}: no internet detected.")
        return ok
