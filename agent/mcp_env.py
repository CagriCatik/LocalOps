import os

from mcp.client.stdio import get_default_environment


def build_mcp_env() -> dict[str, str]:
    env = get_default_environment()
    env["API_BASE_URL"] = os.environ.get("API_BASE_URL", "http://127.0.0.1:8000")
    path = os.environ.get("PATH")
    if path:
        env["PATH"] = path
    return env
