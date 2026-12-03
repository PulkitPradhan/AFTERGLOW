"""Configuration and .env loading for AFTERGLOW."""

from dataclasses import dataclass
import os
from pathlib import Path


@dataclass(frozen=True)
class RuntimeConfig:
    """Explicit runtime configuration resolved from environment and CLI flags."""

    base_url: str
    api_key: str
    model: str
    workspace: Path
    auto_approve: bool = False


def load_dotenv(path: Path) -> None:
    """Load KEY=VALUE pairs from a .env file without overriding existing env vars."""
    if not path.is_file():
        return
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if not key:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        os.environ.setdefault(key, value)


def load_config(workspace: Path | None = None, auto_approve: bool = False) -> RuntimeConfig:
    """Load configuration from environment variables (with .env fallback)."""
    resolved_workspace = (workspace or Path.cwd()).resolve()
    load_dotenv(resolved_workspace / ".env")
    repo_root = Path(__file__).resolve().parent.parent
    if repo_root != resolved_workspace:
        load_dotenv(repo_root / ".env")

    base_url = os.environ.get("LLM_BASE_URL", "").strip()
    api_key = os.environ.get("LLM_API_KEY", "").strip()
    model = os.environ.get("LLM_MODEL", "").strip()

    if not base_url or not model:
        raise ValueError(
            "Missing required configuration: set LLM_BASE_URL and LLM_MODEL "
            "(via environment variables or .env)."
        )

    return RuntimeConfig(
        base_url=base_url,
        api_key=api_key,
        model=model,
        workspace=resolved_workspace,
        auto_approve=auto_approve,
    )
