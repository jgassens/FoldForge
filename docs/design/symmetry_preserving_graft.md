# Symmetry-Preserving Graft Plan

## Summary Of Current Repo

- FoldForge is a Python 3.12 package, managed with `uv`, using Typer, Pydantic, Rich, pytest, ruff, and strict mypy. The public CLI is `foldforge`; the package is `foldfoundry`.
- Existing architecture is CLI-first with thin Swift/SwiftUI macOS GUI over CLI-equivalent workflows. There is no TypeScript/React/web UI or API server today, so Mol* belongs only in a later browser UI.
- Relevant current modules are `models.py` for `FoldSpec`, `io/` for file helpers, `backends/` for AF3/AlphaFold Server export, `results/` for AF3 output parsing, `hpc/` for reviewable bundle workflows, and `gui/macos/` for the thin app shell.
- There is no first-class structure/mmCIF manipulation package yet. Current `.cif` awareness is limited to AF3 result paths. No `docs/` directory exists; `PLANS.md` is the current planning home.
- Source-backed focused tests passed: `uv run pytest tests/test_af3_results.py tests/test_af3_export.py -q`. The installed `foldforge` entry point is stale in this worktree, so implementation should verify through source or the repo's known reinstall path until launcher state is repaired.

## Dependencies And Boundaries

- Add `gemmi` as the primary structure engine. It directly supports PDB/mmCIF coordinate files, structure hierarchy, metadata, neighbor/contact search, NCS, biological assemblies from REMARK 350/mmCIF categories, and crystallographic symmetry ([Gemmi docs](https://gemmi.readthedocs.io/en/stable/mol.html)).
- Add `numpy` for transform matrices, Kabsch/SVD fitting, RMSD, and stable coordinate arrays. Add `scipy` when clash/contact performance needs `cKDTree`.
- Use `biotite` as an independent mmCIF biological-assembly verification path, especially for `_pdbx_struct_assembly_gen`, `_pdbx_struct_oper_list`, and `atom_site`; its `get_assembly()` consumes those categories directly ([Biotite get_assembly docs](https://www.biotite-python.org/latest/apidoc/biotite.structure.io.pdbx.get_assembly.html)).
- Keep ChimeraX optional only. Keep AlphaFold, ColabFold, Chai, Boltz, and OpenFold outside the symmetry/grafting core.
- If a web UI appears later, use Mol* for browser visualization and viewer-state output; Mol* is a modern open-source web toolkit for large molecular visualization ([Mol*](https://molstar.org/)).

## Key Implementation Changes

- Create a new core area, preferably `src/foldfoundry/structures/`, for structure IO, atom/residue indexing, transforms, symmetry detection, assembly expansion, and packing-shell generation. Keep this independent from `backends/`, `runners/`, and GUI code.
- Create `src/foldfoundry/grafting/` for graft-specific specs, anchor mapping, Kabsch fitting, atom replacement, cutpoint checks, clash/contact analysis, report generation, and orchestration.
- Use runtime dataclasses for non-serializable handles such as `StructureHandle` carrying Gemmi objects. Use Pydantic `StrictModel` style for serializable specs/reports: `Transform`, `SymmetryContext`, `EditSpec`, `ModelJobSpec`, `GraftResult`, and `SymmetryReport`.
- Add Typer subcommands matching current CLI conventions:
  - `foldforge symmetry inspect input.cif --json`
  - `foldforge graft prepare input.cif --chain A --mode graft_external_domain --anchor A:10-80 --context-distance 10 --out-dir runs/<job>/graft`
  - `foldforge graft apply input.cif model.cif --spec graft_spec.json --symmetry biological_assembly --assembly-id 1 --out-dir runs/<job>/graft`
  - `foldforge graft analyze engineered_asu.cif --assembly engineered_assembly.cif --out foldforge_symmetry_report.json`
- Keep the macOS GUI as a later thin module that shells out to those CLI commands and displays paths, reports, and warnings. Do not add Swift structure logic.
- Do not add API routes now; none exist. If a server API is later introduced, expose the same command-shaped workflow: inspect, prepare, apply, analyze, download bundle.

## Algorithmic Flow

- Parse PDB/mmCIF with Gemmi, prefer mmCIF internally, call entity setup, normalize atom keys, chain IDs, residue IDs, insertion codes, altloc policy, and author-vs-label identifiers.
- Detect preservation modes: biological assemblies from mmCIF/REMARK 350, NCS from MTRIX/mmCIF NCS records, crystal packing from unit cell/space group, or deposited coordinates fallback.
- Classify equivalent chains using bounded evidence: sequence identity first, then optional backbone RMSD/environment comparison. Warn when sequence-identical chains are structurally non-equivalent.
- `prepare` extracts edited chain/local region plus nearby context and writes a local model-job bundle without choosing or requiring a modeler.
- `apply` imports modeled PDB/mmCIF, maps shared anchor atoms, computes a rigid Kabsch fit from modeled anchors to native anchors, transforms only replacement atoms, and preserves untouched scaffold coordinates exactly.
- Propagate the engineered source-frame unit through the selected original operators. For crystal packing, generate only a bounded shell within a user cutoff around edited atoms.
- Analyze heavy-atom clashes within source-frame coordinates and across mates, cutpoint geometry, anchor RMSD, minimum graft-to-mate distances, contact loss/gain, operator mapping, scaffold drift, and model confidence warnings when metadata exists.
- Write `engineered_asu.cif`, optional `engineered_assembly.cif`, optional `engineered_packing_shell.cif`, and `foldforge_symmetry_report.json`.

## Test Plan

- Unit tests: Kabsch transform recovery, distance preservation, anchor RMSD, scaffold coordinate invariance outside replacement regions, replacement atom transform application, cutpoint checks, clash detection with bonded-neighbor exclusions, chain-equivalence classification, and chain/operator ID collision handling.
- Symmetry tests: small mmCIF assembly fixture, PDB BIOMT fixture, MTRIX/NCS fixture when supported, and a simple crystal cell for bounded packing-shell neighbor counts.
- Integration tests: mock model output by applying a known transform to a synthetic edited chain, verify graft returns to native frame, verify assembly expansion operator count/chain mapping, and validate JSON report schema.
- Prefer semantic assertions over fragile golden atom-order snapshots: atom counts, operator IDs, RMSD thresholds, chain mapping, clash counts, and unchanged coordinate hashes for preserved scaffold atoms.
- Required repo checks after implementation: `uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .`, and `uv run mypy src`.

## Milestones

- Milestone 1: Gemmi-backed `symmetry inspect` with JSON report for assemblies, NCS, crystal metadata, deposited fallback, warnings, and tests.
- Milestone 2: Kabsch graft into source frame for `graft_external_domain` and `replace_local_region`, preserving scaffold coordinates.
- Milestone 3: Biological assembly expansion with Gemmi as primary and Biotite as independent mmCIF verification.
- Milestone 4: Bounded crystal packing shell generation by cutoff around edited atoms.
- Milestone 5: Clash/contact/cutpoint report with machine-readable `SymmetryReport`.
- Milestone 6: Model-backend integration through `ModelJobSpec` bundles and existing backend/export boundaries, without making any modeler mandatory.
- Milestone 7: Swift GUI workflow module, and only if a browser UI exists later, Mol* viewer state/export.

## Risks And Human Review

- Human review needed for default thresholds: anchor RMSD fail/warn, clash distance, scaffold drift, contact-loss scoring, and packing-shell cutoff.
- Altloc, insertion-code, author-vs-label residue numbering, missing atoms, and model/native residue mismatch policy should be explicit in Milestone 1.
- Crystal packing can explode in size; source-frame ASU must remain the primary artifact and shell generation must be cutoff-bounded by default.
- `replace_chain` is useful but riskier than `graft_external_domain`; default the workflow to `graft_external_domain`.
- Avoid folding these models into `FoldSpec` until the interface is proven. Treat graft specs as separate local workflow specs that can reference a source structure and model-job artifacts.

## Recommended First PR

- Scope: Milestone 1 only, plus planning text in `PLANS.md`.
- Add `gemmi` and `numpy` to `pyproject.toml`; defer `scipy` and `biotite` until the first algorithm/assembly-verification PR unless the implementer wants Biotite tests immediately.
- Create `src/foldfoundry/structures/models.py`, `io.py`, and `symmetry.py`, plus a small `foldforge symmetry inspect` subcommand in `src/foldfoundry/cli.py`.
- Add tiny fixtures under `tests/fixtures/structures/` and `tests/test_symmetry_inspect.py`.
- Output only an inspect summary/report; do not graft, expand, call modelers, launch viewers, or touch the Swift GUI in the first PR.
