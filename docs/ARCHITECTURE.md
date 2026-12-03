# Architecture

`harness/main.py` composes configuration, skills, project instructions, the HTTP client, a tool registry, the interactive approval policy, and a shared event bus. `harness.json` supplies the evaluator entry point. Calling the CLI without a prompt starts a line-oriented session. A one-shot or interactive reply goes to stdout, while approval prompts, token usage, and errors go to stderr.

`AgentRuntime` builds each request from the conversation and the current tool schemas. It validates the complete assistant tool batch before dispatch. For each call it appends a tool message with the original call ID, in response order. A plain assistant response completes the turn. Parent and child agents share a 40-request budget for each CLI turn, including summary requests. The parent and each child have respective 20- and 15-step loop limits. HTTP retries inside one client call have a separate backoff cap.

| Component | Responsibility |
| --- | --- |
| `config.py`, `llm.py` | Environment precedence, Chat Completions transport, rate-limit backoff, response parsing |
| `agent.py`, `context.py` | Turn and request limits, ordered conversation records, project instructions, context compaction |
| `tools.py`, `permissions.py` | Schemas, argument validation, dispatch, file and command tools, approval decisions |
| `skills.py` | Workspace skill discovery, metadata, instruction rendering |
| `events.py` | Synchronous optional observers with session IDs, UTC timestamps, durations and metadata |

## Workspace and provider boundary

File tools resolve paths under the workspace and reject resolved paths outside it. `AGENTS.md` and skill files contribute prompt text. Python code enforces permissions independently. Shell commands run with the invoking user's permissions from the workspace directory and inherit a filtered environment. The provider can receive tool results and history when they are needed for a turn or summary.

Subagents run sequentially with fresh conversation histories and a reduced tool list. They share the parent workspace, permissions, client and budget. The parent receives each child's final answer as a tool result.

The CLI creates an event bus with no observers. Embedders can pass one to the runtime and the registry for events on model calls, tools, permission decisions and compaction. The CLI composition also emits session and subagent events.
