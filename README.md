# FoldForge

FoldForge is a local-first structure-prediction workflow app. The long-term product is a GUI-centered application for preparing, validating, running, and interpreting folding jobs, but the backbone is being built through CLI-first slices so the core models, backend adapters, runners, parsers, and reports are fast to develop and easy to test.

The current slices turn a small, validated `FoldSpec` YAML file into deterministic AlphaFold 3 input JSON, a dry-run command preview, and a normalized summary of AF3 output directories.

The product center is the deterministic core:

- `FoldSpec` is the source of truth.
- Backend JSON is generated output.
- The CLI is the development and testing interface for the core.
- The GUI will become the primary user-facing application once the core workflows are stable.
- LLM patching remains an optional assistant layer, not the source of truth.

## Roadmap Strategy

FoldForge is being built from the inside out:

1. **Deterministic core:** `FoldSpec`, validation, backend exports, runners, parsers, and reports.
2. **CLI backbone:** commands that expose every workflow in a scriptable, testable form.
3. **Visualization/report layer:** static reports and confidence plots generated from parsed results.
4. **GUI application:** a thin visual workflow over the same core modules, with no backend logic hidden in UI code.
5. **Optional assistant layer:** natural-language patch generation that proposes inspectable changes to `FoldSpec`.

The CLI is not the final user experience. It is the scaffold that lets us move quickly without sacrificing correctness before the GUI arrives.

## Current Scope

Implemented in this scaffold:

- Python 3.12 package named `foldfoundry`
- CLI command named `foldfoundry`
- YAML validation for inline `FoldSpec` files
- AlphaFold 3 export-only JSON
- AlphaFold 3 local dry-run command preparation
- AlphaFold 3 result parsing and `summarize`
- AlphaFold Server upload JSON and user-operated Carbonyl browser session preparation
- Protein, DNA, RNA, ligand SMILES, and ligand CCD inputs
- Golden fixture tests for deterministic export

Explicitly out of scope for this slice:

- job execution, Docker invocation, subprocesses, or network calls
- GUI code, except for roadmap/design planning
- LLM patch generation
- report rendering
- FASTA, SDF, MSA, template, modification, userCCD, and path-based inputs
- AF3 multi-copy entity IDs
- compatibility with AF3 JSON versions older than version 4

## FoldSpec YAML

Minimal example:

```yaml
name: simple_protein
backend: alphafold3
seeds: [1]
entities:
  - id: A
    type: protein
    sequence: "MKT"
run:
  mode: export_only
```

This tiny `MKT` job is the golden fixture for deterministic local tests. For live
AlphaFold Server upload checks, use `examples/server_toy_protein.yaml`; the
server rejects very short toy sequences before it will enable draft submission.

Protein, DNA, and RNA entities use inline `sequence`. Ligands use exactly one of `smiles` or `ccd_code`.

```yaml
name: protein_ligand
backend: alphafold3
seeds: [1, 2]
entities:
  - id: A
    type: protein
    sequence: "MKT"
  - id: L
    type: ligand
    ccd_code: ATP
run:
  mode: export_only
```

Dry-run local AF3 command preview:

```yaml
name: dry_run_protein
backend: alphafold3
seeds: [1]
entities:
  - id: A
    type: protein
    sequence: "MKT"
run:
  mode: dry_run
  model_dir: /models/af3
  database_dir: /databases/af3
  container_image: alphafold3:test
```

Validation rules:

- `backend` must be `alphafold3`
- `run.mode` must be `export_only` or `dry_run`
- `dry_run` mode requires `model_dir` and `database_dir`
- `seeds` must be a non-empty list of unique strict integers greater than or equal to 1
- `entities` must be non-empty
- entity IDs must be unique strings
- unknown fields are rejected

## CLI

Validate a job:

```bash
foldfoundry validate examples/simple_protein.yaml
```

Export AlphaFold 3 JSON:

```bash
foldfoundry export examples/simple_protein.yaml --backend alphafold3 --out runs/simple_protein/input.json
```

Prepare an AlphaFold 3 dry-run directory and print the Docker command:

```bash
foldfoundry run examples/af3_dry_run.yaml --backend alphafold3-local --dry-run --out-dir runs/dry_run_protein
```

Summarize an AlphaFold 3 output directory:

```bash
foldfoundry summarize tests/fixtures/af3_outputs/hello_fold
```

The summary is deterministic tab-separated text with one row per ranked prediction. It includes job name, backend, rank, seed, sample, ranking score, mean atom pLDDT when `atom_plddts` is available, pTM, ipTM, clash status, and relevant result paths.

Prepare an AlphaFold Server upload JSON file for manual web submission:

```bash
foldfoundry server examples/server_toy_protein.yaml --out runs/toy_protein/alphafold_server.json --open
```

This writes `dialect: "alphafoldserver"` JSON for AlphaFold Server's Upload JSON flow and optionally opens [AlphaFold Server](https://alphafoldserver.com/) in your system browser. The richer CLI browser workflow is `foldfoundry browser`, which keeps FoldForge aware of the validated `FoldSpec`, generated upload JSON, timestamps, and debug artifacts. FoldForge does not log in, click through the site, scrape results, or submit jobs automatically. AlphaFold Server upload JSON supports the server's allowed CCD ligands; arbitrary SMILES ligands are rejected for this workflow.

Prepare a CLI-launched Carbonyl mini-browser session:

```bash
foldfoundry browser examples/server_toy_protein.yaml --out-dir runs/toy_protein/browser
```

If `foldfoundry` is not on your shell `PATH`, run it through the local project environment:

```bash
python3 -m uv run --no-editable --reinstall-package foldfoundry foldfoundry browser examples/server_toy_protein.yaml --out-dir runs/toy_protein/browser
```

This writes the same AlphaFold Server upload JSON plus a local debug bundle under the session directory, then launches [Carbonyl](https://github.com/fathyb/carbonyl) at AlphaFold Server. The browser remains completely user-operated. Use `--dry-run` to prepare the files and print the Carbonyl command without launching a browser:

```bash
foldfoundry browser examples/server_toy_protein.yaml --out-dir runs/toy_protein/browser --dry-run
```

Carbonyl may render AlphaFold Server's upload button without exposing a usable
native file picker in the terminal. The browser command prints both the relative
and absolute upload JSON paths; use the absolute path if the browser asks for a
file path or if a user-directed path-injection workflow is needed.

Carbonyl is not bundled yet; install it separately or pass `--carbonyl /path/to/carbonyl`. Carbonyl is BSD-3-Clause licensed, so it is a reasonable candidate for future FoldForge release packaging with the required license notices.

Google Sign-In may reject plain Carbonyl with a "browser or app may not be secure" warning. That is an OAuth policy limitation for nonstandard, embedded, headless, automation-capable, or text-based browsers, not a TLS problem. If you have `carbonyl-stealth`, pass it explicitly:

```bash
python3 -m uv run --no-editable --reinstall-package foldfoundry foldfoundry browser examples/server_toy_protein.yaml --out-dir runs/toy_protein/browser --carbonyl carbonyl-stealth --force
```

For a live server smoke test, stop after AlphaFold Server shows a green check for
`toy_protein` and enables `Submit job as draft`. That verifies the generated JSON
is accepted without consuming quota or submitting a job.

For `foldfoundry export`, the CLI `--backend` value must match the YAML `backend`. It validates intent but never overrides `FoldSpec`.

For `foldfoundry run`, the YAML `backend` remains `alphafold3`; `--backend alphafold3-local` selects the local runner preview. The command requires `--dry-run` and never executes Docker or AlphaFold.

For `foldfoundry summarize`, the input is an existing local AF3 output directory. It only reads files and never runs AlphaFold.

For `foldfoundry server`, the input is a validated local `FoldSpec`; the command writes a JSON draft for manual upload and never transmits biological data itself.

For `foldfoundry browser`, the input is a validated local `FoldSpec`; the command writes a browser session directory and launches Carbonyl only after an explicit user command. FoldForge still does not upload or submit anything automatically.

## AlphaFold Server Mini-Browser Direction

The CLI now supports a Carbonyl-powered mini-browser session, and the GUI should eventually include the same idea as an embedded Chromium-based mini-browser for AlphaFold Server work. The browser is user-operated: users sign in, upload JSON, review drafts, and submit jobs themselves. FoldForge's role is to keep the submission context inspectable and debuggable:

- generate the official AlphaFold Server upload JSON from validated `FoldSpec`
- show the current local spec and generated JSON next to the browser
- expose the absolute upload JSON path because terminal browsers may not support a usable file picker
- capture browser console and network errors for local debugging when the selected browser backend exposes them
- capture optional screenshots and downloaded result zips when the user asks
- associate downloads with the originating `FoldSpec`

The mini-browser must not automate login, click submission controls, bypass quotas, scrape hidden APIs, poll jobs, or upload biological data without a direct user action.

Output behavior:

- missing parent directories are created
- `--out` must be a file path, not a directory
- existing files fail unless `--force` is passed
- `foldfoundry run` writes `input.json` into the run directory and creates an `output/` directory for later AF3 results

## AlphaFold 3 Export

FoldForge emits one AF3 job per JSON file as a top-level object:

```json
{
  "name": "simple_protein",
  "modelSeeds": [1],
  "sequences": [
    {
      "protein": {
        "id": "A",
        "sequence": "MKT"
      }
    }
  ],
  "dialect": "alphafold3",
  "version": 4
}
```

Entity mappings:

- `type: protein` -> `{"protein": {"id": "...", "sequence": "..."}}`
- `type: dna` -> `{"dna": {"id": "...", "sequence": "..."}}`
- `type: rna` -> `{"rna": {"id": "...", "sequence": "..."}}`
- ligand `smiles` -> `{"ligand": {"id": "...", "smiles": "..."}}`
- ligand `ccd_code` -> `{"ligand": {"id": "...", "ccdCodes": ["..."]}}`

## AlphaFold 3 Summaries

The AF3 parser expects the output layout documented by Google DeepMind:

- `<job_name>_ranking_scores.csv`
- top-ranked root files: `<job_name>_model.cif`, `<job_name>_summary_confidences.json`, and optionally `<job_name>_confidences.json`
- per-sample directories named `seed-<seed>_sample-<sample>/`

The parser reads summary confidence metrics such as `ranking_score`, `ptm`, `iptm`, `fraction_disordered`, and `has_clash`. It computes mean atom pLDDT only when `atom_plddts` is present in a confidence JSON.

## Development

Install dependencies with `uv` when available:

```bash
uv sync --dev
```

When running the CLI from a source checkout on this setup, use uv's non-editable install mode and force the local package to rebuild:

```bash
uv run --no-editable --reinstall-package foldfoundry foldfoundry --help
```

Required checks:

```bash
uv run pytest
uv run pytest --cov=foldfoundry --cov-report=term-missing --cov-fail-under=85
uv run ruff check .
uv run ruff format --check .
uv run mypy src
```

GitHub Actions runs the same checks on Linux and macOS for Python 3.12, including the coverage gate and CLI smoke tests.

No unit test should require network access, Docker, GPUs, model weights, databases, or live AlphaFold installation.
