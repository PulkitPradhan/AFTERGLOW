"""Configuration and .env loading for AFTERGLOW."""

from dataclasses import dataclass
import math
import os
from pathlib import Path

DEFAULT_COMMAND_TIMEOUT = 30.0
DEFAULT_CONTEXT_LIMIT = 100_000


@dataclass(frozen=True)
class RuntimeConfig:
    """Explicit runtime configuration resolved from environment and CLI flags."""

    base_url: str
    api_key: str
    model: str
    workspace: Path
    auto_approve: bool = False
    command_timeout: float = DEFAULT_COMMAND_TIMEOUT
    context_limit: int = DEFAULT_CONTEXT_LIMIT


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


def _parse_positive_float(raw: str, name: str, default: float) -> float:
    if not raw.strip():
        return default
    try:
        val = float(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be a positive number, got {raw!r}.") from exc
    if not math.isfinite(val) or val <= 0:
        raise ValueError(f"{name} must be finite and greater than 0, got {raw!r}.")
    return val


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

    command_timeout = _parse_positive_float(
        os.environ.get("LLM_COMMAND_TIMEOUT", ""),
        "LLM_COMMAND_TIMEOUT",
        DEFAULT_COMMAND_TIMEOUT,
    )
    context_limit = int(
        _parse_positive_float(
            os.environ.get("LLM_CONTEXT_LIMIT", ""),
            "LLM_CONTEXT_LIMIT",
            float(DEFAULT_CONTEXT_LIMIT),
        )
    )
    if context_limit < 1:
        raise ValueError("LLM_CONTEXT_LIMIT must be at least 1.")

    return RuntimeConfig(
        base_url=base_url,
        api_key=api_key,
        model=model,
        workspace=resolved_workspace,
        auto_approve=auto_approve,
        command_timeout=command_timeout,
        context_limit=context_limit,
    )
