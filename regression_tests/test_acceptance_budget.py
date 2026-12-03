"""Acceptance regressions for the interactive and shared model request budget."""

import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from contextlib import redirect_stdout

from harness.agent import AgentRuntime, ExecutionBudget
from harness.config import RuntimeConfig
from harness.llm import LLMResponse
from harness.main import run_cli
from harness.tools import ToolRegistry


class ReplyClient:
    def __init__(self):
        self.calls = 0

    def chat_completions(self, messages, tools=None):
        self.calls += 1
        return LLMResponse({"role": "assistant", "content": "confirmed"})


class BudgetAcceptanceTests(unittest.TestCase):
    def test_interactive_session_answers_more_than_forty_turns(self):
        client = ReplyClient()
        stdout = io.StringIO()
        with TemporaryDirectory() as tmp, redirect_stdout(stdout):
            config = RuntimeConfig("https://unused.example", "", "mock", Path(tmp))
            with (
                patch("harness.main.load_config", return_value=config),
                patch("harness.main.LLMClient", return_value=client),
                patch("sys.stdin", io.StringIO("hello\n" * 41 + "/exit\n")),
                patch("sys.stderr", io.StringIO()),
            ):
                self.assertEqual(run_cli([]), 0)
        self.assertEqual(client.calls, 41)
        self.assertEqual(stdout.getvalue().splitlines(), ["confirmed"] * 41)

    def test_compaction_counts_as_a_model_request(self):
        client = ReplyClient()
        budget = ExecutionBudget(max_requests=2)
        runtime = AgentRuntime(client, ToolRegistry(), budget=budget, context_limit=100)
        runtime.messages.extend([
            {"role": "user", "content": "Earlier conversation " * 80},
            {"role": "assistant", "content": "Earlier reply"},
        ])

        self.assertEqual(runtime.run_turn("Next question").reply, "confirmed")
        self.assertEqual(client.calls, 2)
        self.assertEqual(budget.used_requests, 2)

    def test_compaction_preserves_last_request_for_the_turn(self):
        client = ReplyClient()
        runtime = AgentRuntime(
            client, ToolRegistry(), budget=ExecutionBudget(max_requests=1), context_limit=100,
        )
        runtime.messages.extend([
            {"role": "user", "content": "Earlier conversation " * 80},
            {"role": "assistant", "content": "Earlier reply"},
        ])

        self.assertEqual(runtime.run_turn("Next question").reply, "confirmed")
        self.assertEqual(client.calls, 1)
