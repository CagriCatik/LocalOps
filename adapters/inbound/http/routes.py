from fastapi import APIRouter, Depends, Query

from adapters.inbound.http.dependencies import get_workspace_service
from adapters.inbound.http.schemas import (
    DecisionCreateRequest,
    DecisionResponse,
    NoteCreateRequest,
    NoteResponse,
    TaskCreateRequest,
    TaskResponse,
    WorkspaceSummaryResponse,
    from_decision,
    from_note,
    from_summary,
    from_task,
)
from core.domain.models import TaskStatus
from core.workspace_service import WorkspaceService

router = APIRouter()


@router.post("/notes", response_model=NoteResponse)
def create_note(
    req: NoteCreateRequest, svc: WorkspaceService = Depends(get_workspace_service)
) -> NoteResponse:
    note = svc.create_note(title=req.title, body=req.body, tags=req.tags)
    return from_note(note)


@router.get("/notes", response_model=list[NoteResponse])
def list_notes(svc: WorkspaceService = Depends(get_workspace_service)) -> list[NoteResponse]:
    return [from_note(n) for n in svc.list_notes()]


@router.get("/notes/search", response_model=list[NoteResponse])
def search_notes(
    query: str = Query(min_length=1), svc: WorkspaceService = Depends(get_workspace_service)
) -> list[NoteResponse]:
    return [from_note(n) for n in svc.search_notes(query)]


@router.post("/tasks", response_model=TaskResponse)
def create_task(
    req: TaskCreateRequest, svc: WorkspaceService = Depends(get_workspace_service)
) -> TaskResponse:
    task = svc.create_task(title=req.title, description=req.description)
    return from_task(task)


@router.get("/tasks", response_model=list[TaskResponse])
def list_tasks(
    status: str | None = None, svc: WorkspaceService = Depends(get_workspace_service)
) -> list[TaskResponse]:
    status_filter = TaskStatus(status) if status else None
    return [from_task(t) for t in svc.list_tasks(status=status_filter)]


@router.post("/tasks/{task_id}/complete", response_model=TaskResponse)
def complete_task(
    task_id: str, svc: WorkspaceService = Depends(get_workspace_service)
) -> TaskResponse:
    task = svc.complete_task(task_id)
    return from_task(task)


@router.post("/decisions", response_model=DecisionResponse)
def create_decision(
    req: DecisionCreateRequest, svc: WorkspaceService = Depends(get_workspace_service)
) -> DecisionResponse:
    decision = svc.create_decision(title=req.title, rationale=req.rationale, tags=req.tags)
    return from_decision(decision)


@router.get("/decisions", response_model=list[DecisionResponse])
def list_decisions(
    svc: WorkspaceService = Depends(get_workspace_service),
) -> list[DecisionResponse]:
    return [from_decision(d) for d in svc.list_decisions()]


@router.get("/summary", response_model=WorkspaceSummaryResponse)
def get_summary(
    svc: WorkspaceService = Depends(get_workspace_service),
) -> WorkspaceSummaryResponse:
    return from_summary(svc.get_summary())
