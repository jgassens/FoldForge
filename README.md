# FoldFoundry

FoldFoundry is a CLI-first workflow tool for preparing, validating, and exporting structure-prediction jobs. The current slices turn a small, validated `FoldSpec` YAML file into deterministic AlphaFold 3 input JSON and a dry-run command preview.

The product center is the deterministic core:

- `FoldSpec` is the source of truth.
- Backend JSON is generated output.
- The CLI is the first interface.
- GUI, LLM patching, runners, and result parsing come later.

## Current Scope

Implemented in this scaffold:

- Python 3.12 package named `foldfoundry`
- CLI command named `foldfoundry`
- YAML validation for inline `FoldSpec` files
- AlphaFold 3 export-only JSON
- AlphaFold 3 local dry-run command preparation
- Protein, DNA, RNA, ligand SMILES, and ligand CCD inputs
- Golden fixture tests for deterministic export

Explicitly out of scope for this slice:

- job execution, Docker invocation, subprocesses, or network calls
- GUI code
- LLM patch generation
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

For `foldfoundry export`, the CLI `--backend` value must match the YAML `backend`. It validates intent but never overrides `FoldSpec`.

For `foldfoundry run`, the YAML `backend` remains `alphafold3`; `--backend alphafold3-local` selects the local runner preview. The command requires `--dry-run` and never executes Docker or AlphaFold.

Output behavior:

- missing parent directories are created
- `--out` must be a file path, not a directory
- existing files fail unless `--force` is passed
- `foldfoundry run` writes `input.json` into the run directory and creates an `output/` directory for later AF3 results

## AlphaFold 3 Export

FoldFoundry emits one AF3 job per JSON file as a top-level object:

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

## Development

Install dependencies with `uv` when available:

```bash
uv sync --dev
```

When running the installed CLI from a source checkout, use uv's non-editable mode:

```bash
uv run --no-editable foldfoundry --help
```

Required checks:

```bash
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run mypy src
```

No unit test should require network access, Docker, GPUs, model weights, databases, or live AlphaFold installation.
