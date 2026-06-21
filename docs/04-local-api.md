# Chapter 4 — The Local API (`adapters/inbound/http/`)

This is a completely ordinary FastAPI app — and, in hexagonal terms, it's
core's **driving adapter**: HTTP requests are what drive `WorkspaceService`'s
use cases from the outside. It deliberately knows nothing about MCP, FastMCP,
or Ollama — if you deleted `mcp_server/` and `agent/` entirely, everything in
this chapter would still work, which is exactly what `tests/test_api.py`
proves ("the API works without MCP").

## `adapters/inbound/http/schemas.py` — the HTTP boundary's own vocabulary

```python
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
```

These are Pydantic models — the validation library lives here, at the edge,
not in `core` (Chapter 2 explains why). `Field(min_length=1)` is what makes
`POST /notes` with an empty title return `422 Unprocessable Entity`
automatically, before `WorkspaceService` is even called.

Note that `core.domain.models.Note` is never returned directly from a route — there
are explicit mapping functions:

```python
def from_note(note: Note) -> NoteResponse:
    return NoteResponse(id=note.id, title=note.title, body=note.body,
                         tags=note.tags, created_at=note.created_at)
```

This indirection means the HTTP response shape can evolve independently of the
domain model's shape (e.g. adding a computed `age_in_days` field to the API
response someday wouldn't require touching `core.domain.models.Note`).

## `adapters/inbound/http/dependencies.py` — wiring without a "manager" object

```python
@lru_cache
def get_workspace_service() -> WorkspaceService:
    storage_path = Path(os.environ.get("WORKSPACE_DATA_PATH", "./data/workspace.json"))
    storage = JsonFileStorage(storage_path)
    return WorkspaceService(storage)
```

`@lru_cache` (no arguments) turns this into a process-wide singleton — the
first call builds it, every later call (i.e. every request) gets the same
instance, all without a global variable or an app-startup event handler. Tests
replace this single function via FastAPI's dependency-override mechanism
(see Chapter 9), which is why `tests/conftest.py`'s `api_client` fixture can
swap in `InMemoryStorage` (from `adapters/outbound/storage/memory_storage.py`)
with one line and never touch the filesystem.

This file is also where the driving adapter (HTTP) reaches across to pick a
driven adapter (`JsonFileStorage`, from `adapters/outbound/storage/`) — the
one place in the whole project where "inbound" and "outbound" adapters for the
same hexagon are wired together.

## `adapters/inbound/http/routes.py` — one route, one service call, one mapping

Every route follows the same shape: parse (FastAPI/Pydantic did this for free)
→ call exactly one `WorkspaceService` method → map the result → return.

```python
@router.post("/tasks/{task_id}/complete", response_model=TaskResponse)
def complete_task(task_id: str, svc: WorkspaceService = Depends(get_workspace_service)) -> TaskResponse:
    task = svc.complete_task(task_id)
    return from_task(task)
```

There is no business logic here at all — not even an "if task already done,
do nothing" check. That decision (what completing a task means) lives in
`WorkspaceService.complete_task`, which is exactly where Chapter 2 said it
should.

The full route surface:

| Method | Path | Calls |
|---|---|---|
| POST | `/notes` | `create_note` |
| GET | `/notes` | `list_notes` |
| GET | `/notes/search?query=` | `search_notes` |
| POST | `/tasks` | `create_task` |
| GET | `/tasks?status=` | `list_tasks` |
| POST | `/tasks/{id}/complete` | `complete_task` |
| POST | `/decisions` | `create_decision` |
| GET | `/decisions` | `list_decisions` |
| GET | `/summary` | `get_summary` |

## `adapters/inbound/http/main.py` — exception translation and the standalone entrypoint

```python
app = FastAPI(title="LocalOps API")
app.include_router(router)

@app.exception_handler(NotFoundError)
def handle_not_found(request, exc) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": str(exc)})

@app.exception_handler(ValidationError)
def handle_validation_error(request, exc) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": str(exc)})
```

This is the **one** place `core.domain.errors.NotFoundError`/`ValidationError`
get turned into HTTP status codes. `WorkspaceService` itself never imports
`fastapi` — it just raises plain exceptions, and the driving adapter decides
what those mean over HTTP. The same exceptions could be mapped to a different
status scheme, or to gRPC error codes, or to a CLI exit code, without touching
`core` at all.

```python
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("adapters.inbound.http.main:app", host="127.0.0.1", port=8000, reload=False)
```

This is what makes "the API can be started independently" literally true —
`python -m adapters.inbound.http.main`, or the equivalent
`uvicorn adapters.inbound.http.main:app --port 8000`, boots the whole HTTP
server with nothing else running.

## What the API does *not* know

Nothing in `adapters/inbound/http/` imports `fastmcp`, `mcp`, or `ollama`. The
API has no idea it's about to be wrapped by an MCP server — it just answers
HTTP requests. This is what makes Chapter 6 (the MCP server) possible to build
as a thin client: the API is a complete, useful, independently-testable thing
on its own.
