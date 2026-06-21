# Chapter 6 — The MCP Server Implementation (`mcp_server/adapters/inbound/server.py`)

With Chapter 5's concepts in hand, this file should read almost like plain
English. The whole file is ~100 lines for 9 tools. It's filed under
`adapters/inbound/` because, from `mcp_server`'s perspective, this is the
adapter that's *driven* by the MCP protocol — FastMCP dispatches incoming
`call_tool` requests directly into these functions.

## Creating the server

```python
from fastmcp import FastMCP
mcp = FastMCP("localops")
```

`FastMCP("localops")` creates the server instance and gives it a name (shown
to MCP clients that introspect the server itself, not the tools). Nothing else
happens yet — no transport is started until `mcp.run()` is called at the
bottom of the file.

## Getting an API client per call

```python
def _get_client() -> WorkspaceApiClient:
    base_url = os.environ.get("API_BASE_URL", "http://127.0.0.1:8000")
    return WorkspaceApiClient(base_url)
```

A fresh `WorkspaceApiClient` (Chapter 7's companion, `mcp_server`'s own
outbound adapter) is
constructed on every tool invocation, rather than once at module load. This is
a deliberate "boring over clever" choice: a per-call client has no shared
state or connection lifecycle to manage, and `httpx.Client` construction is
cheap. If this were a high-throughput production server, a module-level
singleton client (reused across calls) would be the next optimization — but
that's explicitly *not* needed at this project's scale, and adding it now
would be solving a problem that doesn't exist yet.

`API_BASE_URL` defaults to `http://127.0.0.1:8000` but is read from the
environment every time `_get_client()` runs, which is why
`agent/adapters/outbound/mcp_client.py` and `agent/cli.py` (Chapter 7/8) have
to take care to actually pass this variable into the subprocess's environment
— more on that in the next chapter.

## Turning HTTP errors into clear tool errors

```python
def _handle_api_errors(fn):
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except ApiUnavailableError as exc:
            raise ToolError(f"Workspace API is unavailable: {exc}") from exc
        except ApiRequestError as exc:
            raise ToolError(f"Workspace API request failed: {exc}") from exc
    return wrapper
```

`fastmcp.exceptions.ToolError` is FastMCP's designated way for a tool to fail
*cleanly* — raising it produces an MCP tool result with `isError=True` and a
clear message, instead of letting a raw `httpx.ConnectError` traceback leak
back to the MCP client (you can see what that looks like, uncaught, in the
"Manual end-to-end smoke test" history of this project — it's a wall of
unhelpful traceback). This decorator is applied to **every** tool function, so
every one of the 9 tools fails the same clean way if the API is down.

Order of decorators matters here:

```python
@mcp.tool
@_handle_api_errors
def create_note(title: str, body: str = "", tags: list[str] | None = None) -> dict:
    ...
```

`@_handle_api_errors` wraps the plain function first; `@mcp.tool` then wraps
*that* into a FastMCP tool object. This ordering is also why tests can call
`server_module.create_note.fn(...)` directly (Chapter 9) — `.fn` is the
error-handling-wrapped function, exactly the thing you want to exercise in a
unit test without going through the MCP protocol at all.

## A representative tool, annotated

```python
@mcp.tool
@_handle_api_errors
def create_task(title: str, description: str = "") -> dict:
    """Create a new open task."""
    return _get_client().create_task(title=title, description=description)
```

Every one of the 9 tools has this exact one-line body: call the adapter,
return its result, no transformation in between. This is the literal
embodiment of "MCP must not contain business logic" — there is no `if`, no
loop, no field renaming inside any tool function. The type hints (`title: str`,
`description: str = ""`) are simultaneously the Python signature *and* the
source FastMCP uses to generate the tool's input schema — there's no second
place where "what does `create_task` accept" is defined.

## The full tool surface

| Tool | Required args | Optional args | Calls |
|---|---|---|---|
| `create_note` | `title` | `body`, `tags` | `WorkspaceApiClient.create_note` |
| `list_notes` | — | — | `WorkspaceApiClient.list_notes` |
| `search_notes` | `query` | — | `WorkspaceApiClient.search_notes` |
| `create_task` | `title` | `description` | `WorkspaceApiClient.create_task` |
| `list_tasks` | — | `status` | `WorkspaceApiClient.list_tasks` |
| `complete_task` | `task_id` | — | `WorkspaceApiClient.complete_task` |
| `create_decision` | `title` | `rationale`, `tags` | `WorkspaceApiClient.create_decision` |
| `list_decisions` | — | — | `WorkspaceApiClient.list_decisions` |
| `get_workspace_summary` | — | — | `WorkspaceApiClient.get_summary` |

## Running it

```python
if __name__ == "__main__":
    mcp.run()
```

`mcp.run()` with no arguments defaults to the stdio transport (Chapter 5) —
the server starts reading MCP protocol messages from stdin and writing
responses to stdout. Running `python -m mcp_server.adapters.inbound.server`
directly in a terminal will print FastMCP's startup banner and then appear to
"hang" — that's correct; it's waiting for an MCP client to talk to it over
stdio, which is not something you can do by typing into the terminal. To
actually exercise it standalone, you'd use an MCP inspector tool or the small
Python snippets shown in Chapter 7.

## What this file proves about the project's architecture

If you grep this file for `import core` or `import adapters.inbound.http`,
you'll find nothing. `mcp_server/adapters/inbound/server.py` imports exactly
`fastmcp`, `os`, `functools`, and `mcp_server.adapters.outbound.api_client` —
that's the dependency rule from Chapter 1, made checkable with a single grep
command instead of an abstract claim.
