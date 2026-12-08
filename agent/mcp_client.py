"""MCP client used by the LangGraph nodes (real MCP protocol, every call traced)."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import timedelta
from typing import Any

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


class McpToolError(RuntimeError):
    pass


SessionFactory = Callable[[], AbstractAsyncContextManager[ClientSession]]


def http_session_factory(
    url: str, timeout: float = 300, auth_token: str | None = None
) -> SessionFactory:
    @asynccontextmanager
    async def factory() -> AsyncIterator[ClientSession]:
        headers = {"Authorization": f"Bearer {auth_token}"} if auth_token else {}
        http = httpx.AsyncClient(headers=headers, timeout=httpx.Timeout(30, read=timeout))
        async with (
            http,
            streamable_http_client(url, http_client=http) as (read, write, _),
            ClientSession(read, write, read_timeout_seconds=timedelta(seconds=timeout)) as session,
        ):
            await session.initialize()
            yield session

    return factory


def memory_session_factory(server) -> SessionFactory:
    """In-memory transport to a FastMCP server object (tests; same protocol messages)."""
    from mcp.shared.memory import create_connected_server_and_client_session

    @asynccontextmanager
    async def factory() -> AsyncIterator[ClientSession]:
        async with create_connected_server_and_client_session(server._mcp_server) as session:
            yield session

    return factory


def _payload(result) -> Any:
    if getattr(result, "structuredContent", None):
        content = result.structuredContent
        return content.get("result", content) if set(content) == {"result"} else content
    texts = [c.text for c in result.content if getattr(c, "type", "") == "text"]
    text = "\n".join(texts)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


class McpToolClient:
    def __init__(self, session_factory: SessionFactory, transport: str):
        self.session_factory = session_factory
        self.transport = transport

    async def _call(self, name: str, arguments: dict) -> Any:
        async with self.session_factory() as session:
            result = await session.call_tool(name, arguments)
        if result.isError:
            raise McpToolError(_payload(result) if result.content else f"{name} failed")
        return _payload(result)

    async def _read(self, uri: str) -> Any:
        from pydantic import AnyUrl

        async with self.session_factory() as session:
            result = await session.read_resource(AnyUrl(uri))
        return json.loads(result.contents[0].text)

    async def _list(self) -> dict:
        async with self.session_factory() as session:
            tools = await session.list_tools()
            resources = await session.list_resources()
            templates = await session.list_resource_templates()
        return {
            "tools": sorted(t.name for t in tools.tools),
            "resources": sorted(str(r.uri) for r in resources.resources),
            "resource_templates": sorted(t.uriTemplate for t in templates.resourceTemplates),
        }

    def call_tool(self, name: str, arguments: dict) -> tuple[Any, dict]:
        """Synchronous call; returns (payload, trace record)."""
        start = time.monotonic()
        record = {"kind": "tool", "name": name, "transport": self.transport}
        try:
            payload = asyncio.run(self._call(name, arguments))
            record["ok"] = True
            return payload, record
        except McpToolError as exc:
            record.update(ok=False, error=str(exc)[:500])
            raise McpToolError(str(exc)) from exc
        finally:
            record["duration_ms"] = round((time.monotonic() - start) * 1000, 1)

    def read_resource(self, uri: str) -> tuple[Any, dict]:
        start = time.monotonic()
        payload = asyncio.run(self._read(uri))
        return payload, {
            "kind": "resource",
            "name": uri,
            "transport": self.transport,
            "ok": True,
            "duration_ms": round((time.monotonic() - start) * 1000, 1),
        }

    def list_capabilities(self) -> dict:
        return asyncio.run(self._list())
