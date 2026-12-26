"""Talks to the company's own backend. Its address and key are SAARATHI_BACKEND_URL and SAARATHI_BACKEND_KEY in .env.
company/connect.py uses it; there is normally nothing to change here."""
from __future__ import annotations

import os

import httpx


class BackendError(RuntimeError):
    """A sentence for the person at the screen."""


class Backend:
    transport: httpx.BaseTransport | None = None  # tests put a made-up backend here

    @property
    def url(self) -> str:
        return os.environ.get("SAARATHI_BACKEND_URL", "").strip().rstrip("/")

    @property
    def on(self) -> bool:
        return bool(self.url)

    def _ask(self, method: str, path: str, **kw) -> dict | None:
        """The reply as a dict, or None when the backend says 404."""
        if not self.on:
            raise BackendError("Your backend is not connected. Put its address in .env as SAARATHI_BACKEND_URL")
        key = os.environ.get("SAARATHI_BACKEND_KEY", "").strip()
        try:
            with httpx.Client(timeout=20, transport=self.transport) as c:
                r = c.request(method, self.url + path, headers={"Authorization": f"Bearer {key}"} if key else {}, **kw)
        except httpx.TimeoutException:
            raise BackendError("Your backend took too long to answer") from None
        except (httpx.HTTPError, httpx.InvalidURL):
            raise BackendError("Your backend could not be reached. Check that it is running") from None
        if r.status_code == 404:
            return None
        if r.status_code in (401, 403):
            raise BackendError("Your backend did not accept the key. Check SAARATHI_BACKEND_KEY in .env")
        if r.status_code >= 400:
            raise BackendError(f"Your backend answered with error {r.status_code}")
        try:
            d = r.json()
        except ValueError:
            d = None
        if not isinstance(d, dict):
            raise BackendError("Your backend's answer was not in the expected form")
        return d

    def get(self, path: str, **params) -> dict | None:
        return self._ask("GET", path, params=params or None)

    def post(self, path: str, data: dict) -> dict | None:
        return self._ask("POST", path, json=data)


backend = Backend()
