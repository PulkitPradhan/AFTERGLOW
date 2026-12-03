"""Regression tests for Phase 0 configuration and LLM client."""

import io
import os
from pathlib import Path
import tempfile
import unittest
from urllib.error import HTTPError
from unittest.mock import patch

from harness.config import load_config, load_dotenv
from harness.llm import LLMClient, LLMError


class ConfigLoadingTests(unittest.TestCase):
    def setUp(self) -> None:
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.workspace = root / "workspace"
        self.workspace.mkdir()
        self.repo = root / "repo"
        self.repo.mkdir()

        self.enterContext(patch.dict(os.environ, {}, clear=True))
        # Redirect only repository discovery so both dotenv reads use real fixture files.
        self.enterContext(patch("harness.config.__file__", str(self.repo / "harness" / "config.py")))

    def test_load_config_requires_base_url_and_model(self) -> None:
        with self.assertRaisesRegex(ValueError, "Missing required configuration"):
            load_config(workspace=self.workspace)

    def test_load_config_requires_base_url_when_model_is_set(self) -> None:
        os.environ["LLM_MODEL"] = "test-model"

        with self.assertRaisesRegex(ValueError, "Missing required configuration"):
            load_config(workspace=self.workspace)

    def test_load_config_requires_model_when_base_url_is_set(self) -> None:
        os.environ["LLM_BASE_URL"] = "https://provider.invalid/v1"

        with self.assertRaisesRegex(ValueError, "Missing required configuration"):
            load_config(workspace=self.workspace)

    def test_load_config_prefers_workspace_dotenv_over_repository_dotenv(self) -> None:
        (self.workspace / ".env").write_text(
            "LLM_BASE_URL=https://workspace.invalid/v1\nLLM_MODEL=workspace-model\n",
            encoding="utf-8",
        )
        (self.repo / ".env").write_text(
            "LLM_BASE_URL=https://repo.invalid/v1\nLLM_MODEL=repo-model\n"
            "LLM_COMMAND_TIMEOUT=12\n",
            encoding="utf-8",
        )

        config = load_config(workspace=self.workspace)

        self.assertEqual(config.base_url, "https://workspace.invalid/v1")
        self.assertEqual(config.model, "workspace-model")
        self.assertEqual(config.command_timeout, 12)

    def test_load_config_falls_back_to_repository_dotenv(self) -> None:
        (self.repo / ".env").write_text(
            "LLM_BASE_URL=https://repo.invalid/v1\nLLM_MODEL=repo-model\n",
            encoding="utf-8",
        )

        config = load_config(workspace=self.workspace)

        self.assertEqual(config.base_url, "https://repo.invalid/v1")
        self.assertEqual(config.model, "repo-model")

    def test_load_config_prefers_exported_values_over_both_dotenv_files(self) -> None:
        os.environ.update(
            LLM_BASE_URL="https://exported.invalid/v1",
            LLM_MODEL="exported-model",
        )
        for directory, label in ((self.workspace, "workspace"), (self.repo, "repo")):
            (directory / ".env").write_text(
                f"LLM_BASE_URL=https://{label}.invalid/v1\nLLM_MODEL={label}-model\n",
                encoding="utf-8",
            )

        config = load_config(workspace=self.workspace)

        self.assertEqual(config.base_url, "https://exported.invalid/v1")
        self.assertEqual(config.model, "exported-model")


class ConfigAndLLMTests(unittest.TestCase):
    def test_dotenv_preserves_existing_environment_variables(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            env_file.write_text(
                "LLM_BASE_URL=https://dotenv.example/v1\n"
                "LLM_API_KEY='dotenv-key'\n"
                "LLM_MODEL=\"dotenv-model\"\n",
                encoding="utf-8",
            )
            with patch.dict(
                os.environ,
                {
                    "LLM_BASE_URL": "https://env.example/v1",
                    "LLM_MODEL": "env-model",
                },
                clear=True,
            ):
                load_dotenv(env_file)
                self.assertEqual(os.environ["LLM_BASE_URL"], "https://env.example/v1")
                self.assertEqual(os.environ["LLM_MODEL"], "env-model")
                self.assertEqual(os.environ["LLM_API_KEY"], "dotenv-key")

    def test_rate_limit_retry_uses_remaining_wall_clock_budget(self) -> None:
        elapsed = 0.0
        timeouts = []

        def reject(request, timeout):
            nonlocal elapsed
            timeouts.append(timeout)
            if len(timeouts) == 2:
                elapsed += 4.4
            raise HTTPError(request.full_url, 429, "Too Many Requests", {}, io.BytesIO())

        def sleep(delay):
            nonlocal elapsed
            elapsed += delay

        client = LLMClient("https://unused.example/v1", "", "model")
        with (
            patch("harness.llm.urllib.request.urlopen", side_effect=reject),
            patch("harness.llm.time.monotonic", side_effect=lambda: elapsed),
            patch("harness.llm.time.sleep", side_effect=sleep),
        ):
            with self.assertRaises(LLMError) as error:
                client.chat_completions([])
        self.assertEqual(error.exception.status, 429)
        self.assertEqual(timeouts, [120.0, 4.5])
        self.assertLess(elapsed, 5)

    def test_parse_response_rejects_malformed_payloads(self) -> None:
        with self.assertRaises(LLMError):
            LLMClient._parse_response("not json")
        with self.assertRaises(LLMError):
            LLMClient._parse_response("{}")
        with self.assertRaises(LLMError):
            LLMClient._parse_response('{"choices": [{}]}')

    def test_invalid_optional_usage_does_not_discard_assistant_reply(self) -> None:
        resp = LLMClient._parse_response(
            '{"choices": [{"message": {"role": "assistant", "content": "hi"}}], '
            '"usage": {"total_tokens": "unknown"}}'
        )
        self.assertEqual(resp.message["content"], "hi")
        self.assertIsNone(resp.usage)

    def test_parse_response_extracts_message_and_usage(self) -> None:
        resp = LLMClient._parse_response(
            '{"choices": [{"message": {"role": "assistant", "content": "hi"}}], '
            '"usage": {"prompt_tokens": 3, "completion_tokens": 4, "total_tokens": 7}}'
        )
        self.assertEqual(resp.message["content"], "hi")
        self.assertIsNotNone(resp.usage)
        assert resp.usage is not None
        self.assertEqual(resp.usage.total_tokens, 7)


if __name__ == "__main__":
    unittest.main()
