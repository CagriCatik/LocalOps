# Chapter 2 — The Core Domain Layer (`core/`)

This is the only layer with **zero** dependencies on anything in this project
or any web/MCP/LLM framework. It imports nothing but the Python standard
library. That's not an aesthetic choice — it's what lets `WorkspaceService` be
unit-tested in milliseconds, with no server, no subprocess, and no network call
anywhere near it (see `tests/test_core_workspace_service.py`).

## `core/domain/models.py` — plain dataclasses, not Pydantic

```python
@dataclass
class Task:
    id: str
    title: str
    description: str
    status: TaskStatus
    created_at: datetime
    completed_at: datetime | None
```

These are `@dataclass`, not `pydantic.BaseModel`. Pydantic is a *validation and
serialization* concern — it belongs at the edges of the system where untrusted
input arrives (HTTP request bodies, in `adapters/inbound/http/schemas.py`). The
domain layer itself shouldn't need to know that Pydantic, or any other
validation library, exists. If LocalOps swapped FastAPI for Flask tomorrow,
`core/domain/models.py` and `core/workspace_service.py` would not need to
change at all — only `adapters/inbound/http/` (the driving adapter) would.

There's also no separate `ActionItem` or `ProjectLog` model, even though the
original spec mentions both concepts. A "project log" is just a `Note`; an
"action item" is just a `Task`. Adding near-duplicate models for synonyms would
be exactly the kind of unjustified abstraction the project's function rules
warn against — if a real distinction ever emerges (e.g. an action item needs a
`source_note_id` back-reference), that's a one-field addition to `Task`, not a
new model.

## `core/ports.py` — who owns the contract?

```python
class Storage(Protocol):
    def save_note(self, note: Note) -> None: ...
    def get_notes(self) -> list[Note]: ...
    def save_task(self, task: Task) -> None: ...
    def get_tasks(self) -> list[Task]: ...
    def get_task(self, task_id: str) -> Task | None: ...
    def update_task(self, task: Task) -> None: ...
    def save_decision(self, decision: Decision) -> None: ...
    def get_decisions(self) -> list[Decision]: ...
```

This `Protocol` (structural typing — any class with these methods satisfies it,
no inheritance required) is named `core/ports.py`, not `core/storage_interface.py`
— it's a deliberate naming choice that says exactly what it is in hexagonal terms:
**this is a port.** It lives in `core/`, not in `adapters/`. That placement is
deliberate: **the consumer of a port should own it, not the implementer.**
`WorkspaceService` is the thing that *needs* storage, so `core` defines exactly
the shape of storage it needs. `adapters/outbound/storage/json_storage.py` and
`adapters/outbound/storage/memory_storage.py` then both *implement* that shape
— they depend on `core`, not the other way around. This is the textbook
"ports and adapters" relationship: one port, two interchangeable driven
adapters plugged into it.

Notice the interface is boring: one method per concern
(`save_note`/`get_notes`/...), not a generic `save(entity)` / `query(filter)`.
A generic interface would be "clever" in exactly the way the project's function
rules forbid — it would hide what's actually being stored and make every call
site harder to read for no real flexibility gain at this scale.

## `core/workspace_service.py` — the one business-logic class

`WorkspaceService` takes a `Storage` in its constructor (constructor injection)
and exposes one small method per use case:

```python
class WorkspaceService:
    def __init__(self, storage: Storage) -> None:
        self._storage = storage

    def create_note(self, title, body="", tags=None) -> Note: ...
    def list_notes(self) -> list[Note]: ...
    def search_notes(self, query: str) -> list[Note]: ...
    def create_task(self, title, description="") -> Task: ...
    def list_tasks(self, status=None) -> list[Task]: ...
    def complete_task(self, task_id) -> Task: ...
    def create_decision(self, title, rationale="", tags=None) -> Decision: ...
    def list_decisions(self) -> list[Decision]: ...
    def get_summary(self, recent_limit=5) -> WorkspaceSummary: ...
```

Every method follows the same three-step shape: **validate → build/find a
model → call exactly one storage method → return.** For example:

```python
def complete_task(self, task_id: str) -> Task:
    task = self._storage.get_task(task_id)
    if task is None:
        raise NotFoundError(f"Task not found: {task_id}")
    task.status = TaskStatus.DONE
    task.completed_at = _now()
    self._storage.update_task(task)
    return task
```

`search_notes` is the one method with any real logic, and it's still just a
case-insensitive substring match over title, body, and tags — no fuzzy-matching
library, no search index. That's intentional: a tutorial project's search
feature should be obviously correct by reading it, not a black box.

`core/domain/errors.py` defines two plain exceptions — `NotFoundError` and
`ValidationError` — that `WorkspaceService` raises and that
`adapters/inbound/http/main.py` later translates into HTTP 404 / 422 responses
(Chapter 4). Keeping these as plain Python exceptions, rather than e.g. raising
`fastapi.HTTPException` from inside `core`, is exactly what keeps `core` free
of any web-framework import.

## Why this chapter matters for the MCP/agent chapters later

Every later layer (the HTTP adapter, `mcp_server`, `agent`) is, in one way or another, a
client of this same nine-method surface — just reached through a different
transport (an HTTP call, then an MCP tool call, then a model-generated tool
call). Understanding `WorkspaceService` first means the later chapters can focus
entirely on "how does this transport work," without re-explaining what
`create_task` actually does each time.
