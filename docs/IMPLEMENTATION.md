# Implementation guide

Start with the [component and sequence diagrams](ARCHITECTURE.md). The source is a Python package with one CLI entry point and no external runtime dependencies. The walkthrough follows a prompt from setup through the final reply.

## 1. Start the CLI and load settings

[`harness/main.py`](../harness/main.py) exposes `main(argv)`. It can be called as a script, through the installed `afterglow` entry point, or through the command in [`harness.json`](../harness.json). `run_cli` parses `-p` / `--prompt` and `--yes`, then assembles the configuration, skills, project instructions, client, registry, permission policy, budget, and event bus.

- **Input.** CLI arguments, current working directory, process environment, and available `.env` files.
- **Behavior.** `config.load_config` fills unset environment variables from the workspace `.env` and then the directory above the `harness` package. `RuntimeConfig` holds the resolved workspace, endpoint, key, model, approval mode, and limits. `context.load_project_instructions` reads workspace `AGENTS.md` for the system prompt when the path is valid.
- **Output and errors.** Replies go to stdout, and diagnostics, usage, and approval prompts go to stderr. Missing settings or invalid limits raise `ValueError`. The CLI boundary translates runtime failures into readable errors and a nonzero exit status. In interactive mode, a step or budget error is reported and the input loop can continue.

The standard library handles the terminal interaction and filesystem paths. See [`config.py`](../harness/config.py) for the value parsing and the [configuration table](../README.md#configuration) for user-facing settings.

## 2. Call the model and manage the turn

[`LLMClient.chat_completions(messages, tools)`](../harness/llm.py) uses `json` and `urllib.request` to send the model name, messages, and any supplied tool schemas as an HTTP POST. It sends a Bearer header and a project user agent. The method returns an `LLMResponse` containing the assistant message, optional `TokenUsage`, and the decoded response. Omitted or malformed usage metadata can be ignored while keeping the reply.

Transport failures, unsuccessful HTTP responses, or an invalid response envelope raise `LLMError`. For HTTP 429, the client can retry using short backoff delays within a five-second retry window measured from the first 429. Retry timeouts use the remaining window. The ordinary socket timeout and HTTP retry behavior are separate from the runtime's request counter.

[`AgentRuntime.run_turn(user_text)`](../harness/agent.py) appends a user message, checks compaction, and prepares the tool schemas. Each step consumes a request allowance, sends history, and validates the returned assistant message before dispatch. A tool-call batch needs a unique, nonempty ID per call and a function name. Individual tool results enter history in order so the next model request can use them.

```python
{
    "role": "tool",
    "tool_call_id": call_id,
    "content": result,
}
```

An assistant response with no tool calls yields a `TurnResult` with reply text, step count, and optional last reported usage. A malformed assistant response raises `LLMError`, and the loop raises `MaxStepsExceededError` when its step or request allowance is exhausted.

`ExecutionBudget` tracks client requests across a parent, its children, and summary calls. `consume()` raises when the allowance is exhausted. `try_consume(reserve=1)` lets automatic compaction leave a request slot for the active turn. The CLI resets the 40-request allowance for each new interactive input. Provider token usage is independent of this counter.

## 3. Validate and dispatch tools

[`ToolSpec`](../harness/tools.py) supplies a name, description, parameter schema, Python handler, and approval requirement. `to_openai_schema()` returns the function-tool schema. `ToolRegistry.schemas()` can exclude tools, and `dispatch(name, raw_arguments, allowed_tools, call_id)` resolves a specification, decodes arguments, checks required fields and supported field types, and invokes its handler after permission checks. Unknown tools, invalid arguments, denials, and caught handler exceptions return readable strings.

[`PermissionPolicy.check(tool_name, args, requires_approval)`](../harness/permissions.py) returns a `PermissionDecision`. Read-only and other ungated tools proceed directly. For writes and shell commands, the policy uses the explicit `--yes` flag or calls the approval callback. The default callback accepts `y` or `yes`, case-insensitively. Any other reply or EOF denies that call.

| Handler | Input and behavior | Result |
| --- | --- | --- |
| `read_file` | Path resolved inside the workspace. Reads a bounded UTF-8 prefix from a regular file. | Contents with a truncation notice when needed, or a path/read error |
| `write_file` | Path and content. Checks path confinement, creates missing parent directories, and writes UTF-8 text after approval. | Byte-count confirmation or a path/write error |
| `run_command` | Shell command. Uses `subprocess.Popen` in the workspace with stdin disconnected. Filters a fixed set of provider variables and collects both streams. | Exit code and output, or a start/timeout error. Text beyond the output limit is truncated. |
| `use_skill` | Skill name. Looks up the discovered skill and renders instructions. | Rendered text subject to the tool output limit, or an error naming available skills |
| `run_subagent` | Task text. Starts a sequential child runtime with its own history. | Final child reply subject to the tool output limit, or a delegation error |

## 4. Load skills, compact history, and delegate

[`discover_skills(workspace)`](../harness/skills.py) examines `skills/*/SKILL.md`, checks the resolved file location, and parses simple frontmatter into `Skill` values. Unreadable or out-of-workspace skill files are skipped. `format_skills_for_system_prompt()` includes names and descriptions. `render_skill(skill, arguments)` returns the folder and instructions, substituting `$ARGUMENTS` or appending a supplied argument line. The CLI supports slash invocation and the registry exposes `use_skill`.

[`compact_messages(messages, client, context_limit, ...)`](../harness/context.py) estimates tokens with `len(json.dumps(messages)) // 4` and selects older history when the threshold is exceeded or compaction is forced. It sends a tool-free summary request when the budget permits. An unavailable slot, unusable summary response, or `LLMError` leads to deterministic excerpts of older messages. The function returns the resulting message list and a flag indicating whether it compacted. It preserves the system prompt, the newest user message, and complete retained tool-call batches.

The [subagent runner](../harness/main.py) is constructed by `_make_subagent_runner`. Given task text, it creates a child `AgentRuntime` with a fresh conversation. The child shares the client, workspace registry, permission policy, event bus, and budget. Its allowlist excludes `run_subagent`, and a depth guard also blocks recursion. The parent receives the final reply as a tool result. A provider or budget error is returned as an error string.

## 5. Observe runtime activity

[`RuntimeEvent`](../harness/events.py) holds an event type, a session ID, a UTC timestamp, an optional duration, and a metadata dictionary. `EventBus.subscribe(observer)` adds a callback. `emit(event_type, duration_ms, **metadata)` delivers the event synchronously and isolates ordinary callback exceptions. Its return value is `None`.

Event producers include the CLI, the agent loop, the registry, and the subagent runner. Metadata includes counts, permission outcomes, tool names, and call IDs. Tool names and call IDs can come from the provider. Observers share the event metadata. The default CLI registers no observers and includes no exporter.

See [Evaluation](EVALUATION.md) for verified revision results and the remaining operating limits.
