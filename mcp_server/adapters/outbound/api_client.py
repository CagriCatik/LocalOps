import httpx


class ApiClientError(Exception):
    pass


class ApiUnavailableError(ApiClientError):
    pass


class ApiRequestError(ApiClientError):
    pass


class WorkspaceApiClient:
    def __init__(self, base_url: str, timeout: float = 5.0) -> None:
        self._base_url = base_url.rstrip("/")
        self._client = httpx.Client(base_url=self._base_url, timeout=timeout)

    def create_note(self, title: str, body: str = "", tags: list[str] | None = None) -> dict:
        return self._request(
            "POST", "/notes", json={"title": title, "body": body, "tags": tags or []}
        )

    def list_notes(self) -> list[dict]:
        return self._request("GET", "/notes")

    def search_notes(self, query: str) -> list[dict]:
        return self._request("GET", "/notes/search", params={"query": query})

    def create_task(self, title: str, description: str = "") -> dict:
        return self._request("POST", "/tasks", json={"title": title, "description": description})

    def list_tasks(self, status: str | None = None) -> list[dict]:
        params = {"status": status} if status else {}
        return self._request("GET", "/tasks", params=params)

    def complete_task(self, task_id: str) -> dict:
        return self._request("POST", f"/tasks/{task_id}/complete")

    def create_decision(
        self, title: str, rationale: str = "", tags: list[str] | None = None
    ) -> dict:
        return self._request(
            "POST", "/decisions", json={"title": title, "rationale": rationale, "tags": tags or []}
        )

    def list_decisions(self) -> list[dict]:
        return self._request("GET", "/decisions")

    def get_summary(self) -> dict:
        return self._request("GET", "/summary")

    def _request(self, method: str, path: str, **kwargs) -> dict | list:
        try:
            response = self._client.request(method, path, **kwargs)
        except (httpx.ConnectError, httpx.TimeoutException) as exc:
            raise ApiUnavailableError(f"Cannot reach API at {self._base_url}: {exc}") from exc
        if response.status_code >= 400:
            try:
                detail = response.json().get("detail", response.text)
            except ValueError:
                detail = response.text
            raise ApiRequestError(f"API request to {path} failed ({response.status_code}): {detail}")
        return response.json()
