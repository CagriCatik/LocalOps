import pytest
from fastapi.testclient import TestClient

from adapters.outbound.storage.memory_storage import InMemoryStorage
from adapters.inbound.http.dependencies import get_workspace_service
from adapters.inbound.http.main import app
from core.workspace_service import WorkspaceService


@pytest.fixture
def workspace_service() -> WorkspaceService:
    return WorkspaceService(InMemoryStorage())


@pytest.fixture
def api_client(workspace_service: WorkspaceService) -> TestClient:
    app.dependency_overrides[get_workspace_service] = lambda: workspace_service
    yield TestClient(app)
    app.dependency_overrides.clear()
