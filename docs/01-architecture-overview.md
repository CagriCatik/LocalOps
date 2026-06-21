# Chapter 1 — Architecture Overview

## The two processes (and one script) that make up LocalOps

It's easy to read "API + MCP server + agent" as three servers. In practice there
are **two long-running server processes** and **one short-lived client script**:

| Process | What it is | How it talks | Who starts it |
|---|---|---|---|
| **API** (`adapters/inbound/http/main.py`) | A FastAPI/uvicorn HTTP server, port 8000 | HTTP/JSON | You, explicitly: `uvicorn adapters.inbound.http.main:app --port 8000` |
| **MCP server** (`mcp_server/adapters/inbound/server.py`) | A FastMCP server | stdio (stdin/stdout), no port | The agent, as a subprocess, each time it runs |
| **Agent** (`agent/cli.py`) | A one-shot CLI script | Talks to Ollama over HTTP, and to the MCP server over stdio | You, per request |

A single request flows like this:

```mermaid
sequenceDiagram
    actor You
    participant Agent as agent/cli.py
    participant Ollama as Ollama (local LLM)
    participant MCP as mcp_server (stdio subprocess)
    participant API as adapters.inbound.http (port 8000)
    participant Data as data/workspace.json

    You->>Agent: natural language request
    Agent->>MCP: spawn subprocess
    Agent->>MCP: list_tools()
    Agent->>Ollama: chat(messages, tools)
    Ollama-->>Agent: tool call (e.g. create_task)
    Agent->>MCP: call_tool("create_task", {...})
    MCP->>API: HTTP POST /tasks
    API->>Data: read/write JSON
    Data-->>API: updated data
    API-->>MCP: 200 OK + task JSON
    MCP-->>Agent: tool result
    Agent->>Ollama: chat (tool result appended)
    Ollama-->>Agent: final answer
    Agent-->>You: final answer
```

The MCP server doesn't *need* to be running before you start it — the agent
launches it fresh as a subprocess every time. But the **API does** need to be
running first, because MCP tool calls fail loudly (with a clear error, not a
crash) if they can't reach it.

## This is Hexagonal Architecture (Ports & Adapters) — and the folders say so

LocalOps is built as **three small hexagons chained together**, not one big
hexagon. Each hexagon has the same shape: an application core (or, for the
two thin ones, just an orchestration script) plus adapters grouped by
direction — `inbound/` for adapters that *drive* the application from the
outside, `outbound/` for adapters the application *drives* to reach the
outside world. The folder names spell this out directly:

```
core/                          the hexagon: domain models, business rules, and the ports it needs.
  domain/                         models.py, errors.py — zero framework deps at all.
  ports.py                       the Storage protocol — defined here because core is the consumer.
  workspace_service.py           the one business-logic class (the application/use-case layer).

adapters/                      adapters for core's hexagon.
  inbound/http/                   FastAPI app — the driving adapter. HTTP requests drive core's use cases.
  outbound/storage/               JsonFileStorage / InMemoryStorage — driven adapters implementing core.ports.Storage.

mcp_server/                    a second, smaller hexagon: a thin MCP wrapper around the API.
  adapters/inbound/               the @mcp.tool definitions — driven by the MCP stdio protocol (FastMCP dispatches into them).
  adapters/outbound/              WorkspaceApiClient — driven adapter, calls the first hexagon's API over HTTP.

agent/                         a third hexagon: the tool-calling application.
  cli.py, tool_loop.py, ...       the application itself: cli.py is the driving entrypoint, tool_loop.py is the orchestration logic.
  adapters/outbound/              McpToolClient, OllamaClient — driven adapters reaching MCP and Ollama.

tests/                         one test file per layer + failure-mode tests.
```

The biggest structural decision here: **`mcp_server` and `agent` are not
adapters living inside `core`'s hexagon — they're their own, separate, much
thinner hexagons**, each with its own `adapters/inbound/` and/or
`adapters/outbound/` subfolder. `mcp_server`'s "core" has shrunk to almost
nothing (its inbound tool functions *are* its application logic — one line
each, no separate use-case class needed); `agent`'s "core" is `tool_loop.py`
plus `validation.py`/`prompts.py`, sitting at the top of `agent/` the same
way `workspace_service.py` sits at the top of `core/`.

## Why split it this way?

A reasonable first instinct is "why not just let the MCP tools call `WorkspaceService`
directly, in-process, and skip the HTTP hop?" Two reasons this project deliberately
doesn't do that:

1. **The spec for this project explicitly asked for it** — to demonstrate that the
   API is a real, independently useful thing (you could point a web frontend, a
   CLI, or *any* MCP server at the same API), not an implementation detail of MCP.
2. **It's the structurally honest shape of most real MCP integrations.** In the
   real world, the thing you're exposing via MCP tools is very often an existing
   service with its own HTTP API (a ticketing system, a wiki, a CRM) that you do
   not control and cannot import as a Python library. Building this tutorial with
   that same boundary — MCP tools as a *thin client* of a service, never as the
   service itself — is the realistic pattern, even though here both sides happen
   to be Python.

## The dependency rule, and why it's enforced by hand

```mermaid
flowchart LR
    core["core (zero deps)"]
    storage["adapters.outbound.storage"] --> core
    http["adapters.inbound.http"] --> core
    http --> storage
    mcp_in["mcp_server.adapters.inbound"] -->|api_client only| mcp_out["mcp_server.adapters.outbound"]
    agent_app["agent (cli.py, tool_loop.py)"] -->|mcp_client + ollama_client only| agent_out["agent.adapters.outbound"]

    mcp_in -.->|NEVER| core
    mcp_in -.->|NEVER| http
    agent_app -.->|NEVER| core
    agent_app -.->|NEVER| http
    agent_app -.->|NEVER| mcp_in
```

Solid arrows are real imports; dashed arrows are explicitly forbidden ones —
included on the diagram precisely because they're the imports you'd reach for
by instinct ("just call `WorkspaceService` directly") and the architecture
deliberately blocks.

There's no dependency-injection framework or import-linter enforcing this — it's
enforced by discipline and by the fact that `mcp_server.adapters.inbound.server`
and `agent` simply have no reason to import `core`: they don't have a Python
object of any core type sitting in memory to operate on. Every interaction with
workspace data crosses a serialization boundary (HTTP JSON, or MCP tool-call
JSON) where a `Note`/`Task`/`Decision` dataclass has already become a plain
`dict`. This is what "MCP must not contain business logic" cashes out to
concretely: there's *no path* by which `mcp_server/adapters/inbound/server.py`
could call `WorkspaceService.create_task()` even if you wanted it to, without
adding an import that isn't there.

## Where each chapter fits

```
core/                            -> Chapter 2 (Core Domain Layer)
adapters/outbound/storage/       -> Chapter 3 (Storage Adapters)
adapters/inbound/http/           -> Chapter 4 (The Local API)
mcp_server/                      -> Chapters 5–6 (MCP/FastMCP concepts, then the implementation)
agent/adapters/outbound/         -> Chapter 7 (The MCP Client Adapter)
agent/ (cli.py, tool_loop.py, validation.py, prompts.py)  -> Chapter 8 (The Ollama Tool-Calling Agent)
tests/                           -> Chapter 9 (Testing Strategy)
```
