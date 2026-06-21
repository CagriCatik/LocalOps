from datetime import datetime, timezone

from core.domain.errors import NotFoundError, ValidationError
from core.domain.models import Decision, Note, Task, TaskStatus, WorkspaceSummary, new_id
from core.ports import Storage


def _require_nonempty(value: str, field: str) -> None:
    if not value or not value.strip():
        raise ValidationError(f"{field} must not be empty")


def _now() -> datetime:
    return datetime.now(timezone.utc)


class WorkspaceService:
    def __init__(self, storage: Storage) -> None:
        self._storage = storage

    def create_note(self, title: str, body: str = "", tags: list[str] | None = None) -> Note:
        _require_nonempty(title, "title")
        note = Note(
            id=new_id(),
            title=title,
            body=body,
            tags=tags or [],
            created_at=_now(),
        )
        self._storage.save_note(note)
        return note

    def list_notes(self) -> list[Note]:
        return self._storage.get_notes()

    def search_notes(self, query: str) -> list[Note]:
        _require_nonempty(query, "query")
        needle = query.lower()
        return [
            note
            for note in self._storage.get_notes()
            if needle in note.title.lower()
            or needle in note.body.lower()
            or any(needle in tag.lower() for tag in note.tags)
        ]

    def create_task(self, title: str, description: str = "") -> Task:
        _require_nonempty(title, "title")
        task = Task(
            id=new_id(),
            title=title,
            description=description,
            status=TaskStatus.OPEN,
            created_at=_now(),
            completed_at=None,
        )
        self._storage.save_task(task)
        return task

    def list_tasks(self, status: TaskStatus | None = None) -> list[Task]:
        tasks = self._storage.get_tasks()
        if status is None:
            return tasks
        return [task for task in tasks if task.status == status]

    def complete_task(self, task_id: str) -> Task:
        task = self._storage.get_task(task_id)
        if task is None:
            raise NotFoundError(f"Task not found: {task_id}")
        task.status = TaskStatus.DONE
        task.completed_at = _now()
        self._storage.update_task(task)
        return task

    def create_decision(self, title: str, rationale: str = "", tags: list[str] | None = None) -> Decision:
        _require_nonempty(title, "title")
        decision = Decision(
            id=new_id(),
            title=title,
            rationale=rationale,
            tags=tags or [],
            created_at=_now(),
        )
        self._storage.save_decision(decision)
        return decision

    def list_decisions(self) -> list[Decision]:
        return self._storage.get_decisions()

    def get_summary(self, recent_limit: int = 5) -> WorkspaceSummary:
        tasks = self._storage.get_tasks()
        notes = self._storage.get_notes()
        decisions = self._storage.get_decisions()
        open_count = sum(1 for t in tasks if t.status == TaskStatus.OPEN)
        done_count = sum(1 for t in tasks if t.status == TaskStatus.DONE)
        recent_notes = sorted(notes, key=lambda n: n.created_at, reverse=True)[:recent_limit]
        recent_decisions = sorted(decisions, key=lambda d: d.created_at, reverse=True)[:recent_limit]
        return WorkspaceSummary(
            open_task_count=open_count,
            done_task_count=done_count,
            total_notes=len(notes),
            total_decisions=len(decisions),
            recent_notes=recent_notes,
            recent_decisions=recent_decisions,
        )
