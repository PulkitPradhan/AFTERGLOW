# AFTERGLOW

An extensible, local-first agentic coding runtime.

[![AFTERGLOW CI](https://github.com/PulkitPradhan/AFTERGLOW/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/PulkitPradhan/AFTERGLOW/actions/workflows/ci.yml)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-555)](pyproject.toml)
[![MIT license](https://img.shields.io/badge/License-MIT-555)](LICENSE)

**Verified core baseline** · 57/57 official cases, 34/34 regressions, and an installed CLI check on Python 3.12. [Revision `80c81b2`](https://github.com/PulkitPradhan/AFTERGLOW/commit/80c81b25985c0e0b07e756cfa18e96daf6327cd0) · [CI run](https://github.com/PulkitPradhan/AFTERGLOW/actions/runs/47056225372)

## Overview

AFTERGLOW connects a model that supports function calling to a local project. You submit a task from the terminal. The runtime sends conversation messages and tool schemas to a configured Chat Completions endpoint, validates the model's requests, and returns tool results so the model can continue. File operations and shell execution happen on your machine.

The model client, turn loop, tool registry, and permission policy have separate interfaces. You can register tools or attach an event observer without changing the HTTP client. The current release is a Python coding harness with zero external runtime dependencies. The longer-term direction is an agentic development environment (ADE) built on this core.

## Capabilities

| Area | Implemented |
| --- | --- |
| Model and CLI | OpenAI-compatible HTTP client, one-shot prompts, interactive history, token usage reported by the provider, installable `afterglow` command |
| Tools and approval | Extensible registry, argument validation, workspace path checks, approval-gated writes and shell commands, command timeouts and truncated output |
| Context and delegation | `AGENTS.md` instructions, on-demand skill instructions, context compaction, isolated sequential subagents, and a request budget shared per turn |
| Observability and evaluation | Structured runtime event hooks, a pinned mock-provider suite, project regressions, and wheel verification in CI |

## Architecture

```mermaid
flowchart TB
    User["User"] --> CLI["CLI"]
    CLI --> Agent["AgentRuntime"]
    Agent <-->|Messages and replies| Client["LLMClient"]
    Client <-->|Chat Completions| Provider["Model endpoint"]
    Agent <-->|Tool calls and results| Registry["ToolRegistry"]
    Registry --> Policy["PermissionPolicy"]
    Registry --> Workspace["Workspace and shell"]
    Agent -.-> Events["EventBus"]
    Registry -.-> Events
```

The CLI assembles configuration and runtime components. The registry checks arguments and asks the permission policy before dispatching sensitive tools. Dashed arrows mark event observation. See [Architecture](docs/ARCHITECTURE.md) for the full diagrams and the [Implementation guide](docs/IMPLEMENTATION.md) for a source walkthrough.

## Installation

Use Git and Python 3.12 or later. On a POSIX shell, run the following from the directory where you want the checkout.

```sh
git clone https://github.com/PulkitPradhan/AFTERGLOW.git
cd AFTERGLOW
AFTERGLOW_ROOT=$(pwd)
python3 --version
python3 -m venv .venv
. .venv/bin/activate
```

Create a disposable workspace and its provider configuration. Replace the example endpoint, key, and model with values from your provider. Leave the key empty if the endpoint accepts requests without a token.

```sh
PRACTICE_DIR=$(mktemp -d)
cd "$PRACTICE_DIR"
cat > .env <<'ENV'
LLM_BASE_URL=https://provider.example/v1
LLM_API_KEY=replace-with-your-key
LLM_MODEL=replace-with-tool-capable-model
ENV
printf '# Practice project\n' > NOTES.md
python "$AFTERGLOW_ROOT/harness/main.py" -p 'Read NOTES.md and summarize it.'
```

To install the CLI into the active environment, use either pip or uv.

```sh
python -m pip install "$AFTERGLOW_ROOT"
```

With uv installed, the equivalent command is:

```sh
uv pip install --python "$AFTERGLOW_ROOT/.venv/bin/python" "$AFTERGLOW_ROOT"
```

Then run `afterglow` from the directory you want it to work in. The current working directory is the workspace for both launch methods.

## Configuration

| Environment variable | Purpose | Default |
| --- | --- | --- |
| `LLM_BASE_URL` | Chat Completions API base URL. The client appends `/chat/completions`. Supply the provider's version prefix if required. | Required |
| `LLM_API_KEY` | Value sent in the Bearer authorization header | Empty |
| `LLM_MODEL` | Provider's model identifier. Choose a model that supports Chat Completions function tools. | Required |
| `LLM_COMMAND_TIMEOUT` | Positive, finite shell command timeout in seconds | `30` |
| `LLM_CONTEXT_LIMIT` | Approximate token threshold for compaction | `100000` |

Exported environment values take precedence, followed by the workspace's `.env` and the `.env` next to the source checkout when launched from source. For the installed CLI, keep configuration in the workspace or exported environment. Keep real keys out of Git.

## Usage

```sh
afterglow
afterglow -p 'Read NOTES.md and give me a one-sentence summary.'
afterglow -p 'Create greet.py that prints hello, then run it with python.'
```

The first command starts a session that keeps conversation history in memory. The other examples run one turn each. For a write, check the path and character count. For shell execution, check the command shown. Enter `y` or `yes` to allow that call, or `n` to deny it. The model receives the denial as a tool result and can continue the turn. The default keeps the approval prompts enabled. Use the disposable workspace for practice.

| Command | Effect |
| --- | --- |
| `/help` | List built-in commands and discovered skills |
| `/clear` | Reset conversation history |
| `/tokens` | Show estimated context size and threshold |
| `/compact` | Attempt to compact earlier history |
| `/exit` | End the session |

**Skills.** Add `skills/<folder>/SKILL.md` in the workspace. Names and descriptions enter the system prompt, and instructions are supplied on invocation. Try the included example:

```sh
git init -q
printf '.env\n' > .gitignore
git add NOTES.md
printf 'An example change.\n' >> NOTES.md
mkdir -p skills
cp -R "$AFTERGLOW_ROOT/examples/skills/summarize-diff" skills/
afterglow -p '/summarize-diff focus on behavior changes'
```

The example skill expects a Git workspace when it inspects a diff. **Subagents.** Ask the model to use `run_subagent` for a bounded task, for example: “Use a subagent to read NOTES.md and return its heading.” The model decides whether to call the tool. A child has fresh history and shares workspace access, approval rules, and the turn's request budget.

## Evaluation

The official runner from [BeNikk/coding-harness](https://github.com/BeNikk/coding-harness/tree/eb9f0bddef33007c363411295178d65ebcf9e5aa) launches the actual CLI against a local mock model server. Its six phases cover HTTP, tool dispatch, the agent loop, execution and permissions, skills, and advanced context and subagents.

```sh
cd "$AFTERGLOW_ROOT"
python scripts/fetch_evaluator.py
python tests/run.py all 5 -v
python -m unittest discover -s regression_tests -v
```

The fetch script reads official files from pinned commit `eb9f0bddef33007c363411295178d65ebcf9e5aa`. CI runs both suites on Ubuntu, builds and installs the wheel, then checks the CLI from outside the repository. See [Evaluation](docs/EVALUATION.md) for the phase counts, evidence links, and limits of the mock tests.

## Security and limitations

- File writes and shell commands require explicit approval by default. The `--yes` flag approves both for the invocation. Shell commands run with your OS user's permissions. The filtered subprocess environment removes specific provider key names.
- File tools check whether resolved paths stay inside the workspace. Concurrent path changes between validation and opening leave a known time-of-check/time-of-use (TOCTOU) risk.
- The configured endpoint receives prompts, applicable workspace instructions, and tool results included in history. Review what your provider may receive before working with sensitive files. Live provider interoperability remains unverified.
- Context size is a heuristic. Large retained messages can exceed the threshold. Shell output is captured before truncation, and descendant cleanup uses POSIX process-group behavior.
- Event observers run synchronously with shared metadata. The CLI ships without an event exporter. See [additional limitations](docs/EVALUATION.md#limits-of-the-evidence).

## Roadmap

The ADE roadmap includes a custom agent builder, reusable workflows, deterministic verification gates, an execution timeline, provider fallback, session persistence, checkpoints and rollback, MCP and AERLOG integration, and a graphical interface. These capabilities are planned.

## Contributing and license

See [CONTRIBUTING.md](CONTRIBUTING.md) for local setup, tests, and PR expectations. AFTERGLOW is available under the [MIT license](LICENSE).
