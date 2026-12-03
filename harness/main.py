"""CLI entry point for AFTERGLOW."""

import argparse
from pathlib import Path
import sys
from typing import Any

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from harness.config import load_config  # noqa: E402
from harness.llm import LLMClient, LLMError  # noqa: E402
from harness.tools import build_default_registry  # noqa: E402

MAX_STEPS = 20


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
    return parser


def _sanitize_assistant_message(message: dict[str, Any]) -> dict[str, Any]:
    clean: dict[str, Any] = {
        "role": message.get("role", "assistant"),
        "content": message.get("content"),
    }
    if message.get("tool_calls") is not None:
        clean["tool_calls"] = message["tool_calls"]
    return clean


def run_cli(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    config = load_config()
    client = LLMClient(
        base_url=config.base_url,
        api_key=config.api_key,
        model=config.model,
    )
    registry = build_default_registry(config.workspace)
    tool_schemas = registry.schemas()

    prompt = args.prompt if args.prompt is not None else "Say hello in one short sentence."
    messages: list[dict[str, Any]] = [{"role": "user", "content": prompt}]

    for _ in range(MAX_STEPS):
        response = client.chat_completions(messages, tools=tool_schemas)
        if response.usage is not None:
            print(
                f"[usage] prompt={response.usage.prompt_tokens} "
                f"completion={response.usage.completion_tokens} "
                f"total={response.usage.total_tokens}",
                file=sys.stderr,
            )

        assistant_msg = _sanitize_assistant_message(response.message)
        messages.append(assistant_msg)
        tool_calls = assistant_msg.get("tool_calls") or []
        if not tool_calls:
            content = assistant_msg.get("content")
            if content is not None:
                print(content)
            return 0

        for tc in tool_calls:
            call_id = str(tc.get("id") or "")
            fn = tc.get("function") or {}
            name = str(fn.get("name") or "")
            raw_args = fn.get("arguments")
            result = registry.dispatch(name, raw_args)
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call_id,
                    "content": result,
                }
            )

    print("Error: maximum step limit reached without a final answer.", file=sys.stderr)
    return 1


def main(argv: list[str] | None = None) -> int:
    try:
        return run_cli(argv)
    except (ValueError, LLMError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 1
    except Exception as exc:
        print(f"Error: unexpected runtime failure: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
