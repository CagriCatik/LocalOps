# LocalOps Documentation

This is a chapter-by-chapter walkthrough of the LocalOps codebase: a fully local
HTTP API + MCP server + Ollama tool-calling agent. It was built as a hands-on
tutorial for FastMCP, the Model Context Protocol (MCP), and how a local LLM can
be wired up to call tools through that protocol.

The codebase follows **Hexagonal Architecture (Ports & Adapters)**, composed
as three chained hexagons (`core`+its adapters, `mcp_server`, `agent`) — see
Chapter 1 for the full picture, including why the folders are named
`inbound`/`outbound`.

Read the chapters in order if you're new to MCP/FastMCP/tool-calling agents —
each one builds on the last, following the same dependency direction the code
itself uses (`core → adapters.inbound.http → mcp_server → agent`). Jump
straight to a chapter if you already know the basics and want the specifics
of how this project does it.

| # | Chapter | What it covers |
|---|---------|-----------------|
| 1 | [Architecture Overview](01-architecture-overview.md) | The three hexagons, why they're separated, the dependency rules |
| 2 | [Core Domain Layer](02-core-domain-layer.md) | Models, business rules, the `Storage` protocol |
| 3 | [Storage Adapters](03-storage-adapters.md) | In-memory vs JSON-file storage, atomic writes |
| 4 | [The Local API](04-local-api.md) | FastAPI app, routes, schemas, dependency injection |
| 5 | [MCP & FastMCP Concepts](05-mcp-and-fastmcp-concepts.md) | What MCP actually is, why it exists, what FastMCP does for you |
| 6 | [The MCP Server Implementation](06-mcp-server-implementation.md) | How LocalOps' 9 tools are defined, schema inference, error handling |
| 7 | [The MCP Client Adapter](07-mcp-client-adapter.md) | How the agent talks to the MCP server as a subprocess |
| 8 | [The Ollama Tool-Calling Agent](08-ollama-tool-calling-agent.md) | Native vs JSON-fallback tool calling, the agent loop, validation |
| 9 | [Testing Strategy](09-testing-strategy.md) | What's faked vs real at each layer, and why |
| 10 | [Running & Extending the Project](10-running-and-extending.md) | Day-to-day commands, env vars, how to add a new tool end-to-end |
| 11 | [The TUI](11-the-tui.md) | The full-screen terminal app, its panels, and a real asyncio/Textual gotcha it ran into |

If you only read one chapter, read **Chapter 5** — it explains the MCP/FastMCP
concepts that motivate the rest of the architecture.
