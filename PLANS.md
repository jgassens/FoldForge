# FoldForge Implementation Plan

## Product Direction

FoldFoundry / FoldForge is evolving from an AlphaFold Server helper into a
construct-design and structure-prediction preparation workbench for
biochemists. The product should help users resolve and verify sequences,
distinguish targets from binders, assemble fusion proteins and multi-chain
complexes, reason about domains, linkers, orientation, and topology, generate
small construct panels, preflight designs before prediction, export
backend-specific JSON, ingest prediction outputs, triage confidence and
construct plausibility, and produce wet-lab handoff summaries.

The CLI and GUI run in parallel:

1. The CLI remains first-class, canonical for automation, CI, scripted
   workflows, Codex/Claude-driven development, and deterministic tests.
2. The GUI becomes the primary human-facing experience, but it is a
   view/controller over the same engine workflows rather than a second
   implementation.
3. Existing CLI behavior, mock tests, resolver/export paths, and AlphaFold
   Server submit/browser automation remain in place. New work should add layers
   above them rather than removing or rewriting the working executor paths.

### Cross-Platform Engine And UI Boundary

The core engine must stay cross-platform and independent of any UI. Python
remains the preferred implementation language unless the existing repo
structure dictates otherwise. C, C++, or Rust can be considered later only for
isolated performance-sensitive modules behind typed engine interfaces.

The engine owns all scientific and workflow decisions:

1. `FoldSpec` validation and normalization.
2. Sequence resolution and verification.
3. Local/private registry logic.
4. Construct assembly and segment/reference expansion.
5. Candidate adjudication and preflight checks.
6. Backend export and schema validation.
7. Post-prediction parsing, analysis, reports, and handoff summaries.

The GUI must not contain scientific decision logic, backend business logic, or
subprocess orchestration. A first GUI may be macOS-specific, ideally
Swift/SwiftUI, as long as it talks to the cross-platform engine through a stable
local boundary such as subprocess JSON, local RPC, or another documented
protocol. That boundary should allow a future Windows GUI to reuse the same
engine without rewriting validation, resolution, assembly, export, or analysis.

### Export Terminology

Avoid biosafety-loaded export wording for biological exports. Use precise terms:

1. Blocked export.
2. Invalid export.
3. Intent-mismatched export.
4. Schema-invalid export.
5. Unverified export.

A blocked export means the exported `FoldSpec` or backend JSON would probably
not match the user's stated intent or would violate backend/schema
requirements. It does not mean biosafety. Exporters should block
schema-invalid or assumption-missing jobs, and warn rather than block for
scientifically ambiguous but schema-valid cases.

### Near-Term Non-Goal: Codon Optimization

Codon optimization is not a near-term core feature. It belongs downstream after
a protein construct has been chosen and a DNA expression strategy is needed.
FoldFoundry's valuable near-term layer is protein construct design before
structure prediction, not DNA design.

## Symmetry-Preserving Graft Module

Long-form design document: `docs/design/symmetry_preserving_graft.md`.

This feature is implemented as a first-party FoldForge module:
`src/foldfoundry/modules/symmetry_graft/`.

FoldForge core owns:

1. Module discovery and loading.
2. CLI, workflow, artifact, and report registration hooks.
3. Shared config, logging, error, and output conventions.

The `symmetry_graft` module owns:

1. Gemmi, NumPy, and optional Biotite dependency use.
2. PDB/mmCIF IO and normalized atom/residue indexing.
3. Biological assembly, NCS, crystal packing, and deposited-coordinate
   inspection.
4. Biological assembly expansion.
5. Kabsch fitting and source-frame graft atom replacement.
6. Future graft specs, packing shells, clash/contact reports, and model-backend
   handoff.

No symmetry or grafting code should live in root `structures/` or `grafting/`
packages. No `symmetry` or `graft` command should be wired directly in root
`cli.py`; the module registers those command groups through
`ModuleContext.cli`.

Implementation milestones:

1. Module-host boundary.
   - Keep `symmetry` and `graft` as module-owned CLI groups.
   - Register `symmetry_preserving_graft`, `engineered_asu_cif`,
     `engineered_assembly_cif`, `engineered_packing_shell_cif`, and
     `symmetry_report_json` through module registries.
   - Keep Gemmi/NumPy/Biotite out of required root runtime dependencies; expose
     them through the symmetry-graft optional extra and dev/test dependencies.
2. Symmetry inspection and reporting.
   - Detect mmCIF biological assemblies, PDB BIOMT, mmCIF/PDB NCS, crystal
     unit-cell/space-group metadata, and deposited-coordinate fallback.
   - Expose `foldforge symmetry inspect STRUCTURE --json --out report.json`.
   - Keep opt-in real-data smoke coverage for user-supplied RCSB structures
     `7LGE`, `1QBE`, `4V4M`, and `5UU5`. As of the live smoke added here,
     `1QBE` and `4V4M` are crystallographic positive cases, while `7LGE` and
     `5UU5` exercise non-crystallographic deposited-coordinate fallback. These
     must remain live smoke tests, not network-dependent default unit tests or
     structure-specific code paths.
3. Kabsch graft into source frame.
   - Add anchor mapping, rigid fitting, transform application, and strict
     scaffold-preservation tests without requiring any model backend.
4. Biological assembly expansion.
   - Apply original biological assembly operators to source-frame atom records.
   - Write a minimal mmCIF via `foldforge symmetry expand`.
   - Verify deterministic fixtures and use real RCSB structures such as `2MS2`
     only as smoke tests, not as structure-specific code paths.
5. Crystal packing shell.
   - Generate bounded packing shells by cutoff around edited atoms.
6. Clash/contact report.
   - Add intra-ASU and symmetry-mate clash/contact checks, cutpoint summaries,
     graft RMSD, and structured warnings.
7. Model-backend integration.
   - Add `ModelJobSpec` bundles without making AlphaFold, ColabFold, Chai,
     Boltz, OpenFold, or any remote service mandatory.
8. GUI integration.
   - Add a thin Swift module/controller only after the CLI-backed module works.

### Roadmap Phases

#### Phase 1: Core Engine And UI Boundary

Objective: make every workflow scriptable, deterministic, and callable without
the GUI.

1. Define engine request/response contracts for validation, resolution,
   preflight, export, analysis, and report generation.
2. Keep `FoldSpec` as the source of truth; backend JSON, FASTA, reports, and
   GUI state are derived artifacts.
3. Preserve existing AlphaFold Server submission/browser automation as
   black-box executor code.
4. Add boundary tests proving GUI-facing modules do not own scientific
   decisions and core modules do not depend on UI packages.

#### Phase 2: GUI Shell In Parallel With CLI

Objective: introduce a human-facing workbench while keeping the CLI as the
automation/test surface.

1. Feature 15: More visual interface without losing CLI. Build a thin GUI
   shell, acceptable as macOS Swift/SwiftUI for v1, around the engine boundary.
2. Show construct tree, chains and segments, selected sequence and feature
   annotations, warnings/help, export/preflight status, and actions.
3. Ensure every GUI-visible operation has an equivalent engine call and, where
   practical, a CLI command.
4. Keep the GUI ready for a future Windows front end by avoiding macOS-only
   engine assumptions.

#### Phase 3: Registry And Candidate Adjudication

Objective: move from candidate ranking to evidence-backed candidate
adjudication.

1. Feature 1: Candidate adjudication, not just candidate ranking. The resolver
   should classify the user's intended molecule class, including target protein,
   binder, antibody, nanobody/VHH, affibody, enzyme, domain, peptide, tag,
   linker, cargo, receptor ectodomain, and transmembrane protein. Candidate rows
   should carry verdicts such as likely match, wrong class, related but wrong
   scaffold, target not binder, too long/too short for requested class, and
   unverified. For example, if the user asks for an anti-PD-L1 affibody,
   full-length PD-L1 must be rejected or strongly demoted because it is the
   antigen, not the binder.
2. Feature 2: Local verified construct registry. Add a local registry for
   lab/private sequences and canonical constructs with sequence, aliases,
   molecule_class, organism, target, source, verified, provenance, allowed_use,
   and notes. Resolver logic should prefer local verified entries over public
   fuzzy matches. Example aliases include "anti pdl1 affibody", "PD-L1
   affibody", "PDA", "ZPD-L1", and "anti HER2 affibody".
3. Feature 3: Domain-aware construct extraction. Support requests such as HER2
   extracellular domain, PD-L1 extracellular domain, mature cytokine without
   signal peptide, receptor ectodomain without TM/cytosolic tail, Fc
   hinge-CH2-CH3, nanobody only, and affibody only. Add preflight warnings when
   selected sequences appear to include unwanted signal peptides,
   transmembrane helices, cytosolic regions, or full-length proteins where an
   ectodomain was requested.
4. Feature 9: "Why this candidate is wrong" explanations. Candidate chooser
   output should explain rejected or demoted options, such as "Q9NZQ7 human
   PD-L1, 290 aa: wrong class, this is the antigen not an anti-PD-L1
   affibody", "7CZD_1 anti-PD-L1 VHH, 116 aa: related binder but wrong
   scaffold, VHH not affibody", or "anti-PD-L1 affibody local registry, 58 aa:
   likely match".
5. Feature 10: Provenance-first sequence import. Add workflows like
   `foldfoundry registry add AFFIBODY_PDL1 --sequence ... --alias "anti pdl1
   affibody" --alias "PDA" --target CD274 --molecule-class affibody
   --provenance "Front Oncol 2022 PDA sequence"`. Provenance must be visible in
   GUI and CLI. User-provided sequences should be marked verified only when
   explicitly confirmed.
6. Feature 18: Sequence conflict detection. Detect name/sequence/target
   mismatches, such as `AFFIBODY_HER2` naming a sequence that matches
   `AFFIBODY_PDL1`, a query asking for anti-PD-L1 while the selected candidate
   is full-length PD-L1 antigen, or a selected VHH scaffold when the user asked
   for an affibody.

#### Phase 4: Construct Preflight And Design Brief

Objective: make every build inspectable before export.

1. Feature 4: Construct preflight report. Before export, generate a concise
   pass/warning/blocked report checking chain count, chain lengths, fusion versus
   separate-chain topology, linker identity and expanded linker sequence,
   invalid amino-acid symbols, duplicate chain IDs, duplicate sequence IDs,
   signal peptides, transmembrane regions, low-complexity regions,
   predicted/disordered tails, cysteine count, possible disulfides,
   glycosylation motifs, tags, protease sites, molecular weight, pI, backend
   limits, and unverified sequences.
2. Feature 13: Backend-aware guardrails. Exporters should understand constraints for
   AlphaFold Server JSON, AlphaFold 3 JSON, and future local or
   ColabFold-style backends. Export should be blocked if schema-invalid or if
   required assumptions are missing. Export should warn, not block, for
   scientifically ambiguous but valid cases.
3. Feature 14: One-screen design brief. Every build should end with a concise
   design brief covering design intent, interpreted topology, resolved sequences,
   provenance, warnings, blocked items, and generated exports. The brief should
   be available in CLI and GUI.
4. Feature 11: Protein feature annotation. Add protein-level feature annotation
   analogous to DNA/plasmid annotations, but for structure-prediction
   constructs. Annotate signal peptide, propeptide, mature peptide, domains, repeats,
   transmembrane helices, low-complexity regions, disordered regions,
   coiled coils, tags, linkers, protease sites, affibody scaffold, nanobody
   framework, Fc hinge/CH2/CH3, mutations, glycosylation motifs, cysteines, and
   known binding surfaces where available.

#### Phase 5: Linker, Topology, And Construct Matrix

Objective: help users explore design variants without hiding deterministic
choices.

1. Feature 5: Linker intelligence. Add a linker library and deterministic
   decision support for GGGGSx1, GGGGSx3, GGGGSx5, EAAAKx1, EAAAKx3, GS/GSG
   short spacers, TEV, 3C, thrombin, furin, custom linker, and no linker. Each
   linker should show expanded sequence, length, type, typical use, and
   risks/limitations.
2. Feature 6: Orientation and topology explorer. For fusion constructs,
   generate plausible variants such as A-linker-B, B-linker-A, A and B as
   separate chains, binder-linker-Fc, and Fc-linker-binder. Explain N-terminal
   or C-terminal occlusion risk, that separate-chain models are non-covalent,
   and that a linker may not enforce orientation. Do not silently choose
   topology when user intent is ambiguous.
3. Feature 7: Construct matrix generation. Allow small panels of related
   constructs, such as N-terminal versus C-terminal fusion, GGGGSx1 versus
   GGGGSx3 versus EAAAKx3, and separate-chain controls. Output multiple
   `FoldSpec` files, multiple backend JSON files, a summary table, and a run
   manifest.
4. Feature 16: Local known-biology packs. Add versioned, inspectable local
   packs for common tags, linkers, protease sites, Fc regions, reporters,
   signal peptides, common affibodies, common nanobody scaffolds, and
   receptor-domain rules. Examples include His6, Twin-Strep, FLAG, HA, Myc,
   TEV, 3C, thrombin, GGGGS linkers, EAAAK linkers, human IgG1 Fc, foldon,
   GCN4 zipper, SpyTag/SpyCatcher, HaloTag, SNAP-tag, sfGFP, mCherry, and
   NanoLuc.
5. Feature 17: "Build me controls". Given a construct, suggest useful controls
   such as binder alone, cargo alone, separate-chain version, no-linker fusion,
   longer-linker fusion, inactive cargo if known, binding-negative mutant if
   known, and irrelevant affibody/nanobody if available. Do not invent
   binding-dead mutations; only suggest mutations from registry or
   literature-backed sources.

#### Phase 6: Post-Prediction Triage

Objective: close the loop after prediction and help users choose useful
constructs.

1. Feature 8: Post-prediction triage. Ingest prediction outputs and interpret
   mean pLDDT by chain, pLDDT by segment, PAE between segments/domains,
   ipTM/pTM where available, interface confidence, interface contact count,
   linker strain/extension, clashes, and domain deformation relative to
   references where available. The app should state whether the model is likely
   useful, ambiguous, or poor for the intended construct.
2. Feature 20: Structure comparison report across variants. After prediction,
   compare variants in a construct matrix and report best overall candidate,
   low-confidence interface, linker strained, no confident interaction, domain
   deformation, clash problems, and high-confidence monomers with uncertain
   relative placement. Output both CLI summary and GUI comparison view.

#### Phase 7: Wet-Lab Handoff And Literature Import

Objective: make validated protein constructs easier to hand off without moving
into DNA design.

1. Feature 12: Wet-lab handoff without DNA design. Produce protein-level
   summaries with construct name, amino-acid FASTA, expected molecular weight,
   estimated pI, extinction coefficient, chain lengths, tag positions, cleavage
   products, expected post-cleavage mass, cysteine count, glycosylation motif
   count, `FoldSpec` JSON, backend JSON, and ordering/cloning notes. Do not
   include codon optimization in near-term scope.
2. Feature 19: Literature/PDF sequence extractor. Add a local evidence
   extractor for papers, PDFs, supplements, and pasted methods text. Extract
   amino-acid sequences, FASTA blocks, construct names, tags, linkers,
   mutations, and tables/supplemental sequences where possible. Classify
   extracted sequences as binder, target, tag, linker, cargo, or unknown.
   Extracted sequences remain unverified until the user confirms them.

## FoldForge Executable And Prompt Help

Add a novice-facing terminal executable while preserving `foldfoundry` as the
canonical scriptable CLI. The new `foldforge` entry point should open the guided
terminal workflow with no arguments and forward advanced arguments to the
existing Typer app.

Affected files:

- Project config and packaging: `pyproject.toml`, `packaging/`
- CLI package: `src/foldfoundry/cli.py`, `src/foldfoundry/launcher.py`
- Tests and docs: `tests/`, `README.md`, `PLANS.md`

Implementation steps:

1. Add a thin `foldforge` launcher module that delegates to
   `foldfoundry.cli.interactive_command()` with no arguments and to the existing
   Typer app when arguments are present.
2. Add a PyInstaller build target for a macOS console executable at
   `dist/foldforge`; keep generated `build/` and `dist/` artifacts ignored.
3. Add a `packaging` dependency group for PyInstaller and expose
   `foldforge = "foldfoundry.launcher:main"` in project scripts.
4. Improve interactive InquirerPy prompts with concise inline guidance and
   contextual help choices for assembly mode, linker, export, and submit/browser
   boundaries.
5. Keep the TUI as a thin workflow layer: no validation, export, runner,
   resolver, or submission business logic moves into prompt handlers.
6. Add tests for launcher dispatch, forwarded help, packaging metadata/spec
   coverage, and prompt helper metadata.
7. Update README run instructions for packaged `./dist/foldforge`, developer
   `uv run foldforge`, and advanced `uv run foldfoundry ...` usage.

Risks:

- PyInstaller packaging may need platform-specific hidden imports as optional
  browser and prompt dependencies grow.
- The executable is terminal-first only; it is not a macOS `.app` bundle.
- Prompt guidance must stay descriptive and must not become a second source of
  backend rules.

Verification:

- `uv run pytest`
- `uv run ruff check .`
- `uv run ruff format --check .`
- `uv run mypy src`
- `uv run pyinstaller packaging/foldforge.spec`

## Federated Search Broadening

Make public sequence search less brittle when a user adds natural-language
modifiers around the actual database terms. The resolver layer should retry
generic normalized variants of the query and merge/interleave source results
instead of giving up after one exact full-text search.

Affected files:

- Resolver package: `src/foldfoundry/resolvers/query.py`,
  `src/foldfoundry/resolvers/uniprot.py`, `src/foldfoundry/resolvers/ncbi.py`,
  `src/foldfoundry/resolvers/rcsb.py`
- Tests: resolver unit tests and the live/manual CLI check path
- Generated executable: `dist/foldforge` after verification

Implementation steps:

1. Add shared query helper functions for punctuation normalization, bounded
   contiguous phrase relaxation, stable deduplication, and interleaving.
2. Use the helper in UniProt, NCBI Protein, and RCSB resolvers so exact search
   runs first and relaxed variants can contribute candidates.
3. Keep resolver broadening generic. Do not add biological keyword lists,
   target-specific aliases, or semantic boundary special cases.
4. Preserve source-specific validation and provenance, including the original
   user query and enough variant metadata to debug why a candidate appeared.
5. Add mocked tests proving that exact misses can be recovered by generic
   phrase relaxation in each public resolver.
6. Run a live CLI check for a previously failing public lookup, then rebuild the
   packaged terminal executable.

Risks:

- Broadened searches can return more noise; ranking and explicit user selection
  remain the safety boundary.
- Public databases may change result ordering, so unit tests must mock network
  calls and live checks should assert useful behavior rather than snapshots.

Verification:

- `uv run pytest`
- `uv run ruff check .`
- `uv run ruff format --check .`
- `uv run mypy src`
- `uv run pyinstaller packaging/foldforge.spec`

## Guided Build Next Actions

Make the guided build workflow feel like one continuous terminal app instead of
ending with a single export prompt and requiring users to rerun commands.

Implementation steps:

1. Replace the post-build yes/no AlphaFold Server export prompt with a next-step
   menu: submit to AlphaFold Server in Chrome, export AlphaFold Server JSON,
   export AlphaFold 3 JSON, preview again, return to main menu, or exit.
2. Add shared default-path helpers so prompt text and actual export paths stay
   consistent. A build file named `qbeta_zher2.foldspec.json` should default to
   `qbeta_zher2.afserver.json` and `qbeta_zher2.af3.json`.
3. Keep the guided menu thin by calling existing core helpers:
   `write_alphafold_server_json`, `write_af3_json`, `prepare_submit_session`,
   `_print_submit_session`, and `run_submit_session`.
4. Use Chrome as the guided submit backend because it supports normal Google
   sign-in better than Carbonyl; keep submission explicit and visible.
5. Add tests for default path generation and the guided post-build next actions.
6. Make the standalone sequence-resolution TUI detect structure descriptions,
   then offer to resolve inferred molecule names separately or continue into a
   guided build instead of searching the whole description as one sequence.
7. Rebuild the packaged `dist/foldforge` after verification so `./run-app`
   exercises the updated workflow.

Risks:

- Live AlphaFold Server submission remains long-running and UI-dependent; tests
  must mock the automation path and keep real network/browser work out of CI.
- The guided menu should remain descriptive without duplicating backend rules.

Verification:

- `uv run pytest`
- `uv run ruff check .`
- `uv run ruff format --check .`
- `uv run mypy src`
- `uv run pyinstaller packaging/foldforge.spec`

## Chrome Primary AlphaFold Server Flow

Make Chrome the default and recommended AlphaFold Server browser path. Carbonyl
can remain available for explicit legacy/debug use, but guided workflows and
plain `submit` commands should not route users through Carbonyl.

Implementation steps:

1. Update interactive help so AlphaFold Server guidance says Chrome is the
   guided/default path and labels Carbonyl as legacy debug plumbing.
2. Change `submit` and `submit-json` defaults from Carbonyl to Chrome while
   preserving explicit `--browser carbonyl` behavior for existing tests/debugging.
3. Keep the old `browser` command Carbonyl-only but label its output/docstring as
   legacy debug, not the recommended workflow.
4. Update docs and AGENTS guidance to say Chrome is primary and Carbonyl is not
   the happy path.
5. Update tests that depended on Carbonyl being the default so Carbonyl behavior
   is exercised only when explicitly selected.

Verification:

- `uv run pytest`
- `uv run ruff check .`
- `uv run ruff format --check .`
- `uv run mypy src`
- `uv run pyinstaller packaging/foldforge.spec`

## Chrome Submit Login Gate

Stop Chrome submit automation from manipulating the AlphaFold Server page while
the user still needs to log in. FoldForge should passively observe the visible
Chrome page, distinguish "manual login required" from "Upload JSON is ready",
and only start upload/submit clicks after the submit page is actually ready.

Implementation steps:

1. Add a small page-state model in `browser/submit.py` for login-required,
   upload-ready, and loading/unknown states.
2. Make Chrome normal and connect-only flows wait on that state observer after
   connecting to Chrome; if Google login is needed, hand off to a normal Chrome
   login window before reconnecting automation.
3. Keep Carbonyl on the existing manual Enter boundary because it is legacy
   debug plumbing and is connected after the user-operated session starts.
4. Use passive DOM inspection for readiness so state checks do not scroll,
   click, focus, or open file choosers.
5. Update tests and docs for the new Chrome login gate.

Risks:

- AlphaFold Server UI text may change, so the observer should prefer URL state,
  visible enabled controls, and local event logs over brittle selectors.
- Waiting automatically is friendlier in Chrome but must still preserve the
  explicit remote-submission boundary: upload/submit only happens after the user
  explicitly chose the submit workflow.

Verification:

- `uv run pytest`
- `uv run ruff check .`
- `uv run ruff format --check .`
- `uv run mypy src`
- `uv run pyinstaller packaging/foldforge.spec`

## OAuth-Safe Chrome Login Bootstrap

Google sign-in can reject Chrome when it is launched through Playwright because
the runtime still carries automation and remote-debugging traits even when the
binary is the real Google Chrome. FoldForge should not use Playwright-launched
Chrome for Google authentication. Instead, it should bootstrap the chosen Chrome
profile through a normal user-operated Chrome window, then reuse the authenticated
profile for the explicit AlphaFold Server submit automation.

Implementation steps:

1. Add a normal Chrome login command that uses the selected user-data-dir and
   profile directory but does not include CDP, Playwright, automation flags, or
   browser extensions.
2. When Chrome submit automation detects login is still required, close the
   Playwright-controlled browser, open the normal Chrome login window, and ask the
   user to finish sign-in and close that window before continuing.
3. After the user confirms the normal login is complete, reconnect Playwright to
   the same profile and proceed only if the AlphaFold Server Upload JSON page is
   ready.
4. Keep connect-only mode unchanged: users who choose it own the browser launch
   and CDP boundary explicitly.
5. Add tests proving the login bootstrap command is automation-free and that the
   submit flow reopens automation only after the normal-login handoff.

Risks:

- Chrome locks a user-data-dir while it is open, so the user must close the
  normal login window before FoldForge can reopen the same profile for
  automation.
- If Google expires the session immediately or requires a new challenge, the
  automation stage should fail clearly rather than attempting to automate login.

Verification:

- `uv run pytest`
- `uv run ruff check .`
- `uv run ruff format --check .`
- `uv run mypy src`
- `uv run pyinstaller packaging/foldforge.spec`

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

## Explicit AlphaFold Server Submit Helper

Add `foldfoundry submit JOB.yaml` as a separate, explicit automation command for users who want FoldForge to drive the visible AlphaFold Server upload/submit/download flow after they manually authenticate in Carbonyl.

Implementation steps:

1. Add `src/foldfoundry/browser/submit.py` with typed submit session/result dataclasses, a `SubmitAutomation` protocol, Playwright CDP automation, event logging, CDP retry handling, and ZIP fallback detection.
2. Keep `subprocess` ownership in `browser/carbonyl.py` by adding submit-specific Carbonyl command and non-blocking launch helpers there.
3. Add `foldfoundry submit JOB.yaml [--out-dir PATH] [--dry-run] [--force] [--carbonyl PATH] [--port INT] [--timeout-hours FLOAT]`.
4. Use a persistent Carbonyl profile at `~/.local/share/foldfoundry/carbonyl-profile/` and pass `--user-data-dir` so Google login can survive restarts.
5. Never automate login, interact with Google sign-in controls, call hidden AlphaFold Server APIs, bypass quotas, or require live network access in automated tests.
6. Add unit and CLI tests with fake Carbonyl processes and fake automation objects, plus a documented manual live acceptance test.

Risks:

- AlphaFold Server UI text may change; selectors should stay conservative and event logs should make failures diagnosable.
- Live jobs may take much longer than unit tests can cover, so automated verification stops at dry-run while docs require a manual network acceptance pass.

## Chrome Submit Backend Direction

`foldfoundry submit --browser chrome` uses real Google Chrome for AlphaFold Server
submission.  Chrome handles Google authentication and 2FA reliably because it uses
the system Keychain and standard OAuth flows that Carbonyl cannot satisfy.

### Architecture: normal login first, Playwright after authentication

For the normal (non-`--connect-only`) Chrome path, FoldForge uses the selected
profile in two stages. If Google login is required, FoldForge first launches a
plain Chrome process with the selected `--user-data-dir` and no CDP, Playwright,
or automation flags. After the user finishes sign-in and quits that window,
`PlaywrightSubmitAutomation.connect()` calls
`playwright.chromium.launch_persistent_context(user_data_dir, channel="chrome")`
against the now-authenticated profile.

- No `--remote-debugging-port` needed at runtime — the CDP-over-TCP hop is eliminated.
- No subprocess retry loop — Playwright's context is live the moment `connect()` returns.
- No Google sign-in inside a Playwright-launched Chrome window.
- `chrome.py` owns only explicit user-facing Chrome launches and command
  construction; submit logic remains in `browser/submit.py`.

If the user is already authenticated, Playwright proceeds directly. If the user
needs to log in, FoldForge closes the Playwright context, opens the normal Chrome
login window, and reconnects only after the user confirms that the login window
has been quit.

`SubmitSession.browser_command` still carries the equivalent Chrome flags
(including `--remote-debugging-port`) as reference data for dry-run display and
`--connect-only` mode.  For normal Chrome sessions `_print_submit_session`
suppresses the command and shows the profile path instead.

For `--connect-only`, the user starts Chrome manually with the printed command,
Playwright attaches over CDP, and the same upload-ready gate runs before any
visible upload or submit controls are clicked.

Rules:

1. Chrome login remains manual: FoldForge must not collect credentials, click Google login controls, or automate MFA.
2. Chrome profile directories contain sensitive session state and must stay outside the repository.
3. Do not run two Chrome instances against the same profile at the same time.
4. The existing Playwright upload/submit/poll/download automation is reused unchanged after authentication.

Affected files:

- `src/foldfoundry/browser/chrome.py` — normal-login and connect-only Chrome command construction.
- `src/foldfoundry/browser/submit.py` — `PlaywrightSubmitAutomation.connect()` dispatches on `session.browser + session.launch_browser`; `_launch_chrome_persistent_context()` is the authenticated submit path; `_connect_over_cdp()` handles Carbonyl and Chrome `--connect-only`; `SubmitSession` carries `chrome_executable` and normal-login command metadata.
- `tests/test_boundaries.py` — `browser/chrome.py` remains explicitly allowed to launch user-facing Chrome.
- `tests/test_chrome_browser.py` — subprocess launch tests removed; command construction test kept.
- `tests/test_submit_browser.py` — Chrome connect-only test, normal-mode command test, normal-login bootstrap tests, upload-ready gate tests added.
- `tests/test_cli.py` — Chrome dry-run assertions updated for new output format.

Verification:

- `uv run pytest`
- `uv run ruff check .`
- `uv run ruff format --check .`
- `uv run mypy src`
- Dry run: `PYTHONPATH=src uv run --no-sync python -m foldfoundry.cli submit examples/simple_protein.yaml --browser chrome --out-dir /tmp/test --dry-run --force`

## Structure Builder Layer

Add a higher-level input construction layer above the existing AlphaFold Server submission automation. This layer converts plain-language intent plus sequences into a canonical `FoldSpec`; it does not modify browser automation, login handling, submission triggers, DOM interaction code, or browser backend logic.

Objective:

1. Represent builder provenance, chain layout, fusion relationships, linkers, and backend hints on `FoldSpec` while preserving existing validated YAML workflows.
2. Add FASTA ingestion and linker expansion as deterministic local core functions.
3. Add `foldfoundry build`, `foldfoundry preview`, `foldfoundry export --backend alphafoldserver`, and `foldfoundry resolve`.
4. Keep AlphaFold Server export as a pure transformation from `FoldSpec` to upload JSON, then let the existing `submit` / `submit-json` commands execute the already-automated flow.

Affected files:

- Package: `src/foldfoundry/models.py`, `src/foldfoundry/cli.py`, `src/foldfoundry/io/`, `src/foldfoundry/builder.py`, `src/foldfoundry/resolvers/`
- Tests: FASTA parsing, linker expansion, assembly, export, CLI build/export/preview, mocked RCSB resolution
- Documentation: `README.md`

Implementation steps:

1. Extend `FoldSpec` with optional builder metadata and chain-layout fields without changing existing required YAML fields.
2. Add a small FASTA parser with amino-acid validation and duplicate ID rejection.
3. Build user-sequence-only jobs from FASTA or inline sequence; default unclear requests to separate chains with a warning.
4. Support explicit fusion with linker syntax such as `GGGGSx3`.
5. Let `foldfoundry export` accept `.foldspec.json` and export `--backend alphafoldserver` without changing submission code.
6. Add preview formatting that shows source, chains, relationships, and sequence lengths.
7. Add an RCSB resolver interface and implementation using standard-library HTTP so tests can inject mocked responses.

## Federated Sequence Resolver Layer

Add sequence sources beyond RCSB/PDB so TUI builds can find nanobodies,
affibodies, tags, plasmid-derived proteins, and engineered constructs that do
not have solved structures.

Implementation steps:

1. Centralize resolver candidate/protocol models and keep selected candidates as
   `resolved` FoldSpec sequences only after user selection and validation.
2. Add a local/private registry at `~/.foldfoundry/sequences.jsonl`, with
   `foldfoundry registry add` and `foldfoundry registry search`.
3. Add `UniProtKBResolver`, `NcbiProteinResolver`, and `MultiSourceResolver`
   around the existing `RcsbResolver`.
4. Add `foldfoundry resolve QUERY --sources local,uniprot,ncbi,rcsb
   --limit-per-source 5`, plus `--local-only` and `--no-public-search`.
5. Update the TUI to ask before public lookup, show source-labeled candidates,
   and keep Chrome inspection available before selection.
6. Keep Addgene, UniParc, and direct ENA/DDBJ support as explicit future
   resolver slots.

Risks:

- Public search quality is source-specific and must remain inspectable through
  provenance and browser URLs.
- NCBI requires tool/email metadata and request-rate limits; automated tests use
  mocks only.

Risks:

- Natural-language interpretation starts deliberately narrow; ambiguous intent should warn and default to separate chains.
- RCSB result ranking is heuristic in this slice and must remain inspectable through structured candidates.
- Existing dirty browser automation files are left untouched.

Verification:

- `uv run pytest`
- `uv run ruff check .`
- `uv run ruff format --check .`
- `uv run mypy src`

## Local Login Vault Helper

Add a website-agnostic local helper for detecting login forms before adding
keychain-backed storage or Carbonyl/Chrome filling behavior. The first slice is a
dummy-site test harness only; it does not depend on Google, AlphaFold Server, or
live network access.

Objective:

1. Detect login form candidates from ordinary HTML using generic field
   attributes such as `type`, `name`, `id`, and `autocomplete`.
2. Expose the detector through a small `foldfoundry vault inspect` command so
   behavior can be tested on local dummy pages.
3. Keep the helper website-agnostic and independent from FoldSpec/backend logic.

Affected files:

- Package: `src/foldfoundry/vault/`, `src/foldfoundry/cli.py`
- Tests: vault detector tests, CLI inspect test, dummy login fixture
- Documentation: `README.md`

Implementation steps:

1. Add typed login form candidate models.
2. Add a standard-library HTML detector for username/password field pairs.
3. Add a CLI inspect command that prints deterministic detection output for a
   local dummy login page.
4. Add fixture-backed tests with no live browser or network dependency.

Risks:

- HTML-only detection cannot cover dynamic iframes or shadow DOM; CDP-based
  page inspection can be added after the deterministic fixture path is stable.
- Login form heuristics must remain conservative enough to avoid noisy
  suggestions.

Verification:

- `uv run pytest`
- `uv run ruff check .`
- `uv run ruff format --check .`
- `uv run mypy src`

## Segment/Reference Builder And Model Benchmarking

Extend the structure builder into a terminal-first job construction layer while preserving all existing FoldSpec YAML inputs and AlphaFold Server submission automation.

Implementation decisions:

1. Keep legacy `entities` and direct `chains[].sequence` specs valid; normalize direct sequences into sequence registry refs and segments internally.
2. Add optional v1 segment/reference fields to `FoldSpec`: `version`, `assembly`, `sequence_registry`, `chains[].segments`, `ambiguous`, `warnings`, and `backend_hints`.
3. Duplicate sequence IDs and chain IDs are validation errors; duplicate sequence strings are allowed for intentional repeated chains.
4. Add repeated `--fasta` support with optional `NAME=path` labels, explicit `--assembly`, `--linker`, `--allow-defaults`, and `--allow-auto-sequence`.
5. Keep AlphaFold Server submission as the black-box executor; tests use submit dry-runs and never launch a live browser.
6. Add parser model adapters for mock, DeepSeek, and GPT-Nano. Real adapters read `.env` or environment variables but tests use mocks only.
7. Store benchmark JSONL under `.foldfoundry/benchmarks/` by default with `--benchmark-log PATH`.
8. Add InquirerPy as a thin interactive prompt layer only; no Textual or GUI work.

Verification:

- `uv run pytest`
- `uv run ruff check .`
- `uv run ruff format --check .`
- `uv run mypy src`

## Optional Live Resolver Smoke Tests

Add opt-in public resolver smoke tests without changing the mock-only default
test path.

Objective:

1. Verify real UniProtKB, NCBI Protein, and RCSB resolver integration when a
   developer explicitly opts in.
2. Keep normal `uv run pytest` network-free and key-free.
3. Report resolver failures with clear diagnostics while preserving mock tests
   as the CI source of truth.

Affected files:

- Pytest configuration: `pyproject.toml`, `tests/conftest.py`
- Live fixtures/tests: `tests/test_live_resolvers.py`, live-gate helper tests
- CLI/docs: `src/foldfoundry/cli.py`, `README.md`, `PLANS.md`

Implementation steps:

1. Register a `live` pytest marker.
2. Skip `live` tests unless `FOLDFOUNDRY_RUN_LIVE_TESTS=1`.
3. Add minimal live smoke tests for UniProtKB `P04626`, NCBI Protein
   `NP_004439.2`, and RCSB HER2 extracellular domain search.
4. Keep NCBI live smoke gated on configured NCBI email/tool metadata.
5. Add `foldfoundry resolve ... --live` as an explicit live-smoke spelling while
   preserving existing resolver behavior.
6. Document the opt-in command and normal mock-only test policy.

Verification:

- `uv run pytest`
- `uv run ruff check .`
- `uv run ruff format --check .`
- `uv run mypy src`
- Optional: `FOLDFOUNDRY_RUN_LIVE_TESTS=1 uv run pytest -m live`

## Opt-In Real Provider Benchmarking

Add real DeepSeek/OpenAI parser benchmark execution without changing the
mock-only default path.

Objective:

1. Keep normal `foldfoundry benchmark` and normal `uv run pytest` network-free.
2. Require `--live` before calling paid model providers.
3. Preserve `.env`/environment credential loading with environment values taking
   precedence.
4. Keep benchmark logs free of API keys, private FASTA sequences, and raw model
   output by default.

Affected files:

- Provider config/adapters: `src/foldfoundry/config.py`,
  `src/foldfoundry/parsing/adapters.py`
- Benchmark logging/CLI: `src/foldfoundry/parsing/benchmark.py`,
  `src/foldfoundry/cli.py`
- Tests/docs: `tests/`, `README.md`, `.env.example`, `pyproject.toml`

Implementation steps:

1. Make `--providers` without `--live` fail clearly unless `--mock` is also
   supplied.
2. Add `--live` and `--include-raw-model-output` benchmark flags.
3. Preflight provider credentials before constructing live adapters or writing
   benchmark logs.
4. Bound live calls with temperature 0, low output-token limits, short timeout,
   one retry, and no streaming.
5. Register `provider_live` tests gated by
   `FOLDFOUNDRY_RUN_PROVIDER_TESTS=1`.
6. Document the benchmark behavior table and provider-live smoke command.

Verification:

- `uv run pytest`
- `uv run ruff check .`
- `uv run ruff format --check .`
- `uv run mypy src`
- Optional: `FOLDFOUNDRY_RUN_PROVIDER_TESTS=1 uv run pytest -m provider_live -rs`

## Verification

- `uv run pytest`
- `uv run pytest --cov=foldfoundry --cov-report=term-missing --cov-fail-under=85`
- `uv run ruff check .`
- `uv run ruff format --check .`
- `uv run mypy src`
- `PYTHONPATH=src uv run --no-sync python -m foldfoundry.cli doctor`

If `uv` is unavailable, report the blocked checks rather than installing tools.
