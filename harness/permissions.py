"""Separated permission policy and interactive approval prompts."""

from dataclasses import dataclass
import sys
from typing import Any, Callable, TextIO

ApprovalCallback = Callable[[str, dict[str, Any]], bool]


@dataclass(frozen=True)
class PermissionDecision:
    """Result of evaluating whether a sensitive tool call may run."""

    approved: bool
    reason: str = ""


def format_approval_prompt(tool_name: str, args: dict[str, Any]) -> str:
    """Build a concise human-readable description of a proposed operation."""
    if tool_name == "write_file":
        path = args.get("path", "")
        size = len(str(args.get("content", "")))
        return f"Allow write_file(path={path!r}, chars={size})? [y/N]: "
    if tool_name == "run_command":
        cmd = args.get("command", "")
        return f"Allow run_command(command={cmd!r})? [y/N]: "
    return f"Allow {tool_name}({args!r})? [y/N]: "


def make_stdin_approval_callback(
    stdin: TextIO | None = None,
    prompt_out: TextIO | None = None,
) -> ApprovalCallback:
    """Create a line-oriented stdin approval prompt callback."""

    def _ask(tool_name: str, args: dict[str, Any]) -> bool:
        in_stream = stdin or sys.stdin
        out_stream = prompt_out or sys.stderr
        print(format_approval_prompt(tool_name, args), end="", file=out_stream, flush=True)
        reply = in_stream.readline()
        if reply == "":
            return False
        return reply.strip().lower() in ("y", "yes")

    return _ask


class PermissionPolicy:
    """Evaluates approval before sensitive tool execution."""

    def __init__(
        self,
        auto_approve: bool = False,
        approval_callback: ApprovalCallback | None = None,
    ) -> None:
        self.auto_approve = auto_approve
        self.approval_callback = approval_callback or make_stdin_approval_callback()

    def check(self, tool_name: str, args: dict[str, Any], requires_approval: bool) -> PermissionDecision:
        if not requires_approval:
            return PermissionDecision(approved=True)
        if self.auto_approve:
            return PermissionDecision(approved=True, reason="auto-approved via --yes")
        approved = bool(self.approval_callback(tool_name, args))
        if approved:
            return PermissionDecision(approved=True)
        return PermissionDecision(
            approved=False,
            reason=f"Permission denied by user: '{tool_name}' was not executed.",
        )
