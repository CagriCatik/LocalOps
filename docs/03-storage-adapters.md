# Chapter 3 — Storage Adapters (`adapters/outbound/storage/`)

Two implementations of the `Storage` port from Chapter 2 live in
`adapters/outbound/storage/`. They're filed under `outbound/` because, from
`core`'s perspective, storage is something the application *drives out to* —
core calls the port, an adapter on the other side does the actual I/O. Neither
contains any business logic — no validation, no "what counts as an open task"
decisions. That all stays in `WorkspaceService`. These classes only know how
to put a `Note`/`Task`/`Decision` somewhere and get it back.

## `InMemoryStorage` — three Python lists

```python
class InMemoryStorage:
    def __init__(self) -> None:
        self._notes: list[Note] = []
        self._tasks: list[Task] = []
        self._decisions: list[Decision] = []
```

This exists almost entirely for tests. Every test in `tests/test_core_workspace_service.py`
and `tests/test_api.py` constructs a fresh `InMemoryStorage()`, so tests never
touch the filesystem and never see leftover data from a previous run. It also
happens to double as a working storage backend if you just want to experiment
without persistence.

## `JsonFileStorage` — the real backend

```python
class JsonFileStorage:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()
        self._ensure_file()
```

Design choices, and why each one is "boring" on purpose:

- **One JSON file, whole-file read-modify-write.** Every method reads the
  entire file, mutates the in-memory dict, and writes the entire file back.
  At the scale of a personal notes/tasks app (hundreds to low thousands of
  items) this is fast enough and trivially correct. A database, an index, or
  partial writes would all be solving a performance problem this project
  doesn't have.
- **A single `threading.Lock`.** Uvicorn's default sync route handling can run
  on a thread pool, so two requests could call into `JsonFileStorage` at the
  same time. The lock just serializes all reads/writes — again, the simplest
  thing that's actually correct, not a sharded or async-aware lock.
- **Atomic writes via temp file + `os.replace`:**
  ```python
  def _write(self, data: dict) -> None:
      fd, tmp_path = tempfile.mkstemp(dir=directory, prefix=".workspace-", suffix=".tmp")
      try:
          with os.fdopen(fd, "w", encoding="utf-8") as f:
              json.dump(data, f, indent=2)
          os.replace(tmp_path, self._path)
      ...
  ```
  Writing to a temp file in the same directory and then calling `os.replace`
  means a crash mid-write can never leave `workspace.json` half-written or
  corrupted — the rename is atomic on both POSIX and Windows. This is the one
  place in the whole project where a little extra defensive code is justified,
  because the failure mode (corrupting the user's only copy of their data) is
  real and the fix is cheap.

## Serialization: dataclasses ↔ JSON-friendly dicts

`core.domain.models` dataclasses use `datetime` and an `Enum` (`TaskStatus`), neither
of which `json.dump` can serialize directly. `json_storage.py` has small,
explicit `_x_to_dict` / `_x_from_dict` functions per model:

```python
def _task_to_dict(task: Task) -> dict:
    return {
        "id": task.id,
        "title": task.title,
        "description": task.description,
        "status": task.status.value,
        "created_at": task.created_at.isoformat(),
        "completed_at": task.completed_at.isoformat() if task.completed_at else None,
    }
```

No generic dataclass-to-dict serializer (e.g. `dataclasses.asdict` plus a custom
JSON encoder) is used here, even though it would save a few lines, because a
generic serializer would silently "work" for the wrong reasons if a field's
type ever changed shape — an explicit mapping function fails loudly and
visibly at the call site instead.

## Why storage being swappable matters for the rest of the project

`adapters/inbound/http/dependencies.py` (Chapter 4) is the *only* place that decides which
`Storage` implementation `WorkspaceService` gets at runtime:

```python
@lru_cache
def get_workspace_service() -> WorkspaceService:
    storage_path = Path(os.environ.get("WORKSPACE_DATA_PATH", "./data/workspace.json"))
    storage = JsonFileStorage(storage_path)
    return WorkspaceService(storage)
```

Tests override this one function (via FastAPI's `app.dependency_overrides`) to
swap in `InMemoryStorage` instead — nothing about `core/`, `mcp_server/`, or
`agent/` needs to know or care which storage is in use. This is the payoff of
Chapter 2's "consumer owns the interface" decision: swapping storage is a
one-line change in exactly one file.
