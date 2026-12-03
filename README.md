# AFTERGLOW

AFTERGLOW is a local-first coding assistant for Python 3.12 or later. It sends prompts to an OpenAI-compatible Chat Completions endpoint and can inspect or update the current workspace through registered tools. The runtime uses only the Python standard library.

## Run from a checkout

Copy `.env.example` to `.env` at the repository root, then set the endpoint and model. Set an API key if the provider requires one.

| Variable | Purpose | Default |
| --- | --- | --- |
| `LLM_BASE_URL` | API base URL ending at the provider's version prefix, such as `https://provider.example/v1` | Required |
| `LLM_MODEL` | Provider model identifier. Choose a model that supports function tools. | Required |
| `LLM_API_KEY` | Bearer token | Empty |
| `LLM_COMMAND_TIMEOUT` | Shell command timeout in seconds | `30` |
| `LLM_CONTEXT_LIMIT` | Estimated token threshold for conversation compaction | `100000` |

Configuration precedence is exported environment variables, then the working directory's `.env`, then the checkout's `.env`.

```sh
python harness/main.py -p "Summarize this repository."
python harness/main.py
```

Use the absolute path to `harness/main.py` when launching from another directory. AFTERGLOW uses the current working directory as its workspace. Interactive commands include `/help`, `/clear`, `/tokens`, `/compact`, and `/exit`. Add a workspace skill at `skills/<folder>/SKILL.md`, then use `/<skill-name> [arguments]`.

To install the CLI, run `python -m pip install .` from the checkout. Then run `afterglow` from your workspace with provider settings in its `.env` or in the environment.

`write_file` and `run_command` require approval by default. `--yes` grants approval for both for the entire invocation. Shell commands run with your OS user's access. Prompts, project instructions, and relevant tool results may be sent to the configured provider.

## Verify

```sh
python scripts/fetch_evaluator.py
python tests/run.py all 5 -v
python -m unittest discover -s regression_tests -v
```

See [Architecture](docs/ARCHITECTURE.md), [Implementation](docs/IMPLEMENTATION.md), and [Evaluation](docs/EVALUATION.md).
