"""SSH/rsync transport for reviewed FoldForge HPC bundles."""

from __future__ import annotations

import json
import re
import shlex
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol, cast

from foldfoundry.errors import ExportError
from foldfoundry.hpc.bundle import SUBMISSION_FILENAME, read_slurm_plan, verify_plan_manifest
from foldfoundry.hpc.profiles import HpcProfile
from foldfoundry.hpc.slurm import shell_quote_remote_path


class HpcCommandError(ExportError):
    """Raised when an HPC transport command fails."""


@dataclass(frozen=True, slots=True)
class CommandResult:
    """Captured command result."""

    args: list[str]
    returncode: int
    stdout: str
    stderr: str


class CommandRunner(Protocol):
    """Protocol for local command execution."""

    def run(self, args: Sequence[str]) -> CommandResult:
        """Run a command and return captured output."""


class SubprocessRunner:
    """Default subprocess-backed command runner."""

    def run(self, args: Sequence[str]) -> CommandResult:
        completed = subprocess.run(
            list(args),
            capture_output=True,
            text=True,
            check=False,
            timeout=120,
        )
        return CommandResult(
            args=list(args),
            returncode=completed.returncode,
            stdout=completed.stdout,
            stderr=completed.stderr,
        )


@dataclass(frozen=True, slots=True)
class DoctorCheck:
    """One doctor check result."""

    name: str
    ok: bool
    detail: str


@dataclass(frozen=True, slots=True)
class DoctorResult:
    """G2 doctor results."""

    checks: list[DoctorCheck] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return all(check.ok for check in self.checks)


@dataclass(frozen=True, slots=True)
class SubmissionResult:
    """A submitted SLURM job."""

    job_id: str
    submission_path: Path
    stdout: str
    stderr: str


@dataclass(frozen=True, slots=True)
class StatusResult:
    """Current or recent SLURM status."""

    source: str
    output: str


@dataclass(frozen=True, slots=True)
class FetchResult:
    """Fetched result directory."""

    output_dir: Path
    stdout: str
    stderr: str


def doctor_profile(
    profile: HpcProfile,
    *,
    gpu_probe: bool = False,
    runner: CommandRunner | None = None,
) -> DoctorResult:
    """Run remote operational checks for an HPC profile."""
    command_runner = runner or SubprocessRunner()
    checks: list[DoctorCheck] = []
    warnings: list[str] = []

    commands = {
        "sbatch": "command -v sbatch",
        "squeue": "command -v squeue",
        "rsync": "command -v rsync",
        "apptainer": "command -v apptainer",
        "container_image": f"test -r {shell_quote_remote_path(profile.container_image)}",
        "model_dir": f"test -d {shell_quote_remote_path(profile.model_dir)}",
        "database_dir": f"test -d {shell_quote_remote_path(profile.database_dir)}",
        "remote_work_root": (
            f"mkdir -p {shell_quote_remote_path(profile.remote_work_root)} "
            f"&& test -w {shell_quote_remote_path(profile.remote_work_root)}"
        ),
        "scratch_root": (
            f"test -d {shell_quote_remote_path(profile.scratch_root)} "
            f"|| mkdir -p {shell_quote_remote_path(profile.scratch_root)}"
        ),
        "sinfo": f"sinfo -p {shlex.quote(profile.partition)}",
        "scontrol": f"scontrol show partition {shlex.quote(profile.partition)}",
        "quota_home": "mfsgetquota -H ~ || true",
        "quota_scratch": (
            f"mfsgetquota -H {shell_quote_remote_path(profile.scratch_root)} || true"
        ),
        "quota_group": (
            f"mfsgetquota -H {shell_quote_remote_path(profile.remote_work_root)} || true"
        ),
        "accounts": 'sacctmgr show user "$USER" --parsable2 || id',
    }
    scontrol_output = ""
    for name, remote_command in commands.items():
        result = _ssh(profile.ssh_target, remote_command, command_runner)
        ok = result.returncode == 0
        detail = (result.stdout or result.stderr).strip()
        checks.append(DoctorCheck(name=name, ok=ok, detail=detail))
        if name == "scontrol":
            scontrol_output = result.stdout
        if not ok and _looks_like_network_error(result.stderr):
            warnings.append(
                "SSH failed; are you on the UTD campus network, CometNet, wired campus, or VPN?"
            )

    warnings.extend(_partition_warnings(profile, scontrol_output))
    gpu_warning = profile.gpu_vram_warning
    if gpu_warning is not None:
        warnings.append(gpu_warning)
    if profile.remote_work_root.startswith("~"):
        warnings.append(
            "remote_work_root under home is not recommended for AF3 outputs; use /groups/<pi-name>"
        )

    if gpu_probe:
        probe = _gpu_probe(profile, command_runner)
        checks.append(
            DoctorCheck(
                name="gpu_probe",
                ok=probe.returncode == 0,
                detail=(probe.stdout or probe.stderr).strip(),
            )
        )

    return DoctorResult(checks=checks, warnings=warnings)


def submit_plan(
    plan_path: Path,
    *,
    resubmit: bool = False,
    runner: CommandRunner | None = None,
) -> SubmissionResult:
    """Transfer and submit an already reviewed HPC bundle."""
    verify_plan_manifest(plan_path)
    plan = read_slurm_plan(plan_path)
    bundle_dir = Path(str(plan["local_bundle_dir"]))
    submission_path = bundle_dir / SUBMISSION_FILENAME
    if submission_path.exists() and not resubmit:
        existing = _read_submission(submission_path)
        if existing.get("job_id"):
            raise HpcCommandError(
                f"{submission_path}: already submitted as job {existing['job_id']}; "
                "pass --resubmit to submit again"
            )

    snapshot = plan["profile_snapshot_redacted"]
    profile = HpcProfile.model_validate(snapshot)
    remote_work_dir = str(plan["remote_work_dir"])
    command_runner = runner or SubprocessRunner()

    mkdir_command = (
        f"mkdir -p {shlex.quote(remote_work_dir)} {shlex.quote(str(plan['remote_log_dir']))}"
    )
    mkdir = _ssh(profile.ssh_target, mkdir_command, command_runner)
    _require_ok(mkdir, "remote directory setup")
    rsync = command_runner.run(
        [
            "rsync",
            "-a",
            "-e",
            "ssh -o BatchMode=yes",
            f"{bundle_dir}/",
            f"{profile.ssh_target}:{remote_work_dir}/",
        ]
    )
    _require_ok(rsync, "bundle transfer")
    sbatch = _ssh(
        profile.ssh_target,
        f"cd {shlex.quote(remote_work_dir)} && sbatch --parsable job.sbatch",
        command_runner,
    )
    _require_ok(sbatch, "sbatch")
    raw_job_id = sbatch.stdout.strip().splitlines()[-1] if sbatch.stdout.strip() else ""
    job_id = raw_job_id.split(";", 1)[0]
    if not re.fullmatch(r"[0-9]+", job_id):
        raise HpcCommandError(
            f"could not parse sbatch --parsable job id from stdout: {sbatch.stdout!r}"
        )

    payload = {
        "schema_version": 1,
        "job_id": job_id,
        "raw_job_id": raw_job_id,
        "submitted_at": datetime.now(UTC).isoformat(),
        "plan_path": str(plan_path),
        "remote_work_dir": remote_work_dir,
        "remote_output_dir": plan["remote_output_dir"],
        "remote_log_dir": plan["remote_log_dir"],
        "profile_name": plan["profile_name"],
        "ssh_target": profile.ssh_target,
        "stdout": sbatch.stdout,
        "stderr": sbatch.stderr,
    }
    try:
        submission_path.write_text(
            json.dumps(payload, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    except OSError as exc:
        raise HpcCommandError(
            f"sbatch returned job {raw_job_id} for {remote_work_dir}, "
            f"but writing {submission_path} failed: {exc}"
        ) from exc
    return SubmissionResult(
        job_id=job_id,
        submission_path=submission_path,
        stdout=sbatch.stdout,
        stderr=sbatch.stderr,
    )


def status_submission(
    submission_path: Path,
    *,
    runner: CommandRunner | None = None,
) -> StatusResult:
    """Return live or accounting status for a submitted job."""
    submission = _read_submission(submission_path)
    command_runner = runner or SubprocessRunner()
    ssh_target = str(submission["ssh_target"])
    job_id = str(submission["job_id"])
    squeue = _ssh(
        ssh_target,
        f'squeue --noheader --format="%i|%T|%M|%D|%R" -j {shlex.quote(job_id)}',
        command_runner,
    )
    _require_ok(squeue, "squeue")
    if squeue.stdout.strip():
        return StatusResult(source="squeue", output=squeue.stdout.strip())
    sacct = _ssh(
        ssh_target,
        f"sacct -j {shlex.quote(job_id)} --format=JobID,State,ExitCode,Elapsed,MaxRSS --parsable2",
        command_runner,
    )
    if sacct.returncode == 0 and sacct.stdout.strip():
        return StatusResult(source="sacct", output=sacct.stdout.strip())
    return StatusResult(
        source="unknown",
        output="not in queue; may be completed, failed, cancelled, or aged out; fetch outputs/logs",
    )


def fetch_submission(
    submission_path: Path,
    *,
    output_dir: Path,
    runner: CommandRunner | None = None,
) -> FetchResult:
    """Fetch available outputs incrementally without deleting local files."""
    submission = _read_submission(submission_path)
    output_dir.mkdir(parents=True, exist_ok=True)
    command_runner = runner or SubprocessRunner()
    ssh_target = str(submission["ssh_target"])
    remote_output_dir = str(submission["remote_output_dir"])
    result = command_runner.run(
        [
            "rsync",
            "-a",
            "-e",
            "ssh -o BatchMode=yes",
            f"{ssh_target}:{remote_output_dir}/",
            f"{output_dir}/",
        ]
    )
    _require_ok(result, "fetch")
    return FetchResult(output_dir=output_dir, stdout=result.stdout, stderr=result.stderr)


def cancel_submission(
    submission_path: Path,
    *,
    runner: CommandRunner | None = None,
) -> CommandResult:
    """Cancel a submitted job and record the cancellation result."""
    submission = _read_submission(submission_path)
    command_runner = runner or SubprocessRunner()
    result = _ssh(
        str(submission["ssh_target"]),
        f"scancel {shlex.quote(str(submission['job_id']))}",
        command_runner,
    )
    _require_ok(result, "scancel")
    submission["cancelled_at"] = datetime.now(UTC).isoformat()
    submission["cancel_stdout"] = result.stdout
    submission["cancel_stderr"] = result.stderr
    submission_path.write_text(
        json.dumps(submission, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return result


def _ssh(ssh_target: str, remote_command: str, runner: CommandRunner) -> CommandResult:
    return runner.run(["ssh", "-o", "BatchMode=yes", ssh_target, remote_command])


def _gpu_probe(profile: HpcProfile, runner: CommandRunner) -> CommandResult:
    command = (
        f"srun -p {shlex.quote(profile.partition)} --nodes=1 --ntasks=1 "
        f"--gres={shlex.quote(profile.gres)} --time=00:05:00 "
        f"apptainer exec --nv {shlex.quote(profile.container_image)} nvidia-smi"
    )
    return _ssh(profile.ssh_target, command, runner)


def _require_ok(result: CommandResult, label: str) -> None:
    if result.returncode != 0:
        hint = ""
        if _looks_like_network_error(result.stderr):
            hint = " Are you on the UTD campus network, CometNet, wired campus, or VPN?"
        detail = result.stderr.strip() or result.stdout.strip()
        raise HpcCommandError(f"{label} failed with exit {result.returncode}: {detail}{hint}")


def _read_submission(path: Path) -> dict[str, object]:
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HpcCommandError(f"{path}: could not read submission state: {exc}") from exc
    if not isinstance(loaded, dict):
        raise HpcCommandError(f"{path}: submission state must be a JSON object")
    return cast(dict[str, object], loaded)


def _looks_like_network_error(stderr: str) -> bool:
    lowered = stderr.lower()
    return any(
        text in lowered
        for text in (
            "network is unreachable",
            "operation timed out",
            "connection timed out",
            "could not resolve hostname",
            "connection refused",
        )
    )


def _partition_warnings(profile: HpcProfile, output: str) -> list[str]:
    warnings: list[str] = []
    if not output:
        return warnings
    max_time = _scontrol_value(output, "MaxTime")
    if (
        max_time
        and max_time != "UNLIMITED"
        and _time_to_seconds(profile.time) > _time_to_seconds(max_time)
    ):
        warnings.append(f"requested time {profile.time} exceeds partition MaxTime {max_time}")
    tres = _scontrol_value(output, "TRES") or ""
    gpu_type = profile.resolved_gpu_type
    if gpu_type and gpu_type not in tres:
        warnings.append(f"requested GPU type {gpu_type} was not found in partition TRES")
    allow_accounts = _scontrol_value(output, "AllowAccounts")
    if profile.account and allow_accounts is not None and allow_accounts != "ALL":
        accounts = set(allow_accounts.split(","))
        if profile.account not in accounts:
            warnings.append(f"account {profile.account} is not listed in partition AllowAccounts")
    return warnings


def _scontrol_value(output: str, key: str) -> str | None:
    match = re.search(rf"\b{re.escape(key)}=([^\s]+)", output)
    return match.group(1) if match else None


def _time_to_seconds(value: str) -> int:
    if value == "UNLIMITED":
        return 2**31
    days = 0
    rest = value
    if "-" in value:
        day_text, rest = value.split("-", 1)
        days = int(day_text)
    pieces = [int(part) for part in rest.split(":")]
    if len(pieces) == 2:
        hours, minutes = pieces
        seconds = 0
    else:
        hours, minutes, seconds = pieces
    return days * 86400 + hours * 3600 + minutes * 60 + seconds
