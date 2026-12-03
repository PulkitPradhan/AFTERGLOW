# Architecture

AFTERGLOW runs as a Python process in the user's workspace. The CLI uses the same entry point for interactive and one-shot prompts. A configured Chat Completions endpoint handles model inference, and the Python process owns history, tool dispatch, approval, and command execution.

## A. System components

Solid arrows show setup or control flow. Labeled two-way arrows show request and response data. Dashed arrows show event emission or observation.

```mermaid
flowchart TB
    User["User"] --> CLI["CLI · main.py"]
    CLI --> Config["Configuration loader"]
    CLI --> Agent["Parent AgentRuntime"]
    CLI --> Skills["Skill discovery and rendering"]
    CLI --> Registry["ToolRegistry"]
    CLI --> Budget["Shared ExecutionBudget"]
    Agent <-->|Messages and responses| Client["LLMClient"]
    Client <-->|HTTP and JSON| Model["External model endpoint"]
    Agent <-->|Tool calls and results| Registry
    Agent --> Context["Context compaction"]
    Context <-->|Summary request and response| Client
    Agent --> Budget
    Registry --> Policy["PermissionPolicy"]
    Policy <-->|Approval prompt and answer| User
    Registry --> Workspace["Workspace files and shell"]
    Registry --> Skills
    Registry --> Runner["Sequential subagent runner"]
    Runner --> Child["Child AgentRuntime"]
    Child --> Client
    Child --> Context
    Child --> Registry
    Child --> Budget
    CLI -.-> Bus["EventBus"]
    Agent -.-> Bus
    Child -.-> Bus
    Registry -.-> Bus
    Runner -.-> Bus
    Bus -.-> Observer["Optional in-process observers"]
```

| Component | Responsibility |
| --- | --- |
| [CLI and configuration](../harness/main.py) | Parse flags, resolve the current directory, load configuration, and assemble the runtime. Print replies to stdout and prompts, usage, and errors to stderr. |
| [Agent runtime](../harness/agent.py) | Build messages and tool schemas, validate each response, dispatch tools, and maintain history within step and request limits. |
| [HTTP client](../harness/llm.py) | Send Chat Completions requests, handle transport and HTTP errors, and decode the assistant message and usage. |
| [Tool registry](../harness/tools.py) and [permission policy](../harness/permissions.py) | Register tools, validate arguments, decide approval, and invoke file, shell, skill, or subagent handlers. |
| [Skills](../harness/skills.py) and [context](../harness/context.py) | Supply skill metadata and workspace instructions, render selected skills, and compact older messages. |
| [Event bus](../harness/events.py) | Deliver structured lifecycle events to optional synchronous observers. The standard CLI starts with no observers. |

## B. Agent execution sequence

```mermaid
sequenceDiagram
    actor User
    participant Agent as AgentRuntime
    participant Client as LLMClient
    participant Model as Model endpoint
    participant Registry as ToolRegistry
    participant Policy as PermissionPolicy

    User->>Agent: Submit task
    Agent->>Agent: Add user message and tool schemas
    loop Until reply, error, or a limit
        Agent->>Client: History and tool schemas
        Client->>Model: POST /chat/completions
        Model-->>Client: Text or tool calls
        Client-->>Agent: Decoded response
        Agent->>Agent: Validate response and tool-call batch
        alt Malformed response
            Agent-->>User: Report error
        else Final text
            Agent-->>User: Return reply
        else Valid tool calls
            Agent->>Agent: Append assistant tool-call message
            loop Each tool call in order
                Agent->>Registry: Name, arguments, and call ID
                Registry->>Registry: Resolve tool and validate inputs
                alt Valid permitted tool and arguments
                    Registry->>Policy: Check approval requirements
                    opt Sensitive call with interactive approval
                        Policy->>User: Ask for approval
                        User-->>Policy: Reply or end input
                    end
                    Policy-->>Registry: Approval decision
                    opt Approved
                        Registry->>Registry: Execute handler
                    end
                end
                Registry-->>Agent: Output, denial, or error
                Agent->>Agent: Append result with original call ID
            end
        end
    end
```

The parent loop allows 20 steps and the child loop 15. A CLI turn shares a 40-request budget across parent, children, and model summaries. A request counted here is a client call. Rate-limit retries inside the client have their own retry window.

## C. Permission decisions

```mermaid
flowchart TD
    Request["Tool request"] --> Valid{"Known, allowed, and valid arguments?"}
    Valid -->|No| Error["Prepare tool error"]
    Valid -->|Yes| Sensitive{"Approval required?"}
    Sensitive -->|No| Execute["Execute handler"]
    Sensitive -->|Yes| Auto{"Auto-approval enabled?"}
    Auto -->|Yes| Execute
    Auto -->|No| Ask["Prompt on stderr and read stdin"]
    Ask --> Approved{"y or yes?"}
    Approved -->|Yes| Execute
    Approved -->|No or EOF| Deny["Prepare denial"]
    Execute --> Result["Append result to history with call ID"]
    Error --> Result
    Deny --> Result
    Result --> Next["Send results with the next model request"]
```

Writes and commands use this gate. On POSIX, shell commands run in a new process session and the timeout handler targets the process group. Shell execution uses the caller's OS permissions. File path checks resolve paths before opening files, which leaves a race under concurrent filesystem changes. See [Evaluation limitations](EVALUATION.md#limits-of-the-evidence).

## D. Context and subagents

```mermaid
flowchart TB
    Parent["Parent conversation"] --> Dispatch["Dispatch run_subagent"]
    Dispatch --> Child["Fresh child history with task and system prompt"]
    Child --> Guard["Child tool allowlist and depth guard block recursion"]
    Guard --> Answer["Final child answer"]
    Answer --> ParentResult["Append answer to parent as tool result"]
    ParentResult --> Parent
    Shared["Shared client, workspace, registry and permission policy, and per-turn budget"]
    Shared --> Parent
    Shared --> Child
    Parent --> Check{"Estimate above threshold or forced?"}
    Child --> Check
    Check -->|No| Keep["Keep history"]
    Check -->|Yes| Select{"Older messages eligible?"}
    Select -->|No| Keep
    Select -->|Yes| CanSummarize{"Summary request available?"}
    CanSummarize -->|Yes| Summary["Request tool-free model summary"]
    CanSummarize -->|No| Fallback["Build deterministic excerpts"]
    Summary -->|Usable text| Rebuild["Retain system prompt, latest user message, and complete retained tool batches"]
    Summary -->|Error or empty reply| Fallback
    Fallback --> Rebuild
```

Subagent execution is sequential. A child sees its own task and history and uses the same model client, workspace, and approval policy. Both runtimes use the same compaction logic. Compaction can retain messages that exceed the heuristic threshold.

## E. Testing architecture

```mermaid
flowchart TB
    CI["GitHub Actions · Ubuntu / Python 3.12"] --> Fetch["Fetch pinned evaluator"]
    Fetch --> Runner["Official test runner"]
    CI --> Regressions["Project unittest suite"]
    CI --> Package["Wheel build and CLI check"]
    Runner --> Workspace["Temporary workspace and fixtures"]
    Runner --> Process["Actual AFTERGLOW subprocess"]
    Runner --> Mock["Local mock LLM server"]
    Workspace -->|Working directory| Process
    Process <-->|Recorded HTTP and scripted replies| Mock
    Process -->|Output and exit status| Assertions["Request, CLI, and filesystem assertions"]
    Mock -->|Captured requests| Assertions
    Workspace -->|Filesystem state| Assertions
    Assertions --> Results["Official PASS or FAIL"]
```

The official runner reads the launch command from [harness.json](../harness.json). See [Evaluation](EVALUATION.md) for the evaluator pin, phase coverage, verification commands, and revision-specific CI evidence.
