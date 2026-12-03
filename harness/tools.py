"""Extensible tool registry, workspace path validation, and core tools."""

from dataclasses import dataclass
import json
import os
from pathlib import Path
import signal
import subprocess
import time
from typing import Any, Callable

from harness.events import EventBus
from harness.permissions import PermissionPolicy
from harness.skills import Skill, render_skill

MAX_TOOL_OUTPUT_CHARS = 10_000
REDACTED_ENV_KEYS = frozenset(
    {
        "LLM_API_KEY",
        "OPENAI_API_KEY",
        "GROQ_API_KEY",
        "GEMINI_API_KEY",
        "OPENROUTER_API_KEY",
        "ANTHROPIC_API_KEY",
    }
)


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


def sanitized_subprocess_env() -> dict[str, str]:
    """Build a child process environment without leaking LLM provider API keys."""
    return {k: v for k, v in os.environ.items() if k not in REDACTED_ENV_KEYS}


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

    def __init__(
        self,
        permission_policy: PermissionPolicy | None = None,
        events: EventBus | None = None,
    ) -> None:
        self._tools: dict[str, ToolSpec] = {}
        self.permission_policy = permission_policy or PermissionPolicy(auto_approve=False)
        self.events = events or EventBus()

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
        call_id: str = "",
    ) -> str:
        """Parse arguments safely, validate required fields, enforce permissions, and execute tool."""
        self.events.emit("tool.requested", tool=name, call_id=call_id)
        if allowed_tools is not None and name not in allowed_tools:
            err = f"Error: tool '{name}' is not permitted in this execution context."
            self.events.emit("tool.failed", tool=name, call_id=call_id, reason="not_permitted")
            return err

        spec = self._tools.get(name)
        if spec is None:
            err = f"Error: unknown tool '{name}'."
            self.events.emit("tool.failed", tool=name, call_id=call_id, reason="unknown_tool")
            return err

        parsed_args, parse_err = self._parse_arguments(name, raw_arguments)
        if parse_err is not None:
            self.events.emit("tool.failed", tool=name, call_id=call_id, reason="invalid_json")
            return parse_err
        assert parsed_args is not None

        validation_err = self._validate_arguments(spec, parsed_args)
        if validation_err is not None:
            self.events.emit("tool.failed", tool=name, call_id=call_id, reason="invalid_args")
            return validation_err

        if spec.requires_approval:
            self.events.emit("permission.requested", tool=name, call_id=call_id)
        decision = self.permission_policy.check(spec.name, parsed_args, spec.requires_approval)
        if spec.requires_approval:
            self.events.emit(
                "permission.granted" if decision.approved else "permission.denied",
                tool=name,
                call_id=call_id,
                auto=self.permission_policy.auto_approve,
            )
        if not decision.approved:
            self.events.emit("tool.failed", tool=name, call_id=call_id, reason="permission_denied")
            return decision.reason

        self.events.emit("tool.started", tool=name, call_id=call_id)
        started = time.monotonic()
        try:
            result = spec.handler(parsed_args)
        except Exception as exc:
            elapsed_ms = (time.monotonic() - started) * 1000.0
            self.events.emit(
                "tool.failed",
                duration_ms=elapsed_ms,
                tool=name,
                call_id=call_id,
                reason="exception",
            )
            return f"Error running tool '{name}': {exc}"
        elapsed_ms = (time.monotonic() - started) * 1000.0
        out = result if isinstance(result, str) else str(result)
        if out.startswith("Error"):
            self.events.emit(
                "tool.failed",
                duration_ms=elapsed_ms,
                tool=name,
                call_id=call_id,
                output_chars=len(out),
            )
        else:
            self.events.emit(
                "tool.completed",
                duration_ms=elapsed_ms,
                tool=name,
                call_id=call_id,
                output_chars=len(out),
            )
        return out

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
        if not target.is_file():
            return f"Error: path is not a regular file: {rel_path}"
        try:
            with target.open(encoding="utf-8", errors="replace") as stream:
                content = stream.read(MAX_TOOL_OUTPUT_CHARS + 1)
        except OSError as exc:
            return f"Error reading file '{rel_path}': {exc}"
        if len(content) > MAX_TOOL_OUTPUT_CHARS:
            return (
                content[:MAX_TOOL_OUTPUT_CHARS]
                + f"\n\n[output truncated, showing first {MAX_TOOL_OUTPUT_CHARS} chars]"
            )
        return content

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


def make_write_file_tool(workspace: Path) -> ToolSpec:
    """Create the workspace-confined write_file tool (requires approval)."""

    def handle_write_file(args: dict[str, Any]) -> str:
        rel_path = args["path"]
        content = args["content"]
        try:
            target = resolve_workspace_path(workspace, rel_path)
        except ValueError as exc:
            return f"Error: {exc}"
        if target.exists() and not target.is_file():
            return f"Error: target path is not a regular file: {rel_path}"
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            with open(target, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(content)
        except OSError as exc:
            return f"Error writing file '{rel_path}': {exc}"
        byte_count = len(content.encode("utf-8"))
        return f"Wrote {byte_count} bytes to {rel_path}."

    return ToolSpec(
        name="write_file",
        description="Create or overwrite a file inside the current workspace, creating parent directories if needed.",
        parameters={
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Workspace-relative path to write.",
                },
                "content": {
                    "type": "string",
                    "description": "Full text content to write to the file.",
                },
            },
            "required": ["path", "content"],
        },
        handler=handle_write_file,
        requires_approval=True,
    )


def _kill_process_tree(proc: subprocess.Popen[str]) -> None:
    if os.name == "posix":
        try:
            os.killpg(proc.pid, signal.SIGKILL)
            return
        except ProcessLookupError:
            return
        except OSError:
            pass
    try:
        proc.kill()
    except OSError:
        pass


def make_run_command_tool(workspace: Path, command_timeout: float = 30.0) -> ToolSpec:
    """Create the workspace shell command runner (requires approval)."""

    def handle_run_command(args: dict[str, Any]) -> str:
        command = args["command"]
        if not command.strip():
            return "Error: command must not be empty."

        popen_kwargs: dict[str, Any] = {
            "shell": True,
            "cwd": str(workspace),
            "env": sanitized_subprocess_env(),
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.PIPE,
            "stderr": subprocess.PIPE,
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
        }
        if os.name == "posix":
            popen_kwargs["start_new_session"] = True

        try:
            proc = subprocess.Popen(command, **popen_kwargs)
        except OSError as exc:
            return f"Error starting command: {exc}"

        try:
            stdout, stderr = proc.communicate(timeout=command_timeout)
        except subprocess.TimeoutExpired:
            _kill_process_tree(proc)
            try:
                stdout, stderr = proc.communicate(timeout=5)
            except Exception:
                stdout, stderr = "", ""
            parts = [f"Error: command timed out after {command_timeout:g} seconds."]
            if stdout:
                parts.append(f"STDOUT:\n{stdout}")
            if stderr:
                parts.append(f"STDERR:\n{stderr}")
            return truncate_output("\n".join(parts))

        parts = [f"Exit code: {proc.returncode}"]
        if stdout:
            parts.append(f"STDOUT:\n{stdout}")
        if stderr:
            parts.append(f"STDERR:\n{stderr}")
        return truncate_output("\n".join(parts))

    return ToolSpec(
        name="run_command",
        description="Execute a shell command in the workspace directory and return its exit code, stdout, and stderr.",
        parameters={
            "type": "object",
            "properties": {
                "command": {
                    "type": "string",
                    "description": "Shell command to execute in the workspace.",
                }
            },
            "required": ["command"],
        },
        handler=handle_run_command,
        requires_approval=True,
    )


def make_use_skill_tool(skills: dict[str, Skill]) -> ToolSpec:
    """Create the lazy skill-loading tool (read-only, no approval required)."""

    def handle_use_skill(args: dict[str, Any]) -> str:
        name = args["name"].strip()
        skill = skills.get(name)
        if skill is None:
            available = ", ".join(sorted(skills)) if skills else "(none)"
            return f"Error: unknown skill '{name}'. Available skills: {available}"
        return truncate_output(render_skill(skill))

    return ToolSpec(
        name="use_skill",
        description="Load the full instructions and folder path for a named skill.",
        parameters={
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "Exact name of the skill to load.",
                }
            },
            "required": ["name"],
        },
        handler=handle_use_skill,
        requires_approval=False,
    )


def make_run_subagent_tool(
    subagent_runner: Callable[[str], str],
) -> ToolSpec:
    """Create the isolated sequential subagent tool (no approval required; inherits child restrictions)."""

    def handle_run_subagent(args: dict[str, Any]) -> str:
        task = args["task"].strip()
        if not task:
            return "Error: subagent task must not be empty."
        return truncate_output(subagent_runner(task))

    return ToolSpec(
        name="run_subagent",
        description=(
            "Run a focused subtask in an isolated fresh conversation without parent history "
            "and return only its final summary answer."
        ),
        parameters={
            "type": "object",
            "properties": {
                "task": {
                    "type": "string",
                    "description": "Self-contained instructions for the subagent to execute.",
                }
            },
            "required": ["task"],
        },
        handler=handle_run_subagent,
        requires_approval=False,
    )


def build_default_registry(
    workspace: Path,
    permission_policy: PermissionPolicy | None = None,
    command_timeout: float = 30.0,
    skills: dict[str, Skill] | None = None,
    subagent_runner: Callable[[str], str] | None = None,
    events: EventBus | None = None,
) -> ToolRegistry:
    """Create a ToolRegistry populated with the core tools."""
    registry = ToolRegistry(permission_policy=permission_policy, events=events)
    registry.register(make_read_file_tool(workspace))
    registry.register(make_write_file_tool(workspace))
    registry.register(make_run_command_tool(workspace, command_timeout=command_timeout))
    registry.register(make_use_skill_tool(skills or {}))
    if subagent_runner is not None:
        registry.register(make_run_subagent_tool(subagent_runner))
    return registry
