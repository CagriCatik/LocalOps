from dataclasses import dataclass

import ollama


class OllamaUnavailableError(Exception):
    pass


@dataclass
class ChatResult:
    content: str
    tool_calls: list[dict]
    used_native_tool_calling: bool


class OllamaClient:
    def __init__(self, model: str, host: str = "http://localhost:11434") -> None:
        self._model = model
        self._host = host
        self._client = ollama.Client(host=host)

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> ChatResult:
        try:
            response = self._client.chat(model=self._model, messages=messages, tools=tools)
        except Exception as exc:
            raise OllamaUnavailableError(
                f"Cannot reach Ollama at {self._host} (model={self._model}): {exc}"
            ) from exc

        native_calls = getattr(response.message, "tool_calls", None) or []
        if native_calls:
            return ChatResult(
                content=response.message.content or "",
                tool_calls=[
                    {"name": call.function.name, "arguments": dict(call.function.arguments)}
                    for call in native_calls
                ],
                used_native_tool_calling=True,
            )
        return ChatResult(
            content=response.message.content or "",
            tool_calls=[],
            used_native_tool_calling=False,
        )
