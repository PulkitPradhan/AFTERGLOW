"""Context size estimation, conversation compaction, and project instructions loading."""

import json
from pathlib import Path
from typing import Any, Callable

from harness.llm import LLMClient, LLMError
from harness.tools import resolve_workspace_path

MAX_COMPACTION_INPUT_CHARS = 24_000
MAX_FALLBACK_SUMMARY_CHARS = 1_200


def load_project_instructions(workspace: Path) -> str:
    """Safely load AGENTS.md from the workspace root if present."""
    try:
        target = resolve_workspace_path(workspace, "AGENTS.md")
    except ValueError:
        return ""
    if not target.is_file():
        return ""
    try:
        return target.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def estimate_tokens(messages: list[dict[str, Any]]) -> int:
    """Lightweight token estimate using serialized JSON character count divided by 4."""
    serialized = json.dumps(messages, ensure_ascii=False)
    return len(serialized) // 4


def _find_compaction_split(messages: list[dict[str, Any]]) -> int | None:
    """
    Find a safe split index >= 2 that preserves message[0] (system),
    keeps the newest user turn intact, and never splits assistant tool_calls
    from their corresponding tool results.
    """
    if len(messages) <= 2:
        return None

    # Prefer splitting right at the newest user message.
    for idx in range(len(messages) - 1, 1, -1):
        if messages[idx].get("role") == "user":
            return idx

    # Single-turn long tool loop: split at an assistant message (never a tool message),
    # keeping at least the most recent assistant+tool group intact.
    for idx in range(len(messages) - 2, 1, -1):
        if messages[idx].get("role") == "assistant":
            return idx

    return None


def _fallback_summary(older: list[dict[str, Any]]) -> str:
    """Deterministic fallback summary used when LLM summarization fails."""
    snippets: list[str] = []
    for msg in older:
        role = msg.get("role", "unknown")
        content = msg.get("content")
        text = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
        snippets.append(f"- {role}: {text[:160]}")
    combined = "\n".join(snippets)
    if len(combined) > MAX_FALLBACK_SUMMARY_CHARS:
        combined = combined[:MAX_FALLBACK_SUMMARY_CHARS] + "\n...[truncated]"
    return combined


def compact_messages(
    messages: list[dict[str, Any]],
    client: LLMClient,
    context_limit: int,
    force: bool = False,
    allow_summary_request: Callable[[], bool] | None = None,
) -> tuple[list[dict[str, Any]], bool]:
    """
    Compact older conversation turns when estimated tokens exceed context_limit.
    Returns (new_messages, did_compact).
    """
    if not force and estimate_tokens(messages) <= context_limit:
        return messages, False

    split_idx = _find_compaction_split(messages)
    if split_idx is None or split_idx <= 1:
        return messages, False

    system_msg = messages[0]
    older = messages[1:split_idx]
    recent = messages[split_idx:]
    if not older:
        return messages, False

    serialized_older = json.dumps(older, ensure_ascii=False)
    if len(serialized_older) > MAX_COMPACTION_INPUT_CHARS:
        serialized_older = serialized_older[-MAX_COMPACTION_INPUT_CHARS:]

    summary_prompt = (
        "Summarize the following earlier conversation concisely. "
        "Preserve key decisions, file paths, command outcomes, and task progress.\n\n"
        f"{serialized_older}"
    )

    summary_text = ""
    try:
        if allow_summary_request is None or allow_summary_request():
            resp = client.chat_completions(
                [
                    {
                        "role": "system",
                        "content": "You produce concise factual summaries of coding conversations.",
                    },
                    {"role": "user", "content": summary_prompt},
                ],
                tools=None,
            )
            raw_content = resp.message.get("content")
            if isinstance(raw_content, str) and raw_content.strip():
                summary_text = raw_content.strip()
    except LLMError:
        summary_text = ""

    if not summary_text:
        summary_text = _fallback_summary(older)

    compacted: list[dict[str, Any]] = [
        system_msg,
        {
            "role": "user",
            "content": f"Summary of earlier conversation:\n{summary_text}",
        },
        {
            "role": "assistant",
            "content": "Understood. Continuing with that summary.",
        },
        *recent,
    ]
    return compacted, True
