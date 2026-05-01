# AGENTS.md

This repository builds **FoldForge**, a local-first structure-prediction workflow application. The long-term product is GUI-centered, while the backend and workflow backbone are built through CLI-first slices for speed, testability, and architectural clarity. The Python package/CLI command is `foldfoundry`.

## Product definition

Build a local-first GUI application for protein / nucleic-acid / ligand structure prediction, backed by a deterministic core that is exposed and tested through the CLI first.

The final product should feel like a focused desktop/workbench-style application, not merely "an AlphaFold GUI." The foundation is:

1. a neutral job specification (`FoldSpec`),
2. validators that turn user input into a valid, reproducible job,
3. backend adapters that export native inputs for supported predictors,
4. runners that can print or execute commands locally or on HPC,
5. parsers that summarize outputs into a consistent report,
6. thin front ends: CLI first for development/testing, GUI as the main application, LLM chat as a patch generator.

## Hard boundaries

Follow these rules unless the task explicitly overrides them.

- `FoldSpec` is the source of truth. Backend JSON, FASTA, CSV, or command lines are generated artifacts.
- GUI code must never contain backend business logic.
- The GUI is a thin Swift layer for humans. Keep it straightforward to port to
  Windows by isolating platform UI from the cross-platform engine boundary; a
  future Windows GUI should be able to call the same workflows without
  reimplementing validation, export, runners, parsers, or submission handoff.
- LLM code must never be the source of truth. It may propose a structured patch; deterministic validation decides whether the patch is valid.
- No job execution without a successful validation step.
- Always add `--dry-run` before `--execute` for new runner backends.
- Dry-run runner code may render commands and prepare local artifacts, but must not call Docker, subprocesses, GPUs, or remote services.
- A manual AlphaFold Server helper may generate official Upload JSON files and open the server URL only after an explicit user command; it must not log in, click, submit, scrape, poll, or bypass quotas.
- User-facing AlphaFold Server submit paths are manual upload handoffs: generate the official Upload JSON, print the absolute path and instructions, and let the user upload/review/submit in their own browser. Carbonyl and Chrome automation may remain as explicit legacy/debug plumbing, but guided workflows and default submit paths must not launch or automate browsers.
- Do not require network access in unit tests.
- Do not silently send biological sequences or structures to a remote API. Remote LLM use must be explicit and provider-selected.
- Existing AlphaFold Server browser automation, login/session handling, DOM interaction, and submit logic are legacy/debug executor code. Do not put it back on the default or guided path without an explicit request and a reliable live validation story.
- `.env` is local-only secret config and must not be committed. Provider adapters may read `DeepSeek_API` / `DEEPSEEK_API_KEY` and `OpenAI_API` / `OPENAI_API_KEY`, but must never print, log, snapshot, or commit secret values.
- Keep the first implementation boring and inspectable. Avoid clever abstractions unless they remove real duplication.
- Do not solve natural-language intent or candidate-quality problems by adding open-ended biological keyword lists or semantic boundary special cases to resolvers, rankers, validators, prompts, or exporters. Lists such as "nanobody words", "enzyme words", "bad candidate words", or target-specific exceptions are unbounded and forbidden architecture. Prefer structured source metadata, accession/cross-reference evidence, curated registries or ontologies with stable identifiers, explicit user review/confirmation, or an explicit provider-selected LLM review that returns schema-validated recommendations without mutating `FoldSpec` directly.

## Current scope and priorities

Implement in this order. The CLI remains the backbone until the GUI has stable core workflows to call:

1. project scaffold and local developer workflow,
2. `FoldSpec` models and YAML validation,
3. AlphaFold 3 export-only backend,
4. AlphaFold 3 dry-run runner,
5. AlphaFold 3 result parsing and summary report,
6. static HTML reports and confidence visualizations,
7. terminal-first structure builder over existing submission workflows,
8. minimal GUI over existing core workflows,
9. ColabFold / LocalColabFold backend,
10. LLM patch layer,
11. HPC / SLURM helpers.

Do not put backend business logic in the GUI. GUI work should only begin once the workflow it presents already exists in core modules and CLI tests, unless the task explicitly asks for exploratory GUI planning.

## Structure builder direction

The current product direction is terminal-first, not GUI-first. FoldFoundry should help non-expert users describe a desired structure, provide or resolve sequences, assemble a validated segment/reference `FoldSpec`, export backend JSON, and then hand off to the existing AlphaFold Server submission pipeline.

Builder rules:

- Keep existing YAML FoldSpecs and direct `chains[].sequence` specs valid.
- Normalize direct sequences into sequence registry entries and sequence-reference segments internally.
- Use a strict sequence registry with `id`, `sequence`, `source`, `verified`, and `provenance`.
- Duplicate sequence IDs and chain IDs are errors; duplicate sequence strings are allowed when intentional.
- Sequence lookup is federated across local/private registry, UniProtKB, NCBI Protein, and RCSB/PDB. A sequence becomes `resolved` only after deterministic retrieval, user selection, and validation.
- Public lookup must be explicit in provenance. Keep local/private registry data at `~/.foldfoundry/sequences.jsonl` by default, and never commit project-local `.foldfoundry/sequences.jsonl`.
- NCBI Protein lookups must include `NCBI_EMAIL`, configurable `NCBI_TOOL`, optional `NCBI_API_KEY`, rate limiting, and retry/backoff.
- Auto-found sequences are candidates, not truth. Store them as `source="auto"` and `verified=false`, show them in previews, and require explicit confirmation or `--allow-auto-sequence` before export.
- Resolver ranking must stay evidence-driven and inspectable. It may rank by source priority, exact accession/alias matches, user-owned registry matches, cross-references, reviewed/reference status, organism when explicitly requested, and other bounded structured metadata. It must not grow ad hoc domain word lists to infer arbitrary biological intent.
- LLMs propose assembly plans; deterministic code resolves, validates, assembles, previews, and exports.
- Benchmark DeepSeek and GPT-Nano through shared adapters, mocks in tests, and local JSONL logs under `.foldfoundry/benchmarks/`.
- Add InquirerPy only as a thin terminal UI layer. Do not put builder business logic in prompt handlers and do not build a full Textual app yet.

## Architecture rules

Use the following layering:

- `src/foldfoundry/models.py`: canonical typed models (`FoldSpec`, entities, run config, patch models)
- `src/foldfoundry/io/`: YAML / FASTA / SDF / mmCIF helpers
- `src/foldfoundry/backends/`: export logic for AF3, ColabFold, Boltz, Chai
- `src/foldfoundry/runners/`: command generation and execution wrappers for local, Docker, SLURM
- `src/foldfoundry/results/`: parse backend outputs into normalized summaries
- `src/foldfoundry/reports/`: render HTML / Markdown summaries
- `src/foldfoundry/llm/`: provider abstraction and structured patch generation
- `gui/macos/`: thin Swift/SwiftUI human GUI over CLI/core-equivalent workflows
- `src/foldfoundry/ui/`: shared GUI-facing contracts only; no backend logic
- `src/foldfoundry/cli.py`: user-facing commands that call the core modules

Dependency direction must remain inward. UI and CLI may depend on core modules; core modules must not depend on UI.

## CLI and GUI requirements

The CLI is the primary automation and agent/bot interface. The GUI is the
primary human interface. Every meaningful GUI workflow must be backed by a
CLI-accessible core workflow so it can be tested without UI automation; no
exceptions.

Target commands:

- `foldfoundry init`
- `foldfoundry validate JOB.yaml`
- `foldfoundry export JOB.yaml --backend alphafold3 --out input.json`
- `foldfoundry run JOB.yaml --backend alphafold3-local --dry-run`
- `foldfoundry summarize RUN_DIR`
- `foldfoundry server JOB.yaml --out alphafold_server.json`
- `foldfoundry browser JOB.yaml --out-dir runs/<job>/browser`
- `foldfoundry build "..." --fasta NAME=seq.fasta --out job.foldspec.json`
- `foldfoundry preview job.foldspec.json`
- `foldfoundry benchmark request.txt --fasta seq.fasta --json`
- `foldfoundry interactive`
- `foldfoundry report RUN_DIR --out report.html`
- `foldfoundry ask "..."`

Every new CLI command must have:

- useful `--help` text,
- at least one integration-style CLI test,
- deterministic output on fixture inputs.

The GUI must remain thin:

- GUI code calls core modules rather than reimplementing validation, export, runner, parser, or report logic.
- GUI state should serialize to or derive from `FoldSpec` and parsed result models.
- GUI actions that prepare or run jobs must go through the same validation and dry-run/execute boundaries as the CLI.
- SwiftUI views must not run backend logic directly. Put platform details
  behind a tiny service boundary, and keep each visible action paired with its
  equivalent `foldfoundry ...` command.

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
