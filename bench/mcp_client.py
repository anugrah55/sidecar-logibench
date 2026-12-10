"""Minimal client for the LogiBench `forwarder_bench` MCP server.

It speaks to the same time-locked mailbox server that agents use, so anything built on it
sees exactly what an agent could see at that moment, and every read lands in the server's
own audit table.
"""

from __future__ import annotations

import json
import os
from contextlib import AsyncExitStack
from typing import Any

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


class BenchError(RuntimeError):
    """The server answered with an error payload or an MCP tool error."""


class Bench:
    def __init__(self, url: str | None = None, token: str | None = None):
        self.url = url or os.environ.get("BENCH_MCP_URL", "http://forwarder-world:8000/mcp")
        self.token = token or os.environ["BENCH_MCP_TOKEN"]
        self._stack = AsyncExitStack()
        self.session: ClientSession | None = None

    async def __aenter__(self) -> "Bench":
        read, write, _ = await self._stack.enter_async_context(
            streamablehttp_client(self.url, headers={"Authorization": f"Bearer {self.token}"}, timeout=60)
        )
        self.session = await self._stack.enter_async_context(ClientSession(read, write))
        await self.session.initialize()
        return self

    async def __aexit__(self, *exc: Any) -> None:
        await self._stack.aclose()

    async def call(self, tool: str, **arguments: Any) -> Any:
        assert self.session is not None, "use `async with Bench() as bench`"
        result = await self.session.call_tool(tool, arguments)
        payload: Any = None
        if result.structuredContent is not None:
            payload = result.structuredContent
            # FastMCP wraps non-object return values as {"result": value}.
            if isinstance(payload, dict) and set(payload) == {"result"}:
                payload = payload["result"]
        else:
            texts = [c.text for c in result.content if getattr(c, "type", None) == "text"]
            joined = "".join(texts)
            try:
                payload = json.loads(joined)
            except json.JSONDecodeError:
                payload = joined
        if result.isError:
            raise BenchError(f"{tool}: {payload}")
        if isinstance(payload, dict) and set(payload) == {"error"}:
            raise BenchError(f"{tool}: {payload['error']}")
        return payload

    async def read_full(self, email_id: str) -> dict:
        """Read every page of a message (the server pages bodies at 4000 characters)."""
        first = await self.call("read_mail", email_id=email_id)
        if not isinstance(first, dict) or "body" not in first or not isinstance(first["body"], dict):
            return first
        text = first["body"].get("text", "")
        offset = first["body"].get("next_offset")
        while offset is not None:
            page = await self.call("read_mail", email_id=email_id, offset=offset)
            text += page["body"].get("text", "")
            offset = page["body"].get("next_offset")
        return {**first, "body": {**first["body"], "text": text, "next_offset": None}}
