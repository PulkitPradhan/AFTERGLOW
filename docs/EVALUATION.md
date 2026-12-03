# Evaluation

The official evaluator comes from [BeNikk/coding-harness](https://github.com/BeNikk/coding-harness/tree/eb9f0bddef33007c363411295178d65ebcf9e5aa) at commit `eb9f0bddef33007c363411295178d65ebcf9e5aa`. The fetch script materializes `run.py`, `cases.py`, `framework.py`, and `mock_server.py` directly from that revision's Git blobs. The local evaluator checkout and generated test directory are ignored by Git.

```sh
python scripts/fetch_evaluator.py
python tests/run.py all 5 -v
python -m unittest discover -s regression_tests -v
```

CI uses Python 3.12 on Ubuntu. The official tests drive the CLI using a local mock HTTP provider. The project's regression tests check configuration and response parsing, ordered and bounded turns, path confinement and approvals, skill rendering, subagent isolation, context compaction, event handling, and evaluator integrity. CI also builds the distribution wheel and checks the installed CLI from outside the repository.

| Phase | Coverage | Official cases |
| --- | --- | ---: |
| 0 | HTTP client and configuration | 8 |
| 1 | Tool registry, read paths and tool history | 5 |
| 2 | Chat, bounded tool loop and slash commands | 12 |
| 3 | Writes, commands, timeouts and approvals | 14 |
| 4 | Skill discovery, invocation and rendering | 13 |
| 5 | Subagents, project instructions and compaction | 5 |
| | Total | 57 |

The [runtime-events baseline](https://github.com/PulkitPradhan/AFTERGLOW/commit/545b5115d9dac7260bff5dfb993966d53f6d7d4c) passed 57 official cases and 23 regression tests. The acceptance fixes add regressions and the [runtime-events pull request](https://github.com/PulkitPradhan/AFTERGLOW/pull/8) records the verification evidence for those changes.

## Limits of the evidence

- Provider interoperability requires a real endpoint and model with tool support. The mock suite validates the wire protocol under controlled responses.
- The context threshold is heuristic. A large system prompt, active user message or retained tool batch can exceed it.
- Approval gates shell execution, which has ordinary OS permissions. File path checks resolve symlinks at check time. Command output is captured before truncation, and descendant cleanup has POSIX process-group semantics.
- Concurrent filesystem changes between path validation and file open remain a confinement risk. The independent audit identified this from source inspection.
- Slash commands initialize provider configuration first. The `use_skill` tool truncates long skill bodies at the tool output limit. Direct slash invocation retains the full body.
- Runtime observers are in-process and synchronous and receive shared event metadata. The CLI has no built-in event exporter.
