# FoldForge kickoff prompt

You are working in a repository for a local-first structure-prediction workflow app called **FoldForge**.

The long-term product is GUI-centered. The backend, workflow engine, and validation/reporting backbone are being built through CLI-first slices so development is fast, deterministic, and easy to test.

Read `AGENTS.md`, `PLANS.md`, and `README.md` first and follow them strictly.

Initial goal:

1. project/tooling scaffold,
2. canonical `FoldSpec` models,
3. YAML load and validation,
4. AlphaFold 3 export-only backend,
5. tests and docs for that slice.

Do not implement a GUI. Do not implement the natural-language layer yet. Do not implement real job execution yet.

The source of truth is `FoldSpec`. AlphaFold 3 JSON is a generated artifact only.

Primary commands for slice 1:

```bash
foldfoundry validate JOB.yaml
foldfoundry export JOB.yaml --backend alphafold3 --out input.json
```

Required verification:

```bash
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run mypy src
```
