"""End-to-end tests that exercise the real, fully-wired stack instead of fakes.

Two tiers:

1. MCP-only round trips: a real uvicorn-served API + a real mcp_server
   subprocess talking real MCP stdio protocol. No Ollama required, so these
   run every time `pytest` is invoked.
2. Full agent flow: the same real API + real MCP subprocess, plus a real
   Ollama call. These automatically skip if Ollama (or the configured model)
   isn't reachable, and automatically run for real otherwise -- this is what
   lets `pytest` replicate the manual "start the API, run the agent CLI"
   steps from the README without any manual terminal juggling.
"""

import os
import socket
import sys
import threading
import time
from contextlib import closing

import httpx
import pytest
import uvicorn
from mcp.client.stdio import get_default_environment

from adapters.inbound.http.dependencies import get_workspace_service
from adapters.inbound.http.main import app
from agent.adapters.outbound.mcp_client import McpToolClient
from agent.adapters.outbound.ollama_client import OllamaClient
from agent.tool_loop import run_agent_turn

MCP_COMMAND = sys.executable
MCP_ARGS = ["-m", "mcp_server.adapters.inbound.server"]

OLLAMA_HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen3.5:9b")


def _free_port() -> int:
    with closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _wait_until_ready(base_url: str, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    last_exc: Exception | None = None
    while time.monotonic() < deadline:
        try:
            httpx.get(f"{base_url}/summary", timeout=0.5)
            return
        except httpx.TransportError as exc:
            last_exc = exc
            time.sleep(0.1)
    raise RuntimeError(f"API never became ready at {base_url}") from last_exc


def _mcp_env(api_base_url: str) -> dict[str, str]:
    env = get_default_environment()
    env["API_BASE_URL"] = api_base_url
    path = os.environ.get("PATH")
    if path:
        env["PATH"] = path
    return env


def _ollama_ready(host: str, model: str) -> bool:
    try:
        response = httpx.get(f"{host}/api/tags", timeout=1.0)
        response.raise_for_status()
    except httpx.HTTPError:
        return False
    available = {m["model"] for m in response.json().get("models", [])}
    return any(m == model or m.split(":")[0] == model.split(":")[0] for m in available)


OLLAMA_READY = _ollama_ready(OLLAMA_HOST, OLLAMA_MODEL)
requires_ollama = pytest.mark.skipif(
    not OLLAMA_READY,
    reason=f"Ollama not reachable at {OLLAMA_HOST} with model {OLLAMA_MODEL!r} pulled",
)


@pytest.fixture(scope="module")
def live_api_base_url(tmp_path_factory: pytest.TempPathFactory):
    """Boots the real FastAPI app on a real port, backed by a throwaway JSON file."""
    workspace_path = tmp_path_factory.mktemp("e2e") / "workspace.json"
    os.environ["WORKSPACE_DATA_PATH"] = str(workspace_path)
    get_workspace_service.cache_clear()

    port = _free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    base_url = f"http://127.0.0.1:{port}"
    _wait_until_ready(base_url)

    yield base_url

    server.should_exit = True
    thread.join(timeout=5)
    get_workspace_service.cache_clear()


def _mcp_client(live_api_base_url: str) -> McpToolClient:
    """Builds (but doesn't connect) a real MCP client for the live test API.

    Deliberately not a pytest fixture: `McpToolClient.connect()`/`close()`
    open and close an anyio task group internally (via the `mcp` SDK's
    `stdio_client`), and anyio's cancel scopes require __aenter__/__aexit__
    to run in the *same* asyncio task. Spanning that across a fixture's
    yield boundary lets pytest-asyncio resume the generator in a way that
    anyio sees as a different task, raising "Attempted to exit cancel scope
    in a different task than it was entered in" at teardown. Using `async
    with _mcp_client(...) as client:` directly inside each test keeps
    open/use/close in one coroutine, which avoids that entirely."""
    return McpToolClient(command=MCP_COMMAND, args=MCP_ARGS, env=_mcp_env(live_api_base_url))


@pytest.mark.asyncio
async def test_mcp_server_lists_all_nine_tools(live_api_base_url: str) -> None:
    async with _mcp_client(live_api_base_url) as client:
        tools = await client.list_tools()
    names = {tool["name"] for tool in tools}
    assert names == {
        "create_note",
        "list_notes",
        "search_notes",
        "create_task",
        "list_tasks",
        "complete_task",
        "create_decision",
        "list_decisions",
        "get_workspace_summary",
    }


@pytest.mark.asyncio
async def test_create_task_then_list_tasks_round_trip(live_api_base_url: str) -> None:
    async with _mcp_client(live_api_base_url) as client:
        created = await client.call_tool("create_task", {"title": "E2E: verify pipeline"})
        assert created["title"] == "E2E: verify pipeline"
        assert created["status"] == "open"

        tasks = await client.call_tool("list_tasks", {"status": "open"})
        assert any(task["id"] == created["id"] for task in tasks)

    # confirm it actually landed in the real API/storage, not just echoed back
    api_tasks = httpx.get(f"{live_api_base_url}/tasks").json()
    assert any(task["id"] == created["id"] for task in api_tasks)


@pytest.mark.asyncio
async def test_complete_task_and_create_decision_round_trip(live_api_base_url: str) -> None:
    async with _mcp_client(live_api_base_url) as client:
        created = await client.call_tool("create_task", {"title": "E2E: complete me"})
        completed = await client.call_tool("complete_task", {"task_id": created["id"]})
        assert completed["status"] == "done"

        decision = await client.call_tool(
            "create_decision",
            {"title": "E2E: use real MCP transport", "rationale": "exercise the full stack"},
        )
        decisions = await client.call_tool("list_decisions", {})
        assert any(d["id"] == decision["id"] for d in decisions)


@requires_ollama
@pytest.mark.asyncio
async def test_agent_end_to_end_add_task_and_list_open_tasks(live_api_base_url: str) -> None:
    """Automates the README worked example: start the API, run the agent CLI."""
    ollama_client = OllamaClient(model=OLLAMA_MODEL, host=OLLAMA_HOST)
    agent_mcp_client = McpToolClient(
        command=MCP_COMMAND, args=MCP_ARGS, env=_mcp_env(live_api_base_url)
    )

    async with agent_mcp_client:
        result = await run_agent_turn(
            "Add a task to test the MCP server and show me all open tasks.",
            ollama_client,
            agent_mcp_client,
        )

    assert result.final_answer
    assert not result.final_answer.startswith("Cannot reach")
    assert not result.final_answer.startswith("Reached the maximum")

    called_tools = {call["name"] for call in result.tool_calls_made}
    assert "create_task" in called_tools

    tasks = httpx.get(f"{live_api_base_url}/tasks").json()
    assert len(tasks) >= 1


@requires_ollama
@pytest.mark.asyncio
async def test_agent_end_to_end_finds_relevant_decision(live_api_base_url: str) -> None:
    """Automates the README worked example: 'Find decisions related to Ollama.'"""
    seed_client = McpToolClient(command=MCP_COMMAND, args=MCP_ARGS, env=_mcp_env(live_api_base_url))
    async with seed_client:
        await seed_client.call_tool(
            "create_decision",
            {
                "title": "Use Ollama for local LLM",
                "rationale": "Keeps the project fully local with no API keys",
            },
        )

    ollama_client = OllamaClient(model=OLLAMA_MODEL, host=OLLAMA_HOST)
    agent_mcp_client = McpToolClient(
        command=MCP_COMMAND, args=MCP_ARGS, env=_mcp_env(live_api_base_url)
    )
    async with agent_mcp_client:
        result = await run_agent_turn(
            "Find decisions related to Ollama.", ollama_client, agent_mcp_client
        )

    assert result.final_answer
    called_tools = {call["name"] for call in result.tool_calls_made}
    assert "list_decisions" in called_tools or "search_notes" in called_tools
