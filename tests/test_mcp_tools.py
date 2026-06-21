import pytest
from fastmcp.exceptions import ToolError

import mcp_server.adapters.inbound.server as server_module
from mcp_server.adapters.outbound.api_client import ApiUnavailableError


class FakeApiClient:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def create_note(self, title, body="", tags=None):
        self.calls.append(("create_note", title, body, tags))
        return {"id": "note-1", "title": title, "body": body, "tags": tags}

    def list_notes(self):
        self.calls.append(("list_notes",))
        return [{"id": "note-1", "title": "x"}]

    def search_notes(self, query):
        self.calls.append(("search_notes", query))
        return [{"id": "note-1", "title": "match"}]

    def create_task(self, title, description=""):
        self.calls.append(("create_task", title, description))
        return {"id": "task-1", "title": title, "description": description, "status": "open"}

    def list_tasks(self, status=None):
        self.calls.append(("list_tasks", status))
        return [{"id": "task-1", "title": "x", "status": "open"}]

    def complete_task(self, task_id):
        self.calls.append(("complete_task", task_id))
        return {"id": task_id, "status": "done"}

    def create_decision(self, title, rationale="", tags=None):
        self.calls.append(("create_decision", title, rationale, tags))
        return {"id": "dec-1", "title": title, "rationale": rationale}

    def list_decisions(self):
        self.calls.append(("list_decisions",))
        return [{"id": "dec-1", "title": "x"}]

    def get_summary(self):
        self.calls.append(("get_summary",))
        return {"open_task_count": 1}


@pytest.fixture
def fake_client(monkeypatch: pytest.MonkeyPatch) -> FakeApiClient:
    fake = FakeApiClient()
    monkeypatch.setattr(server_module, "_get_client", lambda: fake)
    return fake


def test_create_note_calls_api_with_exact_arguments(fake_client: FakeApiClient) -> None:
    result = server_module.create_note.fn(title="Title", body="Body", tags=["a"])
    assert fake_client.calls == [("create_note", "Title", "Body", ["a"])]
    assert result == {"id": "note-1", "title": "Title", "body": "Body", "tags": ["a"]}


def test_list_notes_calls_api(fake_client: FakeApiClient) -> None:
    result = server_module.list_notes.fn()
    assert fake_client.calls == [("list_notes",)]
    assert result == [{"id": "note-1", "title": "x"}]


def test_search_notes_calls_api(fake_client: FakeApiClient) -> None:
    result = server_module.search_notes.fn(query="design")
    assert fake_client.calls == [("search_notes", "design")]
    assert result == [{"id": "note-1", "title": "match"}]


def test_create_task_calls_api(fake_client: FakeApiClient) -> None:
    result = server_module.create_task.fn(title="Do thing")
    assert fake_client.calls == [("create_task", "Do thing", "")]
    assert result["title"] == "Do thing"


def test_list_tasks_calls_api(fake_client: FakeApiClient) -> None:
    server_module.list_tasks.fn(status="open")
    assert fake_client.calls == [("list_tasks", "open")]


def test_complete_task_calls_api(fake_client: FakeApiClient) -> None:
    result = server_module.complete_task.fn(task_id="task-1")
    assert fake_client.calls == [("complete_task", "task-1")]
    assert result["status"] == "done"


def test_create_decision_calls_api(fake_client: FakeApiClient) -> None:
    server_module.create_decision.fn(title="Decide", rationale="why")
    assert fake_client.calls == [("create_decision", "Decide", "why", [])]


def test_list_decisions_calls_api(fake_client: FakeApiClient) -> None:
    server_module.list_decisions.fn()
    assert fake_client.calls == [("list_decisions",)]


def test_get_workspace_summary_calls_api(fake_client: FakeApiClient) -> None:
    result = server_module.get_workspace_summary.fn()
    assert fake_client.calls == [("get_summary",)]
    assert result == {"open_task_count": 1}


def test_tool_raises_clear_error_when_api_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class UnavailableClient:
        def create_note(self, **kwargs):
            raise ApiUnavailableError("Cannot reach API at http://127.0.0.1:8000")

    monkeypatch.setattr(server_module, "_get_client", lambda: UnavailableClient())

    with pytest.raises(ToolError, match="Workspace API is unavailable"):
        server_module.create_note.fn(title="x")
