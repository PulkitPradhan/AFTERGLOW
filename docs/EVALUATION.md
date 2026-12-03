# Evaluation

## Verified core baseline

The integrated revision `80c81b25985c0e0b07e756cfa18e96daf6327cd0` passed 57 official cases and 34 project regressions locally on Python 3.12.15. GitHub Actions on Python 3.12 and Ubuntu passed both suites, built the wheel, installed it, and invoked `afterglow --help` outside the checkout. [Main CI run](https://github.com/PulkitPradhan/AFTERGLOW/actions/runs/47056225372) · [Runtime-events and acceptance PR CI](https://github.com/PulkitPradhan/AFTERGLOW/actions/runs/47055971798)

## Official suite

The evaluator comes from [BeNikk/coding-harness](https://github.com/BeNikk/coding-harness/tree/eb9f0bddef33007c363411295178d65ebcf9e5aa) at pinned commit `eb9f0bddef33007c363411295178d65ebcf9e5aa`. The fetch script materializes `run.py`, `cases.py`, `framework.py`, and `mock_server.py` directly from that revision's Git blobs. The upstream checkout and generated tests are ignored by Git.

The runner starts the actual CLI in a temporary workspace with test files and a local HTTP server as its provider. The server records Chat Completions requests and sends scripted replies, tool calls, or errors. Tests compare request payloads, output, process status, and filesystem changes with their expectations.

| Phase | Coverage | Cases |
| --- | --- | ---: |
| 0 | HTTP client and configuration | 8 |
| 1 | Tool registry, read paths, and tool history | 5 |
| 2 | Chat, bounded tool loop, and slash commands | 12 |
| 3 | Writes, commands, timeouts, and approvals | 14 |
| 4 | Skill discovery, invocation, and rendering | 13 |
| 5 | Subagents, project instructions, and compaction | 5 |
| | **Total** | **57** |

## Reproduce verification

Run from the repository root using Python 3.12 or later.

```sh
python scripts/fetch_evaluator.py
python tests/run.py all 5 -v
python -m unittest discover -s regression_tests -v
```

The project regressions cover configuration, provider-response handling, ordered and bounded turns, file path checks and approvals, skills, context, subagent isolation, events, and evaluator integrity. The [CI workflow](../.github/workflows/ci.yml) also verifies installation from the generated wheel.

## Limits of the evidence

- The mock server validates the protocol and controlled scenarios. Live-provider interoperability remains unverified. No live provider credentials were available during core acceptance.
- Compaction uses a heuristic. A large system prompt, active user message, or retained tool batch can exceed the threshold.
- Approval gates shell execution, which uses ordinary OS permissions. Command output is captured before truncation. Descendant cleanup has POSIX process-group semantics.
- File path checks resolve symlinks before opening files. The independent audit identified a remaining confinement risk if the filesystem changes between validation and opening.
- Slash commands initialize provider configuration first. `use_skill` truncates long rendered instructions at the tool output limit. Direct slash invocation retains the full body.
- Event observers are in-process and synchronous and receive shared metadata. The CLI has no built-in event exporter.
