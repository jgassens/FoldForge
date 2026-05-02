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
4. The first GUI is a thin Swift/SwiftUI macOS layer. It should stay easy to
   port to Windows by keeping platform UI separate from the cross-platform
   workflow boundary and by pairing every visible GUI operation with an
   equivalent CLI command.

## FoldForge Module Host Plan

Objective: add a Python-side module host before implementing any
symmetry-graft or structure-specific workflow. The host should let first-party
and externally installed modules register CLI command groups, workflows,
artifacts, and reports without moving module-specific science code into core.

Affected files:

- Module host interfaces and discovery: `src/foldfoundry/modules/`
- Module inspection CLI: `src/foldfoundry/cli_modules.py`
- Existing CLI attachment point: `src/foldfoundry/cli.py`
- Planning and verification: `PLANS.md`, `tests/`

Core owns module discovery, failure-safe loading, duplicate-name handling,
shared registries, module status reporting, and config/logging conventions.
Modules own their scientific dependencies, Typer command groups, workflow
definitions, artifact/report definitions, and any future GUI panels. Core must
not import structural-biology dependencies such as Gemmi, Biotite, OpenMM,
Mol*, AlphaFold, Chai, Boltz, ColabFold, or symmetry-graft implementation code
for this host slice.

Implementation steps:

1. Add a small module API with `ModuleMetadata`, `FoldForgeModule`,
   `ModuleContext`, typed registries, and explicit module-load errors.
2. Add built-in module discovery from static object references and external
   module discovery through Python package entry points using the
   `foldforge.modules` group.
3. Add failure-safe load records so broken optional modules appear in
   `foldforge modules list` and `foldforge modules info` instead of breaking
   unrelated CLI help or core workflows.
4. Add `foldforge modules list` and `foldforge modules info <module_name>` as
   the inspection surface for loaded, failed, and future disabled modules.
5. Add a deliberately boring built-in `example_hello` module that registers
   `foldforge hello-module ping` plus one fake workflow, artifact, and report
   definition to prove the host contract.
6. Defer persistent enable/disable policy, local-path module development
   loading, third-party GUI panels, structural-biology dependencies, and the
   symmetry-graft implementation to later slices.

Risks:

- Loading Python entry-point modules executes installed package code. Built-ins
  can remain enabled by default, while externally installed modules need a
  clearer enablement policy before becoming a broad plugin ecosystem.
- Partial module registration can confuse users if a module fails midway
  through registration, so v1 should keep module registration boring and report
  failures as data.
- Version compatibility metadata is useful for inspection, but v1 should record
  warnings instead of hard-failing on version ranges until the policy is proven.

Verification:

- `uv run pytest tests/test_module_discovery.py tests/test_module_registry.py tests/test_modules_cli.py`
- `uv run pytest`
- `uv run ruff check .`
- `uv run ruff format --check .`
- `uv run mypy src`
- `swift test --package-path gui/macos`

## Symmetry-Preserving Graft Workflow

Long-form design document: `docs/design/symmetry_preserving_graft.md`.

Objective: add a general, headless workflow for grafting locally modeled edits
back into experimentally determined source coordinates while preserving the
original biological assembly, NCS, crystal packing, or deposited-coordinate
context. The workflow is not VLP-specific. It should work for any protein
structure where the user wants to model a local chain/domain/loop edit, align
that modeled geometry back to trusted experimental anchors, and then propagate
the engineered source-frame coordinates through the original operators.

Core rules:

1. Prefer mmCIF internally and for generated outputs.
2. Treat the experimental source coordinates as authoritative.
3. Preserve scaffold coordinates by default; modeler output supplies local
   replacement geometry, not a new packed scaffold.
4. Keep modelers optional and outside the symmetry/grafting core.
5. Keep the core headless and scriptable. Do not make ChimeraX, Mol*, AlphaFold,
   Chai, Boltz, ColabFold, OpenFold, PDBFixer/OpenMM, MDAnalysis, FreeSASA, or
   browser UI code a required dependency.
6. Keep GUI work thin and later. The current Swift GUI is controller-based:
   future integration should add a `SymmetryGraftModule: ModuleController`
   registered in `ModuleCatalog.builtIn`, with runnable steps mapped to
   `foldforge symmetry ...` or `foldforge graft ...` commands.

Affected files for the first implemented slice:

- Structure inspection core: `src/foldfoundry/structures/`
- CLI attachment point: `src/foldfoundry/cli.py`
- Error and JSON helpers: `src/foldfoundry/errors.py`,
  `src/foldfoundry/io/json_io.py`
- Fixtures and tests: `tests/fixtures/structures/`,
  `tests/test_symmetry_inspect.py`
- Dependencies: `pyproject.toml`, `uv.lock`

Dependency direction:

1. Use Gemmi as the primary PDB/mmCIF/crystallographic structure engine.
2. Use NumPy for later coordinate math, Kabsch/SVD fitting, transforms, and
   RMSD checks.
3. Defer SciPy until clash/contact analysis needs KD-trees or cell-list
   acceleration.
4. Defer Biotite until biological assembly expansion needs an independent
   verification path for `_pdbx_struct_assembly_gen`,
   `_pdbx_struct_oper_list`, and `atom_site`.

Implementation milestones:

1. Symmetry inspection and reporting.
   - Add Gemmi-backed PDB/mmCIF loading.
   - Normalize deposited atom, residue, chain, model, insertion-code, and altloc
     identifiers enough for reports.
   - Detect mmCIF biological assemblies, PDB BIOMT records, mmCIF/PDB NCS
     operators, crystal unit-cell/space-group metadata, and deposited fallback.
   - Expose `foldforge symmetry inspect STRUCTURE --json --out report.json`.
2. Kabsch graft into source frame.
   - Add model import, anchor atom mapping, Kabsch/SVD fitting, replacement atom
     transform application, and strict scaffold-preservation tests.
   - First implementation slice: add pure headless grafting utilities for
     anchor mapping, rigid fitting, transform application, and atom-record
     replacement. Keep model-job preparation, CLI graft commands, assembly
     expansion, crystal packing shell generation, and GUI integration out of
     this slice.
   - Before declaring this milestone slice done, smoke-test the current
     structure inspection path on real crystallographic data such as RCSB
     `1QBE`, which should include usable unit-cell and space-group metadata.
3. Biological assembly expansion.
   - Apply original biological operators to the engineered source-frame unit and
     write `engineered_assembly.cif`.
   - Add Biotite-based mmCIF assembly verification tests.
4. Crystal packing shell.
   - Generate only bounded packing shells within a user cutoff around edited
     atoms and warn on incomplete crystal metadata.
5. Clash/contact report.
   - Add heavy-atom clash scans, symmetry-mate clash scans, cutpoint geometry,
     interface disruption estimates, operator mapping, and structured warnings.
6. Model-backend integration.
   - Add `ModelJobSpec` bundles that describe local model inputs and expected
     outputs without making any modeler a required core dependency.
7. GUI integration.
   - Add a Swift `SymmetryGraftModule` using the live module/controller
     framework only after CLI-backed core behavior exists.

Risks:

- Author versus label residue numbering, insertion codes, alternate locations,
  and missing anchor atoms can make target selection ambiguous; early commands
  should warn or require explicit selection instead of guessing.
- Full assemblies and crystal lattices can become huge. Keep source-frame
  engineered ASU/deposited coordinates as the primary artifact and use cutoff
  bounds for packing shells.
- `replace_chain` is high-risk because modelers may drift interfaces. The
  default user workflow should be `graft_external_domain`, where native scaffold
  coordinates are preserved and modeled shared scaffold atoms are only an
  alignment handle.

Verification:

- `uv run pytest tests/test_symmetry_inspect.py`
- `uv run pytest tests/test_grafting_fit.py`
- `foldforge symmetry inspect` or the source-backed equivalent on RCSB `1QBE`
  mmCIF/PDB data to verify real crystallographic metadata remains detectable
- `uv run pytest`
- `uv run ruff check .`
- `uv run ruff format --check .`
- `uv run mypy src`
- `swift test --package-path gui/macos` only when Swift GUI files are touched

## Thin Swift GUI Slice

Objective: add the first human-facing FoldForge GUI without creating a second
backend implementation.

Affected files:

- Swift app shell: `gui/macos/Package.swift`, `gui/macos/Sources/FoldForge/`
- Swift GUI tests: `gui/macos/Tests/FoldForgeTests/`
- Developer launch path: `script/build_and_run.sh`,
  `.codex/environments/environment.toml`, `run-app`,
  `src/foldfoundry/launcher.py`
- Product guidance and docs: `AGENTS.md`, `PLANS.md`, `README.md`

Implementation steps:

1. Create a SwiftPM macOS app bundle named FoldForge with a native SwiftUI
   workbench for selecting a FoldSpec or AF3 output directory.
2. Expose only workflows that already have CLI equivalents: validate, export
   AlphaFold Server JSON, prepare manual AlphaFold Server upload handoff,
   export AF3 JSON, prepare AF3 dry-run command, and summarize AF3 outputs.
3. Keep Swift views free of backend logic. A small service may invoke the
   configured CLI boundary and surface stdout/stderr, exit code, and the exact
   equivalent `foldfoundry ...` command.
4. Make `./run-app` with no arguments open the GUI for humans; keep all
   argument-bearing invocations routed to the CLI for agents and scripts.
5. Add Swift tests that prove each GUI action has a CLI command equivalent.

Risks:

- The Swift app is currently a thin local shell around this checkout's
  `run-app`; distribution packaging will need a later bundled-engine story.
- GUI verification in CI should avoid live network, browser automation, and
  remote AlphaFold Server calls.

Verification:

- `swift test --package-path gui/macos`
- `./script/build_and_run.sh --verify`
- `uv run pytest`
- `uv run ruff check .`
- `uv run ruff format --check .`
- `uv run mypy src`

### Workflow Navigation Refinement

Objective: make the GUI feel like a human workflow instead of a flat command
launcher.

Implementation steps:

1. Keep the primary left sidebar for top-level workflows such as Submit to AF3
   and Submit to AlphaFold Server.
2. Add a second workflow-step sidebar that expands after a workflow is selected.
3. Make the main pane explain the current step, show the relevant local file
   picker or manual instruction, and show command/output only as contextual
   evidence for steps that run CLI-backed work.
4. Preserve the CLI parity contract: every executable GUI step maps to an
   equivalent `foldfoundry ...` command.

### Build Result Handoff Refinement

Objective: make the GUI build flow usable after long sequence candidate lists
and hand users to the next prediction destination without hiding local file
boundaries.

Affected files:

- Swift workflow state: `gui/macos/Sources/FoldForge/Stores/WorkbenchModel.swift`
- Swift workflow UI: `gui/macos/Sources/FoldForge/Views/WorkflowView.swift`
- Swift workflow models/tests:
  `gui/macos/Sources/FoldForge/Models/WorkflowModels.swift`,
  `gui/macos/Tests/FoldForgeTests/WorkflowModelTests.swift`

Implementation steps:

1. Add a bottom Build FoldSpec action under sequence candidates so users do not
   need to scroll back to the top after selecting candidates.
2. Prompt for the FoldSpec save location when building from the GUI, resolving
   relative paths under the workflow/repo root rather than the app launch
   directory.
3. Require the user to name the FoldSpec before building while keeping the
   `.foldspec.json` suffix visible and prefilled; the suggested stem should be
   the first sequence or construct name, not a generic default.
4. Keep long sequence candidate sets in a fixed-height scroll box so the build
   action and construct controls remain reachable after selection.
5. Expose assembly and linker construction choices in the build workflow and
   pass them through the existing `foldfoundry build` CLI options.
6. After a successful GUI build, ask whether to continue with AlphaFold Server,
   AF3, or stop. AlphaFold Server must first export an official
   `.afserver.json` Upload JSON through `foldfoundry server --out ...`, then
   open Chrome as a manual browser handoff. The FoldSpec itself is not the
   upload file.
7. Keep all actual file generation through the existing CLI boundary; GUI code
   only collects paths, shows choices, and opens the user-facing browser.

Risks:

- Save and post-build prompts are macOS UI surfaces and should be isolated from
  deterministic command construction so Swift tests can inject choices.
- Opening AlphaFold Server must remain a browser handoff only; no upload,
  login, or remote sequence transmission should occur automatically.

Verification:

- `swift test --package-path gui/macos`
- `./script/build_and_run.sh --verify`
- `uv run pytest`
- `uv run ruff check .`
- `uv run ruff format --check .`
- `uv run mypy src`

### AlphaFold Server Upload Compatibility Fix

Objective: prevent AlphaFold Server from accepting Upload JSON without loading
the job contents.

Affected files:

- AlphaFold Server exporter: `src/foldfoundry/backends/alphafold_server.py`
- Export snapshots/tests:
  `tests/test_alphafold_server_export.py`,
  `tests/snapshots/simple_protein_alphafold_server.json`

Implementation steps:

1. Keep using the official AlphaFold Server dialect shape: a top-level list of
   jobs with `proteinChain`, `rnaSequence`, `dnaSequence`, ligand/ion entries,
   `dialect: alphafoldserver`, and `version: 1`.
2. Emit `modelSeeds` as JSON numbers instead of strings so the live web upload
   UI does not need to coerce them.
3. Add an exporter regression test for numeric seeds and update snapshots.
4. Regenerate the user's failed `.afserver.json` from the local FoldSpec when
   available.

Risks:

- The open-source AlphaFold 3 compatibility loader is tolerant of string seeds,
  so this bug can pass local compatibility checks while failing in the browser
  import UI.

Verification:

- `uv run pytest tests/test_alphafold_server_export.py tests/test_cli.py`
- `uv run pytest`
- `uv run ruff check .`
- `uv run ruff format --check .`
- `uv run mypy src`

### Plain-English Build Progressive Workflow

Objective: make the macOS Build from Plain English flow reveal each step only
after the prior decision is complete, with each new section appearing below the
previous one.

Affected files:

- Swift workflow state and gating:
  `gui/macos/Sources/FoldForge/Stores/WorkbenchModel.swift`
- Swift workflow layout:
  `gui/macos/Sources/FoldForge/Views/WorkflowView.swift`,
  `gui/macos/Sources/FoldForge/Views/SidebarView.swift`,
  `gui/macos/Sources/FoldForge/Views/ContentView.swift`
- Swift workflow models/tests:
  `gui/macos/Sources/FoldForge/Models/WorkflowModels.swift`,
  `gui/macos/Tests/FoldForgeTests/WorkflowModelTests.swift`

Implementation steps:

1. Keep build workflow step navigation stable while gating future build
   controls in the main pane until the current step is complete.
2. Remove automatic candidate selection after sequence search; searched
   candidates are suggestions until the user selects one per search term.
3. Render the build workflow progressively in the main pane: description,
   search action, per-term candidate boxes, FoldSpec name, assembly/linker
   controls, and build action.
4. Hide FoldSpec name and assembly/linker controls until all searched terms have
   explicit selections.
5. Export the AlphaFold Server handoff JSON automatically to the user's
   Downloads folder. FoldSpec and other JSON files may be user-selected or
   downloadable, but the automatic handoff download should be the
   `.afserver.json` file.
6. Keep the macOS dev app from reading the checkout in `~/Documents` at runtime.
   The build script should stage a minimal Python CLI runtime under
   `~/Library/Caches/FoldForge/dev-runtime`, point `repo-root.txt` there, and
   let the GUI run CLI commands without requiring Documents-folder permission.

Risks:

- The GUI must stay a thin shell over existing CLI commands; progressive UI
  gating should not reimplement resolver, builder, or exporter logic.
- Live resolver behavior depends on network/database availability, so tests
  should verify state transitions with mocked CLI output.
- The staged runtime is a development convenience, not distribution packaging;
  it must avoid committing generated runtime artifacts and must not print or
  expose local `.env` secret values.

Verification:

- Manual GUI run using `Esat-6 fusion to QB coat protein`
- `swift test --package-path gui/macos`
- `./script/build_and_run.sh --verify`
- `uv run pytest`
- `uv run ruff check .`
- `uv run ruff format --check .`
- `uv run mypy src`

### Stable Step Sidebar With Progressive Detail

Objective: make each workflow submenu a stable map while keeping the actual
work surface sequential. Users should always see every step in the middle
sidebar, but the right-hand pane should only expose a step's controls after the
required prior input or artifact exists.

Affected files:

- Swift workflow state and gating:
  `gui/macos/Sources/FoldForge/Stores/WorkbenchModel.swift`
- Swift workflow layout:
  `gui/macos/Sources/FoldForge/Views/SidebarView.swift`,
  `gui/macos/Sources/FoldForge/Views/WorkflowView.swift`
- Swift workflow tests:
  `gui/macos/Tests/FoldForgeTests/WorkflowModelTests.swift`

Implementation steps:

1. Change the step sidebar to render `workflow.steps` directly so all submenu
   items are visible from the beginning.
2. Replace sidebar gating with a separate content-availability rule on the
   workflow model.
3. Show a short prerequisite card in the main pane when a user clicks ahead
   before starting the prior step, with a button back to the needed step.
4. Keep the existing progressive Build from Plain English sections in the main
   pane, so search results, candidate selection, FoldSpec naming, assembly, and
   linker controls still appear below the completed prior work.
5. Track generated AlphaFold Server upload JSON paths after export/prepare so
   the manual submit step opens only after the upload file is known.
6. Expand Build from Plain English to five visible submenu steps: describe,
   search, pick proteins, configure FoldSpec, and build FoldSpec.
7. Render completed submenu rows in secondary grey and unfinished rows in the
   normal primary foreground so the sidebar reads as both a map and progress
   indicator.
8. Replace the post-build destination alert with a sixth Build step that offers
   next actions: continue in another left-sidebar workflow, prepare manual
   AlphaFold Server upload instructions, and open AlphaFold Server in the
   macOS default browser.

Risks:

- The sidebar must not imply that future actions are runnable yet; blocked
  detail panes should explain the missing prerequisite without hiding the
  overall workflow map.
- Gating must stay UI-only and avoid moving validation, export, resolver, or
  submit logic into Swift views.

Verification:

- `swift test --package-path gui/macos`
- `./script/build_and_run.sh --verify`
- `uv run pytest`
- `uv run ruff check .`
- `uv run ruff format --check .`
- `uv run mypy src`

## Audit Triage Maintenance Slice

Objective: address confirmed local defects from the code audit while filtering
out suggestions that would add churn, duplicate existing behavior, or disrupt
the working AlphaFold Server browser executor paths.

Affected files:

- Version and CLI metadata: `src/foldfoundry/__init__.py`,
  `src/foldfoundry/cli.py`, `pyproject.toml`
- Export and I/O helpers: `src/foldfoundry/io/json_io.py`,
  `src/foldfoundry/backends/alphafold3.py`,
  `src/foldfoundry/backends/alphafold_server.py`,
  `src/foldfoundry/browser/carbonyl.py`
- AF3 dry-run and parser code: `src/foldfoundry/runners/alphafold3.py`,
  `src/foldfoundry/results/alphafold3.py`,
  `src/foldfoundry/results/models.py`
- Tests, docs, and CI: targeted tests under `tests/`, `README.md`,
  `.github/workflows/ci.yml`

Implementation steps:

1. Single-source package version display from installed metadata with a safe
   source-checkout fallback, and expose `foldfoundry --version`.
2. Resolve AF3 dry-run run directories before embedding them in shell-rendered
   Docker volume flags, and compare CLI/YAML output directories after resolving
   path spelling.
3. Preserve field/file context in AF3 parser errors, use deterministic TSV
   rendering through `csv.writer`, and apply low-risk dataclass cleanup.
4. Extract shared JSON file writing for backend exports and browser metadata
   without changing the generated payload schemas.
5. Add CLI path validation and documentation/CI updates where they reflect
   existing behavior and current supported Python versions.

Risks:

- Typer path validation changes some missing-file errors from FoldFoundry's
  YAML loader to Click/Typer before command execution.
- Resolved run directories make CLI output absolute in default/YAML cases, so
  tests must assert behavior rather than relying on relative cwd spelling.
- Carbonyl process-output capture should not redirect the terminal browser UI;
  keep that suggestion out unless a capture approach preserves interactivity.

Verification:

- `uv run pytest`
- `uv run ruff check .`
- `uv run ruff format --check .`
- `uv run mypy src`

## Ganymede 2 SLURM Runner Slice

Objective: turn the Ganymede 2 HPC workflow notes into a prepare/review/submit
workflow for AlphaFold 3 and later local/HPC predictors, while keeping
`FoldSpec` validation and backend export as the source of truth.

This slice is informed by the Ganymede 2 Spring 2026 orientation material:

1. Users prepare files on the login node, but real work runs on compute nodes
   through SLURM.
2. Jobs are submitted to partitions such as condo partitions, `cpu-preempt`, or
   `gpu-preempt`, with explicit resource requests for nodes, CPUs per node,
   memory, wall time, GPUs, and optionally requeue behavior.
3. Heavy job I/O should use `~/scratch`: copy data in at the start, read/write
   during the job, copy results back to `~` or `/groups/<pi-name>`, then clean
   scratch artifacts.
4. Group directories under `/groups/<pi-name>` are the right place for shared
   software, large datasets, model weights, and results that should persist.
5. Software setup normally happens through environment modules, Miniconda, and
   containers such as Apptainer; runner output should render those setup steps
   explicitly.
6. Operational commands are SLURM-native: `sbatch` to submit, `squeue --me` to
   inspect, `scancel <jobid>` to cancel, and `salloc`/`srun` for interactive
   allocation when needed.

Affected files:

- HPC profiles, bundle preparation, SLURM rendering, and transport:
  `src/foldfoundry/hpc/`
- Backend export handoff: `src/foldfoundry/backends/alphafold3.py`
- CLI: `src/foldfoundry/cli.py`
- Swift GUI workflow shell: `gui/macos/`
- Examples and fixtures: `examples/`, `tests/fixtures/`, `tests/snapshots/`
- Documentation: `README.md`, `PLANS.md`, `AGENTS.md`

Implementation steps:

1. Add typed G2 HPC profiles loaded from `~/.foldforge/hpc-profiles.yaml`, with
   `FOLDFORGE_HPC_PROFILE_PATH` override and shipped examples for
   `coskunuzer-h100`, `rotea-h100`, and `gpu-preempt-h100`.
2. Add `foldforge hpc prepare JOB.yaml --backend alphafold3 --profile PROFILE
   --out-dir runs/<job>/g2`, which validates the `FoldSpec`, writes AF3
   `input.json`, renders `job.sbatch`, and records hashes in `manifest.sha256`
   and `slurm_plan.json` without touching G2.
3. Add `foldforge hpc doctor --profile PROFILE` as the only prerequisite check
   that SSHes to G2. It checks scheduler commands, Apptainer, remote paths,
   quota commands, `sinfo`, `scontrol show partition`, partition time, account
   hints, and GPU type warnings.
4. Add explicit remote actions that take reviewed artifacts only:
   `foldforge hpc submit slurm_plan.json [--resubmit]`, `status`, `fetch`, and
   `cancel`. Submit verifies hashes, refuses duplicate submission by default,
   rsyncs the bundle, and calls `sbatch --parsable`.
5. Render the batch script with validated-only `#SBATCH` scalars, persistent
   `/groups/<pi-name>/foldforge/runs/<job>/logs` output/error paths,
   `~/scratch` copy-in/run/copy-out/cleanup, Apptainer `--nv`, and read-only
   model/database binds.
6. Add the thin Swift "Submit to G2" workflow over the same CLI commands:
   Choose FoldSpec, Validate, Prepare Bundle, Connect to Ganymede2, Doctor,
   Review Bundle, Submit, Status, Fetch, Summarize. The connect step opens a
   real terminal-backed SSH session so SSH, not FoldForge, handles password
   prompts and can establish a short-lived ControlMaster connection with a
   short hashed `ControlPath` such as `~/.foldforge/ssh/cm-%C`.
7. Add deterministic tests for profile validation, injection rejection, manifest
   verification, duplicate submit refusal, `sbatch --parsable`, `squeue` to
   `sacct` fallback, additive fetch, cancel, doctor parsing, script rendering,
   and the GUI command/review path.

Risks:

- G2 partition names, GPUs, module names, and time limits can change, so the
  runner must treat them as profile data rather than hard-coded product rules.
- Preemptible partitions may stop jobs when condo owners submit work; profiles
  require explicit acknowledgement and default `requeue: false`.
- Model/database paths can contain sensitive or site-specific storage details;
  they should be read from local config or the user-supplied run profile and not
  committed as examples with real lab paths.
- Password-based SSH must stay inside SSH itself. FoldForge may ask for username
  and host and open a terminal session, but it must not collect, store, pass, or
  log passwords.
- AlphaFold 3 may require Apptainer-specific container flags on G2; Docker-style
  local commands should not be copied blindly into SLURM scripts.

Verification:

- `uv run pytest tests/test_hpc.py tests/test_cli.py`
- `uv run pytest`
- `uv run ruff check .`
- `uv run ruff format --check .`
- `uv run mypy src`
- `swift test --package-path gui/macos`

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
   menu: prepare AlphaFold Server upload JSON, export AlphaFold Server JSON,
   export AlphaFold 3 JSON, preview again, return to main menu, or exit.
2. Add shared default-path helpers so prompt text and actual export paths stay
   consistent. A build file named `qbeta_zher2.foldspec.json` should default to
   `~/Downloads/qbeta_zher2.afserver.json` for AlphaFold Server handoff and
   `qbeta_zher2.af3.json` next to the FoldSpec for AlphaFold 3.
3. Keep the guided menu thin by calling existing core helpers:
   `write_alphafold_server_json`, `write_af3_json`, `prepare_manual_submit_session`,
   and `_print_submit_session`.
4. Keep AlphaFold Server submission as a manual browser handoff: FoldForge writes
   Upload JSON and instructions, and the user uploads/reviews/submits in their
   own browser.
5. Add tests for default path generation and the guided post-build next actions.
6. Make the standalone sequence-resolution TUI detect structure descriptions,
   then offer to resolve inferred molecule names separately or continue into a
   guided build instead of searching the whole description as one sequence.
7. Keep `./run-app` pointed at the current source checkout by default so local
   workflow fixes are not hidden behind a stale `dist/foldforge`; use
   `FOLDFORGE_USE_DIST=1` only for explicit packaged-executable checks.

Risks:

- Live AlphaFold Server submission remains remote and quota-sensitive; tests
  stop at local JSON generation and keep real network/browser work out of CI.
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

## Manual Submit Handoff

Chrome/Playwright submit automation proved too brittle against real Google login
and Chrome profile behavior. The user-facing `submit` and `submit-json` commands
now stop at a manual AlphaFold Server handoff: they write or copy the official
Upload JSON, print the absolute file path, and show browser instructions.

Implementation steps:

1. Keep `FoldSpec` validation and AlphaFold Server JSON generation unchanged.
2. Make `submit` and `submit-json` prepare local artifacts only, even without
   `--dry-run`.
3. Accept older browser automation flags for script compatibility, but warn that
   they are ignored in manual submit mode.
4. Do not open Chrome, attach CDP, upload, click submit, poll, or download
   results from the user-facing submit commands.
5. Leave lower-level browser automation code available for explicit future
   experiments, but keep guided workflows and normal CLI paths manual.

Risks:

- Users must do the final upload/review/submit steps themselves in AlphaFold
  Server.
- Old scripts that expected automation will now stop after JSON preparation.

Verification:

- `uv run pytest`
- `uv run ruff check .`
- `uv run ruff format --check .`
- `uv run mypy src`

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
3. Add `foldfoundry server JOB.yaml [--out alphafold_server.json] [--open]`,
   defaulting the server-bound JSON to `~/Downloads/<job>.afserver.json`.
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

Add `foldfoundry submit JOB.yaml` as a separate, explicit manual handoff command
for users who want FoldForge to prepare an AlphaFold Server Upload JSON directory
and then finish upload/review/submission themselves in a normal browser.

Implementation steps:

1. Reuse `src/foldfoundry/browser/submit.py` session preparation for local
   `alphafold_server.json` and event logging.
2. Add `foldfoundry submit JOB.yaml [--out-dir PATH] [--dry-run] [--force]`,
   defaulting the server-bound JSON to `~/Downloads/<job>.afserver.json`.
3. Accept old browser automation flags for compatibility but warn that they are
   ignored in manual submit mode.
4. Never automate login, interact with Google sign-in controls, call hidden
   AlphaFold Server APIs, bypass quotas, upload, submit, poll, or download from
   user-facing submit commands.
5. Add unit and CLI tests that prove no browser launcher or automation path is
   invoked.

Risks:

- Users still need to perform the browser upload and submit steps manually.
- Live jobs may take much longer than unit tests can cover, so automated
  verification stops at local JSON preparation while docs require a manual
  network acceptance pass.

## Browser Automation Holding Pattern

The lower-level Chrome/Carbonyl automation code remains in the repository for
future explicit experiments and historical test coverage, but it is no longer
the normal user-facing submit path. Guided workflows and `submit` / `submit-json`
commands produce a local Upload JSON and manual browser instructions.

Rules:

1. Chrome login remains manual and outside FoldForge.
2. User-facing submit commands must not launch Chrome, Carbonyl, Playwright, CDP,
   upload, click submit, poll, or download results.
3. Lower-level browser automation can only be reintroduced behind a new explicit
   opt-in surface after it has a reliable end-to-end validation story.

Affected files:

- `src/foldfoundry/browser/submit.py` — still owns submit session artifact
  preparation and lower-level automation primitives.
- `src/foldfoundry/cli.py` — user-facing submit commands stop after manual
  Upload JSON instructions.
- `tests/test_cli.py` — submit assertions check manual handoff behavior.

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
5. Keep AlphaFold Server submission as a manual handoff; tests use submit
   preparation and never launch a live browser.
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
