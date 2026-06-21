import json
import os
import tempfile
import threading
from datetime import datetime
from pathlib import Path

from core.domain.models import Decision, Note, Task, TaskStatus


def _note_to_dict(note: Note) -> dict:
    return {
        "id": note.id,
        "title": note.title,
        "body": note.body,
        "tags": note.tags,
        "created_at": note.created_at.isoformat(),
    }


def _note_from_dict(d: dict) -> Note:
    return Note(
        id=d["id"],
        title=d["title"],
        body=d["body"],
        tags=d["tags"],
        created_at=datetime.fromisoformat(d["created_at"]),
    )


def _task_to_dict(task: Task) -> dict:
    return {
        "id": task.id,
        "title": task.title,
        "description": task.description,
        "status": task.status.value,
        "created_at": task.created_at.isoformat(),
        "completed_at": task.completed_at.isoformat() if task.completed_at else None,
    }


def _task_from_dict(d: dict) -> Task:
    return Task(
        id=d["id"],
        title=d["title"],
        description=d["description"],
        status=TaskStatus(d["status"]),
        created_at=datetime.fromisoformat(d["created_at"]),
        completed_at=datetime.fromisoformat(d["completed_at"]) if d["completed_at"] else None,
    )


def _decision_to_dict(decision: Decision) -> dict:
    return {
        "id": decision.id,
        "title": decision.title,
        "rationale": decision.rationale,
        "tags": decision.tags,
        "created_at": decision.created_at.isoformat(),
    }


def _decision_from_dict(d: dict) -> Decision:
    return Decision(
        id=d["id"],
        title=d["title"],
        rationale=d["rationale"],
        tags=d["tags"],
        created_at=datetime.fromisoformat(d["created_at"]),
    )


class JsonFileStorage:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()
        self._ensure_file()

    def _ensure_file(self) -> None:
        if not self._path.exists():
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._write({"notes": [], "tasks": [], "decisions": []})

    def _read(self) -> dict:
        with open(self._path, "r", encoding="utf-8") as f:
            return json.load(f)

    def _write(self, data: dict) -> None:
        directory = self._path.parent
        fd, tmp_path = tempfile.mkstemp(dir=directory, prefix=".workspace-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            os.replace(tmp_path, self._path)
        except Exception:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
            raise

    def save_note(self, note: Note) -> None:
        with self._lock:
            data = self._read()
            data["notes"].append(_note_to_dict(note))
            self._write(data)

    def get_notes(self) -> list[Note]:
        with self._lock:
            data = self._read()
            return [_note_from_dict(d) for d in data["notes"]]

    def save_task(self, task: Task) -> None:
        with self._lock:
            data = self._read()
            data["tasks"].append(_task_to_dict(task))
            self._write(data)

    def get_tasks(self) -> list[Task]:
        with self._lock:
            data = self._read()
            return [_task_from_dict(d) for d in data["tasks"]]

    def get_task(self, task_id: str) -> Task | None:
        with self._lock:
            data = self._read()
            for d in data["tasks"]:
                if d["id"] == task_id:
                    return _task_from_dict(d)
            return None

    def update_task(self, task: Task) -> None:
        with self._lock:
            data = self._read()
            for index, d in enumerate(data["tasks"]):
                if d["id"] == task.id:
                    data["tasks"][index] = _task_to_dict(task)
                    break
            self._write(data)

    def save_decision(self, decision: Decision) -> None:
        with self._lock:
            data = self._read()
            data["decisions"].append(_decision_to_dict(decision))
            self._write(data)

    def get_decisions(self) -> list[Decision]:
        with self._lock:
            data = self._read()
            return [_decision_from_dict(d) for d in data["decisions"]]
