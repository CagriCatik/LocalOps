import pytest

from agent.validation import (
    MalformedToolCallError,
    UnknownToolError,
    parse_json_fallback_tool_call,
    validate_tool_call,
)

KNOWN_TOOLS = {
    "create_task": {
        "type": "object",
        "properties": {"title": {"type": "string"}, "description": {"type": "string"}},
        "required": ["title"],
    },
    "list_tasks": {
        "type": "object",
        "properties": {"status": {"type": "string"}},
        "required": [],
    },
}


def test_validate_tool_call_accepts_known_tool_with_required_args() -> None:
    validate_tool_call("create_task", {"title": "x"}, KNOWN_TOOLS)


def test_validate_tool_call_rejects_unknown_tool() -> None:
    with pytest.raises(UnknownToolError):
        validate_tool_call("delete_everything", {}, KNOWN_TOOLS)


def test_validate_tool_call_rejects_missing_required_argument() -> None:
    with pytest.raises(MalformedToolCallError):
        validate_tool_call("create_task", {}, KNOWN_TOOLS)


def test_validate_tool_call_rejects_unexpected_argument() -> None:
    with pytest.raises(MalformedToolCallError):
        validate_tool_call("create_task", {"title": "x", "bogus_arg": 1}, KNOWN_TOOLS)


def test_validate_tool_call_accepts_tool_with_no_required_args() -> None:
    validate_tool_call("list_tasks", {}, KNOWN_TOOLS)


def test_parse_json_fallback_returns_none_for_plain_text() -> None:
    assert parse_json_fallback_tool_call("This is just a plain text answer.") is None


def test_parse_json_fallback_returns_none_for_non_tool_json() -> None:
    assert parse_json_fallback_tool_call('{"some_other_key": 1}') is None


def test_parse_json_fallback_parses_valid_tool_call() -> None:
    parsed = parse_json_fallback_tool_call('{"tool": "create_task", "arguments": {"title": "x"}}')
    assert parsed is not None
    assert parsed.name == "create_task"
    assert parsed.arguments == {"title": "x"}


def test_parse_json_fallback_raises_on_missing_arguments_key() -> None:
    with pytest.raises(MalformedToolCallError):
        parse_json_fallback_tool_call('{"tool": "create_task"}')


def test_parse_json_fallback_raises_when_arguments_not_an_object() -> None:
    with pytest.raises(MalformedToolCallError):
        parse_json_fallback_tool_call('{"tool": "create_task", "arguments": "title=x"}')
