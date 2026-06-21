from datetime import datetime

from pydantic import BaseModel, Field

from core.domain.models import Decision, Note, Task, WorkspaceSummary


class NoteCreateRequest(BaseModel):
    title: str = Field(min_length=1)
    body: str = ""
    tags: list[str] = []


class NoteResponse(BaseModel):
    id: str
    title: str
    body: str
    tags: list[str]
    created_at: datetime


class TaskCreateRequest(BaseModel):
    title: str = Field(min_length=1)
    description: str = ""


class TaskResponse(BaseModel):
    id: str
    title: str
    description: str
    status: str
    created_at: datetime
    completed_at: datetime | None


class DecisionCreateRequest(BaseModel):
    title: str = Field(min_length=1)
    rationale: str = ""
    tags: list[str] = []


class DecisionResponse(BaseModel):
    id: str
    title: str
    rationale: str
    tags: list[str]
    created_at: datetime


class WorkspaceSummaryResponse(BaseModel):
    open_task_count: int
    done_task_count: int
    total_notes: int
    total_decisions: int
    recent_notes: list[NoteResponse]
    recent_decisions: list[DecisionResponse]


def from_note(note: Note) -> NoteResponse:
    return NoteResponse(
        id=note.id, title=note.title, body=note.body, tags=note.tags, created_at=note.created_at
    )


def from_task(task: Task) -> TaskResponse:
    return TaskResponse(
        id=task.id,
        title=task.title,
        description=task.description,
        status=task.status.value,
        created_at=task.created_at,
        completed_at=task.completed_at,
    )


def from_decision(decision: Decision) -> DecisionResponse:
    return DecisionResponse(
        id=decision.id,
        title=decision.title,
        rationale=decision.rationale,
        tags=decision.tags,
        created_at=decision.created_at,
    )


def from_summary(summary: WorkspaceSummary) -> WorkspaceSummaryResponse:
    return WorkspaceSummaryResponse(
        open_task_count=summary.open_task_count,
        done_task_count=summary.done_task_count,
        total_notes=summary.total_notes,
        total_decisions=summary.total_decisions,
        recent_notes=[from_note(n) for n in summary.recent_notes],
        recent_decisions=[from_decision(d) for d in summary.recent_decisions],
    )
