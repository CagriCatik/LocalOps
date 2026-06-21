"""Loads config.yaml (if present) into environment variable defaults.

This is the only place in the project that knows about config.yaml or YAML
at all — every other module keeps reading plain os.environ.get(...) calls
exactly as before. Real environment variables always win: this only fills
in values nobody has already set, the same precedence a .env file would
have. Intentionally not imported at module level by any entrypoint — each
one imports and calls it lazily, only from inside its own `if __name__ ==
"__main__":` guard, so importing those modules for tests never touches this
file or requires PyYAML to be installed.
"""

import os
from pathlib import Path

import yaml

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent / "config.yaml"


def load_config_into_env(path: Path = DEFAULT_CONFIG_PATH) -> None:
    if not path.exists():
        return

    with open(path, "r", encoding="utf-8") as f:
        config = yaml.safe_load(f) or {}

    ollama = config.get("ollama", {})
    models = ollama.get("models", {})
    active_model = models.get(ollama.get("active_model"), {})

    _setdefault("OLLAMA_HOST", ollama.get("host"))
    _setdefault("OLLAMA_MODEL", active_model.get("name"))

    api = config.get("api", {})
    _setdefault("API_BASE_URL", api.get("base_url"))

    storage = config.get("storage", {})
    _setdefault("WORKSPACE_DATA_PATH", storage.get("workspace_data_path"))

    app = config.get("app", {})
    if app.get("show_banner") is False:
        _setdefault("LOCALOPS_NO_BANNER", "1")


def _setdefault(key: str, value: object) -> None:
    if value is not None:
        os.environ.setdefault(key, str(value))
