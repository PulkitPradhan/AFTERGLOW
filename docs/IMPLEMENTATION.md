# Implementation

## Tool dispatch

`ToolRegistry` exposes OpenAI-style function schemas and checks arguments and permissions before invoking handlers. Invalid arguments, unknown tools, and denied approvals return readable tool results.

- `read_file` reads a bounded UTF-8 prefix of a regular workspace file and notes truncation.
- `write_file` creates missing parent directories and writes UTF-8 text. Existing regular files can be overwritten.
- `run_command` runs the given command in the working directory with stdin disconnected. It reports exit code, stdout and stderr. Command timeouts kill the POSIX process group and the returned text is truncated. The subprocess environment omits the configured list of common LLM API key variables.
- `use_skill` renders a discovered skill's instructions. Skill metadata is included in the system prompt and the body enters the conversation when invoked.
- `run_subagent` starts an isolated conversation with the supplied task. The child cannot invoke `run_subagent`. Child file and shell operations use the same approval policy as the parent.

For skill files, the runtime recognizes simple `name` and `description` fields between Markdown frontmatter delimiters. Invoking a skill with arguments substitutes `$ARGUMENTS` in its body, or appends an argument line when the placeholder is absent. See [the example skill](../examples/skills/summarize-diff/SKILL.md).

## Context and observability

Compaction estimates tokens from serialized message length. It retains the system prompt, the newest user message, and complete retained tool-call batches. It requests a summary without tools when the request budget permits and falls back to bounded text excerpts on summary failure. `/tokens` shows the estimate and `/compact` requests compaction explicitly.

Events provide lifecycle names, timing and operational metadata such as counts, tool names, call IDs and permission outcomes. Event emission omits prompts, full tool inputs and outputs, and credentials. Tool names and call IDs can originate at the provider. Observers run synchronously and ordinary observer exceptions are isolated from runtime execution.
