import asyncio
import os
import sys

from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import DataTable, Footer, Header, Input, RichLog

from agent.adapters.outbound.mcp_client import McpToolClient, McpToolError, McpUnavailableError
from agent.adapters.outbound.ollama_client import OllamaClient
from agent.mcp_env import build_mcp_env
from agent.tool_loop import run_agent_turn


def _build_mcp_client() -> McpToolClient:
    return McpToolClient(
        command=sys.executable,
        args=["-m", "mcp_server.adapters.inbound.server"],
        env=build_mcp_env(),
    )


def _build_ollama_client() -> OllamaClient:
    model = os.environ.get("OLLAMA_MODEL", "qwen3.5:9b")
    host = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
    return OllamaClient(model=model, host=host)


class LocalOpsApp(App):
    """A full-screen terminal UI for LocalOps: live Tasks/Notes/Decisions
    panels plus a chat box wired to the same agent tool-calling loop the CLI
    uses. Talks to the workspace the same way the CLI does -- only through
    its own outbound adapters (McpToolClient, OllamaClient) -- it never
    imports core or adapters.inbound.http directly."""

    CSS = """
    #panels {
        height: 40%;
    }
    #panels > DataTable {
        width: 1fr;
        border: round $primary;
    }
    #transcript {
        height: 1fr;
        border: round $primary;
    }
    """

    BINDINGS = [
        Binding("r", "refresh_panels", "Refresh"),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(self, mcp_client: McpToolClient | None = None, ollama_client: OllamaClient | None = None) -> None:
        super().__init__()
        self._mcp_client = mcp_client or _build_mcp_client()
        self._ollama_client = ollama_client or _build_ollama_client()
        self._busy = False
        self._connected = asyncio.Event()
        self._stop_requested = asyncio.Event()
        self._connect_error: McpUnavailableError | None = None
        self._connection_task: asyncio.Task | None = None

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Horizontal(id="panels"):
            yield DataTable(id="tasks_table")
            yield DataTable(id="notes_table")
            yield DataTable(id="decisions_table")
        yield RichLog(id="transcript", wrap=True, markup=True)
        yield Input(placeholder="Ask LocalOps to do something...", id="chat_input")
        yield Footer()

    async def on_mount(self) -> None:
        self.title = "LocalOps"
        self.sub_title = f"model={os.environ.get('OLLAMA_MODEL', 'qwen3.5:9b')}"

        tasks_table = self.query_one("#tasks_table", DataTable)
        tasks_table.add_columns("Title", "Status")
        notes_table = self.query_one("#notes_table", DataTable)
        notes_table.add_columns("Title", "Body")
        decisions_table = self.query_one("#decisions_table", DataTable)
        decisions_table.add_columns("Title", "Rationale")

        transcript = self.query_one("#transcript", RichLog)

        # The mcp SDK's stdio_client opens an anyio task group, which requires
        # __aenter__/__aexit__ to run in the same asyncio task. Textual
        # dispatches on_mount and on_unmount as separate tasks, so connecting
        # here and closing in on_unmount would violate that and raise
        # "Attempted to exit cancel scope in a different task than it was
        # entered in". Instead, one dedicated background task owns the
        # connection for the app's entire lifetime: it opens the client,
        # signals readiness, waits for a shutdown signal, then closes the
        # client -- all without ever leaving that single task.
        self._connection_task = asyncio.create_task(self._maintain_mcp_connection())
        await self._connected.wait()

        if self._connect_error is not None:
            transcript.write(f"[red]Cannot reach the MCP server: {self._connect_error}[/red]")
            return

        transcript.write("[green]Connected to MCP server.[/green] Type a request below.")
        await self._refresh_panels()

    async def _maintain_mcp_connection(self) -> None:
        try:
            async with self._mcp_client:
                self._connected.set()
                await self._stop_requested.wait()
        except McpUnavailableError as exc:
            self._connect_error = exc
            self._connected.set()
        except Exception:
            # Once shutdown has been requested, an exception here means the
            # subprocess's stdio transport hit a teardown-time race while
            # tearing itself down (e.g. a reader task losing the pipe as the
            # subprocess exits) -- expected, not a real failure. Anything
            # raised *before* shutdown was requested is a genuine problem and
            # should propagate.
            if not self._stop_requested.is_set():
                raise

    async def on_unmount(self) -> None:
        self._stop_requested.set()
        if self._connection_task is not None:
            await self._connection_task

    def action_refresh_panels(self) -> None:
        self.run_worker(self._refresh_panels(), exclusive=False)

    async def _refresh_panels(self) -> None:
        transcript = self.query_one("#transcript", RichLog)
        try:
            tasks = await self._mcp_client.call_tool("list_tasks", {})
            notes = await self._mcp_client.call_tool("list_notes", {})
            decisions = await self._mcp_client.call_tool("list_decisions", {})
        except (McpToolError, McpUnavailableError) as exc:
            transcript.write(f"[red]Could not refresh panels: {exc}[/red]")
            return

        tasks_table = self.query_one("#tasks_table", DataTable)
        tasks_table.clear()
        for task in tasks:
            tasks_table.add_row(task["title"], task["status"])

        notes_table = self.query_one("#notes_table", DataTable)
        notes_table.clear()
        for note in notes:
            notes_table.add_row(note["title"], note["body"][:40])

        decisions_table = self.query_one("#decisions_table", DataTable)
        decisions_table.clear()
        for decision in decisions:
            decisions_table.add_row(decision["title"], decision["rationale"][:40])

    async def on_input_submitted(self, event: Input.Submitted) -> None:
        message = event.value.strip()
        if not message or self._busy:
            return
        event.input.value = ""
        self._handle_chat_message(message)

    @work(exclusive=True)
    async def _handle_chat_message(self, message: str) -> None:
        transcript = self.query_one("#transcript", RichLog)
        input_box = self.query_one("#chat_input", Input)
        self._busy = True
        input_box.disabled = True
        transcript.write(f"[bold cyan]> {message}[/bold cyan]")

        result = await run_agent_turn(message, self._ollama_client, self._mcp_client)

        for call in result.tool_calls_made:
            transcript.write(f"  [dim]✓ {call['name']}  {call['arguments']}[/dim]")
        transcript.write(result.final_answer)

        await self._refresh_panels()
        self._busy = False
        input_box.disabled = False
        input_box.focus()


if __name__ == "__main__":
    from config_loader import load_config_into_env

    load_config_into_env()
    LocalOpsApp().run()
