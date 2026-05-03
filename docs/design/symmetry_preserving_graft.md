# Symmetry-Preserving Graft Plan

## Summary Of Current Repo

- FoldForge is a Python 3.12 package, managed with `uv`, using Typer, Pydantic, Rich, pytest, ruff, and strict mypy. The public CLI is `foldforge`; the package is `foldfoundry`.
- Existing architecture is CLI-first with thin Swift/SwiftUI macOS GUI over CLI-equivalent workflows. There is no TypeScript/React/web UI or API server today, so Mol* belongs only in a later browser UI.
- Relevant current core modules are `models.py` for `FoldSpec`, `io/` for file helpers, `backends/` for AF3/AlphaFold Server export, `results/` for AF3 output parsing, `hpc/` for reviewable bundle workflows, and `gui/macos/` for the thin app shell.
- FoldForge now has a Python module host with `ModuleMetadata`, `ModuleContext`, a `FoldForgeModule` protocol, CLI/workflow/artifact/report registries, built-in module refs, entry-point discovery under `foldforge.modules`, failure-tolerant loading, and `foldforge modules list/info`.
- Symmetry-graft should be the first real scientific module consuming that host. Structure/mmCIF/grafting code belongs under `src/foldfoundry/modules/symmetry_graft/`, not in root `src/foldfoundry/structures/` or `src/foldfoundry/grafting/`.
- Source-backed focused tests passed: `uv run pytest tests/test_af3_results.py tests/test_af3_export.py -q`. The installed `foldforge` entry point is stale in this worktree, so implementation should verify through source or the repo's known reinstall path until launcher state is repaired.

## Dependencies And Boundaries

- Add `gemmi` as a symmetry-graft module dependency, not a root runtime dependency. It directly supports PDB/mmCIF coordinate files, structure hierarchy, metadata, neighbor/contact search, NCS, biological assemblies from REMARK 350/mmCIF categories, and crystallographic symmetry ([Gemmi docs](https://gemmi.readthedocs.io/en/stable/mol.html)).
- Add `numpy` as a symmetry-graft module dependency for transform matrices, Kabsch/SVD fitting, RMSD, and stable coordinate arrays. Add `scipy` only when clash/contact performance needs `cKDTree`.
- Use `biotite` as an optional independent mmCIF biological-assembly verification path, especially for `_pdbx_struct_assembly_gen`, `_pdbx_struct_oper_list`, and `atom_site`; its `get_assembly()` consumes those categories directly ([Biotite get_assembly docs](https://www.biotite-python.org/latest/apidoc/biotite.structure.io.pdbx.get_assembly.html)).
- Keep ChimeraX optional only. Keep AlphaFold, ColabFold, Chai, Boltz, and OpenFold outside the symmetry/grafting core.
- If a web UI appears later, use Mol* for browser visualization and viewer-state output; Mol* is a modern open-source web toolkit for large molecular visualization ([Mol*](https://molstar.org/)).

## Key Implementation Changes

- Create a first-party module at `src/foldfoundry/modules/symmetry_graft/` for structure IO, atom/residue indexing, transforms, symmetry detection, assembly expansion, packing-shell generation, graft specs, anchor mapping, Kabsch fitting, atom replacement, cutpoint checks, clash/contact analysis, report generation, and orchestration.
- Register the module from `src/foldfoundry/modules/symmetry_graft/plugin.py`. It owns `symmetry` and `graft` CLI groups through `ctx.cli.add_command_group(...)`, and owns workflow, artifact, and report metadata through the module registries.
- Do not hardcode new symmetry-graft command groups in root `src/foldfoundry/cli.py`; root CLI should only load the module host.
- Use runtime dataclasses for non-serializable handles such as `StructureHandle` carrying Gemmi objects. Use Pydantic `StrictModel` style for serializable specs/reports: `Transform`, `SymmetryContext`, `EditSpec`, `ModelJobSpec`, `GraftResult`, and `SymmetryReport`.
- Add module-owned Typer subcommands matching current CLI conventions:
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
- Opt-in live RCSB smoke tests: download user-supplied structures `7LGE`, `1QBE`, `4V4M`, and `5UU5` and inspect them through the module-owned code path. `1QBE` and `4V4M` are crystallographic positive cases with unit-cell/space-group metadata; `7LGE` and `5UU5` currently exercise the non-crystallographic deposited-coordinate fallback path. These stay behind the live-test gate and must not become structure-specific production logic.
- Integration tests: mock model output by applying a known transform to a synthetic edited chain, verify graft returns to native frame, verify assembly expansion operator count/chain mapping, and validate JSON report schema.
- Prefer semantic assertions over fragile golden atom-order snapshots: atom counts, operator IDs, RMSD thresholds, chain mapping, clash counts, and unchanged coordinate hashes for preserved scaffold atoms.
- Required repo checks after implementation: `uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .`, and `uv run mypy src`.

## Milestones

- Milestone 1: module-owned Gemmi-backed `symmetry inspect` with JSON report for assemblies, NCS, crystal metadata, deposited fallback, warnings, and tests.
- Milestone 2: module-owned Kabsch graft into source frame for `graft_external_domain` and `replace_local_region`, preserving scaffold coordinates.
- Milestone 3: module-owned biological assembly expansion with Gemmi as primary and Biotite as independent mmCIF verification.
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

- Scope: module host first, then symmetry-graft as a module. Avoid mixing host infrastructure, GUI work, HPC/browser changes, and scientific implementation in one PR.
- Add or preserve module host tests for built-in discovery, entry-point discovery, failure-tolerant loading, duplicate-name behavior, module CLI registration, and `foldforge modules list/info`.
- Add `src/foldfoundry/modules/symmetry_graft/plugin.py` and module-owned `cli.py` before adding more algorithms. Dependencies should be module metadata and optional extras/dev test dependencies, not required root runtime dependencies.
- Place structure and grafting implementation under `src/foldfoundry/modules/symmetry_graft/`.
- Output only inspect/assembly summaries in early PRs; do not call modelers, launch viewers, or touch the Swift GUI until the CLI-backed module is stable.
