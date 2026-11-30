"""Thin Microsoft Graph REST client: paging, throttling retries, CSV/JSON report handling."""

from __future__ import annotations

import csv
import io
import time
from typing import Any, Iterator

import requests

from .auth import TokenProvider

V1 = "https://graph.microsoft.com/v1.0"
BETA = "https://graph.microsoft.com/beta"


class GraphError(RuntimeError):
    def __init__(self, status: int, code: str, message: str, path: str):
        super().__init__(f"{status} {code}: {message} ({path})")
        self.status = status
        self.code = code
        self.message = message
        self.path = path

    @property
    def friendly(self) -> str:
        if self.status == 403:
            return f"Access denied - missing permission or required licence ({self.message})"
        if self.status == 401:
            return "Not authorised - sign-in token rejected"
        if self.status == 404:
            return f"Not found / not available in this tenant ({self.message})"
        return f"{self.status} {self.code}: {self.message}"


class GraphClient:
    def __init__(self, token_provider: TokenProvider, session: requests.Session | None = None, max_retries: int = 5):
        self._token = token_provider
        self._session = session or requests.Session()
        self._max_retries = max_retries

    def _url(self, path: str, beta: bool) -> str:
        if path.startswith("https://"):
            return path
        return (BETA if beta else V1) + ("" if path.startswith("/") else "/") + path

    def request(self, path: str, params: dict[str, Any] | None = None, beta: bool = False,
                headers: dict[str, str] | None = None) -> requests.Response:
        url = self._url(path, beta)
        for attempt in range(self._max_retries + 1):
            resp = self._session.get(
                url,
                params=params,
                headers={"Authorization": f"Bearer {self._token()}", "ConsistencyLevel": "eventual", **(headers or {})},
                timeout=60,
            )
            if resp.status_code in (429, 503, 504) and attempt < self._max_retries:
                time.sleep(float(resp.headers.get("Retry-After", 2 ** attempt)))
                continue
            if resp.status_code >= 400:
                try:
                    err = resp.json().get("error", {})
                except ValueError:
                    err = {}
                raise GraphError(resp.status_code, err.get("code", "Error"), err.get("message", resp.text[:200]), path)
            return resp
        raise GraphError(429, "TooManyRequests", "Retries exhausted", path)  # pragma: no cover

    def get(self, path: str, params: dict[str, Any] | None = None, beta: bool = False) -> dict[str, Any]:
        return self.request(path, params, beta).json()

    def iter_all(self, path: str, params: dict[str, Any] | None = None, beta: bool = False) -> Iterator[dict[str, Any]]:
        page = self.get(path, params, beta)
        while True:
            yield from page.get("value", [])
            next_link = page.get("@odata.nextLink")
            if not next_link:
                return
            page = self.get(next_link)

    def get_all(self, path: str, params: dict[str, Any] | None = None, beta: bool = False) -> list[dict[str, Any]]:
        return list(self.iter_all(path, params, beta))

    def get_report(self, path: str, beta: bool = False) -> list[dict[str, Any]]:
        """Usage reports come back as JSON (beta) or CSV (v1, via redirect). Normalise to rows."""
        resp = self.request(path, beta=beta, headers={"Accept": "application/json"})
        ctype = resp.headers.get("Content-Type", "")
        if "json" in ctype:
            data = resp.json()
            rows = list(data.get("value", []))
            next_link = data.get("@odata.nextLink")
            while next_link:
                data = self.get(next_link)
                rows.extend(data.get("value", []))
                next_link = data.get("@odata.nextLink")
            return rows
        text = resp.content.decode("utf-8-sig")
        return list(csv.DictReader(io.StringIO(text)))
