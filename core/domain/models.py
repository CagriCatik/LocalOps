from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
import uuid


def new_id() -> str:
    return uuid.uuid4().hex


class TaskStatus(str, Enum):
    OPEN = "open"
    DONE = "done"


@dataclass
class Note:
    id: str
    title: str
    body: str
    tags: list[str]
    created_at: datetime


@dataclass
class Task:
    id: str
    title: str
    description: str
    status: TaskStatus
    created_at: datetime
    completed_at: datetime | None


@dataclass
class Decision:
    id: str
    title: str
    rationale: str
    tags: list[str]
    created_at: datetime


@dataclass
class WorkspaceSummary:
    open_task_count: int
    done_task_count: int
    total_notes: int
    total_decisions: int
    recent_notes: list[Note]
    recent_decisions: list[Decision]
