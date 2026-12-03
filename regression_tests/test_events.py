"""Regression tests for structured runtime event hooks."""

import io
from pathlib import Path
import tempfile
import unittest

from harness.agent import AgentRuntime
from harness.events import EventBus, RuntimeEvent
from harness.llm import LLMResponse, TokenUsage
from harness.permissions import PermissionPolicy, make_stdin_approval_callback
from harness.tools import build_default_registry


class _FakeClient:
    def __init__(self, responses: list[LLMResponse]) -> None:
        self._responses = list(responses)

    def chat_completions(self, messages, tools=None) -> LLMResponse:
        return self._responses.pop(0)


class RuntimeEventsTests(unittest.TestCase):
    def test_events_emitted_without_secrets_and_failing_observer_is_isolated(self) -> None:
        captured: list[RuntimeEvent] = []

        def broken_observer(ev: RuntimeEvent) -> None:
            raise RuntimeError("observer crashed")

        bus = EventBus(observers=[broken_observer, captured.append])

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "note.txt").write_text("SECRET-FILE-DATA", encoding="utf-8")
            deny_cb = make_stdin_approval_callback(stdin=io.StringIO("n\n"), prompt_out=io.StringIO())
            policy = PermissionPolicy(auto_approve=False, approval_callback=deny_cb)
            reg = build_default_registry(ws, permission_policy=policy, events=bus)
            client = _FakeClient(
                [
                    LLMResponse(
                        message={
                            "role": "assistant",
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": "call_1",
                                    "type": "function",
                                    "function": {"name": "read_file", "arguments": '{"path":"note.txt"}'},
                                },
                                {
                                    "id": "call_2",
                                    "type": "function",
                                    "function": {"name": "write_file", "arguments": '{"path":"x.txt","content":"SECRET-WRITE"}'},
                                },
                            ],
                        },
                        usage=TokenUsage(10, 5, 15),
                    ),
                    LLMResponse(message={"role": "assistant", "content": "done"}),
                ]
            )
            runtime = AgentRuntime(client=client, registry=reg, events=bus)
            result = runtime.run_turn("go")
            self.assertEqual(result.reply, "done")

        names = [e.event_type for e in captured]
        self.assertIn("llm.request", names)
        self.assertIn("llm.response", names)
        self.assertIn("tool.requested", names)
        self.assertIn("tool.completed", names)
        self.assertIn("permission.requested", names)
        self.assertIn("permission.denied", names)
        self.assertIn("tool.failed", names)

        serialized = str([e.metadata for e in captured])
        self.assertNotIn("SECRET-FILE-DATA", serialized)
        self.assertNotIn("SECRET-WRITE", serialized)


if __name__ == "__main__":
    unittest.main()
