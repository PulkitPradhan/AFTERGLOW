"""Foundation verification tests."""

import json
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


if __name__ == "__main__":
    unittest.main()
