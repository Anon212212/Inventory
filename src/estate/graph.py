"""Thin REST clients for Microsoft Graph and Azure Resource Manager.

Shared behaviour: bearer auth, throttling retries (429/503/504 with Retry-After), uniform errors.
"""

from __future__ import annotations

import csv
import io
import time
from typing import Any, Iterator

import requests

from .auth import TokenProvider

V1 = "https://graph.microsoft.com/v1.0"
BETA = "https://graph.microsoft.com/beta"
ARM = "https://management.azure.com"


class ApiError(RuntimeError):
    def __init__(self, status: int, code: str, message: str, path: str):
        super().__init__(f"{status} {code}: {message} ({path})")
        self.status = status
        self.code = code
        self.message = message
        self.path = path

    @property
    def friendly(self) -> str:
        if self.status == 403:
            return f"Access denied - missing permission/role or required licence ({self.message})"
        if self.status == 401:
            return "Not authorised - sign-in token rejected"
        if self.status == 404:
            return f"Not found / not available in this tenant ({self.message})"
        return f"{self.status} {self.code}: {self.message}"


GraphError = ApiError  # backwards-compatible name


class RestClient:
    base_url = ""

    def __init__(self, token_provider: TokenProvider, session: requests.Session | None = None, max_retries: int = 6):
        self._token = token_provider
        self._session = session or requests.Session()
        self._max_retries = max_retries

    def _url(self, path: str) -> str:
        if path.startswith("https://"):
            return path
        return self.base_url + ("" if path.startswith("/") else "/") + path

    def _headers(self) -> dict[str, str]:
        return {}

    def request(self, method: str, path: str, params: dict[str, Any] | None = None, json: Any = None,
                headers: dict[str, str] | None = None, url: str | None = None) -> requests.Response:
        url = url or self._url(path)
        for attempt in range(self._max_retries + 1):
            resp = self._session.request(
                method, url, params=params, json=json, timeout=120,
                headers={"Authorization": f"Bearer {self._token()}", **self._headers(), **(headers or {})},
            )
            if resp.status_code in (429, 503, 504) and attempt < self._max_retries:
                time.sleep(_retry_after(resp, attempt))
                continue
            if resp.status_code >= 400:
                try:
                    err = resp.json().get("error", {})
                except ValueError:
                    err = {}
                raise ApiError(resp.status_code, err.get("code", "Error"), err.get("message", resp.text[:200]), path)
            return resp
        raise ApiError(429, "TooManyRequests", "Retries exhausted", path)  # pragma: no cover


def _retry_after(resp: requests.Response, attempt: int) -> float:
    for header in ("Retry-After", "x-ms-ratelimit-microsoft.costmanagement-entity-retry-after",
                   "x-ms-ratelimit-microsoft.costmanagement-qpu-retry-after"):
        if resp.headers.get(header):
            try:
                return min(float(resp.headers[header]), 120)
            except ValueError:
                pass
    reset = resp.headers.get("x-ms-user-quota-resets-after")  # Resource Graph: hh:mm:ss
    if reset:
        h, m, s = (float(x) for x in reset.split(":"))
        return min(h * 3600 + m * 60 + s + 1, 120)
    return min(2 ** attempt, 60)


class GraphClient(RestClient):
    base_url = V1

    def _headers(self) -> dict[str, str]:
        return {"ConsistencyLevel": "eventual"}

    def _gurl(self, path: str, beta: bool) -> str:
        if path.startswith("https://"):
            return path
        return (BETA if beta else V1) + ("" if path.startswith("/") else "/") + path

    def get(self, path: str, params: dict[str, Any] | None = None, beta: bool = False) -> dict[str, Any]:
        return self.request("GET", path, params, url=self._gurl(path, beta)).json()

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
        resp = self.request("GET", path, headers={"Accept": "application/json"}, url=self._gurl(path, beta))
        if "json" in resp.headers.get("Content-Type", ""):
            data = resp.json()
            rows = list(data.get("value", []))
            next_link = data.get("@odata.nextLink")
            while next_link:
                data = self.get(next_link)
                rows.extend(data.get("value", []))
                next_link = data.get("@odata.nextLink")
            return rows
        return list(csv.DictReader(io.StringIO(resp.content.decode("utf-8-sig"))))


class ArmClient(RestClient):
    """Azure Resource Manager, including Resource Graph and Cost Management helpers."""

    base_url = ARM
    RESOURCE_GRAPH_API = "2022-10-01"

    def get(self, path: str, api_version: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        if path.startswith("https://"):
            return self.request("GET", path).json()
        return self.request("GET", path, {"api-version": api_version, **(params or {})}).json()

    def get_all(self, path: str, api_version: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        page = self.get(path, api_version, params)
        out = list(page.get("value", []))
        while page.get("nextLink"):
            page = self.get(page["nextLink"], api_version)
            out.extend(page.get("value", []))
        return out

    def post(self, path: str, api_version: str, body: Any) -> dict[str, Any]:
        if path.startswith("https://"):
            return self.request("POST", path, json=body).json()
        return self.request("POST", path, {"api-version": api_version}, json=body).json()

    def resource_graph(self, query: str, subscriptions: list[str] | None = None) -> list[dict[str, Any]]:
        """Run a Resource Graph (KQL) query across subscriptions, following $skipToken paging."""
        rows: list[dict[str, Any]] = []
        subs = subscriptions or []
        # Resource Graph accepts up to 1000 subscriptions per request.
        batches = [subs[i:i + 1000] for i in range(0, len(subs), 1000)] or [[]]
        for batch in batches:
            skip: str | None = None
            while True:
                body: dict[str, Any] = {"query": query, "options": {"$top": 1000, "resultFormat": "objectArray"}}
                if batch:
                    body["subscriptions"] = batch
                if skip:
                    body["options"]["$skipToken"] = skip
                page = self.post("/providers/Microsoft.ResourceGraph/resources", self.RESOURCE_GRAPH_API, body)
                rows.extend(page.get("data", []))
                skip = page.get("$skipToken")
                if not skip:
                    break
        return rows
