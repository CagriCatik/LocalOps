import functools
import os

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError

from mcp_server.adapters.outbound.api_client import ApiRequestError, ApiUnavailableError, WorkspaceApiClient

mcp = FastMCP("localops")


def _get_client() -> WorkspaceApiClient:
    base_url = os.environ.get("API_BASE_URL", "http://127.0.0.1:8000")
    return WorkspaceApiClient(base_url)


def _handle_api_errors(fn):
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except ApiUnavailableError as exc:
            raise ToolError(f"Workspace API is unavailable: {exc}") from exc
        except ApiRequestError as exc:
            raise ToolError(f"Workspace API request failed: {exc}") from exc

    return wrapper


@mcp.tool
@_handle_api_errors
def create_note(title: str, body: str = "", tags: list[str] | None = None) -> dict:
    """Create a note in the workspace.

    Args:
        title: Short title for the note.
        body: Free-text note content.
        tags: Optional list of tags.
    """
    return _get_client().create_note(title=title, body=body, tags=tags or [])


@mcp.tool
@_handle_api_errors
def list_notes() -> list[dict]:
    """List all notes in the workspace."""
    return _get_client().list_notes()


@mcp.tool
@_handle_api_errors
def search_notes(query: str) -> list[dict]:
    """Search notes by keyword (matches title, body, and tags)."""
    return _get_client().search_notes(query=query)


@mcp.tool
@_handle_api_errors
def create_task(title: str, description: str = "") -> dict:
    """Create a new open task."""
    return _get_client().create_task(title=title, description=description)


@mcp.tool
@_handle_api_errors
def list_tasks(status: str | None = None) -> list[dict]:
    """List tasks, optionally filtered by status ('open' or 'done')."""
    return _get_client().list_tasks(status=status)


@mcp.tool
@_handle_api_errors
def complete_task(task_id: str) -> dict:
    """Mark a task as done by its id."""
    return _get_client().complete_task(task_id=task_id)


@mcp.tool
@_handle_api_errors
def create_decision(title: str, rationale: str = "", tags: list[str] | None = None) -> dict:
    """Record a decision and its rationale."""
    return _get_client().create_decision(title=title, rationale=rationale, tags=tags or [])


@mcp.tool
@_handle_api_errors
def list_decisions() -> list[dict]:
    """List all recorded decisions."""
    return _get_client().list_decisions()


@mcp.tool
@_handle_api_errors
def get_workspace_summary() -> dict:
    """Get a summary of the workspace: open/done task counts, recent notes and decisions."""
    return _get_client().get_summary()


if __name__ == "__main__":
    from config_loader import load_config_into_env

    load_config_into_env()
    mcp.run()
