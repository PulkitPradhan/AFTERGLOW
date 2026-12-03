"""Regression tests for Phase 3 write_file, run_command, and permission safety."""

import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from harness.config import load_config
from harness.permissions import PermissionPolicy, make_stdin_approval_callback
from harness.tools import build_default_registry


class ExecutionSafetyTests(unittest.TestCase):
    def test_write_file_rejects_traversal_and_symlink_escape(self) -> None:
        with tempfile.TemporaryDirectory() as outer:
            outer_path = Path(outer)
            outside = outer_path / "outside.txt"
            ws = outer_path / "ws"
            ws.mkdir()
            sub_dir = outer_path / "external_dir"
            sub_dir.mkdir()
            os.symlink(sub_dir, ws / "link_dir")

            registry = build_default_registry(ws, permission_policy=PermissionPolicy(auto_approve=True))

            res1 = registry.dispatch("write_file", '{"path": "../outside.txt", "content": "x"}')
            self.assertIn("Error", res1)
            self.assertFalse(outside.exists())

            res2 = registry.dispatch("write_file", '{"path": "link_dir/pwn.txt", "content": "x"}')
            self.assertIn("Error", res2)
            self.assertFalse((sub_dir / "pwn.txt").exists())

    def test_permission_policy_accepts_only_yes_case_insensitive(self) -> None:
        for answer, expected in [("y\n", True), ("YES\n", True), ("Yes\n", True), ("n\n", False), ("yeah\n", False), ("", False)]:
            cb = make_stdin_approval_callback(stdin=io.StringIO(answer), prompt_out=io.StringIO())
            policy = PermissionPolicy(auto_approve=False, approval_callback=cb)
            decision = policy.check("write_file", {"path": "a.txt", "content": "x"}, requires_approval=True)
            self.assertEqual(decision.approved, expected, f"Failed for answer={answer!r}")

    def test_run_command_redacts_api_keys_from_subprocess_env(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            with patch.dict(os.environ, {"LLM_API_KEY": "super-secret-xyz", "OPENAI_API_KEY": "sk-secret"}):
                registry = build_default_registry(ws, permission_policy=PermissionPolicy(auto_approve=True))
                out = registry.dispatch(
                    "run_command",
                    '{"command": "python -c \\"import os; print(os.environ.get(\'LLM_API_KEY\', \'MISSING\'), os.environ.get(\'OPENAI_API_KEY\', \'MISSING\'))\\""}',
                )
                self.assertIn("MISSING MISSING", out)
                self.assertNotIn("super-secret-xyz", out)

    def test_command_timeout_rejects_non_finite_values(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for timeout in ("inf", "nan"):
                with self.subTest(timeout=timeout), patch.dict(os.environ, {
                    "LLM_BASE_URL": "http://localhost:1/v1",
                    "LLM_MODEL": "mock",
                    "LLM_COMMAND_TIMEOUT": timeout,
                }, clear=True):
                    with self.assertRaises(ValueError):
                        load_config(workspace=Path(tmp))

    def test_invalid_command_timeout_raises_value_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(
                os.environ,
                {"LLM_BASE_URL": "http://localhost:1/v1", "LLM_MODEL": "m", "LLM_COMMAND_TIMEOUT": "0"},
                clear=True,
            ):
                with self.assertRaises(ValueError):
                    load_config(workspace=Path(tmp))


if __name__ == "__main__":
    unittest.main()
