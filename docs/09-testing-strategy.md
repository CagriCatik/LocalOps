# Chapter 9 — Testing Strategy (`tests/`)

All 48 tests in this project run with **no live API, no live MCP server
subprocess, and no live Ollama** — `pytest` finishes in a few seconds. That's
not an accident; it falls directly out of the dependency rules from Chapter 1.
Each layer's tests only ever need a fake/in-memory stand-in for the layer
*below* it, never the real thing.

| Test file | Layer under test | What's real | What's faked |
|---|---|---|---|
| `test_core_workspace_service.py` | `core` | `WorkspaceService` | `InMemoryStorage` (this *is* the real in-memory adapter, just not the JSON one) |
| `test_api.py` | `adapters.inbound.http` | Full FastAPI app via `TestClient` | `InMemoryStorage` swapped in via `app.dependency_overrides` |
| `test_mcp_tools.py` | `mcp_server` | The actual `@mcp.tool` function bodies (via `.fn`) | A hand-written fake `WorkspaceApiClient`-shaped object |
| `test_agent_validation.py` | `agent/validation.py` | The real validation functions | Nothing — pure functions, no fakes needed at all |
| `test_agent_tool_loop.py` | `agent/tool_loop.py` | The real loop | `FakeMcpClient` + `FakeOllamaClient`, both scripted |
| `test_failure_modes.py` | `adapters` + `agent` | Real clients | Pointed at intentionally-unreachable hosts/commands |

## Why `test_api.py` proves "the API works without MCP"

```python
@pytest.fixture
def api_client(workspace_service: WorkspaceService) -> TestClient:
    app.dependency_overrides[get_workspace_service] = lambda: workspace_service
    yield TestClient(app)
    app.dependency_overrides.clear()
```

This file imports `adapters.inbound.http.main.app` and nothing from `mcp_server` or `agent` —
there's no `import mcp_server` anywhere in it. If you deleted `mcp_server/`
and `agent/` from the project entirely, this test file would still pass
unmodified. That's the literal proof, not just an architectural claim.

## Why `test_mcp_tools.py` proves "MCP tools call the API, with no business logic"

```python
class FakeApiClient:
    def create_task(self, title, description=""):
        self.calls.append(("create_task", title, description))
        return {"id": "task-1", "title": title, "description": description, "status": "open"}

def test_create_task_calls_api(fake_client):
    result = server_module.create_task.fn(title="Do thing")
    assert fake_client.calls == [("create_task", "Do thing", "")]
    assert result["title"] == "Do thing"
```

`server_module.create_task.fn` (recall Chapter 6: `.fn` is the
error-handling-wrapped function FastMCP wraps with `@mcp.tool`) is called
directly — no MCP protocol round-trip, no subprocess. `monkeypatch.setattr`
swaps `mcp_server.adapters.inbound.server._get_client` for a function
returning the fake. Two
assertions matter: the fake received *exactly* the arguments the tool function
was called with (proving the tool didn't transform or add to them — i.e. no
business logic), and the tool returned *exactly* what the fake returned
(proving no post-processing either). A third test makes the fake raise
`ApiUnavailableError` and asserts the tool raises `fastmcp.exceptions.ToolError`
with a clear message — proving Chapter 6's `_handle_api_errors` decorator
actually does its job.

## Why `test_agent_tool_loop.py` can prove chaining and "no hallucination" without a real LLM

```python
class FakeOllamaClient:
    def __init__(self, scripted_responses: list[ChatResult]) -> None:
        self._responses = list(scripted_responses)
    def chat(self, messages, tools=None) -> ChatResult:
        self.chat_calls.append([dict(m) for m in messages])
        return self._responses.pop(0)
```

`FakeOllamaClient` doesn't call any real model — it just plays back a
pre-scripted list of `ChatResult`s, one per call to `.chat()`. This lets a test
deterministically script *exactly* the scenario from the spec's worked
example — turn 1 returns a `create_task` tool call, turn 2 returns a
`list_tasks` tool call, turn 3 returns a plain-text final answer — without any
non-determinism from a real LLM:

```python
async def test_chained_tool_calls_in_order():
    ...
    result = await run_agent_turn("Add a task ... and show me all open tasks.", ollama_client, mcp_client)
    assert [name for name, _ in mcp_client.calls] == ["create_task", "list_tasks"]
```

The "no hallucination" test goes one step further — it inspects what the
*second* call to `ollama_client.chat()` actually received as input, and checks
that the tool-result message injected into the conversation contains exactly
the fake MCP client's return value:

```python
async def test_tool_result_is_fed_back_to_model_unmodified():
    ...
    second_turn_messages = ollama_client.chat_calls[1]
    tool_messages = [m for m in second_turn_messages if m.get("role") == "tool"]
    assert json.loads(tool_messages[0]["content"]) == {"id": "t1", "title": "real-data"}
```

This is the strongest test, architecturally: it doesn't just check the loop
"works," it checks the loop is *structurally incapable* of feeding the model
anything other than a real tool's real return value.

## `test_agent_validation.py` — no fakes at all

```python
def test_validate_tool_call_rejects_unknown_tool():
    with pytest.raises(UnknownToolError):
        validate_tool_call("delete_everything", {}, KNOWN_TOOLS)
```

`agent/validation.py` is pure functions over plain dicts — no I/O, no async,
no client objects. These tests don't need fakes because there's nothing to
fake; this is the fastest, simplest test file in the project, and it directly
satisfies the spec's "bad tool names are rejected" / "malformed tool arguments
are rejected" requirements.

## `test_failure_modes.py` — deliberately real, deliberately broken

```python
def test_api_client_unreachable_host_raises_clear_error():
    client = WorkspaceApiClient("http://127.0.0.1:1", timeout=1.0)
    with pytest.raises(ApiUnavailableError, match="Cannot reach API"):
        client.get_summary()
```

This file is the one place tests use *real* client objects — but pointed at
hosts/commands that are guaranteed to fail fast (port 1 is never listening; a
made-up command name can't be exec'd). This proves the actual error-handling
code paths in `mcp_server/adapters/outbound/api_client.py`,
`agent/adapters/outbound/mcp_client.py`, and
`agent/adapters/outbound/ollama_client.py` — not a mocked stand-in for them —
without making the test suite slow or flaky, since these failures happen
near-instantly (a refused connection, not a timeout-and-retry).

## Fixtures: `tests/conftest.py`

```python
@pytest.fixture
def workspace_service() -> WorkspaceService:
    return WorkspaceService(InMemoryStorage())

@pytest.fixture
def api_client(workspace_service) -> TestClient:
    app.dependency_overrides[get_workspace_service] = lambda: workspace_service
    yield TestClient(app)
    app.dependency_overrides.clear()
```

Two fixtures, shared by every test in `test_api.py`. The `app.dependency_overrides.clear()`
after `yield` matters — without it, the override would leak into the next test
in the same pytest session (FastAPI's override dict lives on the shared `app`
object).

## Running the suite

```
pytest
```

or, scoped to one layer while iterating:

```
pytest tests/test_agent_tool_loop.py -q
```

`pyproject.toml` sets `asyncio_mode = "auto"`, which is what lets `async def
test_...` functions (used throughout `test_agent_tool_loop.py` and
`test_failure_modes.py`, since `McpToolClient` and `run_agent_turn` are async)
actually run under pytest — `pytest-asyncio` auto-detects and awaits them.
The tests in this project still mark them with `@pytest.mark.asyncio`
explicitly for readability, but with `asyncio_mode = "auto"` that marker is
redundant, not required.
