# Chapter 7 — The MCP Client Adapter (`agent/adapters/outbound/mcp_client.py`)

If Chapter 6 was "how do I expose tools," this chapter is "how do I *consume*
them." `McpToolClient` is the only place in the whole project that imports the
official `mcp` Python SDK — the rest of `agent/` never touches
`mcp.ClientSession` or `stdio_client` directly, only this wrapper. It lives
under `agent/adapters/outbound/` because, from the agent's perspective, MCP is
something it drives out to — the mirror image of Chapter 6's `inbound`
adapter on the MCP server side.

## Spawning the server as a subprocess

```python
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
        raise McpUnavailableError(...) from exc
```

`StdioServerParameters(command, args, env)` describes *how to launch* the MCP
server — in this project, always `command=sys.executable, args=["-m",
"mcp_server.adapters.inbound.server"]` (see `agent/cli.py`, i.e. "run this
same Python interpreter, as `python -m mcp_server.adapters.inbound.server`").
`stdio_client(params)`
actually spawns that subprocess and gives you back a `(read, write)` stream
pair connected to its stdin/stdout. `ClientSession(read, write)` wraps those
streams in the MCP protocol layer (the JSON-RPC framing from Chapter 5).
`session.initialize()` performs MCP's handshake (protocol version negotiation,
capability exchange) — skipping it would mean `list_tools`/`call_tool` calls
fail.

The whole thing is wrapped in `AsyncExitStack` so that `close()` can tear down
the subprocess and streams in one call, and any failure during setup gets
cleanly rolled back rather than leaking a half-started subprocess.

## The environment-variable gotcha

This is worth calling out explicitly because it's a real bug that surfaced
during this project's own end-to-end smoke testing, not a hypothetical:

**Spawning a subprocess does not automatically inherit your parent process's
entire environment**, at least not through the `mcp` SDK's `stdio_client`. By
default it only inherits a small, deliberately curated safe-list of variables
(`get_default_environment()` — things like `PATH`, `HOME`, etc., explicitly
*not* arbitrary application variables). The first version of this project's
end-to-end test failed with `ApiUnavailableError: Cannot reach API at
http://127.0.0.1:8000` even though `API_BASE_URL` had clearly been set in the
parent shell — because the MCP server subprocess never saw it.

The fix is to build the subprocess's environment explicitly and pass it via
`StdioServerParameters(env=...)`:

```python
# agent/cli.py
def _build_mcp_env() -> dict[str, str]:
    env = get_default_environment()
    env["API_BASE_URL"] = os.environ.get("API_BASE_URL", "http://127.0.0.1:8000")
    path = os.environ.get("PATH")
    if path:
        env["PATH"] = path
    return env
```

`McpToolClient.__init__` accepts this `env` dict and threads it straight into
`StdioServerParameters`. If you ever add a new environment variable that
`mcp_server/adapters/inbound/server.py` reads (Chapter 10's worked example
touches on this), remember it needs to be added to `_build_mcp_env()` too, or
the subprocess simply won't see it — no error, just the default value
silently kicking in.

## Listing tools

```python
async def list_tools(self) -> list[dict]:
    result = await self._session.list_tools()
    return [
        {"name": tool.name, "description": tool.description or "", "input_schema": tool.inputSchema}
        for tool in result.tools
    ]
```

This converts the SDK's typed `Tool` objects into plain dicts with exactly
three keys. That's a deliberate narrowing: the rest of the agent code
(Chapters 8) only ever needs a tool's name, description, and JSON Schema — it
never needs to know this came from the `mcp` SDK specifically. If LocalOps ever
swapped in a different MCP client library, only this one function's internals
would need to change.

## Calling a tool and unwrapping the result

```python
async def call_tool(self, name: str, arguments: dict) -> dict:
    result = await self._session.call_tool(name, arguments)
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
```

This is exactly the "content blocks" detail from Chapter 5 in code: pull text
out of `result.content`, check `isError` (FastMCP sets this when a tool raised
`ToolError`, as Chapter 6's `_handle_api_errors` does), and `json.loads()` the
text to recover the original `dict`/`list` that the tool function returned.
The fallback to `{"text": combined_text}` for non-JSON content exists so a
tool that legitimately returns plain text (not currently the case for any
LocalOps tool, but possible for a future one) doesn't crash the client.

## Two error types, two different failure modes

- **`McpUnavailableError`** — the *transport* is broken: the subprocess
  couldn't be spawned, the session isn't connected, or the protocol call
  itself threw. This is "the MCP server is gone," and the agent loop
  (Chapter 8) treats it as fatal for the current turn — there's no tool result
  to recover from.
- **`McpToolError`** — the transport worked fine, but the *tool itself*
  reported a failure (e.g. the API was unreachable, surfaced as a `ToolError`
  by `_handle_api_errors` in Chapter 6). This is recoverable: the agent loop
  feeds the error message back to the LLM as a tool result and lets it decide
  what to do next (try again, apologize, ask a clarifying question), instead
  of crashing.

## Using it directly (what `agent/cli.py` does)

```python
async with McpToolClient(sys.executable, ["-m", "mcp_server.adapters.inbound.server"], env=env) as client:
    tools = await client.list_tools()
    result = await client.call_tool("create_task", {"title": "smoke test"})
```

The `async with` triggers `connect()` on entry and `close()` on exit
(`__aenter__`/`__aexit__`), so the subprocess's lifetime is tied exactly to the
`with` block — once the agent has its final answer, the MCP server subprocess
is torn down. There's no MCP server lingering in the background between
agent invocations.
