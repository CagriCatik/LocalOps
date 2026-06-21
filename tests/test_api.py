from fastapi.testclient import TestClient


def test_create_and_list_notes(api_client: TestClient) -> None:
    response = api_client.post("/notes", json={"title": "First note", "body": "hello"})
    assert response.status_code == 200
    created = response.json()
    assert created["title"] == "First note"

    list_response = api_client.get("/notes")
    assert list_response.status_code == 200
    assert len(list_response.json()) == 1


def test_create_note_empty_title_is_422(api_client: TestClient) -> None:
    response = api_client.post("/notes", json={"title": ""})
    assert response.status_code == 422


def test_search_notes(api_client: TestClient) -> None:
    api_client.post("/notes", json={"title": "API design problem", "body": "discuss"})
    api_client.post("/notes", json={"title": "Unrelated", "body": "nothing"})

    response = api_client.get("/notes/search", params={"query": "api"})
    assert response.status_code == 200
    results = response.json()
    assert len(results) == 1
    assert results[0]["title"] == "API design problem"


def test_create_list_and_complete_task(api_client: TestClient) -> None:
    create_response = api_client.post("/tasks", json={"title": "Write tests"})
    assert create_response.status_code == 200
    task_id = create_response.json()["id"]

    list_response = api_client.get("/tasks")
    assert len(list_response.json()) == 1

    complete_response = api_client.post(f"/tasks/{task_id}/complete")
    assert complete_response.status_code == 200
    assert complete_response.json()["status"] == "done"


def test_complete_unknown_task_is_404(api_client: TestClient) -> None:
    response = api_client.post("/tasks/does-not-exist/complete")
    assert response.status_code == 404


def test_list_tasks_filtered_by_status(api_client: TestClient) -> None:
    open_resp = api_client.post("/tasks", json={"title": "Open task"})
    done_resp = api_client.post("/tasks", json={"title": "Done task"})
    api_client.post(f"/tasks/{done_resp.json()['id']}/complete")

    open_tasks = api_client.get("/tasks", params={"status": "open"}).json()
    done_tasks = api_client.get("/tasks", params={"status": "done"}).json()

    assert [t["id"] for t in open_tasks] == [open_resp.json()["id"]]
    assert [t["id"] for t in done_tasks] == [done_resp.json()["id"]]


def test_create_and_list_decisions(api_client: TestClient) -> None:
    response = api_client.post(
        "/decisions", json={"title": "Use MCP", "rationale": "Standard protocol"}
    )
    assert response.status_code == 200

    list_response = api_client.get("/decisions")
    assert len(list_response.json()) == 1


def test_summary_shape(api_client: TestClient) -> None:
    api_client.post("/notes", json={"title": "Note 1"})
    api_client.post("/decisions", json={"title": "Decision 1"})
    api_client.post("/tasks", json={"title": "Open task"})

    response = api_client.get("/summary")
    assert response.status_code == 200
    body = response.json()
    assert body["open_task_count"] == 1
    assert body["total_notes"] == 1
    assert body["total_decisions"] == 1
