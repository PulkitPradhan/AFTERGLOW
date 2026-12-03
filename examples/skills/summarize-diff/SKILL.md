---
name: summarize-diff
description: Summarize staged or unstaged git changes in the current workspace.
---

Inspect the current git repository changes and provide a concise engineering summary for $ARGUMENTS:

1. Run `git status --short` and `git diff --stat` using `run_command`.
2. Highlight key modified files, risks, and missing tests.
