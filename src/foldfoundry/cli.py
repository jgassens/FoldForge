"""FoldFoundry command-line interface."""

import json
import re
import shlex
import stat
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, NoReturn, cast

import typer
from pydantic import ValidationError
from rich.console import Console

from foldfoundry import __version__
from foldfoundry.backends.alphafold3 import write_af3_json
from foldfoundry.backends.alphafold_server import (
    ALPHAFOLD_SERVER_URL,
    write_alphafold_server_json,
)
from foldfoundry.browser.carbonyl import (
    build_carbonyl_command,
    find_carbonyl_executable,
    launch_carbonyl_session,
    prepare_carbonyl_session,
)
from foldfoundry.browser.chrome import (
    CHROME_BROWSER_NAME,
    open_url_in_chrome,
)
from foldfoundry.browser.submit import (
    DEFAULT_CDP_PORT,
    DEFAULT_SUBMIT_TIMEOUT_HOURS,
    SubmitSession,
    default_manual_upload_dir,
    prepare_manual_submit_json_session,
    prepare_manual_submit_session,
)
from foldfoundry.builder import (
    AssemblyMode,
    BuilderSequence,
    build_fold_spec,
    build_mixed_fold_spec,
    format_preview,
    infer_sequence_queries,
)
from foldfoundry.cli_modules import build_modules_app, create_module_host
from foldfoundry.config import (
    NCBI_EMAIL_NAMES,
    local_config_value,
    provider_api_key,
    provider_model,
    provider_setup_message,
)
from foldfoundry.errors import (
    BrowserLaunchError,
    ExportError,
    ResultParseError,
    StructureError,
    YamlLoadError,
    format_validation_errors,
)
from foldfoundry.hpc import (
    HpcCommandError,
    KeychainPasswordAuth,
    build_ssh_connect_command,
    cancel_submission,
    connect_profile,
    doctor_profile,
    fetch_submission,
    load_hpc_profiles,
    prepare_hpc_bundle,
    profile_snapshot_yaml,
    status_submission,
    submit_plan,
)
from foldfoundry.io.fasta import FastaRecord, parse_inline_sequence, read_fasta
from foldfoundry.io.foldspec import load_fold_spec_document, write_fold_spec_json
from foldfoundry.io.json_io import write_json
from foldfoundry.models import FoldSpec
from foldfoundry.parsing.adapters import (
    DEFAULT_DEEPSEEK_MODEL,
    DEFAULT_OPENAI_MODEL,
    DeepSeekParserAdapter,
    GPTNanoParserAdapter,
    MockParserAdapter,
    ParserModelAdapter,
)
from foldfoundry.parsing.benchmark import run_benchmark
from foldfoundry.resolvers import (
    LocalSequenceRegistry,
    MultiSourceResolver,
    ResolvedSequenceCandidate,
    ResolverConfigError,
    default_registry_path,
)
from foldfoundry.resolvers.mock import auto_candidate_sequence, mock_resolvers
from foldfoundry.resolvers.multi import DEFAULT_SOURCE_ORDER, parse_source_list
from foldfoundry.results.alphafold3 import format_af3_summary, parse_af3_results
from foldfoundry.runners.alphafold3 import prepare_af3_dry_run
from foldfoundry.structures import inspect_structure
from foldfoundry.structures.models import SymmetryInspectionReport
from foldfoundry.vault.detect import detect_login_forms, format_login_candidates

app = typer.Typer(
    help="FoldForge prepares validated structure-prediction job inputs.",
    no_args_is_help=True,
)
vault_app = typer.Typer(help="Inspect local login helper behavior.")
registry_app = typer.Typer(help="Manage local/private protein sequences.")
hpc_app = typer.Typer(help="Prepare, review, and submit G2 HPC bundles.")
symmetry_app = typer.Typer(help="Inspect structure symmetry and packing metadata.")
app.add_typer(vault_app, name="vault")
app.add_typer(registry_app, name="registry")
app.add_typer(hpc_app, name="hpc")

PASSWORD_AUTH_WARNING = (
    "TESTING ONLY: allow SSH password auth through macOS Keychain/SSH_ASKPASS. "
    "FoldForge does not read or print the password."
)
app.add_typer(symmetry_app, name="symmetry")
module_host = create_module_host(app)
app.add_typer(build_modules_app(module_host), name="modules")
console = Console(soft_wrap=True)
err_console = Console(stderr=True, soft_wrap=True)

DEV_CLI_COMMAND = "uv run foldfoundry"
OPEN_CANDIDATE_IN_CHROME = "__open_candidate_in_chrome__"
SKIP_SEQUENCE_CANDIDATE = "__skip_sequence_candidate__"
DEFAULT_SUBMIT_BROWSER = CHROME_BROWSER_NAME
RESOLVE_INFERRED_TERMS = "__resolve_inferred_terms__"
RESOLVE_EXACT_TEXT = "__resolve_exact_text__"
RESOLVE_START_BUILD = "__resolve_start_build__"
ACTION_BUILD = "build"
ACTION_RESOLVE = "resolve"
ACTION_BENCHMARK = "benchmark"
ACTION_PREVIEW = "preview"
ACTION_EXPORT = "export"
ACTION_HELP_SUBMIT = "help_submit"
ACTION_EXIT = "exit"
POST_BUILD_SUBMIT_SERVER = "__post_build_submit_server__"
POST_BUILD_EXPORT_SERVER = "__post_build_export_server__"
POST_BUILD_EXPORT_AF3 = "__post_build_export_af3__"
POST_BUILD_PREVIEW = "__post_build_preview__"
POST_BUILD_MAIN_MENU = "__post_build_main_menu__"
POST_BUILD_EXIT = "__post_build_exit__"
HELP_ASSEMBLY = "__help_assembly__"
HELP_LINKER = "__help_linker__"
HELP_EXPORT_BACKEND = "__help_export_backend__"
PROVIDERS_REQUIRE_LIVE_MESSAGE = (
    "Provider selection requested real providers, but real provider calls require --live. "
    "Use --mock for mock benchmarking."
)


def _version_callback(value: bool | None) -> None:
    if value:
        typer.echo(f"foldfoundry {__version__}")
        raise typer.Exit()


@app.callback()
def root_callback(
    version: Annotated[
        bool | None,
        typer.Option(
            "--version",
            callback=_version_callback,
            is_eager=True,
            help="Show the FoldFoundry version and exit.",
        ),
    ] = None,
) -> None:
    """FoldForge command group."""


@dataclass(frozen=True, slots=True)
class HiddenPthDiagnostic:
    """Diagnostic information for one hidden .pth file."""

    path: Path
    related_to_project: bool
    repairable: bool
    reason: str


def _execute_prompt(
    prompt_factory: Any,
    *,
    message: str,
    instruction: str | None = None,
    long_instruction: str | None = None,
    **kwargs: Any,
) -> Any:
    options: dict[str, Any] = {"message": message, **kwargs}
    if instruction is not None:
        options["instruction"] = instruction
    if long_instruction is not None:
        options["long_instruction"] = long_instruction
    try:
        prompt = prompt_factory(**options)
    except TypeError:
        options.pop("instruction", None)
        options.pop("long_instruction", None)
        prompt = prompt_factory(**options)
    return prompt.execute()


def _prompt_text(
    inquirer: Any,
    *,
    message: str,
    default: str | None = None,
    instruction: str | None = None,
    long_instruction: str | None = None,
) -> str:
    kwargs: dict[str, Any] = {}
    if default is not None:
        kwargs["default"] = default
    return cast(
        str,
        _execute_prompt(
            inquirer.text,
            message=message,
            instruction=instruction,
            long_instruction=long_instruction,
            **kwargs,
        ),
    )


def _prompt_confirm(
    inquirer: Any,
    *,
    message: str,
    default: bool,
    instruction: str | None = None,
    long_instruction: str | None = None,
) -> bool:
    return cast(
        bool,
        _execute_prompt(
            inquirer.confirm,
            message=message,
            default=default,
            instruction=instruction,
            long_instruction=long_instruction,
        ),
    )


def _prompt_select(
    inquirer: Any,
    *,
    message: str,
    choices: list[Any],
    default: Any | None = None,
    instruction: str | None = None,
    long_instruction: str | None = None,
) -> Any:
    kwargs: dict[str, Any] = {"choices": choices}
    if default is not None:
        kwargs["default"] = default
    return _execute_prompt(
        inquirer.select,
        message=message,
        instruction=instruction,
        long_instruction=long_instruction,
        **kwargs,
    )


def _prompt_checkbox(
    inquirer: Any,
    *,
    message: str,
    choices: list[Any],
    default: list[Any],
    instruction: str | None = None,
    long_instruction: str | None = None,
) -> list[Any]:
    return cast(
        list[Any],
        _execute_prompt(
            inquirer.checkbox,
            message=message,
            choices=choices,
            default=default,
            instruction=instruction,
            long_instruction=long_instruction,
        ),
    )


def _print_interactive_help(topic: str) -> None:
    if topic == HELP_ASSEMBLY:
        console.print(
            "Assembly modes:\n"
            "auto lets FoldFoundry infer the safest layout from the request.\n"
            "separate_chains models each sequence as its own chain.\n"
            "fusion concatenates sequences into one chain and requires an explicit linker."
        )
        return
    if topic == HELP_LINKER:
        console.print(
            "Fusion linkers:\n"
            "GGGGSx3 expands to GGGGSGGGGSGGGGS and is a common flexible linker.\n"
            "Custom linker lets you type a repeat pattern or exact amino-acid sequence.\n"
            "No linker directly joins the neighboring sequences."
        )
        return
    if topic == HELP_EXPORT_BACKEND:
        console.print(
            "Export backends:\n"
            "AlphaFold Server JSON is for manual upload or the explicit submit helper.\n"
            "AlphaFold 3 JSON is the local AF3 input format generated from the same FoldSpec.\n"
            "Export writes files only; it does not submit jobs or call remote services."
        )
        return
    if topic == ACTION_HELP_SUBMIT:
        console.print(
            "Browser and submit boundaries:\n"
            "Guided AlphaFold Server submission is a manual browser handoff.\n"
            "submit writes the Upload JSON, prints the absolute path, and stops before "
            "any browser launch, upload, click, poll, or download.\n"
            "The legacy browser command is Carbonyl-only debug plumbing and is not the "
            "recommended workflow.\n"
            "FoldForge never logs in secretly and never sends sequences remotely without an "
            "explicit live/server/provider action."
        )


@app.command("validate")
def validate_command(
    job: Annotated[
        Path,
        typer.Argument(
            exists=True,
            file_okay=True,
            dir_okay=False,
            readable=True,
            help="Path to a FoldSpec YAML file.",
        ),
    ],
) -> None:
    """Validate a FoldSpec YAML file."""
    spec = _load_or_exit(job)
    console.print(f"OK: {job} is a valid FoldForge FoldSpec for {spec.backend}.")


@app.command("doctor")
def doctor_command(
    project_root: Annotated[
        Path,
        typer.Option("--project-root", help="Project root containing the local .venv."),
    ] = Path(),
    fix: Annotated[
        bool,
        typer.Option(
            "--fix",
            help="Repair only hidden .pth files associated with this FoldFoundry editable install.",
        ),
    ] = False,
) -> None:
    """Check the local developer environment for known setup traps."""
    diagnostics = inspect_hidden_pth_files(project_root)
    if not diagnostics:
        console.print("OK: no hidden .pth files found in the local developer environment.")
        console.print(f"Local dev command: {DEV_CLI_COMMAND} --help")
        return

    err_console.print("doctor: hidden .pth files detected.")
    err_console.print("Python skips hidden .pth files on macOS, which can break editable installs.")
    for diagnostic in diagnostics:
        relation = "FoldFoundry-related" if diagnostic.related_to_project else "unrelated"
        repair_state = "repairable" if diagnostic.repairable else "not repairable"
        err_console.print(
            f"  relation={relation}; repair={repair_state}; {diagnostic.path} - {diagnostic.reason}"
        )

    if not fix:
        err_console.print(
            "Run doctor --fix to repair only FoldFoundry-related editable .pth files."
        )
        err_console.print(f"Local dev command: {DEV_CLI_COMMAND} --help")
        raise typer.Exit(1)

    skipped_unrelated = [
        diagnostic for diagnostic in diagnostics if not diagnostic.related_to_project
    ]
    for diagnostic in skipped_unrelated:
        err_console.print(f"skipped unrelated hidden .pth: {diagnostic.path}")

    repairable = [diagnostic for diagnostic in diagnostics if diagnostic.repairable]
    if not repairable:
        related = [diagnostic for diagnostic in diagnostics if diagnostic.related_to_project]
        if related:
            err_console.print(
                "doctor --fix: no FoldFoundry-related hidden .pth files were repairable."
            )
            raise typer.Exit(1)
        console.print("OK: no FoldFoundry-related hidden .pth files need repair.")
        return

    repair_failed = False
    for diagnostic in repairable:
        try:
            clear_hidden_pth_flag(diagnostic.path)
        except (OSError, subprocess.CalledProcessError) as exc:
            repair_failed = True
            err_console.print(f"failed to repair hidden .pth {diagnostic.path}: {exc}")
        else:
            console.print(f"repaired hidden FoldFoundry .pth: {diagnostic.path}")

    if repair_failed:
        raise typer.Exit(1)

    console.print("OK: repaired FoldFoundry-related hidden .pth files.")


@hpc_app.command("list-profiles")
def hpc_list_profiles_command() -> None:
    """List configured and shipped FoldForge HPC profiles."""
    profiles = _hpc_profiles_or_exit().profiles
    for name in sorted(profiles):
        profile = profiles[name]
        warning = ""
        if profile.gpu_vram_warning is not None:
            warning = f" [yellow]warning:[/] {profile.gpu_vram_warning}"
        console.print(
            f"{name}\tpartition={profile.partition}\tgres={profile.gres}\tssh={profile.resolved_ssh_target}{warning}"
        )


@hpc_app.command("inspect")
def hpc_inspect_command(
    profile_name: Annotated[str, typer.Argument(help="HPC profile name to inspect.")],
) -> None:
    """Print the redacted YAML snapshot for one HPC profile."""
    profile = _hpc_profile_or_exit(profile_name)
    console.print(profile_snapshot_yaml(profile).rstrip())


@hpc_app.command("prepare")
def hpc_prepare_command(
    job: Annotated[
        Path,
        typer.Argument(
            exists=True,
            file_okay=True,
            dir_okay=False,
            readable=True,
            help="Path to a FoldSpec YAML or JSON file.",
        ),
    ],
    backend: Annotated[
        str,
        typer.Option("--backend", help="HPC backend to prepare."),
    ] = "alphafold3",
    profile_name: Annotated[
        str,
        typer.Option("--profile", help="HPC profile name from ~/.foldforge/hpc-profiles.yaml."),
    ] = "ganymede2",
    out_dir: Annotated[
        Path | None,
        typer.Option("--out-dir", help="Local review bundle directory."),
    ] = None,
    force: Annotated[
        bool,
        typer.Option("--force", help="Overwrite existing generated bundle files."),
    ] = False,
) -> None:
    """Prepare a local hashed G2 review bundle without touching the cluster."""
    spec = _load_or_exit(job)
    profile = _hpc_profile_or_exit(profile_name)
    target_dir = out_dir or Path("runs") / _hpc_job_dir_name(spec.name) / "g2"
    try:
        bundle = prepare_hpc_bundle(
            spec,
            source_job=job,
            profile_name=profile_name,
            profile=profile,
            output_dir=target_dir,
            backend=backend,
            force=force,
        )
    except (ExportError, ValidationError) as exc:
        _exit_export_error(str(exc))
    console.print(f"OK: prepared FoldForge G2 bundle in {bundle.bundle_dir}.")
    console.print(f"Plan: {bundle.plan_json}")
    console.print(f"Manifest: {bundle.manifest}")
    if "preempt" in profile.partition:
        console.print(
            "[yellow]Preempt warning:[/] this partition can kill jobs when owner workloads arrive. "
            "Review partial-output behavior before submitting."
        )


@hpc_app.command("doctor")
def hpc_doctor_command(
    profile_name: Annotated[
        str,
        typer.Option("--profile", help="HPC profile name from ~/.foldforge/hpc-profiles.yaml."),
    ] = "ganymede2",
    gpu_probe: Annotated[
        bool,
        typer.Option(
            "--gpu-probe",
            help="Also run a short srun/apptainer nvidia-smi probe on the requested partition.",
        ),
    ] = False,
    allow_password_auth_for_testing: Annotated[
        bool,
        typer.Option("--allow-password-auth-for-testing", help=PASSWORD_AUTH_WARNING),
    ] = False,
    keychain_service: Annotated[
        str,
        typer.Option("--keychain-service", help="macOS Keychain service for test SSH auth."),
    ] = "foldforge-g2-ssh",
    keychain_account: Annotated[
        str | None,
        typer.Option("--keychain-account", help="macOS Keychain account for test SSH auth."),
    ] = None,
) -> None:
    """SSH to G2 and verify operational prerequisites for a profile."""
    profile = _hpc_profile_or_exit(profile_name)
    try:
        profile.require_concrete_paths()
        password_auth = _hpc_testing_password_auth_or_exit(
            allow_password_auth_for_testing,
            keychain_service=keychain_service,
            keychain_account=keychain_account,
            profile=profile,
        )
        result = doctor_profile(profile, gpu_probe=gpu_probe, password_auth=password_auth)
    except (ExportError, ValidationError) as exc:
        _exit_export_error(str(exc))
    for check in result.checks:
        state = "OK" if check.ok else "FAIL"
        console.print(f"{state}: {check.name} - {check.detail or '(no output)'}")
    for warning in result.warnings:
        err_console.print(f"warning: {warning}")
    if not result.ok:
        raise typer.Exit(1)
    console.print("OK: G2 profile doctor completed.")


@hpc_app.command("connect")
def hpc_connect_command(
    profile_name: Annotated[
        str,
        typer.Option("--profile", help="HPC profile name from ~/.foldforge/hpc-profiles.yaml."),
    ] = "ganymede2",
    user: Annotated[
        str | None,
        typer.Option("--user", help="SSH username to use instead of the profile target."),
    ] = None,
    host: Annotated[
        str | None,
        typer.Option("--host", help="SSH host to use instead of the profile target."),
    ] = None,
    target: Annotated[
        str | None,
        typer.Option(
            "--target",
            help="Explicit SSH target, for example user@ganymede2.utdallas.edu.",
        ),
    ] = None,
) -> None:
    """Open an interactive SSH bootstrap session without storing passwords."""
    profile = _hpc_profile_or_exit(profile_name)
    updates: dict[str, str | None] = {}
    if target:
        updates["ssh_target"] = target
        updates["ssh_alias"] = None
        updates["ssh_user"] = None
        updates["ssh_host"] = None
    if user or host:
        if not user or not host:
            _exit_export_error("--user and --host must be provided together")
        updates["ssh_user"] = user
        updates["ssh_host"] = host
        updates["ssh_alias"] = None
    try:
        profile = type(profile).model_validate({**profile.model_dump(), **updates})
        command = build_ssh_connect_command(profile)
        console.print(
            "Opening SSH through your terminal. FoldForge will not read or store passwords."
        )
        console.print("Command: " + " ".join(shlex.quote(part) for part in command))
        result = connect_profile(profile)
    except (ExportError, ValidationError) as exc:
        _exit_export_error(str(exc))
    if result.returncode != 0:
        raise typer.Exit(result.returncode)
    console.print("OK: SSH bootstrap command completed.")


@hpc_app.command("submit")
def hpc_submit_command(
    plan_path: Annotated[
        Path,
        typer.Argument(
            exists=True,
            file_okay=True,
            dir_okay=False,
            readable=True,
            help="Path to a prepared slurm_plan.json.",
        ),
    ],
    resubmit: Annotated[
        bool,
        typer.Option("--resubmit", help="Allow submitting a bundle that already has a job id."),
    ] = False,
    allow_password_auth_for_testing: Annotated[
        bool,
        typer.Option("--allow-password-auth-for-testing", help=PASSWORD_AUTH_WARNING),
    ] = False,
    keychain_service: Annotated[
        str,
        typer.Option("--keychain-service", help="macOS Keychain service for test SSH auth."),
    ] = "foldforge-g2-ssh",
    keychain_account: Annotated[
        str | None,
        typer.Option("--keychain-account", help="macOS Keychain account for test SSH auth."),
    ] = None,
) -> None:
    """Submit an already prepared and reviewed G2 bundle."""
    try:
        password_auth = _hpc_testing_password_auth_or_exit(
            allow_password_auth_for_testing,
            keychain_service=keychain_service,
            keychain_account=keychain_account,
        )
        result = submit_plan(plan_path, resubmit=resubmit, password_auth=password_auth)
    except HpcCommandError as exc:
        _exit_export_error(str(exc))
    console.print(f"OK: submitted SLURM job {result.job_id}.")
    console.print(f"Submission: {result.submission_path}")
    if result.stdout.strip():
        console.print(result.stdout.strip())
    if result.stderr.strip():
        err_console.print(result.stderr.strip())


@hpc_app.command("status")
def hpc_status_command(
    submission_path: Annotated[
        Path,
        typer.Argument(
            exists=True,
            file_okay=True,
            dir_okay=False,
            readable=True,
            help="Path to slurm_submission.json.",
        ),
    ],
    allow_password_auth_for_testing: Annotated[
        bool,
        typer.Option("--allow-password-auth-for-testing", help=PASSWORD_AUTH_WARNING),
    ] = False,
    keychain_service: Annotated[
        str,
        typer.Option("--keychain-service", help="macOS Keychain service for test SSH auth."),
    ] = "foldforge-g2-ssh",
    keychain_account: Annotated[
        str | None,
        typer.Option("--keychain-account", help="macOS Keychain account for test SSH auth."),
    ] = None,
) -> None:
    """Show live queue status, falling back to SLURM accounting."""
    try:
        password_auth = _hpc_testing_password_auth_or_exit(
            allow_password_auth_for_testing,
            keychain_service=keychain_service,
            keychain_account=keychain_account,
        )
        result = status_submission(submission_path, password_auth=password_auth)
    except HpcCommandError as exc:
        _exit_export_error(str(exc))
    console.print(f"{result.source}:")
    console.print(result.output)


@hpc_app.command("fetch")
def hpc_fetch_command(
    submission_path: Annotated[
        Path,
        typer.Argument(
            exists=True,
            file_okay=True,
            dir_okay=False,
            readable=True,
            help="Path to slurm_submission.json.",
        ),
    ],
    out_dir: Annotated[Path, typer.Option("--out-dir", help="Local output directory.")],
    allow_password_auth_for_testing: Annotated[
        bool,
        typer.Option("--allow-password-auth-for-testing", help=PASSWORD_AUTH_WARNING),
    ] = False,
    keychain_service: Annotated[
        str,
        typer.Option("--keychain-service", help="macOS Keychain service for test SSH auth."),
    ] = "foldforge-g2-ssh",
    keychain_account: Annotated[
        str | None,
        typer.Option("--keychain-account", help="macOS Keychain account for test SSH auth."),
    ] = None,
) -> None:
    """Fetch available results incrementally without mirror-delete."""
    try:
        password_auth = _hpc_testing_password_auth_or_exit(
            allow_password_auth_for_testing,
            keychain_service=keychain_service,
            keychain_account=keychain_account,
        )
        result = fetch_submission(
            submission_path,
            output_dir=out_dir,
            password_auth=password_auth,
        )
    except HpcCommandError as exc:
        _exit_export_error(str(exc))
    console.print(f"OK: fetched available outputs into {result.output_dir}.")
    if result.stdout.strip():
        console.print(result.stdout.strip())
    if result.stderr.strip():
        err_console.print(result.stderr.strip())


@hpc_app.command("cancel")
def hpc_cancel_command(
    submission_path: Annotated[
        Path,
        typer.Argument(
            exists=True,
            file_okay=True,
            dir_okay=False,
            readable=True,
            help="Path to slurm_submission.json.",
        ),
    ],
    allow_password_auth_for_testing: Annotated[
        bool,
        typer.Option("--allow-password-auth-for-testing", help=PASSWORD_AUTH_WARNING),
    ] = False,
    keychain_service: Annotated[
        str,
        typer.Option("--keychain-service", help="macOS Keychain service for test SSH auth."),
    ] = "foldforge-g2-ssh",
    keychain_account: Annotated[
        str | None,
        typer.Option("--keychain-account", help="macOS Keychain account for test SSH auth."),
    ] = None,
) -> None:
    """Cancel a submitted SLURM job with scancel and record the result."""
    try:
        password_auth = _hpc_testing_password_auth_or_exit(
            allow_password_auth_for_testing,
            keychain_service=keychain_service,
            keychain_account=keychain_account,
        )
        result = cancel_submission(submission_path, password_auth=password_auth)
    except HpcCommandError as exc:
        _exit_export_error(str(exc))
    console.print("OK: cancellation requested.")
    if result.stdout.strip():
        console.print(result.stdout.strip())
    if result.stderr.strip():
        err_console.print(result.stderr.strip())


@symmetry_app.command("inspect")
def symmetry_inspect_command(
    structure_file: Annotated[
        Path,
        typer.Argument(
            exists=True,
            file_okay=True,
            dir_okay=False,
            readable=True,
            help="Path to a PDB, .cif, or .mmcif structure file.",
        ),
    ],
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Print the machine-readable inspection report as JSON."),
    ] = False,
    out: Annotated[
        Path | None,
        typer.Option("--out", help="Optional JSON report output path."),
    ] = None,
    force: Annotated[
        bool,
        typer.Option("--force", help="Overwrite --out if it exists."),
    ] = False,
) -> None:
    """Inspect biological assembly, NCS, crystal, and deposited-coordinate metadata."""
    try:
        report = inspect_structure(structure_file)
    except StructureError as exc:
        _exit_structure_error(str(exc))

    payload = report.model_dump(mode="json", exclude_none=True)
    if out is not None:
        try:
            write_json(
                payload,
                out,
                force=force,
                sort_keys=True,
                error_label="could not write symmetry report",
            )
        except ExportError as exc:
            _exit_export_error(str(exc))
        console.print(f"OK: wrote symmetry report to {out}.")

    if json_output:
        console.print(json.dumps(payload, indent=2, sort_keys=True))
        return

    _print_symmetry_report_summary(report)


@symmetry_app.command("expand")
def symmetry_expand_command(
    structure_file: Annotated[
        Path,
        typer.Argument(
            exists=True,
            file_okay=True,
            dir_okay=False,
            readable=True,
            help="Path to a PDB, .cif, or .mmcif structure file.",
        ),
    ],
    assembly_id: Annotated[
        str | None,
        typer.Option("--assembly-id", help="Biological assembly ID to expand."),
    ] = None,
    out: Annotated[
        Path,
        typer.Option("--out", help="Output mmCIF path for the expanded biological assembly."),
    ] = Path("engineered_assembly.cif"),
    report_out: Annotated[
        Path | None,
        typer.Option("--report-out", help="Optional JSON summary output path."),
    ] = None,
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Print the machine-readable expansion summary as JSON."),
    ] = False,
    force: Annotated[
        bool,
        typer.Option("--force", help="Overwrite output files if they exist."),
    ] = False,
) -> None:
    """Expand one biological assembly and write a source-frame mmCIF artifact."""
    from foldfoundry.structures.assembly import expand_biological_assembly_file
    from foldfoundry.structures.io import write_atom_records_mmcif

    try:
        atoms, result, coordinate_frame = expand_biological_assembly_file(
            structure_file,
            assembly_id=assembly_id,
        )
        output_path = write_atom_records_mmcif(
            atoms,
            out,
            coordinate_frame=coordinate_frame,
            structure_name=f"foldforge_assembly_{result.assembly_id or '1'}",
            force=force,
        )
    except StructureError as exc:
        _exit_structure_error(str(exc))

    payload = result.model_dump(mode="json", exclude_none=True)
    if report_out is not None:
        try:
            write_json(
                payload,
                report_out,
                force=force,
                sort_keys=True,
                error_label="could not write assembly expansion report",
            )
        except ExportError as exc:
            _exit_export_error(str(exc))
        console.print(f"OK: wrote assembly expansion report to {report_out}.")

    console.print(f"OK: wrote biological assembly to {output_path}.")
    console.print(
        f"Assembly {result.assembly_id or '?'}: "
        f"{result.atom_count} atoms, {result.chain_count} chains, "
        f"{result.operator_count} operator(s)."
    )
    for warning in result.warnings:
        console.print(f"warning: {warning}")
    if json_output:
        console.print(json.dumps(payload, indent=2, sort_keys=True))


@vault_app.command("inspect")
def vault_inspect_command(
    html: Annotated[
        Path,
        typer.Argument(
            exists=True,
            file_okay=True,
            dir_okay=False,
            readable=True,
            help="Local dummy HTML page to inspect.",
        ),
    ],
    url: Annotated[
        str,
        typer.Option("--url", help="URL to use for origin matching in detector output."),
    ] = "https://dummy.test/login",
) -> None:
    """Inspect a local dummy page for login form candidates."""
    try:
        document = html.read_text(encoding="utf-8")
    except OSError as exc:
        _exit_export_error(f"{html}: could not read HTML page: {exc}")

    console.print(format_login_candidates(detect_login_forms(document, url=url)))


@registry_app.command("add")
def registry_add_command(
    name: Annotated[str, typer.Argument(help="Name for the local/private sequence.")],
    fasta: Annotated[
        Path,
        typer.Option(
            "--fasta",
            exists=True,
            file_okay=True,
            dir_okay=False,
            readable=True,
            help="Protein FASTA file to import.",
        ),
    ],
    alias: Annotated[
        list[str] | None,
        typer.Option("--alias", help="Search alias. Repeatable."),
    ] = None,
    tag: Annotated[
        list[str] | None,
        typer.Option("--tag", help="Search tag. Repeatable."),
    ] = None,
    registry: Annotated[
        Path | None,
        typer.Option("--registry", help="Registry JSONL path."),
    ] = None,
    force: Annotated[
        bool,
        typer.Option("--force", help="Replace an existing local sequence with the same ID."),
    ] = False,
) -> None:
    """Add a protein sequence to the local/private registry."""
    try:
        records = read_fasta(fasta)
        if len(records) != 1:
            _exit_validation_error("registry add requires a FASTA file with exactly one record")
        registry_path = registry or default_registry_path()
        record = LocalSequenceRegistry(registry_path).add_fasta(
            name,
            records[0],
            aliases=tuple(alias or ()),
            tags=tuple(tag or ()),
            force=force,
        )
    except (ValueError, YamlLoadError) as exc:
        _exit_export_error(str(exc))
    console.print(f"OK: added {record.id} to {registry_path}.")


@registry_app.command("search")
def registry_search_command(
    query: Annotated[str, typer.Argument(help="Name, alias, tag, or ID to search.")],
    registry: Annotated[
        Path | None,
        typer.Option("--registry", help="Registry JSONL path."),
    ] = None,
    limit: Annotated[int, typer.Option("--limit", help="Maximum local candidate count.")] = 5,
) -> None:
    """Search the local/private sequence registry."""
    if limit < 1:
        _exit_validation_error("limit: must be at least 1")
    registry_path = registry or default_registry_path()
    try:
        candidates = LocalSequenceRegistry(registry_path).search(query, limit=limit)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        _exit_export_error(f"{registry_path}: could not search registry: {exc}")
    if not candidates:
        console.print("No local registry sequence candidates found.")
        return
    _print_candidates(candidates)


@app.command("export")
def export_command(
    job: Annotated[
        Path,
        typer.Argument(
            exists=True,
            file_okay=True,
            dir_okay=False,
            readable=True,
            help="Path to a FoldSpec YAML or JSON file.",
        ),
    ],
    backend: Annotated[str, typer.Option("--backend", help="Backend to export for.")],
    out: Annotated[Path, typer.Option("--out", help="Output JSON file path.")],
    force: Annotated[
        bool,
        typer.Option("--force", help="Overwrite an existing output file."),
    ] = False,
    allow_auto_sequence: Annotated[
        bool,
        typer.Option(
            "--allow-auto-sequence",
            help="Allow unverified auto-found candidate sequences during export.",
        ),
    ] = False,
) -> None:
    """Export a validated FoldSpec to a backend-native input file."""
    spec = _load_or_exit(job)
    if backend == "alphafoldserver":
        try:
            write_alphafold_server_json(
                spec,
                out,
                force=force,
                allow_auto_sequence=allow_auto_sequence,
            )
        except ExportError as exc:
            _exit_export_error(str(exc))
        console.print(f"OK: wrote AlphaFold Server JSON to {out}.")
        return

    if backend != spec.backend:
        _exit_validation_error(
            f"backend: CLI backend {backend!r} does not match YAML backend {spec.backend!r}"
        )

    if backend != "alphafold3":
        _exit_validation_error(f"backend: unsupported backend {backend!r}")

    try:
        write_af3_json(spec, out, force=force)
    except ExportError as exc:
        _exit_export_error(str(exc))

    console.print(f"OK: wrote AlphaFold 3 JSON to {out}.")


@app.command("build")
def build_command(
    request: Annotated[str, typer.Argument(help="Plain-language structure request.")],
    fasta: Annotated[
        list[str] | None,
        typer.Option(
            "--fasta",
            help="Protein FASTA input. Repeatable; supports NAME=path labels.",
        ),
    ] = None,
    sequence: Annotated[
        str | None,
        typer.Option("--sequence", help="Inline amino-acid sequence to include in the job."),
    ] = None,
    clipboard: Annotated[
        bool,
        typer.Option("--clipboard", help="Read one inline sequence from the system clipboard."),
    ] = False,
    mode: Annotated[
        str | None,
        typer.Option("--mode", help="Compatibility alias for --assembly."),
    ] = None,
    assembly: Annotated[
        str,
        typer.Option("--assembly", help="Assembly mode: auto, separate_chains, or fusion."),
    ] = "auto",
    linker: Annotated[
        str | None,
        typer.Option("--linker", help="Fusion linker syntax, for example GGGGSx3."),
    ] = None,
    allow_defaults: Annotated[
        bool,
        typer.Option("--allow-defaults", help="Use safe defaults for missing fusion options."),
    ] = False,
    allow_auto_sequence: Annotated[
        bool,
        typer.Option(
            "--allow-auto-sequence",
            help="Allow unverified auto-found candidate sequences in the builder.",
        ),
    ] = False,
    resolved_candidates: Annotated[
        Path | None,
        typer.Option(
            "--resolved-candidates",
            exists=True,
            file_okay=True,
            dir_okay=False,
            readable=True,
            help="JSON candidate selections previously produced by resolve --json.",
        ),
    ] = None,
    resolve_sequences: Annotated[
        bool,
        typer.Option(
            "--resolve",
            help=(
                "Resolve named sequences from the request and use the top-ranked "
                "candidate for each inferred molecule."
            ),
        ),
    ] = False,
    sources: Annotated[
        str,
        typer.Option("--sources", help="Comma-separated resolver sources for named lookups."),
    ] = ",".join(DEFAULT_SOURCE_ORDER),
    mock: Annotated[
        bool,
        typer.Option("--mock", help="Use deterministic mock resolvers for named lookups."),
    ] = False,
    out: Annotated[
        Path,
        typer.Option("--out", help="Output FoldSpec JSON path."),
    ] = Path("job.foldspec.json"),
    force: Annotated[
        bool,
        typer.Option("--force", help="Overwrite an existing FoldSpec JSON file."),
    ] = False,
) -> None:
    """Build a FoldSpec JSON job from plain language and user sequences."""
    resolved_mode = mode or assembly
    if resolved_mode not in {"auto", "separate", "separate_chains", "fusion"}:
        _exit_validation_error("assembly: must be one of auto, separate_chains, or fusion")
    sequence_inputs = int(bool(fasta)) + int(sequence is not None) + int(clipboard)
    if sequence_inputs and (resolve_sequences or resolved_candidates is not None):
        _exit_validation_error(
            "provide exactly one of --fasta, --sequence, --clipboard, "
            "--resolved-candidates, or --resolve"
        )
    if sequence_inputs:
        records: Sequence[FastaRecord | BuilderSequence] = _sequence_records_or_exit(
            fasta=fasta,
            sequence=sequence,
            clipboard=clipboard,
        )
    elif resolved_candidates is not None:
        records = _read_resolved_candidate_selection_or_exit(resolved_candidates)
    elif resolve_sequences or mock:
        records = _resolve_build_sequences_or_exit(
            request,
            sources=parse_source_list(sources),
            mock=mock,
            allow_auto_sequence=allow_auto_sequence,
        )
    else:
        _exit_validation_error(
            "provide exactly one of --fasta, --sequence, --clipboard, "
            "--resolved-candidates, or --resolve"
        )
    try:
        mixed_plan = _mixed_build_plan(
            request,
            records,
            sources=parse_source_list(sources),
            mock=mock,
            resolved_mode=resolved_mode,
        )
        if mixed_plan is not None:
            fusion_records, separate_records = mixed_plan
            result = build_mixed_fold_spec(
                request,
                fusion_records=fusion_records,
                separate_records=separate_records,
                linker=linker,
                allow_defaults=allow_defaults,
            )
        else:
            result = build_fold_spec(
                request,
                records,
                mode=cast(AssemblyMode, resolved_mode),
                linker=linker,
                allow_defaults=allow_defaults,
            )
        write_fold_spec_json(result.spec, out, force=force)
    except (ValueError, ExportError) as exc:
        _exit_export_error(str(exc))

    for warning in result.warnings:
        err_console.print(f"warning: {warning}")
    console.print(f"OK: wrote FoldSpec JSON to {out}.")


@app.command("benchmark")
def benchmark_command(
    request_file: Annotated[
        Path,
        typer.Argument(
            exists=True,
            file_okay=True,
            dir_okay=False,
            readable=True,
            help="Text file containing the request.",
        ),
    ],
    fasta: Annotated[
        list[str] | None,
        typer.Option("--fasta", help="Protein FASTA input. Repeatable; supports NAME=path."),
    ] = None,
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Print the benchmark record as JSON."),
    ] = False,
    mock: Annotated[
        bool,
        typer.Option("--mock", help="Use deterministic mock adapters instead of provider calls."),
    ] = False,
    live: Annotated[
        bool,
        typer.Option("--live", help="Call real provider APIs after credential preflight."),
    ] = False,
    providers: Annotated[
        str | None,
        typer.Option("--providers", help="Comma-separated providers: deepseek,gpt_nano."),
    ] = None,
    benchmark_log: Annotated[
        Path | None,
        typer.Option("--benchmark-log", help="Benchmark JSONL log path."),
    ] = None,
    include_raw_model_output: Annotated[
        bool,
        typer.Option(
            "--include-raw-model-output",
            help="Include redacted raw model output in benchmark JSONL logs.",
        ),
    ] = False,
) -> None:
    """Benchmark parser adapters on the same structure-building request."""
    if mock and live:
        _exit_benchmark_error("--mock and --live are mutually exclusive")
    if providers is not None and not live and not mock:
        _exit_benchmark_error(PROVIDERS_REQUIRE_LIVE_MESSAGE)
    try:
        request = request_file.read_text(encoding="utf-8").strip()
    except OSError as exc:
        _exit_export_error(f"{request_file}: could not read request file: {exc}")
    if not request:
        _exit_validation_error("request file must not be empty")
    records = _sequence_records_or_exit(fasta=fasta, sequence=None, clipboard=False)
    adapters = _benchmark_adapters(
        providers=providers or "deepseek,gpt_nano",
        mock=mock or not live,
        live=live,
    )
    try:
        result = run_benchmark(
            request,
            records=records,
            adapters=adapters,
            benchmark_log=benchmark_log,
            include_raw_model_output=include_raw_model_output,
        )
    except ValueError as exc:
        _exit_benchmark_error(str(exc))
    payload = result.to_json()
    if json_output:
        console.print(json.dumps(payload, indent=2, sort_keys=True))
        return
    console.print(f"Selected parser: {result.selected}")
    for provider, candidate in result.candidates.items():
        console.print(f"{provider}: score={candidate['score']:.2f} valid={candidate['valid']}")


@app.command("interactive")
def interactive_command() -> None:
    """Open a lightweight terminal menu for common FoldFoundry workflows."""
    try:
        from InquirerPy import inquirer as raw_inquirer
    except ImportError:
        _exit_export_error("interactive mode requires InquirerPy to be installed")

    inquirer: Any = raw_inquirer
    while True:
        action = _prompt_select(
            inquirer,
            message="FoldFoundry: What do you want to do?",
            choices=[
                {"name": "Start from a structure description", "value": ACTION_BUILD},
                {"name": "Find or verify a sequence", "value": ACTION_RESOLVE},
                {"name": "Preview a FoldSpec", "value": ACTION_PREVIEW},
                {"name": "Export for AlphaFold Server or AF3", "value": ACTION_EXPORT},
                {"name": "Benchmark parser models", "value": ACTION_BENCHMARK},
                {
                    "name": "Help: AlphaFold Server submission boundaries",
                    "value": ACTION_HELP_SUBMIT,
                },
                {"name": "Exit", "value": ACTION_EXIT},
            ],
            instruction="Choose a workflow; advanced commands still work through foldfoundry.",
            long_instruction=(
                "The guided menu calls the same validated CLI workflows. It prepares local files "
                "unless you explicitly choose a live provider, browser, or submit command."
            ),
        )
        if action == ACTION_EXIT:
            return
        if action == ACTION_HELP_SUBMIT:
            _print_interactive_help(ACTION_HELP_SUBMIT)
            continue
        if action == ACTION_BUILD:
            if not _interactive_build(inquirer):
                return
            continue
        elif action == ACTION_RESOLVE:
            if not _interactive_resolve(inquirer):
                return
            continue
        elif action == ACTION_BENCHMARK:
            _interactive_benchmark(inquirer)
        elif action == ACTION_PREVIEW:
            _interactive_preview(inquirer)
        elif action == ACTION_EXPORT:
            _interactive_export(inquirer)

        again = _prompt_confirm(
            inquirer,
            message="Back to main menu?",
            default=True,
            instruction="Choose no to leave the guided workflow.",
        )
        if not again:
            return


def _interactive_build(inquirer: Any, *, initial_request: str | None = None) -> bool:
    request = (
        initial_request.strip()
        if initial_request is not None
        else _prompt_text(
            inquirer,
            message="Describe the structure:",
            instruction="Name the molecules and how they should relate.",
            long_instruction=(
                "Example: 'Model HER2 extracellular domain with an anti-HER2 nanobody as "
                "separate chains.' FoldFoundry will still validate the resulting FoldSpec."
            ),
        ).strip()
    )
    if not request:
        err_console.print("build: request must not be empty")
        return True
    fasta_specs = _interactive_fasta_specs(inquirer)
    resolved_sequences: list[BuilderSequence] = []
    if not fasta_specs:
        allow_public_search = _prompt_confirm(
            inquirer,
            message=(
                "No FASTA provided. Search public databases "
                "(UniProt, NCBI, RCSB) as well as local registry?"
            ),
            default=True,
            instruction="Public lookup sends search terms, not local FASTA files.",
            long_instruction=(
                "Choose no for local/private registry lookup only. Candidates from public lookup "
                "are previews until you explicitly select them."
            ),
        )
        resolved_sequences = _interactive_resolve_sequences_for_request(
            inquirer,
            request,
            sources=_interactive_public_sources() if allow_public_search else ("local",),
        )
        if not resolved_sequences:
            err_console.print("build: no resolved sequences selected")
            return True

    while True:
        assembly_choice = _prompt_select(
            inquirer,
            message="Assembly mode:",
            choices=[
                {"name": "Auto: infer the safest layout", "value": "auto"},
                {
                    "name": "Separate chains: model each sequence independently",
                    "value": "separate_chains",
                },
                {"name": "Fusion: concatenate sequences into one chain", "value": "fusion"},
                {"name": "Help: choosing an assembly mode", "value": HELP_ASSEMBLY},
            ],
            default="auto",
            instruction="Use separate chains unless you truly want one fused protein.",
            long_instruction=(
                "Ambiguous words like connect or attach do not automatically mean fusion; "
                "validated builder logic makes the final call."
            ),
        )
        if assembly_choice != HELP_ASSEMBLY:
            break
        _print_interactive_help(HELP_ASSEMBLY)
    linker: str | None = None
    allow_defaults = False
    if assembly_choice == "fusion":
        while True:
            linker_choice = _prompt_select(
                inquirer,
                message="Fusion linker:",
                choices=[
                    {"name": "GGGGSx3: flexible 15 aa linker", "value": "GGGGSx3"},
                    {"name": "Custom linker", "value": "custom"},
                    {"name": "No linker", "value": "none"},
                    {"name": "Help: choosing a fusion linker", "value": HELP_LINKER},
                ],
                default="GGGGSx3",
                instruction="Fusion requires an intentional linker choice.",
            )
            if linker_choice != HELP_LINKER:
                break
            _print_interactive_help(HELP_LINKER)
        if linker_choice == "custom":
            linker = _prompt_text(
                inquirer,
                message="Custom linker pattern:",
                default="GGGGSx3",
                instruction="Use repeat syntax like GGGGSx3 or an exact amino-acid sequence.",
            )
        elif linker_choice == "none":
            linker = "none"
        else:
            linker = str(linker_choice)
    else:
        allow_defaults = _prompt_confirm(
            inquirer,
            message="Allow safe defaults if the request implies fusion?",
            default=True,
            instruction="Lets builder use the default linker only when it must resolve fusion.",
        )

    out_text = _prompt_text(
        inquirer,
        message="Write FoldSpec to (blank for job.foldspec.json):",
        instruction="This is the canonical local job file.",
    ).strip()
    out = Path(out_text or "job.foldspec.json")
    force = _prompt_confirm(
        inquirer,
        message="Overwrite if it exists?",
        default=True,
        instruction="Choose no if you want to protect an existing job file.",
    )

    try:
        records: list[FastaRecord | BuilderSequence] = (
            list(resolved_sequences) if resolved_sequences else list(_read_fasta_specs(fasta_specs))
        )
        result = build_fold_spec(
            request,
            records,
            mode=cast(AssemblyMode, assembly_choice),
            linker=linker,
            allow_defaults=allow_defaults,
        )
        write_fold_spec_json(result.spec, out, force=force)
    except (ValueError, ExportError, YamlLoadError, ValidationError) as exc:
        err_console.print(f"build: {exc}")
        return True

    for warning in result.warnings:
        err_console.print(f"warning: {warning}")
    console.rule("Build ready")
    console.print(f"FoldSpec: {out}")
    console.print(format_preview(result.spec))
    return _interactive_post_build_actions(inquirer, spec=result.spec, foldspec_path=out)


def _interactive_post_build_actions(
    inquirer: Any,
    *,
    spec: FoldSpec,
    foldspec_path: Path,
) -> bool:
    while True:
        action = _prompt_select(
            inquirer,
            message="Next step for this job:",
            choices=[
                {
                    "name": "Prepare AlphaFold Server upload JSON",
                    "value": POST_BUILD_SUBMIT_SERVER,
                },
                {
                    "name": "Export AlphaFold Server upload JSON",
                    "value": POST_BUILD_EXPORT_SERVER,
                },
                {
                    "name": "Export AlphaFold 3 local input JSON",
                    "value": POST_BUILD_EXPORT_AF3,
                },
                {"name": "Preview this FoldSpec again", "value": POST_BUILD_PREVIEW},
                {"name": "Back to main menu", "value": POST_BUILD_MAIN_MENU},
                {"name": "Exit", "value": POST_BUILD_EXIT},
            ],
            default=POST_BUILD_EXPORT_SERVER,
            instruction="Choose what to do with the validated FoldSpec you just built.",
            long_instruction=(
                "Exports write local files. AlphaFold Server submission is a manual handoff: "
                "FoldForge writes the Upload JSON and shows the exact browser steps."
            ),
        )
        if action == POST_BUILD_MAIN_MENU:
            return True
        if action == POST_BUILD_EXIT:
            return False
        if action == POST_BUILD_PREVIEW:
            console.print(format_preview(spec))
            continue
        if action == POST_BUILD_EXPORT_SERVER:
            _interactive_export_alphafold_server_json(
                inquirer,
                spec=spec,
                foldspec_path=foldspec_path,
            )
            continue
        if action == POST_BUILD_EXPORT_AF3:
            _interactive_export_af3_json(inquirer, spec=spec, foldspec_path=foldspec_path)
            continue
        if action == POST_BUILD_SUBMIT_SERVER:
            _interactive_submit_alphafold_server(
                inquirer,
                spec=spec,
                foldspec_path=foldspec_path,
            )


def _interactive_export_alphafold_server_json(
    inquirer: Any,
    *,
    spec: FoldSpec,
    foldspec_path: Path,
) -> None:
    default_export_path = _default_alphafold_server_json_path(foldspec_path)
    export_path = Path(
        _prompt_text(
            inquirer,
            message=f"Write AlphaFold Server JSON to (blank for {default_export_path}):",
            instruction="Writes an upload JSON file only; it does not submit the job.",
        ).strip()
        or str(default_export_path)
    )
    force = _prompt_confirm(
        inquirer,
        message="Overwrite AlphaFold Server JSON if it exists?",
        default=True,
        instruction="Choose no to protect an existing upload file.",
    )
    try:
        write_alphafold_server_json(spec, export_path, force=force)
    except ExportError as exc:
        err_console.print(f"export: {exc}")
        return
    console.print(f"OK: wrote AlphaFold Server JSON to {export_path}.")


def _interactive_export_af3_json(
    inquirer: Any,
    *,
    spec: FoldSpec,
    foldspec_path: Path,
) -> None:
    default_export_path = _default_af3_json_path(foldspec_path)
    export_path = Path(
        _prompt_text(
            inquirer,
            message=f"Write AlphaFold 3 JSON to (blank for {default_export_path}):",
            instruction="Writes local AF3 input JSON only; it does not run AlphaFold 3.",
        ).strip()
        or str(default_export_path)
    )
    force = _prompt_confirm(
        inquirer,
        message="Overwrite AlphaFold 3 JSON if it exists?",
        default=True,
        instruction="Choose no to protect an existing AF3 input file.",
    )
    try:
        write_af3_json(spec, export_path, force=force)
    except ExportError as exc:
        err_console.print(f"export: {exc}")
        return
    console.print(f"OK: wrote AlphaFold 3 JSON to {export_path}.")


def _interactive_submit_alphafold_server(
    inquirer: Any,
    *,
    spec: FoldSpec,
    foldspec_path: Path,
) -> None:
    default_out_dir = _default_submit_output_dir(foldspec_path)
    out_dir = Path(
        _prompt_text(
            inquirer,
            message=f"Manual submit directory (blank for {default_out_dir}):",
            instruction="Stores the AlphaFold Server Upload JSON and local event log.",
        ).strip()
        or str(default_out_dir)
    )
    force = _prompt_confirm(
        inquirer,
        message="Overwrite submit artifacts if they exist?",
        default=True,
        instruction="Useful when rerunning the same guided job.",
    )
    try:
        session = prepare_manual_submit_session(
            spec,
            source_job=foldspec_path,
            output_dir=out_dir,
            force=force,
        )
    except ExportError as exc:
        err_console.print(f"submit: {exc}")
        return

    _print_submit_session(session)


def _artifact_name_base(path: Path) -> str:
    name = path.name
    for suffix in (".foldspec.json", ".foldspec.yaml", ".foldspec.yml"):
        if name.endswith(suffix):
            return name[: -len(suffix)]
    stem = path.stem
    if stem.endswith(".foldspec"):
        return stem[: -len(".foldspec")]
    return stem


def _default_alphafold_server_json_path(foldspec_path: Path) -> Path:
    return default_manual_upload_dir() / f"{_artifact_name_base(foldspec_path)}.afserver.json"


def _default_af3_json_path(foldspec_path: Path) -> Path:
    return foldspec_path.with_name(f"{_artifact_name_base(foldspec_path)}.af3.json")


def _default_submit_output_dir(foldspec_path: Path) -> Path:
    return default_manual_upload_dir()


def _interactive_resolve(inquirer: Any) -> bool:
    query = _prompt_text(
        inquirer,
        message="Sequence to resolve:",
        instruction="Use a protein name, accession, or short descriptive phrase.",
        long_instruction=(
            "Local/private registry results are checked first when included in sources. "
            "Public sources return candidates for you to inspect and choose."
        ),
    ).strip()
    if not query:
        err_console.print("resolve: query must not be empty")
        return True
    selected_queries = _interactive_resolve_query_terms(inquirer, query)
    if selected_queries is None:
        return _interactive_build(inquirer, initial_request=query)
    limit_text = _prompt_text(
        inquirer,
        message="Maximum candidates:",
        default="5",
        instruction="Higher values are noisier but may reveal alternates.",
    ).strip()
    sources_text = _prompt_text(
        inquirer,
        message="Sources:",
        default=",".join(DEFAULT_SOURCE_ORDER),
        instruction="Comma-separated: local, uniprot, ncbi, rcsb.",
    ).strip()
    try:
        limit = int(limit_text)
        sources = parse_source_list(sources_text)
    except Exception as exc:
        err_console.print(f"resolve: {exc}")
        return True

    resolver = MultiSourceResolver(ignore_config_errors=True)
    for selected_query in selected_queries:
        if len(selected_queries) > 1:
            console.print(f"Searching sequence sources for: {selected_query}")
        try:
            result = resolver.resolve(
                selected_query,
                sources=sources,
                limit_per_source=limit,
            )
        except Exception as exc:
            err_console.print(f"resolve {selected_query!r}: {exc}")
            continue
        for warning in result.warnings:
            err_console.print(f"warning: {warning}")
        if not result.candidates:
            console.print(f"No sequence candidates found for {selected_query!r}.")
            continue
        _print_candidates(result.candidates)
    return True


def _interactive_resolve_query_terms(inquirer: Any, query: str) -> list[str] | None:
    explicit_terms = _split_search_terms(query)
    if len(explicit_terms) > 1:
        return explicit_terms
    inferred_terms = [
        term for term in infer_sequence_queries(query) if not _is_non_sequence_lookup_term(term)
    ]
    if len(inferred_terms) < 2:
        return [query]
    inferred_label = "; ".join(inferred_terms)
    action = _prompt_select(
        inquirer,
        message="This looks like a structure description. What should FoldForge resolve?",
        choices=[
            {
                "name": f"Resolve inferred molecules: {inferred_label}",
                "value": RESOLVE_INFERRED_TERMS,
            },
            {"name": "Start a guided build from this description", "value": RESOLVE_START_BUILD},
            {"name": "Search the exact text as one sequence", "value": RESOLVE_EXACT_TEXT},
        ],
        default=RESOLVE_INFERRED_TERMS,
        instruction="A fused construct usually contains more than one sequence to resolve.",
        long_instruction=(
            "Choose inferred molecules to verify source candidates one molecule at a time. "
            "Choose guided build when you want FoldForge to continue into assembly and export."
        ),
    )
    if action == RESOLVE_START_BUILD:
        return None
    if action == RESOLVE_INFERRED_TERMS:
        return inferred_terms
    return [query]


def _interactive_benchmark(inquirer: Any) -> None:
    request = _prompt_text(
        inquirer,
        message="Benchmark request:",
        instruction="Describe the structure-building task the parsers should interpret.",
    ).strip()
    if not request:
        err_console.print("benchmark: request must not be empty")
        return
    fasta_specs = _interactive_fasta_specs(inquirer)
    if not fasta_specs:
        err_console.print("benchmark: at least one FASTA input is required")
        return
    mock = _prompt_confirm(
        inquirer,
        message="Use mock adapters instead of real LLM calls?",
        default=True,
        instruction="Mock mode is deterministic and sends no sequences to providers.",
    )
    provider_values = ["deepseek", "gpt_nano"]
    if not mock:
        provider_values = _prompt_checkbox(
            inquirer,
            message="Providers:",
            choices=["deepseek", "gpt_nano"],
            default=provider_values,
            instruction="Live provider calls require configured API keys.",
        )
    log_text = _prompt_text(
        inquirer,
        message="Benchmark log path (blank for default):",
        default="",
        instruction="Default logs go under .foldfoundry/benchmarks/.",
    )
    benchmark_log = Path(log_text) if log_text.strip() else None
    try:
        records = _read_fasta_specs(fasta_specs)
        record = run_benchmark(
            request,
            records=records,
            adapters=_benchmark_adapters(
                providers=",".join(provider_values),
                mock=mock,
                live=not mock,
            ),
            benchmark_log=benchmark_log,
        )
    except Exception as exc:
        err_console.print(f"benchmark: {exc}")
        return
    console.print(json.dumps(record.to_json(), indent=2, sort_keys=True))


def _interactive_preview(inquirer: Any) -> None:
    path = Path(
        _prompt_text(
            inquirer,
            message="FoldSpec path:",
            instruction="Preview reads a local YAML or JSON FoldSpec and writes nothing.",
        ).strip()
    )
    try:
        console.print(format_preview(_load_or_exit(path)))
    except typer.Exit:
        return


def _interactive_export(inquirer: Any) -> None:
    job = Path(
        _prompt_text(
            inquirer,
            message="FoldSpec path:",
            instruction="Export always starts from a validated local FoldSpec.",
        ).strip()
    )
    while True:
        backend = _prompt_select(
            inquirer,
            message="Export backend:",
            choices=[
                {"name": "AlphaFold Server upload JSON", "value": "alphafoldserver"},
                {"name": "AlphaFold 3 local input JSON", "value": "alphafold3"},
                {"name": "Help: choosing an export backend", "value": HELP_EXPORT_BACKEND},
            ],
            default="alphafoldserver",
            instruction="Export writes local artifacts only.",
        )
        if backend != HELP_EXPORT_BACKEND:
            break
        _print_interactive_help(HELP_EXPORT_BACKEND)
    default_out = "alphafold_job.json" if backend == "alphafoldserver" else "input.json"
    out_text = _prompt_text(
        inquirer,
        message=f"Output JSON path (blank for {default_out}):",
        instruction="Choose where the generated backend JSON should be written.",
    ).strip()
    out = Path(out_text or default_out)
    force = _prompt_confirm(
        inquirer,
        message="Overwrite if it exists?",
        default=True,
        instruction="Choose no if the output file should be protected.",
    )
    allow_auto_sequence = _prompt_confirm(
        inquirer,
        message="Allow unverified auto-found candidate sequences?",
        default=False,
        instruction="Usually no; export should prefer verified or explicitly selected sequences.",
    )
    try:
        spec = _load_or_exit(job)
        if backend == "alphafoldserver":
            write_alphafold_server_json(
                spec,
                out,
                force=force,
                allow_auto_sequence=allow_auto_sequence,
            )
        else:
            write_af3_json(spec, out, force=force)
    except typer.Exit:
        return
    except ExportError as exc:
        err_console.print(f"export: {exc}")
        return
    console.print(f"OK: wrote {backend} JSON to {out}.")


def _interactive_fasta_specs(inquirer: Any) -> list[str]:
    specs: list[str] = []
    while True:
        path = _prompt_text(
            inquirer,
            message="FASTA path:",
            instruction="Press Enter with no path when you are done adding FASTA files.",
        ).strip()
        if not path:
            break
        default_label = Path(path).stem.upper().replace("-", "_")
        label = _prompt_text(
            inquirer,
            message="Short label for this sequence:",
            default=default_label,
            instruction="Used for registry IDs and chain previews; keep it short and stable.",
        ).strip()
        specs.append(f"{label}={path}" if label else path)
        if not _prompt_confirm(
            inquirer,
            message="Add another FASTA?",
            default=False,
            instruction=(
                "Add one file per sequence unless your FASTA intentionally has multiple records."
            ),
        ):
            break
    return specs


def _interactive_resolve_sequences_for_request(
    inquirer: Any,
    request: str,
    *,
    sources: tuple[str, ...] = DEFAULT_SOURCE_ORDER,
) -> list[BuilderSequence]:
    queries = infer_sequence_queries(request)
    if not queries:
        queries = [request]
    default_terms = "; ".join(queries)
    edited_terms = _prompt_text(
        inquirer,
        message="Search terms to resolve (semicolon-separated):",
        default=default_terms,
        instruction="Edit inferred molecule names before lookup.",
        long_instruction=(
            "Separate multiple targets with semicolons. These are lookup terms, not "
            "validated sequence truth."
        ),
    ).strip()
    selected_queries = _split_search_terms(edited_terms)
    if not selected_queries:
        selected_queries = queries
    resolved: list[BuilderSequence] = []
    resolver = MultiSourceResolver(ignore_config_errors=True)
    for query in selected_queries:
        console.print(f"Searching sequence sources for: {query}")
        try:
            result = resolver.resolve(str(query), sources=sources, limit_per_source=5)
        except Exception as exc:
            err_console.print(f"resolve {query!r}: {exc}")
            continue
        for warning in result.warnings:
            err_console.print(f"warning: {warning}")
        if not result.candidates:
            err_console.print(f"resolve {query!r}: no candidates found")
            continue
        choice = _interactive_choose_candidate(inquirer, str(query), result.candidates)
        if choice is None:
            continue
        resolved.append(_candidate_to_builder_sequence(str(query), choice))
    return resolved


def _interactive_public_sources() -> tuple[str, ...]:
    sources = DEFAULT_SOURCE_ORDER
    if "ncbi" not in sources or local_config_value(NCBI_EMAIL_NAMES):
        return sources
    err_console.print(
        "warning: ncbi skipped in interactive search because NCBI_EMAIL is not configured"
    )
    return tuple(source for source in sources if source != "ncbi")


def _interactive_choose_candidate(
    inquirer: Any,
    query: str,
    candidates: list[ResolvedSequenceCandidate],
) -> ResolvedSequenceCandidate | None:
    while True:
        choice = _prompt_select(
            inquirer,
            message=f"Choose sequence for {query}:",
            choices=[
                *_candidate_choices(candidates),
                {"name": "Open a candidate in Chrome", "value": OPEN_CANDIDATE_IN_CHROME},
                {"name": "Skip this sequence", "value": SKIP_SEQUENCE_CANDIDATE},
            ],
            default=candidates[0],
            instruction="Pick only a candidate that matches the intended molecule.",
            long_instruction=(
                "Candidates are ranked hints from deterministic resolvers. Open a candidate "
                "when the name, organism, or accession is unclear."
            ),
        )
        if choice == SKIP_SEQUENCE_CANDIDATE:
            return None
        if choice == OPEN_CANDIDATE_IN_CHROME:
            _interactive_open_candidate(inquirer, query, candidates)
            continue
        return cast(ResolvedSequenceCandidate, choice)


def _interactive_open_candidate(
    inquirer: Any,
    query: str,
    candidates: list[ResolvedSequenceCandidate],
) -> None:
    candidate = _prompt_select(
        inquirer,
        message=f"Open which candidate for {query}?",
        choices=_candidate_choices(candidates),
        default=candidates[0],
        instruction="Opens the source page in Chrome for manual inspection.",
    )
    candidate = cast(ResolvedSequenceCandidate, candidate)
    url = _candidate_browser_url(candidate)
    try:
        open_url_in_chrome(url)
    except BrowserLaunchError as exc:
        err_console.print(f"browser: {exc}")
        return
    console.print(f"Opened {candidate.id} in Chrome: {url}")


def _candidate_choices(candidates: list[ResolvedSequenceCandidate]) -> list[dict[str, Any]]:
    return [
        {
            "name": _candidate_label(candidate),
            "value": candidate,
        }
        for candidate in candidates
    ]


def _split_search_terms(value: str) -> list[str]:
    terms = [item.strip() for item in value.split(";")]
    return [term for term in terms if term]


def _resolve_query_terms(query: str) -> list[str]:
    terms = [
        term for term in infer_sequence_queries(query) if not _is_non_sequence_lookup_term(term)
    ]
    return terms or [query]


def _candidate_label(candidate: ResolvedSequenceCandidate) -> str:
    score = (
        f" | rank={candidate.final_score:.3f}"
        if candidate.final_score
        else ("" if candidate.score is None else f" | score={candidate.score:.3g}")
    )
    organism = "" if candidate.organism is None else f" | {candidate.organism}"
    reviewed = _candidate_review_label(candidate)
    evidence = _candidate_evidence_summary(candidate)
    confidence = _candidate_confidence_tier(candidate)
    return (
        f"[{evidence}] {candidate.id} | {candidate.name}{organism} | "
        f"{candidate.length} aa{reviewed} | confidence={confidence}{score}"
    )


def _candidate_browser_url(candidate: ResolvedSequenceCandidate) -> str:
    for item in candidate.evidence:
        url = item.get("url")
        if not isinstance(url, str) or not url.startswith(("http://", "https://")):
            continue
        source = str(item.get("source") or "")
        identifier = str(item.get("id") or "")
        if source == "rcsb" and "_" in identifier:
            pdb_id, entity_id = identifier.split("_", 1)
            return f"https://www.rcsb.org/sequence/{pdb_id}#entity-{entity_id}"
        return url
    if candidate.source == "rcsb" and "_" in candidate.id:
        pdb_id, entity_id = candidate.id.split("_", 1)
        return f"https://www.rcsb.org/sequence/{pdb_id}#entity-{entity_id}"
    return candidate.source_url


def _print_candidates(candidates: list[ResolvedSequenceCandidate]) -> None:
    for index, candidate in enumerate(candidates, start=1):
        console.print(
            f"{index}. {_candidate_label(candidate)} {_candidate_browser_url(candidate)}",
            markup=False,
        )


def _candidate_json(candidate: ResolvedSequenceCandidate) -> dict[str, Any]:
    """Return a GUI-friendly JSON representation of one resolver candidate."""
    return {
        "id": candidate.id,
        "name": candidate.name,
        "sequence": candidate.sequence,
        "source": candidate.source,
        "source_url": candidate.source_url,
        "url": _candidate_browser_url(candidate),
        "label": _candidate_label(candidate),
        "length": candidate.length,
        "score": candidate.score,
        "accession": candidate.accession,
        "candidate_id": candidate.candidate_id,
        "source_rank": candidate.source_rank,
        "aliases": list(candidate.aliases),
        "organism": candidate.organism,
        "tax_id": candidate.tax_id,
        "reviewed": candidate.reviewed,
        "sequence_hash": candidate.sequence_hash,
        "query": candidate.query,
        "match_features": candidate.match_features,
        "evidence": list(candidate.evidence),
        "rrf_score": candidate.rrf_score,
        "final_score": candidate.final_score,
        "rank_explanation": list(candidate.rank_explanation),
        "confidence": candidate.confidence,
        "provenance": candidate.provenance,
        "retrieved_at": candidate.retrieved_at,
    }


def _read_resolved_candidate_selection_or_exit(path: Path) -> list[BuilderSequence]:
    try:
        with path.open(encoding="utf-8") as handle:
            loaded = json.load(handle)
        candidates = _selected_candidates_from_json(loaded)
    except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
        _exit_validation_error(f"{path}: invalid resolved candidate selection: {exc}")
    if not candidates:
        _exit_validation_error(f"{path}: no selected resolved candidates")
    return candidates


def _selected_candidates_from_json(loaded: object) -> list[BuilderSequence]:
    if not isinstance(loaded, dict):
        raise ValueError("expected a JSON object")
    entries = loaded.get("candidates")
    if not isinstance(entries, list):
        raise ValueError("expected a candidates list")
    records: list[BuilderSequence] = []
    for index, entry in enumerate(entries, start=1):
        if not isinstance(entry, dict):
            raise ValueError(f"candidates[{index}]: expected object")
        query = entry.get("query")
        if not isinstance(query, str) or not query.strip():
            raise ValueError(f"candidates[{index}]: query is required")
        candidate_payload = entry.get("candidate")
        if not isinstance(candidate_payload, dict):
            raise ValueError(f"candidates[{index}]: candidate object is required")
        candidate = _resolved_candidate_from_json(candidate_payload, query=query)
        records.append(_candidate_to_builder_sequence(query, candidate))
    return records


def _resolved_candidate_from_json(
    payload: dict[str, Any],
    *,
    query: str,
) -> ResolvedSequenceCandidate:
    return ResolvedSequenceCandidate(
        id=_required_json_string(payload, "id"),
        name=_required_json_string(payload, "name"),
        sequence=_required_json_string(payload, "sequence"),
        source=_required_json_string(payload, "source"),
        source_url=_required_json_string(payload, "source_url"),
        score=_optional_json_float(payload.get("score")),
        accession=_optional_json_string(payload.get("accession")),
        candidate_id=_optional_json_string(payload.get("candidate_id")),
        source_rank=_optional_json_int(payload.get("source_rank")),
        aliases=tuple(_json_string_list(payload.get("aliases"))),
        organism=_optional_json_string(payload.get("organism")),
        tax_id=_optional_json_string(payload.get("tax_id")),
        reviewed=_optional_json_bool(payload.get("reviewed")),
        sequence_hash=_optional_json_string(payload.get("sequence_hash")),
        query=query,
        match_features=_json_dict(payload.get("match_features")),
        evidence=tuple(_json_dict_list(payload.get("evidence"))),
        rrf_score=_optional_json_float(payload.get("rrf_score")) or 0.0,
        final_score=_optional_json_float(payload.get("final_score")) or 0.0,
        rank_explanation=tuple(_json_string_list(payload.get("rank_explanation"))),
        confidence=_json_dict(payload.get("confidence")),
        provenance=_json_dict(payload.get("provenance")),
        retrieved_at=_optional_json_string(payload.get("retrieved_at")),
    )


def _required_json_string(payload: dict[str, Any], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(f"candidate.{key} is required")
    return value


def _optional_json_string(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _optional_json_bool(value: object) -> bool | None:
    return value if isinstance(value, bool) else None


def _optional_json_float(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return float(value)
    return None


def _optional_json_int(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    return None


def _json_string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)]


def _json_dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _json_dict_list(value: object) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _candidate_to_builder_sequence(
    query: str,
    candidate: ResolvedSequenceCandidate,
) -> BuilderSequence:
    provenance = {
        "resolver": candidate.source,
        "query": query,
        "source_url": candidate.source_url,
        "score": candidate.score,
        "accession": candidate.accession,
        "display_name": candidate.name,
        "description": candidate.name,
        "organism": candidate.organism,
        "length": candidate.length,
        "reviewed": candidate.reviewed,
        "confidence": candidate.confidence,
        "sequence_hash": candidate.sequence_hash,
        "candidate_id": candidate.candidate_id,
        "evidence": candidate.evidence,
        "rrf_score": candidate.rrf_score,
        "final_score": candidate.final_score,
        "rank_explanation": candidate.rank_explanation,
        "match_features": candidate.match_features,
        "retrieved_at": candidate.retrieved_at,
    }
    provenance.update(candidate.provenance)
    return BuilderSequence(
        id=candidate.id,
        description=candidate.name,
        sequence=candidate.sequence,
        source="resolved",
        verified=True,
        provenance=provenance,
    )


def _candidate_evidence_summary(candidate: ResolvedSequenceCandidate) -> str:
    if not candidate.evidence:
        return candidate.source
    labels: list[str] = []
    for item in candidate.evidence:
        source = str(item.get("source") or "")
        if source == "uniprot":
            label = "uniprot reviewed" if item.get("reviewed") else "uniprot"
        elif source == "ncbi":
            accession = str(item.get("accession") or item.get("id") or "")
            label = "ncbi RefSeq" if accession.startswith(("NP_", "WP_")) else "ncbi"
        else:
            label = source
        if label and label not in labels:
            labels.append(label)
    return ", ".join(labels) if labels else candidate.source


def _candidate_review_label(candidate: ResolvedSequenceCandidate) -> str:
    if candidate.reviewed is True:
        return " | reviewed"
    if candidate.reviewed is False and candidate.source == "uniprot":
        return " | unreviewed"
    if any(item.get("source") == "uniprot" and item.get("reviewed") for item in candidate.evidence):
        return " | reviewed"
    return ""


def _candidate_confidence_tier(candidate: ResolvedSequenceCandidate) -> str:
    if candidate.final_score >= 0.35:
        return "high"
    if candidate.final_score >= 0.1 or len(candidate.evidence) > 1:
        return "medium"
    return "low"


@app.command("preview")
def preview_command(
    job: Annotated[
        Path,
        typer.Argument(
            exists=True,
            file_okay=True,
            dir_okay=False,
            readable=True,
            help="Path to a FoldSpec YAML or JSON file.",
        ),
    ],
) -> None:
    """Preview resolved entities, sequences, and chain layout before submission."""
    spec = _load_or_exit(job)
    console.print(format_preview(spec))


@app.command("resolve")
def resolve_command(
    query: Annotated[
        str,
        typer.Argument(help="Protein name or phrase to search in sequence sources."),
    ],
    sources: Annotated[
        str,
        typer.Option("--sources", help="Comma-separated sources: local,uniprot,ncbi,rcsb."),
    ] = ",".join(DEFAULT_SOURCE_ORDER),
    limit_per_source: Annotated[
        int,
        typer.Option("--limit-per-source", help="Maximum candidates per source."),
    ] = 5,
    limit: Annotated[
        int | None,
        typer.Option("--limit", help="Compatibility alias for --limit-per-source."),
    ] = None,
    local_only: Annotated[
        bool,
        typer.Option("--local-only", help="Search only the local/private registry."),
    ] = False,
    no_public_search: Annotated[
        bool,
        typer.Option("--no-public-search", help="Disable public database lookup."),
    ] = False,
    infer_terms: Annotated[
        bool,
        typer.Option(
            "--infer-terms",
            help="Treat QUERY as a structure description and search inferred molecule names.",
        ),
    ] = False,
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Emit structured resolver candidates as JSON."),
    ] = False,
    mock: Annotated[
        bool,
        typer.Option("--mock", help="Use deterministic mock resolvers instead of live APIs."),
    ] = False,
    live: Annotated[
        bool,
        typer.Option("--live", help="Explicitly use live public resolver APIs."),
    ] = False,
) -> None:
    """Resolve a plain-language protein name into sequence candidates."""
    if mock and live:
        _exit_validation_error("--mock and --live are mutually exclusive")
    resolved_limit = limit or limit_per_source
    if resolved_limit < 1:
        _exit_validation_error("limit-per-source: must be at least 1")
    selected_sources = parse_source_list(
        sources,
        local_only=local_only,
        no_public_search=no_public_search,
    )
    selected_queries = _resolve_query_terms(query) if infer_terms else [query]
    strict_config = selected_sources == ("ncbi",)
    try:
        resolver_kwargs: dict[str, Any] = {"ignore_config_errors": not strict_config}
        if mock:
            resolver_kwargs["resolvers"] = mock_resolvers()
        resolver = MultiSourceResolver(**resolver_kwargs)
    except ResolverConfigError as exc:
        _exit_export_error(str(exc))
    except Exception as exc:
        _exit_export_error(f"sequence lookup failed: {exc}")

    found_any = False
    searches: list[dict[str, Any]] = []
    for selected_query in selected_queries:
        try:
            result = resolver.resolve(
                selected_query,
                sources=selected_sources,
                limit_per_source=resolved_limit,
            )
        except ResolverConfigError as exc:
            _exit_export_error(str(exc))
        except Exception as exc:
            _exit_export_error(f"sequence lookup failed for {selected_query!r}: {exc}")

        searches.append(
            {
                "term": selected_query,
                "warnings": result.warnings,
                "candidates": [_candidate_json(candidate) for candidate in result.candidates],
            }
        )
        if json_output:
            found_any = found_any or bool(result.candidates)
            continue

        for warning in result.warnings:
            err_console.print(f"warning: {warning}")
        if infer_terms:
            console.print(f"Search term: {selected_query}")
        if not result.candidates:
            console.print("No sequence candidates found.")
            continue
        found_any = True
        _print_candidates(result.candidates)
    if json_output:
        typer.echo(
            json.dumps(
                {
                    "query": query,
                    "infer_terms": infer_terms,
                    "sources": list(selected_sources),
                    "searches": searches,
                },
                indent=2,
            )
        )
        return
    if not found_any and len(selected_queries) > 1:
        console.print("No sequence candidates found for any inferred term.")


@app.command("run")
def run_command(
    job: Annotated[
        Path,
        typer.Argument(
            exists=True,
            file_okay=True,
            dir_okay=False,
            readable=True,
            help="Path to a FoldSpec YAML file.",
        ),
    ],
    backend: Annotated[str, typer.Option("--backend", help="Runner backend to preview.")],
    dry_run: Annotated[
        bool,
        typer.Option("--dry-run", help="Preview the command without executing it."),
    ] = False,
    out_dir: Annotated[
        Path | None,
        typer.Option("--out-dir", help="Run artifact directory."),
    ] = None,
    force: Annotated[
        bool,
        typer.Option("--force", help="Overwrite an existing generated input.json."),
    ] = False,
) -> None:
    """Prepare a validated local AF3 dry run and print the command."""
    spec = _load_or_exit(job)
    if backend != "alphafold3-local":
        _exit_validation_error(f"backend: unsupported runner backend {backend!r}")
    if spec.backend != "alphafold3":
        _exit_validation_error(f"backend: runner {backend!r} requires YAML backend 'alphafold3'")
    if spec.run.mode != "dry_run":
        _exit_validation_error("run.mode: run command requires mode 'dry_run'")
    if not dry_run:
        _exit_export_error("run currently supports command preview only; pass --dry-run")
    if (
        out_dir is not None
        and spec.run.output_dir is not None
        and _resolve_path(out_dir) != _resolve_path(Path(spec.run.output_dir))
    ):
        _exit_validation_error("run.output_dir: CLI --out-dir must match YAML output_dir")

    try:
        dry_run_plan = prepare_af3_dry_run(spec, output_dir=out_dir, force=force)
    except ExportError as exc:
        _exit_export_error(str(exc))

    console.print(f"OK: prepared AlphaFold 3 dry run in {dry_run_plan.run_dir}.")
    console.print(dry_run_plan.command)


@app.command("summarize")
def summarize_command(
    run_dir: Annotated[
        Path,
        typer.Argument(
            exists=True,
            file_okay=False,
            dir_okay=True,
            readable=True,
            help="Path to an AlphaFold 3 output directory.",
        ),
    ],
) -> None:
    """Summarize an AlphaFold 3 output directory."""
    try:
        summary = parse_af3_results(run_dir)
    except ResultParseError as exc:
        _exit_result_error(str(exc))

    typer.echo(format_af3_summary(summary))


@app.command("server")
def server_command(
    job: Annotated[
        Path,
        typer.Argument(
            exists=True,
            file_okay=True,
            dir_okay=False,
            readable=True,
            help="Path to a FoldSpec YAML file.",
        ),
    ],
    out: Annotated[
        Path | None,
        typer.Option(
            "--out",
            help="AlphaFold Server JSON output path. Defaults to ~/Downloads/<job>.afserver.json.",
        ),
    ] = None,
    force: Annotated[
        bool,
        typer.Option("--force", help="Overwrite an existing output file."),
    ] = False,
    open_browser: Annotated[
        bool,
        typer.Option("--open", help="Open AlphaFold Server for manual JSON upload."),
    ] = False,
) -> None:
    """Prepare an AlphaFold Server JSON file for manual upload."""
    spec = _load_or_exit(job)
    output_path = out or _default_alphafold_server_json_path(job)
    try:
        write_alphafold_server_json(spec, output_path, force=force)
    except ExportError as exc:
        _exit_export_error(str(exc))

    console.print(f"OK: wrote AlphaFold Server upload JSON to {output_path}.")
    console.print(
        f"Upload it manually with AlphaFold Server's Upload JSON flow: {ALPHAFOLD_SERVER_URL}"
    )
    if open_browser:
        _open_alphafold_server()


@app.command("browser")
def browser_command(
    job: Annotated[
        Path,
        typer.Argument(
            exists=True,
            file_okay=True,
            dir_okay=False,
            readable=True,
            help="Path to a FoldSpec YAML file.",
        ),
    ],
    out_dir: Annotated[
        Path | None,
        typer.Option("--out-dir", help="Browser session artifact directory."),
    ] = None,
    carbonyl: Annotated[
        str,
        typer.Option("--carbonyl", help="Carbonyl executable name or path."),
    ] = "carbonyl",
    force: Annotated[
        bool,
        typer.Option("--force", help="Overwrite existing browser session artifacts."),
    ] = False,
    dry_run: Annotated[
        bool,
        typer.Option("--dry-run", help="Prepare artifacts and print the command only."),
    ] = False,
) -> None:
    """Prepare an experimental legacy Carbonyl debug session for AlphaFold Server."""
    spec = _load_or_exit(job)
    try:
        session = prepare_carbonyl_session(spec, source_job=job, output_dir=out_dir, force=force)
    except ExportError as exc:
        _exit_export_error(str(exc))

    executable = carbonyl if dry_run else _find_carbonyl_or_exit(carbonyl)
    command = build_carbonyl_command(executable, session)
    console.print(
        f"OK: prepared legacy Carbonyl debug session (experimental) in {session.session_dir}."
    )
    console.print(f"Upload JSON: {session.upload_json}")
    console.print(f"Upload JSON absolute path: {session.upload_json.resolve()}")
    console.print(f"Debug bundle: {session.debug_dir}")
    console.print("Legacy debug only: guided AlphaFold Server workflow uses manual upload JSON.")
    console.print("Manual only: FoldForge will not upload, click, submit, scrape, or poll jobs.")
    console.print(
        "Carbonyl may not expose a usable native file picker; use the absolute path above "
        "when a file path prompt or path-injection workflow is needed."
    )
    if _should_warn_google_oauth(executable):
        console.print(
            "Google Sign-In may reject plain Carbonyl; try "
            "`--carbonyl carbonyl-stealth` if login is blocked."
        )
    console.print("Command: " + shlex.join(command))
    if dry_run:
        return

    try:
        launch_carbonyl_session(session, executable=executable)
    except BrowserLaunchError as exc:
        _exit_export_error(str(exc))


@app.command("submit")
def submit_command(
    job: Annotated[
        Path,
        typer.Argument(
            exists=True,
            file_okay=True,
            dir_okay=False,
            readable=True,
            help="Path to a FoldSpec YAML file or AlphaFold Server upload JSON.",
        ),
    ],
    out_dir: Annotated[
        Path | None,
        typer.Option(
            "--out-dir",
            help="Manual upload directory. Defaults to ~/Downloads.",
        ),
    ] = None,
    browser: Annotated[
        str,
        typer.Option(
            "--browser",
            help="Deprecated; ignored. Submit prepares manual Upload JSON only.",
        ),
    ] = DEFAULT_SUBMIT_BROWSER,
    carbonyl: Annotated[
        str,
        typer.Option("--carbonyl", help="Deprecated; ignored by manual submit."),
    ] = "carbonyl",
    chrome: Annotated[
        str | None,
        typer.Option("--chrome", help="Deprecated; ignored by manual submit."),
    ] = None,
    port: Annotated[
        int,
        typer.Option("--port", help="Deprecated; ignored by manual submit."),
    ] = DEFAULT_CDP_PORT,
    timeout_hours: Annotated[
        float,
        typer.Option("--timeout-hours", help="Deprecated; ignored by manual submit."),
    ] = DEFAULT_SUBMIT_TIMEOUT_HOURS,
    force: Annotated[
        bool,
        typer.Option("--force", help="Overwrite existing submit artifacts."),
    ] = False,
    profile: Annotated[
        Path | None,
        typer.Option(
            "--profile",
            help="Deprecated; ignored by manual submit.",
        ),
    ] = None,
    profile_directory: Annotated[
        str,
        typer.Option(
            "--profile-directory",
            help="Deprecated; ignored by manual submit.",
        ),
    ] = "Default",
    connect_only: Annotated[
        bool,
        typer.Option(
            "--connect-only",
            help="Deprecated; ignored. Manual submit never launches a browser.",
        ),
    ] = False,
    dry_run: Annotated[
        bool,
        typer.Option("--dry-run", help="Compatibility flag; submit already prepares files only."),
    ] = False,
) -> None:
    """Prepare AlphaFold Server Upload JSON and manual submission instructions."""
    if _is_alphafold_server_upload_json(job):
        _prepare_or_run_submit_json_path(
            job,
            out_dir=out_dir,
            browser=browser,
            carbonyl=carbonyl,
            chrome=chrome,
            port=port,
            timeout_hours=timeout_hours,
            force=force,
            profile=profile,
            profile_directory=profile_directory,
            connect_only=connect_only,
            dry_run=dry_run,
        )
        return

    spec = _load_or_exit(job)
    _warn_ignored_submit_browser_options(
        browser=browser,
        carbonyl=carbonyl,
        chrome=chrome,
        port=port,
        timeout_hours=timeout_hours,
        profile=profile,
        profile_directory=profile_directory,
        connect_only=connect_only,
    )

    try:
        session = prepare_manual_submit_session(
            spec,
            source_job=job,
            output_dir=out_dir,
            force=force,
        )
    except ExportError as exc:
        _exit_export_error(str(exc))

    _print_submit_session(session)


@app.command("submit-json")
def submit_json_command(
    upload_json: Annotated[
        Path,
        typer.Argument(
            exists=True,
            file_okay=True,
            dir_okay=False,
            readable=True,
            help="Path to an existing AlphaFold Server upload JSON file.",
        ),
    ],
    out_dir: Annotated[
        Path | None,
        typer.Option(
            "--out-dir",
            help="Manual upload directory. Defaults to ~/Downloads.",
        ),
    ] = None,
    browser: Annotated[
        str,
        typer.Option(
            "--browser",
            help="Deprecated; ignored. Submit JSON prepares manual Upload JSON only.",
        ),
    ] = DEFAULT_SUBMIT_BROWSER,
    carbonyl: Annotated[
        str,
        typer.Option("--carbonyl", help="Deprecated; ignored by manual submit-json."),
    ] = "carbonyl",
    chrome: Annotated[
        str | None,
        typer.Option("--chrome", help="Deprecated; ignored by manual submit-json."),
    ] = None,
    port: Annotated[
        int,
        typer.Option("--port", help="Deprecated; ignored by manual submit-json."),
    ] = DEFAULT_CDP_PORT,
    timeout_hours: Annotated[
        float,
        typer.Option("--timeout-hours", help="Deprecated; ignored by manual submit-json."),
    ] = DEFAULT_SUBMIT_TIMEOUT_HOURS,
    force: Annotated[
        bool,
        typer.Option("--force", help="Overwrite existing submit artifacts."),
    ] = False,
    profile: Annotated[
        Path | None,
        typer.Option(
            "--profile",
            help="Deprecated; ignored by manual submit-json.",
        ),
    ] = None,
    profile_directory: Annotated[
        str,
        typer.Option(
            "--profile-directory",
            help="Deprecated; ignored by manual submit-json.",
        ),
    ] = "Default",
    connect_only: Annotated[
        bool,
        typer.Option(
            "--connect-only",
            help="Deprecated; ignored. Manual submit-json never launches a browser.",
        ),
    ] = False,
    dry_run: Annotated[
        bool,
        typer.Option(
            "--dry-run",
            help="Compatibility flag; submit-json already prepares files only.",
        ),
    ] = False,
) -> None:
    """Copy an existing AlphaFold Server JSON file and print manual submission steps."""
    _warn_ignored_submit_browser_options(
        browser=browser,
        carbonyl=carbonyl,
        chrome=chrome,
        port=port,
        timeout_hours=timeout_hours,
        profile=profile,
        profile_directory=profile_directory,
        connect_only=connect_only,
    )

    try:
        session = prepare_manual_submit_json_session(
            upload_json,
            output_dir=out_dir,
            force=force,
        )
    except ExportError as exc:
        _exit_export_error(str(exc))

    _print_submit_session(session)


def _load_or_exit(job: Path) -> FoldSpec:
    try:
        return load_fold_spec_document(job)
    except YamlLoadError as exc:
        _exit_validation_error(str(exc))
    except ValidationError as exc:
        for message in format_validation_errors(exc):
            err_console.print(f"validation error: {message}")
        raise typer.Exit(1) from exc


def _hpc_profiles_or_exit() -> Any:
    try:
        return load_hpc_profiles()
    except ExportError as exc:
        _exit_export_error(str(exc))


def _hpc_profile_or_exit(profile_name: str) -> Any:
    profiles = _hpc_profiles_or_exit().profiles
    try:
        return profiles[profile_name]
    except KeyError as exc:
        available = ", ".join(sorted(profiles))
        _exit_export_error(f"unknown HPC profile {profile_name!r}; available profiles: {available}")
        raise typer.Exit(1) from exc


def _hpc_testing_password_auth_or_exit(
    allow_password_auth_for_testing: bool,
    *,
    keychain_service: str,
    keychain_account: str | None,
    profile: Any | None = None,
) -> KeychainPasswordAuth | None:
    if not allow_password_auth_for_testing:
        return None
    account = keychain_account or _infer_hpc_keychain_account(profile)
    if not account:
        _exit_export_error(
            "--allow-password-auth-for-testing requires --keychain-account unless "
            "the profile has ssh_user or an ssh_target like user@host"
        )
    err_console.print(
        "warning: using testing-only SSH password auth via macOS Keychain/SSH_ASKPASS."
    )
    return KeychainPasswordAuth(service=keychain_service, account=account)


def _infer_hpc_keychain_account(profile: Any | None) -> str | None:
    if profile is None:
        return None
    ssh_user = getattr(profile, "ssh_user", None)
    if isinstance(ssh_user, str) and ssh_user:
        return ssh_user
    target = getattr(profile, "resolved_ssh_target", "")
    if isinstance(target, str) and "@" in target:
        return target.split("@", 1)[0]
    return None


def _hpc_job_dir_name(name: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", name).strip("._-")
    return safe or "foldforge_job"


def _sequence_records_or_exit(
    *,
    fasta: list[str] | None,
    sequence: str | None,
    clipboard: bool,
) -> list[FastaRecord]:
    sources = int(bool(fasta)) + int(sequence is not None) + int(clipboard)
    if sources != 1:
        _exit_validation_error("provide exactly one of --fasta, --sequence, or --clipboard")
    try:
        if fasta:
            return _read_fasta_specs(fasta)
        if sequence is not None:
            return [parse_inline_sequence(sequence)]
        return [parse_inline_sequence(_read_clipboard_text())]
    except (YamlLoadError, ValueError) as exc:
        _exit_validation_error(str(exc))


def _resolve_build_sequences_or_exit(
    request: str,
    *,
    sources: tuple[str, ...],
    mock: bool,
    allow_auto_sequence: bool,
) -> list[BuilderSequence]:
    resolver = MultiSourceResolver(
        resolvers=mock_resolvers() if mock else None,
        ignore_config_errors=True,
    )
    records: list[BuilderSequence] = []
    missing: list[str] = []
    for query in infer_sequence_queries(request):
        if _is_non_sequence_lookup_term(query):
            continue
        result = resolver.resolve(query, sources=sources, limit_per_source=5)
        if result.candidates:
            records.append(_candidate_to_builder_sequence(query, result.candidates[0]))
            continue
        auto_sequence = auto_candidate_sequence(query) if mock else None
        if auto_sequence is not None:
            records.append(
                BuilderSequence(
                    id=_auto_sequence_id(query),
                    description=f"Auto-found candidate for {query}",
                    sequence=auto_sequence,
                    source="auto",
                    verified=False,
                    provenance={
                        "query": query,
                        "source": "model_assisted_mock",
                        "verified": False,
                        "allow_auto_sequence": allow_auto_sequence,
                    },
                )
            )
            continue
        missing.append(query)
    if records:
        for query in missing:
            err_console.print(f"warning: no sequence candidate found for {query!r}")
        return records
    _exit_validation_error("no sequence candidates found; provide FASTA or refine the request")


def _mixed_build_plan(
    request: str,
    records: Sequence[FastaRecord | BuilderSequence],
    *,
    sources: tuple[str, ...],
    mock: bool,
    resolved_mode: str,
) -> tuple[list[FastaRecord | BuilderSequence], list[FastaRecord | BuilderSequence]] | None:
    if not _has_mixed_assembly_intent(request, resolved_mode):
        return None
    separate_records = _separate_records_from_request(request, records)
    if not separate_records:
        raise ValueError(
            "Unsupported mixed layout. Try: "
            '"Fuse HER2 to AFFIBODY with GGGGSx3, and keep CARGO as a separate chain."'
        )
    separate_ids = {id(record) for record in separate_records}
    provided_fusion_records = [record for record in records if id(record) not in separate_ids]
    resolved_fusion_records = _resolve_mixed_fusion_queries(
        request,
        sources=sources,
        mock=mock,
    )
    fusion_records = [*resolved_fusion_records, *provided_fusion_records]
    if len(fusion_records) < 2:
        raise ValueError(
            "Unsupported mixed layout. Try: "
            '"Fuse HER2 to AFFIBODY with GGGGSx3, and keep CARGO as a separate chain."'
        )
    return fusion_records, separate_records


def _resolve_mixed_fusion_queries(
    request: str,
    *,
    sources: tuple[str, ...],
    mock: bool,
) -> list[BuilderSequence]:
    query = _mixed_left_fusion_query(request)
    if query is None:
        return []
    resolver = MultiSourceResolver(
        resolvers=mock_resolvers() if mock else None,
        ignore_config_errors=True,
    )
    result = resolver.resolve(query, sources=sources, limit_per_source=5)
    if not result.candidates:
        raise ValueError(
            f"Unsupported mixed layout. Could not resolve fusion entity {query!r}. "
            'Try: "Fuse HER2 to AFFIBODY with GGGGSx3, and keep CARGO as a separate chain."'
        )
    return [_candidate_to_builder_sequence(query, result.candidates[0])]


def _mixed_left_fusion_query(request: str) -> str | None:
    match = re.search(
        r"(?:^|where\s+)(?P<left>.+?)\s+(?:is\s+)?fused\s+to\s+",
        request,
        flags=re.IGNORECASE,
    )
    if match is None:
        return None
    left = match.group("left")
    left = re.sub(r"^(build|model|make|predict)\b", "", left, flags=re.IGNORECASE)
    left = re.sub(r"\b(a|an|the|model|where)\b", " ", left, flags=re.IGNORECASE)
    left = re.sub(r"\s+", " ", left).strip(" ,.;:")
    return left or None


def _separate_records_from_request(
    request: str,
    records: Sequence[FastaRecord | BuilderSequence],
) -> list[FastaRecord | BuilderSequence]:
    separate_clause = _separate_clause(request)
    if separate_clause is None:
        return []
    selected = [
        record
        for record in records
        if _record_label(record).casefold() in separate_clause.casefold()
    ]
    return selected


def _separate_clause(request: str) -> str | None:
    match = re.search(r"\bseparate\s+(?P<clause>[^.,;]+)", request, flags=re.IGNORECASE)
    if match is None:
        return None
    return match.group("clause")


def _record_label(record: FastaRecord | BuilderSequence) -> str:
    return record.id


def _is_non_sequence_lookup_term(query: str) -> bool:
    lowered = query.casefold()
    return any(term in lowered for term in ("linker", "ggggs", "flexible linker"))


def _auto_sequence_id(query: str) -> str:
    cleaned = "".join(char if char.isalnum() else "_" for char in query.upper()).strip("_")
    return cleaned or "AUTO_SEQUENCE"


def _has_mixed_assembly_intent(request: str, resolved_mode: str) -> bool:
    lowered = request.casefold()
    return (
        resolved_mode == "fusion"
        and "separate" in lowered
        and any(
            term in lowered for term in ("also include", "include a separate", "separate chain")
        )
    )


def _read_fasta_specs(fasta_specs: list[str]) -> list[FastaRecord]:
    records: list[FastaRecord] = []
    seen_ids: set[str] = set()
    for spec in fasta_specs:
        label, path = _split_fasta_spec(spec)
        parsed = read_fasta(path)
        for index, record in enumerate(parsed, start=1):
            record_id = _labeled_record_id(label, record, index, len(parsed))
            if record_id in seen_ids:
                raise ValueError(f"duplicate FASTA sequence ID: {record_id}")
            seen_ids.add(record_id)
            records.append(
                FastaRecord(
                    id=record_id,
                    description=record.description,
                    sequence=record.sequence,
                )
            )
    return records


def _split_fasta_spec(spec: str) -> tuple[str | None, Path]:
    if "=" not in spec:
        return None, Path(spec)
    label, path = spec.split("=", 1)
    label = label.strip()
    if not label:
        raise ValueError("FASTA label before '=' must not be empty")
    return label, Path(path)


def _labeled_record_id(
    label: str | None,
    record: FastaRecord,
    index: int,
    count: int,
) -> str:
    if label is None:
        return record.id
    if count == 1:
        return label
    return f"{label}_{index}"


def _benchmark_adapters(
    *,
    providers: str,
    mock: bool,
    live: bool = False,
) -> list[ParserModelAdapter]:
    names = [name.strip() for name in providers.split(",") if name.strip()]
    if not names:
        _exit_validation_error("providers: at least one provider is required")
    adapters: list[ParserModelAdapter] = []
    for name in names:
        if mock:
            adapters.append(MockParserAdapter(name=name, model=f"{name}-mock"))
            continue
        if name == "deepseek":
            _preflight_provider_key("deepseek", live=live)
            adapters.append(
                DeepSeekParserAdapter(
                    model=provider_model("deepseek", default=DEFAULT_DEEPSEEK_MODEL),
                )
            )
            continue
        if name in {"gpt_nano", "gpt-nano", "openai"}:
            _preflight_provider_key("openai", live=live)
            adapters.append(
                GPTNanoParserAdapter(
                    model=provider_model("openai", default=DEFAULT_OPENAI_MODEL),
                )
            )
            continue
        _exit_validation_error(f"providers: unsupported provider {name!r}")
    return adapters


def _preflight_provider_key(provider: str, *, live: bool) -> None:
    if live and provider_api_key(provider) is None:
        _exit_benchmark_error(provider_setup_message(provider))


def _read_clipboard_text() -> str:
    try:
        import tkinter
    except ImportError as exc:
        raise ValueError("clipboard input is unavailable because tkinter is not installed") from exc

    root = tkinter.Tk()
    root.withdraw()
    try:
        value = root.clipboard_get()
    except tkinter.TclError as exc:
        raise ValueError("clipboard does not contain text") from exc
    finally:
        root.destroy()
    return str(value)


def _is_alphafold_server_upload_json(path: Path) -> bool:
    if path.suffix.lower() != ".json":
        return False
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return False
    entries = payload if isinstance(payload, list) else [payload]
    return any(
        isinstance(entry, dict) and entry.get("dialect") == "alphafoldserver" for entry in entries
    )


def _prepare_or_run_submit_json_path(
    upload_json: Path,
    *,
    out_dir: Path | None,
    browser: str,
    carbonyl: str,
    chrome: str | None,
    port: int,
    timeout_hours: float,
    force: bool,
    profile: Path | None,
    profile_directory: str,
    connect_only: bool,
    dry_run: bool,
) -> None:
    _warn_ignored_submit_browser_options(
        browser=browser,
        carbonyl=carbonyl,
        chrome=chrome,
        port=port,
        timeout_hours=timeout_hours,
        profile=profile,
        profile_directory=profile_directory,
        connect_only=connect_only,
    )

    try:
        session = prepare_manual_submit_json_session(
            upload_json,
            output_dir=out_dir,
            force=force,
        )
    except ExportError as exc:
        _exit_export_error(str(exc))

    _print_submit_session(session)


def _print_submit_session(session: SubmitSession) -> None:
    console.print(f"OK: prepared AlphaFold Server manual upload in {session.output_dir}.")
    console.print(f"Upload JSON: {session.upload_json}")
    console.print(f"Upload JSON absolute path: {session.upload_json.resolve()}")
    console.print(f"Events: {session.events_jsonl}")
    console.print("Manual AlphaFold Server steps:")
    console.print(f"1. Open {ALPHAFOLD_SERVER_URL} in your normal browser.")
    console.print("2. Sign in with Google if AlphaFold Server asks.")
    console.print("3. Choose the AlphaFold Server Upload JSON action.")
    console.print("4. Select the Upload JSON file above, or paste its absolute path.")
    console.print("5. Review the draft in AlphaFold Server and submit it manually.")
    console.print(
        "FoldForge stopped here: it did not open a browser, upload, click, submit, "
        "poll, or download results."
    )


def _warn_ignored_submit_browser_options(
    *,
    browser: str,
    carbonyl: str,
    chrome: str | None,
    port: int,
    timeout_hours: float,
    profile: Path | None,
    profile_directory: str,
    connect_only: bool,
) -> None:
    ignored: list[str] = []
    if browser.lower() != DEFAULT_SUBMIT_BROWSER:
        ignored.append("--browser")
    if carbonyl != "carbonyl":
        ignored.append("--carbonyl")
    if chrome is not None:
        ignored.append("--chrome")
    if port != DEFAULT_CDP_PORT:
        ignored.append("--port")
    if timeout_hours != DEFAULT_SUBMIT_TIMEOUT_HOURS:
        ignored.append("--timeout-hours")
    if profile is not None:
        ignored.append("--profile")
    if profile_directory != "Default":
        ignored.append("--profile-directory")
    if connect_only:
        ignored.append("--connect-only")
    if ignored:
        err_console.print(
            "warning: browser automation options are ignored in manual submit mode: "
            + ", ".join(ignored)
        )


def _print_symmetry_report_summary(report: SymmetryInspectionReport) -> None:
    console.print(f"Structure: {report.source_path}")
    console.print(f"Format: {report.format}")
    console.print(
        f"Models: {report.model_count}  Chains: {report.chain_count}  Atoms: {report.atom_count}"
    )
    if report.coordinate_frame.unit_cell:
        cell = report.coordinate_frame.unit_cell
        console.print(
            "Unit cell: "
            f"a={cell.get('a', 0.0):.3f} b={cell.get('b', 0.0):.3f} "
            f"c={cell.get('c', 0.0):.3f} alpha={cell.get('alpha', 0.0):.2f} "
            f"beta={cell.get('beta', 0.0):.2f} gamma={cell.get('gamma', 0.0):.2f}"
        )
    if report.coordinate_frame.space_group:
        console.print(f"Space group: {report.coordinate_frame.space_group}")
    console.print("Chains:")
    for chain in report.chains:
        console.print(
            f"  {chain.model_id}/{chain.chain_id}: "
            f"{chain.residue_count} residues, {chain.atom_count} atoms"
        )
    console.print("Symmetry contexts:")
    for context in report.symmetry_contexts:
        label = str(context.mode)
        if context.assembly_id:
            label += f" {context.assembly_id}"
        console.print(f"  {label}: {len(context.operators)} operator(s) - {context.description}")
        for warning in context.warnings:
            console.print(f"    warning: {warning}")
    for warning in report.warnings:
        console.print(f"warning: {warning}")


def _exit_validation_error(message: str) -> NoReturn:
    err_console.print(f"validation error: {message}")
    raise typer.Exit(1)


def _exit_export_error(message: str) -> NoReturn:
    err_console.print(f"export error: {message}")
    raise typer.Exit(2)


def _exit_benchmark_error(message: str) -> NoReturn:
    err_console.print(f"benchmark error: {message}")
    raise typer.Exit(2)


def _exit_result_error(message: str) -> NoReturn:
    err_console.print(f"result error: {message}")
    raise typer.Exit(2)


def _exit_structure_error(message: str) -> NoReturn:
    err_console.print(f"structure error: {message}")
    raise typer.Exit(2)


def _find_carbonyl_or_exit(executable: str) -> str:
    try:
        return find_carbonyl_executable(executable)
    except BrowserLaunchError as exc:
        _exit_export_error(str(exc))


def _should_warn_google_oauth(executable: str) -> bool:
    return Path(executable).name != "carbonyl-stealth"


def _resolve_path(path: Path) -> Path:
    return path.expanduser().resolve()


def _open_alphafold_server() -> None:
    import webbrowser

    webbrowser.open(ALPHAFOLD_SERVER_URL)


def inspect_hidden_pth_files(project_root: Path) -> list[HiddenPthDiagnostic]:
    """Return hidden .pth diagnostics scoped to known site-packages directories."""
    root = project_root.resolve()
    diagnostics: list[HiddenPthDiagnostic] = []
    for path in _candidate_pth_files(root):
        if not path.exists() or not _is_hidden_file(path):
            continue
        related, reason = _is_foldfoundry_related_pth(path, root)
        active_env_path = _is_under_active_site_packages(path)
        repairable = related and active_env_path and _supports_hidden_pth_repair()
        if related and not active_env_path:
            reason = f"{reason}; outside active virtual environment"
        elif related and not _supports_hidden_pth_repair():
            reason = f"{reason}; automatic repair is only supported on macOS"
        diagnostics.append(
            HiddenPthDiagnostic(
                path=path,
                related_to_project=related,
                repairable=repairable,
                reason=reason,
            )
        )
    return sorted(diagnostics, key=lambda diagnostic: str(diagnostic.path))


def find_hidden_pth_files(project_root: Path) -> list[Path]:
    """Return hidden .pth files that can break editable local installs."""
    return [diagnostic.path for diagnostic in inspect_hidden_pth_files(project_root)]


def clear_hidden_pth_flag(path: Path) -> None:
    """Clear the macOS hidden flag from a single .pth file."""
    if not _supports_hidden_pth_repair():
        raise OSError("automatic hidden .pth repair is only supported on macOS")
    subprocess.run(["chflags", "nohidden", str(path)], check=True)


def _candidate_pth_files(project_root: Path) -> set[Path]:
    candidates: set[Path] = set()
    for site_packages in _site_packages_roots(project_root):
        candidates.update(site_packages.glob("*.pth"))
    return candidates


def _site_packages_roots(project_root: Path) -> set[Path]:
    roots: set[Path] = set()
    roots.update(
        path for path in project_root.glob(".venv/lib/python*/site-packages") if path.exists()
    )
    roots.update(_active_site_packages_roots())
    return roots


def _active_site_packages_roots() -> set[Path]:
    prefix = Path(sys.prefix)
    return {path for path in prefix.glob("lib/python*/site-packages") if path.exists()}


def _is_under_active_site_packages(path: Path) -> bool:
    return any(
        _is_relative_to(path, site_packages) for site_packages in _active_site_packages_roots()
    )


def _is_relative_to(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
    except ValueError:
        return False
    return True


def _is_foldfoundry_related_pth(path: Path, project_root: Path) -> tuple[bool, str]:
    name = path.name.lower()
    if "foldfoundry" in name:
        return True, "filename identifies the FoldFoundry editable install"

    contents = _read_pth_contents(path)
    lower_contents = contents.lower()
    if "foldfoundry" in lower_contents:
        return True, "contents identify FoldFoundry"

    src_root = project_root / "src"
    if _contents_reference_path(contents, project_root):
        return True, "contents point to the current repository root"
    if _contents_reference_path(contents, src_root):
        return True, "contents point to the current repository src directory"
    return False, "not associated with this FoldFoundry checkout"


def _read_pth_contents(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _contents_reference_path(contents: str, target: Path) -> bool:
    target_text = str(target.resolve())
    return any(target_text == line.strip() for line in contents.splitlines())


def _supports_hidden_pth_repair() -> bool:
    return sys.platform == "darwin"


def _is_hidden_file(path: Path) -> bool:
    flags = getattr(path.stat(), "st_flags", 0)
    hidden_flag = getattr(stat, "UF_HIDDEN", 0)
    return bool(hidden_flag and flags & hidden_flag)


def main() -> None:
    """Run the FoldFoundry command-line application."""
    app()


if __name__ == "__main__":
    main()
