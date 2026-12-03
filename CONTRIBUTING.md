# Contributing to AFTERGLOW

## Set up

Use Git and Python 3.12 or later. From a local checkout, create and activate a virtual environment:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e .
```

The mock evaluation suite and regressions run without a real provider key. Use placeholder credentials in examples and keep local `.env` files out of commits.

## Verify

From the repository root:

```sh
python scripts/fetch_evaluator.py
python tests/run.py all 5 -v
python -m unittest discover -s regression_tests -v
```

Put project regression cases in `regression_tests/`. Keep the generated files in `tests/` identical to the pinned upstream evaluator. For CLI changes, verify the installed wheel from a directory outside the checkout. For documentation changes, check relative links, Mermaid rendering, and the commands you document.

## Submit a change

1. Branch from the latest `main` and keep the change scoped to one purpose.
2. Write focused conventional commits, such as `fix(runtime): preserve tool call order` or `docs(readme): clarify configuration`.
3. Open a pull request against `main` with a description of the change, commands run, actual results, and known limitations. Link any supporting CI run or issue.
4. Address review feedback and let checks pass on the final head. Follow the repository's merge authorization and review process.

The [evaluation guide](docs/EVALUATION.md) explains the CI gates. The [MIT license](LICENSE) applies to this project.
