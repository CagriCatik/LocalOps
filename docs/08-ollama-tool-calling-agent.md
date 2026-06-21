# Chapter 8 — The Ollama Tool-Calling Agent (`agent/`)

This is the layer that decides *which* MCP tool to call, with *what*
arguments, in response to a natural-language request — the one piece of the
puzzle that MCP/FastMCP (Chapters 5–7) deliberately don't provide an opinion
on.

## Native tool calling vs the JSON fallback

Modern Ollama models can expose **native tool calling**: you pass a list of
tool schemas to `/api/chat`, and if the model decides to use one, the response
comes back with a structured `tool_calls` field — the model emits a real
function-call object, not free-form text you have to parse yourself.

Not every local model supports this. The spec for this project requires a
fallback: if the model has no native tool calls to offer, fall back to asking
it (via the system prompt) to emit a specific JSON shape instead:

```json
{"tool": "create_task", "arguments": {"title": "Review MCP architecture"}}
```

`agent/adapters/outbound/ollama_client.py` is what detects which mode
actually happened, per response:

```python
native_calls = getattr(response.message, "tool_calls", None) or []
if native_calls:
    return ChatResult(..., used_native_tool_calling=True)
return ChatResult(..., tool_calls=[], used_native_tool_calling=False)
```

There's no model-name lookup table ("is `qwen3.5` a tool-calling model?") —
the detection is purely empirical, per response: did `tool_calls` come back
non-empty or not. This means the exact same code path handles a future model
swap with zero changes; if a model doesn't support tool calling at all, the
fallback prompt in `agent/prompts.py` simply does the work instead.

## `agent/adapters/outbound/ollama_client.py` — the only file that imports `ollama`

This file lives under `agent/adapters/outbound/` for the same reason
`mcp_client.py` does (Chapter 7): from the agent's perspective, Ollama is
something it drives out to — a second outbound adapter alongside the MCP one.

```python
class OllamaClient:
    def __init__(self, model: str, host: str = "http://localhost:11434") -> None:
        self._client = ollama.Client(host=host)

    def chat(self, messages, tools=None) -> ChatResult:
        try:
            response = self._client.chat(model=self._model, messages=messages, tools=tools)
        except Exception as exc:
            raise OllamaUnavailableError(f"Cannot reach Ollama at {self._host} ...") from exc
        ...
```

Every other failure Ollama could produce (connection refused because `ollama
serve` isn't running, DNS failure, timeout) is caught broadly and re-raised as
one project-specific `OllamaUnavailableError` with a message that names the
host and model. This is the "fail gracefully with a clear message" requirement
from the spec, satisfied in exactly one place — nothing downstream needs its
own try/except around an Ollama call, because nothing downstream calls
`ollama.Client` directly. This is also the only file that would need to change
if LocalOps swapped Ollama for a different local-LLM runtime.

## `agent/prompts.py` — the two system prompts

```python
def build_system_prompt(tool_schemas, native_tool_calling: bool) -> str:
    if native_tool_calling:
        return "You are a personal work assistant. Use the available tools ..."
    # otherwise: a longer prompt that lists every tool's name, description, and
    # full JSON schema inline, plus an explicit instruction to respond with
    # exactly {"tool": ..., "arguments": {...}} and nothing else when calling one
```

When native tool calling is in play, the tool schemas are passed to Ollama
through the API's own `tools=` parameter, so the system prompt can be short —
the model already "sees" the tools through the proper channel. In fallback
mode, the prompt has to *be* that channel: it spells out every tool's schema
as text, because there's no other way to tell a non-tool-calling model what's
available.

Both prompts contain the same anti-hallucination instruction: "Only use
information returned by tools; never invent notes, tasks, or decisions that
tools did not return." This is a soft mitigation — a small local model can
still ignore it — which is why the *real* enforcement is structural, in the
tool loop itself (next section), not just prompt text.

`build_tool_result_message` is the other half:

```python
def build_tool_result_message(tool_name, result) -> dict:
    return {"role": "tool", "name": tool_name, "content": json.dumps(result)}
```

This is what gets appended to the conversation after a tool runs — the
model's *only* source of truth about what actually happened.

## `agent/validation.py` — the one validation chokepoint

Two independent things happen here, and the spec asks for both, explicitly,
before any tool execution:

**1. Parsing the JSON-fallback format**, only invoked when native tool calling
didn't fire:

```python
def parse_json_fallback_tool_call(text: str) -> ParsedToolCall | None:
    try:
        data = json.loads(text.strip())
    except json.JSONDecodeError:
        return None  # not JSON at all -> treat as a plain final answer
    if not isinstance(data, dict) or "tool" not in data:
        return None  # JSON, but not shaped like a tool call -> also a final answer
    if "arguments" not in data or not isinstance(data["arguments"], dict):
        raise MalformedToolCallError(...)  # looks like an attempted tool call, but broken
    return ParsedToolCall(name=data["tool"], arguments=data["arguments"])
```

Notice the three-way outcome: `None` for "this is just the model's plain-text
answer," a raised `MalformedToolCallError` for "this was clearly *meant* to be
a tool call but is broken," and a `ParsedToolCall` for success. Collapsing
"not a tool call" and "a broken tool call" into the same `None` would make it
impossible to tell a deliberate text answer apart from a malformed tool-call
attempt — the agent loop needs to react very differently to each.

**2. Validating any tool call (regardless of which path produced it)** against
the tools the MCP server actually advertises:

```python
def validate_tool_call(name: str, arguments: dict, known_tools: dict[str, dict]) -> None:
    if name not in known_tools:
        raise UnknownToolError(f"Unknown tool: {name!r}")
    schema = known_tools[name]
    missing = [f for f in schema.get("required", []) if f not in arguments]
    if missing:
        raise MalformedToolCallError(f"Missing required arguments for {name!r}: {missing}")
    unexpected = [a for a in arguments if a not in schema.get("properties", {})]
    if unexpected:
        raise MalformedToolCallError(f"Unexpected arguments for {name!r}: {unexpected}")
```

This deliberately does *not* re-check argument **types** — e.g. it won't
notice that `title` was passed as an integer. That's FastMCP's job, on the
server side, when the call actually executes (Chapter 5/6) — re-implementing
full JSON-Schema type validation here would duplicate that check pointlessly.
What this function catches early, before a network round-trip even happens,
is: the model invented a tool name that doesn't exist, or it forgot/misnamed
an argument. Both native and JSON-fallback tool calls go through this exact
same function — there's no separate validation path per mode.

## `agent/tool_loop.py` — the orchestration

This is the file that ties everything above together into the actual
multi-turn conversation:

```mermaid
flowchart TD
    A[Start: list_tools from MCP] --> B[ollama_client.chat]
    B --> C{Tool calls present?}
    C -->|No - native and no JSON fallback parsed| D[Return final_answer]
    C -->|Yes| E[validate_tool_call]
    E -->|UnknownToolError / MalformedToolCallError| F[Feed error back as tool result]
    E -->|valid| G[mcp_client.call_tool]
    G -->|McpToolError| F
    G -->|McpUnavailableError| H[Return final_answer: lost connection]
    G -->|success| I[Append tool result to messages]
    F --> J{More turns left? MAX_TOOL_TURNS=5}
    I --> J
    J -->|yes| B
    J -->|no| K[Return: max turns reached]
```

Structurally, in code:

```python
async def run_agent_turn(user_message, ollama_client, mcp_client) -> AgentResult:
    tools_list = await mcp_client.list_tools()          # ask MCP what's available
    known_tools = {t["name"]: t["input_schema"] for t in tools_list}
    ollama_tool_schemas = [_to_ollama_tool_schema(t) for t in tools_list]

    messages = [system_prompt, user_message]
    for _ in range(MAX_TOOL_TURNS):                     # MAX_TOOL_TURNS = 5
        chat_result = ollama_client.chat(messages, tools=ollama_tool_schemas)
        pending_calls = chat_result.tool_calls or maybe_parse_json_fallback(...)
        if not pending_calls:
            return AgentResult(final_answer=chat_result.content, ...)  # done

        for call in pending_calls:
            validate_tool_call(call.name, call.arguments, known_tools)  # may raise
            result = await mcp_client.call_tool(call.name, call.arguments)
            messages.append(build_tool_result_message(call.name, result))
        # loop again: model sees the tool result(s) and decides what's next
```

A few things worth calling out explicitly:

- **The tool list is fetched fresh, every turn of `run_agent_turn`**, directly
  from the live MCP server (`mcp_client.list_tools()`) — not hardcoded
  anywhere in `agent/`. This is the payoff promised in Chapter 5: add a 9th
  tool to `mcp_server/adapters/inbound/server.py`, and the agent picks it up
  automatically, with no code change.
- **A single turn can contain multiple tool calls** (native tool calling can
  return several function calls in one response), and the loop also supports
  *sequential* chaining across turns (call → see result → model decides to
  call again). Both mechanisms are what let the spec's worked example —
  "Add a task ... and show me all open tasks" — work as two separate tool
  calls (`create_task`, then `list_tasks`) driven by the model itself, not by
  any hardcoded "if user says X then call A then B" logic.
- **Validation happens before every single `call_tool`**, for both native and
  fallback-parsed calls, in the same `try/except (UnknownToolError,
  MalformedToolCallError)` block. A rejected call never reaches
  `mcp_client.call_tool` — instead, an `{"error": ...}` result is fed back to
  the model as if it were a (failed) tool result, and the loop continues. The
  model gets a chance to recover (e.g. retry with a fixed tool name) rather
  than the whole turn crashing.
- **Three distinct "give up cleanly" exits**, each producing a clear
  `final_answer` instead of an exception escaping `run_agent_turn`:
  `McpUnavailableError` while listing tools or calling a tool, and
  `OllamaUnavailableError` while chatting. None of these ever propagate past
  `run_agent_turn` — by design, this function's return type is always an
  `AgentResult`, never an exception.
- **`MAX_TOOL_TURNS = 5`** is the loop's circuit breaker — if the model just
  keeps calling tools without ever producing a plain-text final answer, the
  loop stops after 5 turns and reports that explicitly, rather than running
  forever.

## `agent/cli.py` — the thin entrypoint

```python
async def main() -> None:
    ollama_client = OllamaClient(model=os.environ.get("OLLAMA_MODEL", "qwen3.5:9b"), ...)
    mcp_client = McpToolClient(
        command=sys.executable,
        args=["-m", "mcp_server.adapters.inbound.server"],
        env=_build_mcp_env(),
    )
    async with mcp_client:
        result = await run_agent_turn(" ".join(sys.argv[1:]), ollama_client, mcp_client)
    print(result.final_answer)
```

This file does no orchestration logic itself — it just constructs the two
clients (Ollama, MCP) and hands them to `run_agent_turn`, then prints the
answer. All the actual decision-making lives in `tool_loop.py`, which is
exactly why `tool_loop.py` can be unit-tested with fakes (Chapter 9) without
ever importing `agent/cli.py` or spawning a real subprocess.
