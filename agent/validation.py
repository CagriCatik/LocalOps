import json
from dataclasses import dataclass


class UnknownToolError(Exception):
    pass


class MalformedToolCallError(Exception):
    pass


@dataclass
class ParsedToolCall:
    name: str
    arguments: dict


def parse_json_fallback_tool_call(text: str) -> ParsedToolCall | None:
    stripped = text.strip()
    try:
        data = json.loads(stripped)
    except json.JSONDecodeError:
        return None

    if not isinstance(data, dict) or "tool" not in data:
        return None

    if "arguments" not in data or not isinstance(data["arguments"], dict):
        raise MalformedToolCallError(
            f"Tool call for {data.get('tool')!r} is missing a valid 'arguments' object"
        )

    return ParsedToolCall(name=data["tool"], arguments=data["arguments"])


def validate_tool_call(name: str, arguments: dict, known_tools: dict[str, dict]) -> None:
    if name not in known_tools:
        raise UnknownToolError(f"Unknown tool: {name!r}")

    schema = known_tools[name]
    required = schema.get("required", [])
    missing = [field for field in required if field not in arguments]
    if missing:
        raise MalformedToolCallError(f"Missing required arguments for {name!r}: {missing}")

    properties = schema.get("properties", {})
    unexpected = [arg for arg in arguments if arg not in properties]
    if unexpected:
        raise MalformedToolCallError(f"Unexpected arguments for {name!r}: {unexpected}")
