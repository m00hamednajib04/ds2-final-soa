"""Thin HTTP client for the Django API. The dashboard never touches the database directly."""

from __future__ import annotations

import json
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field

import httpx


class ApiError(RuntimeError):
    def __init__(self, status: int, detail):
        super().__init__(f"HTTP {status}: {detail}")
        self.status = status
        self.detail = detail


@dataclass
class SseEvent:
    event: str = "message"
    data: dict = field(default_factory=dict)
    id: str | None = None


def parse_sse(lines: Iterable[str]) -> Iterator[SseEvent]:
    """Parse a text/event-stream (one decoded line at a time)."""
    current = SseEvent()
    data_lines: list[str] = []
    for line in lines:
        if line == "":
            if data_lines:
                current.data = json.loads("\n".join(data_lines))
                yield current
            current, data_lines = SseEvent(), []
        elif line.startswith(":"):
            continue
        else:
            key, _, value = line.partition(":")
            value = value.removeprefix(" ")
            if key == "event":
                current.event = value
            elif key == "data":
                data_lines.append(value)
            elif key == "id":
                current.id = value
    if data_lines:
        current.data = json.loads("\n".join(data_lines))
        yield current


class ApiClient:
    def __init__(
        self,
        base_url: str,
        token: str | None = None,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 30,
    ):
        self.base_url = base_url.rstrip("/")
        self.token = token
        self._transport = transport
        self._timeout = timeout

    def _client(self, timeout: float | None | bool = False) -> httpx.Client:
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        return httpx.Client(
            base_url=self.base_url,
            headers=headers,
            transport=self._transport,
            timeout=self._timeout if timeout is False else timeout,
        )

    def _handle(self, resp: httpx.Response):
        if resp.status_code >= 400:
            try:
                detail = resp.json()
            except ValueError:
                detail = resp.text[:300]
            raise ApiError(resp.status_code, detail)
        return resp.json() if resp.content else None

    def get(self, path: str, **params):
        with self._client() as c:
            return self._handle(c.get(path, params={k: v for k, v in params.items() if v}))

    def post(self, path: str, payload: dict | None = None, files: dict | None = None):
        with self._client(timeout=120) as c:
            if files:
                return self._handle(c.post(path, data=payload or {}, files=files))
            return self._handle(c.post(path, json=payload or {}))

    # -- auth --------------------------------------------------------------------------------
    def login(self, username: str, password: str) -> dict:
        tokens = self.post("/api/v1/auth/token/", {"username": username, "password": password})
        self.token = tokens["access"]
        return self.get("/api/v1/auth/me/")

    # -- live updates --------------------------------------------------------------------------
    def stream_execution(self, execution_id: int, last_event_id: int = 0) -> Iterator[SseEvent]:
        headers = {"Accept": "text/event-stream"}
        if last_event_id:
            headers["Last-Event-ID"] = str(last_event_id)
        with (
            self._client(timeout=None) as c,
            c.stream("GET", f"/api/v1/executions/{execution_id}/events/", headers=headers) as resp,
        ):
            if resp.status_code != 200:
                raise ApiError(resp.status_code, "stream unavailable")
            yield from parse_sse(resp.iter_lines())
