from dataclasses import dataclass, field

from agent.adapters.outbound.mcp_client import McpToolClient, McpToolError, McpUnavailableError
from agent.adapters.outbound.ollama_client import OllamaClient, OllamaUnavailableError
from agent.prompts import build_system_prompt, build_tool_result_message
from agent.validation import (
    MalformedToolCallError,
    UnknownToolError,
    parse_json_fallback_tool_call,
    validate_tool_call,
)

MAX_TOOL_TURNS = 5


@dataclass
class AgentResult:
    final_answer: str
    tool_calls_made: list[dict] = field(default_factory=list)


def _to_ollama_tool_schema(tool: dict) -> dict:
    return {
        "type": "function",
        "function": {
            "name": tool["name"],
            "description": tool["description"],
            "parameters": tool["input_schema"],
        },
    }


async def run_agent_turn(
    user_message: str,
    ollama_client: OllamaClient,
    mcp_client: McpToolClient,
) -> AgentResult:
    try:
        tools_list = await mcp_client.list_tools()
    except McpUnavailableError as exc:
        return AgentResult(final_answer=f"Cannot reach the MCP server: {exc}")

    known_tools = {tool["name"]: tool["input_schema"] for tool in tools_list}
    ollama_tool_schemas = [_to_ollama_tool_schema(tool) for tool in tools_list]

    system_prompt = build_system_prompt(tools_list, native_tool_calling=True)
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_message},
    ]

    tool_calls_made: list[dict] = []

    for _ in range(MAX_TOOL_TURNS):
        try:
            chat_result = ollama_client.chat(messages, tools=ollama_tool_schemas)
        except OllamaUnavailableError as exc:
            return AgentResult(
                final_answer=f"Cannot reach Ollama: {exc}", tool_calls_made=tool_calls_made
            )

        pending_calls = chat_result.tool_calls

        if not pending_calls and not chat_result.used_native_tool_calling:
            try:
                parsed = parse_json_fallback_tool_call(chat_result.content)
            except MalformedToolCallError as exc:
                return AgentResult(
                    final_answer=f"Model produced a malformed tool call: {exc}",
                    tool_calls_made=tool_calls_made,
                )
            if parsed is not None:
                pending_calls = [{"name": parsed.name, "arguments": parsed.arguments}]

        if not pending_calls:
            return AgentResult(final_answer=chat_result.content, tool_calls_made=tool_calls_made)

        messages.append({"role": "assistant", "content": chat_result.content})

        for call in pending_calls:
            name, arguments = call["name"], call["arguments"]

            try:
                validate_tool_call(name, arguments, known_tools)
            except (UnknownToolError, MalformedToolCallError) as exc:
                error_result = {"error": str(exc)}
                messages.append(build_tool_result_message(name, error_result))
                tool_calls_made.append({"name": name, "arguments": arguments, "result": error_result})
                continue

            try:
                result = await mcp_client.call_tool(name, arguments)
            except McpToolError as exc:
                result = {"error": str(exc)}
            except McpUnavailableError as exc:
                return AgentResult(
                    final_answer=f"Lost connection to the MCP server: {exc}",
                    tool_calls_made=tool_calls_made,
                )

            messages.append(build_tool_result_message(name, result))
            tool_calls_made.append({"name": name, "arguments": arguments, "result": result})

    return AgentResult(
        final_answer="Reached the maximum number of tool-call turns without a final answer.",
        tool_calls_made=tool_calls_made,
    )
