# LocalOps

A fully local personal work assistant that demonstrates a local HTTP API, an MCP server built on
top of it, and a local Ollama-backed tool-calling agent that uses the MCP tools to manage notes,
tasks, and decisions. No cloud LLMs, no API keys — everything runs on your machine.

The codebase follows **Hexagonal Architecture (Ports & Adapters)**: `core/` defines the application
and the ports it needs; everything else is an adapter plugged into one of those ports, grouped by
direction (`inbound/` = drives the application, `outbound/` = driven by it).

For a deep, chapter-by-chapter walkthrough of how everything works — including
MCP/FastMCP concepts, the agent's tool-calling loop, and how to add a new tool
end-to-end — see [`docs/README.md`](docs/README.md).

## Quickstart

Three terminals, run in this order, all from the project root (`c:\Users\mccat\Desktop\LocalOps`):

```bash
# 0. one-time setup
python -m venv .venv
.venv\Scripts\activate          # PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
ollama pull qwen3.5:9b          # if you don't already have it

# Terminal 1 — start the API (owns the data)
uvicorn adapters.inbound.http.main:app --port 8000

# Terminal 2 — make sure Ollama is running
ollama serve                    # skip if it's already running as a service

# Terminal 3 — run the agent with a natural-language request
python -m agent.cli "Add a task to test the MCP server and show me all open tasks."

# ...or launch the full-screen TUI instead of one-shot CLI calls:
python -m agent.tui
```

The agent (and the TUI) spawn the MCP server themselves as a subprocess (you don't start
`mcp_server` separately for this) — they just need the API (terminal 1) and Ollama (terminal 2)
reachable. See "Running each layer independently" below for how to run `mcp_server` standalone
too, e.g. to inspect its tools.

**Or, on Windows, skip the three-terminal dance:**

```
launcher.bat
```

starts the API in its own window if one isn't already running, warns (without blocking) if Ollama
isn't reachable, and then launches the TUI. Pass a message instead to run the one-shot CLI:

```
launcher.bat "Add a task to test the MCP server and show me all open tasks."
```

## The TUI

```
python -m agent.tui
```

launches a full-screen terminal app (built with [`textual`](https://textual.textualize.io/)):
live Tasks / Notes / Decisions panels across the top, a scrolling transcript of agent responses
and tool calls, and a chat box at the bottom for natural-language requests — the same
tool-calling agent the CLI uses, just kept running for a whole session instead of spawning a
fresh MCP subprocess per message. Press `r` to refresh the panels manually, `q` to quit.

It needs the same two things the CLI does: the API running (terminal 1) and Ollama running
(terminal 2).

## Architecture

```
core/                          <- the hexagon: domain models, business rules, and the ports it needs.
  domain/                         models.py, errors.py — zero framework deps at all.
  ports.py                       the Storage protocol — defined here because core is the consumer.
  workspace_service.py           the one business-logic class.

adapters/                      <- adapters for core's own hexagon.
  inbound/http/                   FastAPI app (driving adapter — HTTP drives core's use cases).
  outbound/storage/               JsonFileStorage / InMemoryStorage (driven adapters — implement core.ports.Storage).

mcp_server/                    <- a second, smaller hexagon: a thin MCP wrapper around the API.
  adapters/inbound/               the @mcp.tool definitions (driven by the MCP stdio protocol).
  adapters/outbound/              WorkspaceApiClient (driven adapter — calls the API over HTTP).

agent/                         <- a third hexagon: the tool-calling application.
  cli.py, tool_loop.py, ...       the application itself (driving entrypoint + orchestration).
  adapters/outbound/              McpToolClient, OllamaClient (driven adapters — MCP + Ollama).

tests/                         <- one test file per layer + failure-mode tests.
```

Dependency direction is strict and one-way:

```mermaid
flowchart LR
    core["core (zero deps)"]
    storage["adapters.outbound.storage"] --> core
    http["adapters.inbound.http"] --> core
    http --> storage
    mcp_inbound["mcp_server.adapters.inbound"] -->|api_client only| mcp_outbound["mcp_server.adapters.outbound"]
    agent_app["agent (cli, tool_loop)"] -->|mcp_client + ollama_client only| agent_outbound["agent.adapters.outbound"]
```

This means: the API works with zero knowledge of MCP. The MCP server has no business logic — every
tool body is a one-line call into its own outbound adapter (`mcp_server.adapters.outbound.api_client`).
The agent never imports `core` or `adapters.inbound.http` directly — it only ever talks to tools
through its own outbound MCP-client adapter, exactly like any other MCP client would. See
[`docs/01-architecture-overview.md`](docs/01-architecture-overview.md) for the full diagram,
including which imports are explicitly forbidden.

## Setup

1. Python 3.13+, then:

   ```
   pip install -r requirements.txt
   ```

2. Install and start [Ollama](https://ollama.com), then pull a tool-calling-capable model:

   ```
   ollama pull qwen3.5:9b
   ```

   `qwen3.5:9b` is the default model (set via `OLLAMA_MODEL`) and supports Ollama's native tool
   calling. `mistral:latest` also works. If you configure a model that does **not** support native
   tool calling, the agent automatically falls back to a JSON tool-call protocol (see
   "Tool-calling protocol" below) — no code changes needed.
3. Configure settings either in [`config.yaml`](config.yaml) (committed, shared defaults — edit
   `ollama.active_model` to switch models) or by copying `.env.example` to `.env` / exporting the
   variables in your shell (always takes precedence over `config.yaml`). See "Configuration" below
   for exactly when each one is read.

## Configuration

Three layers, in order of precedence (highest wins):

1. **Real environment variables** (including anything a `.env` file exported into your shell) —
   always win, regardless of how the process was started.
2. **[`config.yaml`](config.yaml)** — committed defaults, loaded automatically by `launcher.bat`
   or by any entrypoint run as `python -m ...` (`agent.cli`, `agent.tui`,
   `mcp_server.adapters.inbound.server`, `adapters.inbound.http.main`). Only fills in variables
   nobody has already set (`config_loader.py`). Use this to pick which Ollama model is active —
   add an entry under `ollama.models` after `ollama pull <model>`, then set `ollama.active_model`
   to its key.
3. **Built-in fallback defaults** hardcoded in the Python code (`qwen3.5:9b`,
   `http://127.0.0.1:8000`, etc.) — used if neither of the above set anything.

Not read if you start the API with a bare `uvicorn adapters.inbound.http.main:app ...` instead of
`python -m adapters.inbound.http.main` — those two commands do the same thing, but only the second
runs the module's `__main__` guard where `config.yaml` gets loaded.

## Running each layer independently

**API** (owns the data, runs standalone):

```
uvicorn adapters.inbound.http.main:app --port 8000
```

**MCP server** (standalone — boots fine even with no API running; tool *calls* need the API up):

```
python -m mcp_server.adapters.inbound.server
```

**Agent** (spawns its own MCP server subprocess; requires the API running in another terminal):

```
python -m agent.cli "Add a task to test the MCP server and show me all open tasks."
```

**TUI** (same requirements as the agent, but stays open for a whole session — see "The TUI" above):

```
python -m agent.tui
```

## Example workflows

With the API running and Ollama running with `qwen3.5:9b` pulled:

```
python -m agent.cli "Add a task to test the MCP server and show me all open tasks."
```

-> calls `create_task`, then `list_tasks`, and reports the new task plus current open tasks.

```
python -m agent.cli "Find decisions related to Ollama."
```

-> calls `list_decisions` (or `search_notes`-style filtering) and summarizes matches.

```
python -m agent.cli "What should I work on next?"
```

-> calls `get_workspace_summary` and/or `list_tasks` and gives a suggestion grounded in real data.

```
python -m agent.cli "Search my notes for API design problems."
```

-> calls `search_notes` with the relevant keywords.

The agent only ever reports information that a tool actually returned — it does not invent notes,
tasks, or decisions.

## Tool-calling protocol

The agent first tries Ollama's native tool-calling API (the `tools=` parameter on `/api/chat`). If
the model doesn't return native tool calls, the agent falls back to asking the model to respond with
raw JSON of the form:

```json
{
  "tool": "create_task",
  "arguments": {
    "title": "Review MCP architecture"
  }
}
```

In both paths, every tool call is validated before execution (`agent/validation.py`): unknown tool
names are rejected, and missing/unexpected arguments are rejected — the tool is only ever invoked
through `agent/adapters/outbound/mcp_client.py` after passing validation.

## Testing

```
pytest
```

Most tests run without any live API/MCP/Ollama process — each layer is tested against fakes or
in-memory storage. A separate `test_e2e.py` exercises the real, fully-wired stack (real HTTP API,
real MCP subprocess, and — when a local Ollama with the configured model is reachable — the real
agent loop too, skipping automatically otherwise):

| Test file | Proves |
|---|---|
| `test_core_workspace_service.py` | Business logic is correct, independent of HTTP/MCP/Ollama |
| `test_api.py` | The API works without MCP (pure `TestClient` + in-memory storage) |
| `test_mcp_tools.py` | MCP tools call their outbound API-client adapter with exact arguments, no business logic in `mcp_server/` |
| `test_agent_validation.py` | Bad tool names and malformed arguments are rejected |
| `test_agent_tool_loop.py` | The agent selects tools, chains multiple tool calls in order, supports the JSON fallback protocol, and never hallucinates results not returned by a tool |
| `test_failure_modes.py` | API-unavailable and Ollama-unavailable errors produce clear messages instead of raw exceptions/stack traces |
| `test_tui.py` | The TUI connects, populates its panels, and routes chat input through the same agent loop — using fake MCP/Ollama clients |
| `test_e2e.py` | The real API + real MCP subprocess work together end-to-end; the real agent loop completes the README's worked examples when Ollama is reachable |

## Troubleshooting

- **"Cannot reach the API"**: start it with `uvicorn adapters.inbound.http.main:app --port 8000` in another terminal.
- **"Cannot reach Ollama"**: make sure `ollama serve` is running and the model in `OLLAMA_MODEL` has
  been pulled (`ollama pull qwen3.5:9b`).
- **Model doesn't support tool calling well**: the JSON-fallback protocol still works, but smaller
  models may produce malformed JSON — the agent will report this clearly rather than crash.

## Design notes

- No database — a single JSON file (`./data/workspace.json` by default) is enough at this scale,
  guarded by a lock and written atomically (temp file + rename).
- Storage is swappable: `core/ports.py` defines the `Storage` protocol; `JsonFileStorage`
  and `InMemoryStorage` (`adapters/outbound/storage/`) both implement it, and `WorkspaceService`
  only ever depends on the protocol.
- Ollama is swappable: `agent/adapters/outbound/ollama_client.py` is the only file that imports the
  `ollama` package.
- "Action items" and "project logs" from the original spec map directly onto `Task` and `Note`
  respectively — no separate near-duplicate models were introduced.
