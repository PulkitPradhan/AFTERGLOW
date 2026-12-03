#!/usr/bin/env python3
"""Fetch and verify the pinned official evaluation suite without redistributing it."""

import shutil
import subprocess
import sys
from pathlib import Path

EVAL_REPO_URL = "https://github.com/BeNikk/coding-harness.git"
PINNED_SHA = "eb9f0bddef33007c363411295178d65ebcf9e5aa"
REPO_ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = REPO_ROOT / ".eval-upstream"
TESTS_DIR = REPO_ROOT / "tests"
TEST_FILES = ("run.py", "cases.py", "framework.py", "mock_server.py")


def ensure_upstream_checkout() -> Path:
    """Ensure .eval-upstream exists at the exact pinned commit SHA."""
    if CACHE_DIR.exists():
        rev = subprocess.run(
            ["git", "-C", str(CACHE_DIR), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
        )
        if rev.returncode == 0 and rev.stdout.strip() == PINNED_SHA:
            return CACHE_DIR
        shutil.rmtree(CACHE_DIR)

    subprocess.run(
        ["git", "clone", "--no-checkout", EVAL_REPO_URL, str(CACHE_DIR)],
        check=True,
    )
    subprocess.run(
        ["git", "-C", str(CACHE_DIR), "checkout", "--detach", PINNED_SHA],
        check=True,
    )
    actual = subprocess.check_output(
        ["git", "-C", str(CACHE_DIR), "rev-parse", "HEAD"],
        text=True,
    ).strip()
    if actual != PINNED_SHA:
        raise RuntimeError(f"Expected evaluator SHA {PINNED_SHA}, got {actual}")
    return CACHE_DIR


def sync_tests(upstream_dir: Path) -> None:
    """Materialize official test files from the pinned Git tree."""
    TESTS_DIR.mkdir(parents=True, exist_ok=True)
    for name in TEST_FILES:
        contents = subprocess.check_output(
            ["git", "--no-replace-objects", "-C", str(upstream_dir), "cat-file",
             "blob", f"{PINNED_SHA}:tests/{name}"],
        )
        (TESTS_DIR / name).write_bytes(contents)


def main() -> int:
    upstream = ensure_upstream_checkout()
    sync_tests(upstream)
    print(f"Evaluator ready at pinned SHA {PINNED_SHA} in {TESTS_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
