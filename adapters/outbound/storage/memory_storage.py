from core.domain.models import Decision, Note, Task


class InMemoryStorage:
    def __init__(self) -> None:
        self._notes: list[Note] = []
        self._tasks: list[Task] = []
        self._decisions: list[Decision] = []

    def save_note(self, note: Note) -> None:
        self._notes.append(note)

    def get_notes(self) -> list[Note]:
        return list(self._notes)

    def save_task(self, task: Task) -> None:
        self._tasks.append(task)

    def get_tasks(self) -> list[Task]:
        return list(self._tasks)

    def get_task(self, task_id: str) -> Task | None:
        for task in self._tasks:
            if task.id == task_id:
                return task
        return None

    def update_task(self, task: Task) -> None:
        for index, existing in enumerate(self._tasks):
            if existing.id == task.id:
                self._tasks[index] = task
                return

    def save_decision(self, decision: Decision) -> None:
        self._decisions.append(decision)

    def get_decisions(self) -> list[Decision]:
        return list(self._decisions)
