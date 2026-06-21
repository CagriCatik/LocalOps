import os
from functools import lru_cache
from pathlib import Path

from adapters.outbound.storage.json_storage import JsonFileStorage
from core.workspace_service import WorkspaceService


@lru_cache
def get_workspace_service() -> WorkspaceService:
    storage_path = Path(os.environ.get("WORKSPACE_DATA_PATH", "./data/workspace.json"))
    storage = JsonFileStorage(storage_path)
    return WorkspaceService(storage)
