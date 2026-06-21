# Chapter 10 — Running & Extending LocalOps

## Day-to-day commands

```bash
# one-time setup
python -m venv .venv
.venv\Scripts\activate              # PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
ollama pull qwen3.5:9b

# start the API (terminal 1) — required before any agent run
uvicorn adapters.inbound.http.main:app --port 8000

# make sure Ollama is reachable (terminal 2, if not already running as a service)
ollama serve

# run the agent (terminal 3) — spawns mcp_server itself
python -m agent.cli "Add a task to test the MCP server and show me all open tasks."
```

Run the MCP server **standalone** (e.g. to confirm it boots, or to point an
MCP inspector at it) — it will sit waiting on stdin, which is expected:

```bash
python -m mcp_server.adapters.inbound.server
```

Run the test suite:

```bash
pytest                              # all 48 tests, no live processes needed
pytest tests/test_agent_tool_loop.py -q   # one file
```

## Environment variables

| Variable | Read by | Default | Purpose |
|---|---|---|---|
| `WORKSPACE_DATA_PATH` | `adapters/inbound/http/dependencies.py` | `./data/workspace.json` | Where the API's JSON storage file lives |
| `API_BASE_URL` | `mcp_server/adapters/inbound/server.py`, `agent/cli.py` | `http://127.0.0.1:8000` | Where the MCP tools should send HTTP requests |
| `OLLAMA_MODEL` | `agent/cli.py` | `qwen3.5:9b` | Which local model the agent asks Ollama to use |
| `OLLAMA_HOST` | `agent/cli.py` | `http://localhost:11434` | Where Ollama's API is listening |

Remember Chapter 7's environment gotcha: if you add a *new* variable that
`mcp_server/adapters/inbound/server.py` needs to read, it must also be added
to `agent/cli.py`'s `_build_mcp_env()` — otherwise the MCP server subprocess
simply won't see it, because subprocess environments aren't inherited
wholesale by default.

## Worked example: adding a 9th MCP tool end-to-end

Say you want a `delete_task` tool. Here's the exact sequence, following the
same dependency direction — and the same hexagonal layering — as every other
tool in the project:

**1. Add the use case to `core/workspace_service.py`** (the hexagon's
application layer):
```python
def delete_task(self, task_id: str) -> None:
    task = self._storage.get_task(task_id)
    if task is None:
        raise NotFoundError(f"Task not found: {task_id}")
    self._storage.delete_task(task_id)
```

**2. Add `delete_task` to the `Storage` port (`core/ports.py`) and implement
it in both driven adapters** (Chapter 3) — `adapters/outbound/storage/memory_storage.py`
and `adapters/outbound/storage/json_storage.py` — removing the matching entry
from the in-memory list / JSON list.

**3. Add a route in the driving HTTP adapter (`adapters/inbound/http/routes.py`):**
```python
@router.delete("/tasks/{task_id}")
def delete_task(task_id: str, svc: WorkspaceService = Depends(get_workspace_service)) -> None:
    svc.delete_task(task_id)
```

**4. Add a method to `mcp_server`'s own outbound adapter
(`mcp_server/adapters/outbound/api_client.py`):**
```python
def delete_task(self, task_id: str) -> None:
    self._request("DELETE", f"/tasks/{task_id}")
```

**5. Add the MCP tool in `mcp_server`'s inbound adapter
(`mcp_server/adapters/inbound/server.py`):**
```python
@mcp.tool
@_handle_api_errors
def delete_task(task_id: str) -> dict:
    """Delete a task by its id."""
    _get_client().delete_task(task_id=task_id)
    return {"deleted": task_id}
```

**6. Done — no changes needed in `agent/` at all.** The next time the agent
runs, `mcp_client.list_tools()` (Chapter 7/8) will include `delete_task`
automatically, with its schema inferred by FastMCP, and the model can choose
to call it the moment a user asks something like "delete the task about
reviewing the MCP architecture." This is the concrete payoff of Chapter 5's
design discussion — the agent never needed to know `delete_task` would exist.

**7. Add tests at each layer you touched** — a
`test_core_workspace_service.py` case for `delete_task` raising `NotFoundError`
on a bad id, an API test, and an MCP-tool test following the `FakeApiClient`
pattern from Chapter 9. You don't need to add anything to
`test_agent_tool_loop.py` unless you want to specifically exercise this new
tool in a scripted chained-call scenario.

Notice the pattern: every step lands in exactly the folder its hexagonal role
predicts — application logic in `core/`, the port update touches both ends of
`adapters/outbound/storage/`, the new route is the driving HTTP adapter, and
the new tool spans `mcp_server`'s own inbound/outbound pair. Nothing required
guessing where a change belongs.

## Troubleshooting checklist

- **Agent prints "Cannot reach the API"** → start `uvicorn adapters.inbound.http.main:app --port 8000` first.
- **Agent prints "Cannot reach Ollama"** → `ollama serve` isn't running, or `OLLAMA_HOST`/`OLLAMA_MODEL` point somewhere wrong.
- **Agent prints "Cannot reach the MCP server"** → almost always means the subprocess command (`sys.executable -m mcp_server.adapters.inbound.server`) failed to launch — check you're running from the project root so that module path resolves, and that the venv is activated.
- **MCP tool call fails with "Workspace API is unavailable"** → the MCP server subprocess started fine, but it can't reach the API — check `API_BASE_URL` is actually being passed into the subprocess environment (Chapter 7).
- **Model produces malformed JSON in fallback mode** → expected occasionally with small models; the agent reports this clearly via `MalformedToolCallError` rather than crashing (Chapter 8) — try a model with native tool-calling support (`qwen3.5:9b`, `mistral:latest`) instead.

## Where to go next in the code

If you want to keep exploring past what these chapters cover, the most
interesting next reads are:
- `mcp.types` (in the installed `mcp` package) to see the full `Tool`/`CallToolResult` shapes `agent/adapters/outbound/mcp_client.py` consumes.
- FastMCP's own docs (gofastmcp.com) for features this project doesn't use yet — resources, prompts, HTTP/SSE transport, auth.
- Ollama's `/api/chat` docs for the exact native tool-calling response shape `agent/adapters/outbound/ollama_client.py` parses.
