"""Core bounded agent loop and conversation management."""

from dataclasses import dataclass
from typing import Any, Callable

from harness.llm import LLMClient, LLMError, TokenUsage
from harness.skills import Skill, format_skills_for_system_prompt
from harness.tools import ToolRegistry

DEFAULT_SYSTEM_PROMPT = (
    "You are AFTERGLOW, a careful, concise, local-first software engineering assistant. "
    "Use the provided tools to inspect the workspace before answering questions about files or code. "
    "Report tool failures honestly and provide clear final answers."
)


def build_system_prompt(
    base_prompt: str = DEFAULT_SYSTEM_PROMPT,
    skills: dict[str, Skill] | None = None,
) -> str:
    """Compose the system prompt with optional skill metadata summaries."""
    sections = [base_prompt.strip()]
    skills_section = format_skills_for_system_prompt(skills or {})
    if skills_section:
        sections.append(skills_section)
    return "\n\n".join(sections)


class MaxStepsExceededError(RuntimeError):
    """Raised when an agent turn exceeds the configured step limit."""


def sanitize_assistant_message(message: dict[str, Any]) -> dict[str, Any]:
    """Keep only standard role, content, and tool_calls fields from the assistant payload."""
    clean: dict[str, Any] = {
        "role": message.get("role", "assistant"),
        "content": message.get("content"),
    }
    if "tool_calls" in message and message["tool_calls"] is not None:
        clean["tool_calls"] = message["tool_calls"]
    return clean


@dataclass
class TurnResult:
    """Result of running a single user turn through the agent loop."""

    reply: str
    steps: int
    usage: TokenUsage | None = None


class AgentRuntime:
    """Shared bounded agent loop independent of terminal presentation."""

    def __init__(
        self,
        client: LLMClient,
        registry: ToolRegistry,
        system_prompt: str = DEFAULT_SYSTEM_PROMPT,
        max_steps: int = 20,
        allowed_tools: set[str] | None = None,
        on_usage: Callable[[TokenUsage], None] | None = None,
    ) -> None:
        if not system_prompt.strip():
            raise ValueError("system_prompt must be non-empty.")
        self.client = client
        self.registry = registry
        self.system_prompt = system_prompt
        self.max_steps = max_steps
        self.allowed_tools = allowed_tools
        self.on_usage = on_usage
        self.messages: list[dict[str, Any]] = [
            {"role": "system", "content": self.system_prompt}
        ]

    def reset(self) -> None:
        """Reset conversation history back to only the system prompt."""
        self.messages = [{"role": "system", "content": self.system_prompt}]

    def _tool_schemas(self) -> list[dict[str, Any]]:
        if self.allowed_tools is None:
            return self.registry.schemas()
        exclude = {
            schema["function"]["name"]
            for schema in self.registry.schemas()
            if schema["function"]["name"] not in self.allowed_tools
        }
        return self.registry.schemas(exclude=exclude)

    def run_turn(self, user_text: str) -> TurnResult:
        """Append user_text and run the bounded tool-calling loop until final text."""
        self.messages.append({"role": "user", "content": user_text})
        tool_schemas = self._tool_schemas()
        last_usage: TokenUsage | None = None

        for step in range(1, self.max_steps + 1):
            response = self.client.chat_completions(self.messages, tools=tool_schemas)
            if response.usage is not None:
                last_usage = response.usage
                if self.on_usage is not None:
                    self.on_usage(response.usage)

            raw_msg = response.message
            if not isinstance(raw_msg, dict):
                raise LLMError("Malformed assistant message in LLM response.")

            tool_calls = raw_msg.get("tool_calls")
            if tool_calls is not None and not isinstance(tool_calls, list):
                raise LLMError("Malformed 'tool_calls' field in LLM response: expected list.")

            assistant_msg = sanitize_assistant_message(raw_msg)
            self.messages.append(assistant_msg)

            if not tool_calls:
                content = assistant_msg.get("content")
                reply = content if isinstance(content, str) else ("" if content is None else str(content))
                return TurnResult(reply=reply, steps=step, usage=last_usage)

            for tc in tool_calls:
                if not isinstance(tc, dict):
                    raise LLMError("Malformed entry in 'tool_calls': expected object.")
                call_id = str(tc.get("id") or "")
                fn = tc.get("function")
                if not isinstance(fn, dict):
                    result = "Error: malformed tool call missing 'function' object."
                else:
                    name = str(fn.get("name") or "")
                    raw_args = fn.get("arguments")
                    result = self.registry.dispatch(
                        name,
                        raw_args,
                        allowed_tools=self.allowed_tools,
                    )
                self.messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call_id,
                        "content": result,
                    }
                )

        raise MaxStepsExceededError(
            f"Agent loop exceeded maximum of {self.max_steps} steps without a final answer."
        )
