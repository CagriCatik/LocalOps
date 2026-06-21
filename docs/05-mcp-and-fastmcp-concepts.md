# Chapter 5 — MCP & FastMCP, the Concepts

This chapter explains what the Model Context Protocol (MCP) actually is, the
problem it solves, and what the `fastmcp` library does for you versus what
LocalOps still has to build itself. Read this before Chapter 6 — the
implementation will make a lot more sense once the vocabulary is in place.

## The problem MCP solves

Before MCP, every AI app that wanted an LLM to call "tools" (functions, APIs,
databases) invented its own way to describe those tools and wire them up.
A tool built for one chatbot framework couldn't be reused by another agent
runtime without rewriting the integration. MCP standardizes this: it's an
open protocol (originally from Anthropic, now broadly adopted) for exposing
**tools**, **resources**, and **prompts** from a server to any MCP-compatible
client — so the same MCP server can be plugged into Claude Desktop, a custom
agent like the one in this repo, or any other MCP client, unmodified.

The core idea: an **MCP server** advertises a list of tools (name,
description, JSON-schema-typed parameters). An **MCP client** asks the server
"what tools do you have?" (`list_tools`), and later says "run this one with
these arguments" (`call_tool`). The server runs the tool and sends back a
result. Crucially, the client doesn't need to know *how* the tool is
implemented — only its name and schema.

```mermaid
sequenceDiagram
    participant Client as MCP Client
    participant Server as MCP Server

    Client->>Server: list_tools()
    Server-->>Client: [create_task, list_tasks, ...] (name + description + JSON Schema)
    Client->>Server: call_tool("create_task", {"title": "..."})
    Server-->>Client: {"id": "...", "title": "..."}
```

## Transports: stdio vs HTTP

MCP defines the *message format* (JSON-RPC under the hood) but is transport-
agnostic. The two transports you'll see most often:

- **stdio** — the client spawns the server as a **subprocess** and talks to it
  over the subprocess's stdin/stdout. No network port, no HTTP server. This is
  the natural fit for "a tool that runs locally next to the client," and it's
  what LocalOps uses: `agent/cli.py` spawns
  `python -m mcp_server.adapters.inbound.server` as a child process every
  time it runs.
- **HTTP/SSE (or streamable HTTP)** — the server runs as its own long-lived
  process with a port, and clients connect over HTTP. This is the right choice
  when the MCP server needs to be shared by multiple clients, run remotely, or
  outlive any single client.

LocalOps uses stdio because the MCP server's only job is to be a thin wrapper
around the (already-running) HTTP API — there's no reason to give it its own
port too.

## What FastMCP actually does for you

The official low-level `mcp` Python SDK lets you build an MCP server, but you'd
write a fair amount of boilerplate by hand: registering tool handlers, building
JSON Schema for each tool's parameters from scratch, handling the stdio
transport loop yourself, etc.

`fastmcp` is a higher-level framework on top of that SDK. The headline feature
LocalOps relies on is **schema inference from a plain Python function**:

```python
@mcp.tool
def create_note(title: str, body: str = "", tags: list[str] | None = None) -> dict:
    """Create a note in the workspace.

    Args:
        title: Short title for the note.
        body: Free-text note content.
        tags: Optional list of tags.
    """
    ...
```

From this one decorated function, FastMCP derives:

- the tool's **name** (`create_note`, from the function name),
- its **description** (from the docstring's summary line),
- its **input JSON Schema** — `title` is required (no default), `body` and
  `tags` are optional (they have defaults), and the types (`str`, `list[str] |
  None`) become the schema's `type`/`items`/`anyOf` entries.

This is "input validation via typed parameters" in practice: you never
hand-write a JSON Schema dict, and you never hand-write argument-type checking
in the tool body — FastMCP validates incoming arguments against the inferred
schema *before* your function body runs, and rejects calls that don't match.

The other thing FastMCP gives you for free is the **stdio server loop itself**:
calling `mcp.run()` starts listening on stdin/stdout, dispatches incoming
`list_tools`/`call_tool` requests to your decorated functions, and serializes
the return value back as an MCP tool result — all without LocalOps writing any
JSON-RPC framing code.

## What FastMCP does *not* do for you (and what LocalOps had to add)

- **It doesn't know about your business logic or your API.** FastMCP only
  cares about the function signature and what the function returns. Calling
  out to `WorkspaceApiClient` over HTTP, and turning HTTP errors into clear
  tool errors, is entirely LocalOps' own code (`mcp_server/adapters/inbound/server.py`,
  Chapter 6).
- **It doesn't give you an LLM that calls tools.** FastMCP (and MCP generally)
  is purely the *server* side: "here are some tools, call them by name." The
  decision of *which* tool to call, with *what* arguments, in response to a
  natural-language request, is entirely the job of the LLM plus the agent loop
  that drives it (Chapter 8) — MCP/FastMCP have no opinion about that at all.
- **It doesn't validate cross-field business rules.** FastMCP's schema
  validation checks types and required-ness (was `title` provided, is it a
  string). It does not know that an empty-but-present `title=""` should be
  rejected — that's still `WorkspaceService._require_nonempty`'s job, several
  layers downstream, reached via a normal HTTP 422 from the API.

## Tool results: text content blocks

One detail that matters when reading `adapters/mcp_client.py` (Chapter 7): an
MCP `call_tool` result isn't "a JSON value" at the protocol level — it's a
list of **content blocks** (the MCP spec supports text, images, and other
content types), plus an `isError` flag. FastMCP, by default, serializes a
Python `dict`/`list` return value from your tool function into a single text
content block containing its JSON representation. So on the client side,
getting the actual `dict` back means: pull out the text block, and
`json.loads()` it. This isn't a LocalOps-specific quirk — it's how you consume
any FastMCP tool's structured return value from the client side.

## Why a separate MCP server process instead of "just call the API client
directly from the agent"?

This is worth asking explicitly. The agent *could* skip MCP entirely and just
construct a `WorkspaceApiClient` itself. The reason this project goes through
MCP anyway is that MCP is what makes the tool surface **swappable and
inspectable independent of the agent's code**:

- Any MCP-compatible client (Claude Desktop, an IDE assistant, a different
  agent framework) can point at `mcp_server/adapters/inbound/server.py` and
  get the exact same 9 tools, with the exact same schemas, with zero code
  shared with `agent/`.
- The agent's tool-calling loop (Chapter 8) is written entirely against the
  *generic* shape `list_tools()` / `call_tool(name, args)` — it has no
  `create_task`/`list_tasks` methods hardcoded anywhere. Add a 9th tool to
  `mcp_server/adapters/inbound/server.py` and the agent can use it with no
  code change at all (see Chapter 10 for a worked example of adding a tool).

That second point is the real payoff: the agent loop is tool-agnostic by
construction, because MCP gave it a uniform way to discover and call tools it
has never seen before.
