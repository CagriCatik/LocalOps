import json

import pytest

from agent.adapters.outbound.mcp_client import McpToolError, McpUnavailableError
from agent.adapters.outbound.ollama_client import ChatResult
from agent.tool_loop import run_agent_turn

TOOLS = [
    {
        "name": "create_task",
        "description": "Create a task",
        "input_schema": {
            "type": "object",
            "properties": {"title": {"type": "string"}},
            "required": ["title"],
        },
    },
    {
        "name": "list_tasks",
        "description": "List tasks",
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
]


class FakeMcpClient:
    def __init__(self, tools: list[dict], call_results: dict[str, dict] | None = None) -> None:
        self._tools = tools
        self._call_results = call_results or {}
        self.calls: list[tuple[str, dict]] = []
        self.list_tools_error: Exception | None = None

    async def list_tools(self) -> list[dict]:
        if self.list_tools_error:
            raise self.list_tools_error
        return self._tools

    async def call_tool(self, name: str, arguments: dict) -> dict:
        self.calls.append((name, arguments))
        if name in self._call_results:
            result = self._call_results[name]
            if isinstance(result, Exception):
                raise result
            return result
        return {}


class FakeOllamaClient:
    def __init__(self, scripted_responses: list[ChatResult]) -> None:
        self._responses = list(scripted_responses)
        self.chat_calls: list[list[dict]] = []
        self.error: Exception | None = None

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> ChatResult:
        self.chat_calls.append([dict(m) for m in messages])
        if self.error:
            raise self.error
        return self._responses.pop(0)


@pytest.mark.asyncio
async def test_single_tool_call_then_final_answer() -> None:
    mcp_client = FakeMcpClient(TOOLS, call_results={"create_task": {"id": "t1", "title": "x"}})
    ollama_client = FakeOllamaClient(
        [
            ChatResult(
                content="",
                tool_calls=[{"name": "create_task", "arguments": {"title": "x"}}],
                used_native_tool_calling=True,
            ),
            ChatResult(content="Created task x.", tool_calls=[], used_native_tool_calling=True),
        ]
    )

    result = await run_agent_turn("create a task", ollama_client, mcp_client)

    assert result.final_answer == "Created task x."
    assert mcp_client.calls == [("create_task", {"title": "x"})]
    assert len(result.tool_calls_made) == 1


@pytest.mark.asyncio
async def test_chained_tool_calls_in_order() -> None:
    mcp_client = FakeMcpClient(
        TOOLS,
        call_results={
            "create_task": {"id": "t1", "title": "x", "status": "open"},
            "list_tasks": [{"id": "t1", "title": "x", "status": "open"}],
        },
    )
    ollama_client = FakeOllamaClient(
        [
            ChatResult(
                content="",
                tool_calls=[{"name": "create_task", "arguments": {"title": "x"}}],
                used_native_tool_calling=True,
            ),
            ChatResult(
                content="",
                tool_calls=[{"name": "list_tasks", "arguments": {}}],
                used_native_tool_calling=True,
            ),
            ChatResult(content="Created task x; 1 open task.", tool_calls=[], used_native_tool_calling=True),
        ]
    )

    result = await run_agent_turn(
        "Add a task to test the MCP server and show me all open tasks.", ollama_client, mcp_client
    )

    assert [name for name, _ in mcp_client.calls] == ["create_task", "list_tasks"]
    assert [c["name"] for c in result.tool_calls_made] == ["create_task", "list_tasks"]
    assert result.final_answer == "Created task x; 1 open task."


@pytest.mark.asyncio
async def test_json_fallback_tool_call_executes_like_native() -> None:
    mcp_client = FakeMcpClient(TOOLS, call_results={"create_task": {"id": "t1", "title": "x"}})
    ollama_client = FakeOllamaClient(
        [
            ChatResult(
                content='{"tool": "create_task", "arguments": {"title": "x"}}',
                tool_calls=[],
                used_native_tool_calling=False,
            ),
            ChatResult(content="Done.", tool_calls=[], used_native_tool_calling=False),
        ]
    )

    result = await run_agent_turn("create a task", ollama_client, mcp_client)

    assert mcp_client.calls == [("create_task", {"title": "x"})]
    assert result.final_answer == "Done."


@pytest.mark.asyncio
async def test_tool_result_is_fed_back_to_model_unmodified() -> None:
    mcp_client = FakeMcpClient(TOOLS, call_results={"create_task": {"id": "t1", "title": "real-data"}})
    ollama_client = FakeOllamaClient(
        [
            ChatResult(
                content="",
                tool_calls=[{"name": "create_task", "arguments": {"title": "x"}}],
                used_native_tool_calling=True,
            ),
            ChatResult(content="Done.", tool_calls=[], used_native_tool_calling=True),
        ]
    )

    await run_agent_turn("create a task", ollama_client, mcp_client)

    second_turn_messages = ollama_client.chat_calls[1]
    tool_messages = [m for m in second_turn_messages if m.get("role") == "tool"]
    assert len(tool_messages) == 1
    assert json.loads(tool_messages[0]["content"]) == {"id": "t1", "title": "real-data"}


@pytest.mark.asyncio
async def test_unknown_tool_name_is_rejected_before_execution() -> None:
    mcp_client = FakeMcpClient(TOOLS)
    ollama_client = FakeOllamaClient(
        [
            ChatResult(
                content="",
                tool_calls=[{"name": "delete_everything", "arguments": {}}],
                used_native_tool_calling=True,
            ),
            ChatResult(content="I could not do that.", tool_calls=[], used_native_tool_calling=True),
        ]
    )

    result = await run_agent_turn("do something bad", ollama_client, mcp_client)

    assert mcp_client.calls == []
    assert result.tool_calls_made[0]["result"]["error"]
    assert result.final_answer == "I could not do that."


@pytest.mark.asyncio
async def test_mcp_tool_error_is_fed_back_without_crashing() -> None:
    mcp_client = FakeMcpClient(
        TOOLS, call_results={"create_task": McpToolError("API request failed")}
    )
    ollama_client = FakeOllamaClient(
        [
            ChatResult(
                content="",
                tool_calls=[{"name": "create_task", "arguments": {"title": "x"}}],
                used_native_tool_calling=True,
            ),
            ChatResult(content="The task could not be created.", tool_calls=[], used_native_tool_calling=True),
        ]
    )

    result = await run_agent_turn("create a task", ollama_client, mcp_client)

    assert result.final_answer == "The task could not be created."
    assert result.tool_calls_made[0]["result"] == {"error": "API request failed"}


@pytest.mark.asyncio
async def test_mcp_unavailable_during_list_tools_returns_clear_message() -> None:
    mcp_client = FakeMcpClient(TOOLS)
    mcp_client.list_tools_error = McpUnavailableError("subprocess failed to start")
    ollama_client = FakeOllamaClient([])

    result = await run_agent_turn("anything", ollama_client, mcp_client)

    assert "Cannot reach the MCP server" in result.final_answer
    assert result.tool_calls_made == []
