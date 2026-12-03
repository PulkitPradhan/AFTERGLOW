"""Regression tests for Phase 2 agent loop and CLI behavior."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from harness.agent import AgentRuntime, MaxStepsExceededError
from harness.llm import LLMError, LLMResponse, TokenUsage
from harness.tools import build_default_registry


class _FakeClient:
    def __init__(self, responses: list[LLMResponse]) -> None:
        self._responses = list(responses)
        self.calls: list[list[dict]] = []

    def chat_completions(self, messages, tools=None) -> LLMResponse:
        self.calls.append([dict(m) for m in messages])
        if not self._responses:
            raise AssertionError("No more fake responses")
        return self._responses.pop(0)


class AgentRuntimeTests(unittest.TestCase):
    def test_max_steps_prevents_infinite_loop(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "a.txt").write_text("hi", encoding="utf-8")
            loop_msg = {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {"name": "read_file", "arguments": '{"path": "a.txt"}'},
                    }
                ],
            }
            client = _FakeClient([LLMResponse(message=loop_msg) for _ in range(5)])
            runtime = AgentRuntime(client=client, registry=build_default_registry(ws), max_steps=3)
            with self.assertRaises(MaxStepsExceededError):
                runtime.run_turn("loop")
            self.assertEqual(len(client.calls), 3)

    def test_malformed_tool_calls_raises_llm_error_not_traceback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client = _FakeClient([LLMResponse(message={"role": "assistant", "tool_calls": "bad"})])
            runtime = AgentRuntime(client=client, registry=build_default_registry(Path(tmp)))
            with self.assertRaises(LLMError):
                runtime.run_turn("hi")

    def test_malformed_batch_is_rejected_before_dispatch_or_history_update(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client = _FakeClient([LLMResponse(message={
                "role": "assistant",
                "tool_calls": [
                    {"id": "call_1", "type": "function", "function": {
                        "name": "read_file", "arguments": '{"path": "example.txt"}',
                    }},
                    {"type": "function", "function": {
                        "name": "read_file", "arguments": "{}",
                    }},
                ],
            })])
            registry = build_default_registry(Path(tmp))
            runtime = AgentRuntime(client=client, registry=registry)
            with patch.object(registry, "dispatch", wraps=registry.dispatch) as dispatch:
                with self.assertRaises(LLMError):
                    runtime.run_turn("Read the file")
                dispatch.assert_not_called()
            self.assertEqual([msg["role"] for msg in runtime.messages], ["system", "user"])

    def test_reset_restores_only_system_prompt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client = _FakeClient(
                [LLMResponse(message={"role": "assistant", "content": "hello"}, usage=TokenUsage(1, 1, 2))]
            )
            runtime = AgentRuntime(client=client, registry=build_default_registry(Path(tmp)))
            result = runtime.run_turn("hi")
            self.assertEqual(result.reply, "hello")
            self.assertGreater(len(runtime.messages), 1)
            runtime.reset()
            self.assertEqual(len(runtime.messages), 1)
            self.assertEqual(runtime.messages[0]["role"], "system")


if __name__ == "__main__":
    unittest.main()
