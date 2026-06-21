# Chapter 11 — The TUI (`agent/tui.py`)

`agent/tui.py` is a full-screen terminal app, built with
[`textual`](https://textual.textualize.io/), that gives LocalOps a persistent
session instead of one-shot CLI calls: live Tasks / Notes / Decisions panels,
a scrolling transcript, and a chat box — all wired to the exact same
`run_agent_turn` loop the CLI uses (Chapter 8). Launch it with:

```bash
python -m agent.tui
```

## Where it sits architecturally

The TUI is a **fourth driving entrypoint**, alongside `agent/cli.py`, into the
agent's hexagon (Chapter 1). It imports exactly what `cli.py` imports —
`agent.adapters.outbound.mcp_client`, `agent.adapters.outbound.ollama_client`,
`agent.tool_loop` — and nothing from `core` or `adapters.inbound.http`. The
only new shared piece is `agent/mcp_env.py`, a small helper extracted once a
second consumer (`tui.py`) needed the exact same "build a safe subprocess
environment" logic `cli.py` already had — at that point duplicating it a
third time would have been the wrong call.

```python
def build_mcp_env() -> dict[str, str]:
    env = get_default_environment()
    env["API_BASE_URL"] = os.environ.get("API_BASE_URL", "http://127.0.0.1:8000")
    ...
```

## What the TUI does that the CLI doesn't

- **One MCP subprocess for the whole session**, not one per message. The CLI
  spawns `mcp_server.adapters.inbound.server` fresh for every invocation
  because it's a one-shot process; the TUI connects once at startup and
  reuses that connection for every chat message and every panel refresh.
- **Direct tool calls for panel data**, bypassing the LLM entirely. Refreshing
  the Tasks/Notes/Decisions panels calls `list_tasks`/`list_notes`/`list_decisions`
  straight through `McpToolClient.call_tool` — there's no reason to spend an
  Ollama round-trip just to redraw a table. The chat box is the only thing
  that goes through `run_agent_turn`.
- **`list_notes` exists because the TUI needed it.** The original 8 MCP tools
  (Chapter 6) never included a way to list *all* notes — only
  `search_notes(query)`, which requires a non-empty query. The Notes panel
  needed a real "give me everything" call, and the core API already had it
  (`GET /notes`, via `WorkspaceService.list_notes`) — it just hadn't been
  exposed as an MCP tool yet. Adding it was the Chapter 10 "add a 9th tool"
  recipe, executed for real: a method on `WorkspaceApiClient`, a `@mcp.tool`
  function, nothing in `core` or `agent` needed to change.

## A real asyncio/Textual gotcha: cancel scopes and task identity

This is worth documenting in detail because it's a genuine bug this project
hit, not a hypothetical, and it'll bite anyone wiring an `mcp` SDK client into
an event-driven UI framework.

`McpToolClient.connect()`/`close()` (Chapter 7) open and close an `anyio`
task group internally (inside the `mcp` SDK's `stdio_client`). `anyio`
enforces that a cancel scope's `__aenter__` and `__aexit__` run in the **same
asyncio task**. The first version of the TUI called `connect()` from
`on_mount` and `close()` from `on_unmount` — two methods that look like they
belong to the same object's lifecycle, but Textual dispatches every event
handler as its own asyncio `Task`. So `__aenter__` ran in "task A" (the
`on_mount` dispatch) and `__aexit__` ran in "task B" (the `on_unmount`
dispatch), and `anyio` raised:

```
RuntimeError: Attempted to exit cancel scope in a different task than it was entered in
```

The fix: **one dedicated background task owns the connection for the app's
entire lifetime**, so the `async with self._mcp_client:` block's enter and
exit both happen inside that single task, never split across Textual's
per-handler task boundaries.

```python
async def on_mount(self) -> None:
    ...
    self._connection_task = asyncio.create_task(self._maintain_mcp_connection())
    await self._connected.wait()
    ...

async def _maintain_mcp_connection(self) -> None:
    try:
        async with self._mcp_client:
            self._connected.set()
            await self._stop_requested.wait()
    except McpUnavailableError as exc:
        self._connect_error = exc
        self._connected.set()

async def on_unmount(self) -> None:
    self._stop_requested.set()
    if self._connection_task is not None:
        await self._connection_task
```

`on_mount` spawns the task and waits on an `asyncio.Event` for it to signal
"connected" (or "failed to connect"); `on_unmount` just sets a second event
and awaits the same task, which wakes up, falls out of the `async with`, and
closes the connection — all without ever leaving the task it started in.

Two details that mattered in practice:

- **Naming collision.** The first attempt named the "please shut down" event
  `self._shutdown` — which silently shadowed `textual.app.App._shutdown`, an
  internal method the framework calls during its own teardown. That produced
  a confusing `TypeError: 'Event' object is not callable` with a traceback
  pointing into Textual's internals, not this file. Renamed to
  `self._stop_requested` to avoid colliding with anything on the base class.
- **A second, benign race at real shutdown.** Even after the cancel-scope fix,
  closing the connection against a *real* subprocess (not the fakes used in
  `tests/test_tui.py`) occasionally raised a `BrokenResourceError` from a
  background reader task inside `stdio_client`, racing the subprocess's pipe
  closing during teardown. This only happens *after* `_stop_requested` has
  already been set — i.e., during intentional shutdown, never during normal
  use — so `_maintain_mcp_connection` re-raises any exception that happens
  before shutdown was requested (a real connection failure) but swallows one
  that happens after (a teardown-time race with nothing left to do about it).

## Testing strategy

`tests/test_tui.py` follows the same fakes-based pattern as
`test_agent_tool_loop.py` (Chapter 9): a `FakeMcpClient` and `FakeOllamaClient`
with the same duck-typed shape `run_agent_turn` expects, driven through
Textual's own headless test harness (`app.run_test()` / `Pilot`), so the whole
suite runs in under two seconds with no subprocess and no network call:

```python
async with app.run_test() as pilot:
    await pilot.pause()
    tasks_table = app.query_one("#tasks_table", DataTable)
    assert tasks_table.row_count == 1
```

The fake also needs `__aenter__`/`__aexit__` (not just bare `connect()`/
`close()` methods), because `_maintain_mcp_connection` uses `async with
self._mcp_client:` — exactly the same protocol the real `McpToolClient`
implements.

The real, non-faked integration (real subprocess, real API, real Ollama) was
verified manually the same way the original CLI smoke tests were (Chapter 9's
`test_e2e.py` philosophy) — by running `LocalOpsApp` through `app.run_test()`
with its *default*, real clients instead of fakes, against a live API and a
live Ollama, and confirming the Tasks panel actually picked up a task created
through a real agent turn.
