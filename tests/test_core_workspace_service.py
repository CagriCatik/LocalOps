import pytest

from adapters.outbound.storage.memory_storage import InMemoryStorage
from core.domain.errors import NotFoundError, ValidationError
from core.domain.models import TaskStatus
from core.workspace_service import WorkspaceService


@pytest.fixture
def service() -> WorkspaceService:
    return WorkspaceService(InMemoryStorage())


def test_create_and_list_notes(service: WorkspaceService) -> None:
    service.create_note(title="First", body="hello world", tags=["api"])
    notes = service.list_notes()
    assert len(notes) == 1
    assert notes[0].title == "First"


def test_create_note_requires_title(service: WorkspaceService) -> None:
    with pytest.raises(ValidationError):
        service.create_note(title="")


def test_search_notes_matches_title_body_and_tags(service: WorkspaceService) -> None:
    service.create_note(title="API design", body="discuss endpoints")
    service.create_note(title="Unrelated", body="nothing here", tags=["api-design"])
    service.create_note(title="Other", body="totally different")

    results = service.search_notes("api")
    titles = {n.title for n in results}
    assert titles == {"API design", "Unrelated"}


def test_create_and_list_tasks(service: WorkspaceService) -> None:
    service.create_task(title="Write tests")
    tasks = service.list_tasks()
    assert len(tasks) == 1
    assert tasks[0].status == TaskStatus.OPEN


def test_list_tasks_filters_by_status(service: WorkspaceService) -> None:
    open_task = service.create_task(title="Open task")
    done_task = service.create_task(title="Done task")
    service.complete_task(done_task.id)

    open_tasks = service.list_tasks(status=TaskStatus.OPEN)
    done_tasks = service.list_tasks(status=TaskStatus.DONE)

    assert [t.id for t in open_tasks] == [open_task.id]
    assert [t.id for t in done_tasks] == [done_task.id]


def test_complete_task_marks_done(service: WorkspaceService) -> None:
    task = service.create_task(title="Finish me")
    completed = service.complete_task(task.id)
    assert completed.status == TaskStatus.DONE
    assert completed.completed_at is not None


def test_complete_task_unknown_id_raises_not_found(service: WorkspaceService) -> None:
    with pytest.raises(NotFoundError):
        service.complete_task("does-not-exist")


def test_create_and_list_decisions(service: WorkspaceService) -> None:
    service.create_decision(title="Use MCP", rationale="Standard protocol")
    decisions = service.list_decisions()
    assert len(decisions) == 1
    assert decisions[0].title == "Use MCP"


def test_get_summary_counts(service: WorkspaceService) -> None:
    service.create_note(title="Note 1")
    service.create_decision(title="Decision 1")
    open_task = service.create_task(title="Open")
    done_task = service.create_task(title="Done")
    service.complete_task(done_task.id)

    summary = service.get_summary()

    assert summary.open_task_count == 1
    assert summary.done_task_count == 1
    assert summary.total_notes == 1
    assert summary.total_decisions == 1
    assert len(summary.recent_notes) == 1
    assert len(summary.recent_decisions) == 1
