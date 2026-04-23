# AGENTS.md

This repository builds a CLI-first application for preparing, validating, running, and interpreting structure-prediction jobs. The project name is **FoldFoundry** and the Python package/CLI command is `foldfoundry`.

## Product definition

Build a local-first workflow tool for protein / nucleic-acid / ligand structure prediction.

The core product is not "an AlphaFold GUI." The core product is:

1. a neutral job specification (`FoldSpec`),
2. validators that turn user input into a valid, reproducible job,
3. backend adapters that export native inputs for supported predictors,
4. runners that can print or execute commands locally or on HPC,
5. parsers that summarize outputs into a consistent report,
6. thin front ends: CLI first, GUI later, LLM chat as a patch generator.

## Hard boundaries

Follow these rules unless the task explicitly overrides them.

- `FoldSpec` is the source of truth. Backend JSON, FASTA, CSV, or command lines are generated artifacts.
- GUI code must never contain backend business logic.
- LLM code must never be the source of truth. It may propose a structured patch; deterministic validation decides whether the patch is valid.
- No job execution without a successful validation step.
- Always add `--dry-run` before `--execute` for new runner backends.
- Dry-run runner code may render commands and prepare local artifacts, but must not call Docker, subprocesses, GPUs, or remote services.
- Do not automate, scrape, or imitate AlphaFold Server.
- Do not bundle AlphaFold, AlphaFold 3, ColabFold, Boltz, or Chai model weights or databases in this repository.
- Do not require network access in unit tests.
- Do not silently send biological sequences or structures to a remote API. Remote LLM use must be explicit and provider-selected.
- Keep the first implementation boring and inspectable. Avoid clever abstractions unless they remove real duplication.

## Current scope and priorities

Implement in this order:

1. project scaffold and local developer workflow,
2. `FoldSpec` models and YAML validation,
3. AlphaFold 3 export-only backend,
4. AlphaFold 3 dry-run runner,
5. AlphaFold 3 result parsing and summary report,
6. ColabFold / LocalColabFold backend,
7. LLM patch layer,
8. minimal GUI,
9. HPC / SLURM helpers.

Do not jump ahead to the GUI unless the task explicitly requests it.

## Architecture rules

Use the following layering:

- `src/foldfoundry/models.py`: canonical typed models (`FoldSpec`, entities, run config, patch models)
- `src/foldfoundry/io/`: YAML / FASTA / SDF / mmCIF helpers
- `src/foldfoundry/backends/`: export logic for AF3, ColabFold, Boltz, Chai
- `src/foldfoundry/runners/`: command generation and execution wrappers for local, Docker, SLURM
- `src/foldfoundry/results/`: parse backend outputs into normalized summaries
- `src/foldfoundry/reports/`: render HTML / Markdown summaries
- `src/foldfoundry/llm/`: provider abstraction and structured patch generation
- `src/foldfoundry/ui/`: GUI only; no backend logic and no subprocess logic here
- `src/foldfoundry/cli.py`: user-facing commands that call the core modules

Dependency direction must remain inward. UI and CLI may depend on core modules; core modules must not depend on UI.

## CLI requirements

The CLI is the primary interface until the GUI ships.

Target commands:

- `foldfoundry init`
- `foldfoundry validate JOB.yaml`
- `foldfoundry export JOB.yaml --backend alphafold3 --out input.json`
- `foldfoundry run JOB.yaml --backend alphafold3-local --dry-run`
- `foldfoundry summarize RUN_DIR`
- `foldfoundry report RUN_DIR --out report.html`
- `foldfoundry ask "..."`

Every new CLI command must have:

- useful `--help` text,
- at least one integration-style CLI test,
- deterministic output on fixture inputs.

## LLM rules

The English interface is a compiler from natural language to a structured patch.

Allowed outputs from the LLM layer:

- `patch_spec`
- `ask_clarification`
- `explain_validation_error`

Not allowed:

- direct backend execution,
- writing arbitrary files outside the current project workflow,
- mutating runner state without going through validated core models.

The LLM must operate on structured outputs and return a schema-validated object.

Use this progression:

1. cloud provider first: OpenAI `gpt-5.4-nano`,
2. local provider next: Ollama with `gpt-oss:20b`,
3. stronger remote model only if test evidence shows it is necessary.

The user must be able to inspect a diff before applying any LLM-proposed patch.

## Coding standards

- Use Python 3.12+.
- Prefer `uv` for environment and dependency management.
- Use `Typer` for CLI, `Pydantic` for schemas, `Rich` for terminal output.
- Use `pytest` for tests, `ruff` for lint/format, and `mypy` for type checking.
- Prefer small, typed modules with explicit return values and explicit exceptions.
- Public functions need concise docstrings.
- Keep filesystem layout stable and predictable.
- Preserve reproducibility: avoid hidden state, implicit globals, and environment-dependent behavior unless clearly documented.

## Testing rules

Required before closing a task:

- `uv run pytest`
- `uv run ruff check .`
- `uv run ruff format --check .`
- `uv run mypy src`

If a task cannot reasonably satisfy all four, explain exactly why in the final summary.

Additional test rules:

- Snapshot-test generated AlphaFold 3 JSON.
- Use fixture directories for fake backend outputs.
- Mock subprocesses in unit tests.
- Avoid large binary fixtures unless they are essential.
- No live API calls in test suites.

## Files and artifacts

Use this default repository layout:

```text
.
├─ AGENTS.md
├─ README.md
├─ PLANS.md
├─ pyproject.toml
├─ examples/
├─ src/
│  └─ foldfoundry/
├─ tests/
│  ├─ fixtures/
│  └─ snapshots/
└─ .codex/
   └─ config.toml
```

Generated run artifacts should live under `runs/<job_name>/` unless the user specifies another output directory.

## Safety and privacy

- Do not commit secrets.
- Read API keys and tokens from environment variables or local config files ignored by Git.
- Treat uploaded sequences, ligands, and structures as sensitive user data.
- Keep remote telemetry and analytics off unless explicitly requested.
- Prefer local parsing over third-party upload services.

## Planning expectations

For small tasks, make the change directly.

For larger tasks that touch architecture, multiple backends, or more than three source files, create or update `PLANS.md` first with:

- objective,
- affected files,
- implementation steps,
- risks,
- verification steps.

Then implement against that plan.

## What "done" means

A task is done only when all of the following are true:

- code is implemented,
- tests or verification steps are added,
- user-facing docs are updated if behavior changed,
- the change respects the product boundaries in this file,
- the final message clearly states what changed and how it was verified.

## Preferred development style

- Make the smallest high-confidence change that moves the stage forward.
- Ship a narrow vertical slice before broadening the scope.
- Choose explicitness over framework sprawl.
- Leave clear seams for future backends and the later GUI.
