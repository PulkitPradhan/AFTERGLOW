"""CLI entry point for AFTERGLOW."""

import argparse
from pathlib import Path
import sys
from typing import TextIO

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from harness.agent import AgentRuntime, MaxStepsExceededError  # noqa: E402
from harness.config import load_config  # noqa: E402
from harness.llm import LLMClient, LLMError, TokenUsage  # noqa: E402
from harness.permissions import PermissionPolicy  # noqa: E402
from harness.tools import build_default_registry  # noqa: E402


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


def _print_help(out: TextIO = sys.stdout) -> None:
    print("Commands:", file=out)
    print("  /help   Show available commands", file=out)
    print("  /clear  Reset conversation history", file=out)
    print("  /exit   Exit the harness", file=out)


def _handle_slash_command(
    line: str,
    runtime: AgentRuntime,
    out: TextIO = sys.stdout,
    err: TextIO = sys.stderr,
) -> tuple[str, int]:
    """Handle slash commands. Returns (action, exit_code) where action is 'continue'|'exit'|'error'."""
    cmd = line.strip().split(maxsplit=1)[0]
    if cmd == "/exit":
        return "exit", 0
    if cmd == "/clear":
        runtime.reset()
        print("Conversation cleared.", file=out)
        return "continue", 0
    if cmd == "/help":
        _print_help(out=out)
        return "continue", 0
    print(f"Unknown command: {cmd}", file=err)
    return "error", 1


def _run_one_shot(prompt_text: str, runtime: AgentRuntime) -> int:
    stripped = prompt_text.strip()
    if not stripped:
        return 0
    if stripped.startswith("/"):
        _, code = _handle_slash_command(stripped, runtime)
        return code
    result = runtime.run_turn(prompt_text)
    print(result.reply)
    return 0


def _run_interactive(runtime: AgentRuntime) -> int:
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
        if stripped.startswith("/"):
            action, _ = _handle_slash_command(stripped, runtime)
            if action == "exit":
                return 0
            continue
        try:
            result = runtime.run_turn(stripped)
            print(result.reply, flush=True)
        except MaxStepsExceededError as exc:
            print(f"Error: {exc}", file=sys.stderr)
    return 0


def run_cli(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    config = load_config(auto_approve=args.yes)
    client = LLMClient(
        base_url=config.base_url,
        api_key=config.api_key,
        model=config.model,
    )
    policy = PermissionPolicy(auto_approve=config.auto_approve)
    registry = build_default_registry(
        config.workspace,
        permission_policy=policy,
        command_timeout=config.command_timeout,
    )
    runtime = AgentRuntime(
        client=client,
        registry=registry,
        on_usage=lambda u: _print_usage(u),
    )

    if args.prompt is not None:
        return _run_one_shot(args.prompt, runtime)
    return _run_interactive(runtime)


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
