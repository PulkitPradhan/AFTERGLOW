"""Regression tests for Phase 1 tool registry and read_file safety."""

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from harness.tools import MAX_TOOL_OUTPUT_CHARS, build_default_registry


class ToolRegistryTests(unittest.TestCase):
    def test_read_file_rejects_traversal_and_symlink_escape(self) -> None:
        with tempfile.TemporaryDirectory() as outer:
            outer_path = Path(outer)
            secret = outer_path / "secret.txt"
            secret.write_text("TOP-SECRET", encoding="utf-8")

            workspace = outer_path / "ws"
            workspace.mkdir()
            (workspace / "ok.txt").write_text("hello", encoding="utf-8")
            escape_link = workspace / "escape.txt"
            os.symlink(secret, escape_link)

            registry = build_default_registry(workspace)

            self.assertEqual(registry.dispatch("read_file", '{"path": "ok.txt"}'), "hello")

            trav = registry.dispatch("read_file", '{"path": "../secret.txt"}')
            self.assertIn("Error", trav)
            self.assertNotIn("TOP-SECRET", trav)

            sym = registry.dispatch("read_file", '{"path": "escape.txt"}')
            self.assertIn("Error", sym)
            self.assertNotIn("TOP-SECRET", sym)

    def test_invalid_arguments_and_unknown_tool_return_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            registry = build_default_registry(Path(tmp))
            self.assertIn("Error", registry.dispatch("read_file", "{bad json"))
            self.assertIn("Error", registry.dispatch("read_file", "{}"))
            self.assertIn("Error", registry.dispatch("read_file", '{"path": 123}'))
            self.assertIn("Error", registry.dispatch("nonexistent", "{}"))

    def test_read_file_reads_only_a_bounded_prefix(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            (workspace / "large.txt").touch()
            stream = MagicMock()
            stream.__enter__.return_value = stream
            stream.read.return_value = "a" * (MAX_TOOL_OUTPUT_CHARS + 1)
            with patch.object(Path, "open", return_value=stream):
                result = build_default_registry(workspace).dispatch("read_file", {"path": "large.txt"})
            stream.read.assert_called_once_with(MAX_TOOL_OUTPUT_CHARS + 1)
            self.assertIn("truncated", result)

    def test_read_file_truncates_large_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "big.txt").write_text("a" * (MAX_TOOL_OUTPUT_CHARS + 5000), encoding="utf-8")
            registry = build_default_registry(ws)
            out = registry.dispatch("read_file", '{"path": "big.txt"}')
            self.assertIn("truncated", out)
            self.assertLess(len(out), MAX_TOOL_OUTPUT_CHARS + 200)


if __name__ == "__main__":
    unittest.main()
