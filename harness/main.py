"""CLI entry point for AFTERGLOW."""

import argparse
from pathlib import Path
import sys

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from harness.config import load_config  # noqa: E402
from harness.llm import LLMClient, LLMError  # noqa: E402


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


def run_cli(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    config = load_config()
    client = LLMClient(
        base_url=config.base_url,
        api_key=config.api_key,
        model=config.model,
    )

    prompt = args.prompt if args.prompt is not None else "Say hello in one short sentence."
    messages = [{"role": "user", "content": prompt}]
    response = client.chat_completions(messages)

    content = response.message.get("content")
    if content is not None:
        print(content)

    if response.usage is not None:
        print(
            f"[usage] prompt={response.usage.prompt_tokens} "
            f"completion={response.usage.completion_tokens} "
            f"total={response.usage.total_tokens}",
            file=sys.stderr,
        )
    return 0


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
