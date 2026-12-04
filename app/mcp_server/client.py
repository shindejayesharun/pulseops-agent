"""
Thread-safe, persistent MCP Client Manager for PulseOps.

Maintains a warm `stdio` connection to `app.mcp_server.server` on a dedicated
background asyncio event loop thread so synchronous LangGraph tool nodes and
FastAPI threadpool workers can dispatch real MCP JSON-RPC calls with ~3-5ms
overhead and automatic reconnection.
"""

import asyncio
import atexit
import json
import os
import sys
import threading
from contextlib import AsyncExitStack
from pathlib import Path
from typing import Any, Dict, List, Optional


def _ensure_windows_pywin32() -> None:
    """Ensure pywin32 paths & DLL directories are registered even in hot-reloaded processes."""
    if sys.platform != "win32":
        return
    try:
        import pywintypes  # noqa: F401
        return
    except ImportError:
        pass
    import site
    for sp in site.getsitepackages():
        sp_path = Path(sp)
        for sub in ("win32", os.path.join("win32", "lib"), "Pythonwin"):
            cand = str(sp_path / sub)
            if os.path.isdir(cand) and cand not in sys.path:
                sys.path.append(cand)
    try:
        import pywin32_bootstrap  # noqa: F401
        import pywintypes  # noqa: F401
    except ImportError:
        pass


_ensure_windows_pywin32()

from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client


class MCPClientManager:
    """Manages a persistent MCP ClientSession over stdio in a background loop."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._exit_stack: Optional[AsyncExitStack] = None
        self._session: Optional[ClientSession] = None
        self._connected = False
        self._project_root = Path(__file__).resolve().parent.parent.parent

    def _ensure_loop_thread(self) -> None:
        if self._loop is not None and self._thread is not None and self._thread.is_alive():
            return
        ready = threading.Event()

        def _runner() -> None:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            self._loop = loop
            ready.set()
            loop.run_forever()

        self._thread = threading.Thread(target=_runner, name="pulseops-mcp-client", daemon=True)
        self._thread.start()
        ready.wait(timeout=5.0)

    async def _connect_async(self) -> ClientSession:
        if self._session is not None and self._connected:
            return self._session

        await self._disconnect_async()

        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        existing_pp = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = (
            f"{self._project_root}{os.pathsep}{existing_pp}"
            if existing_pp
            else str(self._project_root)
        )

        server_params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "app.mcp_server.server"],
            env=env,
            cwd=str(self._project_root),
        )

        stack = AsyncExitStack()
        read_stream, write_stream = await stack.enter_async_context(stdio_client(server_params))
        session = await stack.enter_async_context(ClientSession(read_stream, write_stream))
        await session.initialize()

        self._exit_stack = stack
        self._session = session
        self._connected = True
        return session

    async def _disconnect_async(self) -> None:
        self._connected = False
        self._session = None
        if self._exit_stack is not None:
            try:
                await self._exit_stack.aclose()
            except Exception:
                pass
            self._exit_stack = None

    def _run_coro(self, coro_factory, timeout: float = 20.0) -> Any:
        with self._lock:
            self._ensure_loop_thread()
            assert self._loop is not None
            future = asyncio.run_coroutine_threadsafe(coro_factory(), self._loop)
            return future.result(timeout=timeout)

    def list_tools(self, timeout: float = 15.0) -> List[Dict[str, Any]]:
        """Discover tool schemas dynamically from the MCP server."""

        async def _op():
            session = await self._connect_async()
            res = await session.list_tools()
            tools = []
            for t in res.tools:
                schema = getattr(t, "input_schema", None) or getattr(t, "inputSchema", {})
                tools.append({
                    "name": t.name,
                    "description": t.description or "",
                    "input_schema": schema,
                })
            return tools

        return self._run_coro(_op, timeout=timeout)

    def list_resources(self, timeout: float = 15.0) -> List[Dict[str, Any]]:
        """Discover exposed MCP resources."""

        async def _op():
            session = await self._connect_async()
            res = await session.list_resources()
            return [
                {
                    "uri": str(r.uri),
                    "name": r.name,
                    "description": r.description or "",
                    "mime_type": getattr(r, "mime_type", None) or getattr(r, "mimeType", None),
                }
                for r in res.resources
            ]

        return self._run_coro(_op, timeout=timeout)

    def call_tool(
        self,
        tool_name: str,
        arguments: Optional[Dict[str, Any]] = None,
        timeout: float = 15.0,
    ) -> Dict[str, Any]:
        """Execute a tool over the live MCP stdio ClientSession with 1 auto-reconnect retry."""

        async def _op():
            last_err: Optional[Exception] = None
            for attempt in range(2):
                try:
                    session = await self._connect_async()
                    result = await session.call_tool(tool_name, arguments=arguments or {})
                    if getattr(result, "isError", False) or getattr(result, "is_error", False):
                        err_text = self._extract_text(result)
                        raise RuntimeError(err_text or f"MCP tool '{tool_name}' returned error")
                    return self._parse_result(result)
                except Exception as exc:
                    last_err = exc
                    await self._disconnect_async()
                    if attempt == 1:
                        raise
            raise RuntimeError(str(last_err))

        return self._run_coro(_op, timeout=timeout)

    @staticmethod
    def _extract_text(result: Any) -> str:
        parts = []
        for item in getattr(result, "content", []) or []:
            text = getattr(item, "text", None)
            if text is not None:
                parts.append(text)
        return "\n".join(parts)

    @classmethod
    def _parse_result(cls, result: Any) -> Any:
        structured = getattr(result, "structuredContent", None)
        if structured is None:
            structured = getattr(result, "structured_content", None)
        if structured is not None:
            # MCP 2.x wraps non-BaseModel dict returns inside {"result": <dict>}
            if isinstance(structured, dict) and set(structured.keys()) == {"result"} and isinstance(structured["result"], dict):
                return structured["result"]
            return structured

        text = cls._extract_text(result)
        if not text:
            return {}
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return {"text": text}

    def shutdown(self) -> None:
        """Close active MCP subprocess & background event loop cleanly."""
        with self._lock:
            if self._loop is not None and self._loop.is_running():
                try:
                    fut = asyncio.run_coroutine_threadsafe(self._disconnect_async(), self._loop)
                    fut.result(timeout=5.0)
                except Exception:
                    pass
                try:
                    self._loop.call_soon_threadsafe(self._loop.stop)
                except Exception:
                    pass
            self._loop = None
            self._thread = None


mcp_client = MCPClientManager()
atexit.register(mcp_client.shutdown)
