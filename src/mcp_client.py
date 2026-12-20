"""A small client for the weather and news MCP servers on Don't Panic.

Both servers speak MCP over Streamable HTTP and are stateless, so one JSON-RPC POST per tool call is enough.
Each tool answers with text and with the same facts as structured data; the bot reads the structured data.
"""

import logging
from typing import Any, Callable, Dict, Optional

import requests


class McpError(Exception):
    """A tool call that failed: the server did not answer, refused the key, or the tool said it failed."""


class McpClient:
    def __init__(
        self,
        url: str,
        key: str,
        timeout: float = 20.0,
        post: Optional[Callable[..., Any]] = None,
    ):
        self.url = url
        self.headers = {
            "Authorization": f"Bearer {key}",
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
            "User-Agent": "meshtastic-mesh-monitor",
        }
        self.timeout = timeout
        self._post = post or requests.post
        self._id = 0

    def call(self, tool: str, arguments: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Calls a tool and returns its structured data, or raises McpError with a readable reason."""
        self._id += 1
        body = {
            "jsonrpc": "2.0",
            "id": self._id,
            "method": "tools/call",
            "params": {"name": tool, "arguments": arguments or {}},
        }
        try:
            res = self._post(self.url, json=body, headers=self.headers, timeout=self.timeout)
        except requests.RequestException as e:
            raise McpError(f"{tool}: {self.url} did not answer: {e}") from e
        if res.status_code != 200:
            raise McpError(f"{tool}: {self.url} answered {res.status_code}")
        try:
            reply = res.json()
        except ValueError as e:
            raise McpError(f"{tool}: the answer was not JSON") from e
        if "error" in reply:
            raise McpError(f"{tool}: {reply['error'].get('message', reply['error'])}")
        result = reply.get("result") or {}
        if result.get("isError"):
            text = " ".join(c.get("text", "") for c in result.get("content", []))
            raise McpError(f"{tool}: {text}")
        return result.get("structuredContent") or {}


def client_from_env(env: Dict[str, str], name: str) -> Optional[McpClient]:
    """The client for <NAME>_MCP_URL and <NAME>_MCP_KEY, or None (with a log line) when either is missing."""
    url = (env.get(f"{name}_MCP_URL") or "").strip()
    key = (env.get(f"{name}_MCP_KEY") or "").strip()
    if not url or not key:
        logging.info(f"{name}_MCP_URL or {name}_MCP_KEY is not set: {name.lower()} is off")
        return None
    return McpClient(url, key)
