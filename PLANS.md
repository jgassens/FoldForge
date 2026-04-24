# FoldForge Implementation Plan

## Product Direction

FoldForge is ultimately a GUI-centered local workflow application for structure-prediction jobs. The CLI is the backbone used to build, test, and harden the deterministic core before GUI workflows sit on top of it.

Roadmap shape:

1. Build and test the deterministic core through CLI slices.
2. Add static reports and confidence visualizations from parsed outputs.
3. Add a thin GUI that calls the same core workflows rather than owning backend logic.
4. Add extra backends, LLM patching, and HPC helpers once the core loop is stable.

## Slice 1 Objective

Create the first CLI-first FoldForge scaffold: validated `FoldSpec` YAML input and deterministic AlphaFold 3 export-only JSON.

## Slice 1 Affected Files

- Project configuration: `pyproject.toml`, `.gitignore`
- Package: `src/foldfoundry/`
- Examples and fixtures: `examples/`, `tests/fixtures/`, `tests/snapshots/`
- Documentation: `README.md`, `AGENTS.md`

## Slice 1 Implementation Steps

1. Scaffold the Python 3.12 package with a `foldfoundry` console command.
2. Implement Pydantic models for `FoldSpec`, `RunConfig`, and slice-1 entity variants.
3. Add YAML loading and single-line validation error formatting.
4. Implement pure AlphaFold 3 JSON export with `dialect: "alphafold3"` and `version: 4`.
5. Add Typer CLI commands for validation and export.
6. Add examples, fixtures, snapshot tests, CLI tests, and model/export unit tests.
7. Update docs to use FoldForge naming and describe the slice-1 limits.

## Slice 2 Objective

Add an AlphaFold 3 local dry-run runner that prepares a reproducible run directory and prints the Docker command a user would execute later.

## Slice 2 Affected Files

- Package: `src/foldfoundry/models.py`, `src/foldfoundry/cli.py`, `src/foldfoundry/runners/`
- Examples and tests: `examples/`, `tests/`
- Documentation: `README.md`, `AGENTS.md`

## Slice 2 Implementation Steps

1. Extend `RunConfig` with `mode: "dry_run"`, `model_dir`, `database_dir`, optional `output_dir`, and optional `container_image`.
2. Add a pure AlphaFold 3 local dry-run runner that writes `input.json` and renders a Docker command string.
3. Add `foldfoundry run JOB.yaml --backend alphafold3-local --dry-run [--out-dir PATH] [--force]`.
4. Require `--dry-run`; do not add execution, subprocess, Docker calls, GPU checks, or environment inspection.
5. Treat CLI `--out-dir` as an artifact destination only when `run.output_dir` is absent; fail if both are present and disagree.
6. Add tests for deterministic command rendering, run directory preparation, missing dry-run paths, backend mismatch, and no-execution behavior.
7. Update docs with the dry-run workflow and the boundary between command preview and actual AF3 execution.

## Risks

- AlphaFold 3 input compatibility is pinned to JSON version 4; older AF3 installs are intentionally out of scope for this slice.
- The dry-run command follows the official Docker shape but is not executed or validated against a local AF3 install.
- This project must not automate AlphaFold Server or silently send biological data to remote services.

## Slice 3 Objective

Add fixture-driven AlphaFold 3 result parsing and a `foldfoundry summarize RUN_DIR` command.

## Slice 3 Affected Files

- Package: `src/foldfoundry/results/`, `src/foldfoundry/cli.py`, `src/foldfoundry/errors.py`
- Fixtures and tests: `tests/fixtures/af3_outputs/`, `tests/test_af3_results.py`, CLI tests
- Documentation: `README.md`, `AGENTS.md`

## Slice 3 Implementation Steps

1. Add normalized result models for prediction summaries.
2. Parse AF3 output directories containing `*_ranking_scores.csv`, `*_summary_confidences.json`, `*_confidences.json`, and `*_model.cif`.
3. Support per-sample directories named `seed-<seed>_sample-<sample>` and top-ranked root files.
4. Compute mean atom pLDDT from `atom_plddts` only when present in a confidence JSON; do not require or parse large optional arrays beyond that field.
5. Add `foldfoundry summarize RUN_DIR` with deterministic text output and no network, subprocess, Docker, or AF3 execution.
6. Add fake AF3 fixture directories and tests for successful parsing, missing required files, ranking order, top-ranked paths, and CLI output.

## Slice 4 Objective

Harden the current implementation with CI, coverage, parser edge-case tests, and architectural boundary tests before adding visualization.

## Slice 4 Implementation Steps

1. Add GitHub Actions for Linux and macOS on Python 3.12.
2. Run tests with coverage in CI and require at least 85% total coverage.
3. Keep focused local test runs fast by making coverage an explicit full-suite command rather than global pytest configuration.
4. Add parser tests for malformed ranking CSVs, duplicate ranking files, missing sample directories, invalid JSON, invalid confidence types, and missing optional confidence JSON.
5. Add a source-level boundary test that fails if product code imports subprocess, Docker SDKs, network clients, or remote LLM clients before those integration layers exist.

## Pragmatic Web Submission Helper

Add a manual AlphaFold Server workflow for near-term work:

1. Generate official `alphafoldserver` JSON upload payloads from validated `FoldSpec` inputs.
2. Support protein, DNA, RNA, and allowed CCD-code ligands; reject arbitrary SMILES ligands for this workflow.
3. Add `foldfoundry server JOB.yaml --out alphafold_server.json [--open]`.
4. Make `--open` launch the AlphaFold Server URL only as a temporary CLI fallback; do not automate login, clicking, upload, submission, scraping, polling, or quota bypassing.

## Carbonyl Mini-Browser Direction

Carbonyl is the first selected mini-browser backend because it is Chromium-based, terminal-native, macOS-compatible, and BSD-3-Clause licensed. The GUI should later include an embedded Chromium-based mini-browser for AlphaFold Server sessions once the GUI shell exists. The same user-operated browser session is launchable from the CLI for current work and debugging.

Design requirements:

1. User-driven only: the user signs in, uploads JSON, reviews drafts, and submits jobs manually.
2. FoldForge may generate JSON drafts and display them beside the browser.
3. FoldForge may collect local debugging context: `FoldSpec`, generated upload JSON, browser console messages, network errors, timestamps, screenshots, and user-selected downloads.
4. The mini-browser must not automate login, submission, scraping, polling, quota bypassing, or hidden API calls.
5. A browser session/debug bundle should be attachable to later bug reports and result parsing work.

CLI slice:

1. Add `foldfoundry browser JOB.yaml --out-dir runs/<job>/alphafold_server_browser [--force] [--dry-run]`.
2. Generate `alphafold_server.json`, a downloads directory, and debug JSONL/session metadata.
3. Launch Chromium through an optional browser dependency only when the user runs the command.
4. Keep tests browser-free by injecting a fake launcher and never requiring live network access.

## Verification

- `uv run pytest`
- `uv run pytest --cov=foldfoundry --cov-report=term-missing --cov-fail-under=85`
- `uv run ruff check .`
- `uv run ruff format --check .`
- `uv run mypy src`

If `uv` is unavailable, report the blocked checks rather than installing tools.
