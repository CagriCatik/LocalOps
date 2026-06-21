import json


def build_system_prompt(tool_schemas: list[dict], native_tool_calling: bool) -> str:
    if native_tool_calling:
        return (
            "You are a personal work assistant. Use the available tools to answer the "
            "user's request. Only use information returned by tools; never invent notes, "
            "tasks, or decisions that tools did not return. When you have enough "
            "information, give a clear, concise final answer in plain text."
        )

    tool_list_text = "\n".join(
        f"- {tool['name']}: {tool['description']} Schema: {json.dumps(tool['input_schema'])}"
        for tool in tool_schemas
    )
    return (
        "You are a personal work assistant. You do not support native tool calling, so "
        "you must request tools using raw JSON.\n\n"
        "Available tools:\n"
        f"{tool_list_text}\n\n"
        "To call a tool, respond with ONLY a JSON object of the exact form:\n"
        '{"tool": "<tool_name>", "arguments": {"<arg>": "<value>"}}\n'
        "Do not add any other text when calling a tool.\n"
        "When you have enough information to answer the user, respond with plain text "
        "(not JSON) containing your final answer. Only use information returned by tools; "
        "never invent notes, tasks, or decisions that tools did not return."
    )


def build_tool_result_message(tool_name: str, result: object) -> dict:
    return {"role": "tool", "name": tool_name, "content": json.dumps(result)}
