import pytest

from agent.adapters.outbound.ollama_client import ChatResult
from agent.tui import LocalOpsApp
from textual.widgets import DataTable, Input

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
        "input_schema": {"type": "object", "properties": {"status": {"type": "string"}}, "required": []},
    },
    {
        "name": "list_notes",
        "description": "List notes",
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "list_decisions",
        "description": "List decisions",
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
]


class FakeMcpClient:
    def __init__(self, tools: list[dict], call_results: dict[str, object]) -> None:
        self._tools = tools
        self._call_results = call_results
        self.calls: list[tuple[str, dict]] = []

    async def connect(self) -> None:
        pass

    async def close(self) -> None:
        pass

    async def __aenter__(self) -> "FakeMcpClient":
        await self.connect()
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.close()

    async def list_tools(self) -> list[dict]:
        return self._tools

    async def call_tool(self, name: str, arguments: dict):
        self.calls.append((name, arguments))
        return self._call_results.get(name, [])


class FakeOllamaClient:
    def __init__(self, scripted_responses: list[ChatResult]) -> None:
        self._responses = list(scripted_responses)

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> ChatResult:
        return self._responses.pop(0)


def _make_app(mcp_client: FakeMcpClient, ollama_client: FakeOllamaClient) -> LocalOpsApp:
    return LocalOpsApp(mcp_client=mcp_client, ollama_client=ollama_client)


@pytest.mark.asyncio
async def test_app_populates_panels_on_mount() -> None:
    mcp_client = FakeMcpClient(
        TOOLS,
        call_results={
            "list_tasks": [{"id": "t1", "title": "Existing task", "status": "open"}],
            "list_notes": [{"id": "n1", "title": "Existing note", "body": "note body"}],
            "list_decisions": [{"id": "d1", "title": "Existing decision", "rationale": "why"}],
        },
    )
    app = _make_app(mcp_client, FakeOllamaClient([]))

    async with app.run_test() as pilot:
        await pilot.pause()

        tasks_table = app.query_one("#tasks_table", DataTable)
        notes_table = app.query_one("#notes_table", DataTable)
        decisions_table = app.query_one("#decisions_table", DataTable)

        assert tasks_table.row_count == 1
        assert tasks_table.get_row_at(0) == ["Existing task", "open"]
        assert notes_table.row_count == 1
        assert decisions_table.row_count == 1


@pytest.mark.asyncio
async def test_submitting_a_message_creates_task_and_refreshes_panels() -> None:
    mcp_client = FakeMcpClient(
        TOOLS,
        call_results={
            "list_tasks": [{"id": "t1", "title": "New task from chat", "status": "open"}],
            "list_notes": [],
            "list_decisions": [],
            "create_task": {"id": "t1", "title": "New task from chat", "status": "open"},
        },
    )
    ollama_client = FakeOllamaClient(
        [
            ChatResult(
                content="",
                tool_calls=[{"name": "create_task", "arguments": {"title": "New task from chat"}}],
                used_native_tool_calling=True,
            ),
            ChatResult(content="Created the task.", tool_calls=[], used_native_tool_calling=True),
        ]
    )
    app = _make_app(mcp_client, ollama_client)

    async with app.run_test() as pilot:
        await pilot.pause()

        chat_input = app.query_one("#chat_input", Input)
        chat_input.focus()
        await pilot.pause()
        chat_input.value = "create a task"
        await pilot.press("enter")
        await pilot.pause()
        # let the worker running run_agent_turn + panel refresh finish
        await pilot.pause(0.2)

        assert ("create_task", {"title": "New task from chat"}) in mcp_client.calls

        tasks_table = app.query_one("#tasks_table", DataTable)
        assert tasks_table.row_count == 1
        assert tasks_table.get_row_at(0) == ["New task from chat", "open"]
