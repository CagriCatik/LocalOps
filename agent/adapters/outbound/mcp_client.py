import json
from contextlib import AsyncExitStack

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


class McpUnavailableError(Exception):
    pass


class McpToolError(Exception):
    pass


class McpToolClient:
    def __init__(self, command: str, args: list[str], env: dict[str, str] | None = None) -> None:
        self._command = command
        self._args = args
        self._env = env
        self._session: ClientSession | None = None
        self._stack: AsyncExitStack | None = None

    async def connect(self) -> None:
        self._stack = AsyncExitStack()
        try:
            params = StdioServerParameters(command=self._command, args=self._args, env=self._env)
            read, write = await self._stack.enter_async_context(stdio_client(params))
            self._session = await self._stack.enter_async_context(ClientSession(read, write))
            await self._session.initialize()
        except Exception as exc:
            await self._stack.aclose()
            self._stack = None
            raise McpUnavailableError(
                f"Cannot start MCP server with command {self._command!r} {self._args!r}: {exc}"
            ) from exc

    async def close(self) -> None:
        if self._stack is not None:
            await self._stack.aclose()
            self._stack = None
            self._session = None

    async def list_tools(self) -> list[dict]:
        if self._session is None:
            raise McpUnavailableError("MCP client is not connected")
        try:
            result = await self._session.list_tools()
        except Exception as exc:
            raise McpUnavailableError(f"Failed to list MCP tools: {exc}") from exc
        return [
            {"name": tool.name, "description": tool.description or "", "input_schema": tool.inputSchema}
            for tool in result.tools
        ]

    async def call_tool(self, name: str, arguments: dict) -> dict:
        if self._session is None:
            raise McpUnavailableError("MCP client is not connected")
        try:
            result = await self._session.call_tool(name, arguments)
        except Exception as exc:
            raise McpUnavailableError(f"Failed to call MCP tool {name!r}: {exc}") from exc

        text_parts = [block.text for block in result.content if hasattr(block, "text")]
        combined_text = "\n".join(text_parts)

        if result.isError:
            raise McpToolError(combined_text or f"Tool {name!r} returned an error")

        if not combined_text:
            return {}
        try:
            return json.loads(combined_text)
        except json.JSONDecodeError:
            return {"text": combined_text}

    async def __aenter__(self) -> "McpToolClient":
        await self.connect()
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.close()
