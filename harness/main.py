"""CLI entry point for AFTERGLOW."""

import argparse
from pathlib import Path
import sys
import time
from typing import TextIO

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from harness.agent import (  # noqa: E402
    AgentRuntime,
    ExecutionBudget,
    MaxStepsExceededError,
    build_system_prompt,
)
from harness.config import load_config  # noqa: E402
from harness.context import estimate_tokens, load_project_instructions  # noqa: E402
from harness.events import EventBus  # noqa: E402
from harness.llm import LLMClient, LLMError, TokenUsage  # noqa: E402
from harness.permissions import PermissionPolicy  # noqa: E402
from harness.skills import Skill, discover_skills, render_skill  # noqa: E402
from harness.tools import ToolRegistry, build_default_registry  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="afterglow",
        description="AFTERGLOW agentic coding harness",
    )
    parser.add_argument(
        "-p",
        "--prompt",
        dest="prompt",
        default=None,
        help="Run a single prompt in one-shot mode and exit.",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Automatically approve write_file and run_command operations.",
    )
    return parser


def _print_usage(usage: TokenUsage, err: TextIO = sys.stderr) -> None:
    print(
        f"[usage] prompt={usage.prompt_tokens} "
        f"completion={usage.completion_tokens} "
        f"total={usage.total_tokens}",
        file=err,
    )


def _print_help(skills: dict[str, Skill], out: TextIO = sys.stdout) -> None:
    print("Commands:", file=out)
    print("  /help     Show available commands and skills", file=out)
    print("  /clear    Reset conversation history", file=out)
    print("  /tokens   Show estimated context token usage", file=out)
    print("  /compact  Compact earlier conversation history", file=out)
    print("  /exit     Exit the harness", file=out)
    if skills:
        print("Skills:", file=out)
        for name in sorted(skills):
            desc = skills[name].description or "No description."
            print(f"  /{name}  - {desc}", file=out)


def _make_subagent_runner(
    client: LLMClient,
    registry_holder: dict[str, ToolRegistry],
    system_prompt: str,
    context_limit: int,
    budget: ExecutionBudget,
    events: EventBus,
):
    active_depth = {"value": 0}

    def run_subagent(task: str) -> str:
        if active_depth["value"] > 0:
            return "Error: recursive subagent execution is not permitted."
        registry = registry_holder["registry"]
        allowed = {
            schema["function"]["name"]
            for schema in registry.schemas(exclude={"run_subagent"})
        }
        sub_system = (
            f"{system_prompt}\n\n"
            "You are running as an isolated subagent. Complete the assigned task "
            "and reply concisely with only the final result."
        )
        events.emit("subagent.started", task_chars=len(task))
        started = time.monotonic()
        active_depth["value"] += 1
        try:
            child = AgentRuntime(
                client=client,
                registry=registry,
                system_prompt=sub_system,
                max_steps=15,
                allowed_tools=allowed,
                context_limit=context_limit,
                budget=budget,
                events=events,
                on_usage=lambda u: _print_usage(u),
            )
            reply = child.run_turn(task).reply
            events.emit(
                "subagent.completed",
                duration_ms=(time.monotonic() - started) * 1000.0,
                reply_chars=len(reply),
            )
            return reply
        except MaxStepsExceededError as exc:
            events.emit(
                "subagent.completed",
                duration_ms=(time.monotonic() - started) * 1000.0,
                error="budget_exceeded",
            )
            return f"Error: subagent budget exceeded: {exc}"
        except LLMError as exc:
            events.emit(
                "subagent.completed",
                duration_ms=(time.monotonic() - started) * 1000.0,
                error="llm_error",
            )
            return f"Error: subagent LLM failure: {exc}"
        finally:
            active_depth["value"] -= 1

    return run_subagent


def _handle_slash_command(
    line: str,
    runtime: AgentRuntime,
    skills: dict[str, Skill],
    out: TextIO = sys.stdout,
    err: TextIO = sys.stderr,
) -> tuple[str, str | None, int]:
    """
    Handle slash commands.
    Returns (action, prompt_override, exit_code) where action is 'continue'|'exit'|'run'|'error'.
    """
    stripped = line.strip()
    body = stripped[1:]
    cmd_name, _, rest = body.partition(" ")
    if cmd_name == "exit":
        return "exit", None, 0
    if cmd_name == "clear":
        runtime.reset()
        print("Conversation cleared.", file=out)
        return "continue", None, 0
    if cmd_name == "help":
        _print_help(skills, out=out)
        return "continue", None, 0
    if cmd_name == "tokens":
        est = estimate_tokens(runtime.messages)
        print(f"Estimated context tokens: ~{est} / {runtime.context_limit}", file=out)
        return "continue", None, 0
    if cmd_name == "compact":
        compacted = runtime.compact_now(force=True)
        print(
            "Conversation compacted." if compacted else "Nothing to compact yet.",
            file=out,
        )
        return "continue", None, 0
    if cmd_name in skills:
        return "run", render_skill(skills[cmd_name], rest.strip()), 0
    print(f"Unknown command: /{cmd_name}", file=err)
    return "error", None, 1


def _run_one_shot(prompt_text: str, runtime: AgentRuntime, skills: dict[str, Skill]) -> int:
    stripped = prompt_text.strip()
    if not stripped:
        return 0
    user_message = prompt_text
    if stripped.startswith("/"):
        action, rendered, code = _handle_slash_command(stripped, runtime, skills)
        if action != "run":
            return code
        assert rendered is not None
        user_message = rendered
    result = runtime.run_turn(user_message)
    print(result.reply)
    return 0


def _run_interactive(runtime: AgentRuntime, skills: dict[str, Skill]) -> int:
    is_tty = sys.stdin.isatty()
    while True:
        if is_tty:
            print("> ", end="", file=sys.stderr, flush=True)
        line = sys.stdin.readline()
        if line == "":
            return 0
        stripped = line.strip()
        if not stripped:
            continue
        if runtime.budget is not None:
            runtime.budget.reset()
        user_message = stripped
        if stripped.startswith("/"):
            action, rendered, _ = _handle_slash_command(stripped, runtime, skills)
            if action == "exit":
                return 0
            if action != "run":
                continue
            assert rendered is not None
            user_message = rendered
        try:
            result = runtime.run_turn(user_message)
            print(result.reply, flush=True)
        except MaxStepsExceededError as exc:
            print(f"Error: {exc}", file=sys.stderr)
    return 0


def run_cli(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    config = load_config(auto_approve=args.yes)
    skills = discover_skills(config.workspace)
    project_instructions = load_project_instructions(config.workspace)
    system_prompt = build_system_prompt(
        skills=skills,
        project_instructions=project_instructions,
    )

    client = LLMClient(
        base_url=config.base_url,
        api_key=config.api_key,
        model=config.model,
    )
    events = EventBus()
    policy = PermissionPolicy(auto_approve=config.auto_approve)
    budget = ExecutionBudget(max_requests=40)
    registry_holder: dict[str, ToolRegistry] = {}
    subagent_runner = _make_subagent_runner(
        client=client,
        registry_holder=registry_holder,
        system_prompt=system_prompt,
        context_limit=config.context_limit,
        budget=budget,
        events=events,
    )
    registry = build_default_registry(
        config.workspace,
        permission_policy=policy,
        command_timeout=config.command_timeout,
        skills=skills,
        subagent_runner=subagent_runner,
        events=events,
    )
    registry_holder["registry"] = registry

    runtime = AgentRuntime(
        client=client,
        registry=registry,
        system_prompt=system_prompt,
        context_limit=config.context_limit,
        budget=budget,
        events=events,
        on_usage=lambda u: _print_usage(u),
    )

    session_started = time.monotonic()
    events.emit(
        "session.started",
        mode="one-shot" if args.prompt is not None else "interactive",
        skill_count=len(skills),
    )
    try:
        if args.prompt is not None:
            code = _run_one_shot(args.prompt, runtime, skills)
        else:
            code = _run_interactive(runtime, skills)
        events.emit(
            "session.completed",
            duration_ms=(time.monotonic() - session_started) * 1000.0,
            exit_code=code,
        )
        return code
    except Exception as exc:
        events.emit(
            "session.failed",
            duration_ms=(time.monotonic() - session_started) * 1000.0,
            error_type=type(exc).__name__,
        )
        raise


def main(argv: list[str] | None = None) -> int:
    try:
        return run_cli(argv)
    except (ValueError, LLMError, MaxStepsExceededError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 1
    except Exception as exc:
        print(f"Error: unexpected runtime failure: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
