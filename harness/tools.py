"""Extensible tool registry, workspace path validation, and core tools."""

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any, Callable

MAX_TOOL_OUTPUT_CHARS = 10_000


def truncate_output(text: str, limit: int = MAX_TOOL_OUTPUT_CHARS) -> str:
    """Truncate long tool output while clearly indicating truncation."""
    if len(text) <= limit:
        return text
    kept = text[:limit]
    return f"{kept}\n\n[output truncated: {len(text)} chars total, showing first {limit}]"


def resolve_workspace_path(workspace: Path, raw_path: str) -> Path:
    """Resolve a path relative to workspace and reject traversal/symlink escapes."""
    if not isinstance(raw_path, str) or not raw_path.strip():
        raise ValueError("path must be a non-empty string")
    workspace_root = workspace.resolve()
    candidate = Path(raw_path)
    if candidate.is_absolute():
        resolved = candidate.resolve()
    else:
        resolved = (workspace_root / candidate).resolve()
    if not resolved.is_relative_to(workspace_root):
        raise ValueError(f"access outside workspace is not allowed: {raw_path}")
    return resolved


@dataclass(frozen=True)
class ToolSpec:
    """Definition of a callable agent tool."""

    name: str
    description: str
    parameters: dict[str, Any]
    handler: Callable[[dict[str, Any]], str]
    requires_approval: bool = False

    def to_openai_schema(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }


class ToolRegistry:
    """Reusable tool registry and argument-validating dispatcher."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        self._tools[spec.name] = spec

    def get(self, name: str) -> ToolSpec | None:
        return self._tools.get(name)

    def schemas(self, exclude: set[str] | None = None) -> list[dict[str, Any]]:
        excluded = exclude or set()
        return [
            spec.to_openai_schema()
            for name, spec in self._tools.items()
            if name not in excluded
        ]

    def dispatch(
        self,
        name: str,
        raw_arguments: str | dict[str, Any] | None,
        allowed_tools: set[str] | None = None,
    ) -> str:
        """Parse arguments safely, validate required fields, and execute tool."""
        if allowed_tools is not None and name not in allowed_tools:
            return f"Error: tool '{name}' is not permitted in this execution context."

        spec = self._tools.get(name)
        if spec is None:
            return f"Error: unknown tool '{name}'."

        parsed_args, parse_err = self._parse_arguments(name, raw_arguments)
        if parse_err is not None:
            return parse_err
        assert parsed_args is not None

        validation_err = self._validate_arguments(spec, parsed_args)
        if validation_err is not None:
            return validation_err

        try:
            result = spec.handler(parsed_args)
        except Exception as exc:
            return f"Error running tool '{name}': {exc}"
        return result if isinstance(result, str) else str(result)

    @staticmethod
    def _parse_arguments(
        name: str, raw_arguments: str | dict[str, Any] | None
    ) -> tuple[dict[str, Any] | None, str | None]:
        if raw_arguments is None or raw_arguments == "":
            return {}, None
        if isinstance(raw_arguments, dict):
            return raw_arguments, None
        if not isinstance(raw_arguments, str):
            return None, f"Error: invalid arguments type for tool '{name}'."
        try:
            decoded = json.loads(raw_arguments)
        except json.JSONDecodeError as exc:
            return None, f"Error: invalid JSON arguments for tool '{name}': {exc}"
        if not isinstance(decoded, dict):
            return None, f"Error: arguments for tool '{name}' must decode to a JSON object."
        return decoded, None

    @staticmethod
    def _validate_arguments(spec: ToolSpec, args: dict[str, Any]) -> str | None:
        params = spec.parameters or {}
        required = params.get("required") or []
        properties = params.get("properties") or {}

        for req in required:
            if req not in args or args[req] is None:
                return f"Error: missing required argument '{req}' for tool '{spec.name}'."

        for key, value in args.items():
            prop = properties.get(key)
            if not isinstance(prop, dict):
                continue
            expected_type = prop.get("type")
            if expected_type == "string" and not isinstance(value, str):
                return f"Error: argument '{key}' for tool '{spec.name}' must be a string."
            if expected_type == "boolean" and not isinstance(value, bool):
                return f"Error: argument '{key}' for tool '{spec.name}' must be a boolean."
        return None


def make_read_file_tool(workspace: Path) -> ToolSpec:
    """Create the workspace-confined read_file tool."""

    def handle_read_file(args: dict[str, Any]) -> str:
        rel_path = args["path"]
        try:
            target = resolve_workspace_path(workspace, rel_path)
        except ValueError as exc:
            return f"Error: {exc}"
        if not target.exists():
            return f"Error: file not found: {rel_path}"
        if target.is_dir():
            return f"Error: path is a directory, not a file: {rel_path}"
        try:
            content = target.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            return f"Error reading file '{rel_path}': {exc}"
        return truncate_output(content)

    return ToolSpec(
        name="read_file",
        description="Read the UTF-8 text contents of a file inside the current workspace.",
        parameters={
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Workspace-relative path to the file to read.",
                }
            },
            "required": ["path"],
        },
        handler=handle_read_file,
        requires_approval=False,
    )


def build_default_registry(workspace: Path) -> ToolRegistry:
    """Create a ToolRegistry populated with the core tools."""
    registry = ToolRegistry()
    registry.register(make_read_file_tool(workspace))
    return registry
