import pytest

from mcp_server.adapters.outbound.api_client import ApiUnavailableError, WorkspaceApiClient
from agent.adapters.outbound.mcp_client import McpToolClient, McpUnavailableError
from agent.adapters.outbound.ollama_client import OllamaClient, OllamaUnavailableError
from agent.adapters.outbound.ollama_client import ChatResult
from agent.tool_loop import run_agent_turn


def test_api_client_unreachable_host_raises_clear_error() -> None:
    client = WorkspaceApiClient("http://127.0.0.1:1", timeout=1.0)
    with pytest.raises(ApiUnavailableError, match="Cannot reach API"):
        client.get_summary()


@pytest.mark.asyncio
async def test_mcp_client_bad_command_raises_clear_error() -> None:
    client = McpToolClient(command="this-binary-does-not-exist", args=[])
    with pytest.raises(McpUnavailableError):
        await client.connect()


def test_ollama_client_unreachable_host_raises_clear_error() -> None:
    client = OllamaClient(model="x", host="http://127.0.0.1:1")
    with pytest.raises(OllamaUnavailableError, match="Cannot reach Ollama"):
        client.chat([{"role": "user", "content": "hi"}])


@pytest.mark.asyncio
async def test_agent_reports_clear_message_when_mcp_unavailable() -> None:
    class UnavailableMcpClient:
        async def list_tools(self):
            raise McpUnavailableError("no such process")

    class UnusedOllamaClient:
        def chat(self, messages, tools=None):
            raise AssertionError("should not be called when MCP is unavailable")

    result = await run_agent_turn("anything", UnusedOllamaClient(), UnavailableMcpClient())

    assert "Cannot reach the MCP server" in result.final_answer


@pytest.mark.asyncio
async def test_agent_reports_clear_message_when_ollama_unavailable() -> None:
    class WorkingMcpClient:
        async def list_tools(self):
            return []

    class UnavailableOllamaClient:
        def chat(self, messages, tools=None):
            raise OllamaUnavailableError("Cannot reach Ollama at http://127.0.0.1:1")

    result = await run_agent_turn("anything", UnavailableOllamaClient(), WorkingMcpClient())

    assert "Cannot reach Ollama" in result.final_answer
