"""Foundation verification tests."""

import json
import subprocess
import tempfile
from unittest.mock import patch
import unittest
from pathlib import Path

from scripts import fetch_evaluator

REPO_ROOT = Path(__file__).resolve().parent.parent


class FoundationTests(unittest.TestCase):
    def test_harness_json_command(self) -> None:
        cfg = json.loads((REPO_ROOT / "harness.json").read_text(encoding="utf-8"))
        self.assertEqual(cfg.get("command"), ["python", "harness/main.py"])

    def test_evaluator_pinned_sha(self) -> None:
        self.assertEqual(
            fetch_evaluator.PINNED_SHA,
            "eb9f0bddef33007c363411295178d65ebcf9e5aa",
        )


    def test_evaluator_sync_uses_pinned_blobs_even_with_dirty_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            upstream = root / "upstream"
            upstream.mkdir()
            subprocess.run(["git", "init", "-q", str(upstream)], check=True)
            upstream_tests = upstream / "tests"
            upstream_tests.mkdir()
            fixture = upstream_tests / "fixture.py"
            fixture.write_bytes(b"pinned fixture\n")
            subprocess.run(["git", "-C", str(upstream), "add", "."], check=True)
            subprocess.run(
                ["git", "-C", str(upstream), "-c", "user.name=Fixture", "-c",
                 "user.email=fixture@example.invalid", "commit", "-qm", "fixture"],
                check=True,
            )
            pinned = subprocess.check_output(
                ["git", "-C", str(upstream), "rev-parse", "HEAD"], text=True,
            ).strip()
            fixture.write_bytes(b"local changes\n")

            copied = root / "copied"
            with (
                patch.object(fetch_evaluator, "PINNED_SHA", pinned),
                patch.object(fetch_evaluator, "TESTS_DIR", copied),
                patch.object(fetch_evaluator, "TEST_FILES", ("fixture.py",)),
            ):
                fetch_evaluator.sync_tests(upstream)
            self.assertEqual((copied / "fixture.py").read_bytes(), b"pinned fixture\n")


if __name__ == "__main__":
    unittest.main()
